"""The DuckDB file kap.duckdb: created only on request, opened for writing only when it exists and has the schema.

Why (checked with the pinned DuckDB 2.0.0 on 6 Dec 2026):
- A writable `duckdb.connect(path)` creates a missing file; `access_mode=READ_WRITE` and `ATTACH ... (READ_WRITE)`
  create it too, and there is no DuckDB 2.0.0 option that refuses. A wrong data folder (KAP_DATA_DIR, a broken data/
  link) therefore gave the collector a new empty database, after which it claimed the day's only vendor pull
  (pull_guard) and wrote that pull there.
- A read-only connect to a missing file fails and creates nothing. Zero-byte and non-DuckDB files fail in both modes.
- A writable connect to a missing file that has a WAL beside it (kap.duckdb.wal) creates a new database and deletes
  that WAL synchronously inside `duckdb.connect()`. The WAL can hold the only copy of committed writes, so creation
  refuses while one is there, and `open_writer` hard-links any existing WAL to a guard file before connecting so
  committed WAL bytes survive a vanish race.
- A WAL left by a crash is replayed by the next connect (read-only or writable), and a foreign DuckDB WAL that does
  not belong to the file is refused intact by DuckDB. A WAL appearing in the tiny window after `init_db`'s pre-link
  re-check is therefore non-destructive.
- A lock held by another process fails with "Could not set lock on file" in both modes; no other failure says that.

Precondition and POSIX lock rule:
- A process must not hold another DuckDB connection to the same database when it calls `open_writer` /
  `open_writer_identity`. Step 6(c) enforces this with reason 'unreadable' ("this process already has the database
  open") so descriptor-based ABA checks remain exact.
- Never `open()` or `os.open()` the database file's inode in a process that holds, or will hold, a DuckDB connection
  to it. DuckDB uses POSIX `fcntl(F_SETLK)` locks on macOS/Linux; closing any descriptor to that inode in the same
  process silently drops DuckDB's write lock. Only `stat`, `realpath`, `link`, `unlink`, and `fstat` on already-open
  descriptors may touch the database inode. Maintenance coordination uses a separate sibling file (`kap.duckdb.coord`).

Rules:
- `python main.py init-db` is the only way to create the database. It builds the full four-table operational schema
  (`new_business`, `disclosures`, `daily_bars`, `symbol_sectors`) from `schema.sql` in a temporary file in the
  same folder and publishes it with `os.link`, which fails when the name exists: an existing database, or one published
  at the same moment by another init, is never overwritten, and nobody sees a half-built file. `init-db` is allowed
  under maintenance because it is publish-only. (`CORE_TABLES` remains `('new_business', 'disclosures')`, so legacy
  two-table databases stay valid and gain any missing operational tables additively on the next collector run.)
- `open_writer` / `open_writer_identity` canonicalize the path once (`os.path.realpath`), verify the file exists,
  acquire the shared coordination lock and check the maintenance marker, guard any `.wal` via hard link, connect to the
  canonical path, and verify exact inode ownership (`realpath`, `stat`, newly opened descriptor in `held_identities()`,
  and core tables) before returning.
- `open_reader` canonicalizes the path, requires the file and core tables, maps DuckDB's missing-file error to
  'missing', and verifies path/inode identity without coordination or a WAL guard (read-only connects never create or
  delete files).
- Moving, deleting, restoring, or retargeting `kap.duckdb` or `data/` must run under `python main.py db-maintenance on`.

Usage:
  python main.py init-db                                  create data/kap.duckdb (refuses if it, or its WAL, exists)
  python main.py init-db --check                          report the database state (counts only), change nothing
  python main.py db-maintenance on|off|status [--wait S]  coordinate database moves, restores, or symlink retargets
"""

import argparse
from datetime import datetime
import fcntl
import os
import re
import resource
import secrets
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import NamedTuple

import duckdb

from kap_triage.settings import settings

SCHEMA_PATH = Path(__file__).resolve().parent / 'collect' / 'schema.sql'
CORE_TABLES = ('new_business', 'disclosures')

