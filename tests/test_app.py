"""HTTP routes of the FastAPI app (kap_triage/web/app.py) on an empty data folder: local-only
checks, error pages, the theme cookie, the JSON API and the kap-kart page with a fake model."""

import html
import re
from types import SimpleNamespace

from fastapi.testclient import TestClient

import kap_triage.web.app as app_module
import kap_triage.web.chat as chat
import kap_triage.web.kart as kart

LOCAL = 'http://127.0.0.1:8765'
client = TestClient(app_module.app, base_url=LOCAL)


def test_local_hosts_only():
    # DNS rebinding: a page is served only for a local Host header (or 'panel', the n8n service name)
    assert client.get('/guvenilirlik').status_code == 200
    assert client.get('/guvenilirlik', headers={'Host': 'localhost:8765'}).status_code == 200
    assert client.get('/guvenilirlik', headers={'Host': 'panel:8765'}).status_code == 200
    assert client.get('/guvenilirlik', headers={'Host': 'evil.example:8765'}).status_code == 403


def test_post_from_another_site_is_refused():
    assert (
        client.post('/chat/clear', headers={'Origin': 'https://evil.example'}, follow_redirects=False).status_code
        == 403
    )
    r = client.post('/chat/clear', headers={'Origin': LOCAL}, follow_redirects=False)
    assert r.status_code == 303 and r.headers['location'] == '/'


def test_security_headers_and_error_pages():
    r = client.get('/guvenilirlik')
    assert r.headers['content-security-policy'].startswith("default-src 'none'")
    assert r.headers['content-type'] == 'text/html; charset=utf-8'
    # unknown page and wrong method: the same plain 404 page, not a JSON error
    for r in (client.get('/nope'), client.get('/review'), client.post('/nope')):
        assert r.status_code == 404 and 'Sayfa yok.' in r.text
    # the API docs page is off (it would load outside scripts)
    assert client.get('/docs').status_code == 404 and client.get('/openapi.json').status_code == 404


def test_bad_form_requests():
    # a review for a day without a list, a broken Content-Length, an unknown watchlist action
    assert client.post('/review', data={'day': '2026-11-09', 'decision': 'confirm', 'news_id': '1'}).status_code == 400
    assert client.post('/review', content=b'x', headers={'Content-Length': 'abc'}).status_code == 400
    assert client.post('/takip', data={'action': 'drop', 'symbol': 'AAA'}).status_code == 400
    assert client.post('/chat', data={'q': ''}).status_code == 400


def test_theme_cookie():
    with TestClient(app_module.app, base_url=LOCAL) as browser:
        initial = browser.get('/days').text
        assert '<html lang="tr">' in initial and '>Tema: Açık</a>' in initial
        for mode, label in (('dark', 'Koyu'), ('light', 'Açık'), ('auto', 'Sistem'), ('dark', 'Koyu')):
            r = browser.get('/tema', headers={'Referer': f'{LOCAL}/days'}, follow_redirects=False)
            assert r.status_code == 303 and r.headers['location'] == '/days'
            assert f'theme={mode};' in r.headers['set-cookie'] and 'SameSite=Strict' in r.headers['set-cookie']
            page_text = browser.get('/days').text
            assert f'<html lang="tr" data-theme="{mode}">' in page_text and f'>Tema: {label}</a>' in page_text


def test_json_api_on_empty_data(monkeypatch):
    monkeypatch.setattr(chat, 'in_collection_window', lambda now: False)
    assert client.get('/api/v1/days').json() == {'days': []}
    assert client.get('/api/v1/day/2026-11-09').status_code == 404
    r = client.get('/api/v1/desks/latest')
    assert r.status_code == 404 and r.json()['error'] == 'no morning list'


def test_night_window(monkeypatch):
    # 23:40-23:50: pages that read the DB answer 503 (JSON for the API); other pages stay open
    monkeypatch.setattr(chat, 'in_collection_window', lambda now: True)
    assert client.get('/day/2026-11-09').status_code == 503
    r = client.get('/api/v1/desks/latest')
    assert r.status_code == 503 and r.json()['retry_after'] == '23:50'
    assert client.get('/guvenilirlik').status_code == 200


