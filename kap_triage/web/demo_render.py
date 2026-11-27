"""Pure HTML/SVG rendering and text normalization helpers shared by the local web panel and public demo.

Contains zero database, network, model, or third-party dependencies so the isolated demo wheel
can import it directly without pulling in local panel modules.
"""

from datetime import date
from html import escape as _escape

OW, OH = 640, 236
OPAD_L, OPAD_R, OPAD_T, OPAD_B = 46, 18, 22, 34
_TR_MONTHS = ('Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara')


def _as_date(d):
    if isinstance(d, str):
        return date.fromisoformat(d[:10])
    return d


def normalize_text(text):
    """Collapse internal whitespace runs and strip leading/trailing whitespace."""
    return ' '.join((text or '').split())


def tr_pct(x):
    """Format a percentage point number with explicit sign and Turkish decimal comma."""
    return ('+' if x >= 0 else '') + f'{x:.1f}'.replace('.', ',') + '%'


def _short_date(d):
    dt = _as_date(d)
    return f'{dt.day} {_TR_MONTHS[dt.month - 1]}'


def _full_date(d):
    dt = _as_date(d)
    return f'{dt.day} {_TR_MONTHS[dt.month - 1]} {dt.year}'


def render_journey(steps, caption=None, heading='Bildirimin yolculuğu'):
    """Render the 5-stage disclosure journey: kaynak, çıkarım, doğrulama, finansal öncelik, insan incelemesi."""
    tone_cls = {'warn': ' jwarn', 'flag': ' jflag', 'ok': ' jok'}
    nodes = ''.join(
        f'<div class="jstep{tone_cls.get(tone, "")}"><small>{_escape(str(num))}</small><b>{_escape(str(title))}</b>'
        f'<span>{_escape(str(detail))}</span></div>'
        for num, title, detail, tone in steps
    )
    note = f'<p class="note-line">{_escape(str(caption))}</p>' if caption else ''
    return f'<div class="journey-wrap"><h3>{_escape(str(heading))}</h3><div class="journey">{nodes}</div>{note}</div>'


def overview_svg(symbol, data, *, label_outside=False):
    """Labeled inline SVG for stock vs XU100 on the same pre-reaction base date, with broken XU100 gaps."""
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
    oh = OH + 10 if label_outside else OH
    pad_t = 32 if label_outside else OPAD_T
    x = lambda i: OPAD_L + i * (OW - OPAD_L - OPAD_R) / (n - 1)
    y = lambda v: pad_t + (hi - v) * (oh - pad_t - OPAD_B) / (hi - lo)
    pts_str = lambda seq: ' '.join(f'{x(i):.1f},{y(v):.1f}' for i, v in seq)

    label = f'{symbol} ve XU100 tepki grafiği'
    if not label_outside:
        label += f' ({_full_date(data["base_day"])} = 100)'
    parts = [f'<svg class="price-svg" viewBox="0 0 {OW} {oh}" role="img" aria-label="{_escape(label)}">']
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
            f'style="fill:var(--muted);font-size:var(--price-label-size,11px)">{tick:.0f}</text>'
        )
    mx = x(mark_i)
    parts.append(
        f'<line x1="{mx:.1f}" x2="{mx:.1f}" y1="{pad_t}" y2="{oh - OPAD_B}" '
        'style="stroke:var(--amber);stroke-width:1.6;stroke-dasharray:4 3"/>'
    )
    if label_outside:
        if mx < OPAD_L + 75:
            lbl_anchor, lbl_x = 'start', max(float(OPAD_L), mx)
        elif mx > OW - OPAD_R - 75:
            lbl_anchor, lbl_x = 'end', min(float(OW - OPAD_R), mx)
        else:
            lbl_anchor, lbl_x = 'middle', mx
        lbl_y = 14
    else:
        lbl_anchor = 'start' if mx < OW - 110 else 'end'
        lbl_x = mx + (5 if lbl_anchor == 'start' else -5)
        lbl_y = pad_t + 11
    parts.append(
        f'<text x="{lbl_x:.1f}" y="{lbl_y}" text-anchor="{lbl_anchor}" '
        'style="fill:var(--amber);font-size:var(--price-label-size,11px);font-weight:600">'
        f'Tepki günü ({_escape(_short_date(data["reaction_day"]))})</text>'
    )
    for seg in data['index_segments']:
        if len(seg) >= 2:
            parts.append(
                f'<polyline points="{pts_str(seg)}" '
                'style="fill:none;stroke:var(--price-index,var(--muted));stroke-width:1.8;stroke-dasharray:5 3"/>'
            )
        else:
            i, v = seg[0]
            parts.append(
                f'<circle cx="{x(i):.1f}" cy="{y(v):.1f}" r="2.5" style="fill:var(--price-index,var(--muted))"/>'
            )
    parts.append(
        f'<polyline points="{pts_str(list(enumerate(v for _, v in s)))}" '
        'style="fill:none;stroke:var(--price-stock,var(--accent));stroke-width:2.4"/>'
    )
    x_ticks = [(0, _short_date(s[0][0]), 'start'), (n - 1, _short_date(s[-1][0]), 'end')]
    if 1 < mark_i < n - 2:
        x_ticks.insert(1, (mark_i, _short_date(s[mark_i][0]), 'middle'))
    for i, text, anchor in x_ticks:
        parts.append(
            f'<text x="{x(i):.1f}" y="{oh - 10}" text-anchor="{anchor}" '
            f'style="fill:var(--muted);font-size:var(--price-label-size,11px)">{_escape(text)}</text>'
        )
    parts.append('</svg>')
    return ''.join(parts)
