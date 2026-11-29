"""Comprehensive tests for Phase 5B isolated synthetic public demo."""

import asyncio
import base64
import copy
import csv
import hashlib
import html
import importlib.util
import io
import json
import logging
import re
import stat
import subprocess
import sys
from pathlib import Path
from xml.etree import ElementTree
import zipfile

from fastapi.testclient import TestClient
import pytest

from kap_triage.demo import app as demo_app_module
from kap_triage.demo.app import CSP, LOCAL_THEME_COOKIE, THEME_COOKIE, create_app
from kap_triage.demo.fixture import (
    DEFAULT_FIXTURE_PATH,
    FixtureError,
    build_overview_svg_data,
    load_fixture,
    validate_fixture_dict,
)
from kap_triage.web.demo_render import overview_svg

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


@pytest.mark.parametrize('theme', ['light', 'dark'])
def test_csp_hash_matches_rendered_styles_for_both_themes(client, theme):
    client.cookies.set(THEME_COOKIE, theme)
    scenario = load_fixture().scenario_by_code['SGL1']
    responses = [
        (client.get(path), 200, '')
        for path in ('/', '/genel', '/days', '/day/2026-11-04', '/arastirma?senaryo=SGL1',
                     '/kart?senaryo=SGL1', '/guvenilirlik', '/sistem')
    ]
    responses.extend([
        (client.get('/missing'), 404, ''),
        (client.get('/genel?fiyat=9900055'), 200, '<svg class="price-svg"'),
        (client.post('/kart', data={'text': scenario['text']}, headers=FORM_HEADERS), 200, 'class="kart-amt-src"'),
        (client.post('/arastirma', data={'konu': 'tıbbi'}, headers=FORM_HEADERS), 200, 'data-search-result="1"'),
    ])
    for response, status, marker in responses:
        assert response.status_code == status
        assert marker in response.text
        _assert_security_headers(response, expect_no_store=True)
        assert response.headers['vary'] == 'Cookie'
        assert f'data-theme="{theme}"' in response.text
        css, = re.findall(r'<style>(.*?)</style>', response.text, re.DOTALL)
        digest = base64.b64encode(hashlib.sha256(css.encode('utf-8')).digest()).decode('ascii')
        csp = response.headers['content-security-policy'].split('; ')
        assert f"style-src 'sha256-{digest}'" in csp
        assert "style-src-attr 'none'" in csp
        assert 'unsafe-inline' not in response.headers['content-security-policy']
        assert not re.search(r'<[^>]+\sstyle\s*=', response.text, re.IGNORECASE)


@pytest.mark.parametrize('method, path', [
    ('GET', '/genel/'), ('GET', '/day/2026-11-04/'), ('POST', '/arastirma/'), ('POST', '/tema/'),
    ('GET', '/docs'), ('GET', '/openapi.json'), ('GET', '/api/v1/days'),
])
def test_only_registered_routes_without_slash_redirects(client, method, path):
    response = client.request(method, path, headers=FORM_HEADERS, follow_redirects=False)
    assert response.status_code == 404
    assert 'location' not in response.headers
    _assert_security_headers(response, expect_no_store=True)


def test_overview_all_days_counts_priority_and_fixed_chart(client):
    fx = load_fixture()
    r = client.get('/genel')
    assert r.status_code == 200
    assert '<option value="" selected>Tüm Günler (57)</option>' in r.text
    assert all(f'<option value="{day["day"]}"' in r.text for day in fx.days)
    assert 'Toplam <b>57</b> · Filtreye uyan <b>57</b> · Gösterilen <b>5</b>' in r.text
    assert 'href="/days">Tüm arşiv (57)' in r.text
    shown = re.findall(r'data-news-id="([^"]+)"', r.text)
    level = {'high': 3, 'medium': 2, 'low': 1}
    flagged = sorted((d for d in fx.disclosures if d['needs_review']), key=lambda d: d['published_at'], reverse=True)
    unflagged = sorted(
        (d for d in fx.disclosures if not d['needs_review']),
        key=lambda d: (level[d['importance']['level']], d['importance']['score'], d['published_at']),
        reverse=True,
    )
    assert shown == [d['news_id'] for d in flagged + unflagged][:5]
    assert 'Sentetik fiyat örneği — SGL1 ve XU100' in r.text
    assert '<div class="independence-note" role="note">' in r.text and 'neden-sonuç ilişkisi göstermez' in r.text
    assert r.text.count('12 Kas 2026 = 100') == 1
    assert r.text.index('<h1>Genel bakış</h1>') < r.text.index('İnceleme örneği · 4 Kasım')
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
    assert '<b>8,4 M TL</b><small class="muted amount-src">Kaynakta yazan tutar</small>' in row
    assert '840.000.000' not in row and 'Savunmasız model çıktısı' not in row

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
        assert (
            '<dt>Savunmasız model çıktısı (sentetik senaryo)</dt><dd class="overview-error">840 milyon TL</dd>'
            in response.text
        )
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
    assert '<h1>Şirket araştırması</h1>' in base.text
    assert 'Toplam <b>57</b> · Eşleşen <b>57</b> · Gösterilen <b>5</b>' in base.text
    assert 'href="/days">Tüm arşiv (57)' in base.text
    assert '<div class="overview-columns v5"' in base.text
    assert base.text.count('data-search-result="1"') == 5
    assert all(f'href="/arastirma?senaryo={sc["code"]}"' in base.text for sc in fx.scenarios)

    r = client.post('/arastirma', data={'senaryo': 'SGL1', 'konu': 'sözleşme'}, headers=FORM_HEADERS)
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
    assert 'href="/kart?senaryo=SGL1">Metin analizinde aç' in r.text
    assert 'form="research-context">Senaryoyu kapat</button>' in r.text
    assert 'form="research-context" name="senaryo" value="SVN1"' in r.text
    assert 'name="konu" value="sözleşme"' in r.text
    assert not re.search(r'href="[^"]*konu=', r.text)
    assert not r.request.url.query

    clean_sc = client.get('/arastirma?senaryo=SVN1')
    assert clean_sc.status_code == 200
    assert 'class="panel-box feature research-card"' in clean_sc.text
    assert '38.500.000 USD' in clean_sc.text and '3 yıl' in clean_sc.text
    assert 'href="/day/2026-11-02#s9900037">Kaynak bildirime git' in clean_sc.text
    assert 'href="/kart?senaryo=SVN1">Metin analizinde aç' in clean_sc.text

    flagged_sc = client.get('/arastirma?senaryo=BLS3')
    assert flagged_sc.status_code == 200
    assert 'class="panel-box flag-box research-card"' in flagged_sc.text
    assert '1,25 M USD' in flagged_sc.text and '52 M TL' in flagged_sc.text
    assert 'class="overview-warn"' in flagged_sc.text
    assert 'href="/day/2026-11-09#s9900047">Kaynak bildirime git' in flagged_sc.text

    sgl1_search = client.post('/arastirma', data={'sirket': 'SGL1', 'konu': 'tıbbi'}, headers=FORM_HEADERS)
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
    assert '<b>8,4 M TL</b><small class="muted amount-src">Kaynakta yazan tutar</small>' in row_sgl1
    assert '840.000.000' not in row_sgl1

    empty = client.post('/arastirma', data={'sirket': 'SVN1', 'konu': 'eslesmeyen'}, headers=FORM_HEADERS)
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
    assert '<h1>Metin analizi</h1>' in base.text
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
    assert 'Tutar örnek sağlayıcı kaydından 2 kattan fazla farklı' in r_sgl1.text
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

    topic = 'yalnızca-birinci-istemci'
    research = c1.post('/arastirma', data={'konu': topic}, headers=FORM_HEADERS)
    assert topic in research.text
    _assert_security_headers(research, expect_no_store=True)
    assert 'set-cookie' not in research.headers
    assert topic not in c1.get('/arastirma').text
    assert topic not in c2.get('/arastirma').text


