"""The LangGraph assistant (kap_triage/assistant/agent.py) with fake routers, tools and
extractions: no Ollama, no embedding model, no real data."""

import os
import tempfile
from datetime import date, datetime
from types import SimpleNamespace

import duckdb
import numpy as np

import kap_triage.analysis.morning as morning
import kap_triage.assistant.agent as agent
import kap_triage.assistant.search as rag_index
from kap_triage.assistant.agent import (
    BRIEF_HISTORY_LINKS,
    BRIEF_STEPS,
    FIELDS_NOTE,
    NO_INDEX,
    PERIOD_LIST_MAX,
    TOOLS,
    brief_switch,
    build_graph,
    card_lines,
    compose_brief,
    detail_answer,
    detail_switch,
    period_switch,
    render_period_list,
    route_question,
    step_similar,
    tool_morning,
    tool_search,
    tr_pct,
    validate,
)
from kap_triage.assistant.names import parse_names
from kap_triage.web import chat, form, panel

CTX = {
    'symbols': {'ASELS', 'THYAO', 'KONTR'},
    'last_disclosure': date(2026, 10, 30),
    'last_bar': date(2026, 10, 30),
    'today': date(2026, 11, 2),
}
NAMES, _ = parse_names('ASELS: Aselsan\nTHYAO: Türk Hava Yolları; THY\nKONTR: Kontrolmatik\n')
COMPANY = {'intent': 'company', 'symbol': 'ASELS', 'date': None, 'query': None}


def fake_tools(calls):
    """Every tool records (name, symbol, day) and answers "answer <name>"."""
    return {
        k: (lambda name: (lambda s: calls.append((name, s.get('symbol'), s.get('day'))) or f'answer {name}'))(k)
        for k in TOOLS
    }


def fake_steps(order):
    """Brief steps that record their order."""
    return tuple((n, (lambda name: (lambda st, br: order.append(name) or {'x': name}))(n)) for n, _ in BRIEF_STEPS)


def hit(n):
    return {
        'news_id': str(n),
        'symbol': 'ASELS',
        'published_at': '2026-09-17 10:00:00',
        'kap_url': f'https://www.kap.org.tr/tr/Bildirim/{n}',
    }


CARD = {
    'subject': 'radar',
    'event_type': 'contract',
    'counterparty_name': None,
    'counterparty_origin': 'foreign',
    'duration': '36 ay',
    'amount': 1500000.0,
    'currency': 'USD',
    'vat_included': False,
    'is_revision': False,
    'related_party': None,
    'needs_review': True,
    'needs_review_reasons': ['currency_unclear'],
}


def test_validate():
    # the model's route is checked by code: ticker case, unknown ticker, missing ticker, dates after the last data
    v = validate({'intent': 'company', 'symbol': 'asels', 'date': None, 'query': None}, 'asels?', CTX)
    assert v['symbol'] == 'ASELS' and v['intent'] == 'company'
    assert (
        validate({'intent': 'company', 'symbol': 'XXXX', 'date': None, 'query': None}, 'THYAO işleri', CTX)['symbol']
        == 'THYAO'
    )
    v = validate({'intent': 'why_moved', 'symbol': None, 'date': None, 'query': None}, 'hisse neden düştü', CTX)
    assert v['intent'] == 'unknown' and 'hisse kodu' in v['note']
    v = validate({'intent': 'why_moved', 'symbol': 'KONTR', 'date': '2026-11-01', 'query': None}, 'KONTR', CTX)
    assert v['day'] == '2026-10-30' and '2026-10-30' in v['note']
    v = validate({'intent': 'morning', 'symbol': None, 'date': 'bad', 'query': None}, 'bugün', CTX)
    assert v['day'] == '2026-10-30' and v['note']
    assert (
        validate({'intent': 'nonsense', 'symbol': None, 'date': None, 'query': None}, '?', CTX)['intent'] == 'unknown'
    )
    v = validate(
        {'intent': 'why_moved', 'symbol': 'ASELS', 'date': None, 'query': None}, 'Aselsan dün neden yükseldi?', CTX
    )
    assert v['symbol'] == 'ASELS' and 'şirket adından' in v['note'] and 'Fiyat verisi' in v['note']
    assert validate(COMPANY, 'ASELS işleri', CTX)['note'] is None
    v = validate(
        {'intent': 'morning', 'symbol': None, 'date': '2026-11-02', 'query': None}, 'Bugün neye bakmalıyım?', CTX
    )
    assert v['day'] == '2026-10-30' and 'henüz toplanmadı' in v['note']
    v = validate({'intent': 'morning', 'symbol': None, 'date': '2026-10-28', 'query': None}, '28 Ekim', CTX)
    assert v['day'] == '2026-10-28' and v['note'] is None


def test_names_decide_the_ticker():
    # router v2 (docs/router_v2_rule.md): a company name in the question beats the model's guess
    v = validate(
        {'intent': 'company', 'symbol': None, 'date': None, 'query': None}, 'Aselsan son işleri', CTX, names=NAMES
    )
    assert v['intent'] == 'company' and v['symbol'] == 'ASELS' and v['note'] is None
    assert validate({**COMPANY, 'symbol': 'THYAO'}, 'Aselsan son işleri', CTX, names=NAMES)['symbol'] == 'ASELS'
    v = validate({**COMPANY, 'symbol': 'KONTR'}, 'Aselsan ile KONTR sözleşmesi', CTX, names=NAMES)
    assert v['symbol'] == 'ASELS' and 'birden fazla' in v['note'] and 'ASELS, KONTR' in v['note']
    assert validate({**COMPANY, 'symbol': None}, 'Aselsan son işleri', CTX)['intent'] == 'unknown'  # without names
    r = {'intent': 'company', 'symbol': None, 'date': '2026-10-28', 'query': None}
    c2 = {**CTX, 'names': NAMES}
    v = route_question(r, "Aselsan'ın sözleşmesinin süresi kaç ay?", c2, v2=True)
    assert v['intent'] == 'detail' and v['date_filter'] and v['symbol'] == 'ASELS'
    v = route_question(r, "Aselsan'ın sözleşmesinin süresi kaç ay?", c2, v2=False)
    assert v['intent'] == 'unknown' and not v.get('date_filter')
    r0 = {'intent': 'search', 'symbol': None, 'date': None, 'query': None}
    assert route_question(r0, '28 Ekim savunma bildirimleri', c2, v2=True)['day'] == '2026-10-28'  # date read by code
    assert route_question(r0, '28 Ekim savunma bildirimleri', c2, v2=False)['day'] is None


