"""kap_triage/collect/sectors.py: the checks of the v1 self-test in sector_collect.py, on made-up data (no network, no real data)."""

from kap_triage.collect.sectors import REQUESTS, SCHEMA, sector_rows


def test_sector_collect():
    symbols = [
        {'sC': 'AAA', 'sT': 'S', 'seI': 1, 'seC': 'GIDA', 'd': False},
        {'sC': 'BBB', 'sT': 'S', 'seI': 2, 'seC': '', 'd': False},  # code from the sector list
        {'sC': 'CCC', 'sT': 'S', 'd': False},  # no sector at all
        {'sC': 'DDD', 'sT': 'S', 'seI': 1, 'seC': 'GIDA', 'd': True},
        {'sC': 'DDD', 'sT': 'S', 'seI': 2, 'seC': 'DOKUMA', 'd': False},  # active entry wins
        {'sC': 'XU100', 'sT': 'I', 'seI': 9, 'seC': 'X'},  # not a stock
        {'sC': 'ZZZ', 'sT': 'S', 'seI': 1, 'seC': 'GIDA'},
    ]  # not wanted
    sectors = [
        {'sI': 1, 'sC': 'GIDA', 'd': 'Gıda', 'de': 'Food'},
        {'sI': 2, 'sC': 'DOKUMA', 'd': 'Dokuma', 'de': 'Textile'},
    ]
    rows, c = sector_rows(symbols, sectors, {'AAA', 'BBB', 'CCC', 'DDD', 'XU100', 'EEE'})
    assert rows == [
        ('AAA', 1, 'GIDA', 'Gıda', 'Food'),
        ('BBB', 2, 'DOKUMA', 'Dokuma', 'Textile'),
        ('DDD', 2, 'DOKUMA', 'Dokuma', 'Textile'),
    ]
    assert c == {'wanted': 6, 'found': 4, 'missing': 2, 'no_sector': 1, 'with_sector': 3, 'sectors': 2}
    assert REQUESTS['symbols'][1] == {'symbolType': 'S'} and len(REQUESTS) == 2
    import duckdb

    con = duckdb.connect()
    con.execute(SCHEMA)
    con.executemany('INSERT INTO symbol_sectors VALUES (?,?,?,?,?)', rows)
    assert con.execute('SELECT count(*) FROM symbol_sectors').fetchall()[0][0] == 3
    con.close()


def test_load_never_creates_the_database(monkeypatch, tmp_path):
    import json
    import sys

    import pytest

    from kap_triage.collect import sectors

    for name in ('symbols', 'sectors'):
        (tmp_path / f'{name}.json').write_text(json.dumps([]), encoding='utf-8')
    db = tmp_path / 'kap.duckdb'
    monkeypatch.setattr(sectors, 'RAW_DIR', str(tmp_path))
    monkeypatch.setattr(sectors, 'DB_PATH', str(db))
    monkeypatch.setattr(sectors, 'disclosure_symbols', lambda: set())
    monkeypatch.setattr(sectors, 'in_collection_window', lambda now: False)
    monkeypatch.setattr(sys, 'argv', ['sectors', '--load'])
    with pytest.raises(SystemExit, match='database missing'):
        sectors.main()
    assert not db.exists()


def test_pull_needs_the_database_before_the_claim(monkeypatch, tmp_path):
    import sys
    from unittest.mock import Mock

    import pytest

    from kap_triage.collect import pull_guard, sectors

    monkeypatch.setenv('KAP_TOKEN', 'synthetic-test-token')
    monkeypatch.setattr(sectors, 'DB_PATH', str(tmp_path / 'kap.duckdb'))
    monkeypatch.setattr(sectors, 'in_collection_window', lambda now: False)
    monkeypatch.setattr(sys, 'argv', ['sectors', '--pull', '--yes'])
    claim = Mock()
    monkeypatch.setattr(pull_guard, 'claim', claim)
    monkeypatch.setattr('requests.get', Mock(side_effect=AssertionError('no network in tests')))
    with pytest.raises(SystemExit, match='database missing'):
        sectors.main()
    claim.assert_not_called()


def test_sectors_pull_refuses_while_price_pull_holds_lock_then_succeeds_after_exit(tmp_path):
    from contextlib import ExitStack
    import subprocess
    import sys

    from kap_triage import database as kapdb
    from tests.pull_test_helpers import (
        PROCESS_TIMEOUT,
        REPO_ROOT,
        read_request_log,
        reap_child,
        run_module,
        shim_env,
        wait_for_file,
        write_shim_config,
    )

    db = tmp_path / 'kap.duckdb'
    kapdb.init_db(str(db))
    with kapdb.open_writer(str(db)) as con:
        con.execute("INSERT INTO disclosures (news_id, symbol, published_at) VALUES ('n1', 'SYNT', '2026-11-09 10:00:00')")
    kapdb.release_coordination()

    req_log = tmp_path / 'requests.jsonl'
    hold_ready = tmp_path / 'hold-ready'
    hold_release = tmp_path / 'hold-release'
    price_cfg = write_shim_config(
        tmp_path,
        name='price_shim.json',
        request_log=str(req_log),
        hold_ready=str(hold_ready),
        hold_release=str(hold_release),
        allow_window=True,
    )
    sector_cfg = write_shim_config(
        tmp_path,
        name='sector_shim.json',
        request_log=str(req_log),
        allow_window=True,
    )

    with ExitStack() as cleanup:
        price_proc = subprocess.Popen(
            [sys.executable, '-B', '-m', 'kap_triage.collect.prices', '--pull', '--yes'],
            cwd=REPO_ROOT,
            env=shim_env(tmp_path, price_cfg),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        cleanup.callback(reap_child, price_proc)
        wait_for_file(hold_ready)

        reqs_before_busy_sector = len(read_request_log(req_log))
        busy_sector = run_module('kap_triage.collect.sectors', ['--pull', '--yes'], shim_env(tmp_path, sector_cfg))
        assert busy_sector.returncode != 0
        assert 'another pull is running' in busy_sector.stderr
        assert len(read_request_log(req_log)) == reqs_before_busy_sector
        assert ' prices ' in (tmp_path / 'last_pull.txt').read_text(encoding='utf-8')
        assert len((tmp_path / 'pull_log.txt').read_text(encoding='utf-8').splitlines()) == 1

        hold_release.touch()
        _, price_stderr = price_proc.communicate(timeout=PROCESS_TIMEOUT)
        assert price_proc.returncode == 0, price_stderr

    reqs_after_prices = len(read_request_log(req_log))
    assert reqs_after_prices == 2  # SYNT + XU100

    sector_ok = run_module('kap_triage.collect.sectors', ['--pull', '--yes'], shim_env(tmp_path, sector_cfg))
    assert sector_ok.returncode == 0, sector_ok.stderr
    reqs_final = read_request_log(req_log)
    assert len(reqs_final) == reqs_after_prices + 2  # symbols + sectors
    assert ' sectors ' in (tmp_path / 'last_pull.txt').read_text(encoding='utf-8')
    log_lines = (tmp_path / 'pull_log.txt').read_text(encoding='utf-8').splitlines()
    assert len(log_lines) == 2 and ' prices ' in log_lines[0] and ' sectors ' in log_lines[1]