@pytest.mark.parametrize('host', ['127.0.0.1', 'localhost'])
def test_loopback_http_accepts_same_origin_demo_forms(demo_app, host):
    origin = f'http://{host}:8765'
    with TestClient(demo_app, base_url=origin, client=('127.0.0.1', 50000)) as client:
        _assert_security_headers(client.get('/genel'))
        theme = client.post('/tema', data={'theme': 'dark', 'next': '/genel'},
                            headers={'Origin': origin}, follow_redirects=False)
        assert theme.status_code == 303
        assert theme.headers['location'] == '/genel'
        # Browsers drop Secure and __Host- cookies on http://, so loopback HTTP uses its own cookie.
        sc = theme.headers['set-cookie']
        assert sc.startswith(f'{LOCAL_THEME_COOKIE}=dark;')
        assert 'Secure' not in sc and 'HttpOnly' in sc and 'SameSite=Strict' in sc and 'Domain=' not in sc
        _assert_security_headers(theme, expect_no_store=True)
        # Round trip like a browser: the cookie jar must send it back and the page must switch.
        assert 'data-theme="dark"' in client.get('/genel').text
        client.post('/tema', data={'theme': 'light', 'next': '/genel'}, headers={'Origin': origin})
        assert 'data-theme="light"' in client.get('/genel').text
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
    demo = create_app(allowed_hosts=frozenset({'127.0.0.1', 'localhost', 'demo.example'}), public_mode=False)
    with TestClient(demo, base_url=base_url, client=(peer, 50000)) as client:
        for path, form in (('/tema', {'theme': 'dark'}), ('/kart', {'text': 'örnek'})):
            response = client.post(path, data=form, headers={'Origin': origin})
            assert response.status_code == 403
            assert 'Origin gerekir' in response.text
            _assert_security_headers(response, expect_no_store=True)


@pytest.mark.parametrize('hosts, origins', [
    (frozenset(), frozenset()),
    (frozenset({'demo.example'}), frozenset()),
    (frozenset({'*.example'}), frozenset({'https://*.example'})),
    (frozenset({'demo.example'}), frozenset({'http://demo.example'})),
    (frozenset({'demo.example'}), frozenset({'https://other.example'})),
])
def test_public_demo_requires_valid_explicit_configuration(hosts, origins):
    with pytest.raises(ValueError):
        create_app(public_mode=True, allowed_hosts=hosts, allowed_origins=origins)


def test_public_exact_host_origin_and_no_loopback_http(monkeypatch):
    monkeypatch.setenv('KAP_DEMO_PUBLIC', '1')
    monkeypatch.setenv('KAP_DEMO_ALLOWED_HOSTS', 'demo.example, other.example, localhost:8765')
    monkeypatch.setenv('KAP_DEMO_ALLOWED_ORIGINS', 'https://demo.example, https://other.example, https://localhost:8765')
    demo = create_app()
    # The public proxy terminates HTTPS. The app only receives the original Host and Origin.
    with TestClient(demo, base_url='http://demo.example', client=('127.0.0.1', 50000)) as client:
        assert client.post('/arastirma', data={'konu': 'tıbbi'}, headers={'Origin': 'https://demo.example'}).status_code == 200
        for headers in (
            [('Host', 'demo.example'), ('Host', 'demo.example')],
            [('Host', 'demo.example'), ('Host', 'other.example')],
            [('Host', 'demo.example, other.example')],
            [('Host', 'demo.example:444')],
            [('Host', 'unknown.example'), ('X-Forwarded-Host', 'demo.example')],
        ):
            response = client.get('/genel', headers=headers)
            assert response.status_code == 403
            _assert_security_headers(response, expect_no_store=True)

        for headers in (
            [('Origin', 'https://other.example')],
            [('Origin', 'https://demo.example'), ('Origin', 'https://demo.example')],
            [('Origin', 'https://demo.example, https://other.example')],
            [('Host', 'localhost:8765'), ('Origin', 'http://localhost:8765')],
        ):
            # Wrong origin must win over unsupported media type and malformed body.
            response = client.post('/arastirma', content=b'konu=%FF', headers=headers)
            assert response.status_code == 403
            _assert_security_headers(response, expect_no_store=True)


def test_public_mode_ignores_and_never_sets_the_local_theme_cookie(monkeypatch):
    monkeypatch.setenv('KAP_DEMO_PUBLIC', '1')
    monkeypatch.setenv('KAP_DEMO_ALLOWED_HOSTS', 'demo.example')
    monkeypatch.setenv('KAP_DEMO_ALLOWED_ORIGINS', 'https://demo.example')
    demo = create_app()
    with TestClient(demo, base_url='https://demo.example', client=('127.0.0.1', 50000)) as client:
        page = client.get('/genel', headers={'Cookie': f'{LOCAL_THEME_COOKIE}=dark'})
        assert 'data-theme="light"' in page.text
        theme = client.post(
            '/tema', data={'theme': 'dark', 'next': '/genel'},
            headers={'Origin': 'https://demo.example'}, follow_redirects=False,
        )
        sc = theme.headers['set-cookie']
        assert sc.startswith(f'{THEME_COOKIE}=dark;') and 'Secure' in sc
        assert LOCAL_THEME_COOKIE not in sc
        assert 'data-theme="dark"' in client.get('/genel').text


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

    # Malformed percent-encoding and invalid UTF-8 in POST body -> 400
    assert client.post('/kart', content=b'text=%ZZ', headers=FORM_HEADERS).status_code == 400
    assert client.post('/kart', content=b'text=%2', headers=FORM_HEADERS).status_code == 400
    assert client.post('/kart', content=b'text=%ff', headers=FORM_HEADERS).status_code == 400
    assert client.post('/kart', content=b'text=\xff', headers=FORM_HEADERS).status_code == 400

    # Raw query > 2 KiB -> 414
    r_q = client.get('/arastirma?sirket=' + ('a' * 2100))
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
    duplicate_length = [*FORM_HEADERS.items(), ('Content-Length', '6'), ('Content-Length', '6')]
    assert client.post('/kart', content=b'text=a', headers=duplicate_length).status_code == 400

    # Kart text > 1200 decoded chars -> 400
    assert client.post('/kart', data={'text': 'x' * 1201}, headers=FORM_HEADERS).status_code == 400