def test_graph_routes_to_one_tool():
    calls = []
    routes = {
        'q1': COMPANY,
        'q2': {'intent': 'why_moved', 'symbol': 'THYAO', 'date': '2026-10-29', 'query': None},
        'q3': {'intent': 'search', 'symbol': None, 'date': None, 'query': 'Irak'},
    }
    graph = build_graph(lambda q, today: routes[q], fake_tools(calls), CTX)
    assert graph.invoke({'question': 'q1'})['answer'].endswith('answer company')
    assert graph.invoke({'question': 'q2'})['answer'].endswith('answer why_moved') and calls[-1] == (
        'why_moved',
        'THYAO',
        '2026-10-29',
    )
    assert graph.invoke({'question': 'q3'})['answer'] == 'answer search'
    assert tr_pct(0.0213) == '+2,1%' and tr_pct(-0.05) == '-5,0%'


def test_guided_form_skips_the_router():
    # a preset intent (the guided form) never calls the router
    calls, routed = [], []
    g = build_graph(lambda q, t: routed.append(q) or COMPANY, fake_tools(calls), CTX, steps=fake_steps([]))
    out = g.invoke(
        {
            'question': 'ASELS temettü ne kadar?',
            'intent': 'why_moved',
            'symbol': 'ASELS',
            'day': '2026-10-29',
            'note': None,
        }
    )
    assert routed == [] and out['intent'] == 'why_moved' and calls[-1] == ('why_moved', 'ASELS', '2026-10-29')
    out = g.invoke({'question': 'ASELS', 'intent': 'brief', 'symbol': 'ASELS', 'day': None, 'note': None})
    assert routed == [] and ': şirket özeti' in out['answer'] and 'ASELS' in out['answer']


def test_detail_switch_and_card():
    # detail words turn a company/search question into a detail card (docs/detail_card_rule.md)
    base = {'intent': 'company', 'symbol': 'ASELS', 'day': None, 'query': 'q', 'note': None}
    assert detail_switch(base, "ASELS'in Irak sözleşmesinin süresi kaç ay?")['intent'] == 'detail'
    assert detail_switch(base, 'ASELS son bir yılda hangi işleri aldı?')['intent'] == 'company'
    assert (
        detail_switch({**base, 'intent': 'search', 'symbol': None}, 'Hangi ülkeye ihracat sözleşmesi?')['intent']
        == 'detail'
    )
    assert detail_switch({**base, 'intent': 'why_moved'}, 'ASELS ne zaman düştü?')['intent'] == 'why_moved'
    assert detail_switch({**base, 'intent': 'search'}, 'savunma ihracat sözleşmeleri')['intent'] == 'search'
    seen = []
    t = detail_answer(
        'q',
        symbol='ASELS',
        search=lambda q, sym: seen.append(sym) or [hit(1), hit(2)],
        extract=lambda n: CARD,
        card=True,
    )['text']
    assert seen == ['ASELS'] and 'Süre / teslim: 36 ay' in t and 'Tutar: 1.500.000 USD' in t and 'sözleşme' in t
    assert 'Karşı taraf: belirtilmemiş (yurt dışı)' in t and 'KONTROL ET: para birimi belirsiz' in t
    assert any(
        '(yurt içi/dışı belirtilmemiş)' in line
        for line in card_lines(hit(1), {**CARD, 'counterparty_origin': 'unknown'})
    )
    # the source sentence line: only when the field exists
    assert 'Kaynak cümle' not in t
    assert 'Kaynak cümle: "1.500.000 USD bedelli."' in card_lines(
        hit(1), {**CARD, 'source_sentence': '1.500.000 USD bedelli.'}
    )
    assert 'Kaynak cümle: tutar metinde aynen geçmiyor' in '\n'.join(
        card_lines(hit(1), {**CARD, 'source_sentence': None})
    )
    assert 'Başka bildirim olabilir:' in t and 'Bildirim/2' in t and t.index('Bildirim/1') < t.index('Bildirim/2')
    off = detail_answer('q', search=lambda q, sym: [hit(1)], extract=lambda n: 1 / 0, card=False)['text']
    assert 'Süre' not in off and 'Bildirim/1' in off  # card off: links only, no extraction
    assert any(
        'çıkarılamadı' in line
        for line in card_lines(hit(1), {'needs_review': True, 'needs_review_reasons': ['run_error']})
    )
    assert detail_answer('q', search=lambda q, sym: [])['text'].startswith('Bu soruya uygun bildirim bulunamadı')


def test_brief():
    # "bir bak" turns a company question into the four-step brief (docs/brief_rule.md)
    bq = "Aselsan'a bir bak"
    assert brief_switch({'intent': 'company', 'symbol': 'ASELS'}, bq)['intent'] == 'brief'
    assert brief_switch({'intent': 'company', 'symbol': None}, bq)['intent'] == 'company'
    assert brief_switch({'intent': 'search', 'symbol': 'ASELS'}, bq)['intent'] == 'search'
    assert brief_switch({'intent': 'company', 'symbol': 'ASELS'}, 'ASELS son işleri')['intent'] == 'company'
    assert route_question(COMPANY, 'ASELS genel durum', CTX, v2=True)['intent'] == 'brief'
    order = []
    fake = fake_steps(order)
    out = build_graph(lambda q, t: COMPANY, fake_tools([]), CTX, steps=fake).invoke({'question': bq})
    assert order == ['latest', 'history', 'reaction', 'similar'] and set(out['steps']) == set(order)
    assert ': şirket özeti' in out['answer'] and 'ASELS' in out['answer'] and '## 4.' in out['answer']

    def boom(st, br):
        raise ValueError

    out = build_graph(lambda q, t: COMPANY, fake_tools([]), CTX, steps=(('latest', boom),) + fake[1:]).invoke(
        {'question': bq}
    )
    assert (
        out['brief']['latest'] == {'error': 'ValueError'}
        and 'çıkarılamadı' in out['answer']
        and '## 3.' in out['answer']
    )
    assert 'Hesaplanamadı.' in out['answer']  # a failed step gives one line, no crash


def test_compose_brief():
    latest = {
        'news_id': '9',
        'kap_url': 'https://www.kap.org.tr/tr/Bildirim/9',
        'symbol': 'ASELS',
        'published_at': '2026-10-01 10:00:00',
    }
    br = {
        'latest': {
            'hit': latest,
            'data': {
                'subject': 'radar',
                'event_type': 'order',
                'counterparty_origin': 'foreign',
                'duration': '2 yıl',
                'amount': 1500000.0,
                'currency': 'USD',
                'related_party': False,
                'needs_review': False,
                'needs_review_reasons': [],
            },
            'importance': {'level': 'high', 'score': 5, 'reasons': [{'code': 'foreign_currency', 'currency': 'USD'}]},
        },
        'reaction': {'status': 'ok', 't0': '2026-10-02', 'ar0': 0.041, 'z0': 1.2},
        'history': [
            {'published_at': '2026-10-01', 'update': False, 'amount': 1500000.0, 'currency': 'USD', 'kap_url': 'u1'}
        ]
        + [
            {'published_at': '2026-0%d-01' % i, 'update': True, 'amount': None, 'currency': None, 'kap_url': 'u'}
            for i in range(1, 10)
        ],
        'similar': [{'published_at': '2025-05-05 09:00:00', 'score': 0.91, 'kap_url': 'u2'}],
    }
    t = compose_brief('ASELS', br)
    assert 'Tutar: 1.500.000 USD' in t and 'Önem: yüksek (skor 5); döviz (USD)' in t and 'tepki günü 2026-10-02' in t
    assert 'olağandışı mı: hayır' in t and '10 bildirim, 9 güncelleme/düzeltme, 1 Matriks tutar kaydı' in t
    # 8 history links + '... daha' + 1 similar
    assert '... 2 bildirim daha' in t and '(benzerlik 0,91) u2' in t and t.count('\n- ') == BRIEF_HISTORY_LINKS + 2
    assert 'Yok.' in compose_brief('X', {'latest': None, 'history': [], 'reaction': None, 'similar': []})
    assert FIELDS_NOTE in compose_brief('ZZZ', {}) and 'uzun sözleşme' in FIELDS_NOTE and 'ölçülmedi' in FIELDS_NOTE


