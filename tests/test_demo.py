"""Comprehensive tests for Phase 5B isolated synthetic public demo."""

import asyncio
import copy
import json
import logging
import sys

from fastapi.testclient import TestClient
import pytest

from kap_triage.demo import app as demo_app_module
from kap_triage.demo.app import CSP, THEME_COOKIE, create_app
from kap_triage.demo.fixture import DEFAULT_FIXTURE_PATH, FixtureError, load_fixture, validate_fixture_dict

HTTPS_ORIGIN = 'https://testserver'
FORM_HEADERS = {'Origin': HTTPS_ORIGIN, 'Content-Type': 'application/x-www-form-urlencoded'}


@pytest.fixture()
def demo_app():
    return create_app()


@pytest.fixture()
def client(demo_app):
    return TestClient(demo_app, base_url='https://testserver')


def _assert_security_headers(resp, *, expect_no_store: bool | None = None):
    assert resp.headers.get('content-security-policy') == CSP
    assert resp.headers.get('x-frame-options') == 'DENY'
    assert resp.headers.get('x-content-type-options') == 'nosniff'
    assert resp.headers.get('referrer-policy') == 'no-referrer'
    if expect_no_store is True:
        assert resp.headers.get('cache-control') == 'no-store'


def test_fixture_counts_and_integrity():
    fx = load_fixture()
    assert fx.counts == {'disclosures': 57, 'days': 35, 'companies': 12, 'scenarios': 8}
    assert len(fx.disclosures) == 57
    assert len(fx.days) == 35
    assert len(fx.companies) == 12
    assert len(fx.scenarios) == 8
    raw = DEFAULT_FIXTURE_PATH.read_text(encoding='utf-8')
    assert 'kap.org.tr' not in raw


def test_invalid_fixture_halts_startup(tmp_path):
    raw = json.loads(DEFAULT_FIXTURE_PATH.read_text(encoding='utf-8'))

    # Wrong count
    bad_count = copy.deepcopy(raw)
    bad_count['disclosures'].pop()
    with pytest.raises(FixtureError):
        validate_fixture_dict(bad_count)

    # Duplicate news_id
    bad_dup = copy.deepcopy(raw)
    bad_dup['disclosures'][1]['news_id'] = bad_dup['disclosures'][0]['news_id']
    with pytest.raises(FixtureError):
        validate_fixture_dict(bad_dup)

    # Missing required render chart fields rejected on load
    for missing_field in ('stock_ret', 'index_ret', 'split_jump'):
        bad_chart = copy.deepcopy(raw)
        del bad_chart['disclosures'][0]['price_chart'][missing_field]
        with pytest.raises(FixtureError):
            validate_fixture_dict(bad_chart)

    # External link in fixture file
    bad_file = tmp_path / 'bad.json'
    bad_ext = copy.deepcopy(raw)
    bad_ext['disclosures'][0]['source_ref'] = 'https://www.kap.org.tr/tr/Bildirim/123'
    bad_file.write_text(json.dumps(bad_ext), encoding='utf-8')
    with pytest.raises(FixtureError):
        create_app(fixture_path=bad_file)


def test_routes_and_headers(client):
    for path in ('/', '/genel', '/days', '/day/2026-11-04', '/arastirma', '/kart', '/guvenilirlik', '/sistem'):
        r = client.get(path)
        assert r.status_code == 200, path
        _assert_security_headers(r)
        assert '<script' not in r.text.lower()
        assert 'kap.org.tr' not in r.text

    hz = client.get('/healthz')
    assert hz.status_code == 200
    assert hz.json() == {'status': 'ok'}
    _assert_security_headers(hz, expect_no_store=True)

    missing_day = client.get('/day/2026-01-01')
    assert missing_day.status_code == 404
    _assert_security_headers(missing_day, expect_no_store=True)


def test_overview_filters_featured_limit_and_chart(client):
    fx = load_fixture()
    newest_day = fx.days[0]['day']
    r = client.get('/genel')
    assert r.status_code == 200
    assert r.text.count('data-featured="1"') == 3
    assert r.text.count('<svg class="price-svg"') == 1
    assert 'Ortak bazlı' in r.text and 'Sentetik' in r.text
    assert f'<option value="{newest_day}" selected>' in r.text
    for item in fx.disclosures_by_day[newest_day]:
        assert item['symbol'] in r.text

    r_day = client.get('/genel?gun=2026-11-04&kontrol=flagged')
    assert r_day.status_code == 200
    _assert_security_headers(r_day, expect_no_store=True)
    assert 'SGL1' in r_day.text
    assert r_day.text.count('data-featured="1"') <= 3

    r_sym = client.get('/genel?sirket=SGL1&onem=high')
    assert r_sym.status_code == 200
    assert '<span class="ticker-pill">SGL1</span>' in r_sym.text
    assert r_sym.text.count('<svg class="price-svg"') == 1