HINTS = {
    'missing': 'create it once with "python main.py init-db", or check KAP_DATA_DIR and the data/ folder or link',
    'uninitialized': (
        'it has no KAP tables; check KAP_DATA_DIR, or move a newly created blank file away and run '
        '"python main.py init-db". If this database worked before, it may have vanished while being opened '
        'and been recreated blank (Linux can report this as uninitialized rather than replaced): do not '
        'delete it or any *.wal.guard-* file, and move it away only after following guard recovery in '
        'docs/runbook.md'
    ),
    'replaced': (
        'the file changed while it was being opened; no pull was claimed; inspect the folder before retrying '
        '(see docs/runbook.md)'
    ),
    'unreadable': 'DuckDB cannot open it; restore it from a copy, nothing was changed',
    'maintenance': 'maintenance mode is active; finish maintenance and run "python main.py db-maintenance off"',
}


class Held(NamedTuple):
    """Identity of a database opened by open_writer_identity(), for pre-claim verification."""

    path: str
    canonical: str
    identity: tuple[int, int]


class DatabaseLocked(Exception):
    """Another process holds the DuckDB lock on the file."""


class DatabaseUnavailable(Exception):
    """The database is missing, unreadable, replaced while opening, uninitialized, or in maintenance."""

    def __init__(self, reason, path, detail=''):
        self.reason, self.path = reason, path
        text = f'database {reason}: {path}'
        if detail:
            text += f' ({detail})'
        super().__init__(f'{text}. {HINTS[reason]}')


class DatabaseExists(Exception):
    """init refused: the database, its WAL, or something else already uses the name."""


def default_path():
    return settings.path('kap.duckdb')


# DuckDB 2.0.0's lock diagnostic, in both modes; anchored so a path that contains the words is not a lock.
LOCK_DIAGNOSTIC = re.compile(r'^IO Error: Could not set lock on file ".*": Conflicting lock is held', re.DOTALL)
MISSING_READONLY_DIAGNOSTIC = re.compile(
    r'^IO Error: Cannot open database ".*" in read-only mode: database does not exist$'
)


def is_lock_error(exc):
    return isinstance(exc, duckdb.IOException) and bool(LOCK_DIAGNOSTIC.match(str(exc)))


def is_missing_readonly_error(exc):
    if not isinstance(exc, duckdb.IOException):
        return False
    first = (str(exc).splitlines() or [''])[0]
    return bool(MISSING_READONLY_DIAGNOSTIC.match(first))


def _identity(st):
    return st.st_dev, st.st_ino


def _stat(path, display_path=None):
    shown = display_path if display_path is not None else path
    try:
        st = os.stat(path)
    except FileNotFoundError:
        raise DatabaseUnavailable('missing', shown) from None
    except OSError as exc:
        raise DatabaseUnavailable('unreadable', shown, exc.strerror or type(exc).__name__) from None
    if not stat.S_ISREG(st.st_mode):
        raise DatabaseUnavailable('unreadable', shown, 'not a regular file')
    return st


def file_identity(path):
    """(st_dev, st_ino) of the file at path now; DatabaseUnavailable when it is gone or not a regular file."""
    return _identity(_stat(path))


def _open_fd_numbers():
    try:
        names = os.listdir('/dev/fd')
    except OSError:
        soft, _ = resource.getrlimit(resource.RLIMIT_NOFILE)
        limit = 65536 if soft < 0 or soft > 65536 else soft
        return range(limit)
    fds = []
    for name in names:
        try:
            fds.append(int(name))
        except ValueError:
            continue
    return fds


def held_identities():
    """Set of (st_dev, st_ino) for regular files open in this process; never opens or closes database inodes."""
    identities = set()
    for fd in _open_fd_numbers():
        try:
            st = os.fstat(fd)
        except OSError:
            continue
        if stat.S_ISREG(st.st_mode):
            identities.add(_identity(st))
    return identities


# --- Maintenance coordination (separate files in dirname(canonical), never the database inode) ---

_COORD_FDS: dict[str, tuple[int, tuple[int, int]]] = {}