@pytest.mark.parametrize('content_types', [
    ('application/x-www-form-urlencoded', 'application/json'),
    ('application/json', 'application/x-www-form-urlencoded'),
    ('application/x-www-form-urlencoded', 'application/x-www-form-urlencoded'),
])
def test_duplicate_content_type_rejected(client, content_types):
    headers = [('Origin', HTTPS_ORIGIN), *(('Content-Type', value) for value in content_types)]
    response = client.post('/kart', content=b'text=abc', headers=headers)
    assert response.status_code == 400
    assert '<p>Yinelenen Content-Type başlığı.</p>' in response.text
    _assert_security_headers(response, expect_no_store=True)


@pytest.mark.parametrize(('value', 'reason'), [
    ('%ZZ', 'Bozuk yüzde kodlaması.'),
    ('%2', 'Bozuk yüzde kodlaması.'),
    ('%ff', 'Geçersiz UTF-8 sorgu dizisi.'),
])
def test_get_rejects_invalid_encoding_on_allowed_parameter(client, value, reason):
    assert client.get('/arastirma?sirket=SVN1').status_code == 200
    response = client.get(f'/arastirma?sirket={value}')
    assert response.status_code == 400
    assert f'<p>{reason}</p>' in response.text
    _assert_security_headers(response, expect_no_store=True)


def test_research_rejects_url_text_and_malformed_or_duplicate_body_keys(client):
    url_text = client.get('/arastirma?konu=search-term')
    assert url_text.status_code == 400
    assert '<p>Bilinmeyen sorgu parametresi.</p>' in url_text.text
    assert client.get('/arastirma?senaryo=SVN1&senaryo=SGL1').status_code == 400
    assert client.post('/arastirma?senaryo=SGL1', data={'konu': 'text'}, headers=FORM_HEADERS).status_code == 400
    for body in (b'konu=%ZZ', b'konu=%ff', b'konu=%00', b'konu=first&kon%75=second', b'unknown=word'):
        response = client.post('/arastirma', content=body, headers=FORM_HEADERS)
        assert response.status_code == 400
        _assert_security_headers(response, expect_no_store=True)
    response = client.post('/arastirma', data={'konu': 'x' * 81}, headers=FORM_HEADERS)
    assert response.status_code == 400


def test_research_and_modified_card_escape_untrusted_text(client):
    payload = '"><svg onload=alert(1)></svg></textarea><script>alert(2)</script>'
    research = client.post('/arastirma', data={'konu': payload}, headers=FORM_HEADERS)
    scenario = load_fixture().scenario_by_code['SVN1']
    card = client.post('/kart', data={'text': scenario['text'] + ' ' + payload}, headers=FORM_HEADERS)
    for response in (research, card):
        assert response.status_code == 200
        _assert_security_headers(response, expect_no_store=True)
        assert '&lt;svg onload=alert(1)&gt;' in response.text
        assert '<svg onload=' not in response.text
        assert '<script>' not in response.text
    assert 'Kayıtlı örnek bulunamadı' in card.text
    assert 'class="kart-amt-src"' not in card.text


def test_shared_overview_svg_escapes_attribute_and_keeps_chart_presentation():
    item = load_fixture().disclosure_by_id['9900055']
    data = build_overview_svg_data(item['price_chart'])
    symbol = '"><image onload="alert(1)"/>'
    svg = ElementTree.fromstring(overview_svg(symbol, data))
    assert svg.attrib['aria-label'].startswith(symbol)
    assert svg.find('image') is None
    assert len(svg.findall('polyline')) >= 2
    assert svg.find('polyline').attrib['stroke'].startswith('var(')
    assert all('style' not in node.attrib for node in svg.iter())


@pytest.mark.parametrize(('path', 'prefix', 'at_limit'), [
    ('/tema', b'theme=light&next=', 303),
    ('/arastirma', b'konu=', 400),  # The body fits the byte limit, but the decoded topic is too long.
])
@pytest.mark.parametrize('last_chunk', [b'a', b'ab'])
def test_streamed_body_limit_is_checked_before_buffering(demo_app, monkeypatch, path, prefix, at_limit, last_chunk):
    import httpx

    appended = []

    class TrackingBuffer(bytearray):
        def extend(self, chunk):
            if chunk:
                appended.append(len(chunk))
            super().extend(chunk)

    monkeypatch.setattr(demo_app_module, 'bytearray', TrackingBuffer, raising=False)
    first_chunk = prefix + b'a' * (16 * 1024 - 1 - len(prefix))

    async def body():
        yield first_chunk
        yield last_chunk

    async def request():
        transport = httpx.ASGITransport(app=demo_app)
        async with httpx.AsyncClient(transport=transport, base_url='https://testserver') as ac:
            return await ac.post(path, content=body(), headers=FORM_HEADERS)

    response = asyncio.run(request())

    assert 'content-length' not in response.request.headers
    assert response.status_code == (at_limit if len(last_chunk) == 1 else 413)
    assert appended == ([len(first_chunk), len(last_chunk)] if len(last_chunk) == 1 else [len(first_chunk)])
    _assert_security_headers(response, expect_no_store=True)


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


@pytest.mark.parametrize('cancel_first', [False, True], ids=['completion', 'cancellation'])
def test_post_concurrency_cap_and_slot_release(cancel_first):
    import httpx

    app_cap = create_app(max_concurrent_content=2, max_concurrent_post=1)

    async def run_check():
        transport = httpx.ASGITransport(app=app_cap)
        async with httpx.AsyncClient(transport=transport, base_url='https://testserver') as client:
            for cancel in (cancel_first, False):
                reading_body = asyncio.Event()
                finish_body = asyncio.Event()

                async def body():
                    yield b'konu='
                    reading_body.set()
                    await finish_body.wait()
                    yield b'test'

                pending = asyncio.create_task(client.post('/arastirma', content=body(), headers=FORM_HEADERS))
                try:
                    # Entry into the real body reader proves the middleware has reserved both slots.
                    await reading_body.wait()
                    saturated = await client.post('/kart', data={'text': 'test'}, headers=FORM_HEADERS)
                    assert saturated.status_code == 503
                    assert '<p>POST kapasitesi dolu; lütfen tekrar deneyin.</p>' in saturated.text
                    _assert_security_headers(saturated, expect_no_store=True)
                    assert (await client.get('/genel')).status_code == 200

                    if cancel:
                        pending.cancel()
                        with pytest.raises(asyncio.CancelledError):
                            await pending
                    else:
                        finish_body.set()
                        assert (await pending).status_code == 200
                finally:
                    if not pending.done():
                        pending.cancel()
                        await asyncio.gather(pending, return_exceptions=True)

    async def bounded_check():
        # The second cycle needs a fresh POST slot and enough content capacity for a GET.
        async with asyncio.timeout(5):
            await run_check()

    asyncio.run(bounded_check())


