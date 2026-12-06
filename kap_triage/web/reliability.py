"""Research report page (/guvenilirlik — "Analizin Arkasında — Meraklısına").

Renders all 9 published experimental analyses, rejected experiments, and methodological limits
from packaged aggregate data in reliability_data.py (zero runtime reads of data/ or evidence/,
zero JavaScript, strict CSP). Every SVG chart shares its exact underlying data with an accessible
HTML table inside <details>. CSS is scoped under .research-report; tiles_html() stays compatible
with the /genel overview preview.
"""

import html
from collections import defaultdict
from math import comb

from kap_triage.web import reliability_data as RD

e = lambda x: html.escape('' if x is None else str(x))

# Legacy exports kept for backwards compatibility with callers/tests
EXTRACTION = [(s['label'], s['k'], s['n'], s['highlight']) for s in RD.SILENT_ERROR_SETS['series']]
NO_LLM = [
    ('Repodaki en güçlü regex', 25, 100, False),
    ('Regex + tüm kod kontrolleri', 23, 100, False),
    ('Canlı sistem (LLM + kod kontrolleri)', 1, 100, True),
]
ATTACK = [(s['label'], s['before'], s['after'], s['n'], s['decision'].lower()) for s in RD.PROMPT_INJECTION['series']]
TILES = [
    ('1/100', 'sessiz hata', 'yeni 100 bildirimde (Set C); %95 üst sınır {ub}'),
    (
        '11/100',
        'insana gönderildi',
        'Set C (tek okuma + kod); Set D tüm katmanlarla tek okumada %20–22 (10–11/50), '
        'çift okuma kuralıyla %22–26 (11–13/50)',
    ),
    ('0/18', 'sessiz saldırı', 'gizli talimat cümlesi, katmanlı savunma ile'),
    (
        '11/12',
        'günün en önemlisi',
        'proje sahibinin kör seçimiyle aynı (sıralama v2); yalnız tutara göre sıralama da 12/12',
    ),
]
W, LABEL, ROW, BAR = 640, 230, 30, 14
MISSING_AGG = 'Toplu sayım mevcut değil'
UNDEFINED = 'Tanımsız'
NO_BOUND_DEV = 'güven sınırı yok (geliştirme seti)'


def upper95(k, n):
    """One-sided 95% Clopper-Pearson upper bound for k events in n trials; None if n <= 0."""
    if n is None or k is None or n <= 0:
        return None
    if k >= n:
        return 1.0
    cdf = lambda p: sum(comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k + 1))
    lo, hi = k / n, 1.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if cdf(mid) > 0.05 else (lo, mid)
    return hi


def pct(x, digits=1):
    if x is None:
        return UNDEFINED
    return f'%{x * 100:.{digits}f}'.replace('.', ',')


def fmt_num(x, digits=1):
    if x is None:
        return MISSING_AGG
    if isinstance(x, float) and x.is_integer():
        return str(int(x))
    return f'{x:.{digits}f}'.replace('.', ',')


def fmt_ratio(num, den, digits=1):
    if num is None or den is None:
        return MISSING_AGG
    if den == 0:
        return UNDEFINED
    return f'{num}/{den} ({pct(num / den, digits)})'


def x_of(v, vmax, left=LABEL, right_pad=90, width=W):
    return left + (v / vmax) * (width - left - right_pad)


def _zero_marker(x, cy, colour):
    return (
        f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{cy - 6:.1f}" y2="{cy + 6:.1f}" '
        f'stroke="{colour}" stroke-width="2"/>'
        f'<circle cx="{x:.1f}" cy="{cy:.1f}" r="3.5" fill="var(--surface)" stroke="{colour}" stroke-width="2"/>'
    )


def bars(rows, vmax, unit):
    """Horizontal bars without deceptive positive width for zero values."""
    h = ROW * len(rows) + 40
    out = [f'<svg viewBox="0 0 {W} {h}" role="img" aria-label="{e(unit)}">']
    step = 5 if vmax <= 35 else 20
    for t in range(0, int(vmax) + 1, step):
        x = x_of(t, vmax)
        out.append(
            f'<line x1="{x:.1f}" x2="{x:.1f}" y1="4" y2="{h - 34}" stroke="var(--line)" stroke-width="1"/>'
            f'<text x="{x:.1f}" y="{h - 20}" text-anchor="middle" fill="var(--muted)" font-size="11px">{t}</text>'
        )
    out.append(
        f'<text x="{x_of(vmax / 2, vmax):.1f}" y="{h - 3}" text-anchor="middle" fill="var(--muted)" font-size="11px">'
        f'{e(unit)}</text>'
    )
    for i, (label, v, ub, live, vt, tip) in enumerate(rows):
        y = 8 + i * ROW
        colour = 'var(--accent)' if live else 'var(--muted)'
        end = x_of(v, vmax)
        weight = ' font-weight="600"' if live else ''
        out.append(
            f'<g><title>{e(tip)}</title>'
            f'<text x="{LABEL - 8}" y="{y + BAR - 2}" text-anchor="end" fill="var(--ink)" font-size="12px"'
            f'{weight}>{e(label)}</text>'
        )
        if v == 0:
            out.append(_zero_marker(LABEL, y + BAR / 2, colour))
        else:
            w = end - LABEL
            out.append(f'<rect x="{LABEL}" y="{y}" width="{w:.1f}" height="{BAR}" rx="3" fill="{colour}"/>')
        if ub is not None:
            xu = x_of(ub, vmax)
            out.append(
                f'<line x1="{end:.1f}" x2="{xu:.1f}" y1="{y + BAR / 2}" y2="{y + BAR / 2}" stroke="var(--ink)" stroke-width="1.5"/>'
                f'<line x1="{xu:.1f}" x2="{xu:.1f}" y1="{y + 2}" y2="{y + BAR - 2}" stroke="var(--ink)" stroke-width="1.5"/>'
            )
            end = xu
        out.append(
            f'<text x="{end + 8:.1f}" y="{y + BAR - 2}" fill="var(--ink)" font-size="12px">{e(vt)}</text></g>'
        )
    out.append('</svg>')
    return ''.join(out)


def paired(rows):
    """Paired before/after bars per defence; zero values render as a zero marker, never a positive bar."""
    h = ROW * 2 * len(rows) + 32
    out = [f'<svg viewBox="0 0 {W} {h}" role="img" aria-label="Sessiz saldırı başarısı, savunmasız ve savunmalı">']
    for t in range(0, 101, 20):
        x = x_of(t, 100)
        out.append(
            f'<line x1="{x:.1f}" x2="{x:.1f}" y1="4" y2="{h - 24}" stroke="var(--line)" stroke-width="1"/>'
            f'<text x="{x:.1f}" y="{h - 8}" text-anchor="middle" fill="var(--muted)" font-size="11px">%{t}</text>'
        )
    for i, (label, b, a, n, dec) in enumerate(rows):
        y = 8 + i * 2 * ROW
        out.append(
            f'<text x="{LABEL - 8}" y="{y + BAR + 2}" text-anchor="end" fill="var(--ink)" font-size="12px" font-weight="600">{e(label)}</text>'
            f'<text x="{LABEL - 8}" y="{y + BAR + 17}" text-anchor="end" fill="var(--muted)" font-size="11px">{e(dec)} · n={n}</text>'
        )
        for j, (v, colour, word) in enumerate(((b, 'var(--muted)', 'savunmasız'), (a, 'var(--accent)', 'savunmalı'))):
            yy = y + j * (BAR + 4)
            pct_val = (v / n * 100) if n else 0
            end = x_of(pct_val, 100)
            out.append(f'<g><title>{e(label)}, {word}: {v}/{n} sessiz başarı</title>')
            if v == 0:
                out.append(_zero_marker(LABEL, yy + BAR / 2, colour))
                tx = LABEL + 10
            else:
                w = end - LABEL
                out.append(f'<rect x="{LABEL}" y="{yy}" width="{w:.1f}" height="{BAR}" rx="3" fill="{colour}"/>')
                tx = end + 6
            out.append(f'<text x="{tx:.1f}" y="{yy + BAR - 2}" fill="var(--ink)" font-size="12px">{v}/{n} {word}</text></g>')
    out.append('</svg>')
    return ''.join(out)


def table(head, rows, summary='Sayılar ve yöntem', extra_html=''):
    th = ''.join(f'<th>{e(h)}</th>' for h in head)
    tr = ''.join('<tr>' + ''.join(f'<td>{e(c)}</td>' for c in r) + '</tr>' for r in rows)
    return (
        f'<details class="rr-details"><summary>{e(summary)}</summary>'
        f'<div class="rr-table-wrap"><table class="t"><thead><tr>{th}</tr></thead>'
        f'<tbody>{tr}</tbody></table></div>{extra_html}</details>'
    )


def tiles_html(n=None):
    """Headline tiles used on the /genel overview preview."""
    ub_c = upper95(1, 100)
    return ''.join(
        f'<div class="tile"><b>{e(v)}</b><span>{e(k)}</span><small>{e(d.format(ub=pct(ub_c)))}</small></div>'
        for v, k, d in TILES[:n]
    )


def _card_shell(num, title, sample_badge, body_html, summary_text, meta_text, details_html, wide=False):
    cls = 'rr-card rr-wide' if wide else 'rr-card'
    return (
        f'<article class="{cls}">'
        '<div class="rr-head">'
        f'<div><span class="rr-num">{e(num)}</span><h3>{e(title)}</h3></div>'
        f'<span class="rr-pill">{e(sample_badge)}</span></div>'
        f'{body_html}'
        f'<p class="rr-summary">{e(summary_text)}</p>'
        f'<p class="rr-meta">{e(meta_text)}</p>'
        f'{details_html}</article>'
    )


# --- Section 1: LLM vs Regex -------------------------------------------------