def test_relative_periods():
    # "geçen ay", "bu hafta", "son 3 ayda" are read by code (docs/relative_periods_rule.md)
    c3 = {**CTX, 'today': date(2026, 11, 13), 'last_disclosure': date(2026, 11, 12)}
    vc = {'intent': 'company', 'symbol': 'ASELS', 'day': None, 'query': 'q', 'note': None}
    p = period_switch(vc, 'ASELS geçen ay ne aldı', c3)
    assert p['period'] == ['2026-10-01', '2026-10-31'] and p['note'] == 'Dönem: 2026-10-01 – 2026-10-31.'
    p = period_switch({**vc, 'intent': 'search', 'day': '2026-11-13'}, 'bu hafta savunma', c3)
    assert p['period'] == ['2026-11-09', '2026-11-12'] and 'son toplanan gün' in p['note'] and p['day'] is None
    p = period_switch({**vc, 'intent': 'why_moved'}, 'ASELS geçen hafta neden düştü', c3)
    assert 'period' not in p and 'kullanılmıyor' in p['note']
    p = period_switch({**vc, 'intent': 'morning', 'note': 'Tarih verilmedi; ...'}, 'geçen hafta neye bakmalıydım', c3)
    assert p['note'].startswith('Dönem: 2026-11-02') and p['period'] == ['2026-11-02', '2026-11-08']
    assert period_switch(vc, '28 Ekim ve geçen hafta', c3) is vc and period_switch(vc, 'ASELS son bildirimi', c3) is vc
    assert route_question(COMPANY, 'ASELS son 3 ayda', c3)['period'] == ['2026-08-13', '2026-11-12']
    t = render_period_list('2026-11-02', '2026-11-08', [])
    assert 'Bu dönemde bildirim yok' in t and '0 yeni iş' in t
    rows = [('2026-11-03 10:00', 'ZZZZ', False, None, None, f'u{i}') for i in range(PERIOD_LIST_MAX + 1)]
    t = render_period_list('2026-11-02', '2026-11-08', rows)
    assert t.count('| ZZZZ |') == PERIOD_LIST_MAX and '1 bildirim daha' in t


def test_no_index_message(monkeypatch):
    # no search index (e.g. sample data): a clear message, never "none found"
    monkeypatch.setattr(rag_index, 'load_index', lambda path=None: None)
    assert (
        tool_search({'question': 'Irak projeleri'}) == NO_INDEX and detail_answer('süresi kaç ay')['text'] == NO_INDEX
    )
    assert step_similar({}, {'latest': {'hit': hit(9)}}) == {'error': 'no_index'}


def test_research_profiles_reach_chat_and_guided_form(monkeypatch):
    hits = [hit(n) for n in (1, 2, 3)]
    index = {key: np.array([h[key] for h in hits]) for key in hits[0]}
    index['vectors'] = np.eye(3)
    malicious = '<script>alert(1)</script> 1.500.000 USD bedelli sözleşme.'
    monkeypatch.setattr(agent, 'load_context', lambda: CTX)
    monkeypatch.setattr(
        agent, 'llm_route', lambda *args: {'intent': 'search', 'symbol': None, 'date': None, 'query': 'radar'}
    )
    monkeypatch.setattr(rag_index, 'load_index', lambda: index)
    monkeypatch.setattr(rag_index, 'embed_query', lambda _: np.array([0.9, 0.7, 0.1]))
    monkeypatch.setattr(
        rag_index,
        'load_rows',
        lambda _: [
            ('1', hits[0]['kap_url'], 'ASELS', hits[0]['published_at'], False, False, 'İş', 'Birinci metin.'),
            ('2', hits[1]['kap_url'], 'ASELS', hits[1]['published_at'], False, False, 'İş', malicious),
        ],
    )
    monkeypatch.setattr(rag_index, 'reranker', lambda: SimpleNamespace(predict=lambda pairs, **_: [-0.25, 2.5]))
    monkeypatch.setattr(
        morning,
        'load_saved',
        lambda _: [
            {
                **CARD,
                'news_id': '2',
                'importance': {
                    'score': 4,
                    'level': 'high',
                    'needs_review': True,
                    'reasons': [{'code': 'long_contract', 'years': 3}],
                },
            }
        ],
    )
    reviews = {'2': [{'day': '2026-09-17', 'decision': 'reject', 'extraction_id': panel.extraction_id(CARD)}]}
    monkeypatch.setattr(panel, 'load_reviews', lambda: reviews)
    monkeypatch.setattr(agent, 'answer_reviews', lambda _: reviews)
    monkeypatch.setattr(form, 'LAST', {})

    now = datetime(2026, 11, 2, 12)
    history = []
    rec = chat.ask('radar', now=now, history=history)
    assert not rec['error']
    first, second, unscored = rec['explanations']
    assert (first['news_id'], first['score'], first['rerank_score']) == ('2', 0.7, 2.5)
    assert (first['search_rank'], first['rerank_rank'], second['search_rank'], second['rerank_rank']) == (2, 1, 1, 2)
    assert unscored['search_rank'] == 3 and 'rerank_rank' not in unscored and 'rerank_score' not in unscored
    body = chat.render_body(history)
    assert body.count('Bu sonuca nasıl ulaştık?') == 3
    assert 'Kosinüs benzerliği: 0,7' in body and 'Yeniden sıralama puanı: -0,25' in body
    assert 'Analist çıkarımı hatalı buldu' in body and 'para birimi belirsiz' in body
    # Regression: a rejected extraction kept its points; no level without an unflagged or confirmed amount
    assert 'Finansal önem puanı</dt><dd>hesaplanmadı · çıkarım hatalı bulundu' in body
    assert '4 · yüksek' not in body and 'Finansal önem gerekçeleri' not in body
    assert 'Tutarla eşleşen kaynak cümlesi' in body and '&lt;script&gt;' in body and '<script>' not in body
    assert 'Gerçekleştirildiği doğrulanamadı.' in body

    rec = form.run({'type': 'search', 'text': 'radar'}, CTX, now=now, chart=lambda _: '')
    guided = form.render_body(set(), {}, rec, '', chat.render_answer, kind='search')
    assert not rec['error'] and guided.count('Bu sonuca nasıl ulaştık?') == 3
    assert 'Yeniden sıralama sonrası konum: 1' in guided

    from kap_triage.analysis import defence, pipeline

    calls = []
    analyze = pipeline.analyze
    agent.clear_card_cache()
    monkeypatch.setattr(
        pipeline,
        'load_rows',
        lambda _, ids: [(nid, hits[1]['kap_url'], 'ASELS', hits[1]['published_at'], malicious) for nid in ids],
    )
    monkeypatch.setattr(defence, 'load_matriks', lambda _: {'2': (100_000, 'USD', 40)})
    monkeypatch.setattr(defence, 'CachedJudge', lambda: (lambda _: 'fact'))
    monkeypatch.setattr(
        pipeline,
        'analyze',
        lambda text, **kwargs: analyze(text, extract=lambda _: calls.append(text) or dict(CARD), **kwargs),
    )
    try:
        rec = form.run({'type': 'detail', 'symbol': 'ASELS', 'text': 'radar'}, CTX, now=now, chart=lambda _: '')
    finally:
        agent.clear_card_cache()
    first, other, _ = rec['explanations']
    assert calls == [malicious] and first['verification_origin'] == 'Bildirim kartı'
    assert 'yapılmadı' in first['checks']['second_extraction']
    assert 'tutar farkı işaretlendi' in first['checks']['provider']
    assert 'kaynak cümlesi kontrol edildi' in first['checks']['judge'].lower()
    assert other['verification_origin'] is None
    t = compose_brief('X', {'latest': None, 'history': [], 'reaction': None, 'similar': {'error': 'no_index'}})
    assert 'Arama indeksi bu bilgisayarda yok' in t and 'Yok.' not in t


