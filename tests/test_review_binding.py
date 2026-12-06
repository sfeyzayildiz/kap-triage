"""Extraction-bound decisions and financial visibility on synthetic records and temporary review logs."""

import ast
import inspect
import json
import re
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock

import pytest
from bs4 import BeautifulSoup
from fastapi.testclient import TestClient

import kap_triage.web.app as app_module
import kap_triage.web.chat as chat
import kap_triage.web.panel as panel
from kap_triage import review_state
from kap_triage.analysis import morning
from kap_triage.analysis.importance import score
from kap_triage.assistant import agent
from kap_triage.web import charts, form, watchlist

DAY = '2026-11-02'
LOCAL = 'http://127.0.0.1:8765'


def flagged(nid='501', amount=60_000_000.0, **extra):
    """A flagged extraction with real importance reasons: turnover ratio 75 %, foreign currency, long contract."""
    return {
        'news_id': nid,
        'symbol': 'SYN' + nid[-1],
        'kap_url': f'https://www.kap.org.tr/tr/Bildirim/ornek-{nid}',
        'published_at': f'{DAY} 10:00:00',
        'amount': amount,
        'currency': 'USD',
        'event_type': 'contract',
        'is_revision': False,
        'previous_amount': None,
        'duration': '3 yıl',
        'importance': {
            'score': 6,
            'level': 'high',
            'kind': 'new',
            'amount_try': amount * 40,
            'needs_review': True,
            'needs_review_reasons': ['amount_vs_matriks'],
            'reasons': [
                {'code': 'size_vs_revenue', 'ratio': 0.75, 'source': 'own', 'points': 4},
                {'code': 'foreign_currency', 'currency': 'USD', 'points': 1},
                {'code': 'long_contract', 'years': 3.0, 'points': 1},
            ],
        },
        **extra,
    }


def decision(item, kind='confirm', **extra):
    return {
        'news_id': item['news_id'],
        'day': DAY,
        'decision': kind,
        'note': '',
        'at': '2026-11-03T09:00:00',
        'extraction': review_state.extraction_key(item),
        'extraction_id': review_state.extraction_id(item),
        **extra,
    }


def test_extraction_key_holds_every_extracted_field_importance_reads():
    # importance.score reads these fields of the extraction; a change in any of them can change points
    base = {'amount': 3e7, 'currency': 'USD', 'is_revision': True, 'previous_amount': 1e7, 'duration': '5 yıl'}
    reference = score(base, 40.0, None, 0)
    assert reference['score'] == 3  # increase 2e7 USD x 40 = 8e8 TL (1) + foreign currency (1) + long contract (1)
    for field, other in (
        ('amount', 9e7),
        ('currency', 'EUR'),
        ('is_revision', False),
        ('previous_amount', 2.9e7),
        ('duration', '1 yıl'),
    ):
        changed = score({**base, field: other}, 40.0 if field != 'currency' else 41.0, None, 0)
        assert changed != reference, field
        assert field in review_state.EXTRACTION_FIELDS
    assert 'event_type' in review_state.EXTRACTION_FIELDS  # shown on the card as "Tür"
    assert set(review_state.extraction_key(flagged())) == set(review_state.EXTRACTION_FIELDS)


@pytest.mark.parametrize(
    'field, value',
    [
        ('amount', 61_000_000.0),
        ('currency', 'EUR'),
        ('event_type', 'tender'),
        ('is_revision', True),
        ('previous_amount', 1.0),
        ('duration', '5 yıl'),
    ],
)
def test_a_decision_on_other_extracted_values_decides_nothing(field, value):
    reviewed = flagged()
    reviews = {'501': [decision(reviewed)]}
    assert panel.verification_status(reviewed, reviews)[0] == 'confirmed'
    assert panel.financial_level(reviewed, reviews) == 'high'
    rebuilt = {**reviewed, field: value}
    assert panel.decision_for(rebuilt, reviews) is None
    code, label, _ = panel.verification_status(rebuilt, reviews)
    assert code == 'pending' and label == 'Kontrol bekliyor (karar eski çıkarıma ait)'
    assert panel.financial_level(rebuilt, reviews) is None


def test_stale_confirm_counts_as_pending_everywhere_in_the_ui():
    reviewed = flagged()
    rebuilt = flagged(amount=600_000_000.0)  # the day was rebuilt with another amount after the confirm
    reviews = {'501': [decision(reviewed)]}
    other = flagged('502')
    items = [rebuilt, other]

    assert panel.filter_overview_items(items, reviews, {'onem': 'high'}) == []
    assert [i['news_id'] for i in panel.filter_overview_items(items, reviews, {'kontrol': 'pending'})] == ['501', '502']
    assert panel.overview_priority(items, reviews)['news_id'] in ('501', '502')
    assert panel.verification_status(panel.overview_priority([rebuilt], reviews), reviews)[0] == 'pending'
    assert panel.day_counts(items, reviews)['done'] == 0
    assert panel.day_counts([reviewed], reviews)['done'] == 1

    ov = panel.render_overview({DAY: panel.day_counts(items, reviews)}, items, reviews, [], {}, selected_day=DAY)
    assert '<b>0</b><span>Yüksek önem</span>' in ov and '<b>2</b><span>Analist kontrolü bekleyen</span>' in ov
    featured = BeautifulSoup(ov, 'html.parser').select_one('article[aria-labelledby="overview-priority-title"]')
    assert 'status-pending' in featured['class'] and 'İnsan incelemesi gerekli' in featured.text

    day_html = panel.render_day(DAY, [rebuilt], {}, {}, reviews, documents={'501': 'Sentetik kaynak metni.'})
    assert 'kontrol edilen 0' in day_html and 'Kontrol edildi' not in day_html
    assert 'name="decision"' in day_html and 'başka çıkarılan değerlere ait' in day_html
    assert 'kontrol et (karar eski çıkarıma ait)' in panel.look_first_box([rebuilt], reviews)

    # history views keep every record: the old decision is still counted there
    rows = panel.review_rows(reviews, load=lambda d: [rebuilt])
    assert [r['news_id'] for r, *_ in rows] == ['501']
    assert panel.decision_state_label(*rows[0]) == 'eski çıkarıma ait'
    assert panel.reason_stats(reviews) != {}


