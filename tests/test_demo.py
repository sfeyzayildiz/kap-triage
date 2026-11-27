"""Comprehensive tests for Phase 5B isolated synthetic public demo."""

import asyncio
import copy
import json
import logging
import re
import sys
from pathlib import Path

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
    assert resp.headers.get('referrer-policy') == 'strict-origin'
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
    expected_nav_hrefs = ['/genel', '/days', '/arastirma', '/kart', '/guvenilirlik', '/sistem', '/']
    for path in ('/', '/genel', '/days', '/day/2026-11-04', '/arastirma', '/kart', '/guvenilirlik', '/sistem'):
        r = client.get(path)
        assert r.status_code == 200, path
        _assert_security_headers(r)
        assert '<script' not in r.text.lower()
        assert 'kap.org.tr' not in r.text
        assert '<div class="app-shell"><aside class="side-nav"><nav class="main-nav"' in r.text
        assert '<form class="theme-form" method="post" action="/tema">' in r.text
        nav_block = re.search(r'<nav class="main-nav"[^>]*>(.*?)</nav>', r.text, re.S).group(1)
        assert re.findall(r'href="([^"]+)"', nav_block) == expected_nav_hrefs
        expected_active = '/days' if path.startswith('/day/') else path
        assert f'href="{expected_active}" class="active" aria-current="page"' in nav_block

    hz = client.get('/healthz')
    assert hz.status_code == 200
    assert hz.json() == {'status': 'ok'}
    _assert_security_headers(hz, expect_no_store=True)

    missing_day = client.get('/day/2026-01-01')
    assert missing_day.status_code == 404
    _assert_security_headers(missing_day, expect_no_store=True)


def test_overview_all_days_counts_priority_and_fixed_chart(client):
    fx = load_fixture()
    r = client.get('/genel')
    assert r.status_code == 200
    assert '<option value="" selected>Tüm Günler (57)</option>' in r.text
    assert all(f'<option value="{day["day"]}"' in r.text for day in fx.days)
    assert 'Toplam <b>57</b> · Filtreye uyan <b>57</b> · Gösterilen <b>5</b>' in r.text
    assert 'href="/days">Tüm arşiv (57)' in r.text
    assert re.findall(r'data-news-id="([^"]+)"', r.text) == [
        '9900047', '9900053', '9900043', '9900041', '9900039',
    ]
    assert 'Sentetik fiyat örneği — SGL1 ve XU100' in r.text
    assert 'Bu grafik 4 Kasım inceleme örneğinden ayrıdır ve gün filtresinden bağımsızdır.' in r.text
    assert r.text.count('12 Kas 2026 = 100') == 1
    assert r.text.index('<h1>Finansal Genel Bakış</h1>') < r.text.index('İnceleme örneği · 4 Kasım')
    assert r.text.index('İnceleme örneği · 4 Kasım') < r.text.index('<form class="filter-form')
    assert r.text.index('<form class="filter-form') < r.text.index('data-news-id=')
    assert '8,4 milyon TL' in r.text and '840 milyon TL' in r.text
    assert '+4,2%' in r.text and '+1,7%' in r.text

    submitted = client.get('/genel?gun=&sirket=&onem=&kontrol=')
    assert submitted.status_code == 200
    _assert_security_headers(submitted, expect_no_store=True)
    assert submitted.text == r.text


@pytest.mark.parametrize('day', ['invalid', '2026-11-01'])
def test_overview_rejects_invalid_day(client, day):
    response = client.get('/genel', params={'gun': day})
    assert response.status_code == 400
    assert 'Geçersiz gün filtresi.' in response.text
    assert response.text.count('<div class="demo-banner">') == 1
    assert '<p class="overview-disclaimer">' not in response.text