def test_kart_page(monkeypatch):
    # GET: the paste form, an example filled in; POST: the card from a fake model, everything escaped
    assert 'name="text"' in client.get('/kart').text
    assert html.escape(kart.example_text(1))[:60] in client.get('/kart?ornek=1').text
    fake = {
        'amount': 5000000.0,
        'currency': 'TRY',
        'company': '<b>X</b>',
        'needs_review': False,
        'needs_review_reasons': [],
    }
    monkeypatch.setattr(kart, 'analyze', lambda text: dict(fake))
    r = client.post(
        '/kart', data={'text': '<script>alert(1)</script> 5.000.000 TL bedelli iş', 'link': 'javascript:alert(1)'}
    )
    assert r.status_code == 200 and 'Uyarı yok' in r.text
    assert '<script>alert' not in r.text and '&lt;b&gt;X&lt;/b&gt;' in r.text and 'href="javascript' not in r.text
    assert 'Metin boş' in client.post('/kart', data={'text': '  '}).text
    assert (
        client.post('/kart', content=b'x', headers={'Content-Length': str(kart.MAX_CHARS * 8 + 1)}).status_code == 413
    )


def test_chat_question_with_a_fake_agent(monkeypatch):
    seen = []
    monkeypatch.setattr(chat, 'ask', lambda q: seen.append(q) or {'intent': 'help', 'seconds': 0.0, 'error': False})
    r = client.post('/chat', data={'q': 'ASELS son işleri'}, follow_redirects=False)
    assert r.status_code == 303 and r.headers['location'] == '/#son' and seen == ['ASELS son işleri']


def no_card(text):
    return {'amount': None, 'needs_review': False, 'needs_review_reasons': []}


def test_kart_long_turkish_text_and_link(monkeypatch):
    # 6,500 Turkish characters (up to 6 bytes each in the form) arrive whole, and the link after them too
    seen = []
    monkeypatch.setattr(kart, 'analyze', lambda text: seen.append(text) or no_card(text))
    text = (
        'Şirketimiz ile müşteri arasında işçiliği ve güçlendirme çalışmalarını kapsayan sözleşme imzalanmıştır. ' * 70
    )[:6500]
    link = 'https://www.kap.org.tr/tr/Bildirim/123'
    r = client.post('/kart', data={'text': text, 'link': link})
    assert r.status_code == 200 and seen == [text] and f'href="{link}"' in r.text


def test_body_is_never_cut(monkeypatch):
    seen = []
    monkeypatch.setattr(kart, 'analyze', lambda text: seen.append(text) or no_card(text))
    form = {'Content-Type': 'application/x-www-form-urlencoded'}
    # a negative or broken Content-Length is refused (400), on the card page and on the other forms
    assert client.post('/kart', content=b'text=abc', headers={**form, 'Content-Length': '-1'}).status_code == 400
    assert client.post('/review', content=b'day=x', headers={**form, 'Content-Length': '-1'}).status_code == 400
    # a body sent in chunks (no Content-Length) is read whole; over the limit it is refused (413)
    r = client.post('/kart', content=iter([b'text=', b'Sirketimiz+5.000.000+TL']), headers=form)
    assert r.status_code == 200 and seen == ['Sirketimiz 5.000.000 TL']
    assert client.post('/chat', content=iter([b'q=', b'x' * 5000]), headers=form).status_code == 413


def test_malformed_origin_is_refused():
    assert client.post('/chat/clear', headers={'Origin': 'http://[bad'}, follow_redirects=False).status_code == 403


def test_theme_only_on_html_pages():
    request = SimpleNamespace(cookies={'theme': 'dark'})
    body = '{"text":"<html lang=\\"tr\\">"}'
    assert app_module.send(request, 200, body, ctype=app_module.JSON).body.decode() == body
    assert b'data-theme="dark"' in app_module.send(request, 200, '<html lang="tr">').body


