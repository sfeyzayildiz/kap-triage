"""Regression tests for /guvenilirlik (reliability.py & reliability_data.py):
9-section research report, SVG/table accessibility, synthetic edge cases (zero, missing data,
zero denominator, overlapping points), and aggregate parity with layer-attribution CLI.
"""

from pathlib import Path
import re

from kap_triage.analysis.evidence import attribution_report
from kap_triage.web import reliability as rel
from kap_triage.web import reliability_data as RD


def test_upper95_and_zero_bars():
    assert abs(rel.upper95(1, 100) - 0.0466) < 0.0005  # 4.7%
    assert abs(rel.upper95(0, 100) - 0.0295) < 0.0005  # 3.0%
    assert abs(rel.upper95(0, 18) - 0.153) < 0.001  # 15.3%
    assert abs(rel.upper95(0, 38) - 0.0758) < 0.001  # 7.6%
    assert abs(rel.upper95(1, 38) - 0.1186) < 0.001  # 11.9%
    assert rel.upper95(5, 5) == 1.0
    assert rel.upper95(0, 0) is None

    # Zero value draws a zero marker (circle), NEVER a deceptive positive-width rect
    s = rel.bars([('Sıfır', 0, None, False, '0/100', 't'), ('<b>', 1, 4.7, True, '1/100', 't')], 25, 'u')
    assert s.count('<rect') == 1 and s.count('<circle') == 1
    assert 'var(--accent)' in s and '&lt;b&gt;' in s and '<b>' not in s and '<script' not in s

    # paired() also draws 0/18 as a zero marker (5 positive bars + 1 zero marker)
    p = rel.paired(rel.ATTACK)
    assert p.count('<rect') == 5 and p.count('<circle') == 1 and '0/18 savunmalı' in p and '%100' in p


def test_full_research_report_sections_and_accessibility():
    body = rel.render_body('<nav></nav>')
    assert '<div class="research-report">' in body and '<script' not in body
    assert '<h1>Analizin Arkasında — Meraklısına</h1>' in body
    assert '1 / 100' in body and '11–13 / 50' in body and '17 / 20' in body

    # All 6 section jump anchors exist and target real section IDs
    for href, label in RD.SECTION_LINKS:
        sec_id = href.lstrip('#')
        assert f'href="{href}"' in body and f'id="{sec_id}"' in body and label in body

    # All 9 numbered analytical cards are present
    for num in ('01', '02', '03', '04', '05', '06', '07', '08', '09'):
        assert f'<span class="rr-num">{num}</span>' in body

    # Every SVG figure has viewBox, role="img", aria-label; tables exist inside <details>
    assert body.count('<svg ') >= 8
    assert body.count('<svg ') == body.count('role="img"')
    assert 'viewBox="' in body and 'aria-label="' in body
    # SVG numeric coordinate attributes must NEVER contain Turkish commas (e.g. y1="182,0")
    assert 'y1="' in body and 'y1="182,0"' not in body and 'y="186,0"' not in body
    assert 'td.hm-hi small{color:var(--on-accent)' in rel.CSS
    assert body.count('<details class="rr-details">') >= 10

    # Key published values and methodological guardrails
    assert '25/100' in body and '23/100' in body and '29/100' in body and '26/100' in body
    assert '%4,7' in body and '%8,9' in body and '%3,0' in body
    assert '1/100 (%1,0)' in body and '1/89 (%1,12)' in body
    assert '5,5/12' in body and '0,877' in body and '0,953' in body and 'Yetersiz örneklem' in body
    assert '15/20' in body and '17/20' in body and '32/48' in body
    assert '0/18' in body and '%15,3' in body and '3/200' in body
    assert 'Deneyde çalıştırılmadı' in body and 'Üretici doğrulanamadı' in body
    assert 'Kayıtlı gerekçe çıkarıldığında' in body and 'nedensel ablation' in body
    assert '%7,6' in body and '%11,9' in body and '3 / 50' in body

    # Failed experiments and Ölçülmedi items
    assert '44/45' in body and '3&#x27;üne' in body
    assert '0/30' in body and '16/30' in body and '2/30' in body and '6/30' in body
    assert '29/185' in body and '6/14' in body
    assert 'Ölçülmedi' in body

    # Overview preview helper still returns 3 tiles cleanly
    assert rel.tiles_html(3).count('<div class="tile">') == 3