def test_explanation_profile_edge_cases(monkeypatch):
    import numpy as np

    from kap_triage.web import chat

    assert chat.score_text(float(np.float32(0.7))) == '0,700'
    assert chat.score_text(-0.25) == '-0,250' and chat.score_text(2.5) == '2,500' and chat.score_text(0) == '0,000'
    for bad in (True, False, float('nan'), float('inf'), float('-inf'), None, '0.7'):
        assert chat.score_text(bad) is None

    sample_url = 'https://www.kap.org.tr/tr/Bildirim/ornek-001'
    real_url = 'https://www.kap.org.tr/tr/Bildirim/12345'
    assert 'Örnek kaynak' in chat.linkify(f'Kaynak: {sample_url}') and 'href=' not in chat.linkify(sample_url)
    assert 'href="https://www.kap.org.tr/tr/Bildirim/12345"' in chat.linkify(real_url)

    profiles = [
        {
            'news_id': '1',
            'symbol': 'ORNEK',
            'published_at': None,
            'kap_url': sample_url,
            'score': float(np.float32(0.7)),
            'search_rank': 1,
            'rerank_score': True,
        },
        {'news_id': '2', 'symbol': 'ORNEK', 'kap_url': real_url},
    ]
    assert chat.answer_context({'explanations': profiles})['review_snapshot'] == {}
    html_out = chat.render_explanations(profiles)
    assert 'Örnek kaynak' in html_out and f'href="{sample_url}"' not in html_out
    assert f'href="{real_url}"' in html_out
    assert 'Kosinüs benzerliği: 0,700' in html_out and 'Yeniden sıralama puanı yok.' in html_out

    hits = [
        {'news_id': '1', 'symbol': 'ASELS', 'published_at': '2026-09-17 09:00', 'kap_url': real_url},
        {'news_id': '2', 'symbol': 'ASELS', 'published_at': '2026-09-17 10:00', 'kap_url': real_url},
    ]
    live_card = {'news_id': '2', 'amount': 1000, 'needs_review': False, 'needs_review_reasons': []}
    live_imp = {'score': 3, 'level': 'medium', 'reasons': []}
    monkeypatch.setattr(morning, 'load_saved', lambda _: [])
    matched = agent.search_profiles(hits, {}, live_card, live_imp)
    assert matched[0]['verification_origin'] is None and matched[0]['financial'] is None
    assert matched[1]['verification_origin'] == 'Bildirim kartı' and matched[1]['financial'] == {**live_imp, 'reasons': (), 'ratio': None}
    mismatched = agent.search_profiles(hits, {}, {'amount': 1000}, live_imp, live_news_id='999')
    assert all(p['verification_origin'] is None and p['financial'] is None for p in mismatched)


def test_empty_morning(monkeypatch):
    # a day with no disclosures: the empty list, without extraction or an index update
    with tempfile.TemporaryDirectory() as d:
        db = os.path.join(d, 't.duckdb')
        con = duckdb.connect(db)
        con.execute('CREATE TABLE disclosures(published_at TIMESTAMP)')
        con.close()

        def no_enrich(items):
            raise AssertionError('enrich called on an empty day')

        monkeypatch.setattr(agent, 'DB_PATH', db)
        monkeypatch.setattr(morning, 'enrich', no_enrich)
        t = tool_morning({'day': '2031-01-04'})
    assert '0 bildirim' in t and 'Bugün yeni iş ilişkisi bildirimi yok.' in t and 'tek okumayla' not in t