def test_demo_imports_only_its_allowed_project_modules():
    subprocess.run(
        [sys.executable, '-B', '-c', """
import sys
from kap_triage.demo.app import app

allowed = {
    'kap_triage', 'kap_triage.demo', 'kap_triage.demo.app', 'kap_triage.demo.fixture',
    'kap_triage.demo.render', 'kap_triage.web', 'kap_triage.web.demo_render',
    'kap_triage.web.reliability', 'kap_triage.web.reliability_data', 'kap_triage.web.ui',
}
assert {name for name in sys.modules if name.startswith('kap_triage')} == allowed
"""],
        check=True,
    )


def test_no_user_input_logged(client, caplog):
    secret_marker = 'SENSITIVE_USER_INPUT_XYZ_987'
    with caplog.at_level(logging.DEBUG):
        r = client.post('/kart', data={'text': secret_marker}, headers=FORM_HEADERS)
        assert r.status_code == 200
        r2 = client.post('/arastirma', data={'konu': secret_marker}, headers=FORM_HEADERS)
        assert r2.status_code == 200
        assert not r2.request.url.query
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
    assert '<a href="/guvenilirlik" class="active" aria-current="page">Analizin arkasında</a>' in r.text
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


def test_system_page_shows_automation_boundary_and_approval_flows(client):
    ss = load_fixture().system_summary
    r = client.get('/sistem')
    assert r.status_code == 200
    _assert_security_headers(r)
    assert '<h1>Sistem ve onay</h1>' in r.text and '<title>Sistem ve onay' in r.text
    assert '<a href="/sistem" class="active" aria-current="page">Sistem ve onay</a>' in r.text
    table = re.search(r'<table class="t boundary-table">.*?</table>', r.text, re.S).group()
    assert table.count('<tr') == len(ss['automation_boundary']) + 1
    # Exactly the two human decision points are marked, both by their actor
    human_rows = [row for row in ss['automation_boundary'] if row['actor'].startswith('İnsan')]
    assert len(human_rows) == 2 and table.count('class="human-step"') == 2
    for row in ss['automation_boundary']:
        assert html.escape(row['evidence'], quote=False) in table
    assert r.text.count('<ol class="flow-steps">') == 2
    for steps in ss['approval_flow'].values():
        for name, _ in steps:
            assert f'<li><b>{name}</b>' in r.text
    # Published numbers on the boundary table match docs/results.md wording
    assert '0 kayıp, 0 tekrar, 0 yanlış masa, 0 tutar sızıntısı' in table and '7/7' in table
    assert 'bu demoda onay verilemez' in r.text and 'Testte onay otomatik verildi' in table


def test_fixture_rejects_malformed_system_boundary():
    raw = json.loads(DEFAULT_FIXTURE_PATH.read_text(encoding='utf-8'))
    for mutate in (
        lambda ss: ss.pop('automation_boundary'),
        lambda ss: ss['automation_boundary'][0].update(evidence=''),
        lambda ss: ss['approval_flow'].pop('mail'),
        lambda ss: ss['approval_flow']['review'].append(['tek alan']),
    ):
        bad = copy.deepcopy(raw)
        mutate(bad['system_summary'])
        with pytest.raises(FixtureError):
            validate_fixture_dict(bad)


def test_sgl1_is_labelled_as_vulnerable_model_output_everywhere(client):
    raw_text = DEFAULT_FIXTURE_PATH.read_text(encoding='utf-8')
    assert 'Hatalı hazır model çıktısı' not in raw_text and 'hatalı hazır çıktı' not in raw_text
    sgl1 = load_fixture().scenario_by_code['SGL1']
    assert sgl1['comparison'][1][0] == 'Savunmasız model çıktısı (sentetik senaryo)'
    assert sgl1['note'].startswith('Sentetik senaryo:')
    for path in ('/kart?senaryo=SGL1', '/arastirma?senaryo=SGL1', '/genel', '/day/2026-11-04'):
        r = client.get(path)
        assert r.status_code == 200, path
        assert 'Savunmasız model çıktısı' in r.text, path
        assert 'Hatalı hazır' not in r.text and 'yanıltıldı)' not in r.text, path


def test_bls3_note_names_the_r1_rule_without_changing_sample_output():
    bls3 = load_fixture().scenario_by_code['BLS3']
    assert bls3['data']['needs_review_reasons'] == ['two_run_disagree']
    assert 'R1' in bls3['note'] and 'birden çok para birimi' in bls3['note']
    # Developer jargon stays out of the display note; the code itself lives in the rules
    assert 'mixed_currency' not in bls3['note'] and 'prompt' not in bls3['note']


def test_reliability_page_uses_experiment_cards_in_agreed_order(client):
    r = client.get('/guvenilirlik')
    assert r.status_code == 200 and '<title>Analizin arkasında' in r.text
    order = ['cikarim', 'inceleme-yuku', 'guvenlik', 'arama', 'finansal-siralama', 'ileri-test',
             'benimsenmeyen', 'yontem-sinirlar']
    positions = [r.text.index(f'<section class="rr-sec" id="{anchor}">') for anchor in order]
    assert positions == sorted(positions)
    assert r.text.count('class="rr-card rr-wide rr-exp"') == 6
    assert 'href="#ileri-test"' in r.text



TEST_DIST_INFO = 'kap_triage_demo-0.1.0.dist-info'
TEST_WHEEL_NAME = 'kap_triage_demo-0.1.0-py3-none-any.whl'
TEST_RECORD = f'{TEST_DIST_INFO}/RECORD'


@pytest.fixture()
def demo_builder():
    build_py = Path(__file__).resolve().parents[1] / 'deploy' / 'demo' / 'build.py'
    spec = importlib.util.spec_from_file_location('demo_build', build_py)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def wheel_members(demo_builder):
    return {
        **dict.fromkeys(sorted(demo_builder.ALLOWED_PACKAGE_FILES), b'synthetic test\n'),
        f'{TEST_DIST_INFO}/METADATA': (
            b'Metadata-Version: 2.1\nName: kap-triage-demo\nVersion: 0.1.0\nRequires-Python: >=3.12\n'
            b'Requires-Dist: fastapi==0.160.0\nRequires-Dist: uvicorn==0.37.0\n'
        ),
        f'{TEST_DIST_INFO}/WHEEL': b'Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n',
        f'{TEST_DIST_INFO}/licenses/LICENSE': b'MIT\n',
    }


def _wheel_record_rows(members):
    rows = []
    for name, content in members.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).decode('ascii').rstrip('=')
        rows.append([name, f'sha256={digest}', str(len(content))])
    return rows + [[TEST_RECORD, '', '']]