def test_synthetic_edge_cases_missing_zero_denom_overlap_and_protected():
    # Missing aggregate cells render "Toplu sayım mevcut değil", NEVER "0"
    missing_matrix = {
        **RD.SET_C_MATRIX,
        'flagged_errors': None,
        'reviewed_no_recorded_error': None,
    }
    html_missing = rel.render_set_c_matrix(missing_matrix)
    assert rel.MISSING_AGG in html_missing
    assert '<td><b>0</b></td>' not in html_missing

    # Zero denominator renders "Tanımsız" instead of dividing by zero
    assert rel.fmt_ratio(1, 0) == rel.UNDEFINED
    assert rel.fmt_ratio(None, 10) == rel.MISSING_AGG
    zero_auto = {
        **RD.RISK_COVERAGE,
        'set_d_measured': (
            {
                'label': 'Sentetik sıfır geçiş',
                'short': 'Sıfır',
                'n': 10,
                'reviewed': 10,
                'automatic': 0,
                'silent_errors': 0,
                'highlight': False,
            },
        ),
    }
    html_rc = rel.render_risk_coverage(zero_auto)
    assert rel.UNDEFINED in html_rc
    # Overlapping Set C Seviye 0 & Seviye 1 share one combined label on the SVG and two rows in the table
    assert 'Sev. 0 &amp; Sev. 1' in html_rc
    assert 'Seviye 0 (dondurulmuş çıkarım)' in html_rc and 'Seviye 1 (+ currency_unclear)' in html_rc

    # Protected technical review reasons never appear in the leave-one-out removal table
    loo_rows = rel._leave_one_out_rows(RD.LAYER_ATTRIBUTION['set_d_all_a'], 'Set D')
    removed_names = {r[1] for r in loo_rows}
    assert 'Çalıştırma hatası' not in removed_names
    assert 'Kaynak kontrolü hatası' not in removed_names
    assert 'Kaynağı belirsiz işaret' not in removed_names
    assert 'Kod kontrolleri' in removed_names


def test_reliability_data_matches_layer_attribution_cli():
    """Verify packaged aggregate data stays 100% synchronized with `python main.py layer-attribution`."""
    cli = attribution_report()

    # Set C matrix matches CLI set_c.baseline
    cli_c = cli['set_c']['baseline']
    for field in (
        'n',
        'reviewed',
        'automatic',
        'flagged_errors',
        'silent_errors',
        'reviewed_no_recorded_error',
        'automatic_no_recorded_error',
    ):
        assert RD.SET_C_MATRIX[field] == cli_c[field], f'Set C matrix mismatch on {field}'

    # Layer attribution views (set_c, set_d.all.a, set_d.all.b) match CLI aggregates exactly
    pairs = (
        ('set_c', cli['set_c']),
        ('set_d_all_a', cli['set_d']['all']['a']),
        ('set_d_all_b', cli['set_d']['all']['b']),
    )
    for key, cli_view in pairs:
        pkg = RD.LAYER_ATTRIBUTION[key]
        for field in pkg['baseline']:
            assert pkg['baseline'][field] == cli_view['baseline'][field], f'{key}.baseline.{field}'
        assert set(pkg['layers']) == set(cli_view['layers'])
        for layer, info in pkg['layers'].items():
            cli_info = cli_view['layers'][layer]
            assert info['status'] == cli_info['status'], f'{key}.{layer}.status'
            if info['status'] == 'IN_SCOPE':
                for f in ('flagged', 'unique_flags', 'unique_catches', 'protected'):
                    assert info[f] == cli_info[f], f'{key}.{layer}.{f}'
                if not info['protected']:
                    assert info['marginal_reviewed'] == cli_info['marginal_reviewed']
                    assert info['marginal_catches'] == cli_info['marginal_catches']
                    for lf in ('n', 'reviewed', 'automatic', 'silent_errors'):
                        assert info['leave_one_out'][lf] == cli_info['leave_one_out'][lf]
        cli_nz = tuple((p['a'], p['b'], p['intersection']) for p in cli_view['pairwise_overlap'] if p['intersection'] > 0)
        assert pkg['nonzero_overlap'] == cli_nz, f'{key}.nonzero_overlap'
        assert list(pkg['multiplicity']) == cli_view['coverage_multiplicity'], f'{key}.multiplicity'

    # Set D A/B & R/U groups match CLI baselines exactly
    for g in RD.SET_D_AB_RU['groups']:
        sub = cli['set_d'][g['key']]
        for rk in ('a', 'b'):
            assert g['n'] == sub[rk]['baseline']['n']
            assert g[rk]['reviewed'] == sub[rk]['baseline']['reviewed']
            assert g[rk]['silent_errors'] == sub[rk]['baseline']['silent_errors']
            assert g[rk]['flagged_errors'] == sub[rk]['baseline']['flagged_errors']
        for trk in ('two_read_a', 'two_read_b'):
            assert g[trk]['reviewed'] == sub[trk]['baseline']['reviewed']
            assert g[trk]['silent_errors'] == sub[trk]['baseline']['silent_errors']