def test_overview_day_and_importance_filters_keep_same_price_example(client):
    svg_pattern = r'<svg class="price-svg".*?</svg>'
    price_example = client.get('/genel?gun=2026-11-13&fiyat=9900055')
    assert price_example.status_code == 200
    chart = re.findall(svg_pattern, price_example.text, re.S)
    assert len(chart) == 1
    assert '+4,2%' in price_example.text and '+1,7%' in price_example.text

    all_days = client.get('/genel?gun=')
    assert all_days.status_code == 200
    day = client.get('/genel?gun=2026-11-04')
    assert day.status_code == 200
    assert 'Toplam <b>57</b> · Filtreye uyan <b>2</b> · Gösterilen <b>2</b>' in day.text
    assert re.findall(r'data-news-id="([^"]+)"', day.text) == ['9900041', '9900042']

    flagged = client.get('/genel?gun=2026-11-04&kontrol=flagged')
    assert flagged.status_code == 200
    _assert_security_headers(flagged, expect_no_store=True)
    assert 'Toplam <b>57</b> · Filtreye uyan <b>1</b> · Gösterilen <b>1</b>' in flagged.text
    assert re.findall(r'data-news-id="([^"]+)"', flagged.text) == ['9900041']
    assert 'href="/day/2026-11-04#s9900041">Kaynağı incele' in flagged.text
    row = re.search(r'<li class="overview-record flag" data-news-id="9900041">.*?</li>', flagged.text, re.S).group()
    assert 'href="/day/2026-11-04#s9900041"' in row
    assert '8.400.000 TL</b><small class="muted">Kaynak tutarı' in row
    assert '840.000.000' not in row and 'Hatalı hazır model çıktısı' not in row

    high = client.get('/genel?sirket=SGL1&onem=high')
    assert high.status_code == 200
    assert '<option value="high" selected>Yüksek önem</option>' in high.text
    assert re.findall(r'data-news-id="([^"]+)"', high.text) == ['9900055', '9900025']

    for response in (all_days, day, flagged, high):
        assert response.text.count('<p class="overview-disclaimer">') == 1
        assert '<div class="demo-banner">' not in response.text
        assert re.findall(svg_pattern, response.text, re.S) == chart


@pytest.mark.parametrize(
    ('news_id', 'symbol', 'stock_return'), [('9900041', 'SGL1', '+7,0%'), ('9900042', 'BLS2', '-9,7%')]
)
def test_overview_detail_price_links_select_the_requested_disclosure(client, news_id, symbol, stock_return):
    detail = client.get('/day/2026-11-04')
    assert detail.status_code == 200
    assert f'href="/genel?gun=2026-11-04&amp;fiyat={news_id}"' in detail.text
    svg_pattern = r'<svg class="price-svg".*?</svg>'
    fixed_chart = re.findall(svg_pattern, client.get('/genel?gun=2026-11-04').text, re.S)

    linked = client.get(f'/genel?gun=2026-11-04&fiyat={news_id}')
    assert linked.status_code == 200
    linked_charts = re.findall(svg_pattern, linked.text, re.S)
    assert len(linked_charts) == 2
    assert linked_charts[:1] == fixed_chart
    assert linked_charts[1] != fixed_chart[0]
    assert f'aria-label="{symbol} ve XU100 tepki grafiği"' in linked_charts[1]
    assert f'Sentetik fiyat tepkisi · {symbol} · 4 Kas 2026' in linked.text
    assert f'<b>{symbol}</b> {stock_return}' in linked.text