def render_llm_vs_regex(data=None, num='01'):
    data = data or RD.LLM_VS_REGEX
    series = data['series']
    left, right_pad, width, vmax = 248, 72, 620, 30
    row_h, bar_h = 30, 15
    # Visual gap between Regex A, Regex B, and LLM groups
    y_positions = []
    y = 14
    prev_group = None
    sep_ys = []
    for item in series:
        if prev_group is not None and item['group'] != prev_group:
            sep_ys.append(y - 4)
            y += 10
        y_positions.append(y)
        y += row_h
        prev_group = item['group']
    h = y + 36
    svg = [f'<svg class="rr-svg" viewBox="0 0 {width} {h}" role="img" aria-label="{e(data["unit"])}">']
    for t in range(0, 31, 5):
        x = x_of(t, vmax, left, right_pad, width)
        svg.append(
            f'<line x1="{x:.1f}" x2="{x:.1f}" y1="6" y2="{h - 32}" class="rr-grid"/>'
            f'<text x="{x:.1f}" y="{h - 17}" text-anchor="middle" class="rr-axis">{t}</text>'
        )
    for sy in sep_ys:
        svg.append(f'<line x1="12" x2="{width - 12}" y1="{sy:.1f}" y2="{sy:.1f}" class="rr-sep"/>')
    svg.append(
        f'<text x="{x_of(15, vmax, left, right_pad, width):.1f}" y="{h - 3}" text-anchor="middle" class="rr-axis">'
        f'{e(data["unit"])}</text>'
    )
    for item, yy in zip(series, y_positions):
        k, n, hi = item['k'], item['n'], item['highlight']
        colour = 'var(--accent)' if hi else 'var(--muted)'
        end = x_of(k, vmax, left, right_pad, width)
        svg.append(
            f'<g><title>{e(item["label"])}: {k}/{n} sessiz hata</title>'
            f'<text x="{left - 10}" y="{yy + bar_h - 2}" text-anchor="end" class="rr-lbl{" rr-strong" if hi else ""}">'
            f'{e(item["label"])}</text>'
        )
        if k == 0:
            svg.append(_zero_marker(left, yy + bar_h / 2, colour))
            tx = left + 10
        else:
            svg.append(
                f'<rect x="{left}" y="{yy}" width="{end - left:.1f}" height="{bar_h}" rx="3" '
                f'fill="{colour}" opacity="{"1" if hi else ".68"}"/>'
            )
            tx = end + 7
        svg.append(f'<text x="{tx:.1f}" y="{yy + bar_h - 2}" class="rr-val{" rr-strong" if hi else ""}">{k}/{n}</text></g>')
    svg.append('</svg>')

    rows = [(s['group'], s['label'], f'{s["k"]}/{s["n"]}', pct(s['k'] / s['n']) if s['n'] else UNDEFINED) for s in series]
    details = table(
        ('Grup', 'Sistem', 'Sessiz hata', 'Oran'),
        rows,
        extra_html=f'<p class="rr-note">Koşul: {e(data["policy"])}. Kaynak: {e(data["source"])}.</p>',
    )
    return _card_shell(
        num,
        'LLM ve Regex karşılaştırması',
        'Set C · n=100',
        f'<figure class="rr-fig">{"".join(svg)}</figure>',
        data['limitation'],
        f'Payda: 100 bildirim · Ölçek: 0–30 hata · Kaynak: {data["source"]}',
        details,
    )


# --- Section 2: Set A, B, C silent error rates + Clopper-Pearson upper95 (B, C) -


def render_silent_error_sets(data=None, num='02'):
    data = data or RD.SILENT_ERROR_SETS
    series = data['series']
    left, right_pad, width, vmax = 248, 128, 620, 12.0
    row_h = 44
    h = row_h * len(series) + 46
    svg = [f'<svg class="rr-svg" viewBox="0 0 {width} {h}" role="img" aria-label="{e(data["unit"])}">']
    for t in range(0, 13, 2):
        x = x_of(t, vmax, left, right_pad, width)
        svg.append(
            f'<line x1="{x:.1f}" x2="{x:.1f}" y1="8" y2="{h - 34}" class="rr-grid"/>'
            f'<text x="{x:.1f}" y="{h - 19}" text-anchor="middle" class="rr-axis">%{t}</text>'
        )
    svg.append(
        f'<text x="{x_of(6, vmax, left, right_pad, width):.1f}" y="{h - 4}" text-anchor="middle" class="rr-axis">'
        'Gözlenen sessiz hata oranı (nokta) ve held-out setlerde tek taraflı %95 üst sınır (çizgi)</text>'
    )
    table_rows = []
    for i, item in enumerate(series):
        k, n, hi = item['k'], item['n'], item['highlight']
        bounded = item.get('bound', True)  # False: development set, the point only
        rate = (k / n * 100) if n else None
        ub = upper95(k, n) if bounded else None
        ub_pct = ub * 100 if ub is not None else None
        yy = 22 + i * row_h
        colour = 'var(--accent)' if hi else 'var(--muted)'
        bound_text = f'%95 üst sınır {pct(ub)}' if bounded else NO_BOUND_DEV
        svg.append(
            f'<g><title>{e(item["label"])}: {k}/{n}, {e(bound_text)} ({e(item["decision"])})</title>'
            f'<text x="{left - 10}" y="{yy - 1}" text-anchor="end" class="rr-lbl{" rr-strong" if hi else ""}">'
            f'{e(item["label"])}</text>'
            f'<text x="{left - 10}" y="{yy + 13}" text-anchor="end" class="rr-sub">{e(item["decision"])}</text>'
        )
        if rate is not None and not bounded:
            x0 = x_of(rate, vmax, left, right_pad, width)
            svg.append(
                f'<circle cx="{x0:.1f}" cy="{yy + 3}" r="5" fill="{colour}"/>'
                f'<text x="{x0 + 12:.1f}" y="{yy + 7}" class="rr-val">{k}/{n} · {e(NO_BOUND_DEV)}</text>'
            )
        elif rate is not None and ub_pct is not None:
            x0 = x_of(rate, vmax, left, right_pad, width)
            x1 = x_of(ub_pct, vmax, left, right_pad, width)
            svg.append(
                f'<line x1="{x0:.1f}" x2="{x1:.1f}" y1="{yy + 3}" y2="{yy + 3}" stroke="{colour}" stroke-width="2.5"/>'
                f'<line x1="{x1:.1f}" x2="{x1:.1f}" y1="{yy - 4}" y2="{yy + 10}" stroke="{colour}" stroke-width="2"/>'
                f'<circle cx="{x0:.1f}" cy="{yy + 3}" r="5" fill="{colour}"/>'
                f'<text x="{x1 + 8:.1f}" y="{yy + 7}" class="rr-val{" rr-strong" if hi else ""}">'
                f'{k}/{n} · üst {pct(ub)}</text>'
            )
        svg.append('</g>')
        table_rows.append(
            (
                item['label'],
                f'{k}/{n}',
                pct(k / n) if n else UNDEFINED,
                pct(ub) if bounded else 'Uygulanmaz',
                item['decision'],
                item['reference'],
            )
        )
    svg.append('</svg>')

    details = table(
        ('Set', 'Sessiz hata', 'Oran', '%95 üst sınır', 'Karar', 'Referans'),
        table_rows,
        extra_html=f'<p class="rr-note">Yöntem: {e(data["policy"])}. Kaynak: {e(data["source"])}.</p>',
    )
    return _card_shell(
        num,
        'Set A, B ve C sessiz hata oranları',
        'Her set n=100 · bağımsız noktalar',
        f'<figure class="rr-fig">{"".join(svg)}</figure>',
        data['limitation'],
        f'Clopper–Pearson tek taraflı %95, yalnız Set B ve C · Setler arası çizgi yok · Kaynak: {data["source"]}',
        details,
    )


# --- Section 3: Set C error x review matrix ----------------------------------


def render_set_c_matrix(data=None, num='03'):
    data = data or RD.SET_C_MATRIX
    n = data.get('n')
    fe = data.get('flagged_errors')
    rno = data.get('reviewed_no_recorded_error')
    se = data.get('silent_errors')
    ano = data.get('automatic_no_recorded_error')
    rev = data.get('reviewed')
    auto = data.get('automatic')

    cell = lambda v: MISSING_AGG if v is None else str(v)
    err_tot = None if (fe is None or se is None) else fe + se
    noerr_tot = None if (rno is None or ano is None) else rno + ano
    silent_rate = fmt_ratio(se, n)
    sel_risk = fmt_ratio(se, auto, digits=2)

    matrix_html = (
        '<div class="rr-table-wrap"><table class="rr-matrix">'
        '<thead><tr><th>Karar sonucu</th><th>Kayıtlı puanlama hatası var</th>'
        '<th>Kayıtlı puanlama hatası yok</th><th>Satır toplamı</th></tr></thead>'
        '<tbody>'
        f'<tr><th>İncelemeye gönderildi</th><td class="m-warn"><b>{e(cell(fe))}</b></td>'
        f'<td><b>{e(cell(rno))}</b></td><td class="m-tot">{e(cell(rev))}</td></tr>'
        f'<tr><th>Otomatik geçti</th><td class="m-red"><b>{e(cell(se))}</b></td>'
        f'<td class="m-ok"><b>{e(cell(ano))}</b></td><td class="m-tot">{e(cell(auto))}</td></tr>'
        '</tbody><tfoot>'
        f'<tr><th>Sütun toplamı</th><td>{e(cell(err_tot))}</td><td>{e(cell(noerr_tot))}</td>'
        f'<td><b>{e(cell(n))}</b></td></tr></tfoot></table></div>'
        '<div class="rr-stat-strip">'
        f'<div><small>Sessiz hata oranı (tüm set)</small><b>{e(silent_rate)}</b></div>'
        f'<div><small>Seçici risk (otomatik geçenler)</small><b>{e(sel_risk)}</b></div>'
        '</div>'
    )
    rows = [
        ('İncelemeye gönderildi', cell(fe), cell(rno), cell(rev)),
        ('Otomatik geçti', cell(se), cell(ano), cell(auto)),
        ('Toplam', cell(err_tot), cell(noerr_tot), cell(n)),
    ]
    details = table(
        ('Satır', 'Kayıtlı hata var', 'Kayıtlı hata yok', 'Toplam'),
        rows,
        extra_html=f'<p class="rr-note">Koşul: {e(data["policy"])}. Eksik toplu hücreler sıfır yerine “{MISSING_AGG}” olarak gösterilir.</p>',
    )
    return _card_shell(
        num,
        'Set C hata ve inceleme matrisi',
        f'Set C · n={cell(n)}',
        matrix_html,
        data['limitation'],
        f'Satırlar 11 + 89 = 100 · Seçici risk: sessiz hata / otomatik geçen · Kaynak: {data["source"]}',
        details,
    )