def test_empty_archive_none_dates_and_verified_empty_vs_missing_list(monkeypatch, tmp_path):
    empty_ctx = {'symbols': {'ASELS'}, 'last_disclosure': None, 'last_bar': None, 'today': date(2026, 11, 14)}

    # validate never crashes on None last_disclosure / last_bar and never prints 'None'
    vm = validate({'intent': 'morning', 'symbol': None, 'date': None, 'query': None}, 'bugün', empty_ctx)
    assert vm['day'] is None and 'None' not in (vm['note'] or '')
    vm2 = validate({'intent': 'morning', 'symbol': None, 'date': '2026-11-12', 'query': None}, '12 Kasım', empty_ctx)
    assert vm2['day'] == '2026-11-12'
    vw = validate({'intent': 'why_moved', 'symbol': 'ASELS', 'date': None, 'query': None}, 'ASELS', empty_ctx)
    assert vw['day'] is None and 'None' not in (vw['note'] or '')
    vw2 = validate({'intent': 'why_moved', 'symbol': 'ASELS', 'date': '2026-11-12', 'query': None}, 'ASELS', empty_ctx)
    assert vw2['day'] is None and 'fiyat verisi yok' in (vw2['note'] or '')

    # tools handle day=None without TypeError
    assert 'kayıtlı sabah listesi bulunamadı' in tool_morning({'day': None})
    assert 'fiyat verisi yok' in agent.tool_why_moved({'symbol': 'ASELS', 'day': None})

    # Distinguish verified empty day (saved empty morning_<day>.jsonl exists) vs missing list (no file)
    db = str(tmp_path / 'empty.duckdb')
    con = duckdb.connect(db)
    con.execute('CREATE TABLE disclosures(published_at TIMESTAMP)')
    con.close()
    monkeypatch.setattr(agent, 'DB_PATH', db)
    monkeypatch.setattr(morning, 'load_saved', lambda d: [] if str(d) == '2031-01-04' else None)

    verified = tool_morning({'day': '2031-01-04'})
    missing = tool_morning({'day': '2031-01-05'})
    assert 'Bugün yeni iş ilişkisi bildirimi yok.' in verified
    assert 'eksik liste' not in verified and 'kayıtlı sabah listesi bulunamadı' not in verified
    assert 'kayıtlı sabah listesi bulunamadı' in missing and 'doğrulanmış boş gün değil' in missing

    # Chat validate() must NOT redirect an explicitly requested verified empty day (> last_disclosure) to an older day
    ctx_older = {'symbols': {'ASELS'}, 'last_disclosure': date(2026, 11, 12), 'last_bar': date(2026, 11, 12), 'today': date(2026, 11, 14)}
    monkeypatch.setattr(morning, 'load_saved', lambda d: [] if str(d) == '2026-11-13' else None)
    v_saved = validate({'intent': 'morning', 'symbol': None, 'date': '2026-11-13', 'query': None}, '13 Kasım', ctx_older)
    assert v_saved['day'] == '2026-11-13' and v_saved['note'] is None
    v_missing = validate({'intent': 'morning', 'symbol': None, 'date': '2026-11-14', 'query': None}, '14 Kasım', ctx_older)
    assert v_missing['day'] == '2026-11-12' and 'henüz toplanmadı' in v_missing['note']


def _patch_card_pipeline(monkeypatch, rows_by_id, matriks_by_id, counts, *, analyze_fn=None, judge_cls=None):
    from kap_triage.analysis import defence, pipeline
    from kap_triage.analysis import morning as morning_mod

    def fake_load_rows(date_value, ids):
        counts['load_rows'] += 1
        return [
            (str(nid), f'https://www.kap.org.tr/tr/Bildirim/{nid}', 'ASELS', '2026-09-17 10:00:00', rows_by_id[str(nid)])
            for nid in ids
            if str(nid) in rows_by_id
        ]

    def fake_load_matriks(news_ids):
        counts['load_matriks'] += 1
        return {str(nid): matriks_by_id[str(nid)] for nid in news_ids if str(nid) in matriks_by_id}

    class FakeJudge:
        def __init__(self):
            counts['CachedJudge'] += 1

        def __call__(self, sentence):
            return 'fact'

    def fake_analyze(text, **kwargs):
        counts['analyze'] += 1
        if analyze_fn is not None:
            return analyze_fn(text, **kwargs)
        return dict(CARD)

    def fake_judge_pass(results, texts, judge, **kwargs):
        counts['judge_pass'] += 1
        return results

    monkeypatch.setattr(pipeline, 'load_rows', fake_load_rows)
    monkeypatch.setattr(defence, 'load_matriks', fake_load_matriks)
    monkeypatch.setattr(defence, 'CachedJudge', judge_cls or FakeJudge)
    monkeypatch.setattr(pipeline, 'analyze', fake_analyze)
    monkeypatch.setattr(pipeline, 'judge_pass', fake_judge_pass)
    monkeypatch.setattr(morning_mod, 'load_saved', lambda _: [])
    monkeypatch.setattr(panel, 'load_reviews', lambda: {})
    monkeypatch.setattr(agent, 'answer_reviews', lambda _: {})


def test_card_cache_hit_and_cached_judge_guard(monkeypatch):
    from kap_triage.analysis import defence

    rows = {'2': 'İlk sözleşme. 1.500.000 USD bedelli sözleşme.'}
    matriks = {'2': (1_500_000.0, 'USD', 40.0)}
    counts = {'load_rows': 0, 'load_matriks': 0, 'CachedJudge': 0, 'analyze': 0, 'judge_pass': 0}
    _patch_card_pipeline(monkeypatch, rows, matriks, counts)
    agent.clear_card_cache()
    try:
        first = agent.extract_card('2')
        assert first is not None and counts == {
            'load_rows': 2,
            'load_matriks': 2,
            'CachedJudge': 1,
            'analyze': 1,
            'judge_pass': 1,
        }

        def fail_judge():
            raise AssertionError('CachedJudge must not be constructed on cache hit')

        monkeypatch.setattr(defence, 'CachedJudge', fail_judge)
        second = agent.extract_card('2')
        assert second is first
        assert counts == {
            'load_rows': 3,
            'load_matriks': 3,
            'CachedJudge': 1,
            'analyze': 1,
            'judge_pass': 1,
        }
    finally:
        agent.clear_card_cache()


def test_card_cache_invalidated_by_source_changes(monkeypatch):
    rows = {'2': 'Metin v1. 1.500.000 USD bedelli.'}
    matriks = {}
    counts = {'load_rows': 0, 'load_matriks': 0, 'CachedJudge': 0, 'analyze': 0, 'judge_pass': 0}
    _patch_card_pipeline(monkeypatch, rows, matriks, counts)
    agent.clear_card_cache()
    try:
        c0 = agent.extract_card('2')
        assert counts['analyze'] == 1

        rows['2'] = 'Metin v2. 1.500.000 USD bedelli.'  # (a) text correction
        c1 = agent.extract_card('2')
        assert c1 is not c0 and counts['analyze'] == 2

        matriks['2'] = (1_500_000.0, 'USD', 40.0)  # (c) provider record added
        c2 = agent.extract_card('2')
        assert c2 is not c1 and counts['analyze'] == 3

        matriks['2'] = (2_000_000.0, 'USD', 40.0)  # (b) provider value change
        c3 = agent.extract_card('2')
        assert c3 is not c2 and counts['analyze'] == 4

        del matriks['2']  # (d) provider record removed
        c4 = agent.extract_card('2')
        assert c4 is not c3 and counts['analyze'] == 5
    finally:
        agent.clear_card_cache()