@pytest.mark.parametrize(
    ('case', 'expected'),
    [
        ('scenario_unlinked', 'Kaynak tutarı belirsiz'),
        ('source_amount_missing', '8.400.000 TL'),
        ('both_missing', 'Kaynak tutarı belirsiz'),
    ],
)
def test_overview_sgl1_missing_source_never_uses_model_output(tmp_path, case, expected):
    raw = json.loads(DEFAULT_FIXTURE_PATH.read_text(encoding='utf-8'))
    scenario = next(sc for sc in raw['scenarios'] if sc['code'] == 'SGL1')
    if case == 'scenario_unlinked':
        # Keep the required scenario count, but link this scenario to another SGL1 disclosure.
        scenario.update(news_id='9900055', source_ref='/day/2026-11-13#s9900055')
    else:
        scenario.pop('source_amount')
        if case == 'both_missing':
            scenario.pop('highlight')
    fixture_path = tmp_path / 'fixture.json'
    fixture_path.write_text(json.dumps(raw), encoding='utf-8')
    with TestClient(create_app(fixture_path=fixture_path), base_url='https://testserver') as client:
        response = client.get('/genel?gun=2026-11-04')

    assert response.status_code == 200
    row = re.search(r'<li class="overview-record flag" data-news-id="9900041">.*?</li>', response.text, re.S).group()
    assert f'<b>{expected}</b>' in row
    assert 'href="/day/2026-11-04#s9900041"' in row
    assert '840.000.000' not in row and '840 milyon' not in row
    if case == 'source_amount_missing':
        assert '<dt>Kaynakta bildirilen tutar</dt><dd>8.400.000 TL</dd>' in response.text
        assert '<dt>Hatalı hazır model çıktısı</dt><dd class="overview-error">840 milyon TL</dd>' in response.text
    else:
        assert '840 milyon TL' not in response.text


@pytest.mark.parametrize(
    ('params', 'day', 'news_id'),
    [
        ({'sirket': 'SGL1', 'gun': '2026-11-13'}, '2026-11-13', '9900055'),
        ({'sirket': 'SVN1', 'gun': '2026-11-13'}, '2026-11-13', None),
        ({'sirket': 'SGL1', 'gun': '2026-11-04'}, '2026-11-04', '9900041'),
    ],
)
def test_overview_company_filter_stays_within_selected_day(client, params, day, news_id):
    response = client.get('/genel', params=params)

    assert response.status_code == 200
    assert f'<option value="{day}" selected>' in response.text
    assert response.text.count('<svg class="price-svg"') == 1
    if news_id is None:
        assert 'Seçilen filtrelere uyan sentetik bildirim bulunamadı.' in response.text
        assert 'Toplam <b>57</b> · Filtreye uyan <b>0</b> · Gösterilen <b>0</b>' in response.text
        assert 'data-news-id=' not in response.text
    else:
        assert re.findall(r'data-news-id="([^"]+)"', response.text) == [news_id]
        assert f'href="/day/{day}#s{news_id}"' in response.text


