"""Draw the README figures as static SVG, one light and one dark variant each.

    python scripts/make_readme_figures.py      # writes docs/img/readme_{architecture,results}_{light,dark}.svg

The numbers are copied from docs/results.md and docs/research.md (no data is read here); the Set C, regex and
injection counts are the ones `python main.py verify-results` recounts from evidence/.
"""
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parents[1] / 'docs' / 'img'
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans', Helvetica, Arial, sans-serif"

THEMES = {
    'light': {
        'text': '#1f2328', 'muted': '#59636e', 'band': '#f6f8fa', 'band_line': '#d1d9e0', 'arrow': '#818b98',
        'grid': '#d1d9e0', 'bar': '#afb8c1', 'accent': '#257de0',
        'llm': ('#f5f0ff', '#8250df'), 'code': ('#ffffff', '#818b98'),
        'data': ('#eaf5ff', '#1f6feb'), 'people': ('#edfbef', '#1a7f37'),
    },
    'dark': {
        'text': '#f0f6fc', 'muted': '#9198a1', 'band': '#151b23', 'band_line': '#3d444d', 'arrow': '#7d8590',
        'grid': '#3d444d', 'bar': '#656c76', 'accent': '#338ced',
        'llm': ('#271c45', '#a371f7'), 'code': ('#0d1117', '#7d8590'),
        'data': ('#0b2547', '#4493f8'), 'people': ('#0d2818', '#3fb950'),
    },
}


def text(x, y, s, size, fill, weight=400, anchor='start', spacing=0):
    ls = f' letter-spacing="{spacing}"' if spacing else ''
    return (f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
            f'text-anchor="{anchor}"{ls}>{escape(s)}</text>')


def svg(width, height, body, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" font-family="{FONT}" role="img">\n'
            f'<title>{escape(title)}</title>\n'
            '<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
            'orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" fill="context-stroke"/></marker></defs>\n'
            + '\n'.join(body) + '\n</svg>\n')


# ---------------------------------------------------------------- architecture
W, BOX_W, BOX_H, GAP, LEFT = 1240, 176, 74, 32, 12
COL = [LEFT + i * (BOX_W + GAP) for i in range(6)]
BANDS = [  # (label, top of band)
    ('EVERY NIGHT · one vendor pull per day', 14),
    ('ANY TIME · the analyst asks, reviews and decides', 160),
    ('INTEGRATIONS · local only, a person approves what is sent', 306),
]
BOXES = {  # key: (band, column, kind, title, line 1, line 2)
    'matriks': (0, 0, 'data', 'Matriks API', 'disclosure texts', '+ vendor records'),
    'collect': (0, 1, 'code', 'Collector', 'OK · PARTIAL · FAILED ·', 'SKIPPED, under a lock'),
    'duckdb': (0, 2, 'data', 'DuckDB', '4 tables; only init-db', 'creates a usable one'),
    'extract': (0, 3, 'llm', 'LLM extraction', 'local gemma4:e4b,', 'each text read twice'),
    'checks': (0, 4, 'code', 'Checks + defence', '17 review reasons, vendor', 'cross-check, LLM judge'),
    'morning': (0, 5, 'people', 'Morning list', 'importance in code,', 'reasons + KAP links'),
    'question': (1, 0, 'people', 'Analyst question', 'Turkish chat', 'or a guided form'),
    'agent': (1, 1, 'llm', 'LangGraph agent', 'LLM proposes a route,', 'code validates it'),
    'tools': (1, 2, 'code', 'Code tools + RAG', 'e5-large + reranker,', 'history, why it moved'),
    'answer': (1, 3, 'people', 'Answer', 'database records', 'with KAP links'),
    'kart': (1, 4, 'code', 'kap-kart', 'card from any pasted', 'public KAP text'),
    'review': (1, 5, 'people', 'Review panel', 'confirm / reject, bound', 'to one extraction'),
    'mcp': (2, 0, 'code', 'MCP server', '5 read-only tools', 'for local AI clients'),
    'n8n': (2, 1, 'code', 'n8n desk e-mails', 'weekdays, no amounts;', 'inactive for live use'),
    'queue': (2, 2, 'code', 'Desk e-mail', 'queued by the CLI,', 'LangGraph interrupt'),
    'onay': (2, 3, 'people', 'Approval at /onay', 'approve, or reject', 'with a reason'),
    'smtp': (2, 4, 'code', 'SMTP MCP client', '@masa.local only,', 'sent after approval'),
    'inbox': (2, 5, 'people', 'Desk inboxes', 'local Mailpit', ''),
}