def test_matching_confirm_and_legacy_records():
    item = flagged()
    assert panel.verification_status(item, {'501': [decision(item)]})[:2] == ('confirmed', 'Analist onayladı')
    assert panel.verification_status(item, {'501': [decision(item, 'reject')]})[0] == 'rejected'
    legacy = {k: v for k, v in decision(item).items() if k != 'extraction_id'}  # A3 log records are readable but do not decide
    assert panel.verification_status(item, {'501': [legacy]})[1] == 'Kontrol bekliyor (karar eski çıkarıma ait)'
    assert panel.verification_status(item, {})[1] == 'Kontrol bekliyor'
    assert panel.financial_level(item, {'501': [legacy]}) is None
    # the stored copy goes through JSON and still matches
    stored = json.loads(json.dumps(decision(item)))
    assert panel.decision_for(item, {'501': [stored]}) is not None


@pytest.mark.parametrize('kind', [None, 'reject', 'stale'])
def test_no_points_or_turnover_ratio_without_a_financial_level(kind):
    item = flagged()
    reviews = {
        None: {},
        'reject': {'501': [decision(item, 'reject')]},
        'stale': {'501': [decision(flagged(amount=1.0))]},
    }[kind]
    card = panel.render_item(item, DAY, reviews)
    box = panel.look_first_box([item], reviews)
    ov = panel.render_overview({DAY: panel.day_counts([item], reviews)}, [item], reviews, [], {}, selected_day=DAY)
    row = BeautifulSoup(ov, 'html.parser').select_one('li.overview-record')
    for text in (card, box, row.decode()):
        assert not re.search(r'\d+ puan', text) and '%75,0' not in text and 'yıllık geliri' not in text
        assert 'skor' not in text and 'Önem puanı:</b> 6' not in text
    assert 'Önem gerekçeleri: hesaplanmadı' in card and 'Neden:' not in card
    assert 'hesaplanmadı · çıkarım onaylanmadı' in row.text and 'Önem puanı:</b> hesaplanmadı' in row.decode()
    assert 'yüksek önem' not in box


def test_confirmed_and_unflagged_rows_keep_their_points_and_ratio():
    item = flagged()
    reviews = {'501': [decision(item)]}
    card = panel.render_item(item, DAY, reviews)
    assert 'Neden:' in card and '%75,0' in card and '(skor 6)' in card
    ov = panel.render_overview({DAY: panel.day_counts([item], reviews)}, [item], reviews, [], {}, selected_day=DAY)
    row = BeautifulSoup(ov, 'html.parser').select_one('li.overview-record')
    assert '%75,0' in row.text and '(+4 puan)' in row.text
    clean = {**item, 'importance': {**item['importance'], 'needs_review': False, 'needs_review_reasons': []}}
    assert 'Neden:' in panel.render_item(clean, DAY, None) and '%75,0' in panel.look_first_box([clean], {})


def test_research_page_needs_a_decision_on_the_saved_extraction(monkeypatch):
    saved = flagged()
    monkeypatch.setattr(morning, 'load_saved', lambda day: [saved])
    hit = {key: saved[key] for key in ('news_id', 'published_at', 'symbol', 'kap_url')}

    def explain(reviews):
        return chat.render_explanations(agent.search_profiles([hit], {}, reviews=reviews))

    confirmed = explain({'501': [decision(saved)]})
    assert 'Analist onayladı' in confirmed and 'Analist doğruladı' not in confirmed
    assert '6 · yüksek (sabah listesi kaydı)' in confirmed and '%75,0' in confirmed
    for reviews in ({'501': [decision(flagged(amount=1.0))]}, {}):
        out = explain(reviews)
        assert 'Kayıtlı karar bulunamadı.' in out and 'Analist onayladı' not in out
        assert 'hesaplanmadı · çıkarım onaylanmadı' in out and '6 · yüksek' not in out and '%75,0' not in out
    rejected = explain({'501': [decision(saved, 'reject')]})
    assert 'Analist çıkarımı hatalı buldu' in rejected and 'hesaplanmadı · çıkarım hatalı bulundu' in rejected
    live_profiles = agent.search_profiles(
        [hit], {}, saved, saved['importance'], reviews={'501': [decision(saved)]},
    )
    assert live_profiles[0]['financial'] is None and live_profiles[0]['review_status'] == 'pending'
    live = chat.render_explanations(live_profiles)
    assert '6 · yüksek' not in live and 'hesaplanmadı' in live and 'Analist onayladı' not in live