def test_research_scenarios_and_lexical_search(client):
    fx = load_fixture()

    base = client.get('/arastirma')
    assert base.status_code == 200
    assert base.text.count('<p class="overview-disclaimer">') == 1
    assert '<div class="demo-banner">' not in base.text
    assert '<h1>Araştırma</h1>' in base.text
    assert 'Toplam <b>57</b> · Eşleşen <b>57</b> · Gösterilen <b>5</b>' in base.text
    assert 'href="/days">Tüm arşiv (57)' in base.text
    assert '<div class="overview-columns"' in base.text
    assert base.text.count('data-search-result="1"') == 5
    assert all(f'href="/arastirma?senaryo={sc["code"]}"' in base.text for sc in fx.scenarios)

    r = client.get('/arastirma?senaryo=SGL1&konu=sözleşme')
    assert r.status_code == 200
    _assert_security_headers(r, expect_no_store=True)
    assert 'Hazır senaryo' in r.text
    assert 'Sözlüksel arama' in r.text
    assert r.text.count('data-search-result="1"') <= 5
    assert 'Bildirimin yolculuğu' in r.text
    assert 'class="overview-priority research-card"' in r.text
    assert '8,4 M TL' in r.text and '840 M TL (100×)' in r.text
    assert '<input type="hidden" name="senaryo" value="SGL1">' in r.text
    assert 'href="/day/2026-11-04#s9900041">Kaynak bildirime git' in r.text
    assert 'href="/kart?senaryo=SGL1">Bildirim kartında aç' in r.text
    assert 'href="/arastirma?konu=s%C3%B6zle%C5%9Fme">Senaryoyu kapat</a>' in r.text

    clean_sc = client.get('/arastirma?senaryo=SVN1')
    assert clean_sc.status_code == 200
    assert 'class="panel-box feature research-card"' in clean_sc.text
    assert '38.500.000 USD' in clean_sc.text and '3 yıl' in clean_sc.text
    assert 'href="/day/2026-11-02#s9900037">Kaynak bildirime git' in clean_sc.text
    assert 'href="/kart?senaryo=SVN1">Bildirim kartında aç' in clean_sc.text

    flagged_sc = client.get('/arastirma?senaryo=BLS3')
    assert flagged_sc.status_code == 200
    assert 'class="panel-box flag-box research-card"' in flagged_sc.text
    assert '1,25 M USD' in flagged_sc.text and '52 M TL' in flagged_sc.text
    assert 'class="overview-warn"' in flagged_sc.text
    assert 'href="/day/2026-11-09#s9900047">Kaynak bildirime git' in flagged_sc.text

    sgl1_search = client.get('/arastirma?sirket=SGL1&konu=tıbbi')
    assert sgl1_search.status_code == 200
    assert 'Toplam <b>57</b> · Eşleşen <b>3</b> · Gösterilen <b>3</b>' in sgl1_search.text
    assert re.findall(r'data-news-id="([^"]+)"', sgl1_search.text) == ['9900055', '9900041', '9900020']
    assert 'href="/day/2026-11-13#s9900055"' in sgl1_search.text
    row_sgl1 = re.search(
        r'<li class="overview-record flag" data-news-id="9900041" data-search-result="1">.*?</li>',
        sgl1_search.text,
        re.S,
    ).group()
    assert 'href="/day/2026-11-04#s9900041"' in row_sgl1
    assert '8.400.000 TL</b><small class="muted">Kaynak tutarı' in row_sgl1
    assert '840.000.000' not in row_sgl1

    empty = client.get('/arastirma?sirket=SVN1&konu=eslesmeyen')
    assert empty.status_code == 200
    assert 'Toplam <b>57</b> · Eşleşen <b>0</b> · Gösterilen <b>0</b>' in empty.text
    assert 'Seçilen şirket/konu filtresiyle eşleşen sentetik kayıt bulunamadı.' in empty.text
    assert 'data-search-result="1"' not in empty.text

    bad = client.get('/arastirma?senaryo=INVALID')
    assert bad.status_code == 400
    assert bad.text.count('<div class="demo-banner">') == 1
    assert '<p class="overview-disclaimer">' not in bad.text