def coord_path(canonical):
    return f'{canonical}.coord'


def maintenance_path(canonical):
    return f'{canonical}.maintenance'


def _read_marker(marker):
    try:
        return Path(marker).read_text(encoding='utf-8').strip()
    except OSError:
        return ''


def release_coordination():
    """Close all shared coordination descriptors held by this process (for tests only)."""
    while _COORD_FDS:
        _, (fd, _) = _COORD_FDS.popitem()
        try:
            os.close(fd)
        except OSError:
            pass


def maintenance_marker(path=None):
    """(marker_path, line) if maintenance is active for path's canonical folder, else (marker_path, None)."""
    canonical = os.path.realpath(path or default_path())
    marker = maintenance_path(canonical)
    if not os.path.lexists(marker):
        return marker, None
    return marker, _read_marker(marker)


def require_not_in_maintenance(path=None):
    """Raise DatabaseUnavailable('maintenance') if maintenance mode is active for path."""
    target = path or default_path()
    _, line = maintenance_marker(target)
    if line is not None:
        raise DatabaseUnavailable('maintenance', target, line)


def _acquire_shared_coordination(canonical, display_path):
    """Take a non-blocking shared flock on the sibling coord file and check the maintenance marker."""
    coord = coord_path(canonical)
    marker = maintenance_path(canonical)
    existing = _COORD_FDS.get(coord)
    if existing is not None:
        fd, ident = existing
        try:
            if _identity(os.stat(coord)) == ident:
                if os.path.lexists(marker):
                    raise DatabaseUnavailable('maintenance', display_path, _read_marker(marker))
                return
        except OSError:
            pass
        _COORD_FDS.pop(coord, None)
        try:
            os.close(fd)
        except OSError:
            pass
    try:
        fd = os.open(coord, os.O_RDWR | os.O_CREAT, 0o600)
    except OSError as exc:
        raise DatabaseUnavailable('unreadable', display_path, exc.strerror or type(exc).__name__) from None
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise DatabaseUnavailable('maintenance', display_path, 'maintenance lock is held') from None
    except BaseException:
        os.close(fd)
        raise
    if os.path.lexists(marker):
        os.close(fd)
        raise DatabaseUnavailable('maintenance', display_path, _read_marker(marker))
    _COORD_FDS[coord] = (fd, _identity(os.fstat(fd)))


# --- WAL guard helpers ---


def _wal_guards(canonical):
    directory, name = os.path.split(canonical)
    prefix = f'{name}.wal.guard-'
    try:
        entries = os.listdir(directory or '.')
    except OSError:
        return []
    return sorted(entry for entry in entries if entry.startswith(prefix))


def _create_wal_guard(canonical):
    wal = canonical + '.wal'
    if not os.path.lexists(wal):
        return None, None
    guard = f'{canonical}.wal.guard-{os.getpid()}-{secrets.token_hex(4)}'
    try:
        os.link(wal, guard)
    except FileNotFoundError:
        return None, None
    return guard, _identity(os.lstat(guard))


def _wal_matches_guard(canonical, guard_identity):
    wal = canonical + '.wal'
    try:
        st = os.lstat(wal)
    except OSError:
        return False
    return _identity(st) == guard_identity


def _finalize_guard_on_error(canonical, guard_path, guard_id, detail):
    if guard_path is None:
        return detail
    if _wal_matches_guard(canonical, guard_id):
        _remove(guard_path)
        return detail
    preserved = f'committed WAL preserved at {guard_path}; do not delete; see runbook'
    return f'{detail}; {preserved}' if detail else preserved


# --- Opening and verifying connections ---


def tables(con):
    rows = con.execute(
        "SELECT table_name FROM duckdb_tables() WHERE database_name = current_database() AND schema_name = 'main'"
    ).fetchall()
    return {r[0] for r in rows}


