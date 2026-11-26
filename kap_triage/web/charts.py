"""Small inline SVG price chart for the panel: stock vs XU100 around a disclosure.

Both series are rebased to 100 at the last close before the reaction day (the first trading day the
market could react, price_moves.reaction_day), so the gap between the lines is the move against the
index. Display only: no new measurement, no JavaScript, no external file; colours come from the
panel's CSS variables. Prices are unadjusted; a daily move above the split threshold is flagged.

Usage:
"""

from datetime import datetime, timedelta

from kap_triage.analysis.prices import INDEX, SPLIT_JUMP, load_closes, reaction_day
from kap_triage.settings import settings

DB_PATH = settings.path('kap.duckdb')
W, H, PAD = 360, 120, 10
BEFORE, AFTER = 10, 10  # trading days around the reaction day
RECENT = 30  # trading days for a company chart without one disclosure


def tr_pct(x):
    return ('+' if x >= 0 else '') + f'{x:.1f}'.replace('.', ',') + '%'


def rebase(points, base_close):
    return [(d, c / base_close * 100) for d, c in points]


def window(stock, mark_day, before=BEFORE, after=AFTER):
    """(points, index of the mark, base close) around the first trading day >= mark_day; None if no bar."""
    days = [d for d, _ in stock]
    later = [i for i, d in enumerate(days) if d >= mark_day]
    if not later:
        return None
    i = later[0]
    lo = max(0, i - before)
    base = stock[i - 1][1] if i > 0 else stock[i][1]
    return stock[lo : i + after + 1], i - lo, base