def test_card_cache_text_change_same_six_fields_invalidates_history(monkeypatch):
    from kap_triage import review_state
    from kap_triage.analysis import defence

    rows = {'2': 'İlk cümle: 1.500.000 USD tutarında sözleşme.'}
    matriks = {'2': (1_500_000.0, 'USD', 40.0)}
    counts = {'load_rows': 0, 'load_matriks': 0, 'CachedJudge': 0, 'analyze': 0, 'judge_pass': 0}
    _patch_card_pipeline(monkeypatch, rows, matriks, counts)
    importance = {'score': 4, 'level': 'high', 'needs_review': True, 'reasons': []}
    agent.clear_card_cache()
    try:
        c1 = agent.extract_card('2')
        profiles = agent.search_profiles([hit(2)], {'2': rows['2']}, c1, importance, reviews={})
        rec = {
            **chat.answer_context({'explanations': profiles}),
            'q': 'sözleşme?',
            'a': 'cevap',
            'at': '12:00',
            'seconds': 0.1,
            'intent': 'detail',
            'error': False,
        }
        assert 'İlk cümle' in c1['source_sentence']
        assert chat.answer_is_current(rec, saved={}, reviews={})

        rows['2'] = 'Güncel metin: 1.500.000 USD tutarında sözleşme.'
        c2 = agent.extract_card('2')
        assert c2 is not c1 and counts['analyze'] == 2
        assert 'Güncel metin' in c2['source_sentence']
        assert review_state.extraction_id(c1) == review_state.extraction_id(c2)

        monkeypatch.setattr(
            defence, 'CachedJudge', lambda: (_ for _ in ()).throw(AssertionError('CachedJudge during history check'))
        )
        assert not chat.answer_is_current(rec, saved={}, reviews={})
        html_out = chat.render_body([rec], saved_items=[], reviews={})
        assert chat.STALE_ANSWER in html_out
        assert counts['analyze'] == 2 and counts['judge_pass'] == 2 and counts['CachedJudge'] == 2
    finally:
        agent.clear_card_cache()


def test_card_cache_source_change_without_reask_invalidates_history(monkeypatch):
    from kap_triage.analysis import defence

    rows = {'2': 'İlk cümle: 1.500.000 USD bedelli.'}
    matriks = {}
    counts = {'load_rows': 0, 'load_matriks': 0, 'CachedJudge': 0, 'analyze': 0, 'judge_pass': 0}
    _patch_card_pipeline(monkeypatch, rows, matriks, counts)
    agent.clear_card_cache()
    try:
        c1 = agent.extract_card('2')
        profiles = agent.search_profiles([hit(2)], {'2': rows['2']}, c1, {}, reviews={})
        rec = chat.answer_context({'explanations': profiles})
        assert chat.answer_is_current(rec, saved={}, reviews={})

        rows['2'] = 'Sonradan değişen metin: 1.500.000 USD bedelli.'
        monkeypatch.setattr(
            defence, 'CachedJudge', lambda: (_ for _ in ()).throw(AssertionError('CachedJudge during history check'))
        )
        assert not chat.answer_is_current(rec, saved={}, reviews={})
        assert counts['analyze'] == 1 and counts['judge_pass'] == 1 and counts['CachedJudge'] == 1
    finally:
        agent.clear_card_cache()


def test_card_cache_unreadable_or_missing_source_fails_closed(monkeypatch):
    from kap_triage.analysis import pipeline

    rows = {'2': '1.500.000 USD bedelli.'}
    matriks = {}
    counts = {'load_rows': 0, 'load_matriks': 0, 'CachedJudge': 0, 'analyze': 0, 'judge_pass': 0}
    _patch_card_pipeline(monkeypatch, rows, matriks, counts)
    agent.clear_card_cache()
    try:
        c1 = agent.extract_card('2')
        profiles = agent.search_profiles([hit(2)], {'2': rows['2']}, c1, {}, reviews={})
        rec = chat.answer_context({'explanations': profiles})
        real_load_rows = pipeline.load_rows

        def broken_load_rows(*_args, **_kwargs):
            counts['load_rows'] += 1
            raise duckdb.IOException('locked')

        monkeypatch.setattr(pipeline, 'load_rows', broken_load_rows)
        try:
            agent.extract_card('2')
            raise AssertionError('extract_card must raise when load_rows raises')
        except duckdb.IOException:
            pass
        assert counts['analyze'] == 1
        assert not chat.answer_is_current(rec, saved={}, reviews={})

        monkeypatch.setattr(pipeline, 'load_rows', real_load_rows)
        rows.clear()
        assert not chat.answer_is_current(rec, saved={}, reviews={})
        assert agent.extract_card('2') is None
        assert agent.get_cached_card('2') is None
    finally:
        agent.clear_card_cache()


def test_card_cache_races_fail_closed_and_keep_newer_entry(monkeypatch):
    import threading

    rows = {'2': 'Başlangıç metni: 1.500.000 USD.'}
    matriks = {}
    counts = {'load_rows': 0, 'load_matriks': 0, 'CachedJudge': 0, 'analyze': 0, 'judge_pass': 0}
    mutated_once = False

    def mutate_mid_call(text, **kwargs):
        nonlocal mutated_once
        if not mutated_once:
            mutated_once = True
            rows['2'] = 'Ara değişiklik: 1.500.000 USD.'
        return dict(CARD)

    _patch_card_pipeline(monkeypatch, rows, matriks, counts, analyze_fn=mutate_mid_call)
    agent.clear_card_cache()
    try:
        # 1. Source changes mid-call -> None, nothing cached, next call extracts new text
        assert agent.extract_card('2') is None
        assert agent.get_cached_card('2') is None
        card = agent.extract_card('2')
        assert card is not None and 'Ara değişiklik' in card['source_sentence']
        assert agent.get_cached_card('2').data is card and counts['analyze'] == 2

        # 2. Row deleted mid-call -> None and existing cache entry dropped
        rows['2'] = 'Silinecek metin: 1.500.000 USD.'
        deleted = False

        def delete_mid_call(text, **kwargs):
            nonlocal deleted
            deleted = True
            rows.pop('2', None)
            return dict(CARD)

        _patch_card_pipeline(monkeypatch, rows, matriks, counts, analyze_fn=delete_mid_call)
        assert agent.extract_card('2') is None
        assert deleted and agent.get_cached_card('2') is None

        # 3. Deterministic interleaving: old input finishes after new input -> newer entry stays in cache
        agent.clear_card_cache()
        rows['2'] = 'Eski girdi: 1.500.000 USD.'
        counts.update(analyze=0, judge_pass=0, CachedJudge=0)
        t1_in_analyze = threading.Event()
        t1_release = threading.Event()
        results = {}

        def gated_analyze(text, **kwargs):
            if text.startswith('Eski girdi'):
                t1_in_analyze.set()
                assert t1_release.wait(timeout=5)
                return {**CARD, 'subject': 'old'}
            return {**CARD, 'subject': 'new'}

        _patch_card_pipeline(monkeypatch, rows, matriks, counts, analyze_fn=gated_analyze)
        th1 = threading.Thread(target=lambda: results.__setitem__('old', agent.extract_card('2')))
        th1.start()
        assert t1_in_analyze.wait(timeout=5)

        rows['2'] = 'Yeni girdi: 1.500.000 USD.'
        results['new'] = agent.extract_card('2')
        t1_release.set()
        th1.join(timeout=5)

        assert results['old'] is None
        assert results['new'] is not None and results['new']['subject'] == 'new'
        assert agent.get_cached_card('2').data is results['new']
        assert agent.extract_card('2') is results['new'] and counts['analyze'] == 2

        # 4. Concurrent identical first requests -> first store wins
        agent.clear_card_cache()
        barrier = threading.Barrier(2)

        def concurrent_analyze(text, **kwargs):
            barrier.wait(timeout=5)
            return dict(CARD)

        _patch_card_pipeline(monkeypatch, rows, matriks, counts, analyze_fn=concurrent_analyze)
        pair = []
        threads = [threading.Thread(target=lambda: pair.append(agent.extract_card('2'))) for _ in range(2)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=5)
        assert len(pair) == 2 and pair[0] is pair[1] and agent.get_cached_card('2').data is pair[0]
    finally:
        agent.clear_card_cache()


