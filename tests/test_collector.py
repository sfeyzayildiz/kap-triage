"""kap_triage/collect/collector.py without network: importing it needs no token, a missing token
is a clear error at request time, and the KAP form table becomes a dict."""

import os
import subprocess
import sys
from datetime import date
from pathlib import Path
from unittest.mock import Mock

import duckdb
import pytest

import kap_triage.collect.collector as collector
from kap_triage import database as kapdb
from kap_triage.collect.collector import CollectionStatus

DAY = date(2026, 11, 9)


@pytest.fixture(autouse=True)
def synthetic_token(monkeypatch):
    """main() checks the token before the database and the claim; tests use a made-up one."""
    monkeypatch.setenv('KAP_TOKEN', 'synthetic-test-token')


def test_import_needs_no_token():
    env = {k: v for k, v in os.environ.items() if k != 'KAP_TOKEN'}
    subprocess.run([sys.executable, '-c', 'import kap_triage.collect.collector'], env=env, check=True)


def test_missing_token_is_a_clear_error(monkeypatch):
    monkeypatch.delenv('KAP_TOKEN', raising=False)
    with pytest.raises(RuntimeError, match='KAP_TOKEN is missing'):
        collector.token()


def test_parse_form():
    html = '<table><tr><td>Açıklama</td><td>Sözleşme imzalandı.</td></tr><tr><td>tek hücre</td></tr></table>'
    assert collector.parse_form(html) == {'Açıklama': 'Sözleşme imzalandı.'}  # rows without two cells are skipped
    assert collector.parse_form(None) == {}
    assert collector.parse_form('<table><tr><td> </td><td>Sentetik</td></tr></table>') == {}


@pytest.fixture
def database():
    with duckdb.connect(':memory:') as con:
        con.execute(Path(collector.SCHEMA_PATH).read_text(encoding='utf-8'))
        yield con


def news(news_id, day='2026-11-09'):
    return {
        'id': news_id,
        'date': f'{day}T12:00:00Z',
        'content': '<table><tr><td>Açıklama</td><td>Sentetik kayıt.</td></tr></table>',
    }


def business(url, **overrides):
    return {
        'url': url, 'sym': 'TEST', 'date': DAY.isoformat(), 'cur': 'TRY', 'amount': 50,
        'desc': 'synthetic', 'per': None, 'rt': None, 'shfRet': None, 'tcmbExRt': None,
        'cumRt': None, 'marValRt': None, **overrides,
    }


@pytest.mark.parametrize(
    ('search', 'expected'),
    [
        ({'id': 'query', 'messageCount': 0}, CollectionStatus.OK),
        ({'id': 'query', 'messageCount': 0, 'err': 'failed'}, CollectionStatus.FAILED),
        ({'messageCount': 0}, CollectionStatus.FAILED),
        ({'id': ' ', 'messageCount': 0}, CollectionStatus.FAILED),
        ({'id': 'query'}, CollectionStatus.FAILED),
        ({'id': 'query', 'messageCount': False}, CollectionStatus.FAILED),
    ],
)
def test_search_zero_requires_valid_response(monkeypatch, database, search, expected):
    get = Mock(return_value=search)
    monkeypatch.setattr(collector, 'get', get)
    assert collector.fetch_disclosures(database, DAY, DAY) == (expected, 0, 0)
    assert get.call_count == 1


@pytest.mark.parametrize(
    ('total', 'cap', 'second', 'expected', 'ids'),
    [
        (3, 10, [news(3)], CollectionStatus.OK, [1, 3]),
        (4, 10, [], CollectionStatus.PARTIAL, [1]),
        (4, 10, [news(3)], CollectionStatus.PARTIAL, [1, 3]),
        (4, 10, [news('1'), news(3)], CollectionStatus.PARTIAL, [1, 3]),
        (4, 10, RuntimeError('mock page HTTP error'), CollectionStatus.PARTIAL, [1]),
        (4, 4, [news(3), news(4)], CollectionStatus.PARTIAL, [1, 3, 4]),
        (6, 4, [news(3), news(4)], CollectionStatus.PARTIAL, [1, 3, 4]),
    ],
)
def test_pagination_retains_valid_records(monkeypatch, database, total, cap, second, expected, ids):
    monkeypatch.setattr(collector, 'PAGE_SIZE', 2)
    monkeypatch.setattr(collector, 'SEARCH_COUNT', cap)
    get = Mock(side_effect=[{'id': 'query', 'messageCount': total}, [news(1), news(2, '2026-11-08')], second])
    monkeypatch.setattr(collector, 'get', get)
    collector.save_disclosures(database, DAY, DAY, [news(99)])

    assert collector.fetch_disclosures(database, DAY, DAY) == (expected, len(ids), 1)
    assert database.execute('SELECT news_id FROM disclosures ORDER BY CAST(news_id AS INTEGER)').fetchall() == [
        (str(n),) for n in [*ids, 99]
    ]
    assert get.call_count == 3