@pytest.fixture
def review_session(monkeypatch, tmp_path):
    log = tmp_path / 'review_log.jsonl'
    item = flagged()
    items = [item]
    documents = {'501': 'Sentetik kaynak. 60.000.000 USD tutarında sözleşme.'}
    monkeypatch.setattr(panel, 'LOG_PATH', str(log))
    monkeypatch.setattr(panel, 'available_days', lambda: [DAY])
    monkeypatch.setattr(panel, 'load_day', lambda day: items if day == DAY else None)
    monkeypatch.setattr(morning, 'load_saved', lambda day: items if str(day) == DAY else None)
    monkeypatch.setattr(
        panel, 'disclosure_texts', lambda ids, *args: {nid: documents[nid] for nid in ids if nid in documents},
    )
    monkeypatch.setattr(panel, 'load_sectors', dict)
    monkeypatch.setattr(panel, 'load_symbols', lambda: {'SYN1'})
    monkeypatch.setattr(charts, 'charts_for_items', lambda _: {})
    monkeypatch.setattr(charts, 'chart_for_state', lambda _: '')
    monkeypatch.setattr(chat, 'in_collection_window', lambda _: False)
    monkeypatch.setattr(form, 'in_collection_window', lambda _: False)
    monkeypatch.setattr(chat, 'HISTORY', [])
    monkeypatch.setattr(form, 'LAST', {})
    monkeypatch.setattr(watchlist, 'load', lambda: (['SYN1'], False))
    with TestClient(app_module.app, base_url=LOCAL) as client:
        yield client, items, log, documents


def review_form(client):
    form_html = BeautifulSoup(client.get(f'/day/{DAY}').text, 'html.parser').select_one('form[action="/review"]')
    return {i['name']: i['value'] for i in form_html.select('input[type="hidden"]')}


def submit(client, fields, **extra):
    return client.post('/review', data={**fields, 'decision': 'confirm', **extra}, follow_redirects=False)


def test_review_form_carries_the_context_the_analyst_saw(review_session):
    client, items, log, docs = review_session
    fields = review_form(client)
    assert set(fields) == {'news_id', 'day', 'token'} and re.fullmatch(r'[0-9a-f]{64}', fields['token'])
    snippet = panel.sources_for_items(items, documents=docs)['501']
    _, expected = panel.review_context(items[0], DAY, document=docs['501'], source=snippet)
    assert fields['token'] == expected
    assert submit(client, fields, token='').status_code == 400 and not log.exists()
    response = submit(client, fields)
    assert response.status_code == 303 and response.headers['location'] == f'/day/{DAY}'
    old_log = log.read_bytes()
    stored = json.loads(old_log)
    assert stored['extraction'] == review_state.extraction_key(items[0])
    assert stored['extraction_id'] == review_state.extraction_id(items[0]) and stored['form_token'] == fields['token']
    assert panel.verification_status(items[0], panel.load_reviews())[0] == 'confirmed'

    items[0] = flagged(amount=600_000_000.0)
    response = submit(client, fields, decision='reject')
    assert response.status_code == 409 and 'karar kaydedilmedi' in response.text and log.read_bytes() == old_log
    assert panel.verification_status(items[0], panel.load_reviews())[0] == 'pending'


@pytest.mark.parametrize('field', ['reasons', 'flag', 'snippet', 'spans', 'document'])
def test_changes_to_review_context_conflict(field, review_session, monkeypatch):
    client, items, log, docs = review_session
    fields = review_form(client)
    if field in ('reasons', 'flag'):
        importance = items[0]['importance']
        if field == 'reasons':
            importance['needs_review_reasons'] = ['currency_unclear']
        else:
            importance['needs_review'] = False
    elif field == 'document':
        before = panel.sources_for_items(items, documents=docs)
        docs['501'] += ' Ek açıklama güncellendi.'
        assert panel.sources_for_items(items, documents=docs) == before
    else:
        snippet, spans = panel.sources_for_items(items, documents=docs)['501']
        source = (snippet + ' Değişti.', spans) if field == 'snippet' else (snippet, [(0, 2)])
        monkeypatch.setattr(panel, 'sources_for_items', lambda *args, **kwargs: {'501': source})
    assert submit(client, fields).status_code == 409
    assert not log.exists()


@pytest.mark.parametrize('outage', ['missing_document', 'night_window'])
def test_evidence_outage_fails_closed(outage, review_session, monkeypatch):
    client, _, log, docs = review_session
    fields = review_form(client)
    if outage == 'missing_document':
        docs.clear()
    else:
        monkeypatch.setattr(chat, 'in_collection_window', lambda _: True)
        unexpected_db_read = Mock(side_effect=AssertionError('night window must skip evidence reads'))
        monkeypatch.setattr(panel, 'disclosure_texts', unexpected_db_read)
    assert submit(client, fields).status_code == 503
    assert not log.exists()


def test_distinct_extractions_keep_their_own_latest_decisions(tmp_path):
    log = tmp_path / 'review.jsonl'
    x, y, z = flagged(), flagged(amount=1.0), flagged(amount=2.0)
    for record in (decision(x), decision(y, 'reject'), {**decision(y), 'extraction_id': None}):
        review_state.append_review(log, record)
    reviews = review_state.load_reviews(log)
    assert [review_state.status(i, reviews) for i in (x, y, z)] == ['confirmed', 'rejected', 'pending']
    assert panel.verification_status(z, reviews)[1] == panel.STALE_PENDING_LABEL
    assert panel.stats(log) == {'reviewed': 3, 'confirm': 2, 'reject': 1}
    # the record without identity may repeat x or y, so it is kept in the history but not counted
    assert sum(panel.reason_stats(reviews)['no_reason_stored'].values()) == 2
    assert [state for _, state in review_state.decision_states(reviews)] == ['latest', 'latest', 'legacy_uncounted']
    assert len(panel.review_rows(reviews, load=lambda _: [x])) == 3


