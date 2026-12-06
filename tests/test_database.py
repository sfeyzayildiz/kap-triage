"""Regression tests for opening, initializing, and recovering KAP DuckDB files."""

import os
import select
import subprocess
import sys
import time
from contextlib import ExitStack, closing
from pathlib import Path

import duckdb
import pytest

from kap_triage import database

REPO_ROOT = Path(__file__).resolve().parents[1]
PROCESS_TIMEOUT = 20  # generous for loaded CI runners; the tests finish in about a second
OPERATIONAL_TABLES = {'new_business', 'disclosures', 'daily_bars', 'symbol_sectors'}


@pytest.fixture(params=[database.open_writer, database.open_reader], ids=['writer', 'reader'])
def open_database(request):
    return request.param


def child_args(script, path, *args):
    return [sys.executable, '-B', '-c', script, str(path), *map(str, args)]


def child_options(tmp_path):
    env = os.environ.copy()
    env['KAP_DATA_DIR'] = str(tmp_path)
    return {'cwd': REPO_ROOT, 'env': env, 'text': True}


def reap_child(child):
    try:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=PROCESS_TIMEOUT)
    finally:
        for pipe in (child.stdin, child.stdout, child.stderr):
            if pipe is not None and not pipe.closed:
                pipe.close()


def test_missing_database_is_not_created(tmp_path, open_database):
    path = tmp_path / 'kap.duckdb'

    with pytest.raises(database.DatabaseUnavailable) as exc:
        open_database(str(path))

    assert exc.value.reason == 'missing'
    assert not path.exists()


@pytest.mark.parametrize('content', [b'', b'this is not a DuckDB file\x00\xff'], ids=['zero-byte', 'garbage'])
def test_invalid_file_is_unreadable_and_unchanged(tmp_path, open_database, content):
    path = tmp_path / 'kap.duckdb'
    path.write_bytes(content)

    with pytest.raises(database.DatabaseUnavailable) as exc:
        open_database(str(path))

    assert exc.value.reason == 'unreadable'
    assert path.read_bytes() == content


def test_uninitialized_database_releases_its_lock(tmp_path, open_database):
    path = tmp_path / 'kap.duckdb'
    with closing(duckdb.connect(str(path))) as con:
        con.execute('CREATE TABLE unrelated (id INTEGER)')

    with pytest.raises(database.DatabaseUnavailable) as exc:
        open_database(str(path))

    assert exc.value.reason == 'uninitialized'
    child = subprocess.run(
        child_args(
            """
import sys
import duckdb

with duckdb.connect(sys.argv[1], read_only=False) as con:
    con.execute('INSERT INTO unrelated VALUES (1)')
""",
            path,
        ),
        **child_options(tmp_path),
        capture_output=True,
        timeout=PROCESS_TIMEOUT,
    )
    assert child.returncode == 0, child.stderr


def test_init_creates_core_tables_and_check_reports_counts(tmp_path):
    path = str(tmp_path / 'kap.duckdb')

    assert database.init_db(path) == path
    with closing(database.open_reader(path)) as con:
        assert database.tables(con) == OPERATIONAL_TABLES
    ok, message = database.check(path)
    assert ok is True
    assert 'database empty' in message
    assert 'new_business=0 disclosures=0' in message

    with closing(database.open_writer(path)) as con:
        assert database.tables(con) == OPERATIONAL_TABLES
        con.execute("INSERT INTO disclosures (news_id) VALUES ('synthetic-1')")
    ok, message = database.check(path)
    assert ok is True
    assert 'database ok' in message
    assert 'new_business=0 disclosures=1' in message


@pytest.mark.parametrize('initialized', [True, False], ids=['database', 'arbitrary-file'])
def test_init_refuses_existing_file_without_changing_it(tmp_path, initialized):
    path = tmp_path / 'kap.duckdb'
    if initialized:
        database.init_db(str(path))
    else:
        path.write_bytes(b'existing file')
    original_bytes = path.read_bytes()
    original_mtime = path.stat().st_mtime_ns

    with pytest.raises(database.DatabaseExists):
        database.init_db(str(path))

    assert path.read_bytes() == original_bytes
    assert path.stat().st_mtime_ns == original_mtime
    assert not list(tmp_path.glob('.kap.duckdb.init-*'))


def test_init_refuses_orphaned_wal(tmp_path):
    path = tmp_path / 'kap.duckdb'
    wal = path.with_suffix('.duckdb.wal')
    wal.write_bytes(b'synthetic orphaned WAL')

    with pytest.raises(database.DatabaseExists):
        database.init_db(str(path))

    assert wal.read_bytes() == b'synthetic orphaned WAL'
    assert not path.exists()