def test_source_fingerprints_real_duckdb(monkeypatch, tmp_path):
    from kap_triage import database as kapdb
    from kap_triage.analysis import defence, pipeline

    db = str(tmp_path / 'kap.duckdb')
    kapdb.init_db(db)
    with kapdb.open_writer(db) as con:
        con.execute(
            "INSERT INTO new_business (url, sym, date, cur, amount, tcmb_ex_rt) "
            "VALUES ('https://www.kap.org.tr/tr/Bildirim/10', 'ASELS', DATE '2026-09-17', 'USD', 1500000.0, 40.0)"
        )
        con.execute(
            "INSERT INTO disclosures (news_id, kap_url, symbol, published_at, aciklama) "
            "VALUES ('10', 'https://www.kap.org.tr/tr/Bildirim/10', 'ASELS', TIMESTAMP '2026-09-17 10:00:00', 'Gerçek SQL test metni.')"
        )
    kapdb.release_coordination()

    monkeypatch.setattr(pipeline, 'DB_PATH', db)
    monkeypatch.setattr(defence, 'DB_PATH', db)
    monkeypatch.setattr(
        defence, 'CachedJudge', lambda: (_ for _ in ()).throw(AssertionError('CachedJudge must not run'))
    )
    fps = agent.source_fingerprints(['10', 'missing'])
    assert len(fps['10']) == 64 and fps['missing'] is None


def test_detail_answer_broadening_notice_and_render(monkeypatch):
    import kap_triage.assistant.search as rag_search

    scenarios = [
        ('filtered_has_results', {'on_day': '2026-09-17'}, [hit(1), hit(2)], [], 1, 0),
        ('filtered_empty_unfiltered_hits', {'on_day': '2026-09-17'}, [], [hit(1), hit(2)], 2, 1),
        ('period_empty_unfiltered_hits', {'period': ('2026-09-01', '2026-09-30')}, [], [hit(1), hit(2)], 2, 1),
        ('both_empty', {'on_day': '2026-09-17'}, [], [], 2, 1),
        ('no_date_filter', {}, [], [], 1, 0),
    ]

    for name, date_kw, first_hits, fallback_hits, expected_calls, expected_notices in scenarios:
        positions = {}
        for mode, sources in (('cli', None), ('panel', {})):
            calls = []
            monkeypatch.setattr(rag_search, 'load_index', lambda: {'dummy': True})

            def fake_search_question(_idx, q, *, symbol=None, k=5, on_day=None, period=None, **kw):
                calls.append({'symbol': symbol, 'on_day': on_day, 'period': period, 'has_sources': 'sources' in kw})
                if on_day is not None or period is not None:
                    return list(first_hits)
                return list(fallback_hits)

            monkeypatch.setattr(rag_search, 'search_question', fake_search_question)
            res = detail_answer(
                'sözleşme süresi?',
                symbol='ASELS',
                extract=lambda _: dict(CARD),
                card=True,
                sources=sources,
                **date_kw,
            )
            assert len(calls) == expected_calls, (name, mode, calls)
            assert all(c['symbol'] == 'ASELS' for c in calls), (name, mode)
            assert all(c['has_sources'] == (sources is not None) for c in calls), (name, mode)
            if expected_calls == 2:
                assert calls[0]['on_day'] == date_kw.get('on_day') and calls[0]['period'] == date_kw.get('period')
                assert calls[1]['on_day'] is None and calls[1]['period'] is None
            if fallback_hits:
                assert [h['news_id'] for h in res['hits']] == [h['news_id'] for h in fallback_hits]

            lines = res['text'].splitlines()
            assert res['text'].count(agent.BROADENED_NOTICE) == expected_notices, (name, mode, res['text'])
            if expected_notices:
                positions[mode] = lines.index(agent.BROADENED_NOTICE)
            if name == 'both_empty':
                assert 'Bu soruya uygun bildirim bulunamadı.' in res['text']
                assert res['text'].index(agent.BROADENED_NOTICE) < res['text'].index(
                    'Bu soruya uygun bildirim bulunamadı.'
                )
            if sources is not None:
                rec = {
                    'q': 'sözleşme süresi?',
                    'a': res['text'],
                    'at': '12:00',
                    'seconds': 0.1,
                    'intent': 'detail',
                    'error': False,
                }
                rendered = chat.render_body([rec], saved_items=[], reviews={})
                assert rendered.count(agent.BROADENED_NOTICE) == expected_notices, (name, rendered)

        if len(positions) == 2:
            assert positions['cli'] == positions['panel']

    # No index -> 0 calls, 0 notices
    no_idx_calls = []
    monkeypatch.setattr(rag_search, 'load_index', lambda: None)
    monkeypatch.setattr(rag_search, 'search_question', lambda *a, **kw: no_idx_calls.append(1) or [])
    for sources in (None, {}):
        out = detail_answer('sözleşme süresi?', symbol='ASELS', on_day='2026-09-17', sources=sources)
        assert out['text'] == NO_INDEX and not no_idx_calls and agent.BROADENED_NOTICE not in out['text']