def require_identity(held):
    """Raise DatabaseUnavailable('replaced') unless held.path still resolves to held.canonical,
    held.canonical still has held.identity, and this process still holds that inode open."""
    if os.path.realpath(held.path) != held.canonical:
        raise DatabaseUnavailable('replaced', held.path)
    try:
        current = _identity(_stat(held.canonical, display_path=held.path))
    except DatabaseUnavailable:
        current = None
    if current != held.identity or held.identity not in held_identities():
        raise DatabaseUnavailable('replaced', held.path)


def _open_writer(path):
    canonical = os.path.realpath(path)
    before_stat = _stat(canonical, display_path=path)
    before_id = _identity(before_stat)
    _acquire_shared_coordination(canonical, display_path=path)
    before_fds = held_identities()
    if before_id in before_fds:
        raise DatabaseUnavailable('unreadable', path, 'this process already has the database open')
    guard_path, guard_id = _create_wal_guard(canonical)
    try:
        con = duckdb.connect(canonical, read_only=False)
    except duckdb.Error as exc:
        if is_lock_error(exc):
            if guard_path is not None:
                _remove(guard_path)
            raise DatabaseLocked(str(exc)) from exc
        first = (str(exc).splitlines() or [type(exc).__name__])[0]
        detail = _finalize_guard_on_error(canonical, guard_path, guard_id, first)
        raise DatabaseUnavailable('unreadable', path, detail) from exc
    except BaseException:
        if guard_path is not None and _wal_matches_guard(canonical, guard_id):
            _remove(guard_path)
        raise

    failure = None
    try:
        if os.path.realpath(path) != canonical:
            failure = ('replaced', '')
        else:
            try:
                after_stat = _stat(canonical, display_path=path)
            except DatabaseUnavailable:
                after_stat = None
            if after_stat is None or _identity(after_stat) != before_id:
                failure = ('replaced', '')
            else:
                after_fds = held_identities()
                if before_id not in (after_fds - before_fds):
                    if before_id in before_fds:
                        failure = ('unreadable', 'this process already has the database open')
                    else:
                        failure = ('replaced', '')
                else:
                    missing = [t for t in CORE_TABLES if t not in tables(con)]
                    if missing:
                        failure = ('uninitialized', 'missing tables: ' + ', '.join(missing))
    except BaseException:
        con.close()
        if guard_path is not None and _wal_matches_guard(canonical, guard_id):
            _remove(guard_path)
        raise

    if failure is not None:
        con.close()
        reason, detail = failure
        detail = _finalize_guard_on_error(canonical, guard_path, guard_id, detail)
        raise DatabaseUnavailable(reason, path, detail)

    if guard_path is not None:
        _remove(guard_path)
    return con, Held(path, canonical, before_id)


def _open_reader(path):
    canonical = os.path.realpath(path)
    before = _stat(canonical, display_path=path)
    before_id = _identity(before)
    try:
        con = duckdb.connect(canonical, read_only=True)
    except duckdb.Error as exc:
        if is_lock_error(exc):
            raise DatabaseLocked(str(exc)) from exc
        if is_missing_readonly_error(exc):
            raise DatabaseUnavailable('missing', path) from exc
        first = (str(exc).splitlines() or [type(exc).__name__])[0]
        raise DatabaseUnavailable('unreadable', path, first) from exc
    try:
        if os.path.realpath(path) != canonical:
            raise DatabaseUnavailable('replaced', path)
        try:
            after = _stat(canonical, display_path=path)
        except DatabaseUnavailable:
            after = None
        if after is None or _identity(after) != before_id:
            raise DatabaseUnavailable('replaced', path)
        missing = [t for t in CORE_TABLES if t not in tables(con)]
        if missing:
            raise DatabaseUnavailable('uninitialized', path, 'missing tables: ' + ', '.join(missing))
    except BaseException:
        con.close()
        raise
    return con


def open_writer(path=None):
    """A writable connection to an existing, initialized database. Raises DatabaseLocked or DatabaseUnavailable."""
    return _open_writer(path or default_path())[0]


def open_writer_identity(path=None):
    """(connection, Held) as open_writer; Held carries the verified path, canonical path, and inode for
    require_identity() before the claim."""
    return _open_writer(path or default_path())


