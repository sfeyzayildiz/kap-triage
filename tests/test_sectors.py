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