def box_xy(key):
    band, col = BOXES[key][:2]
    return COL[col], BANDS[band][1] + 34


def architecture(theme):
    t = THEMES[theme]
    out = []
    for label, top in BANDS:
        out.append(f'<rect x="2" y="{top}" width="{W - 4}" height="{BOX_H + 50}" rx="14" fill="{t["band"]}" '
                   f'stroke="{t["band_line"]}"/>')
        out.append(text(LEFT + 8, top + 22, label, 12, t['muted'], 600, spacing=0.6))
    for key, (_, _, kind, title, l1, l2) in BOXES.items():
        x, y = box_xy(key)
        fill, stroke = t[kind]
        dash = ' stroke-dasharray="5 4"' if key == 'kart' else ''
        out.append(f'<rect x="{x}" y="{y}" width="{BOX_W}" height="{BOX_H}" rx="10" fill="{fill}" stroke="{stroke}" '
                   f'stroke-width="1.5"{dash}/>')
        out.append(f'<rect x="{x}" y="{y + 12}" width="4" height="{BOX_H - 24}" rx="2" fill="{stroke}"/>')
        cx = x + BOX_W / 2 + 2
        out.append(text(cx, y + 26, title, 14.5, t['text'], 600, 'middle'))
        out.append(text(cx, y + 45, l1, 12, t['muted'], anchor='middle'))
        if l2:
            out.append(text(cx, y + 61, l2, 12, t['muted'], anchor='middle'))

    def line(d, label=None, lx=0, ly=0, anchor='start'):
        out.append(f'<path d="{d}" fill="none" stroke="{t["arrow"]}" stroke-width="1.6" marker-end="url(#a)"/>')
        if label:
            out.append(text(lx, ly, label, 11.5, t['muted'], anchor=anchor))

    chains = [('matriks', 'collect', 'duckdb', 'extract', 'checks', 'morning'),
              ('question', 'agent', 'tools', 'answer'), ('queue', 'onay', 'smtp', 'inbox')]
    for chain in chains:
        for a, b in zip(chain, chain[1:]):
            (xa, ya), (xb, _) = box_xy(a), box_xy(b)
            line(f'M{xa + BOX_W + 2} {ya + BOX_H / 2} H{xb - 3}')
    # vertical links between bands
    for a, b, label in (('duckdb', 'tools', 'all past disclosures'), ('morning', 'review', 'flagged items')):
        (xa, ya), (_, yb) = box_xy(a), box_xy(b)
        cx = xa + BOX_W / 2
        line(f'M{cx} {ya + BOX_H + 2} V{yb - 3}', label, cx + 8, (ya + BOX_H + yb) / 2 + 4)
    # n8n delivers to the desk inboxes: route under the integration row
    (xn, yn), (xi, _) = box_xy('n8n'), box_xy('inbox')
    yb = yn + BOX_H
    line(f'M{xn + BOX_W / 2} {yb + 2} V{yb + 12} H{xi + BOX_W / 2} V{yb + 3}')
    # legend
    ly = BANDS[-1][1] + BOX_H + 50 + 26
    x = LEFT + 8
    for kind, name in (('llm', 'LLM'), ('code', 'code'), ('data', 'data'), ('people', 'what people see and decide')):
        fill, stroke = t[kind]
        out.append(f'<rect x="{x}" y="{ly - 11}" width="14" height="14" rx="3" fill="{fill}" stroke="{stroke}" '
                   'stroke-width="1.5"/>')
        out.append(text(x + 21, ly, name, 12.5, t['muted']))
        x += 34 + 7.2 * len(name)
    out.append(text(x + 10, ly, 'dashed: runs without licensed data  ·  the LLM reads, code decides, '
                    'a person confirms', 12.5, t['muted']))
    title = ('KAP Triage architecture: a nightly path from the Matriks API through local LLM extraction and code '
             'checks to the morning list; an any-time path from an analyst question through a LangGraph agent and '
             'code tools to a sourced answer, with a review panel and kap-kart; and local integrations (MCP server, '
             'n8n desk e-mails, and an SMTP MCP client that sends only after human approval).')
    return svg(W, ly + 12, out, title)


