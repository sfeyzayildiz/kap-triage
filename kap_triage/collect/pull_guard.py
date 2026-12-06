"""One Matriks pull per day, enforced in code with a non-blocking pull lock and durable marker writes.

PROJECT_NOTES rule: at most one pull per day (Matriks, 28 Oct 2026). It was broken by hand
twice (10 and 11 Nov 2026: a one-off pull at noon, then the nightly job reloaded the same day).
A rule that lives in people's memory fails; this module keeps it in a marker file.

Every script that sends a request to Matriks takes `pull.lock` (`fcntl.flock(LOCK_EX|LOCK_NB)`)
and calls `claim(kind)` right before its first request. The lock is held until process exit
(close-on-exec descriptor in a module registry) so requests, manifest writes, and raw-file writes
stay serialized across processes.

Lock order (deadlock-free):
- collector: DuckDB writer lock + `kap.duckdb.coord` shared lock (Phase 3A), then `pull.lock`.
- prices --pull and sectors --pull: `pull.lock` only.
Every lock acquisition across Phase 3A and Phase 3B is non-blocking, so a deadlock is impossible.

Marker states (`data/last_pull.txt`, format `YYYY-MM-DD kind HH:MM`):
- Absent (`FileNotFoundError`): None (no pull recorded).
- Valid: `(date, kind, time)` where `kind` is a well-formed lowercase token matching `^[a-z][a-z0-9_]*$`
  (covers both current writer kinds in `VALID_KINDS` and historical kinds such as `capital` and `fdv`).
- Anything else (unreadable, empty, garbled, wrong field count, bad date/time, malformed kind token): raises
  `MarkerCorrupt` (fails closed; never overwritten automatically).
  `claim(kind)` still validates its own `kind` argument against `VALID_KINDS`.

`claim()` runs under `pull.lock`: reads the marker, decides, writes `last_pull.txt` via same-dir temp file +
`fsync` + `os.replace` + directory `fsync`, then appends to `pull_log.txt` and `fsync`s it. If any `fsync`
or the log append fails, the exception propagates so the caller stops before any HTTP request, while any
already-published reservation stays on disk.

- Same kind again on the same day: refused, unless the caller passes `resume=True`
  (the price pull is resumable by manifest, so a re-run after a failure is the same session).
- A kind listed in `after`: allowed after that kind on the same day (sectors follow prices
  in the same approved session).
- Everything else: `AlreadyPulled`. The conscious override is to delete the marker file;
  the error message says so, nothing does it for you.
"""

from datetime import date, datetime
import fcntl
import os
import re
import secrets
import sys

from kap_triage.settings import settings

MARKER = settings.path('last_pull.txt')
LOG = settings.path('pull_log.txt')
LOCK = settings.path('pull.lock')

VALID_KINDS = frozenset({'collector', 'prices', 'sectors', 'prod_refresh'})
KIND_TOKEN = re.compile(r'^[a-z][a-z0-9_]*\Z')

_PULL_LOCK_FDS: dict[str, tuple[int, tuple[int, int]]] = {}


class AlreadyPulled(Exception):
    """A vendor pull already claimed today and this kind is not allowed to follow or resume it."""


class PullBusy(Exception):
    """Another process currently holds pull.lock for an in-flight vendor pull."""


class MarkerCorrupt(Exception):
    """The pull marker exists but is unreadable, empty, or malformed."""


def _identity(st):
    return st.st_dev, st.st_ino


def lock_path_for(marker_path=None):
    """Path to pull.lock in the same folder as marker_path (or the default LOCK when omitted)."""
    if marker_path is None:
        return LOCK
    target = str(marker_path)
    if target == MARKER:
        return LOCK
    return os.path.join(os.path.dirname(os.path.abspath(target)) or '.', 'pull.lock')


def release_pull_locks():
    """Close all pull.lock descriptors held by this process (for tests only)."""
    while _PULL_LOCK_FDS:
        _, (fd, _) = _PULL_LOCK_FDS.popitem()
        try:
            os.close(fd)
        except OSError:
            pass


