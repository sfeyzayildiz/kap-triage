"""Regression tests for /guvenilirlik (reliability.py & reliability_data.py):
9-section research report, SVG/table accessibility, synthetic edge cases (zero, missing data,
zero denominator, overlapping points), and aggregate parity with layer-attribution CLI.
"""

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
    assert '1 / 100' in body and '10–11 / 50' in body and '17 / 20' in body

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