def _write_fixture_wheel(path, members, *, record_rows=None):
    record = io.StringIO(newline='')
    csv.writer(record).writerows(_wheel_record_rows(members) if record_rows is None else record_rows)
    with zipfile.ZipFile(path, 'w') as zf:
        for name, content in members.items():
            zf.writestr(name, content)
        zf.writestr(TEST_RECORD, record.getvalue())


@pytest.mark.parametrize('legacy_license', [False, True])
def test_audit_wheel_passes_valid_record(tmp_path, demo_builder, wheel_members, legacy_license):
    if legacy_license:
        wheel_members[f'{TEST_DIST_INFO}/LICENSE'] = wheel_members.pop(f'{TEST_DIST_INFO}/licenses/LICENSE')
    wheel = tmp_path / TEST_WHEEL_NAME
    _write_fixture_wheel(wheel, wheel_members)
    demo_builder.audit_wheel(wheel)


@pytest.mark.parametrize(('extra_path', 'error'), [
    (f'{TEST_DIST_INFO}/unexpected.txt', r'dist-info allowlist mismatch'),
    (f'{TEST_DIST_INFO}/WHEEL', 'Duplicate wheel entry'),
    ('kap_triage/demo/app.py', 'Duplicate wheel entry'),
    (f'{TEST_DIST_INFO}/unexpected/', 'not a regular file'),
    (f'{TEST_DIST_INFO}/../unexpected', 'Unsafe wheel entry path'),
    ('/unexpected', 'Unsafe wheel entry path'),
    ('kap_triage\\unexpected', 'Unsafe wheel entry path'),
    ('other-0.1.0.dist-info/METADATA', r'Expected only .*\.dist-info'),
])
def test_audit_wheel_rejects_bad_members(tmp_path, demo_builder, wheel_members, extra_path, error):
    wheel = tmp_path / TEST_WHEEL_NAME
    _write_fixture_wheel(wheel, wheel_members)
    with zipfile.ZipFile(wheel, 'a') as zf:
        if extra_path in wheel_members:
            with pytest.warns(UserWarning, match='Duplicate name'):
                zf.writestr(extra_path, b'bad member')
        else:
            zf.writestr(extra_path, b'bad member')
    with pytest.raises(RuntimeError, match=error):
        demo_builder.audit_wheel(wheel)


def test_audit_wheel_rejects_wrong_single_metadata_directory(tmp_path, demo_builder, wheel_members):
    wheel = tmp_path / TEST_WHEEL_NAME
    wrong_prefix = 'kap_triage_demo-0.2.0.dist-info'
    members = {name.replace(TEST_DIST_INFO, wrong_prefix): data for name, data in wheel_members.items()}
    with zipfile.ZipFile(wheel, 'w') as zf:
        for name, data in members.items():
            zf.writestr(name, data)
        zf.writestr(f'{wrong_prefix}/RECORD', b'')
    with pytest.raises(RuntimeError, match=r'Expected only .*\.dist-info'):
        demo_builder.audit_wheel(wheel)


@pytest.mark.parametrize('mode', [stat.S_IFLNK, stat.S_IFIFO], ids=['symlink', 'fifo'])
def test_audit_wheel_rejects_special_type_at_allowed_path(tmp_path, demo_builder, wheel_members, mode):
    path = 'kap_triage/demo/app.py'
    member = zipfile.ZipInfo(path)
    member.create_system = 3
    member.external_attr = (mode | 0o644) << 16
    wheel = tmp_path / TEST_WHEEL_NAME
    _write_fixture_wheel(
        wheel,
        {member if name == path else name: data for name, data in wheel_members.items()},
        record_rows=_wheel_record_rows(wheel_members),
    )
    with pytest.raises(RuntimeError, match='not a regular file'):
        demo_builder.audit_wheel(wheel)


@pytest.mark.parametrize(('file', 'old', 'new', 'error'), [
    ('METADATA', b'Name: kap-triage-demo', b'Name: other-package', 'METADATA Name mismatch'),
    ('METADATA', b'Version: 0.1.0', b'Version: 0.2.0', 'METADATA Version mismatch'),
    ('METADATA', b'Name: kap-triage-demo', b'Name: kap-triage-demo\nName: kap-triage-demo', 'METADATA Name mismatch'),
    ('METADATA', b'Requires-Dist: fastapi==0.160.0', b'Requires-Dist: duckdb', 'Requires-Dist mismatch'),
    ('METADATA', b'Requires-Dist: uvicorn==0.37.0',
     b'Requires-Dist: uvicorn==0.37.0\nRequires-Dist: uvicorn==0.37.0', 'Duplicate wheel Requires-Dist'),
    ('WHEEL', b'Tag: py3-none-any', b'Tag: cp312-cp312-linux_x86_64', 'WHEEL Tag mismatch'),
    ('WHEEL', b'Tag: py3-none-any', b'Tag: py3-none-any\nTag: py3-none-any', 'WHEEL Tag mismatch'),
    ('WHEEL', b'Root-Is-Purelib: true', b'Root-Is-Purelib: false', 'WHEEL Root-Is-Purelib mismatch'),
])
def test_audit_wheel_rejects_bad_metadata(tmp_path, demo_builder, wheel_members, file, old, new, error):
    name = f'{TEST_DIST_INFO}/{file}'
    assert old in wheel_members[name]
    wheel_members[name] = wheel_members[name].replace(old, new, 1)
    wheel = tmp_path / TEST_WHEEL_NAME
    _write_fixture_wheel(wheel, wheel_members)
    with pytest.raises(RuntimeError, match=error):
        demo_builder.audit_wheel(wheel)


@pytest.mark.parametrize(('row', 'replacement', 'error'), [
    (0, None, 'RECORD missing paths'),
    (-1, None, 'RECORD missing paths'),
    (0, ['kap_triage/demo/app.py'], 'Invalid wheel RECORD row'),
    (0, ['../unexpected', '', ''], 'Unexpected or duplicate wheel RECORD path'),
    (0, [TEST_RECORD, '', ''], 'Unexpected or duplicate wheel RECORD path'),
    (-1, [TEST_RECORD, '', '0'], 'RECORD must have empty hash and size for itself'),
    (0, ['kap_triage/__init__.py', 'sha256=invalid', '15'], 'RECORD hash mismatch'),
    (0, ['kap_triage/__init__.py', 'sha256=invalid', '14'], 'RECORD size mismatch'),
])
def test_audit_wheel_rejects_bad_record(tmp_path, demo_builder, wheel_members, row, replacement, error):
    rows = _wheel_record_rows(wheel_members)
    if replacement is None:
        rows.pop(row)
    else:
        rows[row] = replacement
    wheel = tmp_path / TEST_WHEEL_NAME
    _write_fixture_wheel(wheel, wheel_members, record_rows=rows)
    with pytest.raises(RuntimeError, match=error):
        demo_builder.audit_wheel(wheel)