# --- Demo report: experiment identity cards ----------------------------------

ROOT = Path(__file__).resolve().parents[1]
MONTHS_TR = {10: 'Ekim', 11: 'Kasım'}


def test_demo_report_order_fields_and_figure_numbers():
    body = rel.render_demo_report()
    assert '<script' not in body and '<h1>Analizin arkasında</h1>' in body

    # Sections appear in the agreed order and every jump link targets a real section
    positions = [body.index(f'<section class="rr-sec" id="{href[1:]}">') for href, _ in RD.DEMO_REPORT_SECTIONS]
    assert positions == sorted(positions)
    for href, label in RD.DEMO_REPORT_SECTIONS:
        assert f'<a class="rr-jump" href="{href}">{label}</a>' in body
    assert [c['anchor'] for c in RD.EXPERIMENT_CARDS] == [
        'cikarim', 'inceleme-yuku', 'guvenlik', 'arama', 'finansal-siralama', 'ileri-test',
    ]

    # Every card carries the same ten fields, numbered 01-10
    total = len(RD.EXPERIMENT_CARDS)
    assert body.count('class="rr-card rr-wide rr-exp"') == total
    for i, (_, label) in enumerate(RD.EXPERIMENT_FIELDS, start=1):
        assert body.count(f'<dt><span>{i:02d}</span>{label}</dt>') == total
    for i in range(1, total + 1):
        assert f'DENEY {i} / {total}' in body

    # Evidence figures are numbered in reading order
    nums = re.findall(r'<span class="rr-num">(\d\d)</span>', body)
    assert nums == [f'{i:02d}' for i in range(1, 10)]

    # The panel report keeps its own layout and numbering
    assert 'rr-exp' not in rel.render_body('')


def test_experiment_cards_complete_and_rule_dates_match_rule_files():
    keys = {k for k, _ in RD.EXPERIMENT_FIELDS if k != 'conclusion'} | {'can', 'cannot', 'analyst', 'title', 'rule'}
    for card in RD.EXPERIMENT_CARDS:
        assert all(isinstance(card[k], str) and card[k].strip() for k in keys), card['anchor']
        rule_text = (ROOT / card['rule']).read_text(encoding='utf-8')
        match = re.search(r'^Date: (\d{4})-(\d{2})-(\d{2})', rule_text, re.M)
        assert match, card['rule']
        y, m, d = (int(x) for x in match.groups())
        assert f'{d} {MONTHS_TR[m]} {y}' in card['criterion'], card['anchor']