@pytest.mark.parametrize(
    'body',
    [
        None, '', '   ', '<div></div>',
        '<table><tr><td>Açıklama</td><td>Yeni metin.</td></tr></table>',
        '<table><tr><td>Başlık</td><td>Yeni metin.</td></tr></table>https://www.kap.org.tr/Bildirim/123',
    ],
)
def test_incomplete_disclosure_cannot_overwrite_existing_record(monkeypatch, database, body):
    original = news(1)
    original['content'] += 'https://www.kap.org.tr/Bildirim/123'
    collector.save_disclosures(database, DAY, DAY, [original])
    incomplete = {key: value for key, value in original.items() if key != 'content'}
    if body is not None:
        incomplete['content'] = body
    get = Mock(side_effect=[{'id': 'query', 'messageCount': 1}, [incomplete]])
    monkeypatch.setattr(collector, 'get', get)
    assert collector.fetch_disclosures(database, DAY, DAY) == (CollectionStatus.FAILED, 0, 0)
    assert database.execute('SELECT kap_url, aciklama FROM disclosures').fetchone() == (
        'https://www.kap.org.tr/Bildirim/123', 'Sentetik kayıt.',
    )


@pytest.mark.parametrize('field', ['Güncelleme', 'Düzeltme'])
def test_complete_disclosure_can_update_existing_record(monkeypatch, database, field):
    original = news(1)
    original['content'] += 'https://www.kap.org.tr/Bildirim/123'
    collector.save_disclosures(database, DAY, DAY, [original])
    updated = news(1)
    updated['content'] = (
        f'<table><tr><td>Yapılan Açıklama {field} mi?</td><td>Evet</td></tr>'
        '<tr><td>Açıklama</td><td>Yeni metin.</td></tr></table>'
        'https://www.kap.org.tr/Bildirim/123'
    )
    monkeypatch.setattr(collector, 'get', Mock(side_effect=[{'id': 'query', 'messageCount': 1}, [updated]]))
    assert collector.fetch_disclosures(database, DAY, DAY) == (CollectionStatus.OK, 1, 0)
    assert database.execute('SELECT aciklama, is_update, is_correction FROM disclosures').fetchone() == (
        'Yeni metin.', field == 'Güncelleme', field == 'Düzeltme',
    )


def test_bad_date_does_not_discard_other_rows_on_same_page(monkeypatch, database):
    page = [news(1), {**news(2), 'date': 'invalid'}, news(3)]
    monkeypatch.setattr(collector, 'get', Mock(side_effect=[{'id': 'query', 'messageCount': 3}, page]))
    assert collector.fetch_disclosures(database, DAY, DAY) == (CollectionStatus.PARTIAL, 2, 0)
    assert database.execute('SELECT news_id FROM disclosures ORDER BY news_id').fetchall() == [('1',), ('3',)]


@pytest.mark.parametrize(
    ('responses', 'expected'),
    [
        ([[], {'id': 'query', 'messageCount': 0}], CollectionStatus.OK),
        ([RuntimeError('mock new_business HTTP error')], CollectionStatus.FAILED),
        ([[], RuntimeError('mock search HTTP error')], CollectionStatus.FAILED),
    ],
)
def test_collector_exit_status_for_zero_and_api_error(monkeypatch, database, responses, expected):
    monkeypatch.setattr(collector, 'open_writer_identity', lambda p: (database.cursor(), None))
    monkeypatch.setattr(collector, 'require_identity', lambda held: None)  # in-memory database
    monkeypatch.setattr(collector, 'claim', Mock())
    monkeypatch.setattr(sys, 'argv', ['collector', '--start', DAY.isoformat(), '--end', DAY.isoformat()])
    monkeypatch.setattr(collector, 'get', Mock(side_effect=responses))
    assert collector.main() == expected
    collector.claim.assert_called_once_with('collector')