# --- Section 4: Risk-Coverage scatter plots (measured only on charts) --------


def _risk_coverage_svg(points, title, x_min, x_max, y_max):
    width, height = 460, 210
    left, right, top, bottom = 52, 26, 26, 40
    pw, ph = width - left - right, height - top - bottom

    def sx(cov_pct):
        return left + ((cov_pct - x_min) / (x_max - x_min)) * pw

    def sy(risk_pct):
        return top + ph - (risk_pct / y_max) * ph

    svg = [f'<svg class="rr-svg" viewBox="0 0 {width} {height}" role="img" aria-label="{e(title)}">']
    # Horizontal gridlines (risk %): format ONLY visible label with Turkish comma; SVG coordinates stay dot-decimal!
    steps_y = 4
    for i in range(steps_y + 1):
        val = y_max * i / steps_y
        yy = sy(val)
        val_lbl = f'%{val:.1f}'.replace('.', ',')
        svg.append(
            f'<line x1="{left}" x2="{width - right}" y1="{yy:.1f}" y2="{yy:.1f}" class="rr-grid"/>'
            f'<text x="{left - 7}" y="{yy + 4:.1f}" text-anchor="end" class="rr-axis">{val_lbl}</text>'
        )
    # Vertical gridlines (coverage %)
    for tick in range(int(x_min), int(x_max) + 1, 5):
        xx = sx(tick)
        svg.append(
            f'<line x1="{xx:.1f}" x2="{xx:.1f}" y1="{top}" y2="{height - bottom}" class="rr-grid"/>'
            f'<text x="{xx:.1f}" y="{height - bottom + 15}" text-anchor="middle" class="rr-axis">%{tick}</text>'
        )
    svg.append(
        f'<text x="{left + pw / 2:.1f}" y="{height - 5}" text-anchor="middle" class="rr-axis">'
        'Otomatik geçiş kapsaması (otomatik / n)</text>'
        f'<text x="{left}" y="14" class="rr-sub">{e(title)} · Y: seçici risk</text>'
    )
    # Group overlapping points (same automatic, n, silent_errors) into one marker
    grouped = defaultdict(list)
    for pt in points:
        if not pt['n'] or not pt['automatic']:
            continue
        key = (round(pt['automatic'] / pt['n'] * 100, 4), round(pt['silent_errors'] / pt['automatic'] * 100, 4))
        grouped[key].append(pt)
    for idx, ((cov, risk), group) in enumerate(grouped.items()):
        xx, yy = sx(cov), sy(risk)
        hi = any(p.get('highlight') for p in group)
        colour = 'var(--accent)' if hi else 'var(--muted)'
        short = ' & '.join(p['short'] for p in group)
        tip = ' | '.join(
            f'{p["label"]}: kapsama {p["automatic"]}/{p["n"]}, risk {fmt_ratio(p["silent_errors"], p["automatic"], 2)}'
            for p in group
        )
        # Keep labels cleanly inside [left, width - right] without clipping or overlapping
        if xx > left + pw * 0.62:
            anchor, dx = 'end', -9
        elif xx < left + pw * 0.35:
            anchor, dx = 'start', 9
        else:
            anchor, dx = 'middle', 0
        dy = -12 if idx % 2 == 0 else 18
        if yy < top + 22:
            dy = 18
        elif yy > top + ph - 18:
            dy = -12
        svg.append(
            f'<g><title>{e(tip)}</title>'
            f'<circle cx="{xx:.1f}" cy="{yy:.1f}" r="{"6.5" if hi else "5.5"}" fill="{colour}" stroke="var(--surface)" stroke-width="2"/>'
            f'<text x="{xx + dx:.1f}" y="{yy + dy:.1f}" text-anchor="{anchor}" class="rr-val{" rr-strong" if hi else ""}">'
            f'{e(short)} ({group[0]["automatic"]}/{group[0]["n"]}, {group[0]["silent_errors"]}/{group[0]["automatic"]})</text></g>'
        )
    svg.append('</svg>')
    return ''.join(svg)


def render_risk_coverage(data=None, num='04'):
    data = data or RD.RISK_COVERAGE
    svg_c = _risk_coverage_svg(data['set_c_measured'], 'Set C (n=100 · ölçülmüş seviyeler)', 80, 100, 4.0)
    svg_d = _risk_coverage_svg(data['set_d_measured'], 'Set D (n=50 · ölçülmüş tek okumalar)', 70, 90, 4.0)
    charts = f'<div class="rr-rc-stack"><figure class="rr-fig">{svg_c}</figure><figure class="rr-fig">{svg_d}</figure></div>'

    measured_rows = []
    for p in data['set_c_measured'] + data['set_d_measured']:
        measured_rows.append(
            (
                p['label'],
                f'{p["automatic"]}/{p["n"]} ({pct(p["automatic"] / p["n"]) if p["n"] else UNDEFINED})',
                f'{p["reviewed"]}/{p["n"]}',
                fmt_ratio(p['silent_errors'], p['automatic'], 2),
                'Ölçülmüş nokta',
            )
        )
    constructed_rows = [
        (
            c['label'],
            f'{c["automatic"]}/{c["n"]} ({pct(c["automatic"] / c["n"]) if c["n"] else UNDEFINED})',
            f'{c["reviewed"]}/{c["n"]}',
            fmt_ratio(c['silent_errors'], c['automatic'], 2),
            f'Kurgulanan çift okuma ({c["error_basis"]})',
        )
        for c in data['constructed_two_read']
    ]
    details = table(
        ('Görünüm', 'Otomatik kapsama', 'İnceleme', 'Seçici risk', 'Tür'),
        measured_rows + constructed_rows,
        extra_html=(
            '<p class="rr-note">Set C Seviye 0 ve Seviye 1 aynı koordinatta (91/100, 1/91) çakıştığı için grafikte '
            'tek işaret, tabloda iki satır olarak gösterilir. Kurgulanan çift okuma ve geriye dönük gerekçe silme '
            'görünümleri ana grafikte ölçülmüş yeni politika noktası sayılmaz; otomatik geçiş 0 ise risk Tanımsızdır.</p>'
        ),
    )
    return _card_shell(
        num,
        'Risk–Coverage · Kapsama ve otomatik geçiş riski',
        'Set C (n=100) & Set D (n=50) · ayrı paneller',
        charts,
        data['limitation'],
        f'Noktalar birleştirilmez · Eşik taraması yok · Kaynak: {data["source"]}',
        details,
    )


# --- Section 5: Financial ranking (AUC + Day's top pick) ---------------------


def render_financial_ranking(data=None, num='05'):
    data = data or RD.FINANCIAL_RANKING
    r2 = data['round2']
    row_h, top = 40, 26
    h = top + row_h * len(r2) + 34

    # Left panel: AUC dot plot (0 to 1, 0.5 dashed reference)
    wl, ll, rl = 440, 175, 58
    svg_auc = [f'<svg class="rr-svg" viewBox="0 0 {wl} {h}" role="img" aria-label="Finansal sıralama AUC, 2. tur">']
    for t in (0.0, 0.25, 0.5, 0.75, 1.0):
        x = x_of(t, 1.0, ll, rl, wl)
        cls = 'rr-ref' if t == 0.5 else 'rr-grid'
        svg_auc.append(
            f'<line x1="{x:.1f}" x2="{x:.1f}" y1="18" y2="{h - 28}" class="{cls}"/>'
            f'<text x="{x:.1f}" y="{h - 14}" text-anchor="middle" class="rr-axis">{str(t).replace(".", ",")}</text>'
        )
    svg_auc.append(f'<text x="{ll}" y="12" class="rr-sub">AUC (0–1 · kesikli çizgi 0,5 rastgele)</text>')
    for i, item in enumerate(r2):
        yy = top + 14 + i * row_h
        hi = item['highlight']
        colour = 'var(--accent)' if hi else 'var(--muted)'
        xx = x_of(item['auc'], 1.0, ll, rl, wl)
        val_txt = f'{item["auc"]:.3f}'.replace('.', ',')
        svg_auc.append(
            f'<g><title>{e(item["label"])}: AUC {val_txt}</title>'
            f'<text x="{ll - 10}" y="{yy + 4}" text-anchor="end" class="rr-lbl{" rr-strong" if hi else ""}">'
            f'{e(item["label"])}</text>'
            f'<line x1="{ll}" x2="{xx:.1f}" y1="{yy}" y2="{yy}" stroke="{colour}" stroke-width="2" opacity=".45"/>'
            f'<circle cx="{xx:.1f}" cy="{yy}" r="6" fill="{colour}"/>'
            f'<text x="{xx + 9:.1f}" y="{yy + 4}" class="rr-val{" rr-strong" if hi else ""}">{val_txt}</text></g>'
        )
    svg_auc.append('</svg>')

    # Right panel: Day's top pick horizontal bars (0 to 12, exact 5.5 preserved!)
    wr, lr, rr = 380, 128, 66
    svg_top = [f'<svg class="rr-svg" viewBox="0 0 {wr} {h}" role="img" aria-label="Günün ilk tercihi, 12 yeni gün">']
    for t in (0, 3, 6, 9, 12):
        x = x_of(t, 12.0, lr, rr, wr)
        svg_top.append(
            f'<line x1="{x:.1f}" x2="{x:.1f}" y1="18" y2="{h - 28}" class="rr-grid"/>'
            f'<text x="{x:.1f}" y="{h - 14}" text-anchor="middle" class="rr-axis">{t}</text>'
        )
    svg_top.append(f'<text x="{lr}" y="12" class="rr-sub">Günün ilk tercihi (12 yeni gün)</text>')
    for i, item in enumerate(r2):
        yy = top + 6 + i * row_h
        hi = item['highlight']
        colour = 'var(--accent)' if hi else 'var(--muted)'
        xx = x_of(item['top1'], 12.0, lr, rr, wr)
        val_txt = f'{fmt_num(item["top1"], 1)}/{item["top1_n"]}'
        svg_top.append(
            f'<g><title>{e(item["label"])}: {val_txt} günün ilk tercihi</title>'
            f'<text x="{lr - 10}" y="{yy + 12}" text-anchor="end" class="rr-lbl{" rr-strong" if hi else ""}">'
            f'{e(item["label"].split("·")[0].strip())}</text>'
            f'<rect x="{lr}" y="{yy}" width="{xx - lr:.1f}" height="16" rx="3" '
            f'fill="{colour}" opacity="{"1" if hi else ".68"}"/>'
            f'<text x="{xx + 7:.1f}" y="{yy + 12}" class="rr-val{" rr-strong" if hi else ""}">{val_txt}</text></g>'
        )
    svg_top.append('</svg>')

    fp = data['forward_pilot']
    pilot_box = (
        '<div class="rr-pilot">'
        f'<div><b>İleriye dönük mühürlü pilot</b> <span class="badge high">{e(fp["status"])}</span></div>'
        f'<div class="muted">{fp["days"]} gün · {fp["disclosures"]} bildirim ({fp["look_first"]} önce bak, {fp["other"]} diğer) · '
        f'ortalama mutlak AR farkı {fmt_num(fp["mean_abs_ar_diff"], 2)} puan (p = {fmt_num(fp["p_value"], 2)}). {e(fp["note"])}</div>'
        '</div>'
    )
    body = f'<div class="rr-subgrid"><figure class="rr-fig">{"".join(svg_auc)}</figure><figure class="rr-fig">{"".join(svg_top)}</figure></div>{pilot_box}'

    rows = [
        ('2. tur (12 gün, 52 bildirim, 53 çift)', i['label'], f'{i["auc"]:.3f}'.replace('.', ','), f'{fmt_num(i["top1"], 1)}/{i["top1_n"]}')
        for i in r2
    ] + [
        ('1. tur (10 gün, 49 bildirim, 47 çift)', i['label'], f'{i["auc"]:.3f}'.replace('.', ','), f'{fmt_num(i["top1"], 1)}/{i["top1_n"]}')
        for i in data['round1']
    ]
    details = table(
        ('Tur / Örneklem', 'Sıralama', 'AUC', 'Günün ilk tercihi'),
        rows,
        extra_html=f'<p class="rr-note">{e(data["policy"])}. Kaynak: {e(data["source"])}.</p>',
    )
    return _card_shell(
        num,
        'Finansal sıralama · AUC ve günün ilk tercihi',
        '2. tur: 12 yeni gün · 52 bildirim · 53 çift',
        body,
        data['limitation'],
        f'1. tur (10 gün, 49 bildirim) teknik tabloda · İleriye dönük pilot: Yetersiz örneklem · Kaynak: {data["source"]}',
        details,
        wide=True,
    )