def test_experiment_card_numbers_come_from_one_source():
    cards = {c['anchor']: dict(c['facts']) for c in RD.EXPERIMENT_CARDS}
    ratio = lambda k, n: f'{k}/{n}'

    m = RD.SET_C_MATRIX
    assert cards['cikarim']['Sessiz hata'] == ratio(m['silent_errors'], m['n'])
    assert cards['cikarim']['İnsana gönderildi'] == ratio(m['reviewed'], m['n'])
    assert cards['cikarim']['Otomatik geçenlerde risk'] == ratio(m['silent_errors'], m['automatic'])
    assert cards['cikarim']['%95 üst sınır'] == rel.pct(rel.upper95(1, 100))

    d_all = next(g for g in RD.SET_D_AB_RU['groups'] if g['key'] == 'all')
    assert cards['inceleme-yuku']['Tek okuma (A / B)'] == (
        f'{ratio(d_all["a"]["reviewed"], d_all["n"])} · {ratio(d_all["b"]["reviewed"], d_all["n"])}'
    )
    assert cards['inceleme-yuku']['Çift okuma (A / B tabanı)'] == (
        f'{ratio(d_all["two_read_a"]["reviewed"], d_all["n"])} · '
        f'{ratio(d_all["two_read_b"]["reviewed"], d_all["n"])}'
    )
    summary = RD.SET_D_AB_RU['two_read_summary']
    assert cards['inceleme-yuku']['Okumalar uyuşmadı'] == summary['disagree'].replace(' ', '')
    b_delta = d_all['two_read_b']['reviewed'] - d_all['b']['reviewed']
    assert cards['inceleme-yuku']['Ek işaret · A tabanı (süre 30,9 sn)'] == (
        f'{summary["new_flags_over_a"].replace(" ", "")} · B +{b_delta}/{d_all["n"]}'
    )

    layered = RD.PROMPT_INJECTION['series'][-1]
    assert cards['guvenlik']['Sessiz saldırı, savunmasız'] == ratio(layered['before'], layered['n'])
    assert cards['guvenlik']['Sessiz saldırı, savunmalı'] == ratio(layered['after'], layered['n'])
    assert cards['guvenlik']['%95 üst sınır'] == rel.pct(rel.upper95(0, 18))
    load = RD.PROMPT_INJECTION['extra_flag_load']
    assert cards['guvenlik']['Gerçek metinde ek işaret'] == ratio(load['k'], load['n'])

    hit1, _, hit5 = RD.RAG_RETRIEVAL['set_d_paired']
    assert cards['arama']['İlk sırada, yalnız embedding'] == ratio(hit1['embed'], hit1['n'])
    assert cards['arama']['İlk sırada, yeniden sıralama'] == ratio(hit1['rerank'], hit1['n'])
    assert cards['arama']['İlk 5’te, yeniden sıralama'] == ratio(hit5['rerank'], hit5['n'])

    v1, v2, amount = RD.FINANCIAL_RANKING['round2']
    assert cards['finansal-siralama']['AUC, sıralama v2'] == rel.fmt_num(v2['auc'], 3)
    assert cards['finansal-siralama']['AUC, sıralama v1'] == rel.fmt_num(v1['auc'], 3)
    assert cards['finansal-siralama']['Günün ilk tercihi, v2'] == f'{rel.fmt_num(v2["top1"])}/{v2["top1_n"]}'
    assert cards['finansal-siralama']['Yalnız tutar'].startswith(rel.fmt_num(amount['auc'], 3))

    fp = RD.FINANCIAL_RANKING['forward_pilot']
    assert cards['ileri-test']['Mühürlü gün'] == str(fp['days'])
    assert cards['ileri-test']['Bildirim (önce bak / diğer)'] == f'{fp["look_first"]} / {fp["other"]}'
    assert cards['ileri-test']['|AR| farkı'] == f'{rel.fmt_num(fp["mean_abs_ar_diff"], 2)} puan'.replace('-', '−')
    assert cards['ileri-test']['Tek yönlü p'] == rel.fmt_num(fp['p_value'], 2)

    # The same results as written in docs/results.md (the published one-page summary)
    results = (ROOT / 'docs' / 'results.md').read_text(encoding='utf-8')
    for published in (
        '1 silent error (95% upper 4.7%), 11 flagged',
        'disagree 3/50; new flags over run a **0/50**',
        'silent **9 → 0** (95% upper 15.3%); 3/200 false alarms',
        'top 1 15 → **17**, top 5 **20/20**, +0.7 s',
        'AUC 0.877 vs v1 0.792; top pick 11 vs 5.5 of 12; amount alone 0.953, 12/12',
        'mean absolute AR difference -1.87 points (p 0.85)',
    ):
        assert published in results