def test_parallel_submissions_write_complete_records(review_session):
    client, item, log, _ = review_session
    fields = review_form(client)

    def post(n):
        with TestClient(app_module.app, base_url=LOCAL) as session:
            return submit(session, fields, note=f'paralel {n}', decision='confirm' if n % 2 else 'reject').status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert list(pool.map(post, range(12))) == [303] * 12
    records = [json.loads(line) for line in log.read_bytes().splitlines()]
    assert len(records) == 12 and {r['note'] for r in records} == {f'paralel {n}' for n in range(12)}
    assert {r['extraction_id'] for r in records} == {review_state.extraction_id(item[0])}
    assert {r['form_token'] for r in records} == {fields['token']}
    assert review_state.decision_for(item[0], panel.load_reviews()) == records[-1]


def test_publish_after_check_keeps_new_extraction_pending_until_reviewed(review_session, monkeypatch):
    client, items, log, _ = review_session
    fields = review_form(client)
    x, y = items[0], flagged(amount=1.0)
    write = panel.record_review
    checked, publish, second_started = Event(), Event(), Event()
    save = app_module.save_review

    def pause_record(*args, **kwargs):
        if kwargs['extraction'] is x:
            checked.set()
            assert publish.wait(5)
        return write(*args, **kwargs)

    def signal_submission(day, data):
        if data.get('note') == 'new':
            second_started.set()
        return save(day, data)

    def post(token, note):
        with TestClient(app_module.app, base_url=LOCAL) as session:
            return submit(session, token, note=note).status_code

    monkeypatch.setattr(panel, 'record_review', pause_record)
    monkeypatch.setattr(app_module, 'save_review', signal_submission)
    with ThreadPoolExecutor(max_workers=2) as pool:
        old = pool.submit(post, fields, 'old')
        try:
            assert checked.wait(5)
            items[0] = y
            fresh = pool.submit(post, review_form(client), 'new')
            assert second_started.wait(5)
            assert review_state.status(y, panel.load_reviews()) == 'pending'
        finally:
            publish.set()
        assert old.result(timeout=5) == fresh.result(timeout=5) == 303
    assert [json.loads(line)['note'] for line in log.read_bytes().splitlines()] == ['old', 'new']
    reviews = panel.load_reviews()
    assert review_state.status(y, {'501': reviews['501'][:1]}) == 'pending'
    assert review_state.status(y, reviews) == 'confirmed'
    assert review_state.status(x, reviews) == 'confirmed'


def test_day_jsonl_publication_is_atomic(tmp_path, monkeypatch):
    monkeypatch.setattr(morning.settings, 'data_dir', tmp_path)
    old, new = [[flagged(amount=n)] for n in (6.0, 8.0)]
    for items in (old, new):
        items[0].update(reaction={'status': 'too_early'}, history={'n': 0, 'n_updates': 0, 'last': None})
    morning.save(DAY, old)
    replace = morning.os.replace
    observed = []

    def observe(source, target):
        if str(target).endswith('.jsonl'):
            observed.append(morning.load_saved(DAY))
            with open(source, encoding='utf-8') as staged:
                assert [json.loads(line) for line in staged] == new
        replace(source, target)
        if str(target).endswith('.jsonl'):
            observed.append(morning.load_saved(DAY))

    monkeypatch.setattr(morning.os, 'replace', observe)
    morning.save(DAY, new)
    assert observed == [old, new]


def test_short_append_preserves_previous_json_lines(tmp_path, monkeypatch):
    log = tmp_path / 'review.jsonl'
    review_state.append_review(log, decision(flagged()))
    before = log.read_bytes()
    write = review_state.os.write
    monkeypatch.setattr(review_state.os, 'write', lambda fd, payload: write(fd, payload[:5]))
    with pytest.raises(OSError, match='Incomplete'):
        review_state.append_review(log, decision(flagged(), 'reject'))
    assert log.read_bytes() == before


# Each callable is exercised over the same input and the same visibility matrix.
SURFACES = (
    'day_card', 'look_first', 'featured', 'result', 'archive', 'revenue', 'kpi', 'filter',
    'watchlist', 'research_list', 'saved_profile', 'assistant_morning', 'live_profile', 'live_brief',
)


