"""kap_triage/collect/prices.py: the checks of the v1 self-test in price_collect.py, on made-up data (no network, no real data)."""

import gzip
import json
from datetime import date, datetime
import duckdb
from kap_triage.collect.prices import SCHEMA, count_jumps, decode, done_symbols, in_collection_window, parse_bars


def test_price_collect():
    bars = [
        {
            'date': '2026-10-01',
            'time': 1,
            'open': 10,
            'high': 11,
            'low': 9,
            'close': 10,
            'volume': 5,
            'totalQuantity': 1,
            'weightedAverage': 10,
        },
        {'date': '2026-10-02', 'time': 2, 'close': 5},
        {'date': '2026-10-03', 'time': 3, 'close': 0},
        {'time': 4, 'close': 7},
    ]
    raw = json.dumps(bars).encode()
    assert decode(raw) == bars and decode(gzip.compress(raw)) == bars
    try:
        decode(b'{"err":"x"}')
        raise AssertionError('dict must be rejected')
    except ValueError:
        pass
    rows = parse_bars('ABC', bars)
    assert len(rows) == 2 and rows[0][1] == date(2026, 10, 1) and rows[0][5] == 10 and rows[1][2] is None
    assert count_jumps(rows) == 1
    assert count_jumps(rows[:1]) == 0
    assert in_collection_window(datetime(2026, 11, 2, 23, 43)) and in_collection_window(datetime(2026, 11, 2, 23, 30))
    assert not in_collection_window(datetime(2026, 11, 2, 23, 29)) and not in_collection_window(
        datetime(2026, 11, 2, 0, 5)
    )
    con = duckdb.connect()
    con.execute(SCHEMA)
    con.executemany('INSERT OR REPLACE INTO daily_bars VALUES (?,?,?,?,?,?,?,?,?,?)', rows + rows)
    assert con.execute('SELECT count(*) FROM daily_bars').fetchall()[0][0] == 2
    con.close()
    man = [
        {'symbol': 'A', 'status': 'ok', 'end': '2026-11-01'},
        {'symbol': 'B', 'status': 'http_503', 'end': '2026-11-01'},
        {'symbol': 'C', 'status': 'ok', 'end': '2026-11-11'},
    ]
    assert done_symbols(man, date(2026, 11, 11)) == {'C'}  # a refresh re-pulls A (older end) and B (failed)
    assert done_symbols(man, date(2026, 11, 1)) == {'A'}  # a resumed pull with the same end skips A


def test_load_never_creates_the_database(monkeypatch, tmp_path):
    import pytest

    from kap_triage.collect import prices

    raw = tmp_path / 'raw_bars'
    raw.mkdir()
    db = tmp_path / 'kap.duckdb'
    monkeypatch.setattr(prices, 'RAW_DIR', str(raw))
    monkeypatch.setattr(prices, 'DB_PATH', str(db))
    monkeypatch.setattr(prices.sys, 'argv', ['prices', '--load'])
    monkeypatch.setattr(prices, 'in_collection_window', lambda now: False)
    with pytest.raises(SystemExit, match='database missing'):
        prices.main()
    assert not db.exists()


def test_pull_refuses_under_maintenance_before_claim(monkeypatch, tmp_path):
    from unittest.mock import Mock

    import pytest

    from kap_triage import database as kapdb
    from kap_triage.collect import prices, pull_guard

    db = tmp_path / 'kap.duckdb'
    kapdb.init_db(str(db))
    with kapdb.open_writer(str(db)) as con:
        con.execute(
            "INSERT INTO disclosures (news_id, symbol, published_at) VALUES ('n1', 'SYN', '2026-11-09 10:00:00')"
        )
    kapdb.release_coordination()
    assert kapdb.maintenance_on(str(db), wait=1.0)[0] == 0

    monkeypatch.setenv('KAP_TOKEN', 'synthetic-test-token')
    monkeypatch.setattr(prices, 'DB_PATH', str(db))
    monkeypatch.setattr(prices, 'RAW_DIR', str(tmp_path / 'raw_bars'))
    monkeypatch.setattr(prices, 'in_collection_window', lambda now: False)
    monkeypatch.setattr(prices.sys, 'argv', ['prices', '--pull', '--yes'])
    claim = Mock()
    monkeypatch.setattr(pull_guard, 'claim', claim)
    monkeypatch.setattr('requests.get', Mock(side_effect=AssertionError('no network in tests')))

    with pytest.raises(SystemExit, match='database maintenance'):
        prices.main()
    claim.assert_not_called()


def _init_price_db(tmp_path, symbols):
    from kap_triage import database as kapdb

    db = tmp_path / 'kap.duckdb'
    kapdb.init_db(str(db))
    with kapdb.open_writer(str(db)) as con:
        for i, sym in enumerate(symbols, 1):
            con.execute(
                'INSERT INTO disclosures (news_id, symbol, published_at) VALUES (?, ?, ?)',
                (f'n-{i}', sym, '2026-11-09 10:00:00'),
            )
    kapdb.release_coordination()
    return db