def open_reader(path=None):
    """A read-only connection to an existing, initialized database. Raises DatabaseLocked or DatabaseUnavailable."""
    return _open_reader(path or default_path())


# --- Initialization and checks ---


def _fsync_dir(directory):
    try:
        fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _remove(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def init_db(path=None):
    """Create the database with the complete four-table schema from schema.sql, never replacing anything.
    Returns the path. Raises DatabaseExists. May run under maintenance because it is publish-only (os.link never
    overwrites). A WAL appearing after the pre-link re-check is non-destructive because DuckDB refuses a foreign WAL
    on next open."""
    path = path or default_path()
    wal = path + '.wal'
    if os.path.lexists(path):
        raise DatabaseExists(f'{path} already exists; nothing changed (check it with "python main.py init-db --check")')
    if os.path.lexists(wal):
        raise DatabaseExists(
            f'{wal} exists without the database. It may hold committed writes: restore the database file it '
            'belongs to; nothing changed'
        )
    directory, name = os.path.split(path)
    directory = directory or '.'
    os.makedirs(directory, exist_ok=True)
    tmp = os.path.join(directory, f'.{name}.init-{os.getpid()}-{secrets.token_hex(4)}')
    try:
        con = duckdb.connect(tmp)
        try:
            con.execute(SCHEMA_PATH.read_text(encoding='utf-8'))
            con.execute('CHECKPOINT')
        finally:
            con.close()
        if os.path.lexists(tmp + '.wal'):
            raise RuntimeError(f'DuckDB left a WAL after closing {tmp}; nothing published')
        with open(tmp, 'rb') as f:
            os.fsync(f.fileno())
        if os.path.lexists(wal):  # checked again: a WAL that appeared meanwhile would be replayed or deleted
            raise DatabaseExists(f'{wal} appeared while the database was being built; nothing changed')
        try:
            os.link(tmp, path)  # atomic, and fails if the name exists (no overwrite)
        except FileExistsError:
            raise DatabaseExists(f'{path} was created by someone else meanwhile; nothing changed') from None
        _fsync_dir(directory)
    finally:
        _remove(tmp)
        _remove(tmp + '.wal')
    return path


def _check_suffix(path, canonical):
    _, line = maintenance_marker(canonical)
    parts = [f'maintenance={"on" if line is not None else "off"}']
    guards = _wal_guards(canonical)
    if guards:
        parts.append('wal_guards=' + ','.join(guards))
    if canonical != os.path.abspath(path):
        parts.append(f'canonical={canonical}')
    return ' | ' + ' '.join(parts)


def check(path=None):
    """(ok, text) for the database state; counts only, never contents."""
    path = path or default_path()
    canonical = os.path.realpath(path)
    suffix = _check_suffix(path, canonical)
    try:
        con = open_reader(path)
    except DatabaseLocked as exc:
        return False, f'database locked: {path} ({str(exc).splitlines()[0]}){suffix}'
    except DatabaseUnavailable as exc:
        extra = ' | orphan_wal=present' if exc.reason == 'missing' and os.path.lexists(canonical + '.wal') else ''
        return False, f'{exc}{extra}{suffix}'
    try:
        counts = {t: con.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in CORE_TABLES}
    finally:
        con.close()
    state = 'empty' if not any(counts.values()) else 'ok'
    return True, f'database {state}: {path} ' + ' '.join(f'{t}={n}' for t, n in counts.items()) + suffix


# --- Maintenance CLI helpers ---

# Exit 0: opened read-only, so no other process holds DuckDB's write lock. Exit 4: a recognised lock conflict
# (stderr carries DuckDB's message with the holder's PID). Exit 5, or any other outcome: inconclusive.
_PROBE_LOCK_SCRIPT = """
import re, sys
try:
    import duckdb
    duckdb.connect(sys.argv[1], read_only=True).close()
except Exception as exc:
    msg = str(exc)
    print(msg, file=sys.stderr)
    if re.match(r'^IO Error: Could not set lock on file ".*": Conflicting lock is held', msg, re.DOTALL):
        sys.exit(4)
    sys.exit(5)
"""


def _format_lock_holder(message):
    first = (message.splitlines() or ['unknown'])[0]
    match = re.search(r'PID (\d+)', message or '')
    if not match:
        return first
    pid = match.group(1)
    try:
        proc = subprocess.run(['ps', '-p', pid, '-o', 'etime=,command='], capture_output=True, text=True, timeout=5)
        detail = proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        detail = ''
    return f'{first} (PID {pid}: {detail})' if detail else first


PROBE_CLEAR, PROBE_WRITER, PROBE_INCONCLUSIVE = 'clear', 'writer', 'inconclusive'


def _probe_external_writer(canonical):
    """(state, detail) from a child read-only connect: is a non-cooperating writer holding DuckDB's lock?

    clear: the child opened the database read-only (or there is no file to hold). writer: DuckDB reported a
    lock conflict; detail names the holder. inconclusive: any other error, a timeout or a crash, so the
    absence of a writer is not established (for example a damaged file, or a lock message this code does
    not recognise)."""
    if not os.path.exists(canonical):
        return PROBE_CLEAR, ''
    try:
        result = subprocess.run(
            [sys.executable, '-B', '-c', _PROBE_LOCK_SCRIPT, canonical],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return PROBE_INCONCLUSIVE, f'probe did not run to completion ({type(exc).__name__})'
    if result.returncode == 0:
        return PROBE_CLEAR, ''
    if result.returncode == 4:
        return PROBE_WRITER, _format_lock_holder(result.stderr.strip())
    first = (result.stderr.strip().splitlines() or [f'exit status {result.returncode}'])[0]
    return PROBE_INCONCLUSIVE, first[:300]


def maintenance_on(path=None, wait=120.0, reason='manual', allow_unprobed=False):
    """Enable maintenance mode for path's canonical folder. Returns (exit_code, message).

    Every call, including a retry while the marker already exists, probes for a non-cooperating writer.
    A positively identified writer always fails (no option overrides it). An inconclusive probe fails unless
    allow_unprobed is set: the escape hatch for restoring a database DuckDB itself cannot open."""
    target = path or default_path()
    canonical = os.path.realpath(target)
    directory = os.path.dirname(canonical) or '.'
    if not os.path.isdir(directory):
        return 1, f'data folder does not exist: {directory}'
    coord = coord_path(canonical)
    marker = maintenance_path(canonical)
    fd = os.open(coord, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        deadline = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    return 1, f'timed out after {wait:g}s waiting for cooperating writers to finish ({coord})'
                time.sleep(0.05)
        head = None
        try:
            mfd = os.open(marker, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            head = f'maintenance already on: {marker} ({_read_marker(marker)})'
        else:
            try:
                stamp = datetime.now().astimezone().isoformat(timespec='seconds')
                line = f'{stamp} pid={os.getpid()} reason={reason}\n'
                os.write(mfd, line.encode('utf-8'))
                os.fsync(mfd)
            finally:
                os.close(mfd)
            _fsync_dir(directory)
    finally:
        os.close(fd)

    head = head or f'maintenance on: {marker}'
    state, detail = _probe_external_writer(canonical)
    if state == PROBE_WRITER:
        return (
            1,
            f'maintenance marker kept at {marker}, but an external writer holds the database lock: '
            f'{detail}; stop it before changing the database (no option overrides this)',
        )
    done = 'When finished, run: python main.py init-db --check && python main.py db-maintenance off'
    if state == PROBE_INCONCLUSIVE:
        if not allow_unprobed:
            return (
                1,
                f'maintenance marker kept at {marker}, but the external-writer probe was inconclusive: {detail}\n'
                f'Make sure no process has {canonical} open (for example: lsof "{canonical}"). Only if the database '
                'itself is damaged and nothing holds it, re-run with --allow-unprobed.',
            )
        return (
            0,
            f'{head}\nWARNING: the external-writer probe was inconclusive ({detail}); continuing only because '
            f'--allow-unprobed was given. Confirm that no process has {canonical} open before changing it.\n{done}',
        )
    return 0, f'{head}\nSafe to move, restore, or retarget {canonical}.\n{done}'


def maintenance_off(path=None, previous=None):
    """Verify the database at path and disable maintenance mode. Returns (exit_code, message)."""
    target = path or default_path()
    canonical = os.path.realpath(target)
    ok, text = check(target)
    if not ok or (os.path.lexists(canonical + '.wal') and not os.path.exists(canonical)):
        return 1, f'cannot disable maintenance; database check failed: {text}'
    marker = maintenance_path(canonical)
    removed = []
    if os.path.lexists(marker):
        _remove(marker)
        _fsync_dir(os.path.dirname(marker) or '.')
        removed.append(marker)
    if previous is not None:
        prev_real = os.path.realpath(previous)
        if os.path.isdir(prev_real):
            prev_marker = os.path.join(prev_real, os.path.basename(canonical) + '.maintenance')
        else:
            prev_marker = maintenance_path(prev_real)
        if prev_marker != marker and os.path.lexists(prev_marker):
            _remove(prev_marker)
            _fsync_dir(os.path.dirname(prev_marker) or '.')
            removed.append(prev_marker)
    if removed:
        return 0, f'maintenance off: removed {", ".join(removed)}\n{text}'
    return (
        0,
        f'maintenance off: no marker at {marker} '
        '(if you retargeted a symlink, also remove the old folder marker or pass --previous OLD_DIR)\n'
        f'{text}',
    )


def maintenance_status(path=None):
    """Report maintenance marker state and database check output. Returns (exit_code, message)."""
    target = path or default_path()
    marker, line = maintenance_marker(target)
    _, text = check(target)
    head = f'maintenance: on ({line}) [{marker}]' if line is not None else 'maintenance: off'
    return 0, f'{head}\n{text}'


# --- CLI entry points ---


def main(argv=None):
    """Exits with 0 (created, or --check found a usable database) or 1. main.py ignores return values, so exit here."""
    sys.exit(run(argv))


def run(argv=None):
    ap = argparse.ArgumentParser(
        prog='main.py init-db', description='Create the KAP database once; never overwrites an existing one.'
    )
    ap.add_argument('--check', action='store_true', help='report the database state, change nothing')
    args = ap.parse_args(argv)
    path = default_path()
    if args.check:
        ok, text = check(path)
        print(text, file=sys.stdout if ok else sys.stderr)
        return 0 if ok else 1
    try:
        init_db(path)
    except DatabaseExists as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f'database created: {os.path.abspath(path)}')
    return 0


def main_maintenance(argv=None):
    """CLI entry point for `python main.py db-maintenance`; exits with run_maintenance status."""
    sys.exit(run_maintenance(argv))


def run_maintenance(argv=None):
    ap = argparse.ArgumentParser(
        prog='main.py db-maintenance',
        description='Enable, disable, or inspect database maintenance mode before moving, restoring, or retargeting.',
    )
    ap.add_argument('action', choices=('on', 'off', 'status'))
    ap.add_argument('--wait', type=float, default=120.0, help='seconds to wait for active writers (default: 120)')
    ap.add_argument('--reason', default='manual', help='reason recorded in the maintenance marker (for "on")')
    ap.add_argument('--previous', default=None, help='old folder or database path to also clear after a retarget')
    ap.add_argument(
        '--allow-unprobed',
        action='store_true',
        help='"on" only: continue when the external-writer probe is inconclusive (for example a damaged database); '
        'never overrides an identified writer',
    )
    args = ap.parse_args(argv)
    if args.wait < 0:
        ap.error('--wait must be >= 0')
    if args.allow_unprobed and args.action != 'on':
        ap.error('--allow-unprobed applies to "on" only')
    path = default_path()
    if args.action == 'on':
        code, text = maintenance_on(path, wait=args.wait, reason=args.reason, allow_unprobed=args.allow_unprobed)
    elif args.action == 'off':
        code, text = maintenance_off(path, previous=args.previous)
    else:
        code, text = maintenance_status(path)
    print(text, file=sys.stdout if code == 0 else sys.stderr)
    return code


if __name__ == '__main__':
    main()