def svg(stock, index, mark_i=None):
    """Two rebased series on the stock's trading days; mark_i = position of the reaction day."""
    if len(stock) < 3:
        return ''
    idx = dict(index)
    lo = min(min(v for _, v in stock), min((idx[d] for d, _ in stock if d in idx), default=100))
    hi = max(max(v for _, v in stock), max((idx[d] for d, _ in stock if d in idx), default=100))
    if hi - lo < 1e-9:
        hi, lo = hi + 1, lo - 1
    n = len(stock)
    x = lambda i: PAD + i * (W - 2 * PAD) / (n - 1)
    y = lambda v: PAD + (hi - v) * (H - 2 * PAD) / (hi - lo)
    pts = lambda series: ' '.join(f'{x(i):.1f},{y(v):.1f}' for i, v in series)
    s_line = pts(list(enumerate(v for _, v in stock)))
    segments, cur = [], []
    for i, (d, _) in enumerate(stock):
        if d in idx:
            cur.append((i, idx[d]))
        elif cur:
            segments.append(cur)
            cur = []
    if cur:
        segments.append(cur)
    parts = [
        f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Hisse ve XU100, bildirim öncesine göre">',
        f'<line x1="{PAD}" x2="{W - PAD}" y1="{y(100):.1f}" y2="{y(100):.1f}" style="stroke:var(--line);stroke-width:1"/>',
    ]
    if mark_i is not None:
        parts.append(
            f'<line x1="{x(mark_i):.1f}" x2="{x(mark_i):.1f}" y1="{PAD}" y2="{H - PAD}" '
            'style="stroke:var(--amber);stroke-width:1.5;stroke-dasharray:3 3"/>'
        )
    for seg in segments:
        if len(seg) >= 2:
            parts.append(
                f'<polyline points="{pts(seg)}" style="fill:none;stroke:var(--muted);stroke-width:1.5;stroke-dasharray:5 3"/>'
            )
        else:
            i, v = seg[0]
            parts.append(f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="2.2" style="fill:var(--muted)"/>')
    parts.append(f'<polyline points="{s_line}" style="fill:none;stroke:var(--accent);stroke-width:2.2"/>')
    parts.append('</svg>')
    return ''.join(parts)


def big_jump(points):
    return any(abs(c / p - 1) > SPLIT_JUMP for (_, p), (_, c) in zip(points, points[1:]))


OW, OH = 640, 236
OPAD_L, OPAD_R, OPAD_T, OPAD_B = 46, 18, 22, 34


def _short_date(d):
    months = ('Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara')
    return f'{d.day} {months[d.month - 1]}'


def _full_date(d):
    months = ('Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara')
    return f'{d.day} {months[d.month - 1]} {d.year}'


def overview_series(stock, index, published_at):
    """Build common-base rebased stock & XU100 series around published_at; breaks XU100 on missing dates."""
    if len(stock) < 3 or not index:
        return {'status': 'no_bars'}
    idx_map = {d: c for d, c in index if c is not None and c > 0}
    index_days = [d for d, c in index if c is not None and c > 0]
    if not index_days:
        return {'status': 'no_bars'}
    r = reaction_day(published_at, index_days)
    if r is None:
        return {'status': 'no_window', 'reaction_day': None}
    w = window(stock, r)
    if not w or w[0][w[1]][0] != r:
        return {'status': 'no_reaction_bar', 'reaction_day': r}
    pts, mark_i, _ = w
    r_idx = index_days.index(r)
    if mark_i <= 0 or r_idx <= 0:
        return {'status': 'no_common_base', 'reaction_day': r}
    base_day, base_stock = pts[mark_i - 1]
    if base_day != index_days[r_idx - 1]:
        return {'status': 'no_common_base', 'reaction_day': r, 'base_day': base_day}
    base_idx = idx_map.get(base_day)
    if not base_stock or base_stock <= 0 or not base_idx or base_idx <= 0:
        return {'status': 'no_common_base', 'reaction_day': r, 'base_day': base_day}
    s = rebase(pts, base_stock)
    s_map = dict(s)
    idx_rebased = {d: idx_map[d] / base_idx * 100 for d, _ in pts if d in idx_map and idx_map[d] > 0}
    common_days = [d for d, _ in pts if d in idx_rebased]
    if len(common_days) < 3:
        return {'status': 'insufficient_common', 'reaction_day': r, 'base_day': base_day}
    segments, cur = [], []
    for i, (d, _) in enumerate(pts):
        if d in idx_rebased:
            cur.append((i, idx_rebased[d]))
        elif cur:
            segments.append(cur)
            cur = []
    if cur:
        segments.append(cur)
    last_common = common_days[-1]
    return {
        'status': 'ok',
        'pts': pts,
        'stock': s,
        'index_map': idx_rebased,
        'index_segments': segments,
        'mark_i': mark_i,
        'reaction_day': r,
        'base_day': base_day,
        'last_common': last_common,
        'stock_ret': s_map[last_common] - 100,
        'index_ret': idx_rebased[last_common] - 100,
        'split_jump': big_jump(pts),
    }


def overview_svg(symbol, data):
    """Labeled inline SVG for stock vs XU100 on the same pre-reaction base date, with broken XU100 gaps."""
    from html import escape as e

    s = data['stock']
    idx_map = data['index_map']
    mark_i = data['mark_i']
    vals = [v for _, v in s] + list(idx_map.values()) + [100.0]
    lo, hi = min(vals), max(vals)
    if hi - lo < 1e-9:
        hi, lo = hi + 1.0, lo - 1.0
    pad_v = (hi - lo) * 0.08
    lo, hi = lo - pad_v, hi + pad_v
    n = len(s)
    x = lambda i: OPAD_L + i * (OW - OPAD_L - OPAD_R) / (n - 1)
    y = lambda v: OPAD_T + (hi - v) * (OH - OPAD_T - OPAD_B) / (hi - lo)
    pts_str = lambda seq: ' '.join(f'{x(i):.1f},{y(v):.1f}' for i, v in seq)

    parts = [
        f'<svg class="price-svg" viewBox="0 0 {OW} {OH}" role="img" '
        f'aria-label="{e(symbol)} ve XU100 tepki grafiği ({_full_date(data["base_day"])} = 100)">',
    ]
    for tick in (hi - pad_v, 100.0, lo + pad_v):
        yy = y(tick)
        is_base = abs(tick - 100.0) < 1e-6
        stroke_style = (
            'stroke:var(--line);stroke-width:1.4'
            if is_base
            else 'stroke:var(--line);stroke-width:1;stroke-dasharray:3 4'
        )
        parts.append(f'<line x1="{OPAD_L}" x2="{OW - OPAD_R}" y1="{yy:.1f}" y2="{yy:.1f}" style="{stroke_style}"/>')
        parts.append(
            f'<text x="{OPAD_L - 6}" y="{yy + 4:.1f}" text-anchor="end" '
            f'style="fill:var(--muted);font-size:11px">{tick:.0f}</text>'
        )
    mx = x(mark_i)
    parts.append(
        f'<line x1="{mx:.1f}" x2="{mx:.1f}" y1="{OPAD_T}" y2="{OH - OPAD_B}" '
        'style="stroke:var(--amber);stroke-width:1.6;stroke-dasharray:4 3"/>'
    )
    lbl_anchor = 'start' if mx < OW - 110 else 'end'
    lbl_dx = 5 if lbl_anchor == 'start' else -5
    parts.append(
        f'<text x="{mx + lbl_dx:.1f}" y="{OPAD_T + 11}" text-anchor="{lbl_anchor}" '
        f'style="fill:var(--amber);font-size:11px;font-weight:600">Tepki günü ({e(_short_date(data["reaction_day"]))})</text>'
    )
    for seg in data['index_segments']:
        if len(seg) >= 2:
            parts.append(
                f'<polyline points="{pts_str(seg)}" '
                'style="fill:none;stroke:var(--muted);stroke-width:1.8;stroke-dasharray:5 3"/>'
            )
        else:
            i, v = seg[0]
            parts.append(f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="2.5" style="fill:var(--muted)"/>')
    parts.append(
        f'<polyline points="{pts_str(list(enumerate(v for _, v in s)))}" '
        'style="fill:none;stroke:var(--accent);stroke-width:2.4"/>'
    )
    # X-axis labels: start, reaction day, end
    x_ticks = [(0, _short_date(s[0][0]), 'start'), (n - 1, _short_date(s[-1][0]), 'end')]
    if 1 < mark_i < n - 2:
        x_ticks.insert(1, (mark_i, _short_date(s[mark_i][0]), 'middle'))
    for i, text, anchor in x_ticks:
        parts.append(
            f'<text x="{x(i):.1f}" y="{OH - 10}" text-anchor="{anchor}" '
            f'style="fill:var(--muted);font-size:11px">{e(text)}</text>'
        )
    parts.append('</svg>')
    return ''.join(parts)


def overview_chart_html(con, symbol, published_at):
    """Labeled stock vs XU100 figure + accessible value table for /genel, or (empty, status message)."""
    from html import escape as e

    start, end = published_at.date() - timedelta(days=40), published_at.date() + timedelta(days=40)
    series = load_closes(con, start, end, [symbol])
    data = overview_series(series.get(symbol, []), series.get(INDEX, []), published_at)
    st = data['status']
    if st == 'no_bars':
        return '', 'Bu bildirim için fiyat veya XU100 kapanış verisi bulunamadı.'
    if st == 'no_window':
        return '', 'Bildirim sonrası tepki günü henüz oluşmamış; fiyat grafiği üretilemedi.'
    if st == 'no_reaction_bar':
        return '', f'Tepki günü ({_full_date(data["reaction_day"])}) için hisse kapanış verisi bulunamadı.'
    if st == 'no_common_base':
        return '', 'Tepki öncesi kapanışta hisse ve XU100 için ortak taban tarihi bulunamadı.'
    if st == 'insufficient_common':
        return '', 'Hisse ve XU100 için yeterli ortak işlem günü bulunamadı.'

    svg_html = overview_svg(symbol, data)
    idx_map = data['index_map']
    rows = []
    for d, sv in data['stock']:
        iv = idx_map.get(d)
        sv_s = f'{sv:.1f}'.replace('.', ',')
        iv_s = f'{iv:.1f}'.replace('.', ',') if iv is not None else '—'
        diff_s = f'{sv - iv:+.1f}'.replace('.', ',') if iv is not None else '—'
        rows.append(f'<tr><td>{e(str(d))}</td><td class="n">{sv_s}</td><td class="n">{iv_s}</td><td class="n">{diff_s}</td></tr>')
    split_note = (
        '<p class="split-warn"><b>Uyarı:</b> Kapanışlarda olası bölünme veya bedelsiz kaynaklı yüksek sıçrama var; '
        'grafiği yorumlarken dikkat edin.</p>'
        if data['split_jump']
        else ''
    )
    cap = (
        f'<span class="k s">━</span> <b>{e(symbol)}</b> {tr_pct(data["stock_ret"])} · '
        f'<span class="k i">┅</span> <b>XU100</b> {tr_pct(data["index_ret"])} '
        f'(son ortak işlem günü: {e(_full_date(data["last_common"]))}; '
        f'taban: {e(_full_date(data["base_day"]))} = 100; tepki günü: {e(_full_date(data["reaction_day"]))}). '
        'Kapanış hareketi ile bildirim arasında nedensellik iddiası değildir.'
    )
    tbl = (
        '<details class="chart-table"><summary>Tarih ve endeks değerleri tablosu</summary>'
        '<div class="scroll"><table class="t"><tr><th>Tarih</th>'
        f'<th class="n">{e(symbol)} (100 tabanlı)</th><th class="n">XU100 (100 tabanlı)</th>'
        f'<th class="n">Fark (puan)</th></tr>{"".join(rows)}</table></div></details>'
    )
    return f'<figure class="chart price-panel">{svg_html}<figcaption class="muted">{cap}</figcaption>{split_note}{tbl}</figure>', ''


def overview_chart_for_item(item, db=None):
    """(figure_html, note) for one selected disclosure on /genel using a single read-only DuckDB connection."""
    import os
    import duckdb

    path = DB_PATH if db is None else db
    if not item or not os.path.exists(path):
        return '', 'Fiyat veritabanı bulunamadı; grafik yalnızca fiyat verisi mevcutken gösterilir.'
    try:
        published_at = datetime.fromisoformat(str(item['published_at']))
    except Exception:
        return '', 'Bildirim tarihi okunamadığı için fiyat grafiği açılamadı.'
    try:
        con = duckdb.connect(path, read_only=True)
        try:
            return overview_chart_html(con, item['symbol'], published_at)
        finally:
            con.close()
    except Exception:
        return '', 'Fiyat veritabanına şu an erişilemedi; bildirim kartları kayıtlı listeden gösteriliyor.'


def chart_html(con, symbol, published_at=None, marks=()):
    """Figure around a disclosure (published_at) or over the last RECENT trading days (with marks)."""
    from html import escape as e

    if published_at is not None:
        start, end = published_at.date() - timedelta(days=40), published_at.date() + timedelta(days=40)
    else:
        last = con.execute('SELECT max(date) FROM daily_bars WHERE symbol=?', [symbol]).fetchall()[0][0]
        if last is None:
            return ''
        start, end = last - timedelta(days=RECENT * 2), last
    series = load_closes(con, start, end, [symbol])
    stock, index = series.get(symbol, []), series.get(INDEX, [])
    if len(stock) < 3:
        return ''
    idx_map = {d: c for d, c in index if c is not None and c > 0}
    index_days = [d for d, c in index if c is not None and c > 0]
    if published_at is not None:
        if not index_days:
            return (
                f'<figure class="chart"><figcaption class="muted">{e(symbol)} ile XU100 karşılaştırması yapılamadı: '
                'XU100 seans verisi eksik.</figcaption></figure>'
            )
        r = reaction_day(published_at, index_days)
        if r is None:
            return ''
        w = window(stock, r)
        if not w or w[0][w[1]][0] != r:
            return (
                f'<figure class="chart"><figcaption class="muted">{e(symbol)} için tepki günü ({e(str(r))}) '
                'kapanış verisi eksik.</figcaption></figure>'
            )
        pts, mark_i, base = w
        r_idx = index_days.index(r)
        if mark_i <= 0 or r_idx <= 0:
            return (
                f'<figure class="chart"><figcaption class="muted">{e(symbol)} ile XU100 karşılaştırması yapılamadı: '
                'tepki öncesi ortak başlangıç seansı verisi eksik.</figcaption></figure>'
            )
        base_day = pts[mark_i - 1][0]
        if base_day != index_days[r_idx - 1]:
            return (
                f'<figure class="chart"><figcaption class="muted">{e(symbol)} ile XU100 karşılaştırması yapılamadı: '
                f'başlangıç seansı ({e(str(index_days[r_idx - 1]))}) verisi eksik.</figcaption></figure>'
            )
        cap = f'bildirimden önceki kapanış = 100 · turuncu çizgi: tepki günü {r}'
    else:
        pts, mark_i = stock[-RECENT:], None
        base_day, base = pts[0]
        cap = f'son {len(pts)} işlem günü, ilk gün = 100'
    ib = idx_map.get(base_day)
    if not base or base <= 0 or not ib:
        return (
            f'<figure class="chart"><figcaption class="muted">{e(symbol)} ile XU100 karşılaştırması yapılamadı: '
            f'başlangıç seansı ({e(str(base_day))}) verisi eksik.</figcaption></figure>'
        )
    s = rebase(pts, base)
    s_map = dict(s)
    ix = rebase([(d, idx_map[d]) for d, _ in pts if d in idx_map], ib)
    ix_map = dict(ix)
    common_days = [d for d, _ in pts if d in ix_map]
    if len(common_days) < 2:
        return (
            f'<figure class="chart"><figcaption class="muted">{e(symbol)} ile XU100 karşılaştırması yapılamadı: '
            'ortak işlem seansı verisi eksik.</figcaption></figure>'
        )
    last_common = common_days[-1]
    if len(common_days) < len(pts):
        cap += f' · eksik XU100 seansı var, ortak bitiş {last_common}'
    out = svg(s, ix, mark_i)
    if marks:
        days = [d for d, _ in pts]
        xs = [days.index(d) for d in marks if d in days]
        if xs:  # small ticks for the company's disclosures in the window
            ticks = ''.join(
                f'<line x1="{PAD + i * (W - 2 * PAD) / (len(days) - 1):.1f}" x2="{PAD + i * (W - 2 * PAD) / (len(days) - 1):.1f}" '
                f'y1="{H - PAD}" y2="{H - 2}" style="stroke:var(--amber);stroke-width:2"/>'
                for i in xs
            )
            out = out.replace('</svg>', ticks + '</svg>')
            cap += ' · turuncu çentik: yeni iş ilişkisi bildirimi'
    warn = (
        ' Fiyatlarda bölünme/bedelsiz olabilecek büyük bir sıçrama var; grafiği yorumlarken dikkat.'
        if big_jump(pts)
        else ''
    )
    return (
        f'<figure class="chart">{out}<figcaption class="muted">'
        f'<span class="k s">━</span> {e(symbol)} {tr_pct(s_map[last_common] - 100)} · <span class="k i">┅</span> XU100 '
        f'{tr_pct(ix_map[last_common] - 100)} ({e(cap)}).{e(warn)}</figcaption></figure>'
    )


def charts_for_items(items, db=DB_PATH):
    """{news_id: figure html} for morning-list items (one short read-only connection); errors -> no chart."""
    import duckdb
    import os

    if not items or not os.path.exists(db):
        return {}
    out = {}
    con = duckdb.connect(db, read_only=True)
    try:
        for it in items:
            try:
                out[it['news_id']] = chart_html(con, it['symbol'], datetime.fromisoformat(str(it['published_at'])))
            except Exception:
                out[it['news_id']] = ''
    finally:
        con.close()
    return out


def chart_for_state(state, db=DB_PATH):
    """Figure for a guided-form answer: why_moved around the day, brief over the last trading days."""
    import duckdb
    import os

    kind, sym = state.get('intent'), state.get('symbol')
    if kind not in ('why_moved', 'brief') or not sym or not os.path.exists(db):
        return ''
    con = duckdb.connect(db, read_only=True)
    try:
        if kind == 'why_moved':
            if not state.get('day'):
                return ''
            day = datetime.fromisoformat(state['day']).replace(hour=10)
            return chart_html(con, sym, day)
        marks = [
            r[0]
            for r in con.execute(
                'SELECT DISTINCT CAST(published_at AS DATE) FROM disclosures WHERE symbol=?', [sym]
            ).fetchall()
        ]
        return chart_html(con, sym, None, marks=marks)
    finally:
        con.close()