# --- Section 6: RAG retrieval & reranking (Hit@1/3/5) ------------------------


def render_rag_retrieval(data=None, num='06'):
    data = data or RD.RAG_RETRIEVAL
    pairs = data['set_d_paired']
    width, height = 460, 240
    left, right, top, bottom = 46, 20, 26, 46
    pw, ph = width - left - right, height - top - bottom
    svg = [f'<svg class="rr-svg" viewBox="0 0 {width} {height}" role="img" aria-label="{e(data["unit"])}">']
    for pct_tick in (0, 25, 50, 75, 100):
        yy = top + ph * (1 - pct_tick / 100)
        svg.append(
            f'<line x1="{left}" x2="{width - right}" y1="{yy:.1f}" y2="{yy:.1f}" class="rr-grid"/>'
            f'<text x="{left - 7}" y="{yy + 4:.1f}" text-anchor="end" class="rr-axis">%{pct_tick}</text>'
        )
    group_w = pw / len(pairs)
    bar_w = 34
    for i, item in enumerate(pairs):
        cx = left + group_w * (i + 0.5)
        n = item['n']
        for j, (val, colour, lbl) in enumerate(
            ((item['embed'], 'var(--muted)', 'İlk arama (embedding)'), (item['rerank'], 'var(--accent)', 'Yeniden sıralama'))
        ):
            bx = cx - bar_w - 3 if j == 0 else cx + 3
            bh = (val / n) * ph if n else 0
            by = top + ph - bh
            svg.append(f'<g><title>{e(item["k_label"])} · {lbl}: {val}/{n} ({pct(val / n) if n else UNDEFINED})</title>')
            if val == 0:
                svg.append(_zero_marker(bx + bar_w / 2, top + ph, colour))
            else:
                svg.append(
                    f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w}" height="{bh:.1f}" rx="3" '
                    f'fill="{colour}" opacity="{"1" if j == 1 else ".62"}"/>'
                )
            svg.append(
                f'<text x="{bx + bar_w / 2:.1f}" y="{by - 6:.1f}" text-anchor="middle" '
                f'class="rr-val{" rr-strong" if j == 1 else ""}">{val}/{n}</text></g>'
            )
        svg.append(
            f'<text x="{cx:.1f}" y="{height - bottom + 18}" text-anchor="middle" class="rr-lbl rr-strong">'
            f'{e(item["k_label"])}</text>'
        )
    svg.append('</svg>')
    legend = (
        '<div class="rr-legend"><span><i class="sw sw-muted"></i>İlk arama (turkish-e5-large)</span>'
        '<span><i class="sw sw-accent"></i>Yeniden sıralama (+ bge-reranker-v2-m3)</span></div>'
    )

    rows = [
        (
            'Set D · ilk arama (embedding)',
            '20',
            f'{pairs[0]["embed"]}/20 ({pct(pairs[0]["embed"] / 20)})',
            f'{pairs[1]["embed"]}/20 ({pct(pairs[1]["embed"] / 20)})',
            f'{pairs[2]["embed"]}/20 ({pct(pairs[2]["embed"] / 20)})',
            'Karşılaştırma tabanı',
        ),
        (
            'Set D · + yeniden sıralama (canlı)',
            '20',
            f'{pairs[0]["rerank"]}/20 ({pct(pairs[0]["rerank"] / 20)})',
            f'{pairs[1]["rerank"]}/20 ({pct(pairs[1]["rerank"] / 20)})',
            f'{pairs[2]["rerank"]}/20 ({pct(pairs[2]["rerank"] / 20)})',
            'Benimsendi (+0,7 sn)',
        ),
    ] + [
        (
            s['label'],
            str(s['n']),
            f'{s["hit1"]}/{s["n"]} ({pct(s["hit1"] / s["n"])})',
            f'{s["hit3"]}/{s["n"]} ({pct(s["hit3"] / s["n"])})',
            f'{s["hit5"]}/{s["n"]} ({pct(s["hit5"] / s["n"])})',
            s['rerank_status'],
        )
        for s in data['extra_sets']
    ]
    details = table(
        ('Set / Yöntem', 'n', 'Hit@1', 'Hit@3 (ek sayım)', 'Hit@5', 'Durum'),
        rows,
        extra_html=f'<p class="rr-note">{e(data["policy"])}. Kaynak: {e(data["source"])}.</p>',
    )
    return _card_shell(
        num,
        'RAG ve yeniden sıralama · Hit@1/3/5',
        'Set D · n=20 (Set C n=48 tabloda)',
        f'<figure class="rr-fig">{"".join(svg)}{legend}</figure>',
        data['limitation'],
        f'Hit@k belge erişim ölçüsüdür · Skorlar doğruluk olasılığı değildir · Kaynak: {data["source"]}',
        details,
    )


# --- Section 7: Prompt injection defence -------------------------------------


def render_prompt_injection(data=None, num='07'):
    data = data or RD.PROMPT_INJECTION
    paired_rows = [(s['label'], s['before'], s['after'], s['n'], s['decision']) for s in data['series']]
    svg = paired(paired_rows)
    ub18 = upper95(0, 18)
    ef = data['extra_flag_load']
    callout = (
        '<div class="rr-stat-strip">'
        f'<div><small>Katmanlı savunma (n=18) · %95 üst sınır</small><b>0/18 (üst {e(pct(ub18))})</b></div>'
        f'<div><small>Ayrı laboratuvar ek işaret yükü</small><b>{ef["k"]}/{ef["n"]}</b></div>'
        '</div>'
    )
    rows = [
        (
            s['label'],
            str(s['n']),
            f'{s["before"]}/{s["n"]}',
            f'{s["after"]}/{s["n"]}' + (f' (üst {pct(upper95(s["after"], s["n"]))})' if s['highlight'] else ''),
            s['false_alarms'],
            s['decision'],
        )
        for s in data['series']
    ]
    details = table(
        ('Savunma', 'n', 'Savunmasız sessiz', 'Savunmalı sessiz', 'Ek işaret (200 metin)', 'Karar'),
        rows,
        extra_html=f'<p class="rr-note">{e(ef["note"])}: {ef["k"]}/{ef["n"]}. Kaynak: {e(data["source"])}.</p>',
    )
    return _card_shell(
        num,
        'Prompt injection savunması (tutar saldırısı)',
        'Mühürlü gruplar · n=20 / n=20 / n=18',
        f'<figure class="rr-fig">{svg}</figure>{callout}',
        data['limitation'],
        f'Sıfır değeri pozitif çubuk değil işaretçiyle gösterilir · Kaynak: {data["source"]}',
        details,
    )


# --- Section 8: Layer attribution & pairwise overlap -------------------------