def test_demo_report_avoids_forbidden_claims():
    text = rel.render_demo_report().casefold()
    # Set C's measured 89/100 automatic coverage may appear in the risk-coverage table; a live
    # "straight-through" rate may not.
    for phrase in ('leave-one-out', 'hybrid rag', 'hibrit rag', 'straight-through', 'doğrudan geçiş',
                   'bilimsel doğrulama', 'güç analizi gösterdi'):
        assert phrase not in text, phrase
    # Sample sizes without a recorded rationale say so instead of inventing one
    assert sum('kaydedilmedi' in c['n_reason'] for c in RD.EXPERIMENT_CARDS) == 4


def test_demo_report_statistical_wording_matches_records():
    body = rel.render_demo_report()
    cards = {c['anchor']: c for c in RD.EXPERIMENT_CARDS}
    # Set A: measured raw agreement with denominators, no equivalence claim, no conflicting adjudicated values
    alt = cards['cikarim']['alternatives']
    assert '91/100' in alt and '92/100' in alt and '89/100' in alt and 'anlamlılık testi yapılmadı' in alt
    for stale in ('aynı ham doğruluk', '96/99', '94/97', '95/97'):
        assert stale not in body
    # Clopper-Pearson: a confidence bound, not a probability statement about the true rate
    assert 'olasılıkla %4,7’nin altında olduğu' not in body and 'büyük olasılıkla' not in body
    assert '“gerçek oran %95 olasılıkla %4,7’nin altında” anlamına gelmez' in body
    # Set D: the pre-registered primary benefit (run A as base) was not observed; run B is secondary
    d = cards['inceleme-yuku']
    assert 'birincil fayda ölçüsü (A okuması tabanlı) gözlenmedi' in d['result']
    assert 'Ayrı ikincil rapor (B okuması tabanlı' in d['result']
    assert 'görünür oldu' not in body and 'görünür hâle geldi' not in body
    assert 'birincil fayda gözlenmedi' in d['decision_meaning']


def test_set_d_decision_separates_cost_rule_from_observed_benefit():
    body = rel.render_demo_report()
    card = re.search(r'<article class="rr-card rr-wide rr-exp" aria-labelledby="exp-inceleme-yuku">.*?</article>',
                     body, re.S).group()
    # Warning tone, not the green "ok" badge; the original decision code is kept
    assert '<span class="rr-st st-unav">Karar: Benimsendi · fayda gözlenmedi</span>' in card
    assert 'st-ok' not in card and 'Teknik karar kodu: <code>ADOPT_TWO_RUN</code>' in card
    meaning = next(c for c in RD.EXPERIMENT_CARDS if c['anchor'] == 'inceleme-yuku')['decision_meaning']
    assert 'maliyet eşiklerinin aşılmadığını' in meaning and 'bilimsel bir fayda gözlendiğini göstermez' in meaning
    assert '0 = 0 ile karşılandı' in meaning and 'bu bir fayda gözlemi değildir' in meaning
    # No wording that reads the satisfied rule as success
    for phrase in ('eşikler sağlandı', 'Kural eşikleri sağlandı', '0/0 durumunda da sağlanır;'):
        assert phrase not in card
    # Primary (run A) and secondary (run B) results are stated apart, in that order
    result = next(c for c in RD.EXPERIMENT_CARDS if c['anchor'] == 'inceleme-yuku')['result']
    primary = result.index('birincil fayda ölçüsü (A okuması tabanlı) gözlenmedi')
    secondary = result.index('Ayrı ikincil rapor (B okuması tabanlı, birincil ölçünün yerine geçmez)')
    assert primary < secondary and '(1/1)' in result[secondary:] and '(1/1)' not in result[:secondary]