@pytest.mark.parametrize('surface', SURFACES)
@pytest.mark.parametrize('kind', ['pending', 'rejected', 'rejected_unflagged', 'stale', 'confirmed', 'clean'])
def test_financial_visibility_across_surfaces(surface, kind, review_session, monkeypatch):
    client, items, log, _ = review_session
    item = items[0]
    if kind in ('rejected_unflagged', 'clean'):
        item['importance'].update(needs_review=False, needs_review_reasons=[])
    if kind in ('rejected', 'rejected_unflagged', 'confirmed', 'stale'):
        chosen = flagged(amount=1.0) if kind == 'stale' else item
        review_state.append_review(log, decision(chosen, 'reject' if kind.startswith('reject') else 'confirm'))
    reviews = panel.load_reviews()
    hit = {key: item[key] for key in ('news_id', 'published_at', 'symbol', 'kap_url')}
    day_stats = {DAY: panel.day_counts(items, reviews)}
    overview = lambda: BeautifulSoup(client.get('/genel').text, 'html.parser')
    is_live = surface in ('live_profile', 'live_brief')
    # live extractions inherit a matching human reject, never a confirm
    eligible = kind in ('clean', 'confirmed') if not is_live else kind == 'clean'

    if surface == 'archive':
        cells = BeautifulSoup(client.get('/days').text, 'html.parser').select('tbody td')
        assert cells[2].text == ('1' if eligible else '0')
        return
    if surface == 'kpi':
        result = next(k for k in overview().select('.kpi') if k.span.text == 'Yüksek önem')
        assert result.b.text == ('1' if eligible else '0')
        return
    if surface == 'filter':
        assert panel.filter_overview_items(items, reviews, {'onem': 'high'}) == (items if eligible else [])
        assert day_stats[DAY]['done'] == int(kind in ('confirmed', 'rejected'))
        return
    if surface == 'assistant_morning':
        db = Mock()
        db.execute.return_value.fetchall.return_value = [(1,)]
        monkeypatch.setattr(agent.duckdb, 'connect', lambda *args, **kwargs: db)
        body = agent.tool_morning({'day': DAY, 'explain': True, 'review_log': str(log)})['answer']
    elif surface == 'live_profile':
        body = chat.render_explanations(agent.search_profiles([hit], {}, item, item['importance'], reviews=reviews))
    elif surface == 'live_brief':
        brief = {'latest': {'hit': hit, 'data': item, 'importance': item['importance']}}
        body = agent.step_compose({'symbol': item['symbol'], 'brief': brief, 'review_aware': True, 'review_log': str(log)})[
            'answer'
        ]
    elif surface == 'saved_profile':
        body = chat.render_explanations(agent.search_profiles([hit], {}, reviews=reviews))
    elif surface == 'watchlist':
        body = overview().find('h2', string='Takip ettiklerin').parent.get_text(' ', strip=True)
    else:
        renderers = {
            'day_card': lambda: panel.render_item(item, DAY, reviews),
            'look_first': lambda: panel.look_first_box(items, reviews),
            'featured': lambda: panel._render_featured_card(item, DAY, reviews),
            'result': lambda: panel._render_result_item(item, DAY, reviews, {}),
            'revenue': lambda: panel.revenue_bars_html(items, reviews),
            'research_list': lambda: chat.render_company_research('SYN1', '', items, reviews),
        }
        body = renderers[surface]()

    known_reasons = [morning.reason_text(reason) for reason in item['importance']['reasons']]
    if eligible:
        assert ('Yüksek önem' in body if surface in ('watchlist', 'research_list') else '%75,0' in body)
    else:
        assert not re.search(r'(?i)\byüksek\b|\bskor\b|\d+ puan|%75,0', body)
        assert all(reason.casefold() not in body.casefold() for reason in known_reasons)


@pytest.mark.parametrize('renderer', [
    panel.render_item, panel.look_first_box, panel._render_featured_card, panel._render_result_item,
    panel.render_index, panel.day_counts, panel.revenue_bars_html, panel.render_overview, panel.overview_order,
    panel.filter_overview_items, chat.render_explanations, chat.render_company_research, form.render_body,
    agent.render_assistant_morning, agent.search_profiles,
])
def test_renderers_do_not_read_raw_importance(renderer):
    tree = ast.parse(inspect.getsource(renderer))
    assert not any(isinstance(node, ast.Constant) and node.value == 'importance' and (
        isinstance(parent, ast.Subscript) and parent.slice is node
        or isinstance(parent, ast.Call) and isinstance(parent.func, ast.Attribute) and parent.func.attr == 'get'
    ) for parent in ast.walk(tree) for node in ast.iter_child_nodes(parent))


@pytest.mark.parametrize('kind', ['rebuild', 'reject', 'removed', 'different_record', 'profile_race'])
@pytest.mark.parametrize('page', ['chat', 'form'])
def test_answer_history_rechecks_generation_snapshot(page, kind, review_session, monkeypatch):
    client, items, log, _ = review_session
    item = items[0]
    fields = review_form(client)
    assert submit(client, fields).status_code == 303
    hit = {key: item[key] for key in ('news_id', 'published_at', 'symbol', 'kap_url')}

    def answer(_):
        profiles = agent.search_profiles([hit], {}, reviews=panel.load_reviews())
        if kind == 'profile_race':
            items[0] = flagged(amount=1.0)
            review_state.append_review(log, decision(items[0]))
        return {'answer': 'Önem: yüksek (skor 6) · %75,0', 'explanations': profiles}

    if page == 'chat':
        monkeypatch.setattr(chat, 'default_runner', answer)
        post, url, payload = '/chat', '/', {'q': 'Sentetik soru'}
    else:
        monkeypatch.setattr(form, 'default_runner', answer)
        monkeypatch.setattr(agent, 'load_context', lambda: {'symbols': set()})
        post, url, payload = '/form', '/form?type=search', {'type': 'search', 'text': 'Sentetik soru'}

    assert client.post(post, data=payload, follow_redirects=False).status_code == 303
    if kind != 'profile_race':
        assert '(skor 6)' in client.get(url).text
    if kind == 'rebuild':
        items[0] = flagged(amount=1.0)
    elif kind == 'reject':
        assert submit(client, fields, decision='reject').status_code == 303
    elif kind == 'removed':
        items.clear()
    elif kind == 'different_record':
        review_state.append_review(log, decision(flagged(amount=1.0)))
    html = client.get(url).text
    if kind == 'different_record':
        assert chat.STALE_ANSWER not in html and '(skor 6)' in html
    else:
        assert chat.STALE_ANSWER in html and 'Yeniden sor' in html and f'/day/{DAY}#s501' in html
        assert '(skor 6)' not in html and '%75,0' not in html and 'Finansal önem puanı' not in html


def test_token_binds_identity_day_and_current_flag():
    item = flagged()
    evidence = {'source': ('Sentetik 60', [(9, 11)]), 'instruction': False, 'document': 'Sentetik 60'}
    token = review_state.form_token(item, DAY, evidence)
    assert token != review_state.form_token({**item, 'news_id': '502'}, DAY, evidence)
    assert token != review_state.form_token(item, '2026-11-03', evidence)
    clean = {**item, 'importance': {**item['importance'], 'needs_review': False}}
    assert token != review_state.form_token(clean, DAY, evidence)
    assert token != review_state.form_token(item, DAY, {**evidence, 'instruction': True})