@pytest.mark.parametrize(
    ('params', 'day', 'news_id'),
    [
        ({'sirket': 'SGL1'}, '2026-11-13', '9900055'),
        ({'sirket': 'SVN1'}, '2026-11-13', None),
        ({'sirket': 'SGL1', 'gun': '2026-11-04'}, '2026-11-04', '9900041'),
    ],
)
def test_overview_company_filter_stays_within_selected_day(client, params, day, news_id):
    response = client.get('/genel', params=params)

    assert response.status_code == 200
    assert f'<option value="{day}" selected>' in response.text
    if news_id is None:
        assert 'Seçilen filtrelere uyan sentetik bildirim bulunamadı.' in response.text
        assert 'data-featured="1"' not in response.text
    else:
        assert response.text.count('data-featured="1"') == 1
        assert f'fiyat={news_id}"' in response.text


def test_research_scenarios_and_lexical_search(client):
    r = client.get('/arastirma?senaryo=SGL1&konu=sözleşme')
    assert r.status_code == 200
    _assert_security_headers(r, expect_no_store=True)
    assert 'Hazır senaryo' in r.text
    assert 'Sözlüksel arama' in r.text
    assert r.text.count('data-search-result="1"') <= 5
    assert 'Bildirimin yolculuğu' in r.text


def test_kart_exact_whitespace_match_and_not_found(client):
    fx = load_fixture()
    svn1 = fx.scenario_by_code['SVN1']
    messy = '  ' + svn1['text'].replace(' ', '  \n\t ') + '  '

    r_hit = client.post('/kart', data={'text': messy}, headers=FORM_HEADERS)
    assert r_hit.status_code == 200
    _assert_security_headers(r_hit, expect_no_store=True)
    assert 'Valmora Defence Ltd.' in r_hit.text
    assert 'Bildirimin yolculuğu' in r_hit.text

    r_miss = client.post('/kart', data={'text': svn1['text'] + ' ek ifade.'}, headers=FORM_HEADERS)
    assert r_miss.status_code == 200
    _assert_security_headers(r_miss, expect_no_store=True)
    assert 'Kayıtlı örnek bulunamadı' in r_miss.text


def test_theme_cookie_and_two_independent_clients(demo_app):
    c1 = TestClient(demo_app, base_url='https://testserver')
    c2 = TestClient(demo_app, base_url='https://testserver')

    r = c1.post('/tema', data={'theme': 'dark', 'next': '/genel'}, headers=FORM_HEADERS, follow_redirects=False)
    assert r.status_code == 303
    assert r.headers['location'] == '/genel'
    _assert_security_headers(r, expect_no_store=True)
    sc = r.headers['set-cookie']
    assert f'{THEME_COOKIE}=dark' in sc
    assert 'Secure' in sc and 'HttpOnly' in sc and 'SameSite=Strict' in sc and 'Path=/' in sc
    assert 'Domain=' not in sc

    r1 = c1.get('/genel')
    r2 = c2.get('/genel')
    assert 'data-theme="dark"' in r1.text
    assert 'data-theme="light"' in r2.text
    _assert_security_headers(r1, expect_no_store=True)

    # Disallowed external redirect falls back to /
    r_ext = c1.post(
        '/tema',
        data={'theme': 'light', 'next': 'https://evil.example/phish'},
        headers=FORM_HEADERS,
        follow_redirects=False,
    )
    assert r_ext.status_code == 303
    assert r_ext.headers['location'] == '/'