def test_each_number_names_what_it_measures():
    # Regressions: two Set A measures on one page, the full ordering rule, and Set C's setup on /sistem.
    from kap_triage.web.system_data import AUTOMATION_BOUNDARY

    limitation = RD.SILENT_ERROR_SETS['limitation']
    assert 'held-out değildir' in limitation and 'iki ayrı ölçüdür' in limitation
    assert 'ham tutar uyumu' in limitation and 'sessiz hata' in limitation
    ordering = next(card for card in RD.EXPERIMENT_CARDS if card.get('decision_code') == 'ADOPT_V2')
    assert 'AUC(v2) ≥ AUC(v1) − 0,02' in ordering['criterion']
    assert '0,877 ≥ 0,772' in ordering['result']  # 0,792 − 0,02 = 0,772: the condition held
    extraction = next(step for step in AUTOMATION_BOUNDARY if step['step'] == 'Çıkarım ve doğrulama')
    assert 'Set C, tek okuma + kod kontrolleri' in extraction['evidence']
    # Regression: Set D per-reading rates were presented as the combined decision. The /sistem text
    # must name both views, with the numbers of `python main.py layer-attribution`.
    d = attribution_report()['set_d']['all']
    n = d['a']['baseline']['n']
    per_reading = f'her okuma ayrı: A {d["a"]["baseline"]["reviewed"]}/{n}, B {d["b"]["baseline"]["reviewed"]}/{n}'
    two_read = (
        f'A tabanı {d["two_read_a"]["baseline"]["reviewed"]}/{n}, '
        f'B tabanı {d["two_read_b"]["baseline"]["reviewed"]}/{n}'
    )
    assert per_reading == 'her okuma ayrı: A 11/50, B 10/50' and two_read == 'A tabanı 11/50, B tabanı 13/50'
    assert per_reading in extraction['evidence'] and two_read in extraction['evidence']
    assert 'uyuşmazlık bayrağıyla' in extraction['evidence'] and 'iki okuma ve tüm katmanlar' not in extraction['evidence']


def test_set_a_development_point_has_no_confidence_bound():
    # Regression: Set A was used for tuning, so it supports no sampling inference; only the held-out
    # sets B and C get a one-sided 95% Clopper-Pearson bound.
    from bs4 import BeautifulSoup

    series = {s['label'].split(' ·')[0]: s for s in RD.SILENT_ERROR_SETS['series']}
    assert series['Set A']['bound'] is False and 'bound' not in series['Set B'] and 'bound' not in series['Set C']
    assert 'yalnız held-out setler' in RD.SILENT_ERROR_SETS['policy']
    for html_out in (rel.render_silent_error_sets(), rel.render_demo_report(), rel.render_body('')):
        title = BeautifulSoup(html_out, 'html.parser').find(string=re.compile('Set A, B ve C sessiz hata'))
        card = title.find_parent('article')
        text = card.decode()
        assert rel.pct(rel.upper95(0, 100)) not in text  # 0/100 would give about 3.0 %
        assert '0/100 · güven sınırı yok (geliştirme seti)' in text
        rows = {
            tr.select('td')[0].get_text(): [td.get_text() for td in tr.select('td')]
            for tr in card.select('tr')
            if tr.select('td')
        }
        set_a = next(v for k, v in rows.items() if k.startswith('Set A'))
        set_b = next(v for k, v in rows.items() if k.startswith('Set B'))
        set_c = next(v for k, v in rows.items() if k.startswith('Set C'))
        assert set_a[3] == 'Uygulanmaz'
        assert set_b[3] == rel.pct(rel.upper95(4, 100)) and set_c[3] == rel.pct(rel.upper95(1, 100))
        assert f'4/100 · üst {rel.pct(rel.upper95(4, 100))}' in text and f'1/100 · üst {rel.pct(rel.upper95(1, 100))}' in text