def test_rerank_wording_honesty_and_repo_scan(monkeypatch):
    from pathlib import Path

    hits = [hit(1), hit(2)]
    monkeypatch.setattr(rag_index, 'load_index', lambda: {'dummy': True})
    monkeypatch.setattr(rag_index, 'search_question', lambda *a, **kw: list(hits))
    expected_search_footer = (
        'Sonuçlar anlam benzerliğine göre sıralandı. Yeniden sıralama 20 soruluk Set D üzerinde seçildi; '
        'aynı sette doğru bildirim ilk 5 sonuçta 20/20, ilk sırada 17/20 (bağımsız bir tahmin değil). '
        'Yalnız gömme aramasıyla, bir kez kullanılan 48 soruda ilk 5 isabet 0,875. '
        'KAP metnini okuyarak doğrulayın.'
    )
    expected_detail_footer = (
        "Doğru bildirim ilk 5'te: seçimin yapıldığı 20 soruluk sette 20/20 (bağımsız bir tahmin değil). "
        'KAP metnini okuyarak doğrulayın.'
    )
    monkeypatch.setattr(agent, 'search_profiles', lambda *a, **kw: [])
    cli_search = tool_search({'question': 'radar', 'symbol': 'ASELS', 'query': 'radar'})
    panel_search = tool_search({'question': 'radar', 'symbol': 'ASELS', 'query': 'radar', 'explain': True})['answer']
    assert cli_search.strip().endswith(expected_search_footer)
    assert panel_search.strip().endswith(expected_search_footer)

    for sources in (None, {}):
        detail_links = detail_answer(
            'radar', symbol='ASELS', search=lambda q, s: list(hits), card=False, sources=sources
        )['text']
        assert detail_links.strip().endswith(expected_detail_footer)

    assert FIELDS_NOTE.startswith('Tutar ve para birimi ölçüldü (bağımsız 100 bildirimde 1 sessiz hata);')

    root = Path(agent.__file__).resolve().parents[1]
    excluded = {
        'reliability.py',
        'reliability_data.py',
        'ui.py',
        'demo_render.py',
        '__init__.py',
    }
    for folder in (root / 'assistant', root / 'web'):
        for path in sorted(folder.glob('*.py')):
            if folder.name == 'web' and path.name in excluded:
                continue
            text = path.read_text(encoding='utf-8')
            assert 'Bağımsız 20' not in text and 'bağımsız testte' not in text, str(path)


def test_extract_card_uses_fingerprinted_provider_and_two_matriks_reads(monkeypatch):
    from kap_triage.analysis import defence

    text = '1.500.000 USD bedelli sözleşme.'
    p1 = (1_500_000.0, 'USD', 40.0)
    p2 = (2_000_000.0, 'USD', 42.0)
    rows = {'2': text}
    matriks = {'2': p1}
    counts = {'load_rows': 0, 'load_matriks': 0, 'CachedJudge': 0, 'analyze': 0, 'judge_pass': 0}
    seen_providers = []

    def capture_analyze(_text, **kwargs):
        seen_providers.append(kwargs.get('matriks'))
        return dict(CARD)

    # 1. Sequential [P1, P2, P1] from load_matriks: analyze sees P1, post-check sees P2 != P1 and fails closed in 2 reads
    _patch_card_pipeline(monkeypatch, rows, matriks, counts, analyze_fn=capture_analyze)
    seq = iter([p1, p2, p1])

    def seq_matriks(_ids):
        counts['load_matriks'] += 1
        return {'2': next(seq)}

    monkeypatch.setattr(defence, 'load_matriks', seq_matriks)
    agent.clear_card_cache()
    try:
        assert agent.extract_card('2') is None
        assert seen_providers == [p1]
        assert counts['load_matriks'] == 2
        assert agent.get_cached_card('2') is None

        # 2. Live provider flips P1 -> P2 -> P1 around CachedJudge() construction: analyze STILL receives P1,
        # load_matriks runs only twice (pre + post), and stored fingerprint equals fp(P1).
        agent.clear_card_cache()
        counts.update(load_rows=0, load_matriks=0, CachedJudge=0, analyze=0, judge_pass=0)
        seen_providers.clear()
        live_matriks = {'2': p1}

        def flip_matriks(_ids):
            counts['load_matriks'] += 1
            return {'2': live_matriks['2']}

        class FlipJudge:
            def __init__(self):
                counts['CachedJudge'] += 1
                live_matriks['2'] = p2  # would have poisoned defence_context

            def __call__(self, _sentence):
                return 'fact'

        def post_restore_analyze(_text, **kwargs):
            seen_providers.append(kwargs.get('matriks'))
            live_matriks['2'] = p1  # restored before post-check (ABA)
            return dict(CARD)

        _patch_card_pipeline(monkeypatch, rows, live_matriks, counts, analyze_fn=post_restore_analyze, judge_cls=FlipJudge)
        monkeypatch.setattr(defence, 'load_matriks', flip_matriks)
        card = agent.extract_card('2')
        expected_fp = agent._card_fingerprint('2', text, p1)
        entry = agent.get_cached_card('2')
        assert card is not None
        assert seen_providers == [p1]
        assert counts['load_matriks'] == 2
        assert entry is not None and entry.fingerprint == expected_fp and card.source_fp == expected_fp
    finally:
        agent.clear_card_cache()


def test_evicted_live_card_keeps_source_fp_and_fails_current_check(monkeypatch):
    import copy
    import json

    s1 = 'İlk sözleşme: 1.500.000 USD bedelli sözleşme.'
    s2 = 'Değişmiş sözleşme: 2.000.000 USD bedelli sözleşme.'
    rows = {'2': s1}
    matriks = {'2': (1_500_000.0, 'USD', 40.0)}
    counts = {'load_rows': 0, 'load_matriks': 0, 'CachedJudge': 0, 'analyze': 0, 'judge_pass': 0}
    _patch_card_pipeline(monkeypatch, rows, matriks, counts)
    importance = {'score': 4, 'level': 'high', 'needs_review': True, 'reasons': []}
    expected_fp1 = agent._card_fingerprint('2', s1, matriks['2'])
    agent.clear_card_cache()
    try:
        card_a = agent.extract_card('2')
        assert card_a is not None and getattr(card_a, 'source_fp', None) == expected_fp1

        # CardData dict & copy compatibility
        dumped = json.dumps(card_a, sort_keys=True)
        unpacked = {**card_a}
        assert 'source_fp' not in json.loads(dumped)
        assert dumped == json.dumps(unpacked, sort_keys=True) and type(unpacked) is dict and unpacked == card_a
        assert card_a.copy().source_fp == expected_fp1 and copy.deepcopy(card_a).source_fp == expected_fp1

        # Control: unchanged source and no second store -> cached=True, answer_is_current is True
        ctrl_profiles = agent.search_profiles([hit(2)], {'2': s1}, card_a, importance, reviews={})
        assert ctrl_profiles[0]['snapshot']['cached'] is True
        assert ctrl_profiles[0]['snapshot']['source_fp'] == expected_fp1
        assert chat.answer_is_current(chat.answer_context({'explanations': ctrl_profiles}), saved={}, reviews={})

        # Concurrent overwrite simulation: S2 stored into cache before card_A enters search_profiles
        rows['2'] = s2
        card_b = agent.extract_card('2')
        assert card_b is not card_a and agent.get_cached_card('2').data is card_b

        evicted_profiles = agent.search_profiles([hit(2)], {'2': s2}, card_a, importance, reviews={})
        snap = evicted_profiles[0]['snapshot']
        assert snap['cached'] is False
        assert snap['source_fp'] == expected_fp1
        assert not chat.answer_is_current(chat.answer_context({'explanations': evicted_profiles}), saved={}, reviews={})
    finally:
        agent.clear_card_cache()