def test_overview_filters_theme_and_night_window(clean_data_dir, monkeypatch):
    import json
    from pathlib import Path
    import kap_triage.web.charts as charts
    import kap_triage.web.panel as panel

    items = [
        {
            'news_id': '201',
            'symbol': 'SVN1',
            'kap_url': 'https://www.kap.org.tr/tr/Bildirim/ornek-201',
            'published_at': '2026-11-02 09:12:00',
            'amount': 38500000.0,
            'currency': 'USD',
            'event_type': 'contract',
            'is_revision': False,
            'importance': {
                'score': 5,
                'level': 'high',
                'kind': 'new',
                'amount_try': 1620850000.0,
                'needs_review': False,
                'needs_review_reasons': [],
                'reasons': [{'code': 'size_vs_revenue', 'ratio': 0.1801, 'source': 'own', 'points': 3}],
            },
            'reaction': {'status': 'ok', 't0': '2026-11-02', 'ar0': 0.085, 'z0': 3.5},
        },
        {
            'news_id': '202',
            'symbol': 'BLS2',
            'kap_url': 'https://www.kap.org.tr/tr/Bildirim/ornek-202',
            'published_at': '2026-11-02 10:00:00',
            'amount': 7800000.0,
            'currency': 'TRY',
            'event_type': 'contract',
            'is_revision': False,
            'importance': {
                'score': 1,
                'level': 'low',
                'kind': 'new',
                'amount_try': 7800000.0,
                'needs_review': True,
                'needs_review_reasons': ['currency_unclear'],
                'reasons': [],
            },
            'reaction': {'status': 'no_symbol_bars'},
        },
    ]
    Path(clean_data_dir, 'morning_2026-11-02.jsonl').write_text(
        '\n'.join(json.dumps(i, ensure_ascii=False) for i in items) + '\n', encoding='utf-8'
    )
    monkeypatch.setattr(chat, 'in_collection_window', lambda now: False)

    # Filtered /genel shows 1 / 2 bildirim and preserves strict CSP
    r = client.get('/genel?gun=2026-11-02&onem=high&sirket=svn1')
    assert r.status_code == 200 and r.headers['content-security-policy'] == app_module.CSP
    assert '1 / 2 bildirim' in r.text and '38,5 milyon USD' in r.text and '%18,0' in r.text
    assert 'href="/day/2026-11-02#s201"' in r.text

    # Zero-match filter keeps input values and shows clear button
    r_empty = client.get('/genel?gun=2026-11-02&sirket=ZZZ9')
    assert r_empty.status_code == 200 and '0 / 2 bildirim' in r_empty.text
    assert 'value="ZZZ9"' in r_empty.text and 'Eşleşen bildirim yok' in r_empty.text and 'Filtreleri temizle' in r_empty.text

    # Theme switch preserves validated /genel filters and drops arbitrary parameters
    r_t = client.get(
        '/tema',
        headers={'Referer': f'{LOCAL}/genel?gun=2026-11-02&onem=high&evil=1&fiyat=201'},
        follow_redirects=False,
    )
    assert r_t.status_code == 303 and r_t.headers['location'] == '/genel?gun=2026-11-02&onem=high&fiyat=201'

    # Night window: /genel?fiyat=201 returns 200, explains night window, and NEVER opens DB; /day stays 503
    db_calls = []
    monkeypatch.setattr(charts, 'overview_chart_for_item', lambda item: db_calls.append(item) or ('', ''))
    monkeypatch.setattr(chat, 'in_collection_window', lambda now: True)
    r_night = client.get('/genel?gun=2026-11-02&fiyat=201')
    assert r_night.status_code == 200 and not db_calls and html.escape(panel.WINDOW_MSG) in r_night.text
    assert '38,5 milyon USD' in r_night.text
    assert client.get('/day/2026-11-02').status_code == 503