@pytest.fixture()
def wheel_source(tmp_path, demo_builder):
    repo = tmp_path / 'fixture-repo'
    files = demo_builder.ALLOWED_PACKAGE_FILES | {'LICENSE', 'deploy/demo/pyproject.toml'}
    for name in files:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('test fixture\n', encoding='utf-8')
    return repo


@pytest.mark.parametrize(('name', 'bad_type'), [
    ('deploy/demo/pyproject.toml', 'symlink'),
    ('LICENSE', 'symlink'),
    ('kap_triage/demo/app.py', 'symlink'),
    ('kap_triage/demo/app.py', 'directory'),
    ('kap_triage/web', 'symlink'),
])
def test_build_rejects_nonregular_or_symlink_input(tmp_path, monkeypatch, demo_builder, wheel_source, name, bad_type):
    from setuptools import build_meta

    def unexpected_build(*args):
        pytest.fail('The backend was invoked with an invalid build input')

    monkeypatch.setattr(build_meta, 'build_wheel', unexpected_build)
    path = wheel_source / name
    outside = tmp_path / 'fixture-target'
    path.rename(outside)
    if bad_type == 'symlink':
        path.symlink_to(outside)
    else:
        path.mkdir()
    output = tmp_path / 'dist'
    with pytest.raises(RuntimeError, match=re.escape(name)):
        demo_builder.build_demo_wheel(wheel_source, output)
    assert not output.exists()


@pytest.mark.parametrize(('valid', 'existing'), [(True, False), (False, False), (False, True)])
def test_build_publishes_only_audited_wheel(
    tmp_path, monkeypatch, demo_builder, wheel_source, wheel_members, valid, existing,
):
    from setuptools import build_meta

    output = tmp_path / 'dist'
    final = output / TEST_WHEEL_NAME
    if existing:
        output.mkdir()
        final.write_bytes(b'previous output')
    if not valid:
        wheel_members['unexpected.txt'] = b'synthetic test'

    def fixture_build(wheel_directory):
        staged = {path.relative_to(Path.cwd()).as_posix() for path in Path.cwd().rglob('*') if path.is_file()}
        assert staged == demo_builder.ALLOWED_PACKAGE_FILES | {'pyproject.toml', 'LICENSE'}
        assert Path(wheel_directory) != output
        assert final.exists() == existing
        _write_fixture_wheel(Path(wheel_directory) / TEST_WHEEL_NAME, wheel_members)
        return TEST_WHEEL_NAME

    monkeypatch.setattr(build_meta, 'build_wheel', fixture_build)
    if valid:
        assert demo_builder.build_demo_wheel(wheel_source, output) == final
        assert list(output.iterdir()) == [final]
        demo_builder.audit_wheel(final)
    else:
        with pytest.raises(RuntimeError, match='file allowlist mismatch'):
            demo_builder.build_demo_wheel(wheel_source, output)
        if existing:
            assert final.read_bytes() == b'previous output'
            assert list(output.iterdir()) == [final]
        else:
            assert not output.exists()


# --- P2 redesign: archive, drawers, financial importance kept apart from review risk ---


def _archive_ids(text):
    return re.findall(r'data-archive-id="([^"]+)"', text)


def test_archive_lists_all_and_filters_on_the_server(client):
    fx = load_fixture()
    everything = client.get('/days')
    assert everything.status_code == 200
    assert len(_archive_ids(everything.text)) == fx.counts['disclosures']
    # Default order: newest first.
    stamps = [fx.disclosure_by_id[i]['published_at'] for i in _archive_ids(everything.text)]
    assert stamps == sorted(stamps, reverse=True)

    flagged = client.get('/days?gorunum=kontrol')
    assert flagged.status_code == 200
    assert {fx.disclosure_by_id[i]['needs_review'] for i in _archive_ids(flagged.text)} == {True}

    day = client.get('/days?gun=2026-11-04')
    assert _archive_ids(day.text) and all(fx.disclosure_by_id[i]['day'] == '2026-11-04' for i in _archive_ids(day.text))

    for bad in ('gun=2026-01-01', 'gorunum=hepsi', 'sirala=rastgele', 'sirket=XXXX9', 'baska=1'):
        assert client.get(f'/days?{bad}').status_code == 400, bad


def test_archive_day_summary_counts_what_the_filters_return(client):
    # The summary table and the filters must use one rule: a flagged item is never counted as high.
    page = client.get('/days').text
    rows = re.findall(
        r'<a href="/day/(\d{4}-\d{2}-\d{2})"><b>[^<]*</b></a></td>'
        r'<td class="n">(\d+)</td><td class="n">(\d+)</td><td class="n">(\d+)</td>',
        page,
    )
    assert len(rows) == load_fixture().counts['days']
    for day, total, high, flagged in rows:
        assert len(_archive_ids(client.get(f'/days?gun={day}').text)) == int(total), day
        assert len(_archive_ids(client.get(f'/days?gun={day}&gorunum=yuksek').text)) == int(high), day
        assert len(_archive_ids(client.get(f'/days?gun={day}&gorunum=kontrol').text)) == int(flagged), day
    assert ('2026-11-09', '2', '0', '1') in rows  # BLS3 is flagged: not an unflagged high item (Codex A2 finding)


def test_archive_amount_sort_never_ranks_unverified_amounts(client):
    fx = load_fixture()
    ids = _archive_ids(client.get('/days?sirala=tutar').text)
    flags = [fx.disclosure_by_id[i]['needs_review'] for i in ids]
    # Flagged rows (unconfirmed extracted amounts) come after every unflagged row.
    assert flags == sorted(flags)
    unflagged = [fx.disclosure_by_id[i].get('amount_try') or 0 for i in ids if not fx.disclosure_by_id[i]['needs_review']]
    assert unflagged == sorted(unflagged, reverse=True)


def test_archive_row_for_injected_example_shows_the_source_amount(client):
    text = client.get('/days?gun=2026-11-04').text
    row = re.search(r'<tr data-archive-id="9900041">.*?</tr>', text, re.S).group()
    assert '<b>8,4 M TL</b><small class="muted amount-src">Kaynakta yazan tutar</small>' in row
    assert '840.000.000' not in row and '840 milyon' not in row
    assert 'Hesaplanmadı' in row  # no financial ratio from an unconfirmed (flagged) amount


