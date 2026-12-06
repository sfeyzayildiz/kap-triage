"""kap_triage/web/mcp_server.py: the checks of the v1 self-test in mcp_server.py, on made-up data (no network, no real data)."""

from datetime import date, datetime
from kap_triage.web.mcp_server import build_state, run_tool


def test_mcp_server():
    ctx = {
        'symbols': {'ASELS', 'SARAE'},
        'last_disclosure': date(2026, 11, 12),
        'last_bar': date(2026, 11, 10),
        'today': date(2026, 11, 14),
    }
    s, e = build_state('company_history', {'symbol': 'asels', 'period': 'son 3 ay'}, ctx)
    assert (
        e is None
        and s['intent'] == 'company'
        and s['symbol'] == 'ASELS'
        and s['period'] == ['2026-08-14', '2026-11-12']
    )
    assert build_state('company_history', {'symbol': 'XXXX'}, ctx)[1].startswith('XXXX')
    assert build_state('company_history', {'symbol': 'ASELS', 'period': 'önceki hafta'}, ctx)[1].startswith(
        'Dönem okunamadı'
    )
    s, _ = build_state('morning_list', {'day': ''}, ctx)
    assert s['intent'] == 'morning' and s['day'] == '2026-11-12' and s['note'] is None
    s, _ = build_state('morning_list', {'day': '2026-12-01'}, ctx)
    assert s['day'] == '2026-11-12' and 'henüz toplanmadı' in s['note']
    s, _ = build_state('why_moved', {'symbol': 'SARAE', 'day': '2026-09-18'}, ctx)
    assert s['day'] == '2026-09-18' and s['note'] is None
    assert build_state('why_moved', {'symbol': 'SARAE', 'day': '18.09.2026'}, ctx)[1].startswith('Tarih')
    assert build_state('search_disclosures', {'query': ' '}, ctx)[1].startswith('Arama')
    assert build_state('company_brief', {}, ctx)[1].startswith('Bu araç')
    assert build_state('nope', {}, ctx)[1] == 'unknown tool nope'
    got = []
    daytime = datetime(2026, 11, 14, 12, 0)
    out = run_tool(
        'search_disclosures', {'query': 'Irak'}, ctx, runner=lambda st: got.append(st) or {'answer': 'ok'}, now=daytime
    )
    assert out == 'ok' and got[0]['intent'] == 'search' and got[0]['query'] == 'Irak'
    assert (
        run_tool('search_disclosures', {'query': 'Irak'}, ctx, runner=lambda st: 1 / 0, now=daytime)
        == 'Araç hatası: ZeroDivisionError'
    )