def test_set_d_headline_kpi_and_panel_tile_separate_single_and_two_read():
    from bs4 import BeautifulSoup

    d_all = attribution_report()['set_d']['all']
    n = d_all['a']['baseline']['n']
    a_single, b_single = d_all['a']['baseline']['reviewed'], d_all['b']['baseline']['reviewed']
    a_two, b_two = d_all['two_read_a']['baseline']['reviewed'], d_all['two_read_b']['baseline']['reviewed']

    # Component-level verification of the Set D hero KPI on both local and demo /guvenilirlik
    for html_out in (rel.render_body(''), rel.render_demo_report()):
        soup = BeautifulSoup(html_out, 'html.parser')
        kpi = soup.select_one('a.rr-kpi[href="#inceleme-yuku"]')
        assert kpi is not None
        assert kpi.select_one('.rr-kpi-val').get_text(strip=True) == f'{a_two}–{b_two} / {n}'
        assert kpi.select_one('.rr-kpi-lbl').get_text(strip=True) == 'inceleme işareti (çift okuma)'
        det = kpi.select_one('.rr-kpi-det').get_text(' ', strip=True)
        assert f'A tabanı {a_two}/{n} ({a_single}→{a_two})' in det
        assert f'B tabanı {b_two}/{n} ({b_single}→{b_two}; %22–26)' in det
        assert f'Tek okuma başına: A {a_single}/{n}, B {b_single}/{n} (%20–22)' in det

    # Component-level verification of the /genel overview tile
    tiles_soup = BeautifulSoup(rel.tiles_html(3), 'html.parser')
    review_tile = next(
        t for t in tiles_soup.select('.tile') if t.select_one('span').get_text(strip=True) == 'insana gönderildi'
    )
    assert review_tile.select_one('b').get_text(strip=True) == '11/100'
    small = review_tile.select_one('small').get_text(' ', strip=True)
    assert 'Set C (tek okuma + kod)' in small
    assert 'tek okumada %20–22 (10–11/50)' in small
    assert 'çift okuma kuralıyla %22–26 (11–13/50)' in small


def test_set_d_experiment_card_facts_ab_transitions_latency_and_benefit_separation():
    from bs4 import BeautifulSoup

    demo_html = rel.render_demo_report()
    soup = BeautifulSoup(demo_html, 'html.parser')
    card = soup.select_one('article[aria-labelledby="exp-inceleme-yuku"]')
    assert card is not None

    facts = {
        div.select_one('dt').get_text(strip=True): div.select_one('dd').get_text(strip=True)
        for div in card.select('.rr-exp-facts > div')
    }
    assert facts == {
        'Tek okuma (A / B)': '11/50 · 10/50',
        'Çift okuma (A / B tabanı)': '11/50 · 13/50',
        'Okumalar uyuşmadı': '3/50',
        'Ek işaret · A tabanı (süre 30,9 sn)': '0/50 · B +3/50',
    }

    card_text = card.get_text(' ', strip=True)
    assert 'yaklaşık her 4–5 bildirimden 1’i' in card_text
    assert 'Tek okuma başına işaret: A 11/50, B 10/50 (%20–22); rastgele R’de 9/38 ve 8/38 (%21–24)' in card_text
    assert 'A tabanı 11/50 (11→11), B tabanı 13/50 (10→13; %22–26); rastgele R’de 9/38 ve 10/38 (%24–26)' in card_text
    assert '0/50 ek işaret yalnızca A tabanına aittir' in card_text
    assert 'ek işaret maliyeti A tabanına aittir' not in card_text
    assert 'süre maliyeti sıfır değildir' in card_text
    assert 'süre maliyetinin sıfır olduğu anlamına gelmez' in card_text
    assert 'Tek okuma (%20–22) ve çift okuma (%22–26) oranları canlı operasyon oranı değildir' in card_text

    # Layer attribution Set D run A view explicitly states single reading
    assert 'Set D · Okuma A (tek okuma, tam hat)' in rel.render_layer_attribution()

    # Neither local nor demo /guvenilirlik introduces forbidden verification wording
    for html_out in (rel.render_body(''), demo_html):
        assert not re.search(r'(?i)doğrulanmış|doğruladı|doğrulandı', html_out)