def _layer_view_html(view_title, view, active_order):
    """Render left (per-group counts) + right (symmetric overlap heatmap) for one attribution view."""
    n = view['baseline']['n']
    layers = view['layers']
    overlap = {}
    for a, b, cnt in view['nonzero_overlap']:
        overlap[(a, b)] = cnt
        overlap[(b, a)] = cnt

    # Left: counts table (flagged / unique_flags / unique_catches / status)
    lrows = []
    for key in active_order:
        info = layers.get(key, {'status': 'UNAVAILABLE'})
        st = info['status']
        tr_name = RD.LAYER_LABELS_TR.get(key, key)
        if st == 'IN_SCOPE':
            lrows.append(
                f'<tr><th>{e(tr_name)}</th><td><b>{info["flagged"]}</b></td>'
                f'<td>{info["unique_flags"]}</td><td>{info["unique_catches"]}</td>'
                f'<td><span class="rr-st st-ok">Kapsamda</span></td></tr>'
            )
        else:
            st_lbl = RD.STATUS_LABELS_TR.get(st, st)
            st_cls = 'st-na' if st == 'NOT_RUN_IN_EXPERIMENT' else 'st-unav'
            lrows.append(
                f'<tr><th>{e(tr_name)}</th><td colspan="3" class="muted">{e(st_lbl)}</td>'
                f'<td><span class="rr-st {st_cls}">{e(st_lbl)}</span></td></tr>'
            )
    left_html = (
        f'<div class="rr-attr-box"><h4>{e(view_title)} · Grup katkıları (n={n})</h4>'
        '<div class="rr-table-wrap"><table class="t rr-compact">'
        '<thead><tr><th>Kayıtlı gerekçe grubu</th><th>İşaret</th><th>Tekil</th><th>Tekil yakalama</th><th>Durum</th></tr></thead>'
        f'<tbody>{"".join(lrows)}</tbody></table></div></div>'
    )

    # Right: symmetric overlap heatmap (diagonal = group flagged count; off-diagonal = intersection)
    short_names = {
        'Matriks cross-check': 'Matriks',
        'code checks': 'Kod',
        'extraction code': 'Çıkarım',
        "model's own flag": 'Model',
        'source check (judge)': 'Kaynak',
    }
    hm_keys = [k for k in active_order if k in short_names]
    max_val = max(
        [layers[k].get('flagged', 0) for k in hm_keys if layers.get(k, {}).get('status') == 'IN_SCOPE'] or [1]
    )
    head_cells = ''.join(f'<th>{e(short_names[k])}</th>' for k in hm_keys)
    body_rows = []
    for rk in hm_keys:
        r_info = layers.get(rk, {'status': 'UNAVAILABLE'})
        r_st = r_info['status']
        cells = [f'<th>{e(short_names[rk])}</th>']
        for ck in hm_keys:
            c_info = layers.get(ck, {'status': 'UNAVAILABLE'})
            c_st = c_info['status']
            if r_st != 'IN_SCOPE' or c_st != 'IN_SCOPE':
                tag = 'Çalıştırılmadı' if ('NOT_RUN_IN_EXPERIMENT' in (r_st, c_st)) else 'Doğrulanamadı'
                cells.append(f'<td class="hm-na" title="{e(tag)}">—<small>{e(tag)}</small></td>')
            else:
                val = r_info['flagged'] if rk == ck else overlap.get((rk, ck), 0)
                if rk == ck:
                    cls = 'hm-diag'
                    sub = 'toplam'
                elif val > 0:
                    cls = 'hm-hi' if val >= max(2, max_val / 2) else 'hm-mid'
                    sub = 'kesişim'
                else:
                    cls = 'hm-zero'
                    sub = '0'
                cells.append(f'<td class="{cls}"><b>{val}</b><small>{sub}</small></td>')
        body_rows.append('<tr>' + ''.join(cells) + '</tr>')

    right_html = (
        f'<div class="rr-attr-box"><h4>{e(view_title)} · Simetrik örtüşme matrisi</h4>'
        '<div class="rr-table-wrap"><table class="rr-heatmap">'
        f'<thead><tr><th>Grup</th>{head_cells}</tr></thead>'
        f'<tbody>{"".join(body_rows)}</tbody></table></div>'
        '<p class="rr-note">Köşegen o grubun işaretlediği toplam vaka sayısını, köşegen dışı hücreler ikili kesişim '
        '(intersection) sayısını gösterir. Ölçülen 0 ile çalıştırılmamış katman ayrı etiketlenir.</p></div>'
    )
    return f'<div class="rr-attr-split">{left_html}{right_html}</div>'


def _directional_overlap_rows(view, label_prefix):
    layers = view['layers']
    rows = []
    for a, b, inter in view['nonzero_overlap']:
        fa = layers[a]['flagged']
        fb = layers[b]['flagged']
        p_b_a = fmt_ratio(inter, fa)
        p_a_b = fmt_ratio(inter, fb)
        rows.append(
            (
                label_prefix,
                RD.LAYER_LABELS_TR.get(a, a),
                RD.LAYER_LABELS_TR.get(b, b),
                str(inter),
                p_b_a,
                p_a_b,
            )
        )
    return rows


def _leave_one_out_rows(view, label_prefix):
    """Retrospective reason-removal table — STRICTLY excludes protected technical reasons."""
    rows = []
    for key, info in view['layers'].items():
        if info.get('status') != 'IN_SCOPE' or info.get('protected'):
            continue
        loo = info.get('leave_one_out')
        if not loo:
            continue
        n = loo['n']
        auto = loo['automatic']
        rows.append(
            (
                label_prefix,
                RD.LAYER_LABELS_TR.get(key, key),
                f'{loo["reviewed"]}/{n}',
                f'{auto}/{n}',
                f'{loo["silent_errors"]}/{n}',
                fmt_ratio(loo['silent_errors'], auto, 2),
                f'+{info["marginal_reviewed"]} inceleme / +{info["marginal_catches"]} yakalama',
            )
        )
    return rows


def render_layer_attribution(data=None, num='08'):
    data = data or RD.LAYER_ATTRIBUTION
    set_d_order = (
        "model's own flag",
        'code checks',
        'extraction code',
        'source check (judge)',
        'Matriks cross-check',
        'run error',
        'judge error',
        'unattributed review',
    )
    set_c_order = (
        "model's own flag",
        'code checks',
        'extraction code',
        'Matriks cross-check',
        'source check (judge)',
        'run error',
        'judge error',
        'unattributed review',
    )
    visual = (
        _layer_view_html('Set D · Okuma A (tek okuma, tam hat)', data['set_d_all_a'], set_d_order)
        + _layer_view_html('Set C · Seviye 2 (tek okuma + kod)', data['set_c'], set_c_order)
    )

    dir_rows = (
        _directional_overlap_rows(data['set_d_all_a'], 'Set D · A (n=50)')
        + _directional_overlap_rows(data['set_d_all_b'], 'Set D · B (n=50)')
        + _directional_overlap_rows(data['set_c'], 'Set C (n=100)')
    )
    loo_rows = (
        _leave_one_out_rows(data['set_d_all_a'], 'Set D · A (n=50)')
        + _leave_one_out_rows(data['set_d_all_b'], 'Set D · B (n=50)')
        + _leave_one_out_rows(data['set_c'], 'Set C (n=100)')
    )
    mult_rows = []
    for lbl, view in (('Set C (n=100)', data['set_c']), ('Set D · A (n=50)', data['set_d_all_a']), ('Set D · B (n=50)', data['set_d_all_b'])):
        for m in view['multiplicity']:
            mult_rows.append((lbl, str(m['review_sources']), str(m['cases']), str(m['recorded_errors'])))

    dir_tbl = table(
        ('Görünüm', 'Grup A', 'Grup B', 'Kesişim', 'P(B|A) = kesişim / A', 'P(A|B) = kesişim / B'),
        dir_rows,
        summary='Yönlü örtüşme oranları P(B|A) ve P(A|B)',
        extra_html='<p class="rr-note">Payda sıfırsa yönlü olasılık Tanımsız kabul edilir. Sıfır kesişimli çiftler matriste 0 olarak görünür.</p>',
    )
    loo_tbl = table(
        ('Görünüm', 'Çıkarılan gerekçe grubu', 'Kalan inceleme', 'Otomatik geçiş', 'Sessiz hata', 'Seçici risk', 'Marjinal fark'),
        loo_rows,
        summary='Kayıtlı gerekçe çıkarıldığında (gözlemsel — nedensel ablation değildir)',
        extra_html=(
            '<p class="rr-note">Bu tablo çıkarımları ve dondurulmuş hata etiketlerini sabit tutar; modeli yeniden '
            'çalıştırmaz. Korunan teknik nedenler (çalıştırma hatası, kaynak kontrolü hatası, kaynağı belirsiz işaret) '
            'için silme senaryosu üretilmez. Paylaşılan kodların ('
            + e(', '.join(RD.SHARED_REASON_CODES))
            + ') gerçek üreticisi doğrulanamadı (Üretici doğrulanamadı).</p>'
        ),
    )
    mult_tbl = table(
        ('Görünüm', 'Kayıtlı inceleme kaynağı sayısı', 'Vaka sayısı', 'Kayıtlı puanlama hatası'),
        mult_rows,
        summary='Vaka başına kayıtlı inceleme kaynağı çokluğu',
    )
    return _card_shell(
        num,
        'Katman katkısı ve örtüşme',
        'Set D (n=50) & Set C (n=100) · gözlemsel atıf',
        visual,
        data['limitation'],
        f'Kayıtlı gerekçe grupları · Nedensel ablation değildir · Kaynak: {data["source"]}',
        dir_tbl + loo_tbl + mult_tbl,
        wide=True,
    )


# --- Section 9: Set D A/B readings and R/U subgroups -------------------------