@pytest.mark.parametrize('mixed', [False, True])
def test_new_business_invalid_rows_cannot_report_ok(monkeypatch, database, mixed):
    first, last = 'https://example.invalid/one', 'https://example.invalid/two'
    rows = [
        {},
        business('not a URL'),
        business('https://example.invalid/bad', amount='invalid'),
        business('https://example.invalid/invalid path'),
        business('https://placeholder@example.invalid/invalid'),
        business('https://example.invalid:invalid/invalid'),
    ]
    if mixed:
        rows = [business(first), *rows, business(last)]
    monkeypatch.setattr(collector, 'open_writer_identity', lambda p: (database.cursor(), None))
    monkeypatch.setattr(collector, 'require_identity', lambda held: None)  # in-memory database
    monkeypatch.setattr(collector, 'claim', Mock())
    monkeypatch.setattr(sys, 'argv', ['collector', '--start', DAY.isoformat(), '--end', DAY.isoformat()])
    monkeypatch.setattr(collector, 'get', Mock(side_effect=[rows, {'id': 'query', 'messageCount': 0}]))
    assert collector.main() == (CollectionStatus.PARTIAL if mixed else CollectionStatus.FAILED)
    assert database.execute('SELECT url FROM new_business ORDER BY url').fetchall() == (
        [(first,), (last,)] if mixed else []
    )


@pytest.mark.parametrize('variant', ['url_only', 'missing_field', 'explicit_null', 'blank_currency', 'correction'])
def test_new_business_same_url_preserves_existing_values(monkeypatch, database, variant):
    url = 'https://example.invalid/synthetic'
    original = business(url, rt=0)
    incoming = business(url, amount=0, rt=0, desc='corrected')
    if variant == 'url_only':
        incoming = {'url': url}
    elif variant == 'missing_field':
        incoming.pop('rt')
    elif variant == 'explicit_null':
        incoming['amount'] = None
    elif variant == 'blank_currency':
        incoming['cur'] = ' '
    monkeypatch.setattr(collector, 'get', Mock(side_effect=[[original], [incoming]]))
    assert collector.fetch_new_business(database, DAY, DAY) == (1, 0)
    valid = variant == 'correction'
    assert collector.fetch_new_business(database, DAY, DAY) == ((1, 0) if valid else (0, 1))
    assert database.execute('SELECT amount,cur,rt,description,per FROM new_business').fetchone() == (
        (0, 'TRY', 0, 'corrected', None) if valid else (50, 'TRY', 0, 'synthetic', None)
    )


@pytest.mark.parametrize('value', [float('nan'), float('inf'), '-Infinity', '1e999'])
def test_nonfinite_financial_value_cannot_overwrite_same_url(monkeypatch, database, value):
    url = 'https://example.invalid/synthetic'
    monkeypatch.setattr(collector, 'get', Mock(side_effect=[[business(url, rt=0)], [business(url, rt=value)]]))
    assert collector.fetch_new_business(database, DAY, DAY) == (1, 0)
    assert collector.fetch_new_business(database, DAY, DAY) == (0, 1)
    assert database.execute('SELECT rt FROM new_business WHERE url = ?', (url,)).fetchone() == (0,)


def test_collector_preserves_url_query_and_rejects_noncanonical_news_id(monkeypatch, database):
    assert collector.norm_url('http://example.invalid/path/?next=http://example.invalid/') == (
        'https://example.invalid/path?next=http://example.invalid/'
    )
    page = [news(1), news(' 1 '), news('2\x00')]
    monkeypatch.setattr(collector, 'get', Mock(side_effect=[{'id': 'query', 'messageCount': 3}, page]))
    assert collector.fetch_disclosures(database, DAY, DAY) == (CollectionStatus.PARTIAL, 1, 0)
    assert database.execute('SELECT news_id FROM disclosures').fetchall() == [('1',)]


def test_collector_partial_preserves_guard_and_blocks_second_pull(monkeypatch, database, tmp_path):
    marker = tmp_path / 'last_pull.txt'
    claim = collector.claim
    connect = Mock(side_effect=lambda p: (database.cursor(), None))
    monkeypatch.setattr(collector, 'open_writer_identity', connect)
    monkeypatch.setattr(collector, 'require_identity', lambda held: None)  # in-memory database
    monkeypatch.setattr(collector, 'claim', lambda kind: claim(kind, path=marker, log=tmp_path / 'pull_log.txt'))
    monkeypatch.setattr(sys, 'argv', ['collector', '--start', DAY.isoformat(), '--end', DAY.isoformat()])

    def get(path, params, **kwargs):
        assert marker.is_file()
        if path == 'v1/new-business-api':
            return [business('https://example.invalid/synthetic')]
        return {'id': 'query'}

    vendor = Mock(side_effect=get)
    monkeypatch.setattr(collector, 'get', vendor)
    assert collector.main() == CollectionStatus.PARTIAL
    assert database.execute('SELECT count(*) FROM new_business').fetchone() == (1,)
    assert collector.main() == CollectionStatus.FAILED
    assert vendor.call_count == 2 and connect.call_count == 2