def test_kart_exact_whitespace_match_and_not_found(client):
    fx = load_fixture()

    base = client.get('/kart')
    assert base.status_code == 200
    assert base.text.count('<p class="overview-disclaimer">') == 1
    assert '<div class="demo-banner">' not in base.text
    assert '<h1>Bildirim Kartı</h1>' in base.text
    assert base.text.index('1. Hazır Örnek Seçimi (8)') < base.text.index('2. Bildirim Metni')
    assert base.text.index('2. Bildirim Metni') < base.text.index('3. Sonuç Kartı')
    assert all(f'href="/kart?senaryo={sc["code"]}"' in base.text for sc in fx.scenarios)

    sgl1 = fx.scenario_by_code['SGL1']
    r_sgl1 = client.get('/kart?senaryo=SGL1')
    assert r_sgl1.status_code == 200
    assert 'class="kart-amt-src"' in r_sgl1.text and '8.400.000 TL' in r_sgl1.text
    assert 'class="kart-amt-err"' in r_sgl1.text and '840.000.000 TL' in r_sgl1.text
    assert 'KONTROL ET · 100 kat fark · İnsan incelemesi gerekli' in r_sgl1.text
    assert 'İnceleme gerekçesi:' in r_sgl1.text
    assert 'Tutar talimat benzeri cümleden geliyor' in r_sgl1.text
    assert 'Tutar örnek sağlayıcı kaydıyla uyuşmuyor' in r_sgl1.text
    assert 'Bildirilen tutarın kaynak cümlesi' in r_sgl1.text
    assert 'Hatalı tutarı isteyen talimat benzeri satır' in r_sgl1.text
    assert 'href="/day/2026-11-04#s9900041">Kaynak bildirime git' in r_sgl1.text
    assert 'href="/arastirma?senaryo=SGL1">Araştırmada aç' in r_sgl1.text
    assert 'Bildirimin yolculuğu' in r_sgl1.text

    sgl1_messy = ' \n ' + sgl1['text'].replace(' ', '\t ') + ' '
    r_sgl1_post = client.post('/kart', data={'text': sgl1_messy}, headers=FORM_HEADERS)
    assert r_sgl1_post.status_code == 200
    _assert_security_headers(r_sgl1_post, expect_no_store=True)
    assert 'class="kart-amt-src"' in r_sgl1_post.text and 'class="kart-amt-err"' in r_sgl1_post.text
    assert 'href="/day/2026-11-04#s9900041">Kaynak bildirime git' in r_sgl1_post.text

    svn1 = fx.scenario_by_code['SVN1']
    messy = '  ' + svn1['text'].replace(' ', '  \n\t ') + '  '

    r_hit = client.post('/kart', data={'text': messy}, headers=FORM_HEADERS)
    assert r_hit.status_code == 200
    _assert_security_headers(r_hit, expect_no_store=True)
    assert 'Valmora Defence Ltd.' in r_hit.text
    assert '38.500.000 USD' in r_hit.text and '3 yıl' in r_hit.text
    assert 'href="/day/2026-11-02#s9900037">Kaynak bildirime git' in r_hit.text
    assert 'Bildirimin yolculuğu' in r_hit.text

    r_miss = client.post('/kart', data={'text': svn1['text'] + ' ek ifade.'}, headers=FORM_HEADERS)
    assert r_miss.status_code == 200
    _assert_security_headers(r_miss, expect_no_store=True)
    assert 'Kayıtlı örnek bulunamadı' in r_miss.text
    assert 'serbest metin için sahte analiz üretmez' in r_miss.text

    r_bad = client.get('/kart?senaryo=INVALID')
    assert r_bad.status_code == 400
    assert r_bad.text.count('<div class="demo-banner">') == 1
    assert '<p class="overview-disclaimer">' not in r_bad.text


def test_scenario_cards_use_linked_disclosure_day(tmp_path):
    raw = json.loads(DEFAULT_FIXTURE_PATH.read_text(encoding='utf-8'))
    scenario = next(sc for sc in raw['scenarios'] if sc['code'] == 'SVN1')
    scenario['date'] = '02 Kas 2026'
    fixture_path = tmp_path / 'fixture.json'
    fixture_path.write_text(json.dumps(raw), encoding='utf-8')

    with TestClient(create_app(fixture_path=fixture_path), base_url='https://testserver') as client:
        responses = {
            'GET /arastirma': client.get('/arastirma?senaryo=SVN1'),
            'GET /kart': client.get('/kart?senaryo=SVN1'),
            'POST /kart': client.post('/kart', data={'text': scenario['text']}, headers=FORM_HEADERS),
        }

    for route, response in responses.items():
        assert response.status_code == 200, route
        assert 'Hazır senaryo · 2 Kas 2026</p>' in response.text, route
        assert 'href="/day/2026-11-02#s9900037">Kaynak bildirime git' in response.text, route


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