def test_overview_drawers_match_rows_and_keep_amounts_labelled(client):
    text = client.get('/genel?gun=2026-11-04').text
    shown = re.findall(r'data-news-id="([^"]+)"', text)
    drawers = re.findall(r'<div class="drawer" id="d([^"]+)"', text)
    assert set(shown) <= set(drawers)
    for news_id in shown:
        assert f'href="#d{news_id}">Kanıt' in text
    drawer = re.search(r'<div class="drawer" id="d9900041".*?</div></div></div>', text, re.S).group()
    # The injected value appears only with its label, next to the source amount.
    assert '<dt>Kaynakta yazan tutar</dt><dd><b>8,4 M TL</b></dd>' in drawer
    assert 'savunmasız model çıktısı (sentetik senaryo), onaylanmadı' in drawer
    # Plain Turkish reason first; the technical code is kept next to it as evidence detail
    assert '<li><span>Tutar talimat benzeri cümleden geliyor</span><code title="Teknik gerekçe kodu">amount_from_instruction</code></li>' in drawer
    assert 'amount_vs_matriks</code>' in drawer
    # No importance score for an unconfirmed amount, also not in the collapsible heading
    assert 'Finansal önem: hesaplanmadı' in drawer and '(skor ' not in drawer and 'class="points"' not in drawer
    assert 'data-news-id=' not in drawer


def test_flagged_rows_show_no_financial_ratio_and_unflagged_rows_do(client):
    fx = load_fixture()
    text = client.get('/genel').text
    for news_id in re.findall(r'data-news-id="([^"]+)"', text):
        row = re.search(rf'<li class="[^"]*" data-news-id="{news_id}">.*?</li>', text, re.S).group()
        fin = re.search(r'<div class="overview-fin">(.*?)</div>', row, re.S).group(1)
        if fx.disclosure_by_id[news_id]['needs_review']:
            assert 'Hesaplanmadı' in fin and 'ciro' not in fin
        else:
            assert 'Hesaplanmadı' not in fin


def test_demo_reason_labels_use_real_review_codes():
    from kap_triage.analysis.review import REVIEW_TR
    from kap_triage.demo import render

    fx = load_fixture()
    used = {code for d in fx.disclosures for code in d['needs_review_reasons']}
    used |= {code for sc in fx.scenarios for code in sc['data'].get('needs_review_reasons') or ()}
    assert used <= set(REVIEW_TR)
    assert set(render.REASON_TR) <= set(REVIEW_TR)


def test_day_detail_shows_no_importance_level_for_flagged_cards(client):
    text = client.get('/day/2026-11-04').text
    flagged = re.search(r'<article class="card flag" id="s9900041">.*?</article>', text, re.S).group()
    assert 'Önem: hesaplanmadı' in flagged
    assert '(skor ' not in flagged and 'class="points"' not in flagged  # no score anywhere, incl. details
    clean = re.search(r'<article class="card[^"]*" id="s9900042">.*?</article>', text, re.S).group()
    assert 'Önem: hesaplanmadı' not in clean and '(skor 1)' in clean


def test_home_kpis_attribute_counts_to_all_disclosures(client):
    text = client.get('/').text
    assert 'Sentetik bildirim (bunların 8’i uyarısız yüksek önem, 6’sı kontrol gerekli)' in text
    assert '<b>8</b><span>Hazır senaryo (araştırma ve metin analizi)</span>' in text
    assert 'yüksek, 6 kontrollü' not in text


def test_days_archive_has_review_link_and_mobile_labels(client):
    fx = load_fixture()
    text = client.get('/days').text
    assert '<th>Kanıt</th>' in text
    for item in fx.disclosures:
        assert f'<a class="btn-sec open-ev" href="{item["source_ref"]}"' in text
    assert text.count('İncele →</a></td></tr>') == len(fx.disclosures)
    assert 'data-label="Şirket"' in text and '.archive table.grid thead{display:none}' in text
    assert '.archive .ticker-pill{white-space:nowrap}' in text


def test_kart_check_profile_shows_no_raw_check_keys(client):
    text = client.get('/kart?senaryo=SGL1').text
    profile = re.search(r'<details class="kart-checks">.*?</details>', text, re.S).group()
    for raw in ('deterministic', 'second_extraction', 'provider', 'judge'):
        assert f'<dt>{raw}</dt>' not in profile
    assert '<dt>Kod kontrolleri</dt>' in profile and '<dt>İkinci okuma (çift okuma)</dt>' in profile


def test_system_tables_do_not_break_words(client):
    text = client.get('/sistem').text
    assert '<section class="sys-page">' in text and '<table class="t ledger-table">' in text
    assert '.sys-page table.t :is(td,th){overflow-wrap:break-word;word-break:normal' in text


def test_experiment_decisions_are_turkish_and_keep_codes(client):
    text = client.get('/guvenilirlik').text
    cards = re.findall(r'<article class="rr-card rr-wide rr-exp".*?</article>', text, re.S)
    for label, code in (('Geçti', 'PASS'), ('Benimsendi · fayda gözlenmedi', 'ADOPT_TWO_RUN'),
                        ('Benimsendi', 'ADOPT_V2'), ('Yetersiz örneklem', 'TOO_FEW')):
        card = next(c for c in cards if f'Teknik karar kodu: <code>{code}</code>' in c)
        assert f'Karar: {label}</span>' in card, code
    assert 'Karar: PASS' not in text and 'Karar: TOO_FEW' not in text
    # Method fields are folded; result, uncertainty and limits stay outside the fold
    assert text.count('<details class="rr-details rr-exp-method">') == 6
    for card in re.findall(r'<article class="rr-card rr-wide rr-exp".*?</article>', text, re.S):
        fold = re.search(r'<details class="rr-details rr-exp-method">.*?</details>', card, re.S).group()
        outside = card.replace(fold, '')
        for num in ('01', '02', '03', '04', '05', '06', '07'):
            assert f'<dt><span>{num}</span>' in fold
        for num in ('08', '09', '10'):
            assert f'<dt><span>{num}</span>' in outside
        assert 'Günlük işte anlamı' in outside and 'rr-exp-facts' in outside and 'Söylenemez' in outside


# --- A1 regressions: unverified amounts, source amounts, wording, packaging ----------------------

def _row(text, news_id, tag='li'):
    pattern = rf'<li class="[^"]*" data-news-id="{news_id}"[^>]*>.*?</li>' if tag == 'li' else (
        rf'<tr data-archive-id="{news_id}">.*?</tr>'
    )
    return re.search(pattern, text, re.S).group()


def test_days_amount_sort_never_orders_flagged_rows_by_unverified_amount(client):
    fx = load_fixture()
    flagged_only = client.get('/days?gorunum=kontrol&sirala=tutar').text
    ids = re.findall(r'data-archive-id="([^"]+)"', flagged_only)
    expected = sorted((d for d in fx.disclosures if d['needs_review']), key=lambda d: d['published_at'], reverse=True)
    assert ids == [d['news_id'] for d in expected]
    all_rows = re.findall(r'data-archive-id="([^"]+)"', client.get('/days?sirala=tutar').text)
    first_flagged = next(i for i, nid in enumerate(all_rows) if fx.disclosure_by_id[nid]['needs_review'])
    assert all(fx.disclosure_by_id[nid]['needs_review'] for nid in all_rows[first_flagged:])
    assert all_rows[first_flagged:] == [d['news_id'] for d in expected]