def acquire_pull_lock(path=None):
    """Acquire an exclusive non-blocking flock on pull.lock and hold it until process exit.
    Raises PullBusy if another process currently holds the lock."""
    target = LOCK if path is None else str(path)
    directory = os.path.dirname(os.path.abspath(target)) or '.'
    os.makedirs(directory, exist_ok=True)
    canonical = os.path.realpath(target)
    existing = _PULL_LOCK_FDS.get(canonical)
    if existing is not None:
        fd, ident = existing
        try:
            if _identity(os.stat(canonical)) == ident:
                return canonical
        except OSError:
            pass
        _PULL_LOCK_FDS.pop(canonical, None)
        try:
            os.close(fd)
        except OSError:
            pass
    fd = os.open(canonical, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        raise PullBusy(f'another pull is running ({canonical})') from None
    except BaseException:
        os.close(fd)
        raise
    _PULL_LOCK_FDS[canonical] = (fd, _identity(os.fstat(fd)))
    return canonical


def _corrupt(path, reason):
    return MarkerCorrupt(
        f'pull marker {path} is corrupt or unreadable ({reason}); inspect pull_log.txt and delete {path} '
        'consciously before retrying'
    )


def read_marker(path=None):
    """(date, kind, time) of the last claim, None when absent, or raises MarkerCorrupt if unreadable/malformed."""
    target = MARKER if path is None else str(path)
    try:
        with open(target, encoding='utf-8') as f:
            raw = f.read()
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise _corrupt(target, getattr(exc, 'strerror', None) or type(exc).__name__) from exc
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    if len(lines) != 1:
        raise _corrupt(target, 'empty file' if not lines else f'expected 1 line, got {len(lines)}')
    parts = lines[0].split()
    if len(parts) != 3:
        raise _corrupt(target, f'expected 3 fields, got {len(parts)}')
    day_str, kind, stamp = parts
    try:
        if len(day_str) != 10:
            raise ValueError('bad date')
        day = date.fromisoformat(day_str)
    except ValueError as exc:
        raise _corrupt(target, f'invalid date {day_str!r}') from exc
    if not KIND_TOKEN.match(kind):
        raise _corrupt(target, f'malformed kind {kind!r}')
    try:
        if len(stamp) != 5:
            raise ValueError('bad time')
        datetime.strptime(stamp, '%H:%M')
    except ValueError as exc:
        raise _corrupt(target, f'invalid time {stamp!r}') from exc
    return day, kind, stamp


def pulled_today(today=None, path=None):
    """Kind of today's pull, None if no pull today, or raises MarkerCorrupt."""
    m = read_marker(path)
    today = today or date.today()
    return m[1] if m and m[0] == today else None


def _fsync_dir(directory):
    fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_marker_atomic(path, line):
    directory = os.path.dirname(os.path.abspath(path)) or '.'
    os.makedirs(directory, exist_ok=True)
    tmp = os.path.join(directory, f'.{os.path.basename(path)}.tmp-{os.getpid()}-{secrets.token_hex(4)}')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(line.encode('utf-8'))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    _fsync_dir(directory)


def _append_log_durable(log_path, line):
    directory = os.path.dirname(os.path.abspath(log_path)) or '.'
    os.makedirs(directory, exist_ok=True)
    with open(log_path, 'a', encoding='utf-8') as f:
        f.write(line)
        f.flush()
        os.fsync(f.fileno())
    _fsync_dir(directory)


def claim(kind, resume=False, after=(), today=None, now=None, path=None, log=None, lock=None):
    """Atomically and durably record that `kind` is about to pull today, under pull.lock.
    Raises PullBusy, MarkerCorrupt, AlreadyPulled, or OSError on durability failure."""
    if kind not in VALID_KINDS:
        raise ValueError(f'unknown pull kind: {kind!r}')
    marker_path = MARKER if path is None else str(path)
    log_path = LOG if log is None else str(log)
    lock_path = lock_path_for(marker_path) if lock is None else str(lock)

    acquire_pull_lock(lock_path)
    today = today or date.today()
    done = pulled_today(today, marker_path)
    if done and not ((resume and done == kind) or done in after):
        raise AlreadyPulled(
            f'already pulled today ({done}); the rule is one pull per day. '
            f'If this is really intended, delete {marker_path} first.'
        )
    stamp = (now or datetime.now()).strftime('%H:%M')
    line = f'{today.isoformat()} {kind} {stamp}\n'
    _write_marker_atomic(marker_path, line)
    _append_log_durable(log_path, line)
    return done


def main():
    try:
        m = read_marker()
    except MarkerCorrupt as exc:
        print(f'corrupt: {exc}', file=sys.stderr)
        return 1
    print('no marker' if m is None else f'last pull {m[0]} {m[1]} {m[2]}; today={"yes" if pulled_today() else "no"}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