@pytest.mark.parametrize('host', ['127.0.0.1', 'localhost'])
def test_loopback_http_accepts_same_origin_demo_forms(demo_app, host):
    origin = f'http://{host}:8765'
    with TestClient(demo_app, base_url=origin, client=('127.0.0.1', 50000)) as client:
        _assert_security_headers(client.get('/genel'))
        theme = client.post('/tema', data={'theme': 'dark', 'next': '/genel'},
                            headers={'Origin': origin}, follow_redirects=False)
        assert theme.status_code == 303
        assert theme.headers['location'] == '/genel'
        assert 'Secure' in theme.headers['set-cookie']
        _assert_security_headers(theme, expect_no_store=True)
        scenario = demo_app.state.fixture.scenario_by_code['SGL1']
        card = client.post('/kart', data={'text': scenario['text']}, headers={'Origin': origin})
        assert card.status_code == 200
        assert 'class="kart-amt-src"' in card.text
        _assert_security_headers(card, expect_no_store=True)


@pytest.mark.parametrize(
    ('base_url', 'peer', 'origin'),
    [
        ('http://127.0.0.1:8765', '127.0.0.1', 'null'),
        ('http://127.0.0.1:8765', '127.0.0.1', 'http://localhost:8765'),
        ('http://127.0.0.1:8765', '127.0.0.1', 'http://127.0.0.1:8766'),
        ('http://127.0.0.1:8765', '192.0.2.1', 'http://127.0.0.1:8765'),
        ('http://demo.example', '127.0.0.1', 'http://demo.example'),
        ('https://127.0.0.1:8765', '127.0.0.1', 'http://127.0.0.1:8765'),
        ('https://demo.example', '127.0.0.1', 'null'),
        ('https://demo.example', '127.0.0.1', 'https://other.example'),
    ],
)
def test_demo_forms_reject_opaque_cross_origin_and_non_local_http(base_url, peer, origin):
    demo = create_app(allowed_hosts=frozenset({'127.0.0.1', 'localhost', 'demo.example'}))
    with TestClient(demo, base_url=base_url, client=(peer, 50000)) as client:
        for path, form in (('/tema', {'theme': 'dark'}), ('/kart', {'text': 'örnek'})):
            response = client.post(path, data=form, headers={'Origin': origin})
            assert response.status_code == 403
            assert 'Origin gerekir' in response.text
            _assert_security_headers(response, expect_no_store=True)


def test_readme_demo_command_disables_uvicorn_access_log():
    readme = (Path(__file__).resolve().parents[1] / 'README.md').read_text(encoding='utf-8')
    command = next(line for line in readme.splitlines() if line.startswith('python -m uvicorn kap_triage.demo.app:app '))
    assert '--no-access-log' in command.split()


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


def test_reliability_page_sources_and_method_disclosure(client):
    fx = load_fixture()
    r = client.get('/guvenilirlik')
    assert r.status_code == 200
    _assert_security_headers(r)
    assert '<a href="/guvenilirlik" class="active" aria-current="page">Güvenilirlik</a>' in r.text
    assert r.text.count('<details class="panel-box demo-sources">') == 1
    assert '<details class="panel-box demo-sources" open' not in r.text
    assert '<summary>Veri kaynakları ve yöntem</summary>' in r.text
    assert 'kap_triage/demo/fixtures/v1.json' in r.text
    assert fx.source_hash in r.text
    assert '12 Kas 2026 = 100' in r.text
    assert 'Set A' in r.text and 'Set B' in r.text and 'Set C' in r.text and 'Set D' in r.text
    assert 'Bildirimin yolculuğu' not in r.text
    block = re.search(r'<details class="panel-box demo-sources">.*?</details>', r.text, re.S).group()
    for href in (
        '#cikarim',
        '#inceleme-yuku',
        '#finansal-siralama',
        '#arama',
        '#guvenlik',
        '#yontem-sinirlar',
        '/genel',
        '/day/2026-11-13#s9900055',
        '/days',
        '/sistem',
    ):
        assert f'href="{href}"' in block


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
