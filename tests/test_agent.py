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
    # Codex A2.1 finding: a rejected extraction kept its points; no level without an unflagged or confirmed amount
    assert 'Finansal önem puanı</dt><dd>hesaplanmadı · çıkarım hatalı bulundu' in body
    assert '4 · yüksek' not in body and 'Finansal önem gerekçeleri' not in body
    assert 'Tutarla eşleşen kaynak cümlesi' in body and '&lt;script&gt;' in body and '<script>' not in body
    assert 'Gerçekleştirildiği doğrulanamadı.' in body

    rec = form.run({'type': 'search', 'text': 'radar'}, CTX, now=now, chart=lambda _: '')
    guided = form.render_body(set(), {}, rec, '', chat.render_answer, kind='search')
    assert not rec['error'] and guided.count('Bu sonuca nasıl ulaştık?') == 3
    assert 'Yeniden sıralama sonrası konum: 1' in guided

    from kap_triage.analysis import pipeline

    calls = []
    analyze = pipeline.analyze
    monkeypatch.setattr(agent, '_CARDS', {})
    monkeypatch.setattr(
        pipeline,
        'load_rows',
        lambda _, ids: [(nid, hits[1]['kap_url'], 'ASELS', hits[1]['published_at'], malicious) for nid in ids],
    )
    monkeypatch.setattr(pipeline, 'defence_context', lambda _: ({'2': (100_000, 'USD', 40)}, lambda _: 'fact'))
    monkeypatch.setattr(
        pipeline,
        'analyze',
        lambda text, **kwargs: analyze(text, extract=lambda _: calls.append(text) or dict(CARD), **kwargs),
    )
    rec = form.run({'type': 'detail', 'symbol': 'ASELS', 'text': 'radar'}, CTX, now=now, chart=lambda _: '')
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