# ---------------------------------------------------------------- results
def results(theme):
    t = THEMES[theme]
    out = []
    bar_h, unit = 22, 15.0

    def panel(x0, heading, sub, rows, ref=None, label_w=262):
        out.append(text(x0, 24, heading, 16, t['text'], 600))
        out.append(text(x0, 44, sub, 12.5, t['muted']))
        bx = x0 + label_w
        top = 78
        span = max(v for _, _, v, _, _ in rows) * unit
        out.append(f'<line x1="{bx}" y1="{top - 8}" x2="{bx}" y2="{top + len(rows) * 52 - 12}" '
                   f'stroke="{t["grid"]}"/>')
        if ref is not None:
            rx = bx + ref[0] * unit
            out.append(f'<line x1="{rx}" y1="{top - 8}" x2="{rx}" y2="{top + len(rows) * 52 - 12}" '
                       f'stroke="{t["muted"]}" stroke-width="1"/>')
            out.append(text(rx + 4, top - 12, ref[1], 11.5, t['muted']))
        for i, (name, note, v, accent, tag) in enumerate(rows):
            y = top + i * 52
            out.append(text(x0, y + 10, name, 13.5, t['text'], 600 if accent else 400))
            out.append(text(x0, y + 27, note, 12, t['muted']))
            w = v * unit
            colour = t['accent'] if accent else t['bar']
            if w:
                r = min(4, w / 2)
                out.append(f'<path d="M{bx} {y - 2} H{bx + w - r} Q{bx + w} {y - 2} {bx + w} {y - 2 + r} '
                           f'V{y - 2 + bar_h - r} Q{bx + w} {y - 2 + bar_h} {bx + w - r} {y - 2 + bar_h} '
                           f'H{bx} Z" fill="{colour}"/>')
            out.append(text(bx + w + 7, y + 14, str(v), 14, t['text'], 600))
            out.append(text(bx + w + 7 + 11 * len(str(v)) + 6, y + 14, tag, 12, t['muted']))
        return span

    panel(8, 'Silent amount or currency errors per 100 disclosures',
          'a wrong amount or currency shown without a warning · lower is better', [
              ('Regex, no LLM', 'strongest regex in the repo · Set C', 25, False, 'comparison'),
              ('Frozen LLM prompt', 'unseen texts · Set B', 4, False, 'FAIL'),
              ('LLM + code checks', 'unseen texts · Set C, one reading', 1, True,
               'PASS · 95% upper bound 4.7% · 11 sent to a person'),
          ], ref=(1, 'pass bar: at most 1'))
    out.append(f'<line x1="760" y1="12" x2="760" y2="214" stroke="{t["grid"]}"/>')
    panel(790, 'Hidden-instruction attacks passed silently',
          'of 18 sealed attacks, bar at most 1 · one wording, texts with a vendor record', [
              ('No defence', 'same 18 texts', 9, False, ''),
              ('Layered defence', 'vendor cross-check + LLM judge', 0, True, '95% upper bound 15.3%'),
          ], label_w=200)
    out.append(text(790, 205, 'Cost: 3 extra flags in 200 normal texts (bar at most 6).', 12, t['muted']))
    out.append(text(8, 238, 'Frozen runs on licensed data, Nov 2026, each under a rule written before it ran. '
                    'Set C, regex and injection counts are recounted from evidence/ by python main.py verify-results.',
                    12, t['muted']))
    title = ('Results: silent amount or currency errors per 100 disclosures were 25 for the strongest regex on Set C, '
             '4 for the frozen LLM prompt on unseen Set B (fail, bar at most 1) and 1 for the LLM with code checks on '
             'unseen Set C (pass; 95% upper bound 4.7%; 11 sent to a person). Hidden-instruction attacks that passed '
             'silently fell from 9 to 0 of 18 with the layered defence, at 3 extra flags in 200 normal texts.')
    return svg(1240, 250, out, title)


if __name__ == '__main__':
    for theme in THEMES:
        (OUT / f'readme_architecture_{theme}.svg').write_text(architecture(theme), encoding='utf-8')
        (OUT / f'readme_results_{theme}.svg').write_text(results(theme), encoding='utf-8')
        print(f'wrote readme_architecture_{theme}.svg, readme_results_{theme}.svg')