def test_log_locks_and_syncs_the_complete_append(tmp_path, monkeypatch):
    log = tmp_path / 'review.jsonl'
    events = []
    open_fd, flock, write, sync = review_state.os.open, review_state.fcntl.flock, review_state.os.write, review_state.os.fsync

    def opened(path, flags, mode=0o777, **kwargs):
        if path == log:
            events.append(('append', flags))
        return open_fd(path, flags, mode, **kwargs)

    def locked(fd, operation):
        events.append(('lock', operation))
        return flock(fd, operation)

    def written(fd, payload):
        events.append(('write', json.loads(payload)))
        return write(fd, payload)

    def synced(fd):
        events.append(('sync', fd))
        return sync(fd)

    monkeypatch.setattr(review_state.os, 'open', opened)
    monkeypatch.setattr(review_state.fcntl, 'flock', locked)
    monkeypatch.setattr(review_state.os, 'write', written)
    monkeypatch.setattr(review_state.os, 'fsync', synced)
    record = decision(flagged())
    with review_state.review_lock(log):
        review_state.append_review(log, record)
    assert review_state.load_reviews(log) == {'501': [record]}
    assert [name for name, _ in events] == ['lock', 'append', 'lock', 'write', 'sync', 'lock']
    assert events[0][1] == events[2][1] == review_state.fcntl.LOCK_EX
    assert events[-1][1] == review_state.fcntl.LOCK_SH
    assert events[1][1] & review_state.os.O_APPEND
    assert events[3][1] == record


def test_legacy_mcp_morning_keeps_its_review_marker_and_original_text(review_session, monkeypatch):
    _, items, _, _ = review_session
    items[0].update(reaction={'status': 'too_early'}, history={'n': 0, 'n_updates': 0, 'last': None})
    db = Mock()
    db.execute.return_value.fetchall.return_value = [(1,)]
    monkeypatch.setattr(agent.duckdb, 'connect', lambda *args, **kwargs: db)
    monkeypatch.setattr(agent, 'answer_reviews', Mock(side_effect=AssertionError('MCP must not read the review log')))
    body = agent.tool_morning({'day': DAY})
    assert body == morning.render(DAY, items)
    assert '(skor 6)' in body and '%75,0' in body and 'KONTROL ET' in body


@pytest.mark.parametrize('changed', ['live', 'saved'])
def test_live_history_tracks_cached_extraction_and_saved_counterpart(changed, review_session, monkeypatch):
    _, items, _, _ = review_session
    item = items[0]
    hit = {key: item[key] for key in ('news_id', 'published_at', 'symbol', 'kap_url')}
    live = {key: value for key, value in item.items() if key != 'importance'}
    live['needs_review'] = False
    agent.clear_card_cache()
    monkeypatch.setattr(agent, 'source_fingerprints', lambda nids: {nid: 'fp-1' for nid in nids})
    agent.set_cached_card('501', 'fp-1', live)
    try:
        view = {**item['importance'], 'needs_review': False}
        profiles = agent.search_profiles([hit], {}, live, view, reviews={})
        context = chat.answer_context({'explanations': profiles})
        assert chat.answer_is_current(context)
        if changed == 'live':
            agent.set_cached_card('501', 'fp-1', {**live, 'amount': 1.0})
        else:
            items[0] = flagged(amount=1.0)
        assert not chat.answer_is_current(context)
    finally:
        agent.clear_card_cache()


# A4.1: live paths inherit a matching human reject (never a confirm), history tracks shown importance,
# and the decision form needs a readable source document.


def hit_of(item):
    return {key: item[key] for key in ('news_id', 'published_at', 'symbol', 'kap_url')}


def unflag(item):
    item['importance'].update(needs_review=False, needs_review_reasons=[])
    return item


def live_outputs(item, log, monkeypatch):
    """The panel's live research profile, the review-aware company brief and the one-read morning list."""
    reviews = panel.load_reviews()
    profile = agent.search_profiles([hit_of(item)], {}, item, item['importance'], reviews=reviews)[0]
    brief = {'latest': {'hit': hit_of(item), 'data': item, 'importance': item['importance']}}
    text = agent.step_compose({'symbol': item['symbol'], 'brief': brief, 'review_aware': True, 'review_log': str(log)})
    db = Mock()
    db.execute.return_value.fetchall.return_value = [(2,)]  # saved list incomplete: the answer re-reads the day
    monkeypatch.setattr(agent.duckdb, 'connect', lambda *args, **kwargs: db)
    monkeypatch.setattr(morning, 'extract_day', lambda day: [item])
    monkeypatch.setattr(morning, 'enrich', lambda rows: rows)
    day = agent.tool_morning({'day': DAY, 'review_aware': True, 'review_log': str(log)})
    assert 'tek okumayla' in day['answer']
    return profile, text['answer'], day


@pytest.mark.parametrize('kind', ['reject', 'reject_on_other_extraction', 'reject_then_confirm', 'confirm'])
def test_live_paths_inherit_only_a_matching_reject(kind, review_session, monkeypatch):
    _, items, log, _ = review_session
    item = unflag(items[0])
    target = flagged(amount=1.0) if kind == 'reject_on_other_extraction' else item
    review_state.append_review(log, decision(target, 'confirm' if kind == 'confirm' else 'reject'))
    if kind == 'reject_then_confirm':
        review_state.append_review(log, decision(item, 'confirm'))
    hidden = kind == 'reject'
    profile, brief, day = live_outputs(item, log, monkeypatch)
    assert profile['review_status'] == ('rejected' if hidden else 'clean')
    assert (profile['financial'] is None) == hidden
    assert profile['snapshot']['version'][1] == profile['review_status']
    for body in (chat.render_explanations([profile]), brief, day['answer']):
        assert bool(re.search(r'\(skor 6\)|%75,0', body)) != hidden, body
    assert day['review_snapshot']['501']['version'][1] == ('rejected' if hidden else 'clean')