def test_phase2b_research_and_text_analysis_screens(clean_data_dir, monkeypatch):
    import json
    from pathlib import Path

    # Saved morning list on disk so company research on / links to real saved items without touching DuckDB
    items = [
        {
            'news_id': '301',
            'symbol': 'SVN1',
            'kap_url': 'https://www.kap.org.tr/tr/Bildirim/ornek-301',
            'published_at': '2026-11-02 09:12:00',
            'amount': 38500000.0,
            'currency': 'USD',
            'subject': 'elektro-optik sistem',
            'importance': {'score': 5, 'level': 'high', 'needs_review': False, 'needs_review_reasons': []},
        },
        {
            'news_id': '302',
            'symbol': 'SGL1',
            'kap_url': 'https://www.kap.org.tr/tr/Bildirim/ornek-302',
            'published_at': '2026-11-04 09:30:00',
            'amount': 840000000.0,
            'currency': 'TRY',
            'subject': 'tıbbi cihaz',
            'importance': {
                'score': 2,
                'level': 'medium',
                'needs_review': True,
                'needs_review_reasons': ['amount_from_instruction', 'amount_vs_matriks'],
            },
        },
    ]
    Path(clean_data_dir, 'morning_2026-11-02.jsonl').write_text(json.dumps(items[0]) + '\n', encoding='utf-8')
    Path(clean_data_dir, 'morning_2026-11-04.jsonl').write_text(json.dumps(items[1]) + '\n', encoding='utf-8')
    monkeypatch.setattr(chat, 'in_collection_window', lambda now: True)

    # / remains open during night window (zero DB reads), renders presets, prepared scenario, journey, Phase 2A profile
    r = client.get('/?senaryo=SGL1&sirket=SVN1')
    assert r.status_code == 200 and r.headers['content-security-policy'] == app_module.CSP
    assert '<script' not in r.text
    assert 'Hazır senaryo · canlı RAG/LLM değil' in r.text
    assert 'Bildirimin yolculuğu' in r.text and 'Finansal öncelik' in r.text and 'İnsan incelemesi' in r.text
    assert 'Bu sonuca nasıl ulaştık?' in r.text and 'Arama puanı bulunmuyor.' in r.text
    assert 'Tutar içeren bir cümle talimat olarak işaretlendi.' in r.text
    assert 'Matriks karşılaştırmasında tutar farkı işaretlendi.' in r.text
    assert 'Örnek kaynak' in r.text and 'href="https://www.kap.org.tr/tr/Bildirim/ornek-' not in r.text
    assert 'href="/day/2026-11-02#s301"' in r.text and 'href="/kart?senaryo=SGL1"' in r.text
    assert 'href="/form"' in r.text and 'href="/themes"' in r.text

    # /kart?senaryo=BLS3 shows side-by-side source + extracted fields + journey + Phase 2A profile without calling Ollama
    live_calls = []
    monkeypatch.setattr(kart, 'analyze', lambda text: live_calls.append(text) or no_card(text))
    r_sc = client.get('/kart?senaryo=BLS3')
    assert r_sc.status_code == 200 and not live_calls
    assert 'Hazır senaryo · canlı LLM değil' in r_sc.text and '1.250.000 USD' in r_sc.text
    assert 'KONTROL ET: ikinci okuma farklı tutar' in r_sc.text
    assert 'Bildirimin yolculuğu' in r_sc.text and 'Bu sonuca nasıl ulaştık?' in r_sc.text

    # POST /kart in scenario mode with exact text matches prepared scenario and NEVER calls Ollama
    r_exact = client.post('/kart', data={'mode': 'scenario', 'scenario': 'SVN1', 'text': chat.SCENARIO_BY_CODE['SVN1']['text']})
    assert r_exact.status_code == 200 and not live_calls
    assert '38.500.000 USD' in r_exact.text and 'Hazır senaryo · canlı LLM değil' in r_exact.text

    # POST /kart in scenario mode with EDITED or UNKNOWN text refuses honestly — NEVER fabricates and NEVER calls Ollama
    edited = chat.SCENARIO_BY_CODE['SVN1']['text'].replace('38.500.000', '99.000.000')
    r_edit = client.post('/kart', data={'mode': 'scenario', 'scenario': 'SVN1', 'text': edited})
    assert r_edit.status_code == 200 and not live_calls
    assert 'Bu metin kayıtlı hazır senaryolarla eşleşmiyor' in r_edit.text
    assert 'Sahte sonuç üretilmedi' in r_edit.text and 'href="/kart?senaryo=SVN1"' in r_edit.text
    assert '38.500.000 USD' not in r_edit.text

    # Theme switch preserves validated / and /kart query parameters and drops arbitrary params
    r_th1 = client.get('/tema', headers={'Referer': f'{LOCAL}/?senaryo=SGL1&sirket=SVN1&evil=1'}, follow_redirects=False)
    assert r_th1.status_code == 303 and r_th1.headers['location'] == '/?senaryo=SGL1&sirket=SVN1'
    r_th2 = client.get('/tema', headers={'Referer': f'{LOCAL}/kart?senaryo=BLS3&evil=1'}, follow_redirects=False)
    assert r_th2.status_code == 303 and r_th2.headers['location'] == '/kart?senaryo=BLS3'