def test_mcp_night_window_blocks_before_loading_context_and_handles_empty_archive(tmp_path, monkeypatch):
    import kap_triage.assistant.agent as agent
    import kap_triage.web.chat as chat
    import kap_triage.web.panel as panel
    from kap_triage.settings import settings

    monkeypatch.setattr(settings, 'data_dir', tmp_path)
    monkeypatch.setattr(chat, 'WINDOW_GUARD', True)
    ctx_calls = []

    def fail_load_context():
        ctx_calls.append(1)
        raise AssertionError('load_context must not be called during the night window')

    monkeypatch.setattr(agent, 'load_context', fail_load_context)
    for minute in (40, 45, 50):
        res = run_tool(
            'morning_list',
            {},
            runner=lambda st: (_ for _ in ()).throw(AssertionError('runner called')),
            now=datetime(2026, 11, 20, 23, minute),
        )
        assert res == panel.WINDOW_MSG
    assert not ctx_calls

    # Outside the night window: loads context and runs normally
    ctx = {
        'symbols': {'ASELS'},
        'last_disclosure': date(2026, 11, 12),
        'last_bar': date(2026, 11, 10),
        'today': date(2026, 11, 14),
    }
    monkeypatch.setattr(agent, 'load_context', lambda: ctx_calls.append('ok') or ctx)
    assert (
        run_tool('morning_list', {}, runner=lambda st: {'answer': st['day']}, now=datetime(2026, 11, 20, 23, 51))
        == '2026-11-12'
    )
    assert ctx_calls == ['ok']

    # Invalid calendar date & empty archive None dates
    assert build_state('morning_list', {'day': '2026-02-30'}, ctx)[1] == 'Tarih geçersiz.'
    assert build_state('morning_list', {'day': '2026-11-12\nextra'}, ctx)[1] == 'Tarih YYYY-AA-GG biçiminde olmalı.'
    empty_ctx = {'symbols': {'ASELS'}, 'last_disclosure': None, 'last_bar': None, 'today': date(2026, 11, 14)}
    assert build_state('morning_list', {'day': ''}, empty_ctx)[1] == 'Veritabanında henüz bildirim kaydı yok.'
    s, err = build_state('morning_list', {'day': '2026-11-12'}, empty_ctx)
    assert err is None and s['day'] == '2026-11-12' and 'henüz toplanmış' in s['note']
    assert build_state('why_moved', {'symbol': 'ASELS', 'day': ''}, empty_ctx)[1] == 'Veritabanında henüz fiyat verisi yok.'
    assert (
        build_state('why_moved', {'symbol': 'ASELS', 'day': '2026-11-10'}, empty_ctx)[1]
        == 'Veritabanında henüz fiyat verisi yok.'
    )

    # MCP must NOT redirect an explicitly requested verified empty day (> last_disclosure) to an older day
    (tmp_path / 'morning_2026-11-13.jsonl').write_text('', encoding='utf-8')
    s_saved, err_saved = build_state('morning_list', {'day': '2026-11-13'}, ctx)
    assert err_saved is None and s_saved['day'] == '2026-11-13' and s_saved['note'] is None
    s_empty_db, err_empty_db = build_state('morning_list', {'day': '2026-11-13'}, empty_ctx)
    assert err_empty_db is None and s_empty_db['day'] == '2026-11-13' and s_empty_db['note'] is None
    s_unsaved, err_unsaved = build_state('morning_list', {'day': '2026-11-14'}, ctx)
    assert err_unsaved is None and s_unsaved['day'] == '2026-11-12' and 'henüz toplanmadı' in s_unsaved['note']


def test_mcp_tool_list_and_search_footer_warranted(monkeypatch):
    from kap_triage.assistant import agent
    import kap_triage.assistant.search as rag_search
    from kap_triage.web import mcp_server

    assert set(mcp_server.TOOL_INTENT) == {
        'morning_list',
        'company_history',
        'search_disclosures',
        'why_moved',
        'company_brief',
    }
    ctx = {
        'symbols': {'ASELS'},
        'last_disclosure': date(2026, 11, 12),
        'last_bar': date(2026, 11, 10),
        'today': date(2026, 11, 14),
    }
    monkeypatch.setattr(agent, 'load_context', lambda: ctx)
    monkeypatch.setattr(rag_search, 'load_index', lambda: {'dummy': True})
    monkeypatch.setattr(
        rag_search,
        'search_question',
        lambda *a, **kw: [
            {'news_id': '1', 'symbol': 'ASELS', 'published_at': '2026-11-12 10:00:00', 'kap_url': 'https://kap.org.tr/1'}
        ],
    )
    out = mcp_server.run_tool('search_disclosures', {'query': 'radar'}, now=datetime(2026, 11, 20, 12, 0))
    expected_footer = (
        'Sonuçlar anlam benzerliğine göre sıralandı. Yeniden sıralama 20 soruluk Set D üzerinde seçildi; '
        'aynı sette doğru bildirim ilk 5 sonuçta 20/20, ilk sırada 17/20 (bağımsız bir tahmin değil). '
        'Yalnız gömme aramasıyla, bir kez kullanılan 48 soruda ilk 5 isabet 0,875. '
        'KAP metnini okuyarak doğrulayın.'
    )
    assert out.strip().endswith(expected_footer)
    assert 'Bağımsız 20' not in out