def test_db_lock_happens_before_claim(monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['collector', '--start', DAY.isoformat(), '--end', DAY.isoformat()])
    monkeypatch.setattr(collector, 'open_writer_identity', Mock(side_effect=kapdb.DatabaseLocked('Could not set lock')))
    claim = Mock()
    monkeypatch.setattr(collector, 'claim', claim)
    assert collector.main() == collector.PRE_PULL_LOCK
    claim.assert_not_called()


# --- Real database files: the collector never creates the database, and only a lock is PRE_PULL_LOCK ----------


@pytest.fixture
def offline_main(monkeypatch, tmp_path):
    """collector.main() on a database path in tmp_path; claim and vendor calls are recorded, never made."""
    path = tmp_path / 'kap.duckdb'
    monkeypatch.setattr(collector, 'DB_PATH', str(path))
    monkeypatch.setattr(sys, 'argv', ['collector', '--start', DAY.isoformat(), '--end', DAY.isoformat()])
    claim, vendor = Mock(), Mock(side_effect=AssertionError('no vendor call in this test'))
    monkeypatch.setattr(collector, 'claim', claim)
    monkeypatch.setattr(collector, 'get', vendor)
    return path, claim, vendor


def test_missing_database_fails_before_claim_and_is_not_created(offline_main, capsys):
    path, claim, vendor = offline_main
    assert collector.main() == CollectionStatus.FAILED
    assert not path.exists() and not Path(f'{path}.wal').exists()
    claim.assert_not_called()
    vendor.assert_not_called()
    assert 'database missing' in capsys.readouterr().err


@pytest.mark.parametrize('content', [b'', b'not a duckdb file'])
def test_unreadable_database_is_failed_not_lock(offline_main, content):
    path, claim, _ = offline_main
    path.write_bytes(content)
    assert collector.main() == CollectionStatus.FAILED
    assert path.read_bytes() == content
    claim.assert_not_called()


def test_uninitialized_database_fails_before_claim(offline_main):
    path, claim, _ = offline_main
    duckdb.connect(str(path)).close()  # a blank DuckDB file, as a writable connect to a wrong path leaves behind
    assert collector.main() == CollectionStatus.FAILED
    claim.assert_not_called()
    with duckdb.connect(str(path), read_only=True) as con:
        assert kapdb.tables(con) == set()  # the schema was not applied to it


def test_empty_initialized_database_is_valid(offline_main, monkeypatch):
    path, claim, _ = offline_main
    kapdb.init_db(str(path))
    monkeypatch.setattr(collector, 'fetch_new_business', Mock(return_value=(0, 0)))
    monkeypatch.setattr(collector, 'fetch_disclosures', Mock(return_value=(CollectionStatus.OK, 0, 0)))
    assert collector.main() == CollectionStatus.OK
    claim.assert_called_once_with('collector')