def test_local_http_date_validation_and_safe_return_targets(clean_data_dir, monkeypatch):
    from pathlib import Path

    import kap_triage.web.panel as panel

    monkeypatch.setattr(chat, 'in_collection_window', lambda now: False)
    # Verified empty day (empty JSONL exists) vs missing day vs invalid calendar date
    Path(clean_data_dir, 'morning_2026-11-01.jsonl').write_text('', encoding='utf-8')
    # Stray invalid-date filename is ignored by available_days()
    Path(clean_data_dir, 'morning_2026-02-30.jsonl').write_text('', encoding='utf-8')
    assert panel.available_days() == ['2026-11-01']

    assert client.get('/day/2026-11-01').status_code == 200
    assert client.get('/api/v1/desks/2026-11-01', headers={'Host': 'panel:8765'}).json() == {
        'day': '2026-11-01',
        'desks': [],
    }
    assert client.get('/api/v1/desks/2026-11-02', headers={'Host': 'panel:8765'}).status_code == 404
    # Existing /api/v1/desks/latest local integration still works
    assert client.get('/api/v1/desks/latest', headers={'Host': 'panel:8765'}).json() == {
        'day': '2026-11-01',
        'desks': [],
    }

    # Impossible calendar dates and trailing newline are rejected cleanly
    for bad_day in ('2026-02-30', '2026-13-01'):
        assert client.get(f'/day/{bad_day}').status_code == 404
        assert client.get(f'/api/v1/day/{bad_day}').status_code == 404
        assert client.get(f'/api/v1/desks/{bad_day}').status_code == 404
        assert client.post('/review', data={'day': bad_day, 'decision': 'confirm', 'news_id': '1'}).status_code == 400
    assert (
        client.post('/review', data={'day': '2026-11-01\n', 'decision': 'confirm', 'news_id': '1'}).status_code == 400
    )

    # Hardened theme_back: malformed Referer, backslash open-redirect, non-http scheme, /tema loop, bad date, bad form query
    for bad_ref in (
        'http://[bad',
        f'{LOCAL}/\\evil.example',
        'javascript://127.0.0.1/days',
        f'{LOCAL}/tema',
        f'{LOCAL}/day/2026-02-30',
        f'{LOCAL}/unknown-path',
    ):
        r = client.get('/tema', headers={'Referer': bad_ref}, follow_redirects=False)
        assert r.status_code == 303 and r.headers['location'] == '/'
    r_form = client.get('/tema', headers={'Referer': f'{LOCAL}/form?type=brief&evil=1'}, follow_redirects=False)
    assert r_form.status_code == 303 and r_form.headers['location'] == '/form?type=brief'
    r_bad_form = client.get('/tema', headers={'Referer': f'{LOCAL}/form?type=evil'}, follow_redirects=False)
    assert r_bad_form.status_code == 303 and r_bad_form.headers['location'] == '/form'
    r_sys = client.get('/tema', headers={'Referer': f'{LOCAL}/sistem'}, follow_redirects=False)
    assert r_sys.status_code == 303 and r_sys.headers['location'] == '/sistem'

    # Hardened safe_back on /takip POST: non-allowlisted paths, control chars, invalid dates -> /genel
    for bad_back in ('/tema', '/day/2026-02-30', '/genel\x00', '/\tevil', '/api/v1/days'):
        r_t = client.post(
            '/takip', data={'action': 'add', 'symbol': 'SVN1', 'back': bad_back}, follow_redirects=False
        )
        assert r_t.status_code == 303 and r_t.headers['location'].startswith('/genel?')
    r_day_back = client.post(
        '/takip',
        data={'action': 'remove', 'symbol': 'SVN1', 'back': '/day/2026-11-01?takip=1&evil=1'},
        follow_redirects=False,
    )
    assert r_day_back.status_code == 303 and r_day_back.headers['location'] == '/day/2026-11-01?takip=1&takip_msg=removed'

    # Non-http Origin is refused; missing Origin (curl/local) still works
    assert client.post('/chat/clear', headers={'Origin': 'javascript://127.0.0.1'}, follow_redirects=False).status_code == 403
    assert client.post('/chat/clear', follow_redirects=False).status_code == 303