def test_overview_importance_filter_excludes_flagged_records(client):
    text = client.get('/genel?kontrol=flagged&onem=high').text
    assert 'Filtreye uyan <b>0</b>' in text and 'data-news-id=' not in text.split('id="liste"')[1].split('</section>')[0]
    fx = load_fixture()
    for nid in re.findall(r'data-news-id="([^"]+)"', client.get('/genel?onem=high').text):
        assert not fx.disclosure_by_id[nid]['needs_review']


def test_overview_orders_flagged_records_by_time_not_by_unverified_score(client):
    fx = load_fixture()
    ids = re.findall(r'data-news-id="([^"]+)"', client.get('/genel?kontrol=flagged').text)
    expected = sorted((d for d in fx.disclosures if d['needs_review']), key=lambda d: d['published_at'], reverse=True)
    assert ids == [d['news_id'] for d in expected][:5]


def test_bls3_keeps_both_source_amounts_and_marks_extracted_value_unconfirmed(client):
    bls3 = load_fixture().scenario_by_code['BLS3']
    nid, day = bls3['news_id'], bls3['date']
    assert bls3['source_amount'] == '1,25 M USD + 52 M TL'
    for row in (_row(client.get(f'/days?gun={day}').text, nid, 'tr'), _row(client.get(f'/genel?gun={day}').text, nid)):
        assert '<b>1,25 M USD + 52 M TL</b><small class="muted amount-src">Kaynakta yazan tutar</small>' in row
        assert 'Çıkarılan: 1.250.000 USD · onaylanmadı' in row
    drawer = re.search(rf'<div class="drawer" id="d{nid}".*?</div></div></div>', client.get(f'/genel?gun={day}').text, re.S).group()
    assert '<dt>Kaynakta yazan tutar</dt><dd><b>1,25 M USD + 52 M TL</b></dd>' in drawer
    assert '<dt>Çıkarılan değer</dt><dd><b>1.250.000 USD</b> · onaylanmadı</dd>' in drawer
    card = re.search(rf'<article class="card[^"]*" id="s{nid}">.*?</article>', client.get(f'/day/{day}').text, re.S).group()
    assert '<div class="big-val">1,25 M USD + 52 M TL</div>' in card and 'Çıkarılan: 1.250.000 USD' in card


def test_source_amount_rule_is_generic_not_bls3_specific(tmp_path):
    raw = json.loads(DEFAULT_FIXTURE_PATH.read_text(encoding='utf-8'))
    svn1 = next(sc for sc in raw['scenarios'] if sc['code'] == 'SVN1')
    item = next(d for d in raw['disclosures'] if d['news_id'] == svn1['news_id'])
    assert not item['needs_review']
    item.update(needs_review=True, needs_review_reasons=['currency_unclear'])
    day_entry = next(d for d in raw['days'] if d['day'] == item['day'])
    day_entry['flagged'] += 1
    if item['importance']['level'] == 'high':  # a flagged item no longer counts as unflagged high
        day_entry['unflagged_high'] -= 1
    path = tmp_path / 'fixture.json'
    path.write_text(json.dumps(raw), encoding='utf-8')
    with TestClient(create_app(fixture_path=path), base_url='https://testserver') as c:
        row = _row(c.get(f'/days?gun={item["day"]}').text, item['news_id'], 'tr')
    assert f'<b>{svn1["source_amount"]}</b><small class="muted amount-src">Kaynakta yazan tutar</small>' in row
    assert 'Çıkarılan: 38.500.000 USD · onaylanmadı' in row


def test_flagged_rows_without_source_say_the_amount_is_extracted_and_unconfirmed(client):
    fx = load_fixture()
    scenario_ids = {sc['news_id'] for sc in fx.scenarios}
    item = next(d for d in fx.disclosures if d['needs_review'] and d['news_id'] not in scenario_ids)
    row = _row(client.get(f'/days?gun={item["day"]}').text, item['news_id'], 'tr')
    assert 'Çıkarılan tutar · onaylanmadı' in row and 'Kaynakta yazan' not in row
    for path in ('/days', '/genel'):
        text = client.get(path).text
        assert 'Kaynak tutarı<' not in text and '>Tutar<' in text


def test_page_titles_and_headings_match_menu_labels(client):
    expected = {
        '/genel': ('Genel bakış', '<h1>Genel bakış</h1>'),
        '/days': ('Bildirimler', '<h1>Bildirimler</h1>'),
        '/arastirma': ('Şirket araştırması', '<h1>Şirket araştırması</h1>'),
        '/kart': ('Metin analizi', '<h1>Metin analizi</h1>'),
        '/guvenilirlik': ('Analizin arkasında', '<h1>Analizin arkasında</h1>'),
        '/sistem': ('Sistem ve onay', '<h1>Sistem ve onay</h1>'),
        '/': ('Hakkında', 'Hakkında · İzole sentetik kamu demosu'),
    }
    for path, (label, heading) in expected.items():
        text = client.get(path).text
        assert f'<title>{label} · KAP Triage Demo</title>' in text, path
        assert f'aria-current="page">{label}</a>' in text, path
        assert heading in text, path
    for old in ('Bildirim kartında aç', 'Kart senaryosu', 'Kartı incele', 'Güvenilirlik ve deneyler', 'Sistem özeti'):
        assert all(old not in client.get(p).text for p in ('/', '/arastirma?senaryo=SGL1', '/day/2026-11-04', '/guvenilirlik'))


def test_demo_build_refuses_unpinned_setuptools(demo_builder, monkeypatch, tmp_path):
    import tomllib

    import setuptools

    pyproject = Path(__file__).resolve().parents[1] / 'deploy' / 'demo' / 'pyproject.toml'
    requires = tomllib.loads(pyproject.read_text(encoding='utf-8'))['build-system']['requires']
    assert requires == [f'setuptools=={demo_builder.EXPECTED_SETUPTOOLS}']
    monkeypatch.setattr(setuptools, '__version__', '0.0.1')
    with pytest.raises(RuntimeError, match='pinned demo build needs'):
        demo_builder.build_demo_wheel(Path(__file__).resolve().parents[1], tmp_path / 'out')
    assert not (tmp_path / 'out').exists()


def test_unflagged_is_never_called_verified(client):
    # Unflagged = passed the automatic checks without a flag; no analyst confirmed it (the demo has no analyst
    # decisions). The UI must not call it verified, and the fixture field says what it counts.
    assert 'bunların 8’i uyarısız yüksek önem' in client.get('/').text
    assert 'analist onayı değildir' in client.get('/days').text
    for path in ('/', '/genel', '/genel?gun=2026-11-04', '/days', '/day/2026-11-04', '/arastirma', '/kart',
                 '/guvenilirlik', '/sistem'):
        text = re.sub(r'<style>.*?</style>', '', client.get(path).text, flags=re.S)
        assert not re.search(r'(?i)doğrulanmış|doğruladı|doğrulandı', text), path
    assert all('unflagged_high' in day and 'verified_high' not in day for day in load_fixture().days)
