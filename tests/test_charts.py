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
    assert '<figure class="chart">' in h and 'tepki günü 2026-09-16)' in h and '))' not in h and 'AAA +' in h
    assert chart_html(con, 'ZZZ', datetime(2026, 9, 15, 10)) == ''
    h2 = chart_html(con, 'AAA', None, marks=[date(2026, 10, 5)])
    assert 'son 29 işlem günü' in h2 and 'turuncu çentik' in h2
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
    # Drop one XU100 bar in the middle and the very last XU100 bar to verify broken polyline + common last date
    gap_day = days[12]
    last_stock_day = days[-1]
    stock_rows = [('SVN1', d, 100.0 + i * 2) for i, d in enumerate(days)]
    index_rows = [(INDEX, d, 1000.0 + i * 5) for i, d in enumerate(days) if d not in (gap_day, last_stock_day)]
    con.executemany('INSERT INTO daily_bars VALUES (?,?,?)', stock_rows + index_rows)

    pub = datetime(2026, 9, 15, 9, 15)
    stock = [(d, c) for _, d, c in stock_rows]
    index = [(d, c) for _, d, c in index_rows]
    data = overview_series(stock, index, pub)
    assert data['status'] == 'ok'
    assert data['base_day'] == date(2026, 9, 14) and data['reaction_day'] == date(2026, 9, 15)
    assert data['last_common'] != last_stock_day and data['last_common'] in data['index_map']
    assert len(data['index_segments']) == 2  # gap_day splits XU100 into two segments

    html_fig, note = overview_chart_html(con, 'SVN1', pub)
    assert note == '' and '<svg class="price-svg"' in html_fig and '<script' not in html_fig
    assert html_fig.count('<polyline') == 3  # 2 XU100 segments + 1 stock line
    assert 'Tarih ve endeks değerleri tablosu' in html_fig and 'nedensellik iddiası değildir' in html_fig
    assert '14 Eyl 2026 = 100' in html_fig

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
