"""kap_triage/analysis/desks.py: the checks of the v1 self-test in desk_mail.py, on made-up data (no network, no real data)."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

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


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = json.loads((ROOT / 'n8n' / 'desk_routing.json').read_text(encoding='utf-8'))
NODES = {node['name']: node for node in WORKFLOW['nodes']}


def run_code(name, items, *, paired=None, rejects=None):
    """Run exported Code-node JavaScript with synthetic items and their n8n links."""
    node = shutil.which('node')
    assert node is not None
    runner = """
const { code, items, paired } = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const input = { first: () => items[0], all: () => items };
const lookup = (name) => ({
  itemMatching: (index) => paired[name][items[index].pairedItem.item],
});
const execute = new Function('$input', '$', code);
console.log(JSON.stringify(execute(input, lookup)));
"""
    result = subprocess.run(
        [node, '-e', runner],
        input=json.dumps({'code': NODES[name]['parameters']['jsCode'], 'items': items, 'paired': paired}),
        text=True,
        capture_output=True,
        env={**os.environ, 'TZ': 'America/Los_Angeles'},
        timeout=5,
    )
    if rejects is not None:
        assert result.returncode != 0 and rejects in result.stderr, result.stderr
        return
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_n8n_connections_validate_dates_before_smtp():
    assert WORKFLOW['active'] is False
    assert WORKFLOW['settings']['timezone'] == 'Europe/Istanbul'
    schedule = NODES['Her iş günü 07:30']['parameters']['rule']['interval']
    assert schedule == [{'field': 'cronExpression', 'expression': '30 7 * * 1-5'}]
    links = {
        name: [[edge['node'] for edge in output] for output in connections['main']]
        for name, connections in WORKFLOW['connections'].items()
    }
    assert links == {
        'Webhook (ölçüm / elle)': [['Hangi gün?']],
        'Her iş günü 07:30': [['Hangi gün?']],
        'Hangi gün?': [['Panelden masa listesi']],
        'Panelden masa listesi': [['Günü doğrula']],
        'Günü doğrula': [['Masa sonuçlarını işle']],
        'Masa sonuçlarını işle': [['Özet'], ['Gönderim gerekli mi?']],
        'Gönderim gerekli mi?': [['Masaya e-posta'], ['Masa sonuçlarını işle']],
        'Masaya e-posta': [['SMTP sonucunu işle']],
        'SMTP sonucunu işle': [['Masa sonuçlarını işle']],
    }
    http = NODES['Panelden masa listesi']
    assert http['parameters']['url'] == '=http://panel:8765/api/v1/desks/{{ $json.day }}'
    assert http['onError'] == 'continueRegularOutput'
    assert http['parameters']['options']['response']['response'] == {
        'neverError': True,
        'fullResponse': True,
        'responseFormat': 'text',
        'outputPropertyName': 'body',
    }
    assert http['parameters']['options']['redirect']['redirect']['followRedirects'] is False
    assert NODES['Masa sonuçlarını işle']['parameters']['batchSize'] == 1
    conditions = NODES['Gönderim gerekli mi?']['parameters']['conditions']['conditions']
    assert len(conditions) == 1
    assert (conditions[0]['leftValue'], conditions[0]['rightValue'], conditions[0]['operator']) == (
        '={{ $json.status }}', 'send', {'type': 'string', 'operation': 'equals'},
    )
    smtp = NODES['Masaya e-posta']
    assert smtp['type'] == 'n8n-nodes-base.emailSend'
    assert smtp['onError'] == 'continueRegularOutput' and smtp['retryOnFail'] is False
    assert smtp['credentials']['smtp']['id'] == 'kapMailpitSmtp01'
    assert smtp['parameters']['toEmail'] == '={{ $json.to }}'
    ci = (ROOT / '.github' / 'workflows' / 'tests.yml').read_text(encoding='utf-8')
    assert 'actions/setup-node@' in ci and "node-version: '22'" in ci


@pytest.mark.parametrize(
    ('timestamp', 'expected'),
    [
        ('2026-11-30T07:30:00.000+03:00', ['2026-11-27', '2026-11-28', '2026-11-29']),
        ('2026-11-30T04:30:00Z', ['2026-11-27', '2026-11-28', '2026-11-29']),
        ('2026-11-29T21:15:00Z', ['2026-11-27', '2026-11-28', '2026-11-29']),
        ('2026-12-01T04:30:00Z', ['2026-11-30']),
        ('2026-12-02T04:30:00Z', ['2026-12-01']),
        ('2026-12-03T04:30:00Z', ['2026-12-02']),
        ('2027-01-01T04:30:00Z', ['2026-12-31']),
        ('2024-01-01T04:30:00Z', ['2023-12-29', '2023-12-30', '2023-12-31']),
        ('2024-03-04T04:30:00Z', ['2024-03-01', '2024-03-02', '2024-03-03']),
        ('2024-03-01T04:30:00Z', ['2024-02-29']),
    ],
)
def test_n8n_schedule_selects_istanbul_calendar_days(timestamp, expected):
    picked = run_code('Hangi gün?', [{'json': {'timestamp': timestamp}}])
    assert [item['json']['day'] for item in picked] == expected


@pytest.mark.parametrize('timestamp', [None, '2026-02-30T04:30:00Z', '2026-12-01T04:30:00'])
def test_n8n_schedule_rejects_invalid_timestamp(timestamp):
    run_code('Hangi gün?', [{'json': {'timestamp': timestamp}}], rejects='Geçersiz zamanlanmış tetikleme zamanı.')


def test_n8n_schedule_rejects_weekend_timestamp():
    run_code('Hangi gün?', [{'json': {'timestamp': '2026-11-29T04:30:00Z'}}], rejects='yalnızca hafta içi')


@pytest.mark.parametrize('day', ['2024-02-29', '2026-11-29', '0001-01-01'])
def test_n8n_manual_accepts_one_exact_date(day):
    assert run_code('Hangi gün?', [{'json': {'query': {'day': day}}}]) == [{'json': {'day': day}}]


@pytest.mark.parametrize(
    'query',
    [
        {}, {'day': ''}, {'day': 'latest'}, {'day': '2026-02-29'}, {'day': '2026-02-30'}, {'day': '2026-13-01'},
        {'day': '2026-11-1'}, {'day': '2026-11-10\n'}, {'day': '0000-01-01'}, {'day': None},
        {'day': ['2026-11-10', '2026-11-11']},
    ],
)
def test_n8n_manual_rejects_bad_date_without_schedule_fallback(query):
    run_code(
        'Hangi gün?',
        [{'json': {'query': query, 'timestamp': '2026-11-30T04:30:00Z'}}],
        rejects='tek bir geçerli YYYY-MM-DD',
    )


def full_response(index, status, body):
    # n8n 1.123.88 places the text under outputPropertyName, defaulting to data.
    options = NODES['Panelden masa listesi']['parameters']['options']['response']['response']
    return {
        'json': {
            'statusCode': status,
            'headers': {'content-type': 'application/json'},
            options.get('outputPropertyName', 'data'): body if isinstance(body, str) else json.dumps(body),
        },
        'pairedItem': {'item': index},
    }


def fake_desk(name):
    return {'desk': name, 'to': f'{name}@masa.local', 'subject': 'Synthetic', 'text': 'Synthetic body'}


def test_n8n_valid_http_text_response_reaches_send():
    day = '2026-11-28'
    desk = fake_desk('valid')
    work = run_code(
        'Günü doğrula',
        [full_response(0, 200, {'day': day, 'desks': [desk]})],
        paired={'Hangi gün?': [{'json': {'day': day}}]},
    )
    assert work == [{'json': {'day': day, 'status': 'send', **desk}, 'pairedItem': {'item': 0}}]


@pytest.mark.parametrize(
    ('response', 'status'),
    [
        (full_response(0, 200, {'day': '2026-11-28', 'desks': []}), 'empty'),
        (full_response(0, 404, {'day': '2026-11-28', 'error': 'no morning list'}), 'missing'),
        (full_response(0, 404, {'day': '2026-11-27', 'error': 'no morning list'}), 'date_mismatch'),
        (full_response(0, 503, {'error': 'collection window', 'retry_after': '23:50'}), 'collection_window'),
        (full_response(0, 500, '<html>error</html>'), 'http_error'),
        (full_response(0, 302, {'day': '2026-11-28', 'desks': []}), 'http_error'),
        ({'json': {'error': 'synthetic timeout'}, 'pairedItem': {'item': 0}}, 'request_error'),
        (full_response(0, 200, 'broken JSON'), 'invalid_response'),
        (full_response(0, 200, {'desks': []}), 'date_mismatch'),
        (full_response(0, 200, {'day': '2026-11-28', 'desks': [{}]}), 'invalid_response'),
    ],
)
def test_n8n_non_send_day_results_reach_summary(response, status):
    work = run_code(
        'Günü doğrula',
        [response],
        paired={'Hangi gün?': [{'json': {'day': '2026-11-28'}}]},
    )
    expected = {'day': '2026-11-28', 'status': status}
    assert work == [{'json': expected, 'pairedItem': {'item': 0}}]
    summary = run_code('Özet', work)[0]['json']
    assert summary == {'day': expected['day'], 'sent': 0, 'days': [{**expected, 'sent': 0, 'failedDesks': []}]}


@pytest.mark.parametrize('failed_day', ['date_mismatch', 'missing', 'request_error'])
def test_n8n_monday_isolates_day_and_smtp_failures(failed_day):
    picked = run_code('Hangi gün?', [{'json': {'timestamp': '2026-11-30T04:30:00Z'}}])
    friday, saturday, sunday = [item['json']['day'] for item in picked]
    saturday_response = {
        'date_mismatch': full_response(1, 200, {'day': friday, 'desks': [fake_desk('stale')]}),
        'missing': full_response(1, 404, {'day': saturday, 'error': 'no morning list'}),
        'request_error': {'json': {'error': 'synthetic timeout'}, 'pairedItem': {'item': 1}},
    }[failed_day]
    # Responses are deliberately reordered. The expected date comes from the item link.
    responses = [
        full_response(2, 200, {'day': sunday, 'desks': [fake_desk('sunday')]}),
        saturday_response,
        full_response(0, 200, {'day': friday, 'desks': [fake_desk('first'), fake_desk('fails')]}),
    ]
    work = run_code('Günü doğrula', responses, paired={'Hangi gün?': picked})

    attempts, results = [], []
    for item in work:
        job = item['json']
        if job['status'] != 'send':
            results.append(item)
            continue
        attempts.append((job['day'], job['desk']))
        # A fake SMTP node, including a normal-output error item. No sockets are opened.
        outcome = {'error': 'synthetic SMTP failure'} if job['desk'] == 'fails' else {'accepted': [job['to']]}
        results.extend(run_code(
            'SMTP sonucunu işle',
            [{'json': outcome, 'pairedItem': {'item': 0}}],
            paired={'Gönderim gerekli mi?': [item]},
        ))

    assert set(attempts) == {(friday, 'first'), (friday, 'fails'), (sunday, 'sunday')}
    assert len(attempts) == 3
    assert run_code('Özet', results)[0]['json'] == {
        'sent': 2,
        'days': [
            {'day': friday, 'status': 'partial_failure', 'sent': 1, 'failedDesks': ['fails']},
            {'day': saturday, 'status': failed_day, 'sent': 0, 'failedDesks': []},
            {'day': sunday, 'status': 'sent', 'sent': 1, 'failedDesks': []},
        ],
    }