def test_live_paths_never_inherit_a_confirm(review_session, monkeypatch):
    _, items, log, _ = review_session
    item = items[0]  # flagged by the live checks
    review_state.append_review(log, decision(item))
    saved = agent.search_profiles([hit_of(item)], {}, reviews=panel.load_reviews())[0]
    assert saved['review_status'] == 'confirmed' and saved['financial'] is not None
    profile, brief, day = live_outputs(item, log, monkeypatch)
    assert profile['review_status'] == 'pending' and profile['financial'] is None
    for body in (chat.render_explanations([profile]), brief, day['answer']):
        assert not re.search(r'\(skor 6\)|%75,0', body), body


def test_mcp_company_brief_keeps_the_pre_review_text(review_session, monkeypatch):
    _, items, log, _ = review_session
    item = unflag(items[0])
    review_state.append_review(log, decision(item, 'reject'))
    monkeypatch.setattr(agent, 'answer_reviews', Mock(side_effect=AssertionError('MCP must not read the review log')))
    brief = {'latest': {'hit': hit_of(item), 'data': item, 'importance': item['importance']}}
    assert '(skor 6)' in agent.step_compose({'symbol': item['symbol'], 'brief': brief})['answer']


@pytest.mark.parametrize('change', ['reject_added', 'reject_replaced_by_confirm'])
def test_live_history_rechecks_the_inherited_reject(change, review_session):
    _, items, log, _ = review_session
    item = unflag(items[0])
    items.clear()  # no saved counterpart: only the inherited decision can change
    if change == 'reject_replaced_by_confirm':
        review_state.append_review(log, decision(item, 'reject'))
    profiles = agent.search_profiles([hit_of(item)], {}, item, item['importance'], reviews=panel.load_reviews())
    context = chat.answer_context({'explanations': profiles})
    assert chat.answer_is_current(context)
    review_state.append_review(log, decision(flagged(amount=1.0), 'reject'))  # another extraction changes nothing
    assert chat.answer_is_current(context)
    review_state.append_review(log, decision(item, 'reject' if change == 'reject_added' else 'confirm'))
    assert not chat.answer_is_current(context)


@pytest.mark.parametrize('change', ['score', 'level', 'ratio', 'reason', 'none', 'pending_score'])
def test_saved_history_tracks_the_shown_importance(change, review_session):
    _, items, _, _ = review_session
    item = items[0] if change == 'pending_score' else unflag(items[0])
    profiles = agent.search_profiles([hit_of(item)], {}, reviews=panel.load_reviews())
    context = chat.answer_context({'explanations': profiles})
    assert chat.answer_is_current(context)
    rebuilt = json.loads(json.dumps(item))  # same extraction and review status after a rebuild
    importance = rebuilt['importance']
    if change in ('score', 'pending_score'):
        importance['score'] = 5
    elif change == 'level':
        importance['level'] = 'medium'
    elif change == 'ratio':
        importance['reasons'][0]['ratio'] = 0.5
    elif change == 'reason':
        importance['reasons'].pop()
    items[0] = rebuilt
    assert review_state.version(rebuilt, {})[:2] == review_state.version(item, {})[:2]
    # a change in what the answer showed invalidates it; nothing financial is shown while pending
    assert chat.answer_is_current(context) == (change in ('none', 'pending_score'))


@pytest.mark.parametrize('document', [None, '', '  \n', 'Sentetik kaynak. 60.000.000 USD tutarında sözleşme.'])
def test_review_form_needs_a_readable_source_document(document):
    html = panel.render_item(flagged(), DAY, {}, document=document)
    readable = bool(document and document.strip())
    assert 'KONTROL ET:' in html
    assert ('action="/review"' in html) == readable and ('name="token"' in html) == readable
    assert (panel.NO_SOURCE_REVIEW in html) != readable


def test_day_page_without_source_shows_no_form_and_post_stays_closed(review_session):
    client, _, log, documents = review_session
    fields = review_form(client)
    documents.clear()
    page_html = client.get(f'/day/{DAY}').text
    assert 'action="/review"' not in page_html and panel.NO_SOURCE_REVIEW in page_html
    assert submit(client, fields).status_code == 503 and not log.exists()