def test_two_price_pulls_through_barrier_never_request_same_symbol_twice(tmp_path):
    from contextlib import ExitStack
    import subprocess
    import sys

    from tests.pull_test_helpers import (
        PROCESS_TIMEOUT,
        REPO_ROOT,
        read_request_log,
        reap_child,
        shim_env,
        wait_for_file,
        write_shim_config,
    )

    _init_price_db(tmp_path, ['AAA', 'BBB', 'CCC'])
    req_log = tmp_path / 'requests.jsonl'
    barrier = tmp_path / 'start'
    ready_files = [tmp_path / 'ready-0', tmp_path / 'ready-1']
    hold_ready = tmp_path / 'hold-ready'
    hold_release = tmp_path / 'hold-release'
    cfg = write_shim_config(
        tmp_path,
        request_log=str(req_log),
        hold_ready=str(hold_ready),
        hold_release=str(hold_release),
        allow_window=True,
    )
    script = """
import sys, time
from pathlib import Path
from kap_triage.collect import prices

barrier, ready = Path(sys.argv[1]), Path(sys.argv[2])
ready.touch()
while not barrier.exists():
    time.sleep(0.01)
sys.argv = ['prices', '--pull', '--yes']
prices.main()
"""
    env = shim_env(tmp_path, cfg)
    with ExitStack() as cleanup:
        children = []
        for rf in ready_files:
            ch = subprocess.Popen(
                [sys.executable, '-B', '-c', script, str(barrier), str(rf)],
                cwd=REPO_ROOT,
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            cleanup.callback(reap_child, ch)
            children.append(ch)
        for rf in ready_files:
            wait_for_file(rf)
        barrier.touch()
        # Wait until the winner enters its first request while holding pull.lock, then wait until loser exits busy.
        wait_for_file(hold_ready)
        loser_exited = False
        import time

        deadline = time.monotonic() + PROCESS_TIMEOUT
        while time.monotonic() < deadline:
            if any(ch.poll() is not None for ch in children):
                loser_exited = True
                break
            time.sleep(0.01)
        assert loser_exited, 'second price pull did not exit busy while first held pull.lock'
        hold_release.touch()
        results = [(ch.communicate(timeout=PROCESS_TIMEOUT), ch.returncode) for ch in children]

    rcs = sorted(rc for _, rc in results)
    assert rcs == [0, 1]
    loser_stderr = [err for (_, err), rc in results if rc != 0][0]
    assert 'another pull is running' in loser_stderr

    reqs = read_request_log(req_log)
    requested_symbols = [r['params']['symbol'] for r in reqs]
    assert len(requested_symbols) == 4
    assert sorted(requested_symbols) == ['AAA', 'BBB', 'CCC', 'XU100']
    assert len({r['pid'] for r in reqs}) == 1
    assert len((tmp_path / 'pull_log.txt').read_text(encoding='utf-8').splitlines()) == 1
    manifest_lines = (tmp_path / 'raw_bars' / '_manifest.jsonl').read_text(encoding='utf-8').splitlines()
    assert len(manifest_lines) == 4


def test_price_resume_after_mid_run_crash_repeats_at_most_one_symbol(tmp_path):
    from tests.pull_test_helpers import read_request_log, run_module, shim_env, write_shim_config

    _init_price_db(tmp_path, ['AAA', 'BBB', 'CCC'])
    req_log = tmp_path / 'requests.jsonl'
    crash_marker = tmp_path / 'crashed-once'
    cfg = write_shim_config(
        tmp_path,
        request_log=str(req_log),
        crash_on_symbol='CCC',
        crash_marker=str(crash_marker),
        allow_window=True,
    )
    env = shim_env(tmp_path, cfg)

    first = run_module('kap_triage.collect.prices', ['--pull', '--yes'], env)
    assert first.returncode == 99
    assert crash_marker.exists()

    # AAA and BBB were durably fsynced into the manifest before the crash on CCC.
    manifest_after_crash = [
        json.loads(line)['symbol']
        for line in (tmp_path / 'raw_bars' / '_manifest.jsonl').read_text(encoding='utf-8').splitlines()
    ]
    assert manifest_after_crash == ['AAA', 'BBB']

    resumed = run_module('kap_triage.collect.prices', ['--pull', '--yes'], env)
    assert resumed.returncode == 0, resumed.stderr

    reqs = read_request_log(req_log)
    counts = {}
    for r in reqs:
        sym = r['params']['symbol']
        counts[sym] = counts.get(sym, 0) + 1
    assert counts == {'AAA': 1, 'BBB': 1, 'CCC': 2, 'XU100': 1}
    assert sum(v > 1 for v in counts.values()) == 1

    final_manifest = [
        json.loads(line)
        for line in (tmp_path / 'raw_bars' / '_manifest.jsonl').read_text(encoding='utf-8').splitlines()
    ]
    assert [m['symbol'] for m in final_manifest] == ['AAA', 'BBB', 'CCC', 'XU100']
    assert all(m['status'] == 'ok' for m in final_manifest)
    log_lines = (tmp_path / 'pull_log.txt').read_text(encoding='utf-8').splitlines()
    assert len(log_lines) == 2 and all(' prices ' in line for line in log_lines)


def test_prices_plan_and_pull_fail_cleanly_on_empty_missing_and_maintenance_db(monkeypatch, tmp_path, capsys):
    import fcntl
    import os
    from unittest.mock import Mock

    import pytest

    from kap_triage import database as kapdb
    from kap_triage.collect import prices, pull_guard

    db = tmp_path / 'kap.duckdb'
    raw = tmp_path / 'raw_bars'
    monkeypatch.setenv('KAP_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('KAP_TOKEN', 'synthetic-test-token')
    monkeypatch.setattr(prices, 'DB_PATH', str(db))
    monkeypatch.setattr(prices, 'RAW_DIR', str(raw))
    monkeypatch.setattr(prices, 'MANIFEST', str(raw / '_manifest.jsonl'))
    monkeypatch.setattr(prices, 'in_collection_window', lambda now: False)
    monkeypatch.setattr('requests.get', Mock(side_effect=AssertionError('no network in tests')))
    monkeypatch.setattr(pull_guard, 'LOCK', str(tmp_path / 'pull.lock'))
    monkeypatch.setattr(pull_guard, 'MARKER', str(tmp_path / 'last_pull.txt'))
    monkeypatch.setattr(pull_guard, 'LOG', str(tmp_path / 'pull_log.txt'))

    # 1. Missing database: exits cleanly without creating any DB or pull files
    for argv in (['prices', '--plan'], ['prices', '--pull', '--yes']):
        monkeypatch.setattr(prices.sys, 'argv', argv)
        with pytest.raises(SystemExit, match='database missing'):
            prices.main()
        assert not db.exists()
        assert not (tmp_path / 'last_pull.txt').exists()

    # 2. init-db with zero disclosures: exits cleanly with clear message, no marker, no lock held, no request
    kapdb.init_db(str(db))
    kapdb.release_coordination()
    for argv in (['prices', '--plan'], ['prices', '--pull', '--yes']):
        monkeypatch.setattr(prices.sys, 'argv', argv)
        with pytest.raises(SystemExit, match='no disclosures in the database yet; run the collector first'):
            prices.main()
        assert not (tmp_path / 'last_pull.txt').exists()
        if (tmp_path / 'pull.lock').exists():
            fd = os.open(tmp_path / 'pull.lock', os.O_CREAT | os.O_RDWR, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)

    # 3. Normal DB (1 disclosure): --plan succeeds cleanly without network; load_symbols returns expected start
    with kapdb.open_writer(str(db)) as con:
        con.execute(
            "INSERT INTO disclosures (news_id, symbol, published_at) VALUES ('n1', 'AAA', '2026-11-09 10:00:00')"
        )
    kapdb.release_coordination()
    syms, start = prices.load_symbols()
    assert syms == ['AAA', prices.INDEX] and start == date(2026, 11, 9) - prices.timedelta(days=prices.LEAD_DAYS)
    monkeypatch.setattr(prices.sys, 'argv', ['prices', '--plan'])
    prices.main()
    out = capsys.readouterr().out
    assert f'symbols=2 (incl. {prices.INDEX}) start={start}' in out

    # 4. Uninitialized DB (missing core tables): both --plan and --pull exit cleanly via open_reader
    uninit_db = tmp_path / 'uninit.duckdb'
    duckdb.connect(str(uninit_db)).close()
    monkeypatch.setattr(prices, 'DB_PATH', str(uninit_db))
    for argv in (['prices', '--plan'], ['prices', '--pull', '--yes']):
        monkeypatch.setattr(prices.sys, 'argv', argv)
        with pytest.raises(SystemExit, match='database uninitialized'):
            prices.main()
        assert not (tmp_path / 'last_pull.txt').exists()

    # 5. Maintenance on: --pull --yes exits with message before pull_guard.claim (open_reader itself allows RO checks)
    monkeypatch.setattr(prices, 'DB_PATH', str(db))
    assert kapdb.maintenance_on(str(db), wait=1.0)[0] == 0
    claim = Mock()
    monkeypatch.setattr(pull_guard, 'claim', claim)
    monkeypatch.setattr(prices.sys, 'argv', ['prices', '--pull', '--yes'])
    with pytest.raises(SystemExit, match='database maintenance'):
        prices.main()
    claim.assert_not_called()
    assert not (tmp_path / 'last_pull.txt').exists()