def test_real_lock_is_pre_pull_lock(offline_main):
    path, claim, _ = offline_main
    kapdb.init_db(str(path))
    holder = subprocess.Popen(
        [sys.executable, '-c', 'import duckdb,sys; c=duckdb.connect(sys.argv[1]); print("ready", flush=True); sys.stdin.read()', str(path)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    try:
        assert holder.stdout.readline().strip() == 'ready'
        assert collector.main() == collector.PRE_PULL_LOCK
    finally:
        holder.stdin.close()
        holder.wait(timeout=10)
    claim.assert_not_called()


@pytest.mark.parametrize(
    'value',
    [
        'http://example.invalid/dumrul',
        'https://user@example.invalid/dumrul',
        'example.invalid',
        'https://bad host.invalid/dumrul',
        'https://example.invalid/dumrul?x=1',
        'https://example.invalid/dumrul#x',
        'https://example.invalid/dum\nrul',
    ],
)
def test_unusable_api_setting_fails_before_database_and_claim(offline_main, monkeypatch, value):
    _, claim, _ = offline_main
    monkeypatch.setenv('MATRIKS_NEWS_API', value)
    opened = Mock()
    monkeypatch.setattr(collector, 'open_writer_identity', opened)
    assert collector.main() == CollectionStatus.FAILED
    opened.assert_not_called()
    claim.assert_not_called()


def test_missing_token_fails_before_database_and_claim(offline_main, monkeypatch):
    _, claim, _ = offline_main
    monkeypatch.delenv('KAP_TOKEN')
    opened = Mock()
    monkeypatch.setattr(collector, 'open_writer_identity', opened)
    assert collector.main() == CollectionStatus.FAILED
    opened.assert_not_called()
    claim.assert_not_called()


def test_database_swapped_after_open_is_refused_before_claim(offline_main, monkeypatch, tmp_path, capsys):
    """Another initialized database moved into place right after open: neither DDL nor claim may run."""
    path, claim, _ = offline_main
    kapdb.init_db(str(path))
    other = kapdb.init_db(str(tmp_path / 'other.duckdb'))
    saved = tmp_path / 'saved.duckdb'
    with duckdb.connect(str(path)) as con:
        con.execute('DROP INDEX idx_disclosures_kap_url')
    real_open = collector.open_writer_identity

    def open_then_swap(p):
        opened = real_open(p)
        os.rename(p, saved)
        os.replace(other, p)  # the connection keeps the old file; the path now names another initialized one
        return opened

    monkeypatch.setattr(collector, 'open_writer_identity', open_then_swap)
    assert collector.main() == CollectionStatus.FAILED
    claim.assert_not_called()
    assert 'database replaced' in capsys.readouterr().err
    with duckdb.connect(str(saved), read_only=True) as con:
        indexes = {row[0] for row in con.execute('SELECT index_name FROM duckdb_indexes()').fetchall()}
    assert 'idx_disclosures_kap_url' not in indexes


def test_database_swapped_between_ddl_and_claim_is_refused(offline_main, monkeypatch, tmp_path, capsys):
    """A swap occurring after schema DDL and before claim() stops the collector with exit 1."""
    path, claim, _ = offline_main
    kapdb.init_db(str(path))
    other = kapdb.init_db(str(tmp_path / 'other.duckdb'))
    real_open = collector.open_writer_identity
    swapped = False

    class SwapAfterDDL:
        def __init__(self, inner):
            self._inner = inner

        def __enter__(self):
            self._inner.__enter__()
            return self

        def __exit__(self, *exc):
            return self._inner.__exit__(*exc)

        def execute(self, *args, **kwargs):
            nonlocal swapped
            result = self._inner.execute(*args, **kwargs)
            if not swapped:
                swapped = True
                os.replace(other, path)
            return result

        def __getattr__(self, name):
            return getattr(self._inner, name)

    def open_wrapped(p):
        con, held = real_open(p)
        return SwapAfterDDL(con), held

    monkeypatch.setattr(collector, 'open_writer_identity', open_wrapped)
    assert collector.main() == CollectionStatus.FAILED
    assert swapped is True
    claim.assert_not_called()
    assert 'database replaced' in capsys.readouterr().err


def test_maintenance_stops_collector_before_opening_and_claim(offline_main, monkeypatch, capsys):
    path, claim, _ = offline_main
    kapdb.init_db(str(path))
    assert kapdb.maintenance_on(str(path), wait=1.0)[0] == 0
    connect_spy = Mock(side_effect=AssertionError('duckdb.connect must not be called during maintenance'))
    monkeypatch.setattr(kapdb.duckdb, 'connect', connect_spy)

    assert collector.main() == CollectionStatus.FAILED
    connect_spy.assert_not_called()
    claim.assert_not_called()
    assert 'database maintenance' in capsys.readouterr().err


def test_api_settings_are_read_after_dotenv_in_a_direct_run(tmp_path):
    """A base URL set only in .env is the one a collector run by hand calls (before 6 Dec 2026 it was read before
    .env was loaded, so only runs started by nightly.py used it). load_dotenv is pointed at a synthetic .env in
    tmp_path so the repository's own .env is never read."""
    (tmp_path / '.env').write_text('MATRIKS_NB_API=https://nb.example.invalid/x\nKAP_TOKEN=synthetic\n', encoding='utf-8')
    code = """
import sys, dotenv
from datetime import date
real = dotenv.load_dotenv
dotenv.load_dotenv = lambda *a, **k: real(dotenv_path='.env')
import kap_triage.collect.collector as c
c.time.sleep = lambda s: None
def fake_get(url, **kwargs):
    print(url)
    sys.exit(0)
c.requests.get = fake_get
c.fetch_new_business(None, date(2026, 11, 9), date(2026, 11, 9))
"""
    env = {k: v for k, v in os.environ.items() if not k.startswith('MATRIKS_') and k != 'KAP_TOKEN'}
    env['PYTHONPATH'] = str(Path(__file__).resolve().parents[1])
    out = subprocess.run([sys.executable, '-c', code], cwd=tmp_path, env=env, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == 'https://nb.example.invalid/x/v1/new-business-api'
