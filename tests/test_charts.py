"""kap_triage/analysis/prices.py, kap_triage/web/charts.py: the checks of the v1 self-test in price_chart.py, on made-up data (no network, no real data)."""

from datetime import datetime, timedelta
from kap_triage.analysis.prices import INDEX
from kap_triage.web.charts import AFTER, big_jump, chart_for_state, chart_html, rebase, svg, window


def test_price_chart():
    import duckdb
    from datetime import date

    con = duckdb.connect()
    con.execute('CREATE TABLE daily_bars (symbol VARCHAR, date DATE, close DOUBLE)')
    con.execute('CREATE TABLE disclosures (symbol VARCHAR, published_at TIMESTAMP)')
    days = [
        date(2026, 9, 1) + timedelta(days=i) for i in range(40) if (date(2026, 9, 1) + timedelta(days=i)).weekday() < 5
    ]
    rows = [('AAA', d, 100 + i) for i, d in enumerate(days)] + [(INDEX, d, 1000 + i) for i, d in enumerate(days)]
    con.executemany('INSERT INTO daily_bars VALUES (?,?,?)', rows)
    stock = [(d, 100 + i) for i, d in enumerate(days)]
    pts, mi, base = window(stock, date(2026, 9, 15))
    assert (
        pts[mi][0] == date(2026, 9, 15)
        and base == stock[days.index(date(2026, 9, 15)) - 1][1]
        and len(pts) == mi + AFTER + 1
    )
    assert window(stock, date(2027, 1, 1)) is None
    s = svg(rebase(pts, base), rebase(pts, base), mi)
    assert s.startswith('<svg') and s.count('<polyline') == 2 and 'var(--amber)' in s and '<script' not in s
    assert svg([(1, 100), (2, 101)], [], None) == ''
    h = chart_html(con, 'AAA', datetime(2026, 9, 15, 19, 0))  # after 18:00 -> reaction next trading day
    assert '<figure class="chart">' in h and 'Tepki günü (16 Eyl)' in h and 'tepki günü 2026-09-16' in h
    assert '<b>AAA</b> +' in h and 'class="chart-key index"' in h
    assert chart_html(con, 'ZZZ', datetime(2026, 9, 15, 10)) == ''
    h2 = chart_html(con, 'AAA', None, marks=[date(2026, 10, 5)])
    assert 'son 29 işlem günü' in h2 and 'turuncu çentik' in h2 and 'Son ortak gün: 9 Eki 2026' in h2
    assert big_jump([(1, 100), (2, 130)]) and not big_jump([(1, 100), (2, 109)])
    assert chart_for_state({'intent': 'search', 'symbol': 'AAA'}) == ''


def test_overview_chart_common_base_missing_index_and_empty():
    import duckdb
    from datetime import date
    from kap_triage.web.charts import overview_chart_for_item, overview_chart_html, overview_series

    con = duckdb.connect()
    con.execute('CREATE TABLE daily_bars (symbol VARCHAR, date DATE, close DOUBLE)')
    days = [
        date(2026, 9, 1) + timedelta(days=i) for i in range(40) if (date(2026, 9, 1) + timedelta(days=i)).weekday() < 5
    ]
    # Drop XU100 bars in the middle and at the end of the plotted window.
    gap_day = days[12]
    last_stock_day = date(2026, 9, 29)
    stock_rows = [('SVN1', d, 100.0 + i * 2) for i, d in enumerate(days)]
    index_rows = [(INDEX, d, 1000.0 + i * 5) for i, d in enumerate(days) if d not in (gap_day, last_stock_day)]
    con.executemany('INSERT INTO daily_bars VALUES (?,?,?)', stock_rows + index_rows)

    pub = datetime(2026, 9, 15, 9, 15)
    stock = [(d, c) for _, d, c in stock_rows]
    index = [(d, c) for _, d, c in index_rows]
    data = overview_series(stock, index, pub)
    assert data['status'] == 'ok'
    assert data['base_day'] == date(2026, 9, 14) and data['reaction_day'] == date(2026, 9, 15)
    assert data['stock'][-1][0] == last_stock_day and data['last_common'] == date(2026, 9, 28)
    assert len(data['index_segments']) == 2  # gap_day splits XU100 into two segments

    html_fig, note = overview_chart_html(con, 'SVN1', pub)
    assert note == '' and '<svg class="price-svg"' in html_fig and '<script' not in html_fig
    assert html_fig.count('<polyline') == 3  # 2 XU100 segments + 1 stock line
    assert 'Tarih ve endeks değerleri tablosu' in html_fig and 'nedensellik iddiası değildir' in html_fig
    assert '14 Eyl 2026 = 100' in html_fig
    assert '<div class="chart-brief">' in html_fig and 'class="chart-key index"' in html_fig
    assert 'Ortak baz:' in html_fig and 'Tepki günü (15 Eyl)' in html_fig
    assert 'viewBox="0 0 640 246"' in html_fig and 'y="14" text-anchor=' in html_fig
    assert 'stroke="var(--price-stock,var(--accent))"' in html_fig
    assert 'stroke="var(--price-index,var(--muted))" stroke-width="1.8" stroke-dasharray="5 3"' in html_fig
    assert '<td>2026-09-29</td><td class="n">118,6</td><td class="n">—</td><td class="n">—</td>' in html_fig
    assert '14 Eyl–28 Eyl kapanış değişimi' in html_fig

    # Missing common base date -> explicit empty state
    no_base = overview_series(stock, [(d, c) for d, c in index if d != date(2026, 9, 14)], pub)
    assert no_base['status'] == 'no_common_base'
    # Insufficient common points (<3)
    few = overview_series(stock, [(date(2026, 9, 14), 1000.0), (date(2026, 9, 15), 1005.0)], pub)
    assert few['status'] == 'insufficient_common'
    # Split jump warning
    jump_stock = [(d, 100.0 if d < date(2026, 9, 15) else 150.0) for d in days]
    jump_data = overview_series(jump_stock, index, pub)
    assert jump_data['status'] == 'ok' and jump_data['split_jump']
    # Missing DB handled cleanly
    empty_html, err_note = overview_chart_for_item(
        {'symbol': 'SVN1', 'published_at': '2026-09-15 09:15:00'}, db='/nonexistent.duckdb'
    )
    assert empty_html == '' and 'veritabanı' in err_note.lower()