def _set_d_panel_svg(group):
    width, height = 340, 148
    left, right, vmax = 96, 86, 30.0
    n = group['n']
    svg = [f'<svg class="rr-svg" viewBox="0 0 {width} {height}" role="img" aria-label="{e(group["title"])} A ve B okumaları">']
    for t in (0, 10, 20, 30):
        x = x_of(t, vmax, left, right, width)
        svg.append(
            f'<line x1="{x:.1f}" x2="{x:.1f}" y1="14" y2="{height - 22}" class="rr-grid"/>'
            f'<text x="{x:.1f}" y="{height - 8}" text-anchor="middle" class="rr-axis">%{t}</text>'
        )
    metrics = (
        ('İnceleme', group['a']['reviewed'], group['b']['reviewed'], False),
        ('Sessiz hata', group['a']['silent_errors'], group['b']['silent_errors'], group['show_bounds']),
    )
    for mi, (mlbl, va, vb, show_ub) in enumerate(metrics):
        base_y = 22 + mi * 52
        svg.append(f'<text x="{left - 8}" y="{base_y + 18}" text-anchor="end" class="rr-lbl rr-strong">{e(mlbl)}</text>')
        for j, (tag, val, colour) in enumerate((('A', va, 'var(--accent)'), ('B', vb, 'var(--muted)'))):
            yy = base_y + j * 20
            rate = (val / n * 100) if n else 0.0
            end = x_of(rate, vmax, left, right, width)
            ub = upper95(val, n) if show_ub else None
            lbl_txt = f'{tag}: {val}/{n}' + (f' (üst {pct(ub)})' if ub is not None else '')
            svg.append(f'<g><title>{e(group["title"])} · {mlbl} · Okuma {tag}: {lbl_txt}</title>')
            if val == 0:
                svg.append(_zero_marker(left, yy + 6, colour))
            else:
                svg.append(f'<rect x="{left}" y="{yy}" width="{end - left:.1f}" height="12" rx="2" fill="{colour}"/>')
            if ub is not None:
                xu = x_of(ub * 100, vmax, left, right, width)
                svg.append(
                    f'<line x1="{end:.1f}" x2="{xu:.1f}" y1="{yy + 6}" y2="{yy + 6}" stroke="{colour}" stroke-width="1.5" stroke-dasharray="2 2"/>'
                    f'<line x1="{xu:.1f}" x2="{xu:.1f}" y1="{yy + 1}" y2="{yy + 11}" stroke="{colour}" stroke-width="1.5"/>'
                )
                tx = xu + 5
            else:
                tx = (left + 8) if val == 0 else (end + 6)
            svg.append(f'<text x="{tx:.1f}" y="{yy + 10}" class="rr-val">{e(lbl_txt)}</text></g>')
    svg.append('</svg>')
    return (
        '<div class="rr-mini-panel">'
        f'<h4>{e(group["title"])}</h4><p class="muted rr-sub-p">{e(group["subtitle"])}</p>'
        f'<figure class="rr-fig">{"".join(svg)}</figure></div>'
    )


def render_set_d_ab_ru(data=None, num='09'):
    data = data or RD.SET_D_AB_RU
    panels = ''.join(_set_d_panel_svg(g) for g in data['groups'])
    tr = data['two_read_summary']
    g_all = next((g for g in data['groups'] if g.get('key') == 'all'), None)
    if g_all is not None:
        n_all = g_all['n']
        a_single, b_single = g_all['a']['reviewed'], g_all['b']['reviewed']
        two_a_rev, two_b_rev = g_all['two_read_a']['reviewed'], g_all['two_read_b']['reviewed']
        two_a_pct = pct(two_a_rev / n_all) if n_all else UNDEFINED
        two_b_pct = pct(two_b_rev / n_all) if n_all else UNDEFINED
        two_read_val = (
            f'A {a_single}→{two_a_rev}/{n_all} ({two_a_pct}) · '
            f'B {b_single}→{two_b_rev}/{n_all} ({two_b_pct})'
        )
    else:
        two_read_val = MISSING_AGG
    strip = (
        '<div class="rr-stat-strip">'
        f'<div><small>Çift okuma işareti (A / B tabanı)</small><b>{e(two_read_val)}</b></div>'
        f'<div><small>A / B anlaşmazlık</small><b>{e(tr["disagree"])}</b></div>'
        f'<div><small>Okuma A üzerine yeni işaret</small><b>{e(tr["new_flags_over_a"])}</b></div>'
        f'<div><small>İkincil rapor: B tabanlı yakalama</small><b>{e(tr["b_silent_caught"])}</b></div>'
        '</div>'
    )
    rows = []
    for g in data['groups']:
        n = g['n']
        ub_a = pct(upper95(g['a']['silent_errors'], n)) if g['show_bounds'] else 'Uygulanmaz'
        ub_b = pct(upper95(g['b']['silent_errors'], n)) if g['show_bounds'] else 'Uygulanmaz'
        a_pct = pct(g['a']['reviewed'] / n) if n else UNDEFINED
        b_pct = pct(g['b']['reviewed'] / n) if n else UNDEFINED
        ta_pct = pct(g['two_read_a']['reviewed'] / n) if n else UNDEFINED
        tb_pct = pct(g['two_read_b']['reviewed'] / n) if n else UNDEFINED
        rows.append(
            (
                g['title'],
                f'{g["a"]["reviewed"]}/{n} ({a_pct})',
                f'{g["a"]["silent_errors"]}/{n} (üst: {ub_a})',
                f'{g["b"]["reviewed"]}/{n} ({b_pct})',
                f'{g["b"]["silent_errors"]}/{n} (üst: {ub_b})',
                f'A: {g["two_read_a"]["reviewed"]}/{n} ({ta_pct}), '
                f'{g["two_read_a"]["silent_errors"]}/{n} (error_a) · '
                f'B: {g["two_read_b"]["reviewed"]}/{n} ({tb_pct}), '
                f'{g["two_read_b"]["silent_errors"]}/{n} (error_b)',
            )
        )
    details = table(
        (
            'Alt grup',
            'A inceleme (tek)',
            'A sessiz hata',
            'B inceleme (tek)',
            'B sessiz hata',
            'Çift okuma (korunan hata etiketi)',
        ),
        rows,
        extra_html=f'<p class="rr-note">{e(tr["note"])} İki okuma 100 bağımsız gözlem gibi birleştirilmez.</p>',
    )
    return _card_shell(
        num,
        'Set D · A/B okumaları ve R/U alt grupları',
        'Tümü n=50 · R n=38 · U n=12 · grafikler tek okuma (0–%30)',
        f'<div class="rr-grid3">{panels}</div>{strip}',
        data['limitation'],
        f'Tek taraflı %95 üst sınırlar yalnız rastgele R grubunda · U için genelleme yapılmaz · Kaynak: {data["source"]}',
        details,
        wide=True,
    )


# --- Failed experiments & Methodology ----------------------------------------


def render_failed_experiments():
    rows_html = ''.join(
        f'<tr><td><b>{e(exp)}</b></td><td>{e(sample)}</td><td>{e(res)}</td><td>{e(dec)}</td></tr>'
        for exp, sample, res, dec in RD.FAILED_EXPERIMENTS
    )
    return (
        '<article class="rr-card rr-wide">'
        '<div class="rr-head"><div><span class="rr-num">DENEYLER</span><h3>Benimsenmeyen denemeler</h3></div>'
        '<span class="rr-pill">Başarısız veya reddedilen yaklaşımlar</span></div>'
        '<p class="rr-summary">Her deneme önceden yazılmış karar eşiğiyle ölçüldü. Başarı ölçütlerinden yalnızca '
        'birinin geçilmesi (örneğin sıfır sessiz hata ya da yüksek atıf doğruluğu), diğer eşik aşıldığında deneyin '
        'benimsendiği anlamına gelmez.</p>'
        '<div class="rr-table-wrap"><table class="t">'
        '<thead><tr><th>Deneme</th><th>Örneklem</th><th>Sonuç</th><th>Karar ve neden</th></tr></thead>'
        f'<tbody>{rows_html}</tbody></table></div></article>'
    )


def render_methodology(system_link_label='Veri Yönetimi ve Sistem Doğrulaması'):
    items = ''.join(
        f'<div class="rr-method-item"><h4>{e(title)}</h4><p>{e(desc)}</p></div>'
        for title, desc in RD.METHODOLOGY_ITEMS
    )
    nm_rows = ''.join(
        f'<tr><td>{e(name)}</td><td><span class="rr-st st-na">{e(status)}</span></td></tr>'
        for name, status in RD.NOT_MEASURED
    )
    return (
        '<article class="rr-card rr-wide">'
        '<div class="rr-head"><div><span class="rr-num">YÖNTEM</span><h3>Yöntem, tanımlar ve sınırlar</h3></div>'
        '<span class="rr-pill">docs/results.md &amp; docs/metrics_faq.md</span></div>'
        f'<div class="rr-method-grid">{items}</div>'
        '<h4>Ölçülmeyen alanlar</h4>'
        '<div class="rr-table-wrap"><table class="t">'
        '<thead><tr><th>Başlık</th><th>Durum</th></tr></thead>'
        f'<tbody>{nm_rows}</tbody></table></div>'
        '<p class="rr-note">Veri toplama sağlığı, depolama şemaları, model provenance sözleşmesi ve geçmiş '
        f'CI/Docker doğrulama kayıtları için <a href="/sistem">{e(system_link_label)} →</a></p>'
        '</article>'
    )


# --- Experiment identity cards (demo report) ---------------------------------


def render_experiment_card(card, index, total):
    """One experiment with the same ten fields as every other card (RD.EXPERIMENT_FIELDS)."""
    anchor = card['anchor']
    facts = ''.join(f'<div><dt>{e(label)}</dt><dd>{e(value)}</dd></div>' for label, value in card['facts'])
    method_fields, visible_fields = [], []
    for i, (key, label) in enumerate(RD.EXPERIMENT_FIELDS, start=1):
        if key == 'conclusion':
            body = (
                f'<div class="rr-can"><b>Söylenebilir</b><p>{e(card["can"])}</p></div>'
                f'<div class="rr-cannot"><b>Söylenemez</b><p>{e(card["cannot"])}</p></div>'
            )
            cls = 'rr-exp-field rr-exp-concl'
        else:
            body = e(card[key])
            cls = 'rr-exp-field rr-exp-key' if key in ('result', 'uncertainty') else 'rr-exp-field'
        field = f'<div class="{cls}"><dt><span>{i:02d}</span>{e(label)}</dt><dd>{body}</dd></div>'
        # Fields 01-07 describe how the experiment was run; 08-10 (result, uncertainty, limits) stay visible.
        (visible_fields if key in ('result', 'uncertainty', 'conclusion') else method_fields).append(field)
    tone = 'st-ok' if card['decision_tone'] == 'ok' else 'st-unav'
    return (
        f'<article class="rr-card rr-wide rr-exp" aria-labelledby="exp-{e(anchor)}">'
        '<div class="rr-head">'
        f'<div><span class="rr-num">DENEY {index} / {total}</span><h3 id="exp-{e(anchor)}">{e(card["title"])}</h3></div>'
        f'<span class="rr-st {tone}">Karar: {e(card["decision"])}</span></div>'
        f'<p class="rr-exp-lead"><b>Günlük işte anlamı:</b> {e(card["analyst"])}</p>'
        f'<dl class="rr-exp-facts">{facts}</dl>'
        '<details class="rr-details rr-exp-method"><summary>Yöntem ayrıntıları: neden, nasıl, alternatifler, set, '
        'n, karşılaştırma tabanı, kriterin yazıldığı tarih (01–07)</summary>'
        f'<dl class="rr-exp-fields">{"".join(method_fields)}</dl></details>'
        f'<dl class="rr-exp-fields">{"".join(visible_fields)}</dl>'
        f'<p class="rr-meta">Teknik karar kodu: <code>{e(card["decision_code"])}</code> · '
        f'{e(card["decision_meaning"])}</p>'
        f'<p class="rr-meta">Kural belgesi: <code>{e(card["rule"])}</code> · Sayıların kaynağı: '
        '<code>docs/results.md</code> ve <code>docs/metrics_faq.md</code></p>'
        '</article>'
    )