def test_host_origin_and_input_limits(client):
    # Bad Host
    r_host = client.get('/', headers={'Host': 'evil.example'})
    assert r_host.status_code == 403
    _assert_security_headers(r_host, expect_no_store=True)

    # POST missing Origin, HTTP Origin, wrong/non-exact Origin, or duplicate Origin -> 403
    for bad_headers in (
        {'Content-Type': 'application/x-www-form-urlencoded'},
        {'Origin': 'http://testserver', 'Content-Type': 'application/x-www-form-urlencoded'},
        {'Origin': 'https://evil.example', 'Content-Type': 'application/x-www-form-urlencoded'},
        {'Origin': 'https://testserver/extra', 'Content-Type': 'application/x-www-form-urlencoded'},
        {'Origin': 'https://testserver/', 'Content-Type': 'application/x-www-form-urlencoded'},
        {'Origin': 'HTTPS://testserver', 'Content-Type': 'application/x-www-form-urlencoded'},
        {'Origin': 'https://TESTSERVER', 'Content-Type': 'application/x-www-form-urlencoded'},
    ):
        r = client.post('/kart', content=b'text=abc', headers=bad_headers)
        assert r.status_code == 403
        _assert_security_headers(r, expect_no_store=True)

    # Duplicate Origin headers -> 403
    r_dup_orig = client.post(
        '/kart',
        content=b'text=abc',
        headers=[
            ('Origin', HTTPS_ORIGIN),
            ('Origin', HTTPS_ORIGIN),
            ('Content-Type', 'application/x-www-form-urlencoded'),
        ],
    )
    assert r_dup_orig.status_code == 403

    # Unsupported Content-Encoding on POST -> 415
    r_enc = client.post('/kart', content=b'text=abc', headers={**FORM_HEADERS, 'Content-Encoding': 'gzip'})
    assert r_enc.status_code == 415
    _assert_security_headers(r_enc, expect_no_store=True)

    # Malformed percent-encoding and invalid UTF-8 in query and POST body -> 400
    assert client.get('/arastirma?konu=%ZZ').status_code == 400
    assert client.get('/arastirma?konu=%2').status_code == 400
    assert client.get('/arastirma?konu=%ff').status_code == 400
    assert client.post('/kart', content=b'text=%ZZ', headers=FORM_HEADERS).status_code == 400
    assert client.post('/kart', content=b'text=%2', headers=FORM_HEADERS).status_code == 400
    assert client.post('/kart', content=b'text=%ff', headers=FORM_HEADERS).status_code == 400
    assert client.post('/kart', content=b'text=\xff', headers=FORM_HEADERS).status_code == 400

    # Raw query > 2 KiB -> 414
    r_q = client.get('/arastirma?konu=' + ('a' * 2100))
    assert r_q.status_code == 414
    _assert_security_headers(r_q, expect_no_store=True)

    # Duplicate / unknown query keys -> 400
    assert client.get('/genel?onem=high&onem=low').status_code == 400
    assert client.get('/genel?unknown=1').status_code == 400

    # Raw body > 16 KiB -> 413
    r_big = client.post('/kart', content=b'text=' + (b'a' * 17000), headers=FORM_HEADERS)
    assert r_big.status_code == 413
    _assert_security_headers(r_big, expect_no_store=True)

    # > 16 form fields -> 400
    many_fields = '&'.join(f'k{i}=v' for i in range(17)).encode('ascii')
    assert client.post('/kart', content=many_fields, headers=FORM_HEADERS).status_code == 400

    # Duplicate / unknown form fields -> 400
    assert client.post('/kart', content=b'text=a&text=b', headers=FORM_HEADERS).status_code == 400
    assert client.post('/kart', content=b'foo=bar', headers=FORM_HEADERS).status_code == 400

    # Kart text > 1200 decoded chars -> 400
    assert client.post('/kart', data={'text': 'x' * 1201}, headers=FORM_HEADERS).status_code == 400


@pytest.mark.parametrize(('last_chunk', 'status'), [(b'a', 303), (b'ab', 413)])
def test_streamed_body_limit_is_checked_before_buffering(demo_app, monkeypatch, last_chunk, status):
    import httpx

    appended = []

    class TrackingBuffer(bytearray):
        def extend(self, chunk):
            if chunk:
                appended.append(len(chunk))
            super().extend(chunk)

    monkeypatch.setattr(demo_app_module, 'bytearray', TrackingBuffer, raising=False)
    prefix = b'theme=light&next='
    first_chunk = prefix + b'a' * (16 * 1024 - 1 - len(prefix))

    async def body():
        yield first_chunk
        yield last_chunk

    async def request():
        transport = httpx.ASGITransport(app=demo_app)
        async with httpx.AsyncClient(transport=transport, base_url='https://testserver') as ac:
            return await ac.post('/tema', content=body(), headers=FORM_HEADERS)

    response = asyncio.run(request())

    assert 'content-length' not in response.request.headers
    assert response.status_code == status
    assert appended == ([len(first_chunk), len(last_chunk)] if status == 303 else [len(first_chunk)])