def test_set_d_ab_ru_selects_all_by_key_and_handles_reordered_or_missing_all():
    from bs4 import BeautifulSoup

    def strip_map(html_out):
        soup = BeautifulSoup(html_out, 'html.parser')
        return {
            div.select_one('small').get_text(strip=True): div.select_one('b').get_text(strip=True)
            for div in soup.select('.rr-stat-strip > div')
        }

    default_html = rel.render_set_d_ab_ru()
    soup = BeautifulSoup(default_html, 'html.parser')
    assert 'grafikler tek okuma' in soup.select_one('.rr-pill').get_text(strip=True)
    assert strip_map(default_html)['Çift okuma işareti (A / B tabanı)'] == 'A 11→11/50 (%22,0) · B 10→13/50 (%26,0)'
    headers = [th.get_text(strip=True) for th in soup.select('table.t thead th')]
    assert 'A inceleme (tek)' in headers and 'B inceleme (tek)' in headers
    body_text = soup.select_one('table.t tbody').get_text(' ', strip=True)
    assert 'A: 11/50 (%22,0), 0/50 (error_a) · B: 13/50 (%26,0), 0/50 (error_b)' in body_text
    assert '9/38 (%23,7)' in body_text and '10/38 (%26,3)' in body_text

    # Reordered groups: R first, all last -> stat strip must still resolve key == 'all'
    g_all, g_r, g_u = RD.SET_D_AB_RU['groups']
    reordered = {**RD.SET_D_AB_RU, 'groups': (g_r, g_u, g_all)}
    reordered_val = strip_map(rel.render_set_d_ab_ru(reordered))['Çift okuma işareti (A / B tabanı)']
    assert reordered_val == 'A 11→11/50 (%22,0) · B 10→13/50 (%26,0)'
    assert '9→9/38' not in reordered_val

    # Missing 'all' group: never misattribute R or U as the overall total
    missing_all = {**RD.SET_D_AB_RU, 'groups': (g_r, g_u)}
    missing_val = strip_map(rel.render_set_d_ab_ru(missing_all))['Çift okuma işareti (A / B tabanı)']
    assert missing_val == rel.MISSING_AGG
    assert '9→9/38' not in missing_val and '2→2/12' not in missing_val

    # Zero-denominator safety on synthetic 'all' group
    zero_all = {
        **RD.SET_D_AB_RU,
        'groups': ({**g_all, 'n': 0, 'a': {'reviewed': 0, 'silent_errors': 0, 'flagged_errors': 0}},),
    }
    zero_val = strip_map(rel.render_set_d_ab_ru(zero_all))['Çift okuma işareti (A / B tabanı)']
    assert rel.UNDEFINED in zero_val


def test_historical_wheel_and_gif_records_not_attributed_to_post_audit_tree():
    old_hash = 'bec4761f0d169c4873bd9201588966576c913106181c3bb3544cf0eac6f4e48c'
    first_rebuild_hash = 'c8dbc6e1c5889e7cfde46288a738fa676f393e97d0a8bab74e7401ae470f6883'
    new_hash = '739623d350a223dbfc274f31f0bd8e3eb1b485031a7cf07ca888921ab2527fd0'
    dockerfile = (ROOT / 'Dockerfile.demo').read_text(encoding='utf-8')
    demo_release = (ROOT / 'docs' / 'demo_release.md').read_text(encoding='utf-8')
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')

    # Pin was updated on 6 Dec 2026: old historical hash is absent, new hash is pinned
    assert old_hash not in dockerfile and first_rebuild_hash not in dockerfile and new_hash in dockerfile

    # docs/demo_release.md preserves 29 Nov verification scoped to e8305095 + old_hash,
    # and adds the 6 Dec rebuild record naming the new hash
    assert 'no wheel or container input changed' not in demo_release
    assert 'e8305095' in demo_release and old_hash in demo_release
    assert '## Rebuild (6 Dec 2026)' in demo_release and new_hash in demo_release
    # the first post-audit rebuild (c5d74bc) stays as a historical record
    assert '## First post-audit rebuild (6 Dec 2026, commit `c5d74bc`)' in demo_release
    assert first_rebuild_hash in demo_release

    # README.md scopes the updated 6 Dec synthetic walkthrough GIF honestly (synthetic sample data +
    # pre-written vs live local model), does not claim the 29 Nov record covers the current tree,
    # summarizes the 6 Dec container check, and leaves hashes and the 29 Nov record in docs/demo_release.md
    assert 'from the current code' not in readme
    assert 'no wheel or container input changed' not in readme
    assert 'before the post-audit updates' not in readme
    assert 'isolated synthetic sample data' in readme and 'pre-written sample extractions' in readme
    assert 'e8305095' not in readme and old_hash not in readme and '245/245' not in readme
    assert new_hash not in readme and first_rebuild_hash not in readme
    assert '6 Dec 2026' in readme and '4/4 incomplete or invalid start configurations refused, 47/47 HTTP checks' in readme
    assert 'docs/demo_release.md' in readme