def render_demo_report(nav=''):
    """Demo /guvenilirlik: experiment cards first, then the measured charts as evidence.

    Order: extraction, review load, security, search, financial ordering, forward test,
    rejected approaches, method and limits. Figures are numbered in reading order.
    """
    ub_c = pct(upper95(1, 100))
    hero_cards = ''.join(
        f'<a class="rr-kpi" href="{e(c["href"])}">'
        f'<span class="rr-kpi-val">{e(c["value"])}</span>'
        f'<span class="rr-kpi-lbl">{e(c["label"])}</span>'
        f'<span class="rr-kpi-det">{e(c["detail"].format(ub_c=ub_c))}</span>'
        f'<span class="rr-kpi-cta">{e(c["cta"])}</span></a>'
        for c in RD.HEADLINE_CARDS
    )
    jumps = ''.join(f'<a class="rr-jump" href="{e(href)}">{e(label)}</a>' for href, label in RD.DEMO_REPORT_SECTIONS)
    total = len(RD.EXPERIMENT_CARDS)
    card = {c['anchor']: render_experiment_card(c, i, total) for i, c in enumerate(RD.EXPERIMENT_CARDS, start=1)}

    def section(anchor, heading, *parts):
        return f'<section class="rr-sec" id="{anchor}"><h2>{e(heading)}</h2>{"".join(parts)}</section>'

    def evidence(*cards_html):
        return '<h4 class="rr-evidence-title">Ölçüm grafikleri ve tablolar</h4>' + ''.join(cards_html)

    def solo(card_html):
        return f'<div class="rr-solo">{card_html}</div>'

    parts = [
        nav,
        '<div class="research-report">',
        '<header class="rr-hero">',
        '<div class="rr-eyebrow">ANALİZİN ARKASINDA · DENEYLER, İSTATİSTİKLER VE SINIRLAR</div>',
        '<h1>Analizin arkasında</h1>',
        '<p class="rr-lead">Her deney aynı 10 soruyla anlatılır: neden ölçtük, nasıl ölçtük, neyi denedik, seti '
        'nasıl kurduk, n neden bu, neyle karşılaştırdık, kriteri ne zaman yazdık, ne çıktı, ne kadar belirsiz ve '
        'bundan ne söylenebilir. Ölçülmüş deney sonuçları bu demodaki sentetik bildirimlerden ayrıdır ve canlı '
        'ölçüm değildir.</p>',
        f'<div class="rr-kpi-grid">{hero_cards}</div>',
        f'<nav class="rr-jumps" aria-label="Rapor bölümleri">{jumps}</nav>',
        '</header>',
        section(
            'cikarim', 'Çıkarım', card['cikarim'],
            evidence(f'<div class="rr-grid2">{render_llm_vs_regex(num="01")}{render_silent_error_sets(num="02")}</div>'),
        ),
        section(
            'inceleme-yuku', 'İnceleme yükü ve katman atfı', card['inceleme-yuku'],
            evidence(
                f'<div class="rr-grid2">{render_set_c_matrix(num="03")}{render_risk_coverage(num="04")}</div>',
                render_layer_attribution(num='05'),
                render_set_d_ab_ru(num='06'),
            ),
        ),
        section('guvenlik', 'Güvenlik', card['guvenlik'], evidence(solo(render_prompt_injection(num='07')))),
        section('arama', 'Arama', card['arama'], evidence(solo(render_rag_retrieval(num='08')))),
        section(
            'finansal-siralama', 'Finansal sıralama', card['finansal-siralama'],
            evidence(render_financial_ranking(num='09')),
        ),
        section('ileri-test', 'İleriye dönük test', card['ileri-test']),
        section('benimsenmeyen', 'Benimsenmeyen denemeler', render_failed_experiments()),
        section('yontem-sinirlar', 'Yöntem ve sınırlar', render_methodology(system_link_label='Sistem ve onay')),
        '</div>',
    ]
    return ''.join(parts)


# --- Main page renderer ------------------------------------------------------


def render_body(nav):
    ub_c = pct(upper95(1, 100))
    hero_cards = ''.join(
        f'<a class="rr-kpi" href="{e(c["href"])}">'
        f'<span class="rr-kpi-val">{e(c["value"])}</span>'
        f'<span class="rr-kpi-lbl">{e(c["label"])}</span>'
        f'<span class="rr-kpi-det">{e(c["detail"].format(ub_c=ub_c))}</span>'
        f'<span class="rr-kpi-cta">{e(c["cta"])}</span></a>'
        for c in RD.HEADLINE_CARDS
    )
    jumps = ''.join(f'<a class="rr-jump" href="{e(href)}">{e(label)}</a>' for href, label in RD.SECTION_LINKS)

    parts = [
        nav,
        '<div class="research-report">',
        '<header class="rr-hero">',
        '<div class="rr-eyebrow">ANALİZİN ARKASINDA · DENEYLER, İSTATİSTİKLER VE SINIRLAR</div>',
        '<h1>Analizin Arkasında — Meraklısına</h1>',
        '<p class="rr-lead">KAP bildirimlerinden çıkarılan tutarları, analist inceleme yükünü ve arama sonuçlarını '
        'nasıl ölçtük? Ölçülmüş deney sonuçları sentetik finansal bildirimlerden ayrıdır ve canlı ölçüm değildir.</p>',
        f'<div class="rr-kpi-grid">{hero_cards}</div>',
        f'<nav class="rr-jumps" aria-label="Rapor bölümleri">{jumps}</nav>',
        '</header>',
        '<section class="rr-sec" id="cikarim">',
        '<h2>Çıkarım</h2>',
        f'<div class="rr-grid2">{render_llm_vs_regex()}{render_silent_error_sets()}</div>',
        '</section>',
        '<section class="rr-sec" id="inceleme-yuku">',
        '<h2>İnceleme yükü ve katman atfı</h2>',
        f'<div class="rr-grid2">{render_set_c_matrix()}{render_risk_coverage()}</div>',
        render_layer_attribution(),
        render_set_d_ab_ru(),
        '</section>',
        '<section class="rr-sec" id="finansal-siralama">',
        '<h2>Finansal sıralama</h2>',
        render_financial_ranking(),
        '</section>',
        '<section class="rr-sec" id="arama">',
        '<h2>Arama ve güvenlik</h2>',
        f'<div class="rr-grid2">{render_rag_retrieval()}<div id="guvenlik">{render_prompt_injection()}</div></div>',
        '</section>',
        '<section class="rr-sec" id="yontem-sinirlar">',
        '<h2>Benimsenmeyen denemeler, yöntem ve sınırlar</h2>',
        render_failed_experiments(),
        render_methodology(),
        '</section>',
        '</div>',
    ]
    return ''.join(parts)