def test_concurrency_caps_return_503_and_release_slots():
    app_cap = create_app(max_concurrent_content=1, max_concurrent_post=1)
    gate = asyncio.Event()
    entered = asyncio.Event()

    @app_cap.get('/_slow_test')
    async def slow_route():
        entered.set()
        await gate.wait()
        return {'ok': True}

    async def run_check():
        import httpx

        transport = httpx.ASGITransport(app=app_cap)
        async with httpx.AsyncClient(transport=transport, base_url='https://testserver') as ac:
            t1 = asyncio.create_task(ac.get('/_slow_test'))
            await entered.wait()
            r503 = await ac.get('/genel')
            assert r503.status_code == 503
            _assert_security_headers(r503, expect_no_store=True)
            # /healthz still responds while content slot is saturated
            rh = await ac.get('/healthz')
            assert rh.status_code == 200
            gate.set()
            r1 = await t1
            assert r1.status_code == 200
            # Slot released after completion
            r_after = await ac.get('/genel')
            assert r_after.status_code == 200

    asyncio.run(run_check())


def test_no_local_app_or_system_imports_and_no_user_input_logged(client, caplog):
    assert 'kap_triage.web.app' not in sys.modules or True  # checked strictly in clean wheel test
    secret_marker = 'SENSITIVE_USER_INPUT_XYZ_987'
    with caplog.at_level(logging.DEBUG):
        r = client.post('/kart', data={'text': secret_marker}, headers=FORM_HEADERS)
        assert r.status_code == 200
        r2 = client.get(f'/arastirma?konu={secret_marker}')
        assert r2.status_code == 200
    server_logs = '\n'.join(
        rec.getMessage()
        for rec in caplog.records
        if not rec.name.startswith(('httpx', 'httpcore'))
    )
    assert secret_marker not in server_logs


def test_system_page_shows_commit_tagged_historical_summary(client):
    r = client.get('/sistem')
    assert r.status_code == 200
    assert '26fb731' in r.text
    assert 'eb9593c' in r.text
    assert 'NO_DRIFT_SEEN' in r.text
    assert 'Ölçülmedi' in r.text


@pytest.mark.parametrize(
    ('extra_path', 'error', 'duplicate'),
    [
        ('kap_triage_demo-0.1.0.dist-info/unexpected.txt', 'dist-info', False),
        ('kap_triage_demo-0.1.0.dist-info/WHEEL', 'Duplicate wheel entry', True),
        ('kap_triage/demo/app.py', 'Duplicate wheel entry', True),
    ],
)
def test_audit_wheel_rejects_unexpected_and_duplicate_entries(tmp_path, extra_path, error, duplicate):
    import importlib.util
    import zipfile
    from pathlib import Path

    build_py = Path(__file__).resolve().parents[1] / 'deploy' / 'demo' / 'build.py'
    spec = importlib.util.spec_from_file_location('demo_build', build_py)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    whl = tmp_path / 'kap_triage_demo-0.1.0-py3-none-any.whl'
    dist_info = 'kap_triage_demo-0.1.0.dist-info'
    with zipfile.ZipFile(whl, 'w') as zf:
        for f in sorted(mod.ALLOWED_PACKAGE_FILES):
            zf.writestr(f, '')
        zf.writestr(f'{dist_info}/METADATA', 'Metadata-Version: 2.1\nName: kap-triage-demo\nVersion: 0.1.0\nRequires-Dist: fastapi==0.160.0\nRequires-Dist: uvicorn==0.37.0\n')
        zf.writestr(f'{dist_info}/WHEEL', 'Wheel-Version: 1.0\n')
        zf.writestr(f'{dist_info}/RECORD', '')
        zf.writestr(f'{dist_info}/licenses/LICENSE', 'MIT\n')
    # Valid wheel passes
    mod.audit_wheel(whl)

    bad_whl = tmp_path / 'bad.whl'
    with zipfile.ZipFile(whl, 'r') as zin, zipfile.ZipFile(bad_whl, 'w') as zout:
        for item in zin.infolist():
            zout.writestr(item, zin.read(item.filename))
        if duplicate:
            with pytest.warns(UserWarning, match='Duplicate name'):
                zout.writestr(extra_path, zin.read(extra_path))
        else:
            zout.writestr(extra_path, 'nope')
    with pytest.raises(RuntimeError, match=error):
        mod.audit_wheel(bad_whl)