def test_chart_html_matching_sessions_and_missing_data():
    import duckdb
    from datetime import date

    con = duckdb.connect()
    con.execute('CREATE TABLE daily_bars (symbol VARCHAR, date DATE, close DOUBLE)')
    days = [
        date(2026, 9, 1) + timedelta(days=i) for i in range(40) if (date(2026, 9, 1) + timedelta(days=i)).weekday() < 5
    ]
    # Stock jumps +100% on the very last day where XU100 is missing; gap in the middle too.
    # Caption must compare BOTH series on the exact same common start & end sessions (not the missing last day).
    pub = datetime(2026, 9, 15, 9, 15)  # reaction_day = 2026-09-15, base_day = 2026-09-14
    r_idx = days.index(date(2026, 9, 15))
    win_days = days[max(0, r_idx - 10) : r_idx + 11]
    gap_day = win_days[12]
    missing_end = win_days[-1]
    expected_last_common = win_days[-2]

    stock_rows = []
    for d in days:
        if d == date(2026, 9, 14):
            c = 100.0
        elif d == expected_last_common:
            c = 110.0  # +10.0% at common end session
        elif d == missing_end:
            c = 180.0  # +80.0% on day XU100 is missing -> must NOT be shown against earlier XU100
        else:
            c = 105.0
        stock_rows.append(('AAA', d, c))
    index_rows = [
        (INDEX, d, 1000.0 if d == date(2026, 9, 14) else 1040.0) for d in days if d not in (gap_day, missing_end)
    ]
    con.executemany('INSERT INTO daily_bars VALUES (?,?,?)', stock_rows + index_rows)

    fig = chart_html(con, 'AAA', pub)
    assert '<b>AAA</b> +10,0%' in fig and '<b>AAA</b> +80,0%' not in fig
    assert '<b>XU100</b> +4,0%' in fig
    assert 'eksik XU100 seansı var' in fig and 'Son ortak gün: 28 Eyl 2026' in fig
    assert fig.count('<polyline') == 3  # 2 broken XU100 segments + 1 stock line

    # Missing XU100 on the base session -> explicit missing-data notice (never silent mismatch)
    con.execute('DELETE FROM daily_bars WHERE symbol=? AND date=?', [INDEX, date(2026, 9, 14)])
    fig_no_base = chart_html(con, 'AAA', pub)
    assert '<figure class="chart">' in fig_no_base and 'eksik' in fig_no_base and '<svg' not in fig_no_base

    # Reaction day at the very first stock bar (no pre-reaction close) -> explicit missing-data notice
    fig_first = chart_html(con, 'AAA', datetime.combine(days[0], datetime.min.time()).replace(hour=10))
    assert '<figure class="chart">' in fig_first and 'eksik' in fig_first and '<svg' not in fig_first

    # None day in chart_for_state never crashes
    assert chart_for_state({'intent': 'why_moved', 'symbol': 'AAA', 'day': None}) == ''

    # Reaction day follows XU100 sessions (matching morning.py); missing stock bar on reaction day must NOT shift to next session
    from kap_triage.web.charts import overview_chart_html, overview_series

    con2 = duckdb.connect()
    con2.execute('CREATE TABLE daily_bars (symbol VARCHAR, date DATE, close DOUBLE)')
    full_idx = [(INDEX, d, 1000.0 + i) for i, d in enumerate(days)]
    stock_no_rx = [('BBB', d, 100.0 + i) for i, d in enumerate(days) if d != date(2026, 9, 15)]
    con2.executemany('INSERT INTO daily_bars VALUES (?,?,?)', full_idx + stock_no_rx)

    ov_missing_rx = overview_series([(d, c) for _, d, c in stock_no_rx], [(d, c) for _, d, c in full_idx], pub)
    assert ov_missing_rx == {'status': 'no_reaction_bar', 'reaction_day': date(2026, 9, 15)}
    ov_html, ov_note = overview_chart_html(con2, 'BBB', pub)
    assert ov_html == '' and '15 Eyl 2026' in ov_note and '16 Eyl' not in ov_note
    ch_missing_rx = chart_html(con2, 'BBB', pub)
    assert (
        '2026-09-15' in ch_missing_rx
        and 'eksik' in ch_missing_rx
        and '2026-09-16' not in ch_missing_rx
        and '<svg' not in ch_missing_rx
    )

    # Missing stock close on pre-reaction XU100 session (2026-09-14) -> no_common_base / explicit missing base
    stock_no_base = [('CCC', d, 100.0 + i) for i, d in enumerate(days) if d != date(2026, 9, 14)]
    con2.executemany('INSERT INTO daily_bars VALUES (?,?,?)', stock_no_base)
    ov_missing_base = overview_series([(d, c) for _, d, c in stock_no_base], [(d, c) for _, d, c in full_idx], pub)
    assert ov_missing_base['status'] == 'no_common_base' and ov_missing_base['reaction_day'] == date(2026, 9, 15)
    ch_missing_base = chart_html(con2, 'CCC', pub)
    assert '2026-09-14' in ch_missing_base and 'eksik' in ch_missing_base and '<svg' not in ch_missing_base

    con2.close()
    con.close()