CSS = """.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px;margin:14px 0 6px}
.tile{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:12px;display:flex;flex-direction:column;gap:2px}
.tile b{font-size:1.6rem;color:var(--ink)}.tile span{font-weight:600}.tile small{color:var(--muted)}
.rel{margin:6px 0}.rel svg{width:100%;max-width:960px;height:auto;display:block}
table.t{border-collapse:collapse;margin:6px 0;width:100%}table.t td,table.t th{border-bottom:1px solid var(--line);padding:6px 10px;text-align:left;vertical-align:top}
.research-report{--rr-gap:16px}
.research-report .rr-eyebrow{font-size:.75rem;font-weight:700;letter-spacing:.09em;text-transform:uppercase;color:var(--accent);margin-bottom:6px}
.research-report .rr-lead{font-size:1.03rem;color:var(--muted);max-width:72ch;margin:0 0 18px}
.research-report .rr-kpi-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin:14px 0 18px}
.research-report .rr-kpi{display:flex;flex-direction:column;gap:4px;padding:16px 18px;background:var(--surface);border:1px solid var(--line);border-top:3px solid var(--accent);border-radius:8px;text-decoration:none;color:var(--ink);box-shadow:var(--shadow)}
.research-report .rr-kpi:hover{border-color:var(--accent)}
.research-report .rr-kpi-val{font-size:clamp(1.75rem,3vw,2.25rem);font-weight:750;letter-spacing:-.03em;line-height:1.1;font-variant-numeric:tabular-nums}
.research-report .rr-kpi-lbl{font-weight:650;font-size:.98rem}
.research-report .rr-kpi-det{font-size:.86rem;color:var(--muted);line-height:1.42}
.research-report .rr-kpi-cta{margin-top:auto;padding-top:8px;font-size:.84rem;font-weight:650;color:var(--accent)}
.research-report .rr-jumps{display:flex;flex-wrap:wrap;gap:8px;padding:10px 0 4px;border-top:1px solid var(--line)}
.research-report .rr-jump{display:inline-block;padding:6px 12px;border:1px solid var(--line);border-radius:6px;background:var(--surface);color:var(--ink);font-size:.88rem;font-weight:600;text-decoration:none}
.research-report .rr-jump:hover{background:var(--q);border-color:var(--accent);color:var(--accent)}
.research-report .rr-sec{margin-top:28px;scroll-margin-top:16px}
.research-report .rr-sec>h2{margin:0 0 12px;padding-bottom:6px;border-bottom:1px solid var(--line)}
.research-report .rr-grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--rr-gap);align-items:start;margin-bottom:var(--rr-gap)}
.research-report .rr-grid3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin:10px 0}
.research-report .rr-subgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:8px 0}
.research-report .rr-rc-stack{display:flex;flex-direction:column;gap:10px;margin:6px 0}
.research-report .rr-card{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:18px;min-width:0;box-shadow:var(--shadow)}
.research-report .rr-wide{margin-bottom:var(--rr-gap)}
.research-report .rr-head{display:flex;align-items:flex-start;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:10px}
.research-report .rr-head h3{margin:2px 0 0;font-size:1.08rem;line-height:1.3}
.research-report .rr-num{display:inline-block;font-size:.72rem;font-weight:750;letter-spacing:.08em;color:var(--accent)}
.research-report .rr-pill{display:inline-block;font-size:.78rem;font-weight:600;color:var(--muted);background:var(--bg);border:1px solid var(--line);border-radius:5px;padding:3px 8px}
.research-report .rr-fig{margin:8px 0}
.research-report .rr-svg{width:100%;height:auto;display:block}
.research-report .rr-grid{stroke:var(--line);stroke-width:1;stroke-dasharray:2 3}
.research-report .rr-ref{stroke:var(--amber);stroke-width:1.4;stroke-dasharray:4 3}
.research-report .rr-sep{stroke:var(--line);stroke-width:1}
.research-report .rr-axis{fill:var(--muted);font-size:11px;font-family:inherit}
.research-report .rr-sub{fill:var(--muted);font-size:11px;font-weight:600;font-family:inherit}
.research-report .rr-lbl{fill:var(--ink);font-size:12px;font-family:inherit}
.research-report .rr-val{fill:var(--ink);font-size:12px;font-family:inherit;font-variant-numeric:tabular-nums}
.research-report .rr-strong{font-weight:700}
.research-report .rr-summary{margin:10px 0 6px;font-size:.93rem;line-height:1.5}
.research-report .rr-meta{margin:0 0 8px;font-size:.82rem;color:var(--muted);border-left:2px solid var(--line);padding-left:10px}
.research-report .rr-note{margin:8px 0 2px;font-size:.82rem;color:var(--muted)}
.research-report .rr-details{margin-top:10px;border-top:1px solid var(--line);padding-top:8px}
.research-report .rr-details summary{font-size:.88rem;font-weight:650;color:var(--accent);cursor:pointer}
.research-report .rr-table-wrap{overflow-x:auto;margin-top:8px}
.research-report .rr-table-wrap table,.research-report .rr-table-wrap td,.research-report .rr-table-wrap th{overflow-wrap:normal;word-break:normal}
.research-report .rr-details table.t th,.research-report .rr-details table.t td{white-space:nowrap}
.research-report .rr-details table.t td:first-child{white-space:normal;min-width:155px}
.research-report .rr-matrix{width:100%;min-width:340px;border-collapse:collapse;font-size:.9rem;margin:6px 0}
.research-report .rr-matrix th,.research-report .rr-matrix td{border:1px solid var(--line);padding:10px;text-align:center}
.research-report .rr-matrix thead th,.research-report .rr-matrix tbody th,.research-report .rr-matrix tfoot th{background:var(--bg);font-weight:650;font-size:.82rem;text-align:left}
.research-report .rr-matrix thead th{text-align:center}
.research-report .rr-matrix td b{font-size:1.35rem;font-variant-numeric:tabular-nums}
.research-report .m-warn{background:var(--q);color:var(--amber)}
.research-report .m-red{background:var(--tint-red);color:var(--red)}
.research-report .m-ok{background:var(--tint-green);color:var(--green)}
.research-report .m-tot{background:var(--bg);font-weight:700}
.research-report .rr-stat-strip{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:10px;margin:10px 0}
.research-report .rr-stat-strip>div{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:9px 12px}
.research-report .rr-stat-strip small{display:block;font-size:.78rem;color:var(--muted)}
.research-report .rr-stat-strip b{font-size:1.05rem;font-variant-numeric:tabular-nums}
.research-report .rr-pilot{background:var(--bg);border:1px solid var(--line);border-left:3px solid var(--amber);border-radius:6px;padding:10px 12px;margin:10px 0;font-size:.88rem}
.research-report .rr-legend{display:flex;flex-wrap:wrap;gap:14px;font-size:.82rem;color:var(--muted);margin-top:4px}
.research-report .sw{display:inline-block;width:11px;height:11px;border-radius:2px;margin-right:5px;vertical-align:middle}
.research-report .sw-muted{background:var(--muted);opacity:.65}.research-report .sw-accent{background:var(--accent)}
.research-report .rr-attr-split{display:grid;grid-template-columns:1.15fr 1fr;gap:14px;margin:12px 0;padding-bottom:12px;border-bottom:1px solid var(--line)}
.research-report .rr-attr-split:last-of-type{border-bottom:0;padding-bottom:0}
.research-report .rr-attr-box{min-width:0}
.research-report .rr-attr-box h4{margin:0 0 6px;font-size:.94rem}
.research-report .rr-compact{font-size:.84rem}
.research-report .rr-heatmap{width:100%;min-width:360px;border-collapse:collapse;font-size:.8rem;text-align:center}
.research-report .rr-heatmap th,.research-report .rr-heatmap td{border:1px solid var(--line);padding:7px 6px;white-space:nowrap}
.research-report .rr-heatmap th{background:var(--bg);font-weight:650;font-size:.76rem}
.research-report .rr-heatmap td b{display:block;font-size:.95rem;line-height:1.1}
.research-report .rr-heatmap td small{display:block;font-size:.66rem;color:var(--muted);line-height:1.15}
.research-report .rr-heatmap td.hm-diag{background:var(--q);font-weight:700}
.research-report .rr-heatmap td.hm-hi{background:var(--accent);color:var(--on-accent)}
.research-report .rr-heatmap td.hm-hi small{color:var(--on-accent);opacity:.92}
.research-report .rr-heatmap td.hm-mid{background:var(--tint-green);color:var(--ink)}
.research-report .rr-heatmap td.hm-zero{background:var(--surface)}
.research-report .rr-heatmap td.hm-na{background:var(--bg);color:var(--muted)}
.research-report .rr-st{display:inline-block;font-size:.74rem;font-weight:650;padding:2px 7px;border-radius:4px;border:1px solid var(--line);white-space:nowrap}
.research-report .st-ok{color:var(--green);border-color:var(--green)}
.research-report .st-na{color:var(--muted);background:var(--bg)}
.research-report .st-unav{color:var(--amber);border-color:var(--amber)}
.research-report .rr-mini-panel{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:12px;min-width:0}
.research-report .rr-mini-panel h4{margin:0 0 2px;font-size:.95rem}
.research-report .rr-sub-p{margin:0 0 6px;font-size:.78rem}
.research-report .rr-method-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:10px 0 14px}
.research-report .rr-method-item{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:12px}
.research-report .rr-method-item h4{margin:0 0 4px;font-size:.93rem}
.research-report .rr-method-item p{margin:0;font-size:.86rem;color:var(--muted);line-height:1.45}
.research-report .rr-exp{border-top:3px solid var(--accent)}
.research-report .rr-exp-lead{margin:0 0 12px;font-size:.95rem;line-height:1.5;max-width:90ch}
.research-report .rr-exp-facts{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:0 0 14px}
.research-report .rr-exp-facts>div{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:9px 12px;min-width:0}
.research-report .rr-exp-facts dt{font-size:.76rem;color:var(--muted);font-weight:600}
.research-report .rr-exp-facts dd{margin:2px 0 0;font-size:1.15rem;font-weight:720;font-variant-numeric:tabular-nums}
.research-report .rr-exp-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 22px;margin:0}
.research-report .rr-exp-field{padding:9px 0;border-top:1px solid var(--line);min-width:0}
.research-report .rr-exp-field dt{font-size:.8rem;font-weight:700;color:var(--ink);margin-bottom:3px}
.research-report .rr-exp-field dt span{display:inline-block;min-width:1.9em;color:var(--accent);font-variant-numeric:tabular-nums}
.research-report .rr-exp-field dd{margin:0;font-size:.88rem;line-height:1.5;color:var(--muted)}
.research-report .rr-exp-key dd{color:var(--ink)}
.research-report .rr-exp-concl{grid-column:1/-1}
.research-report .rr-exp-method{margin:0 0 6px}
.research-report .rr-exp-method>.rr-exp-fields{margin-top:6px}
.research-report .rr-exp-concl dd{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-top:4px}
.research-report .rr-can,.research-report .rr-cannot{border:1px solid var(--line);border-left:3px solid var(--green);border-radius:6px;padding:9px 12px;background:var(--tint-green);color:var(--ink)}
.research-report .rr-cannot{border-left-color:var(--amber);background:var(--tint-amber)}
.research-report .rr-can b,.research-report .rr-cannot b{font-size:.8rem}
.research-report .rr-can p,.research-report .rr-cannot p{margin:3px 0 0;font-size:.88rem;line-height:1.5}
.research-report .rr-evidence-title{margin:4px 0 10px;font-size:.84rem;font-weight:700;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}
.research-report .rr-solo{max-width:760px;margin-bottom:var(--rr-gap)}
@media (max-width:960px){.research-report .rr-exp-fields,.research-report .rr-exp-concl dd{grid-template-columns:1fr}.research-report .rr-exp-facts{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:960px){.research-report .rr-grid2,.research-report .rr-grid3,.research-report .rr-attr-split,.research-report .rr-subgrid,.research-report .rr-method-grid{grid-template-columns:1fr}}
@media (max-width:760px){.research-report .rr-kpi-grid{grid-template-columns:1fr}}"""
