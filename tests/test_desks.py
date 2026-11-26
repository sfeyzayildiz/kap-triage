"""kap_triage/analysis/desks.py: the checks of the v1 self-test in desk_mail.py, on made-up data (no network, no real data)."""

from kap_triage.analysis.desks import leaks, mailbox, payload


def test_desk_mail():
    item = lambda nid, sym, level, flag, codes: {
        'news_id': nid,
        'symbol': sym,
        'kap_url': f'https://www.kap.org.tr/tr/Bildirim/{nid}',
        'amount': 1500000.0,
        'currency': 'USD',
        'importance': {
            'level': level,
            'score': 5,
            'needs_review': flag,
            'needs_review_reasons': ['currency_unclear'] if flag else [],
            'reasons': [{'code': c, 'ratio': 0.18, 'years': 3, 'currency': 'USD', 'n_history': 4} for c in codes],
            'amount_try': 50000000.0,
        },
    }
    items = [
        item('1', 'AAA', 'low', False, []),
        item('2', 'BBB', 'high', False, ['size_vs_revenue', 'foreign_currency', 'long_contract']),
        item('3', 'AAA', 'medium', True, ['foreign_currency']),
        item('4', 'ZZZ', 'low', False, ['no_amount']),
    ]
    sectors = {'AAA': 'Savunma', 'BBB': 'Enerji'}
    p = payload('2026-11-12', items, sectors, {})
    desks = [d['desk'] for d in p['desks']]
    assert sorted(desks) == ['Atanmamış', 'Enerji', 'Savunma'] and len(p['desks']) == 3
    sav = next(d for d in p['desks'] if d['desk'] == 'Savunma')
    assert sav['to'] == 'savunma@masa.local' and sav['kap_urls'][0].endswith('/3')  # flagged first (priority)
    assert (
        sav['subject'] == '2026-11-12 | Savunma: 2 bildirim, 1 önce bak'
        and 'KONTROL ET: para birimi belirsiz' in sav['text']
    )
    en = next(d for d in p['desks'] if d['desk'] == 'Enerji')
    assert 'ÖNCE BAK' in en['text'] and 'şirketin gelirine göre büyük, dövizli, uzun süreli' in en['text']
    assert all(not leaks(d['text'] + d['subject']) for d in p['desks'])  # the amount and the ratio never reach the text
    assert sorted(u for d in p['desks'] for u in d['kap_urls']) == sorted(i['kap_url'] for i in items)
    assert (
        mailbox('Savunma ve Havacılık') == 'savunma-ve-havacilik@masa.local'
        and mailbox('İLAÇ, Kimya') == 'ilac-kimya@masa.local'
    )
    assert mailbox('Atanmamış') == 'atanmamis@masa.local' and mailbox('') == 'atanmamis@masa.local'
    assert leaks('tutar 1.500.000 USD') and leaks('gelirin %18,0') and leaks('3 milyon') and leaks('18 %')
    assert not leaks('2026-11-12 | Savunma: 2 bildirim, 1 önce bak') and not leaks(
        'https://www.kap.org.tr/tr/Bildirim/1503392'
    )
    assert payload('2026-11-12', [], sectors, {}) == {'day': '2026-11-12', 'desks': []}


def test_n8n_workflow_prevents_stale_resend_and_checks_istanbul_day():
    import json
    import shutil
    import subprocess
    from pathlib import Path

    wf = json.loads((Path(__file__).resolve().parents[1] / 'n8n' / 'desk_routing.json').read_text(encoding='utf-8'))
    assert wf['settings']['timezone'] == 'Europe/Istanbul'
    nodes = {n['name']: n for n in wf['nodes']}
    pick_js = nodes['Hangi gün?']['parameters']['jsCode']
    verify_js = nodes['Günü doğrula']['parameters']['jsCode']
    assert 'Europe/Istanbul' in pick_js and "'latest'" not in pick_js.split('\n', 1)[1]
    assert wf['connections']['Panelden masa listesi']['main'][0][0]['node'] == 'Günü doğrula'
    assert wf['connections']['Günü doğrula']['main'][0][0]['node'] == 'Masa başına ayır'

    node_bin = shutil.which('node')
    assert node_bin is not None

    def run_pick(inp):
        script = (
            f'const $input = {{ first: () => ({{ json: {json.dumps(inp)} }}) }};\n'
            f'const res = (() => {{\n{pick_js}\n}})();\n'
            'console.log(JSON.stringify(res));\n'
        )
        return subprocess.run([node_bin, '-e', script], capture_output=True, text=True)

    # Scheduled 07:30 Europe/Istanbul (= 04:30 UTC) expects yesterday's morning list, never 'latest'
    r = run_pick({'timestamp': '2026-11-13T04:30:00.000Z'})
    assert r.returncode == 0 and json.loads(r.stdout)[0]['json']['day'] == '2026-11-12'
    # UTC midnight boundary: 21:15 UTC = 00:15 next day in Istanbul -> still expects 2026-11-12
    r_mid = run_pick({'timestamp': '2026-11-12T21:15:00.000Z'})
    assert r_mid.returncode == 0 and json.loads(r_mid.stdout)[0]['json']['day'] == '2026-11-12'
    # Month boundary in Europe/Istanbul: 2026-03-01 07:30 -> 2026-02-28
    r_mon = run_pick({'timestamp': '2026-03-01T04:30:00.000Z'})
    assert r_mon.returncode == 0 and json.loads(r_mon.stdout)[0]['json']['day'] == '2026-02-28'
    # Manual webhook with valid ?day= works; invalid date or 'latest' fails instead of falling back
    r_wh = run_pick({'query': {'day': '2026-11-10'}})
    assert r_wh.returncode == 0 and json.loads(r_wh.stdout)[0]['json']['day'] == '2026-11-10'
    assert run_pick({'query': {'day': '2026-02-30'}}).returncode != 0
    assert run_pick({'query': {'day': 'latest'}}).returncode != 0

    def run_verify(expected, body):
        script = (
            f'const $ = () => ({{ first: () => ({{ json: {{ expectedDay: {json.dumps(expected)} }} }}) }});\n'
            f'const $input = {{ first: () => ({{ json: {json.dumps(body)} }}) }};\n'
            f'const res = (() => {{\n{verify_js}\n}})();\n'
            'console.log(JSON.stringify(res));\n'
        )
        return subprocess.run([node_bin, '-e', script], capture_output=True, text=True)

    # Matching expected day passes; stale earlier list is rejected before emailSend
    assert run_verify('2026-11-12', {'day': '2026-11-12', 'desks': []}).returncode == 0
    r_stale = run_verify('2026-11-12', {'day': '2026-11-11', 'desks': [{'desk': 'Enerji'}]})
    assert r_stale.returncode != 0 and '2026-11-12' in r_stale.stderr

    # CI workflow explicitly declares Node 22 so this n8n regression test never relies on implicit runner state
    ci_yml = (Path(__file__).resolve().parents[1] / '.github' / 'workflows' / 'tests.yml').read_text(encoding='utf-8')
    assert 'actions/setup-node@' in ci_yml and "node-version: '22'" in ci_yml