def test_desks_compat_route_and_guards(monkeypatch, clean_data_dir):
    import json
    from pathlib import Path
    import kap_triage.analysis.desks as desks
    import kap_triage.web.panel as panel

    monkeypatch.setattr(chat, 'in_collection_window', lambda now: False)
    monkeypatch.setattr(panel, 'load_sectors', lambda: {'SYN1': 'Savunma'})

    # Synthetic populated day with sensitive numbers and disclosure text that must never leak
    synthetic_item = {
        'news_id': '990001',
        'symbol': 'SYN1',
        'kap_url': 'https://www.kap.org.tr/tr/Bildirim/990001',
        'amount': 50000000.0,
        'currency': 'USD',
        'aciklama': 'Gizli sözleşme detayı 50.000.000 USD %42 tutarında anlaşma.',
        'importance': {
            'level': 'high',
            'score': 90,
            'amount_try': 1750000000.0,
            'needs_review': True,
            'needs_review_reasons': ['currency_unclear'],
            'reasons': [{'code': 'size_vs_revenue', 'ratio': 0.42}, {'code': 'foreign_currency', 'currency': 'USD'}],
        },
    }
    Path(clean_data_dir, 'morning_2026-11-10.jsonl').write_text(
        json.dumps(synthetic_item, ensure_ascii=False) + '\n', encoding='utf-8'
    )
    # Verified empty day (file exists, empty)
    Path(clean_data_dir, 'morning_2026-11-11.jsonl').write_text('', encoding='utf-8')

    # Compat route returns direct JSON identical to /api/v1/desks/{day} with strict CSP and no money/text leaks
    r_v1 = client.get('/api/v1/desks/2026-11-10', headers={'Host': 'panel:8765'}, follow_redirects=False)
    r_compat = client.get('/api/desks/2026-11-10', headers={'Host': 'panel:8765'}, follow_redirects=False)
    assert r_v1.status_code == 200 and r_compat.status_code == 200
    assert r_compat.json() == r_v1.json()
    assert r_compat.headers['content-type'].startswith('application/json')
    assert r_compat.headers['content-security-policy'] == app_module.CSP
    assert client.get('/api/desks/2026-11-10', headers={'Host': '127.0.0.1:8765'}).status_code == 200

    body = r_compat.json()
    assert body['day'] == '2026-11-10' and len(body['desks']) == 1
    raw_json = r_compat.text
    for d in body['desks']:
        assert not desks.leaks(d['subject'])
        assert not desks.leaks(d['text'])
    for forbidden in ('50000000', '50.000.000', 'USD', '%42', 'Gizli sözleşme'):
        assert forbidden not in raw_json

    # Verified empty day -> 200 with empty desks list; missing day -> 404 (never falls back to older day)
    r_empty = client.get('/api/desks/2026-11-11', headers={'Host': 'panel:8765'})
    assert r_empty.status_code == 200 and r_empty.json() == {'day': '2026-11-11', 'desks': []}
    r_missing = client.get('/api/desks/2026-11-12', headers={'Host': 'panel:8765'})
    assert r_missing.status_code == 404 and r_missing.json() == {'error': 'no morning list', 'day': '2026-11-12'}

    # 'latest' is explicitly rejected on /api/desks/{day}, while /api/v1/desks/latest stays intact for existing clients
    r_latest_compat = client.get('/api/desks/latest', headers={'Host': 'panel:8765'})
    assert r_latest_compat.status_code == 400 and r_latest_compat.json() == {
        'error': 'explicit day required',
        'day': 'latest',
    }
    r_latest_v1 = client.get('/api/v1/desks/latest', headers={'Host': 'panel:8765'})
    assert r_latest_v1.status_code == 200 and r_latest_v1.json() == {'day': '2026-11-11', 'desks': []}

    # Invalid calendar dates are rejected cleanly
    for bad_day in ('2026-02-30', '2026-13-01', 'not-a-day'):
        r_bad = client.get(f'/api/desks/{bad_day}', headers={'Host': 'panel:8765'})
        assert r_bad.status_code == 404 and r_bad.json() == {'error': 'no morning list', 'day': bad_day}

    # Foreign Host header is refused on both routes
    assert client.get('/api/desks/2026-11-10', headers={'Host': 'evil.example'}).status_code == 403
    assert client.get('/api/v1/desks/2026-11-10', headers={'Host': 'evil.example'}).status_code == 403

    # Nightly collection window (23:40-23:50) blocks both routes with 503 JSON before reading DB
    monkeypatch.setattr(chat, 'in_collection_window', lambda now: True)
    monkeypatch.setattr(panel, 'load_sectors', lambda: (_ for _ in ()).throw(AssertionError('DB read in window')))
    for path in ('/api/desks/2026-11-10', '/api/desks/latest', '/api/v1/desks/2026-11-10'):
        r_win = client.get(path, headers={'Host': 'panel:8765'})
        assert r_win.status_code == 503 and r_win.json() == {'error': 'collection window', 'retry_after': '23:50'}


def test_header_badge_names_the_data_source(monkeypatch):
    import kap_triage.web.panel as panel

    real = client.get('/guvenilirlik').text
    assert '<span class="env-pill real"' in real and 'GERÇEK · Matriks</span>' in real
    assert 'ÖRNEK VERİ' not in real
    monkeypatch.setattr(panel, 'SAMPLE', True)
    sample = client.get('/guvenilirlik').text
    assert 'ÖRNEK VERİ · gerçek veri yok</span>' in sample and 'GERÇEK · Matriks' not in sample
    # The theme label replacement still finds the button inside the new top-actions group
    assert re.search(r'>Tema: (Açık|Koyu|Sistem)</a></div>', sample)
