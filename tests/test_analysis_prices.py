"""kap_triage/analysis/prices.py: the checks of the v1 self-test in price_moves.py, on made-up data (no network, no real data)."""

from datetime import date, datetime, timedelta
import duckdb
from kap_triage.analysis.prices import (
    INDEX,
    Z_ABNORMAL,
    abnormal,
    daily_returns,
    disclosures_before,
    event_reaction,
    reaction_day,
    scan,
)


def test_price_moves():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(80)]
    idx = [(d, 100.0) for d in days]
    stock, price = [], 10.0
    for i, d in enumerate(days):
        price *= 1.01 if i % 2 else 0.99
        if i == 70:
            price *= 1.08  # abnormal day
        if i == 75:
            price *= 0.5  # split
        stock.append((d, price))
    series = {INDEX: idx, 'AAA': stock}
    market = daily_returns(idx)
    ar = abnormal(daily_returns(stock), market)

    assert reaction_day(datetime(2026, 1, 5, 17, 59), days) == date(2026, 1, 5)
    assert reaction_day(datetime(2026, 1, 5, 18, 0), days) == date(2026, 1, 6)
    assert reaction_day(datetime(2026, 12, 1, 9), days) is None

    moves, splits = scan(series, days[70])
    assert len(moves) == 1 and moves[0]['symbol'] == 'AAA' and moves[0]['z'] > Z_ABNORMAL and splits == 0
    moves, splits = scan(series, days[75])
    assert moves == [] and splits == 1
    assert scan(series, days[71])[0] == []

    out = event_reaction(ar, days, datetime.combine(days[69], datetime.min.time()).replace(hour=19))
    assert out['status'] == 'ok' and out['t0'] == str(days[70]) and out['car_days'] == 3 and not out['possible_split']
    out = event_reaction(ar, days, datetime.combine(days[74], datetime.min.time()).replace(hour=19))
    assert out['possible_split']
    out = event_reaction(ar, days, datetime.combine(days[10], datetime.min.time()).replace(hour=9))
    assert out['status'] == 'short_history' and out['z0'] is None

    con = duckdb.connect()
    con.execute('CREATE TABLE disclosures (news_id BIGINT, kap_url VARCHAR, symbol VARCHAR, published_at TIMESTAMP)')
    con.executemany(
        'INSERT INTO disclosures VALUES (?,?,?,?)',
        [
            (1, 'u1', 'AAA', datetime(2026, 3, 9, 19, 0)),
            (2, 'u2', 'AAA', datetime(2026, 3, 11, 18, 30)),
            (3, 'u3', 'AAA', datetime(2026, 3, 1, 9, 0)),
            (4, 'u4', 'BBB', datetime(2026, 3, 10, 9, 0)),
        ],
    )
    assert [x['news_id'] for x in disclosures_before(con, 'AAA', date(2026, 3, 11))] == ['1']
    con.close()


def test_abnormal_requires_matching_start_and_end_sessions():
    d1, d2, d3, d4 = date(2026, 3, 2), date(2026, 3, 3), date(2026, 3, 4), date(2026, 3, 5)
    # Stock missing d2: its d3 return spans d1->d3 while XU100 d3 return spans d2->d3 -> must NOT be compared
    idx = [(d1, 100.0), (d2, 102.0), (d3, 105.0), (d4, 106.05)]
    stock_gap = [(d1, 10.0), (d3, 11.0), (d4, 11.55)]
    ar = abnormal(daily_returns(stock_gap), daily_returns(idx))
    assert d3 not in ar and d4 in ar
    assert abs(ar[d4][1] - 0.05) < 1e-9 and abs(ar[d4][0] - (0.05 - 0.01)) < 1e-9
    # Event reaction on mismatched session d3 reports missing bar instead of a corrupted return
    rx = event_reaction(ar, [d1, d2, d3, d4], datetime(2026, 3, 4, 10, 0))
    assert rx == {'status': 'no_bar', 't0': str(d3)}

    # Reverse: XU100 missing d2 -> d3 excluded, d4 included
    idx_gap = [(d1, 100.0), (d3, 105.0), (d4, 106.05)]
    stock_full = [(d1, 10.0), (d2, 10.5), (d3, 11.0), (d4, 11.55)]
    ar_rev = abnormal(daily_returns(stock_full), daily_returns(idx_gap))
    assert d3 not in ar_rev and d4 in ar_rev

    # Non-positive closes are skipped cleanly without ZeroDivisionError
    bad_ret = daily_returns([(d1, 0.0), (d2, 10.0), (d3, 11.0)])
    assert d2 not in bad_ret and d3 in bad_ret and abs(bad_ret[d3] - 0.10) < 1e-9