def test_concurrent_init_publishes_exactly_one_database(tmp_path):
    path = tmp_path / 'kap.duckdb'
    barrier = tmp_path / 'start'
    script = """
import sys
import time
from pathlib import Path

from kap_triage.database import DatabaseExists, init_db

path, barrier, ready, timeout = sys.argv[1:]
Path(ready).touch()
deadline = time.monotonic() + float(timeout)
while not Path(barrier).exists():
    if time.monotonic() >= deadline:
        raise TimeoutError('init start barrier was not released')
    time.sleep(0.01)

try:
    init_db(path)
except DatabaseExists:
    print('EXISTS')
else:
    print('OK')
"""
    with ExitStack() as cleanup:
        children = []
        ready_files = [tmp_path / f'ready-{index}' for index in range(6)]
        for ready in ready_files:
            child = subprocess.Popen(
                child_args(script, path, barrier, ready, PROCESS_TIMEOUT),
                **child_options(tmp_path),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            cleanup.callback(reap_child, child)
            children.append(child)
        deadline = time.monotonic() + PROCESS_TIMEOUT
        while not all(ready.exists() for ready in ready_files):
            assert time.monotonic() < deadline, 'init children did not reach the start barrier'
            time.sleep(0.01)
        barrier.touch()
        outcomes = []
        for child in children:
            stdout, stderr = child.communicate(timeout=PROCESS_TIMEOUT)
            assert child.returncode == 0, stderr
            outcomes.append(stdout.strip())

    assert sorted(outcomes) == ['EXISTS'] * 5 + ['OK']
    with closing(database.open_reader(str(path))) as con:
        assert database.tables(con) == OPERATIONAL_TABLES
    assert not list(tmp_path.glob('.kap.duckdb.init-*'))


def test_cross_process_writer_lock_is_reported_and_released(tmp_path):
    path = str(tmp_path / 'kap.duckdb')
    database.init_db(path)
    script = """
import sys
import duckdb

with duckdb.connect(sys.argv[1], read_only=False):
    print('ready', flush=True)
    sys.stdin.read()
"""
    with ExitStack() as cleanup:
        child = subprocess.Popen(
            child_args(script, path),
            **child_options(tmp_path),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        cleanup.callback(reap_child, child)
        ready, _, _ = select.select([child.stdout], [], [], PROCESS_TIMEOUT)
        assert ready, 'child did not signal that it acquired the database lock'
        assert os.read(child.stdout.fileno(), 64) == b'ready\n'

        with pytest.raises(database.DatabaseLocked):
            database.open_writer(path)
        with pytest.raises(database.DatabaseLocked):
            database.open_reader(path)
        ok, message = database.check(path)
        assert ok is False
        assert message.startswith('database locked')

        _, stderr = child.communicate(input='', timeout=PROCESS_TIMEOUT)
        assert child.returncode == 0, stderr

    with closing(database.open_writer(path)) as con:
        assert database.tables(con) == OPERATIONAL_TABLES


def test_reader_and_writer_recover_committed_row_from_crash_wal(tmp_path):
    path = tmp_path / 'kap.duckdb'
    child = subprocess.run(
        child_args(
            """
import os
import sys

from kap_triage.database import init_db, open_writer

path = sys.argv[1]
init_db(path)
con = open_writer(path)
con.execute("SET checkpoint_threshold='1GB'")
con.execute('CHECKPOINT')
con.execute("INSERT INTO disclosures (news_id) VALUES ('crash-row')")
os._exit(0)
""",
            path,
        ),
        **child_options(tmp_path),
        capture_output=True,
        timeout=PROCESS_TIMEOUT,
    )
    assert child.returncode == 0, child.stderr
    assert path.with_suffix('.duckdb.wal').stat().st_size > 0

    with closing(database.open_reader(str(path))) as con:
        assert con.execute('SELECT news_id FROM disclosures').fetchall() == [('crash-row',)]
    with closing(database.open_writer(str(path))) as con:
        assert con.execute('SELECT news_id FROM disclosures').fetchall() == [('crash-row',)]


def test_writer_rejects_file_replaced_during_connect(tmp_path, monkeypatch):
    path = tmp_path / 'kap.duckdb'
    moved = tmp_path / 'moved.duckdb'
    database.init_db(str(path))
    real_connect = duckdb.connect

    def replace_before_connect(db_path, **kwargs):
        os.replace(path, moved)
        return real_connect(db_path, **kwargs)

    monkeypatch.setattr(database.duckdb, 'connect', replace_before_connect)
    with pytest.raises(database.DatabaseUnavailable) as exc:
        database.open_writer(str(path))

    assert exc.value.reason == 'replaced'
    assert 'no pull was claimed' in str(exc.value)
    with closing(real_connect(str(moved), read_only=True)) as con:
        assert set(database.CORE_TABLES) <= database.tables(con)
    with closing(real_connect(str(path), read_only=True)) as con:
        assert con.execute('SELECT table_name FROM duckdb_tables()').fetchall() == []
    assert not list(tmp_path.glob('kap.duckdb.wal.guard-*'))


def test_writer_rejects_file_unlinked_during_connect(tmp_path, monkeypatch):
    path = tmp_path / 'kap.duckdb'
    database.init_db(str(path))
    real_connect = duckdb.connect

    def unlink_before_connect(db_path, **kwargs):
        path.unlink()
        path.with_suffix('.duckdb.wal').unlink(missing_ok=True)
        return real_connect(db_path, **kwargs)

    monkeypatch.setattr(database.duckdb, 'connect', unlink_before_connect)
    with pytest.raises(database.DatabaseUnavailable) as exc:
        database.open_writer(str(path))

    assert exc.value.reason in {'replaced', 'uninitialized'}
    if exc.value.reason == 'uninitialized':
        msg = str(exc.value)
        assert '*.wal.guard-*' in msg
        assert 'docs/runbook.md' in msg
    with closing(real_connect(str(path), read_only=True)) as con:
        assert con.execute('SELECT table_name FROM duckdb_tables()').fetchall() == []
    assert not list(tmp_path.glob('kap.duckdb.wal.guard-*'))


def test_vanish_race_with_inode_reuse_preserves_crash_wal_guard_and_recovers(tmp_path, monkeypatch):
    import shutil

    path = tmp_path / 'kap.duckdb'
    wal = make_crash_wal_db(tmp_path, path, 'committed-inode-reuse-row')
    wal_bytes = wal.read_bytes()
    backup = tmp_path / 'original_backup.duckdb'
    shutil.copyfile(path, backup)

    before_id = database._identity(os.stat(path))
    real_identity = database._identity
    real_connect = duckdb.connect
    reused_map = {}

    monkeypatch.setattr(database, '_identity', lambda st: reused_map.get(real_identity(st), real_identity(st)))

    def unlink_with_reused_inode(db_path, **kwargs):
        path.unlink()
        con = real_connect(db_path, **kwargs)
        new_id = real_identity(os.stat(db_path))
        reused_map[new_id] = before_id
        return con

    monkeypatch.setattr(database.duckdb, 'connect', unlink_with_reused_inode)
    with pytest.raises(database.DatabaseUnavailable) as caught:
        database.open_writer(str(path))

    assert caught.value.reason == 'uninitialized'
    msg = str(caught.value)
    guards = sorted(tmp_path.glob('kap.duckdb.wal.guard-*'))
    assert len(guards) == 1
    guard = guards[0]
    assert 'committed WAL preserved at' in msg and str(guard) in msg
    assert '*.wal.guard-*' in msg and 'docs/runbook.md' in msg
    assert guard.read_bytes() == wal_bytes
    assert not wal.exists()

    with closing(real_connect(str(path), read_only=True)) as con:
        assert con.execute('SELECT table_name FROM duckdb_tables()').fetchall() == []

    monkeypatch.undo()
    path.unlink()
    os.rename(backup, path)
    os.link(guard, wal)
    with closing(database.open_reader(str(path))) as con:
        assert con.execute('SELECT news_id FROM disclosures').fetchall() == [('committed-inode-reuse-row',)]


def test_cli_run_checks_and_initializes_database(tmp_path, monkeypatch):
    path = tmp_path / 'kap.duckdb'
    monkeypatch.setattr(database, 'default_path', lambda: str(path))

    assert database.run(['--check']) == 1
    assert not path.exists()
    assert database.run([]) == 0
    assert path.is_file()
    assert database.run([]) == 1
    assert database.run(['--check']) == 0


def test_cli_main_exits_with_run_status(tmp_path, monkeypatch):
    path = tmp_path / 'kap.duckdb'
    monkeypatch.setattr(database, 'default_path', lambda: str(path))

    with pytest.raises(SystemExit) as created:
        database.main([])
    assert created.value.code == 0

    with pytest.raises(SystemExit) as exists:
        database.main([])
    assert exists.value.code == 1


def test_directory_is_unreadable(tmp_path, open_database):
    path = tmp_path / 'kap.duckdb'
    path.mkdir()

    with pytest.raises(database.DatabaseUnavailable) as exc:
        open_database(str(path))

    assert exc.value.reason == 'unreadable'


def test_lock_words_in_a_path_are_not_a_lock(tmp_path, open_database):
    """Only DuckDB's lock diagnostic is lock contention; the same words in a path are an ordinary failure."""
    folder = tmp_path / 'Could not set lock on file'
    folder.mkdir()
    path = folder / 'kap.duckdb'
    path.write_bytes(b'not a duckdb file')
    with pytest.raises(database.DatabaseUnavailable) as caught:
        open_database(str(path))
    assert caught.value.reason == 'unreadable'
    assert not database.is_lock_error(
        duckdb.IOException(f'IO Error: Cannot open file "{folder}/x": Could not set lock')
    )


def test_writer_rejects_another_initialized_database_swapped_in(tmp_path, monkeypatch):
    """The 'replaced' check alone (not the table check) catches a swap to another initialized database."""
    path = tmp_path / 'kap.duckdb'
    database.init_db(str(path))
    other = Path(database.init_db(str(tmp_path / 'other.duckdb')))
    other_bytes = other.read_bytes()
    real_connect = duckdb.connect

    def swap_before_connect(db_path, **kwargs):
        os.replace(other, db_path)
        return real_connect(db_path, **kwargs)

    monkeypatch.setattr(database.duckdb, 'connect', swap_before_connect)
    with pytest.raises(database.DatabaseUnavailable) as caught:
        database.open_writer(str(path))
    assert caught.value.reason == 'replaced'
    assert path.read_bytes() == other_bytes
    assert not list(tmp_path.glob('kap.duckdb.wal.guard-*'))


def test_init_refuses_wal_that_appears_while_building(tmp_path, monkeypatch):
    path = tmp_path / 'kap.duckdb'
    wal = tmp_path / 'kap.duckdb.wal'
    real_connect = duckdb.connect

    def connect_then_wal_appears(db_path, **kwargs):
        con = real_connect(db_path, **kwargs)
        wal.write_bytes(b'synthetic wal')
        return con

    monkeypatch.setattr(database.duckdb, 'connect', connect_then_wal_appears)
    with pytest.raises(database.DatabaseExists, match='appeared'):
        database.init_db(str(path))
    assert not path.exists()
    assert wal.read_bytes() == b'synthetic wal'
    assert not list(tmp_path.glob('.kap.duckdb.init-*'))


# --- Phase 3A revision 2: hardened open, WAL guard, ABA protection, and maintenance coordination ---


def make_crash_wal_db(tmp_path, path, row_id='crash-row'):
    """Create an initialized database with a committed row held only in an uncheckpointed crash WAL."""
    child = subprocess.run(
        child_args(
            """
import os
import sys

from kap_triage.database import init_db, open_writer

path, row_id = sys.argv[1], sys.argv[2]
init_db(path)
con = open_writer(path)
con.execute("SET checkpoint_threshold='1GB'")
con.execute('CHECKPOINT')
con.execute('INSERT INTO disclosures (news_id) VALUES (?)', (row_id,))
os._exit(0)
""",
            path,
            row_id,
        ),
        **child_options(tmp_path),
        capture_output=True,
        timeout=PROCESS_TIMEOUT,
    )
    assert child.returncode == 0, child.stderr
    wal = Path(str(path) + '.wal')
    assert wal.exists() and wal.stat().st_size > 0
    return wal


def assert_child_cannot_lock(tmp_path, path):
    child = subprocess.run(
        child_args(
            """
import sys
import duckdb

duckdb.connect(sys.argv[1], read_only=False).close()
""",
            path,
        ),
        **child_options(tmp_path),
        capture_output=True,
        timeout=PROCESS_TIMEOUT,
    )
    assert child.returncode != 0
    assert 'Could not set lock on file' in child.stderr


def test_vanish_race_with_crash_wal_preserves_guard_and_recovers(tmp_path, monkeypatch):
    path = tmp_path / 'kap.duckdb'
    wal = make_crash_wal_db(tmp_path, path, 'committed-crash-row')
    wal_bytes = wal.read_bytes()
    moved = tmp_path / 'moved.duckdb'
    real_connect = duckdb.connect

    def rename_away_before_connect(db_path, **kwargs):
        os.rename(path, moved)
        return real_connect(db_path, **kwargs)

    monkeypatch.setattr(database.duckdb, 'connect', rename_away_before_connect)
    with pytest.raises(database.DatabaseUnavailable) as caught:
        database.open_writer(str(path))

    assert caught.value.reason == 'replaced'
    guards = sorted(tmp_path.glob('kap.duckdb.wal.guard-*'))
    assert len(guards) == 1
    guard = guards[0]
    assert str(guard) in str(caught.value)
    assert 'committed WAL preserved at' in str(caught.value)
    assert guard.read_bytes() == wal_bytes
    assert not wal.exists()

    # The blank file stays on disk and was never written to.
    with closing(real_connect(str(path), read_only=True)) as con:
        assert con.execute('SELECT table_name FROM duckdb_tables()').fetchall() == []

    # Manual recovery restores the committed row.
    monkeypatch.undo()
    path.unlink()
    os.rename(moved, path)
    os.link(guard, wal)
    with closing(database.open_reader(str(path))) as con:
        assert con.execute('SELECT news_id FROM disclosures').fetchall() == [('committed-crash-row',)]


def test_guard_kept_when_connect_raises_after_deleting_wal(tmp_path, monkeypatch):
    path = tmp_path / 'kap.duckdb'
    wal = make_crash_wal_db(tmp_path, path, 'committed-before-connect-error')
    wal_bytes = wal.read_bytes()
    moved = tmp_path / 'moved.duckdb'
    real_connect = duckdb.connect

    def vanish_connect_then_fail(db_path, **kwargs):
        os.rename(path, moved)
        con = real_connect(db_path, **kwargs)
        con.close()
        raise duckdb.IOException('IO Error: synthetic failure')

    monkeypatch.setattr(database.duckdb, 'connect', vanish_connect_then_fail)
    with pytest.raises(database.DatabaseUnavailable) as caught:
        database.open_writer(str(path))

    assert caught.value.reason == 'unreadable'
    guards = sorted(tmp_path.glob('kap.duckdb.wal.guard-*'))
    assert len(guards) == 1
    guard = guards[0]
    assert str(guard) in str(caught.value)
    assert 'committed WAL preserved at' in str(caught.value)
    assert guard.read_bytes() == wal_bytes
    assert not wal.exists()

    monkeypatch.undo()
    path.unlink()
    os.rename(moved, path)
    os.link(guard, wal)
    with closing(database.open_reader(str(path))) as con:
        assert con.execute('SELECT news_id FROM disclosures').fetchall() == [('committed-before-connect-error',)]


def test_guard_under_concurrent_append_and_checkpoint_vanish_race(tmp_path, monkeypatch):
    path = tmp_path / 'kap.duckdb'
    moved = tmp_path / 'moved.duckdb'
    database.init_db(str(path))
    script = """
import sys
import duckdb

con = duckdb.connect(sys.argv[1], read_only=False)
con.execute("SET checkpoint_threshold='1GB'")
con.execute('CHECKPOINT')
con.execute("INSERT INTO disclosures (news_id) VALUES ('r1')")
print('ready', flush=True)
if sys.stdin.readline().strip() == 'go':
    con.execute("INSERT INTO disclosures (news_id) VALUES ('r2')")
    con.execute('CHECKPOINT')
    con.close()
    print('done', flush=True)
"""
    real_connect = duckdb.connect
    with ExitStack() as cleanup:
        child = subprocess.Popen(
            child_args(script, path),
            **child_options(tmp_path),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        cleanup.callback(reap_child, child)
        ready, _, _ = select.select([child.stdout], [], [], PROCESS_TIMEOUT)
        assert ready, 'child writer did not reach ready state'
        assert child.stdout.readline().strip() == 'ready'

        def rename_before_connect(db_path, **kwargs):
            os.rename(path, moved)
            return real_connect(db_path, **kwargs)

        monkeypatch.setattr(database.duckdb, 'connect', rename_before_connect)
        with pytest.raises(database.DatabaseUnavailable) as caught:
            database.open_writer(str(path))
        assert caught.value.reason == 'replaced'
        guards = sorted(tmp_path.glob('kap.duckdb.wal.guard-*'))
        assert len(guards) == 1

        stdout, stderr = child.communicate(input='go\n', timeout=PROCESS_TIMEOUT)
        assert child.returncode == 0, stderr
        assert stdout.strip() == 'done'

    with closing(real_connect(str(moved), read_only=True)) as con:
        assert sorted(r[0] for r in con.execute('SELECT news_id FROM disclosures').fetchall()) == ['r1', 'r2']
    with closing(real_connect(str(path), read_only=True)) as con:
        assert con.execute('SELECT table_name FROM duckdb_tables()').fetchall() == []
    assert guards[0].exists()


def test_guard_removed_on_lock_contention_without_disturbing_live_writer(tmp_path):
    path = tmp_path / 'kap.duckdb'
    database.init_db(str(path))
    script = """
import sys
import duckdb

con = duckdb.connect(sys.argv[1], read_only=False)
con.execute("SET checkpoint_threshold='1GB'")
con.execute('CHECKPOINT')
con.execute("INSERT INTO disclosures (news_id) VALUES ('r1')")
print('ready', flush=True)
if sys.stdin.readline().strip() == 'go':
    con.execute("INSERT INTO disclosures (news_id) VALUES ('r2')")
    con.execute('CHECKPOINT')
    con.close()
    print('done', flush=True)
"""
    with ExitStack() as cleanup:
        child = subprocess.Popen(
            child_args(script, path),
            **child_options(tmp_path),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        cleanup.callback(reap_child, child)
        ready, _, _ = select.select([child.stdout], [], [], PROCESS_TIMEOUT)
        assert ready, 'child writer did not reach ready state'
        assert child.stdout.readline().strip() == 'ready'

        wal = Path(str(path) + '.wal')
        wal_inode_before = wal.lstat().st_ino
        wal_bytes_before = wal.read_bytes()

        with pytest.raises(database.DatabaseLocked):
            database.open_writer(str(path))

        assert not list(tmp_path.glob('kap.duckdb.wal.guard-*'))
        assert wal.lstat().st_ino == wal_inode_before
        assert wal.read_bytes() == wal_bytes_before

        stdout, stderr = child.communicate(input='go\n', timeout=PROCESS_TIMEOUT)
        assert child.returncode == 0, stderr
        assert stdout.strip() == 'done'

    with closing(database.open_reader(str(path))) as con:
        assert sorted(r[0] for r in con.execute('SELECT news_id FROM disclosures').fetchall()) == ['r1', 'r2']


def test_aba_swap_during_connect_is_rejected_without_mutating_swapped_db(tmp_path, monkeypatch):
    a = tmp_path / 'kap.duckdb'
    a_saved = tmp_path / 'a_saved.duckdb'
    b_dir = tmp_path / 'b_src'
    b_dir.mkdir()
    b = b_dir / 'kap.duckdb'
    b_saved = tmp_path / 'b_saved.duckdb'
    b_wal_saved = tmp_path / 'b_saved.duckdb.wal'

    database.init_db(str(a))
    b_wal = make_crash_wal_db(b_dir, b, 'row-B-wal')
    b_bytes_before = b.read_bytes()
    b_wal_bytes_before = b_wal.read_bytes()
    real_connect = duckdb.connect

    def aba_connect(db_path, **kwargs):
        os.rename(a, a_saved)
        os.rename(b, a)
        os.rename(b_wal, Path(str(a) + '.wal'))
        con = real_connect(db_path, **kwargs)
        os.rename(a, b_saved)
        os.rename(Path(str(a) + '.wal'), b_wal_saved)
        os.rename(a_saved, a)
        return con

    monkeypatch.setattr(database.duckdb, 'connect', aba_connect)
    with pytest.raises(database.DatabaseUnavailable) as caught:
        database.open_writer(str(a))

    assert caught.value.reason == 'replaced'
    monkeypatch.undo()
    assert b_saved.read_bytes() == b_bytes_before
    assert b_wal_saved.read_bytes() == b_wal_bytes_before
    with closing(database.open_reader(str(a))) as con:
        assert con.execute('SELECT count(*) FROM disclosures').fetchone() == (0,)


def test_multiple_connections_in_same_process_rules(tmp_path, monkeypatch):
    # (a) Existing in-process connection to the same database raises 'unreadable' with "already open" detail
    # and does not disturb the existing connection or its lock.
    a = tmp_path / 'kap.duckdb'
    database.init_db(str(a))
    with closing(duckdb.connect(str(a), read_only=False)) as existing:
        with pytest.raises(database.DatabaseUnavailable) as caught:
            database.open_writer(str(a))
        assert caught.value.reason == 'unreadable'
        assert 'this process already has the database open' in str(caught.value)
        existing.execute("INSERT INTO disclosures (news_id) VALUES ('still-works')")
        assert existing.execute('SELECT news_id FROM disclosures').fetchall() == [('still-works',)]
        assert_child_cannot_lock(tmp_path, a)
    database.release_coordination()

    # (b) With an in-process connection to another database B, ABA swap via B is detected as 'replaced'.
    b = tmp_path / 'other.duckdb'
    database.init_db(str(b))
    a_saved = tmp_path / 'a_saved.duckdb'
    b_saved = tmp_path / 'b_saved.duckdb'
    real_connect = duckdb.connect
    with closing(duckdb.connect(str(b), read_only=False)):

        def aba_via_b(db_path, **kwargs):
            os.rename(a, a_saved)
            os.rename(b, a)
            con = real_connect(db_path, **kwargs)
            os.rename(a, b_saved)
            os.rename(a_saved, a)
            return con

        monkeypatch.setattr(database.duckdb, 'connect', aba_via_b)
        with pytest.raises(database.DatabaseUnavailable) as caught:
            database.open_writer(str(a))
        assert caught.value.reason == 'replaced'
    monkeypatch.undo()
    database.release_coordination()

    # (c) A read-only connection elsewhere in the process to an unrelated file does not disturb open_writer.
    c_path = tmp_path / 'unrelated.duckdb'
    database.init_db(str(c_path))
    with closing(database.open_reader(str(c_path))):
        with closing(database.open_writer(str(a))) as con:
            assert con.execute('SELECT news_id FROM disclosures').fetchall() == [('still-works',)]


def test_directory_symlink_retarget_before_connect_never_touches_new_target(tmp_path, monkeypatch):
    dir_a = tmp_path / 'dirA'
    dir_b = tmp_path / 'dirB'
    dir_a.mkdir()
    dir_b.mkdir()
    database.init_db(str(dir_a / 'kap.duckdb'))
    wal_b = dir_b / 'kap.duckdb.wal'
    wal_b_bytes = b'synthetic-dirB-orphan-wal'
    wal_b.write_bytes(wal_b_bytes)

    data_link = tmp_path / 'data'
    os.symlink(dir_a, data_link)
    logical_db = data_link / 'kap.duckdb'
    seen_connect_paths = []
    real_connect = duckdb.connect

    def retarget_before_connect(db_path, **kwargs):
        seen_connect_paths.append(db_path)
        tmp_link = tmp_path / 'data.new'
        os.symlink(dir_b, tmp_link)
        os.replace(tmp_link, data_link)
        return real_connect(db_path, **kwargs)

    monkeypatch.setattr(database.duckdb, 'connect', retarget_before_connect)
    with pytest.raises(database.DatabaseUnavailable) as caught:
        database.open_writer(str(logical_db))

    assert caught.value.reason == 'replaced'
    assert seen_connect_paths == [os.path.realpath(str(dir_a / 'kap.duckdb'))]
    assert not (dir_b / 'kap.duckdb').exists()
    assert wal_b.read_bytes() == wal_b_bytes


def test_lock_remains_held_after_open_writer_and_require_identity(tmp_path):
    path = tmp_path / 'kap.duckdb'
    database.init_db(str(path))
    con, held = database.open_writer_identity(str(path))
    try:
        assert_child_cannot_lock(tmp_path, path)
        database.require_identity(held)
        assert_child_cannot_lock(tmp_path, path)
    finally:
        con.close()


def test_guard_cleanup_on_normal_open_with_and_without_crash_wal(tmp_path):
    clean = tmp_path / 'clean.duckdb'
    database.init_db(str(clean))
    with closing(database.open_writer(str(clean))) as con:
        assert database.tables(con) == OPERATIONAL_TABLES
    assert not list(tmp_path.glob('clean.duckdb.wal.guard-*'))
    database.release_coordination()

    crashed = tmp_path / 'crashed.duckdb'
    make_crash_wal_db(tmp_path, crashed, 'recovered-after-guard')
    with closing(database.open_writer(str(crashed))) as con:
        assert con.execute('SELECT news_id FROM disclosures').fetchall() == [('recovered-after-guard',)]
    assert not list(tmp_path.glob('crashed.duckdb.wal.guard-*'))


def test_reader_vanish_race_reports_missing_and_preserves_wal(tmp_path, monkeypatch):
    path = tmp_path / 'kap.duckdb'
    wal = make_crash_wal_db(tmp_path, path, 'reader-vanish-row')
    wal_bytes = wal.read_bytes()
    real_connect = duckdb.connect

    def unlink_db_before_connect(db_path, **kwargs):
        path.unlink()
        return real_connect(db_path, **kwargs)

    monkeypatch.setattr(database.duckdb, 'connect', unlink_db_before_connect)
    with pytest.raises(database.DatabaseUnavailable) as caught:
        database.open_reader(str(path))

    assert caught.value.reason == 'missing'
    assert not path.exists()
    assert wal.read_bytes() == wal_bytes


def test_held_identities_fallback_when_dev_fd_unavailable(tmp_path, monkeypatch):
    real_listdir = os.listdir

    def fail_dev_fd(target):
        if target == '/dev/fd':
            raise OSError('simulated /dev/fd unavailable')
        return real_listdir(target)

    monkeypatch.setattr(database.os, 'listdir', fail_dev_fd)

    a = tmp_path / 'kap.duckdb'
    b = tmp_path / 'other.duckdb'
    a_saved = tmp_path / 'a_saved.duckdb'
    b_saved = tmp_path / 'b_saved.duckdb'
    database.init_db(str(a))
    database.init_db(str(b))

    with closing(database.open_writer(str(a))) as con:
        assert database.file_identity(str(a)) in database.held_identities()
        assert database.tables(con) == OPERATIONAL_TABLES
    database.release_coordination()

    real_connect = duckdb.connect

    def aba_connect(db_path, **kwargs):
        os.rename(a, a_saved)
        os.rename(b, a)
        con = real_connect(db_path, **kwargs)
        os.rename(a, b_saved)
        os.rename(a_saved, a)
        return con

    monkeypatch.setattr(database.duckdb, 'connect', aba_connect)
    with pytest.raises(database.DatabaseUnavailable) as caught:
        database.open_writer(str(a))
    assert caught.value.reason == 'replaced'


def test_maintenance_on_waits_for_cooperating_writer_and_succeeds_after_exit(tmp_path):
    path = tmp_path / 'kap.duckdb'
    database.init_db(str(path))
    script = """
import sys
from kap_triage.database import open_writer

con = open_writer(sys.argv[1])
print('ready', flush=True)
sys.stdin.read()
con.close()
"""
    with ExitStack() as cleanup:
        child = subprocess.Popen(
            child_args(script, path),
            **child_options(tmp_path),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        cleanup.callback(reap_child, child)
        ready, _, _ = select.select([child.stdout], [], [], PROCESS_TIMEOUT)
        assert ready, 'cooperating writer child did not become ready'
        assert child.stdout.readline().strip() == 'ready'

        code, msg = database.maintenance_on(str(path), wait=0.25)
        assert code == 1
        assert 'timed out after 0.25s' in msg
        assert not Path(database.maintenance_path(os.path.realpath(str(path)))).exists()

        _, stderr = child.communicate(input='', timeout=PROCESS_TIMEOUT)
        assert child.returncode == 0, stderr

    code, msg = database.maintenance_on(str(path), wait=2.0)
    assert code == 0, msg
    assert Path(database.maintenance_path(os.path.realpath(str(path)))).exists()
    # Calling `on` again while active reports it and exits 0.
    code2, msg2 = database.maintenance_on(str(path), wait=1.0)
    assert code2 == 0
    assert 'already on' in msg2


def test_maintenance_on_detects_non_cooperating_writer_and_keeps_marker(tmp_path):
    path = tmp_path / 'kap.duckdb'
    database.init_db(str(path))
    script = """
import sys
import duckdb

with duckdb.connect(sys.argv[1], read_only=False):
    print('ready', flush=True)
    sys.stdin.read()
"""
    with ExitStack() as cleanup:
        child = subprocess.Popen(
            child_args(script, path),
            **child_options(tmp_path),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        cleanup.callback(reap_child, child)
        ready, _, _ = select.select([child.stdout], [], [], PROCESS_TIMEOUT)
        assert ready, 'non-cooperating writer child did not acquire lock'
        assert child.stdout.readline().strip() == 'ready'

        code, msg = database.maintenance_on(str(path), wait=1.0)
        assert code == 1
        assert f'PID {child.pid}' in msg
        assert 'stop it before changing the database' in msg
        assert Path(database.maintenance_path(os.path.realpath(str(path)))).exists()

        _, stderr = child.communicate(input='', timeout=PROCESS_TIMEOUT)
        assert child.returncode == 0, stderr


def test_maintenance_on_retry_reprobes_and_override_cannot_bypass_identified_writer(tmp_path, monkeypatch, capsys):
    """Regression: a retry while the marker exists must probe again, not report success."""
    path = tmp_path / 'kap.duckdb'
    database.init_db(str(path))
    marker = Path(database.maintenance_path(os.path.realpath(str(path))))
    script = """
import sys
import duckdb

with duckdb.connect(sys.argv[1], read_only=False):
    print('ready', flush=True)
    sys.stdin.read()
"""
    with ExitStack() as cleanup:
        child = subprocess.Popen(
            child_args(script, path),
            **child_options(tmp_path),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        cleanup.callback(reap_child, child)
        ready, _, _ = select.select([child.stdout], [], [], PROCESS_TIMEOUT)
        assert ready, 'non-cooperating writer child did not acquire lock'
        assert child.stdout.readline().strip() == 'ready'

        first = database.maintenance_on(str(path), wait=1.0)
        retry = database.maintenance_on(str(path), wait=1.0)
        forced = database.maintenance_on(str(path), wait=1.0, allow_unprobed=True)
        for code, msg in (first, retry, forced):
            assert code == 1, msg
            assert f'PID {child.pid}' in msg
            assert 'no option overrides this' in msg
            assert 'Safe to move' not in msg
        assert marker.exists()
        monkeypatch.setattr(database, 'default_path', lambda: str(path))
        assert database.run_maintenance(['on', '--wait', '1', '--allow-unprobed']) == 1
        assert 'no option overrides this' in capsys.readouterr().err

        _, stderr = child.communicate(input='', timeout=PROCESS_TIMEOUT)
        assert child.returncode == 0, stderr

    code, msg = database.maintenance_on(str(path), wait=1.0)
    assert code == 0, msg
    assert 'already on' in msg and 'Safe to move' in msg


def _fake_probe_run(returncode=None, stderr='', raises=None):
    real_run = subprocess.run

    def fake_run(args, *a, **kw):
        if isinstance(args, list) and database._PROBE_LOCK_SCRIPT in args:
            if raises is not None:
                raise raises
            return subprocess.CompletedProcess(args, returncode, stdout='', stderr=stderr)
        return real_run(args, *a, **kw)

    return fake_run


@pytest.mark.parametrize(
    'fake',
    [
        dict(returncode=5, stderr='IO Error: Conflicting lock (new wording this code does not recognise)'),
        dict(returncode=1, stderr='Traceback (most recent call last):'),
        dict(raises=subprocess.TimeoutExpired(cmd='probe', timeout=20)),
    ],
    ids=['unrecognised-error', 'crash', 'timeout'],
)
def test_maintenance_on_inconclusive_probe_refuses_unless_override(tmp_path, monkeypatch, fake):
    path = tmp_path / 'kap.duckdb'
    database.init_db(str(path))
    marker = Path(database.maintenance_path(os.path.realpath(str(path))))
    monkeypatch.setattr(database.subprocess, 'run', _fake_probe_run(**fake))

    code, msg = database.maintenance_on(str(path), wait=1.0)
    assert code == 1, msg
    assert 'probe was inconclusive' in msg and '--allow-unprobed' in msg
    assert 'Safe to move' not in msg
    assert marker.exists()  # the marker stays: cooperating writers remain blocked

    code, msg = database.maintenance_on(str(path), wait=1.0)  # a plain retry still refuses
    assert code == 1, msg

    code, msg = database.maintenance_on(str(path), wait=1.0, allow_unprobed=True)
    assert code == 0, msg
    assert 'WARNING' in msg and 'inconclusive' in msg and 'Safe to move' not in msg


def test_probe_reports_damaged_database_as_inconclusive_not_clear(tmp_path):
    damaged = tmp_path / 'kap.duckdb'
    damaged.write_bytes(b'not a duckdb database' * 64)
    state, detail = database._probe_external_writer(str(damaged))
    assert state == database.PROBE_INCONCLUSIVE, (state, detail)
    assert detail

    healthy = tmp_path / 'ok' / 'kap.duckdb'
    healthy.parent.mkdir()
    database.init_db(str(healthy))
    assert database._probe_external_writer(str(healthy)) == (database.PROBE_CLEAR, '')
    assert database._probe_external_writer(str(tmp_path / 'absent.duckdb')) == (database.PROBE_CLEAR, '')


def test_maintenance_cli_allow_unprobed_only_with_on(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(database, 'default_path', lambda: str(tmp_path / 'kap.duckdb'))
    for action in ('off', 'status'):
        with pytest.raises(SystemExit) as caught:
            database.run_maintenance([action, '--allow-unprobed'])
        assert caught.value.code == 2
        assert '--allow-unprobed applies to "on" only' in capsys.readouterr().err


def test_maintenance_off_status_check_and_init_db_under_maintenance(tmp_path, monkeypatch):
    real_dir = tmp_path / 'real'
    real_dir.mkdir()
    data_link = tmp_path / 'data'
    os.symlink(real_dir, data_link)
    path = data_link / 'kap.duckdb'

    # Turn maintenance on in an empty prepared folder, then init-db works under maintenance.
    code, msg = database.maintenance_on(str(path), wait=1.0, reason='test-init')
    assert code == 0, msg

    # off refuses while database is missing.
    code, msg = database.maintenance_off(str(path))
    assert code == 1
    assert 'database missing' in msg
    assert Path(database.maintenance_path(os.path.realpath(str(path)))).exists()

    # off refuses while an orphan WAL exists without the database.
    orphan_wal = real_dir / 'kap.duckdb.wal'
    orphan_wal.write_bytes(b'synthetic-orphan-wal')
    code, msg = database.maintenance_off(str(path))
    assert code == 1
    assert 'orphan_wal=present' in msg
    orphan_wal.unlink()

    # init-db is publish-only and succeeds under maintenance.
    assert database.init_db(str(path)) == str(path)

    # Create a synthetic leftover guard file and verify check() reports maintenance, guard name, and canonical path.
    guard = real_dir / 'kap.duckdb.wal.guard-999-deadbeef'
    guard.write_bytes(b'synthetic-guard-secret-not-printed')
    ok, check_text = database.check(str(path))
    assert ok is True
    assert 'maintenance=on' in check_text
    assert f'wal_guards={guard.name}' in check_text
    assert 'synthetic-guard-secret-not-printed' not in check_text
    assert f'canonical={os.path.realpath(str(path))}' in check_text
    guard.unlink()

    # status reports marker line and check output.
    status_code, status_text = database.maintenance_status(str(path))
    assert status_code == 0
    assert 'maintenance: on' in status_text
    assert 'reason=test-init' in status_text
    assert 'database empty' in status_text

    # Writers refuse under maintenance.
    with pytest.raises(database.DatabaseUnavailable) as caught:
        database.open_writer(str(path))
    assert caught.value.reason == 'maintenance'

    # off succeeds on the valid database and clears the marker.
    code, msg = database.maintenance_off(str(path))
    assert code == 0, msg
    assert not Path(database.maintenance_path(os.path.realpath(str(path)))).exists()
    _, status_after = database.maintenance_status(str(path))
    assert 'maintenance: off' in status_after
    assert 'maintenance=off' in status_after

    # Retargeting with --previous clears the old folder's marker too.
    dir_b = tmp_path / 'real_b'
    dir_b.mkdir()
    database.init_db(str(dir_b / 'kap.duckdb'))
    assert database.maintenance_on(str(path), wait=1.0)[0] == 0
    tmp_link = tmp_path / 'data.new'
    os.symlink(dir_b, tmp_link)
    os.replace(tmp_link, data_link)
    code, msg = database.maintenance_off(str(path), previous=str(real_dir))
    assert code == 0, msg
    assert not Path(database.maintenance_path(os.path.realpath(str(real_dir / 'kap.duckdb')))).exists()

    # CLI dispatch via run_maintenance / main.py db-maintenance.
    monkeypatch.setattr(database, 'default_path', lambda: str(path))
    assert database.run_maintenance(['status']) == 0
    cli = subprocess.run(
        [sys.executable, '-B', str(REPO_ROOT / 'main.py'), 'db-maintenance', 'status'],
        cwd=REPO_ROOT,
        env={**os.environ, 'KAP_DATA_DIR': str(data_link)},
        capture_output=True,
        text=True,
        timeout=PROCESS_TIMEOUT,
    )
    assert cli.returncode == 0, cli.stderr
    assert 'maintenance: off' in cli.stdout


def test_prices_and_sectors_load_refuse_under_maintenance(tmp_path, monkeypatch):
    import json

    from kap_triage.collect import prices, sectors

    db = tmp_path / 'kap.duckdb'
    database.init_db(str(db))
    assert database.maintenance_on(str(db), wait=1.0)[0] == 0

    raw_bars = tmp_path / 'raw_bars'
    raw_bars.mkdir()
    monkeypatch.setattr(prices, 'RAW_DIR', str(raw_bars))
    monkeypatch.setattr(prices, 'DB_PATH', str(db))
    monkeypatch.setattr(prices.sys, 'argv', ['prices', '--load'])
    monkeypatch.setattr(prices, 'in_collection_window', lambda now: False)
    with pytest.raises(SystemExit, match='database maintenance'):
        prices.main()

    raw_meta = tmp_path / 'raw_meta'
    raw_meta.mkdir()
    for name in ('symbols', 'sectors'):
        (raw_meta / f'{name}.json').write_text(json.dumps([]), encoding='utf-8')
    monkeypatch.setattr(sectors, 'RAW_DIR', str(raw_meta))
    monkeypatch.setattr(sectors, 'DB_PATH', str(db))
    monkeypatch.setattr(sectors, 'disclosure_symbols', lambda: set())
    monkeypatch.setattr(sectors, 'in_collection_window', lambda now: False)
    monkeypatch.setattr(sys, 'argv', ['sectors', '--load'])
    with pytest.raises(SystemExit, match='database maintenance'):
        sectors.main()


def test_operational_schema_matches_prices_and_sectors_definitions():
    from kap_triage.collect import prices, sectors

    with closing(duckdb.connect(':memory:')) as from_schema_sql, closing(duckdb.connect(':memory:')) as from_modules:
        from_schema_sql.execute(database.SCHEMA_PATH.read_text(encoding='utf-8'))
        from_modules.execute(prices.SCHEMA)
        from_modules.execute(sectors.SCHEMA)

        assert database.tables(from_schema_sql) == OPERATIONAL_TABLES
        for table in ('daily_bars', 'symbol_sectors'):
            left = from_schema_sql.execute(f'DESCRIBE {table}').fetchall()
            right = from_modules.execute(f'DESCRIBE {table}').fetchall()
            assert left == right
            assert any(col[3] == 'PRI' for col in left)


def test_legacy_two_table_database_gains_missing_tables_on_collector_run(tmp_path):
    from tests.pull_test_helpers import run_module, shim_env, write_shim_config

    db_path = tmp_path / 'kap.duckdb'
    with closing(duckdb.connect(str(db_path))) as con:
        con.execute("""
            CREATE TABLE new_business (
                url VARCHAR PRIMARY KEY, sym VARCHAR, date DATE, cur VARCHAR, amount DOUBLE,
                description VARCHAR, per INTEGER, rt DOUBLE, shf_ret DOUBLE, tcmb_ex_rt DOUBLE,
                cum_rt DOUBLE, mar_val_rt DOUBLE, fetched_at TIMESTAMP DEFAULT current_timestamp
            );
            CREATE TABLE disclosures (
                news_id VARCHAR PRIMARY KEY, kap_url VARCHAR, headline VARCHAR, symbol VARCHAR,
                published_at TIMESTAMP, is_update BOOLEAN, is_correction BOOLEAN,
                form_json VARCHAR, aciklama VARCHAR, fetched_at TIMESTAMP DEFAULT current_timestamp
            );
        """)
        con.execute(
            'INSERT INTO new_business (url, sym, date, cur, amount) '
            "VALUES ('https://www.kap.org.tr/Bildirim/100001', 'LEGACY', '2026-10-01', 'TRY', 12345.0)"
        )
        con.execute(
            'INSERT INTO disclosures (news_id, kap_url, symbol, published_at) '
            "VALUES ('legacy-1', 'https://www.kap.org.tr/Bildirim/100001', 'LEGACY', '2026-10-01 09:00:00')"
        )

    with closing(database.open_reader(str(db_path))) as con:
        assert database.tables(con) == set(database.CORE_TABLES)

    cfg = write_shim_config(tmp_path, day='2026-11-09')
    res = run_module(
        'kap_triage.collect.collector',
        ['--start', '2026-11-09', '--end', '2026-11-09'],
        shim_env(tmp_path, cfg),
    )
    assert res.returncode == 0, res.stderr

    with closing(database.open_reader(str(db_path))) as con:
        assert database.tables(con) == OPERATIONAL_TABLES
        assert con.execute('SELECT count(*) FROM daily_bars').fetchone()[0] == 0
        assert con.execute('SELECT count(*) FROM symbol_sectors').fetchone()[0] == 0
        assert con.execute("SELECT sym, amount FROM new_business WHERE url LIKE '%100001'").fetchall() == [
            ('LEGACY', 12345.0)
        ]
        assert con.execute("SELECT news_id FROM disclosures WHERE symbol='LEGACY'").fetchall() == [('legacy-1',)]
        assert con.execute("SELECT news_id FROM disclosures WHERE symbol='SYNT'").fetchall() == [('syn-news-1',)]