def test_history_keeps_every_record_and_counts_each_extraction_once():
    x, y = flagged(), flagged(amount=1.0)
    why = {'reasons': ['amount_vs_matriks']}
    legacy = {'news_id': '501', 'day': DAY, 'decision': 'reject', 'note': '', 'at': '2026-11-01T09:00:00'}
    first = decision(x, 'reject', at='2026-11-02T09:00:00', **why)
    again = decision(x, 'confirm', at='2026-11-03T09:00:00', **why)
    other = decision(y, 'reject', at='2026-11-04T09:00:00', **why)
    unmatched = decision(flagged(nid='503'), 'reject', at='2026-11-05T09:00:00', **why)
    reviews = {'501': [legacy, first, again, other], '502': [{**legacy, 'news_id': '502'}], '503': [unmatched]}
    states = [state for _, state in review_state.decision_states(reviews)]
    assert states == ['legacy_uncounted', 'superseded', 'latest', 'latest', 'legacy', 'latest']
    assert review_state.status(x, reviews) == 'confirmed' and review_state.status(y, reviews) == 'rejected'

    rs = panel.reason_stats(reviews)
    assert rs == {'amount_vs_matriks': {'confirm': 1, 'reject': 2}, 'no_reason_stored': {'confirm': 0, 'reject': 1}}

    rows = panel.review_rows(reviews, load=lambda _: [x])
    assert len(rows) == 6  # the history keeps every record
    labels = {(r['news_id'], r['at']): panel.decision_state_label(r, item, state) for r, item, state in rows}
    assert labels == {
        ('501', '2026-11-01T09:00:00'): 'eski biçim · sayılmaz',
        ('501', '2026-11-02T09:00:00'): 'sonraki kararla değişti',
        ('501', '2026-11-03T09:00:00'): 'geçerli',
        ('501', '2026-11-04T09:00:00'): 'eski çıkarıma ait',  # y's decision; the saved list now holds x
        ('502', '2026-11-01T09:00:00'): 'eski biçim (çıkarıma bağlı değil)',
        ('503', '2026-11-05T09:00:00'): 'son karar · güncel çıkarım bulunamadı',  # never 'geçerli' without a match
    }
    html_out = panel.render_reviews(rows, rs)
    assert '4 karar: 3 kararda çıkarım hatalıydı' in html_out and 'günlükte 6 kayıt var' in html_out
    assert '<th>Durum</th>' in html_out


def test_unidentified_record_after_identified_ones_is_not_counted_again():
    x, y = flagged(), flagged(amount=1.0)
    records = [decision(x), decision(y, 'reject'), {**decision(y), 'extraction_id': None, 'extraction': None}]
    states = [state for _, state in review_state.decision_states({'501': records})]
    assert states == ['latest', 'latest', 'legacy_uncounted']


def test_history_reason_comes_from_the_record_not_todays_list():
    item = flagged()  # today's list flags amount_vs_matriks
    legacy = {'news_id': '501', 'day': DAY, 'decision': 'reject', 'note': '', 'at': '2026-11-01T09:00:00'}
    rows = panel.review_rows({'501': [legacy]}, load=lambda _: [item])
    assert panel.reason_stats({'501': [legacy]}) == {'no_reason_stored': {'confirm': 0, 'reject': 1}}
    assert 'gerekçe kaydedilmemiş' in panel.render_reviews(rows, {})


def test_equal_timestamps_keep_the_newest_record_on_top():
    x = flagged()
    older, newer = decision(x, 'reject'), decision(x, 'confirm')  # same 'at'
    rows = panel.review_rows({'501': [older, newer]}, load=lambda _: [x])
    assert [(r['decision'], panel.decision_state_label(r, i, s)) for r, i, s in rows] == [
        ('confirm', 'geçerli'),
        ('reject', 'sonraki kararla değişti'),
    ]


def test_empty_amount_is_shown_as_the_systems_reading():
    pending = {**flagged(), 'amount': None}
    head, full, note = panel._amount_display(pending, 'pending')
    assert head == 'Tutar çıkarılamadı' and 'KAP metnini kontrol edin' in full and note == 'Kontrol bekleyen çıkarım'
    assert panel._amount_display(pending, 'rejected')[2] == 'Çıkarım hatalı olarak işaretlendi'
    confirmed = panel._amount_display(pending, 'confirmed')  # the reading stays visible; no new call to check
    assert confirmed[0] == 'Tutar çıkarılamadı' and 'kontrol' not in (confirmed[1] + confirmed[2]).lower()
    clean_importance = {**pending['importance'], 'needs_review': False, 'needs_review_reasons': []}
    clean = {**pending, 'importance': clean_importance}
    assert panel._amount_display(clean, 'clean') == ('Tutar bulunamadı', 'Otomatik okumada metinde tutar bulunmadı', '')
    html_out = panel.render_item(pending, DAY, {})
    assert 'Tutar çıkarılamadı' in html_out and 'Tutar açıklanmadı' not in html_out
    assert 'tutar belirtilmedi' not in html_out


def test_cached_live_card_keeps_hitl_reject_and_form_409_contract(review_session, monkeypatch):
    client, _, log, documents = review_session
    # 1. Decision form still returns 409 when the live source text changes before POST
    fields = review_form(client)
    documents['501'] = 'Değişmiş sentetik kaynak. 60.000.000 USD tutarında sözleşme.'
    assert submit(client, fields).status_code == 409

    # 2. Cached live card still inherits matching reject (never confirm)
    pending_live = flagged()
    agent.clear_card_cache()
    monkeypatch.setattr(agent, 'source_fingerprints', lambda nids: {nid: 'fp-hitl' for nid in nids})
    agent.set_cached_card('501', 'fp-hitl', pending_live)
    try:
        review_state.append_review(log, decision(pending_live, 'confirm'))
        p_confirm = agent.search_profiles(
            [hit_of(pending_live)], {}, pending_live, pending_live['importance'], reviews=panel.load_reviews()
        )[0]
        assert p_confirm['snapshot']['cached'] and p_confirm['snapshot']['source_fp'] == 'fp-hitl'
        assert p_confirm['review_status'] == 'pending' and p_confirm['financial'] is None

        clean_live = {**pending_live, 'needs_review': False, 'importance': {**pending_live['importance'], 'needs_review': False}}
        agent.set_cached_card('501', 'fp-hitl', clean_live)
        review_state.append_review(log, decision(clean_live, 'reject'))
        p_reject = agent.search_profiles(
            [hit_of(clean_live)], {}, clean_live, clean_live['importance'], reviews=panel.load_reviews()
        )[0]
        assert p_reject['snapshot']['cached'] and p_reject['snapshot']['source_fp'] == 'fp-hitl'
        assert p_reject['review_status'] == 'rejected' and p_reject['financial'] is None
    finally:
        agent.clear_card_cache()
