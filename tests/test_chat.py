"""kap_triage/web/chat.py: the checks of the v1 self-test in chat.py, on made-up data (no network, no real data)."""

from datetime import datetime
from kap_triage.web.chat import EXAMPLES, MAX_HISTORY, ask, linkify, render_answer, render_body


def test_chat():
    s = linkify('1. 2026-09-17 | AAA | https://www.kap.org.tr/tr/Bildirim/123.')
    assert '<a href="https://www.kap.org.tr/tr/Bildirim/123"' in s and s.endswith('KAP bildirimi</a>.')
    s = linkify('bak: javascript:alert(1) http://evil.example/x <b>')
    assert '<a' not in s and '&lt;b&gt;' in s and 'http://evil.example/x' in s
    a = render_answer('# Başlık\n\n- satır <i>\n')
    assert a == '<div class="ah">Başlık</div><div>- satır &lt;i&gt;</div>'
    h = []
    r = ask(
        'soru?', runner=lambda q: {'answer': '# ok', 'intent': 'morning'}, now=datetime(2026, 11, 10, 12), history=h
    )
    assert r['intent'] == 'morning' and r['a'] == '# ok' and not r['error'] and len(h) == 1

    def boom(q):
        raise ConnectionError('x')

    r = ask('soru?', runner=boom, now=datetime(2026, 11, 10, 12), history=h)
    assert r['error'] and 'ConnectionError' in r['a'] and len(h) == 2
    called = []
    r = ask('soru?', runner=lambda q: called.append(q), now=datetime(2026, 11, 10, 23, 45), history=h)
    assert r['error'] and not called and '23:40' in r['a']
    for i in range(MAX_HISTORY + 5):
        ask(f'q{i}', runner=lambda q: {'answer': 'x', 'intent': 'unknown'}, now=datetime(2026, 11, 10, 12), history=h)
    assert len(h) == MAX_HISTORY and h[-1]['q'] == f'q{MAX_HISTORY + 4}'
    body = render_body(
        [{'q': '<script>x</script>', 'a': 'cevap', 'at': '12:00', 'seconds': 1.25, 'intent': 'search', 'error': False}]
    )
    assert '<script>' not in body and '&lt;script&gt;' in body and 'id="son"' in body and '· konu araması' in body
    assert 'Sohbeti temizle' in body and 'Örnek sorular' not in body
    empty = render_body([])
    assert 'Örnek sorular' in empty and empty.count('action="/chat"') == 1 + len(EXAMPLES)
    assert 'kart olarak' in empty and 'Fonet' in empty
    h = render_answer('## 1. Son bildirim\n# Başlık\nsatır')
    assert '##' not in h and '<div class="ah">1. Son bildirim</div>' in h and '<div class="ah">Başlık</div>' in h


def test_answer_is_current_fingerprint_and_batching(monkeypatch):
    import duckdb

    from kap_triage import review_state
    from kap_triage.assistant import agent
    from kap_triage.web import chat, panel

    card = {
        'news_id': '701',
        'subject': 'radar',
        'event_type': 'contract',
        'amount': 1_500_000.0,
        'currency': 'USD',
        'duration': '12 ay',
        'needs_review': False,
        'needs_review_reasons': [],
    }
    fp1 = 'fp-one'
    fp2 = 'fp-two'
    agent.clear_card_cache()
    try:
        agent.set_cached_card('701', fp1, card)
        agent.set_cached_card('702', fp2, {**card, 'news_id': '702'})
        snap1 = review_state.snapshot_entry(card, '2026-09-17', {}, source='live', cached=True)
        snap1['source_fp'] = fp1
        snap2 = review_state.snapshot_entry({**card, 'news_id': '702'}, '2026-09-17', {}, source='live', cached=True)
        snap2['source_fp'] = fp2
        record = {'review_snapshot': {'701': snap1, '702': snap2}}

        batch_calls = []
        monkeypatch.setattr(panel, 'load_reviews', lambda: {})

        def fake_fps(nids):
            batch_calls.append(list(nids))
            return {'701': fp1, '702': fp2}

        monkeypatch.setattr(agent, 'source_fingerprints', fake_fps)
        assert chat.answer_is_current(record, saved={}, reviews={})
        assert batch_calls == [['701', '702']]  # one batched call per answer_is_current

        # Missing/empty source_fp fails closed
        no_fp = {'review_snapshot': {'701': {k: v for k, v in snap1.items() if k != 'source_fp'}}}
        assert not chat.answer_is_current(no_fp, saved={}, reviews={})
        assert not chat.answer_is_current(
            {'review_snapshot': {'701': {**snap1, 'source_fp': ''}}}, saved={}, reviews={}
        )

        # Missing row returns False
        monkeypatch.setattr(agent, 'source_fingerprints', lambda nids: {'701': fp1, '702': None})
        assert not chat.answer_is_current(record, saved={}, reviews={})

        # duckdb.Error returns False cleanly
        monkeypatch.setattr(
            agent,
            'source_fingerprints',
            lambda nids: (_ for _ in ()).throw(duckdb.IOException('locked')),
        )
        assert not chat.answer_is_current(record, saved={}, reviews={})

        # Uncached live entries (cached=False) WITH source_fp run batched current-source check (c)
        evicted_snap = review_state.snapshot_entry(card, '2026-09-17', {}, source='live', cached=False)
        evicted_only = {'review_snapshot': {'704': {**evicted_snap, 'source_fp': 'fp-four'}}}
        batch_calls.clear()

        def mixed_fps(nids):
            batch_calls.append(list(nids))
            return {'701': fp1, '704': 'fp-four'}

        monkeypatch.setattr(agent, 'source_fingerprints', mixed_fps)
        assert chat.answer_is_current(evicted_only, saved={}, reviews={})
        assert chat.answer_is_current(
            {'review_snapshot': {'701': snap1, '704': {**evicted_snap, 'source_fp': 'fp-four'}}},
            saved={},
            reviews={},
        )
        assert batch_calls == [['704'], ['701', '704']]

        # Evicted / cached=False entry with source_fp invalidates on mismatch, missing row, empty fp, or duckdb.Error
        monkeypatch.setattr(agent, 'source_fingerprints', lambda nids: {'704': 'fp-changed'})
        assert not chat.answer_is_current(evicted_only, saved={}, reviews={})
        monkeypatch.setattr(agent, 'source_fingerprints', lambda nids: {'704': None})
        assert not chat.answer_is_current(evicted_only, saved={}, reviews={})
        assert not chat.answer_is_current(
            {'review_snapshot': {'704': {**evicted_snap, 'source_fp': ''}}}, saved={}, reviews={}
        )
        monkeypatch.setattr(
            agent,
            'source_fingerprints',
            lambda nids: (_ for _ in ()).throw(duckdb.IOException('locked')),
        )
        assert not chat.answer_is_current(evicted_only, saved={}, reviews={})

        # Uncached live entries without source_fp (injected test extractors) stay unaffected with 0 DB calls
        monkeypatch.setattr(
            agent,
            'source_fingerprints',
            lambda nids: (_ for _ in ()).throw(AssertionError('must not check DB for cached=False')),
        )
        uncached_snap = review_state.snapshot_entry(card, '2026-09-17', {}, source='live', cached=False)
        assert chat.answer_is_current({'review_snapshot': {'701': uncached_snap}}, saved={}, reviews={})
    finally:
        agent.clear_card_cache()
