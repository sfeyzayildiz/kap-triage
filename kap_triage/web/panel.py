"""Panel pages: chat with the agent (start page) and the morning list per sector desk, with a human
confirm step for flagged items. The routes are in app.py (FastAPI); this module renders the HTML.

Local only (binds 127.0.0.1). Reads the saved morning list data/morning_<day>.jsonl (no LLM,
no network). Desk = Matriks sector of the symbol (table symbol_sectors), optionally grouped by
DESKS below ({"sector name": "desk name"}, filled after the sector load); no sector -> "Atanmamış".
Reviewer decisions for flagged items are appended to data/review_log.jsonl (not the DB, so the
panel never holds a DB lock the nightly job needs). Latest decision per news_id wins.
All text is HTML-escaped (KAP text is external input); KAP links are shown only for kap.org.tr.

Reading map (search for these names; the last part is tests only):
  1. data loading: load_sectors, load_reviews, record_review, available_days, sources_for_items
  2. page frame and safety: CSS, page, reads_db / window_block (no DB read in the night window)
  3. day page: render_item, look_first_box, render_day; themes: render_themes_index, render_week
  4. overview /genel and review history /kontroller: column_chart, flag_chart, render_overview, render_reviews
  5. request helpers used by app.py: theme_back, safe_back, with_message, host_ok
  6. main: command line (tests are in tests/)

Usage:
  python main.py panel [--sample]     # http://127.0.0.1:8765 (chat), /genel (overview), /days (morning lists)
  python main.py panel --stats        # counts only: confirmed / rejected, overall and per reason code
"""

import argparse
import glob
import html
import json
import os
import re
from collections import Counter
from datetime import date, datetime
from urllib.parse import parse_qs, parse_qsl, urlencode, urlparse

import kap_triage.web.chat as chat
import kap_triage.web.form as form
import kap_triage.web.reliability as reliability
import kap_triage.web.watchlist as watchlist
from kap_triage.settings import settings

DB_PATH = settings.path('kap.duckdb')
DESKS = {}  # sector name -> desk name; empty until the sector names are known
LOG_PATH = settings.path('review_log.jsonl')
# bind address: 127.0.0.1 on the Mac; the Docker image sets PANEL_HOST=0.0.0.0 and compose publishes
# the port on 127.0.0.1 only, so the panel stays local either way (docs/docker.md)
HOST = os.environ.get('PANEL_HOST', '127.0.0.1')
LOCAL_NAMES = ('127.0.0.1', 'localhost')  # accepted Origin / Referer hosts
HOST_NAMES = LOCAL_NAMES + (
    'panel',
)  # accepted Host header names; 'panel' = the compose service n8n calls (n8n/desk_routing.json)
PORT = 8765
UNASSIGNED = 'Atanmamış'
SAMPLE = False  # --sample: made-up data in sample/data/ (kap_triage/sample.py); every page says so
SAMPLE_BANNER = (
    '<div class="card high"><b>Örnek veri.</b> Şirketler, bildirimler, tutarlar, sektörler ve fiyatlar '
    'uydurmadır; gerçek veri lisans gereği paylaşılmaz. Sabah listeleri gerçek gece zinciriyle üretildi, '
    'yalnızca model cevapları önceden yazıldı. KAP linkleri gerçek bir bildirime gitmez. Sohbet, konu araması, '
    'bildirim kartı ve şirket özeti yerel Ollama ister (arama ve benzer bildirimler ayrıca embedding modeli); '
    'diğer sayfalar modelsiz çalışır. '
    'Başlamak için: <a href="/genel">Genel bakış</a>.</div>'
)
DECISIONS = {'confirm': 'Doğru (KAP metniyle kontrol ettim)', 'reject': 'Yanlış (çıkarım hatalı)'}
DAY_RE = re.compile(r'^\d{4}-\d{2}-\d{2}\Z')
KAP_RE = re.compile(r'^https://(www\.)?kap\.org\.tr/')
SAMPLE_KAP_RE = re.compile(r'^https://(www\.)?kap\.org\.tr/tr/Bildirim/ornek-')


def valid_day(value):
    """True only for an exact YYYY-MM-DD real calendar date (no trailing newline, no impossible dates)."""
    if not isinstance(value, str) or not DAY_RE.fullmatch(value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True

e = lambda x: html.escape('' if x is None else str(x))


def load_sectors(path=DB_PATH):
    """symbol -> sector name; {} if the table is not loaded yet (one short read)."""
    import duckdb

    if not os.path.exists(path):
        return {}
    con = duckdb.connect(path, read_only=True)
    try:
        if not con.execute(
            "SELECT count(*) FROM information_schema.tables WHERE table_name='symbol_sectors'"
        ).fetchall()[0][0]:
            return {}
        return {s: pretty_sector(n) for s, n in con.execute('SELECT symbol,sector_name FROM symbol_sectors').fetchall()}
    finally:
        con.close()


def load_symbols(path=DB_PATH):
    """Disclosure symbols for the form's drop-down (one short read); empty without a DB."""
    import duckdb

    if not os.path.exists(path):
        return set()
    con = duckdb.connect(path, read_only=True)
    try:
        return {
            r[0] for r in con.execute('SELECT DISTINCT symbol FROM disclosures WHERE symbol IS NOT NULL').fetchall()
        }
    finally:
        con.close()


ASCII_TR = {
    'ESYA': 'EŞYA',
    'ULASIM': 'ULAŞIM',
    'TAS': 'TAŞ',
}  # Matriks names written without Turkish letters (display only)
SMALL_WORDS = {'ve', 'ile', 'veya'}


def pretty_sector(name):
    """Display form of a Matriks sector name: spacing around commas and dashes, Turkish title case. Data unchanged."""
    if not name:
        return name
    import re as _re

    s = _re.sub(r'\s*,\s*', ', ', name.strip())
    s = _re.sub(r'\s*-\s*', ' - ', s)
    words = []
    for w in s.split():
        w = ASCII_TR.get(w.upper().strip(','), w.strip(',')) + (',' if w.endswith(',') else '')
        low = w.replace('İ', 'i').replace('I', 'ı').lower()
        if words and low.strip(',') in SMALL_WORDS:
            words.append(low)
        else:
            first = low[0]
            words.append(({'i': 'İ', 'ı': 'I'}.get(first) or first.upper()) + low[1:])
    return ' '.join(words)


def desk_of(symbol, sectors, desks):
    sector = sectors.get(symbol)
    if not sector:
        return UNASSIGNED
    return desks.get(sector, sector)


def by_desk(items, sectors, desks):
    """desk -> items (morning priority order); desks with something to look at first come first."""
    from kap_triage.analysis.morning import priority

    groups = {}
    for i in sorted(items, key=priority):
        groups.setdefault(desk_of(i['symbol'], sectors, desks), []).append(i)

    def look(i):
        return i['importance']['needs_review'] or i['importance']['level'] == 'high'

    return dict(sorted(groups.items(), key=lambda kv: (-sum(look(i) for i in kv[1]), kv[0] == UNASSIGNED, kv[0])))


def load_reviews(path=None):
    """news_id -> latest decision record (path None = the current LOG_PATH)."""
    path = LOG_PATH if path is None else path
    out = {}
    if path and os.path.exists(path):
        with open(path, encoding='utf-8') as f:
            for line in f:
                if line.strip():
                    r = json.loads(line)
                    out[r['news_id']] = r
    return out


def record_review(news_id, day, decision, note, path=None, now=None, reasons=None):
    """reasons: the flag codes shown at review time, so later rebuilds of the day cannot change the stats."""
    if decision not in DECISIONS:
        raise ValueError('decision')
    path = LOG_PATH if path is None else path
    r = {
        'news_id': str(news_id),
        'day': day,
        'decision': decision,
        'note': (note or '')[:500],
        'at': (now or datetime.now()).isoformat(timespec='seconds'),
    }
    if reasons is not None:
        r['reasons'] = list(reasons)
    with open(path, 'a', encoding='utf-8') as f:
        f.write(json.dumps(r, ensure_ascii=False) + '\n')
    return r


def available_days():
    days = [os.path.basename(p)[len('morning_') : -len('.jsonl')] for p in glob.glob(settings.path('morning_*.jsonl'))]
    return sorted((d for d in days if valid_day(d)), reverse=True)


def kap_link(url, news_id=None):
    if url and SAMPLE_KAP_RE.match(url):
        local = f' · <a href="#s{e(news_id)}">yerel kaynak</a>' if news_id else ''
        return f'<span class="badge">Örnek kaynak</span>{local}'
    return (
        f'<a href="{e(url)}" target="_blank" rel="noopener noreferrer">KAP</a>'
        if url and KAP_RE.match(url)
        else f'<span class="muted">KAP linki geçersiz: {e(url)}</span>'
    )


# Dark tokens are shared by the explicit dark theme and the opt-in system theme.
DARK = (
    '--bg:#14171a;--surface:#1d2227;--ink:#f0f3f5;--muted:#b5bfc9;--line:#424c56;'
    '--accent:#adc7dc;--on-accent:#141b22;--q:#283845;'
    '--amber:#f0bc82;--red:#ffa7a3;--green:#91d2b4;--tint-red:#302527;--tint-green:#23312c;'
    '--shadow:0 2px 8px #0004;color-scheme:dark'
)
THEMES = ('auto', 'dark', 'light')  # the switch cycles in this order
THEME_LABELS = {'light': 'Açık', 'dark': 'Koyu', 'auto': 'Sistem'}
CSS = (
    """:root{--bg:#f4f6f7;--surface:#fff;--ink:#191e23;--muted:#4e5a65;--line:#cdd5dc;
--accent:#375771;--on-accent:#fff;--q:#e8eff4;
--amber:#824610;--red:#a13a3a;--green:#25644e;--tint-red:#fbefee;--tint-green:#eaf5ef;
--shadow:0 2px 8px #1727350d;color-scheme:light}
@media (prefers-color-scheme: dark){:root[data-theme=auto]{"""
    + DARK
    + """}}
:root[data-theme=dark]{"""
    + DARK
    + """}
*{box-sizing:border-box}body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;background:var(--bg);
color:var(--ink);font-variant-numeric:tabular-nums;line-height:1.55;overflow-wrap:anywhere}
header.top{position:relative;z-index:20;background:var(--surface);border-bottom:1px solid var(--line)}
.topin,main{max-width:1120px;margin:0 auto;padding-inline:clamp(16px,4vw,36px)}
.masthead{min-height:62px;display:flex;align-items:center;justify-content:space-between;gap:12px;
border-bottom:1px solid var(--line)}
.brand{color:var(--ink);font-size:1.25rem;font-weight:750;text-decoration:none}.brand span{color:var(--accent)}
.theme{padding:6px 10px;border:1px solid var(--line);border-radius:6px;font-size:.89rem;text-decoration:none}
nav{display:flex;flex-wrap:wrap;align-items:center;gap:2px 6px;padding:6px 0}
nav a,nav summary{display:block;color:var(--ink);text-decoration:none;font-size:.93rem;
font-weight:600;padding:9px 10px;border-radius:6px}
nav a:hover,nav summary:hover,.theme:hover{background:var(--q);color:var(--accent)}
summary{cursor:pointer}nav summary{display:list-item}
.tools{position:relative}.tool-links{position:absolute;top:100%;left:0;min-width:11rem;padding:4px;
background:var(--surface);border:1px solid var(--line);border-radius:8px;box-shadow:var(--shadow)}
main{padding-block:clamp(20px,4vw,40px) 48px}
h1{font-size:clamp(1.75rem,4vw,2.625rem);line-height:1.15;margin:0 0 12px}
h2{font-size:clamp(1.15rem,2.3vw,1.45rem);line-height:1.3;margin:28px 0 10px}
a{color:var(--accent);text-underline-offset:.18em}
:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:12px 16px;margin:10px 0}
.card,.review,.source-box,#son,#piyasa{scroll-margin-top:16px}
.source-box{margin:8px 0;padding:8px 10px;border:1px solid var(--line);border-radius:6px;background:var(--bg)}
.source-box .src{margin:4px 0}
main>.card.high:first-child{padding:6px 12px;margin:0 0 10px;font-size:.84rem;line-height:1.38}
.card[id^=c]>div:not([class]):has(+.src),.card[id^=c]>div:not([class]):has(+div:not([class])){font-weight:600;margin-top:4px}
.flag{border-left:4px solid var(--red)}.high{border-left:4px solid var(--amber)}
.badge{display:inline-block;font-size:.75rem;font-weight:600;padding:1px 8px;border-radius:10px;border:1px solid var(--line);
color:var(--muted);margin-left:6px}.badge.high{color:var(--amber);border-color:var(--amber)}
.badge.flag{color:var(--red);border-color:var(--red)}.badge.done{color:var(--green);border-color:var(--green)}a.badge{text-decoration:none}
.muted{color:var(--muted);font-size:.9rem}
.review{background:var(--tint-red);padding:8px;border-radius:6px;margin-top:6px}.done{background:var(--tint-green)}
.review form{display:flex;flex-wrap:nowrap;align-items:center;gap:8px;margin-top:6px}
.review form input[type=text]{flex:1 1 180px;width:auto;min-width:140px}
.review form button{background:var(--surface);color:var(--ink);border:1.5px solid var(--line);margin-right:0;white-space:nowrap}
.review button[value=confirm]{color:var(--green);border-color:var(--green)}
.review button[value=confirm]:hover{background:var(--tint-green)}
.review button[value=reject]{color:var(--red);border-color:var(--red)}
.review button[value=reject]:hover{background:var(--tint-red)}
button,.action{font:inherit;background:var(--accent);color:var(--on-accent);border:0;border-radius:6px;
padding:8px 12px;cursor:pointer}
button{margin-right:6px}.action{display:inline-block;font-weight:600;text-decoration:none}
.action:hover{text-decoration:underline}
input,select,textarea{font:inherit;color:var(--ink);background:var(--surface);border:1px solid var(--line);border-radius:6px;padding:6px 8px}
input[type=text]{width:60%}
.choices{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:12px;margin-top:12px}
.choice{display:flex;flex-direction:column;gap:4px;background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:14px;color:var(--ink);text-decoration:none}
.choice:hover{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent)}.choice .ic{font-size:1.4rem;color:var(--accent)}
.choice.free{border-style:dashed}
.src{border-left:3px solid var(--line);padding:2px 0 2px 10px;margin:6px 0;font-size:.9rem}.src mark{background:transparent;color:var(--accent);font-weight:700}
.chart{margin:8px 0 2px}.chart svg{width:100%;max-width:440px;height:auto;display:block}.chart figcaption{font-size:.8rem}.k.s{color:var(--accent)}.k.i{color:var(--muted)}
form.guided{display:grid;grid-template-columns:1fr 1fr;gap:10px 16px;background:var(--surface);border:1px solid var(--line);
border-radius:8px;padding:14px}
form.guided label{display:flex;flex-direction:column;font-size:.85rem;color:var(--muted);gap:4px}
form.guided .wide{grid-column:1/-1}form.guided input[type=text]{width:100%}form.guided button{justify-self:start}
@media (max-width:760px){.review form{flex-wrap:wrap}.review form input[type=text]{flex:1 1 100%}
.tools[open]{flex-basis:100%}.tool-links{position:static}}
@media (max-width:640px){form.guided{grid-template-columns:1fr}input[type=text]{width:100%}
.masthead{min-height:52px}nav{gap:0 2px}nav a,nav summary{padding:7px 8px}}"""
    + chat.CSS
    + reliability.CSS
    + """
.tile{border-top:3px solid var(--accent);box-shadow:var(--shadow)}
.tile b{font-size:clamp(1.85rem,4vw,2.5rem);line-height:1.15}
.tiles{grid-template-columns:repeat(auto-fit,minmax(min(100%, 155px),1fr))}
table.t th{overflow-wrap:normal}"""
)


def page(title, body, extra_css=''):
    """Render the shared frame with optional page-specific styles."""
    return (
        f'<!doctype html><html lang="tr"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)}</title>'
        f'<style>{CSS}{extra_css}</style></head><body>{chat.HEADER}<main>'
        f'{SAMPLE_BANNER if SAMPLE else ""}{body}</main></body></html>'
    )


WINDOW_MSG = "Gece toplama penceresi (23:40-23:50): veritabanına dokunulmuyor. 23:50'den sonra tekrar deneyin."


def reads_db(path, query=''):
    """GET routes that open the DB (day page: sectors, prices, source sentences; desks JSON: sectors;
    form step 2 with a company: symbols; themes: counts, sectors, links)."""
    if re.match(r'^/(day|api/v1/desks)/', path) or path == '/themes' or path.startswith('/themes/'):
        return True
    if path == '/form':
        kind = (parse_qs(query).get('type') or [None])[0]
        return kind in form.TYPES and 'symbol' in form.FIELDS[kind]
    return False


def window_block(path, query, now):
    """known_issues C6: no DB read during the nightly collection; the page says so (503) instead."""
    if not chat.in_collection_window(now) or not reads_db(path, query):
        return None
    if path.startswith('/api/'):
        return (
            503,
            json.dumps({'error': 'collection window', 'retry_after': '23:50'}),
            'application/json; charset=utf-8',
        )
    return (503, page('Gece toplama', f'<p>{WINDOW_MSG}</p>'))


def sources_for_items(items, db=DB_PATH):
    """{news_id: (sentence, spans)} for items with an amount (one short read-only connection); errors -> {}."""
    import duckdb
    from kap_triage.analysis.defence import source_sentence

    ids = [i['news_id'] for i in items if i.get('amount') is not None]
    if not ids or not os.path.exists(db):
        return {}
    try:
        con = duckdb.connect(db, read_only=True)
        try:
            marks = ','.join('?' for _ in ids)
            rows = con.execute(f'SELECT news_id,aciklama FROM disclosures WHERE news_id IN ({marks})', ids).fetchall()
        finally:
            con.close()
    except Exception:
        return {}
    amount = {i['news_id']: i['amount'] for i in items}
    return {str(n): source_sentence(t, amount[str(n)]) for n, t in rows if str(n) in amount}


def source_html(source):
    """The amount's sentence, verbatim and escaped, the amount marked; None (text not read) -> nothing."""
    if source is None:
        return ''
    sentence, spans = source
    if sentence is None:
        return '<div class="src muted">Kaynak cümle: tutar metinde aynen geçmiyor; KAP metnini okuyun.</div>'
    parts, pos = [], 0
    for a, b in spans:
        parts.append(e(sentence[pos:a]) + '<mark>' + e(sentence[a:b]) + '</mark>')
        pos = b
    parts.append(e(sentence[pos:]))
    return f'<div class="src">Kaynak cümle: “{"".join(parts)}”</div>'


TR_MONTHS = ('Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara')
TR_MONTHS_FULL = (
    'Ocak',
    'Şubat',
    'Mart',
    'Nisan',
    'Mayıs',
    'Haziran',
    'Temmuz',
    'Ağustos',
    'Eylül',
    'Ekim',
    'Kasım',
    'Aralık',
)


def tr_time(at):
    """ "2026-11-10T00:41:50" -> "10 Kas 2026 00:41"; anything unreadable is shown as it is."""
    try:
        t = datetime.fromisoformat(str(at))
    except ValueError:
        return str(at)
    return f'{t.day} {TR_MONTHS[t.month - 1]} {t.year} {t:%H:%M}'


def render_item(item, day, review, chart='', source=None, watched=None, back=None):
    from kap_triage.analysis.morning import LEVEL_TR, REVIEW_TR, reaction_text, reason_text, tr_num

    imp = item['importance']
    cls = 'flag' if imp['needs_review'] else ('high' if imp['level'] == 'high' else '')
    score = f' · skor {e(imp["score"])}'
    badges = f'<span class="badge {"high" if imp["level"] == "high" else ""}">{e(LEVEL_TR.get(imp["level"], imp["level"]))}{score}</span>'
    if imp['needs_review']:
        badges += (
            f'<a class="badge flag" href="#r{e(item["news_id"])}">kontrol et ↓</a>'
            if not review
            else '<span class="badge done">kontrol edildi ✓</span>'
        )
    if watched:
        badges += '<span class="badge">takipte</span>'  # neutral: green is "kontrol edildi"
    from kap_triage.assistant.names import company_label

    nid = item['news_id']
    out = [
        f'<div class="card {cls}" id="c{e(nid)}"><b>{e(company_label(item["symbol"], short=True))}</b> '
        f'<span class="muted">{e(item["symbol"])}</span>{badges} · {kap_link(item.get("kap_url"), news_id=nid)}'
    ]
    if item.get('amount') is not None:
        out.append(f'<div>Tutar: {e(tr_num(item["amount"], 0))} {e(item.get("currency"))}</div>')
    if item.get('amount') is not None:
        if source is None:
            src_body = '<div class="src muted">Kaynak metin okunamadı; KAP bildirimini kontrol edin.</div>'
        else:
            src_body = source_html(source)
            if source[0] is not None:
                src_body += '<div class="muted">Tutar kaynak metinde eşleşti (analist doğrulamasından ayrıdır).</div>'
    else:
        src_body = '<div class="src muted">Tutar çıkarılmadığı için kaynak cümle eşleştirmesi yapılmadı.</div>'
    out.append(
        f'<div class="source-box" id="s{e(nid)}"><div class="muted"><b>Kaynak bölümü</b> · '
        f'{kap_link(item.get("kap_url"), news_id=nid)}</div>{src_body}</div>'
    )
    reasons = [reason_text(r) for r in imp.get('reasons', [])]
    if reasons:
        out.append(f'<div>Neden: {e("; ".join(reasons))}</div>')
    if item.get('reaction'):
        out.append(f'<div class="muted">Fiyat: {e(reaction_text(item["reaction"]))}</div>')
    out.append(chart or '')  # built by charts.py from numbers only
    if imp['needs_review']:
        codes = '; '.join(REVIEW_TR.get(c, c) for c in imp['needs_review_reasons'])
        if review:
            out.append(
                f'<div class="review done">Kontrol edildi: {e(DECISIONS[review["decision"]])} '
                f'({e(tr_time(review["at"]))}){" - " + e(review["note"]) if review.get("note") else ""}</div>'
            )
        else:
            out.append(
                f'<div class="review" id="r{e(item["news_id"])}"><b>KONTROL ET:</b> {e(codes)}<br>'
                f'<form method="post" action="/review">'
                f'<input type="hidden" name="news_id" value="{e(item["news_id"])}">'
                f'<input type="hidden" name="day" value="{e(day)}">'
                f'<input type="text" name="note" maxlength="500" placeholder="not (isteğe bağlı)"> '
                + ''.join(f'<button name="decision" value="{k}">{e(v)}</button>' for k, v in DECISIONS.items())
                + '</form></div>'
            )
    if watched is not None:
        act, lbl = ('remove', 'Takipten çıkar') if watched else ('add', 'Takibe al')
        out.append(
            f'<form method="post" action="/takip" class="watch">'  # secondary look: WATCH_CSS
            f'<input type="hidden" name="symbol" value="{e(item["symbol"])}">'
            f'<input type="hidden" name="action" value="{act}">'
            f'<input type="hidden" name="back" value="{e(back or "")}">'
            f'<button>{lbl}</button></form>'
        )
    out.append('</div>')
    return ''.join(out)


LOOK_FIRST_MAX = 3


def look_first_box(items, reviews, base=''):
    """ "Önce bak": up to 3 look-first items (high or flagged) in the morning list's order, each with its reasons
    through the same path as the cards and a link to its card.
    base: the day page's address when the box is shown elsewhere (overview); '' on the day page itself."""
    from kap_triage.analysis.morning import REVIEW_TR, priority, reason_text
    from kap_triage.assistant.names import company_label

    look = sorted(
        [i for i in items if i['importance']['needs_review'] or i['importance']['level'] == 'high'], key=priority
    )
    if not look:
        return ''
    rows = []
    for i in look[:LOOK_FIRST_MAX]:
        imp = i['importance']
        why = [reason_text(r) for r in imp.get('reasons', [])]
        if imp['needs_review'] and i['news_id'] not in reviews:
            why = ['kontrol et: ' + ', '.join(REVIEW_TR.get(c, c) for c in imp['needs_review_reasons'])] + why
        rows.append(
            f'<li><a href="{e(base)}#c{e(i["news_id"])}"><b>{e(company_label(i["symbol"], short=True))}</b></a> '
            f'<span class="muted">{e(i["symbol"])}</span>: {e("; ".join(why) or "yüksek önem")}</li>'
        )
    more = (
        f'<p class="muted">ve {len(look) - LOOK_FIRST_MAX} bildirim daha (aşağıda)</p>'
        if len(look) > LOOK_FIRST_MAX
        else ''
    )
    return f'<div class="card high look"><b>Önce bak ({len(look)})</b><ol>{"".join(rows)}</ol>{more}</div>'


WATCH_CSS = (
    'form.watch{margin-top:6px}'
    'form.watch button{background:transparent;color:var(--muted);border:1px solid var(--line);font-size:.82rem;padding:2px 8px}'
    'form.watch button:hover{color:var(--accent);border-color:var(--accent)}'
)


def render_day(
    day,
    items,
    sectors,
    desks,
    reviews,
    charts=None,
    sources=None,
    watch=None,
    only_watched=False,
    query='',
    watch_broken=False,
):
    watch_set = set(watch or ())
    watch_active = watch is not None and not watch_broken
    watched_items = [i for i in items if i['symbol'] in watch_set] if watch_active else []
    filtered = only_watched and watch_active
    shown = watched_items if filtered else items
    groups = by_desk(shown, sectors, desks)
    flagged = [i for i in shown if i['importance']['needs_review']]
    done = sum(i['news_id'] in reviews for i in flagged)
    body = [chat.NAV + f'<h1>Sabah listesi: {e(day)}</h1>']
    if watch_broken:
        body.append(f'<div class="card flag">{e(watchlist.MESSAGES["broken"])}</div>')
    elif watch_active:
        all_a = f'<a href="/day/{e(day)}">Tümü</a>'
        only_a = f'<a href="/day/{e(day)}?{FILTER_PARAM}=1">Sadece takip ettiklerim ({len(watched_items)})</a>'
        body.append(f'<p>{all_a if filtered else f"<b>{all_a}</b>"} · {f"<b>{only_a}</b>" if filtered else only_a}</p>')
        msg = takip_message(query)
        if msg:
            body.append(msg)
    body.append(
        f'<p>{len(shown)} bildirim, {len(groups)} masa; kontrol gereken {len(flagged)}, kontrol edilen {done}.</p>'
    )
    if not shown:
        body.append(
            '<p>Bu gün takip listenizdeki şirketlerden bildirim yok.</p>'
            if filtered and items
            else '<p>Bu gün yeni iş ilişkisi bildirimi yok.</p>'
        )
    body.append(look_first_box(shown, reviews))
    back = f'/day/{day}?{FILTER_PARAM}=1' if filtered else f'/day/{day}'
    for desk, its in groups.items():
        body.append(f'<h2>{e(desk)} ({len(its)})</h2>')
        body += [
            render_item(
                i,
                day,
                reviews.get(i['news_id']),
                (charts or {}).get(i['news_id'], ''),
                (sources or {}).get(i['news_id']),
                watched=(i['symbol'] in watch_set) if watch_active else None,
                back=back if watch_active else None,
            )
            for i in its
        ]
    body.append(
        '<p class="muted">Kaynak: KAP bildirimleri ve Matriks verisi. Skor kurallı bir sıralamadır, tahmin değildir; '
        'karar öncesi KAP metnini okuyun.</p>'
    )
    return page(f'Sabah listesi {day}', ''.join(body), WATCH_CSS if watch_active else '')


def render_index(days):
    links = ''.join(f'<li><a href="/day/{e(d)}">{e(d)}</a></li>' for d in days) or '<li>Kayıtlı sabah listesi yok.</li>'
    return page('Masa paneli', chat.NAV + f'<h1>Sabah listeleri</h1><ul>{links}</ul>')


THEME_LIMIT = (
    'Temalar bildirim metinlerinin benzerliğinden otomatik çıkarılır ve sektörü yalnızca kısmen yansıtır; '
    'benzer bildirim şablonu kullanan şirketler aynı temada toplanabilir. Masa ataması Matriks sektörüne '
    'göredir; temalar haftaya genel bakış içindir.'
)


def fmt1(x):
    return f'{x:.1f}'.replace('.', ',')


def render_themes_index(week_rows, last, n_after):
    links = (
        ''.join(f'<li><a href="/themes/{e(w)}">{e(w)} haftası</a> ({n} bildirim)</li>' for w, n in week_rows)
        or '<li>Kümeleme yok (clusters.json bulunamadı).</li>'
    )
    note = (
        (
            f'<p class="muted">Son kümelenen bildirim: {e(last[:10])}. Sonraki {n_after} bildirim henüz kümelenmedi '
            '(yeniden kurmak kümeleri ve tema numaralarını değiştirir).</p>'
        )
        if last
        else ''
    )
    return page(
        'Haftalık temalar',
        chat.NAV + f'<h1>Haftalık temalar</h1>{note}<ul>{links}</ul><p class="muted">{e(THEME_LIMIT)}</p>',
    )


def render_week(start, view, sectors, urls):
    n = sum(v['n'] for v in view)
    body = [chat.NAV, f'<h1>Haftalık temalar: {e(start)} haftası</h1>', f'<p>{n} bildirim, {len(view)} tema.</p>']
    if not view:
        body.append('<p>Bu hafta kümelenmiş bildirim yok.</p>')
    for v in view:
        title = ', '.join(v['words']) if v['words'] else 'tema kelimesi yok (kelime en az 3 şirkette geçmeli)'
        body.append(f'<h2>{e(title)} ({v["n"]} bildirim, {v["companies_week"]} şirket)</h2>')
        notes = [f'normalde haftada {fmt1(v["avg_per_week"])} bildirim', f'tüm dönemde {v["companies_all"]} şirket']
        if v['companies_all'] == 1:
            notes.append('tek şirketin bildirim şablonu (şablon etkisi)')
        sec = Counter(desk_of(a['symbol'], sectors, {}) for a in v['items'])
        notes.append('sektörler: ' + ', '.join(f'{s} {c}' for s, c in sec.most_common()))
        body.append(f'<p class="muted">{e("; ".join(notes))}</p><ul>')
        body += [
            f'<li>{e(a["symbol"])} · {e(a["published_at"][:10])} · {kap_link(urls.get(a["news_id"]))}</li>'
            for a in v['items']
        ]
        body.append('</ul>')
    body.append(f'<p class="muted">{e(THEME_LIMIT)}</p>')
    return page(f'Temalar {start}', ''.join(body))


# --- overview (/genel) and review history (/kontroller): saved lists + review log only, no DB, no model ---
CHART_DAYS = 30
OVERVIEW_CSS = """main:has(.dashboard){max-width:1280px;padding-top:10px}
.dashboard{display:flex;flex-direction:column;gap:10px}
.dashboard h2{margin:2px 0 6px;font-size:clamp(1.1rem,1.9vw,1.3rem)}
.dashboard h3{margin:8px 0 6px;font-size:1rem}
.dash-head{display:flex;align-items:center;justify-content:space-between;gap:8px 12px;flex-wrap:wrap}
.dash-title{display:flex;align-items:baseline;gap:4px 14px;flex-wrap:wrap}
.dash-head h1{font-size:clamp(1.5rem,2.4vw,1.9rem);line-height:1.15;margin:0}
.eyebrow{font-size:.78rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--accent)}
.dash-date{margin:0;font-weight:600;color:var(--muted)}
.kpi-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.kpi-card{background:var(--surface);border:1px solid var(--line);border-top:3px solid var(--accent);border-radius:8px;padding:8px 14px;display:flex;align-items:baseline;justify-content:space-between;gap:10px;box-shadow:var(--shadow)}
.kpi-card.warn{border-top-color:var(--amber)}
.kpi-card.flag{border-top-color:var(--red)}
.kpi-card b{font-size:clamp(1.4rem,2.4vw,1.8rem);line-height:1.1;font-variant-numeric:tabular-nums;color:var(--ink)}
.kpi-card span{font-weight:600;text-align:right}
.kpi-scope{margin:2px 0 0}
.hero-grid{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));gap:16px;align-items:start}
.hero-lead{grid-column:span 6;display:flex;flex-direction:column;justify-content:space-between;border-top:3px solid var(--accent)}
.hero-half{grid-column:span 6;display:flex;flex-direction:column;justify-content:space-between;border-top:3px solid var(--accent)}
.hero-full{grid-column:span 12;display:flex;flex-direction:column;justify-content:space-between;border-top:3px solid var(--accent)}
.hero-stack{grid-column:span 6;display:grid;grid-template-columns:1fr;gap:12px}
.hero-stack .dash-card{display:flex;flex-direction:column;justify-content:space-between}
.dash-card{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:12px 16px;min-width:0;box-shadow:var(--shadow)}
.card-top{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.co-line{display:flex;align-items:center;gap:8px;flex-wrap:wrap;font-weight:650;margin:4px 0 2px}
.ticker{display:inline-block;background:var(--q);color:var(--ink);padding:3px 8px;border-radius:4px;font:700 .85rem ui-monospace,SFMono-Regular,Menlo,monospace}
.deal-kind{font-size:.82rem;color:var(--muted);font-weight:600}
.hero-amount{font-size:clamp(1.5rem,3vw,2.25rem);font-weight:700;letter-spacing:-.02em;line-height:1.12;font-variant-numeric:tabular-nums;margin:4px 0 2px}
.compact-amount{font-size:clamp(1.5rem,2.2vw,1.75rem);font-weight:700;letter-spacing:-.015em;line-height:1.12;font-variant-numeric:tabular-nums;margin:4px 0 2px}
.amount-note{font-size:.85rem;color:var(--amber);font-weight:600;margin:0 0 4px}
.facts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;border-top:1px solid var(--line);padding-top:8px;margin-top:8px}
.facts small{display:block;color:var(--muted)}.facts b{display:block;font-size:1rem;font-variant-numeric:tabular-nums;margin-top:2px}
.card-why{margin:6px 0 0;font-size:.94rem}
.card-actions{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-top:10px;padding-top:8px;border-top:1px solid var(--line)}
.pills{display:flex;gap:6px;flex-wrap:wrap}
.pill{display:inline-block;font-size:.8rem;font-weight:650;padding:3px 8px;border-radius:4px;border:1px solid var(--line);color:var(--muted);background:var(--surface)}
.pill.high{color:var(--accent);border-color:var(--accent);background:var(--q)}
.pill.ok{color:var(--green);border-color:var(--green);background:var(--tint-green)}
.pill.warn{color:var(--amber);border-color:var(--amber)}
.pill.done{color:var(--green);border-color:var(--green);background:var(--tint-green)}
.pill.flag{color:var(--red);border-color:var(--red);background:var(--tint-red)}
.btn-sec{display:inline-flex;align-items:center;justify-content:center;padding:8px 12px;border:1px solid var(--line);border-radius:6px;background:var(--surface);color:var(--ink);font-weight:600;text-decoration:none}
.btn-sec:hover{background:var(--q);border-color:var(--accent);color:var(--accent)}
.filter-form{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;align-items:end;background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:14px 16px;margin:8px 0 12px}
.filter-field{display:flex;flex-direction:column;gap:4px;min-width:0}
.filter-field label{font-size:.84rem;font-weight:600;color:var(--muted)}
.filter-field input,.filter-field select{width:100%}
.filter-check{display:flex;align-items:center;gap:8px;min-height:38px;font-size:.88rem;font-weight:600;color:var(--ink)}
.filter-check input{width:auto}
.filter-actions{grid-column:1/-1;display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.result-list{display:flex;flex-direction:column;gap:12px}
.result-item{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:14px 16px}
.result-item.is-selected{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent)}
.result-main{display:flex;align-items:baseline;justify-content:space-between;gap:12px;flex-wrap:wrap}
.result-amt{font-size:clamp(1.2rem,2.2vw,1.5rem);font-weight:700;font-variant-numeric:tabular-nums}
.result-meta{display:flex;flex-wrap:wrap;gap:6px 14px;margin:6px 0;font-size:.9rem;color:var(--muted)}
.result-links{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-top:10px}
.why-details{margin-top:10px;padding-top:8px;border-top:1px solid var(--line)}
.why-details summary{font-weight:600;color:var(--accent)}
.empty-box{background:var(--surface);border:1px dashed var(--line);border-radius:8px;padding:20px;text-align:center}
.dash-grid{display:grid;grid-template-columns:repeat(12,minmax(0,1fr));gap:18px;align-items:stretch}
.span-8{grid-column:span 8}.span-4{grid-column:span 4}.span-6{grid-column:span 6}.span-12{grid-column:span 12}
.price-panel{margin:8px 0 0}.price-panel .price-svg{width:100%;max-width:100%;height:auto;display:block}
.split-warn{margin:10px 0 0;padding:8px 10px;border-left:3px solid var(--amber);background:var(--bg);font-size:.875rem}
.chart-table{margin-top:10px}
.donut-wrap{display:flex;align-items:center;gap:16px;flex-wrap:wrap;margin-top:10px}
.donut-svg{width:148px;height:148px;flex-shrink:0}
.donut-legend{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:6px;flex:1;min-width:140px}
.donut-legend li{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:.88rem}
.dot{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:middle}
.dot.clean{background:var(--accent)}.dot.pending{background:var(--amber)}.dot.confirmed{background:var(--green)}.dot.rejected{background:var(--red)}
.rev-list{display:flex;flex-direction:column;gap:12px;margin:12px 0}
.rev-head{display:flex;justify-content:space-between;align-items:baseline;gap:10px;font-size:.9rem}
.rev-head>b{white-space:nowrap;flex-shrink:0}
.rev-track{height:11px;background:var(--q);border-radius:4px;overflow:hidden;margin-top:4px}
.rev-fill{display:block;height:100%;background:var(--accent);border-radius:4px}
.nollm-fill{display:block;height:100%;background:var(--muted);opacity:.7;border-radius:4px}.nollm-fill.live{background:var(--accent);opacity:1}
.overview-lead{margin:0 0 24px;max-width:65ch}
.analysis-notes{margin-top:8px;padding:16px 18px;background:var(--surface);border:1px solid var(--line);border-radius:8px}
.analysis-notes summary{font-weight:700;color:var(--accent)}
.ov{margin:10px 0 6px;padding:14px;background:var(--surface);border:1px solid var(--line);border-radius:8px}
.dashboard .ov{margin:8px 0 0;padding:0;border:0;background:transparent}
.ov figcaption{margin-bottom:8px}
.cols{display:flex;align-items:flex-end;gap:2px;height:clamp(150px,20vw,220px);border-bottom:1px solid var(--line)}
.col{flex:1 1 0;min-width:0;height:100%;display:flex;flex-direction:column;justify-content:flex-end;align-items:center}
.col:hover .stack,.col:focus-visible .stack{outline:2px solid var(--accent);outline-offset:1px}
.stack{width:100%;max-width:24px;display:flex;flex-direction:column-reverse;gap:2px;border-radius:4px 4px 0 0;overflow:hidden}
.seg{display:block;min-height:3px}.seg.flag{background:var(--red)}.seg.look{background:var(--amber)}
.seg.other{background:var(--muted);opacity:.5}
.xlab{display:flex;gap:2px;font-size:.8rem;color:var(--muted);margin-top:5px}
.xlab span{flex:1 1 0;min-width:0;text-align:center;white-space:nowrap}
.xlab span:first-child{text-align:left}.xlab span:last-child{text-align:right}
.keys{margin:8px 0 2px}.key{display:inline-flex;align-items:center;gap:6px;margin-right:14px;font-size:.85rem;color:var(--muted)}
.key i{display:inline-block;width:10px;height:10px;border-radius:2px;min-height:0}
.key i.hit{background:var(--accent)}.key i.miss{background:var(--muted);opacity:.5}
.hr{display:grid;grid-template-columns:minmax(110px,260px) 1fr auto;gap:4px 12px;align-items:center;margin:8px 0}
.hbar{display:flex;gap:2px;height:14px}.hbar span{display:block;height:100%}.hbar span:last-child{border-radius:0 4px 4px 0}
.hbar .hit{background:var(--accent)}.hbar .miss{background:var(--muted);opacity:.5}
.hv{font-size:.85rem;color:var(--muted);white-space:nowrap}
.scroll{overflow-x:auto}.scroll table.t td:first-child{white-space:nowrap}table.t th.n,table.t td.n{text-align:right}
@media (min-width:1024px){.dashboard .muted,.dashboard .eyebrow,.dashboard .pill,.dashboard .deal-kind,.dashboard .facts small,.dashboard .filter-field label,.dashboard .xlab,.dashboard .key,.dashboard .donut-legend li{font-size:.875rem}}
@media (max-width:900px){.dashboard .hero-grid,.dashboard .dash-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.dashboard .hero-lead,.dashboard .hero-full,.dashboard .span-8,.dashboard .span-4,.dashboard .span-6,.dashboard .span-12{grid-column:span 2}.dashboard .hero-half{grid-column:span 1}.dashboard .hero-stack{grid-column:span 2;grid-template-columns:repeat(2,minmax(0,1fr))}.dashboard .filter-form{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:640px){.hr{grid-template-columns:1fr auto}.hr .hv{order:2}.hr .hbar{order:3;grid-column:1/-1}.dashboard .kpi-grid,.dashboard .hero-grid,.dashboard .hero-stack,.dashboard .dash-grid,.dashboard .filter-form,.dashboard .facts{grid-template-columns:1fr}.dashboard .hero-lead,.dashboard .hero-half,.dashboard .hero-full,.dashboard .hero-stack,.dashboard .span-8,.dashboard .span-4,.dashboard .span-6,.dashboard .span-12{grid-column:span 1}.dashboard button,.dashboard .action,.dashboard .btn-sec{min-height:44px;display:inline-flex;align-items:center;justify-content:center}}
@media (max-width:480px){.xlab:has(span:nth-child(12)){justify-content:space-between}.xlab:has(span:nth-child(12)) span{flex:0 0 auto}.xlab:has(span:nth-child(12)) span:not(:first-child,:last-child){display:none}}"""
# watchlist layer on the overview (only when the watchlist is shown): inline remove buttons, the add box
OV_WATCH_CSS = (
    'form.watch.inline{display:inline;margin:0 0 0 6px}'
    'form.watch.inline button{background:transparent;color:var(--muted);border:1px solid var(--line);font-size:.82rem;padding:1px 7px}'
    'form.watch.inline button:hover{color:var(--accent);border-color:var(--accent)}'
    'form.wadd{margin:8px 0}form.wadd input[type=text]{width:14em}'
)
EXTRA_CODES = {
    'unknown_item': 'bildirim o günün listesinde yok',
    'not_flagged_after_rebuild': 'liste yeniden kurulunca işaret kalktı',
    'no_reason_stored': 'gerekçe kaydedilmemiş',
}
DECISION_SHORT = {'confirm': 'Doğru', 'reject': 'Yanlış (çıkarım hatalı)'}
REVIEW_NOTE = (
    'Doğru: analist KAP metnine baktı, çıkarılan değerler doğruydu (işaret gereksiz alarmdı). Yanlış: çıkarım '
    'hatalıydı (işaret gerçek bir hatayı yakaladı). Bir bildirimde birden çok işaret olabilir; türlere göre sayıların '
    'toplamı karar sayısını geçebilir. Bu sayılar analistin geri bildirimidir, önceden yazılmış bir kuralla yapılmış '
    'kör bir ölçüm değildir.'
)


def code_text(code):
    from kap_triage.analysis.morning import REVIEW_TR

    return REVIEW_TR.get(code) or EXTRA_CODES.get(code, code)


def tr_day(day, year=True):
    d = date.fromisoformat(day)
    return f'{d.day} {TR_MONTHS[d.month - 1]}' + (f' {d.year}' if year else '')


def tr_day_full(day):
    d = date.fromisoformat(day)
    return f'{d.day} {TR_MONTHS_FULL[d.month - 1]} {d.year}'


def day_counts(items, reviews):
    """Counts of one saved list: disclosures, look first (high or flagged), flagged, flagged with a decision."""
    look = [i for i in items if i['importance']['needs_review'] or i['importance']['level'] == 'high']
    flagged = [i for i in items if i['importance']['needs_review']]
    return {
        'n': len(items),
        'look': len(look),
        'flagged': len(flagged),
        'done': sum(i['news_id'] in reviews for i in flagged),
    }


def all_day_stats(days, reviews, load=None):
    load = load or load_day
    return {d: day_counts(load(d) or [], reviews) for d in days}


def count_text(day, c):
    return f'{tr_day(day)}: {c["n"]} bildirim · önce bak {c["look"]} · kontrol et {c["flagged"]} (kontrol edilen {c["done"]})'


def column_chart(stats, end_day=None):
    """Up to CHART_DAYS saved lists ending at end_day (or latest) as stacked columns (kontrol et, yüksek önem
    without flag, then other); each column links to its day."""
    days = [d for d in sorted(stats) if end_day is None or d <= end_day][-CHART_DAYS:]
    if not days:
        return ''
    top = max(stats[d]['n'] for d in days) or 1
    cols, labels = [], []
    for k, d in enumerate(days):
        c = stats[d]
        parts = (('flag', c['flagged']), ('look', c['look'] - c['flagged']), ('other', c['n'] - c['look']))
        segs = ''.join(f'<span class="seg {cls}" style="flex:{v}"></span>' for cls, v in parts if v > 0)
        tip = count_text(d, c)
        cols.append(
            f'<a class="col" href="/day/{e(d)}" title="{e(tip)}" aria-label="{e(tip)}">'
            f'<span class="stack" style="height:{c["n"] / top * 100:.0f}%">{segs}</span></a>'
        )
        show = k == len(days) - 1 or (k % 5 == 0 and len(days) - 1 - k >= 3)  # sparse labels that never collide
        labels.append(f'<span>{e(tr_day(d, year=False)) if show else ""}</span>')
    keys = (
        '<div class="keys"><span class="key"><i class="seg flag"></i>kontrol için işaretlenen</span>'
        '<span class="key"><i class="seg look"></i>yüksek önem (işaretsiz)</span><span class="key"><i class="seg other"></i>diğer</span></div>'
    )
    return (
        f'<figure class="ov"><figcaption class="muted">Son {len(days)} kayıtlı sabah listesi '
        f'(eksen 0–{top} bildirim; kayıt olmayan takvim günleri gösterilmez). '
        f'Sütuna tıklayınca o gün açılır.</figcaption>'
        f'<div class="cols">{"".join(cols)}</div><div class="xlab">{"".join(labels)}</div>{keys}</figure>'
    )


def flag_chart(rstats):
    """Per flag type: decisions where the extraction was wrong (the flag caught an error) and where it was right."""
    rows = sorted(rstats.items(), key=lambda kv: (-(kv[1]['reject'] + kv[1]['confirm']), kv[0]))
    if not rows:
        return ''
    top = max(c['reject'] + c['confirm'] for _, c in rows) or 1
    out = []
    for code, c in rows:
        hit, miss = c['reject'], c['confirm']
        label = code_text(code)
        tip = f'{label}: {hit} kararda çıkarım hatalıydı, {miss} kararda doğruydu'
        bar = ''.join(
            f'<span class="{cls}" style="width:{v / top * 100:.1f}%"></span>'
            for cls, v in (('hit', hit), ('miss', miss))
            if v
        )
        out.append(
            f'<div class="hr" title="{e(tip)}"><span>{e(label)}</span><span class="hbar">{bar}</span>'
            f'<span class="hv">{hit} hata · {miss} doğru</span></div>'
        )
    keys = (
        '<div class="keys"><span class="key"><i class="hit"></i>çıkarım hatalı: işaret işe yaradı</span>'
        '<span class="key"><i class="miss"></i>çıkarım doğru: gereksiz alarm</span></div>'
    )
    return f'<figure class="ov">{"".join(out)}{keys}</figure>'


def review_rows(reviews, load=None):
    """[(decision record, its item from the saved list or None)], newest decision first."""
    load = load or load_day
    lists = {}
    rows = []
    for r in reviews.values():
        if r['day'] not in lists:
            lists[r['day']] = {i['news_id']: i for i in (load(r['day']) or [])}
        rows.append((r, lists[r['day']].get(r['news_id'])))
    return sorted(rows, key=lambda ri: ri[0]['at'], reverse=True)


def review_summary(rows):
    if not rows:
        return (
            '<p>Henüz kontrol kararı yok. Sabah listesinde "kontrol et" işaretli bir bildirimde Doğru veya Yanlış seçin; '
            'karar burada görünür.</p>'
        )
    wrong = sum(r['decision'] == 'reject' for r, _ in rows)
    return (
        f'<p>{len(rows)} karar: {wrong} bildirimde çıkarım hatalıydı (işaret gerçek bir hatayı yakaladı), '
        f'{len(rows) - wrong} bildirimde çıkarım doğruydu (gereksiz alarm).</p>'
    )


def render_reviews(rows, rstats):
    from kap_triage.assistant.names import company_label

    body = [chat.NAV, '<h1>Kontrol geçmişi</h1>', review_summary(rows)]
    if rows:
        body.append('<h2>İşaret türüne göre</h2>' + flag_chart(rstats))
        trs = []
        for r, item in rows:
            codes = r['reasons'] if 'reasons' in r else (item['importance']['needs_review_reasons'] if item else [])
            who = (
                f'{e(company_label(item["symbol"], short=True))} <span class="muted">{e(item["symbol"])}</span>'
                if item
                else '<span class="muted">listede yok</span>'
            )
            note = r.get('note') or ''  # free text
            trs.append(
                f'<tr><td>{e(tr_time(r["at"]))}</td><td><a href="/day/{e(r["day"])}#c{e(r["news_id"])}">{e(tr_day(r["day"]))}</a></td>'
                f'<td>{who}</td><td>{e("; ".join(code_text(c) for c in codes))}</td>'
                f'<td>{e(DECISION_SHORT.get(r["decision"], r["decision"]))}</td><td>{e(note)}</td></tr>'
            )
        body.append(
            '<h2>Kararlar</h2><div class="scroll"><table class="t"><tr><th>Karar zamanı</th><th>Gün</th><th>Şirket</th>'
            f'<th>İşaret</th><th>Karar</th><th>Not</th></tr>{"".join(trs)}</table></div>'
        )
    body.append(f'<p class="muted">{e(REVIEW_NOTE)}</p>')
    return page('Kontrol geçmişi', ''.join(body), OVERVIEW_CSS)


def days_table(stats):
    trs = ''.join(
        f'<tr><td><a href="/day/{e(d)}">{e(tr_day(d))}</a></td><td class="n">{c["n"]}</td><td class="n">{c["look"]}</td>'
        f'<td class="n">{c["flagged"]}</td><td class="n">{c["done"]}</td></tr>'
        for d, c in sorted(stats.items(), reverse=True)
    )
    return (
        '<div class="scroll"><table class="t"><tr><th>Gün</th><th class="n">Bildirim</th><th class="n">Önce bak</th>'
        f'<th class="n">Kontrol et</th><th class="n">Kontrol edilen</th></tr>{trs}</table></div>'
    )


OVERVIEW_ONEM = ('high', 'medium', 'low')
OVERVIEW_KONTROL = ('clean', 'pending', 'confirmed', 'rejected')
OVERVIEW_KEYS = ('gun', 'sirket', 'onem', 'kontrol', 'takip', 'fiyat')
EVENT_TYPE_TR = {
    'tender': 'İhale',
    'order': 'Sipariş',
    'contract': 'Sözleşme',
    'framework': 'Çerçeve anlaşma',
    'mou': 'Niyet mektubu',
}
KONTROL_LABELS = {
    'clean': ('Uyarı yok', 'ok'),
    'pending': ('Kontrol bekliyor', 'warn'),
    'confirmed': ('Analist doğruladı', 'done'),
    'rejected': ('Çıkarım hatalı', 'flag'),
}
LEVEL_BADGE_TR = {'high': 'Yüksek önem', 'medium': 'Orta önem', 'low': 'Düşük önem'}
REASON_ORDER = (
    'size_vs_revenue',
    'size_vs_history',
    'long_contract',
    'size_absolute',
    'foreign_currency',
    'revision',
    'no_increase',
    'no_rate',
    'no_amount',
)


def parse_overview_params(query, valid_days=None):
    """Validate single-value GET parameters for /genel against strict allowlists."""
    raw = parse_qs(query or '', keep_blank_values=False)
    out = {}
    gun = (raw.get('gun') or [''])[0].strip()
    if gun and valid_day(gun) and (valid_days is None or gun in valid_days):
        out['gun'] = gun
    sirket = (raw.get('sirket') or [''])[0].strip().upper()
    if sirket and re.fullmatch(r'[A-Z0-9]{1,10}', sirket):
        out['sirket'] = sirket
    onem = (raw.get('onem') or [''])[0].strip()
    if onem in OVERVIEW_ONEM:
        out['onem'] = onem
    kontrol = (raw.get('kontrol') or [''])[0].strip()
    if kontrol in OVERVIEW_KONTROL:
        out['kontrol'] = kontrol
    if (raw.get('takip') or [''])[0].strip() == '1':
        out['takip'] = '1'
    fiyat = (raw.get('fiyat') or [''])[0].strip()
    if fiyat and re.fullmatch(r'[A-Za-z0-9_-]{1,64}', fiyat):
        out['fiyat'] = fiyat
    return out


def encode_overview_query(params):
    """Re-encode only validated /genel parameters in stable order."""
    pairs = [(k, params[k]) for k in OVERVIEW_KEYS if params.get(k)]
    return urlencode(pairs)


def display_currency(currency):
    if not currency:
        return ''
    return 'TL' if str(currency).upper() in ('TRY', 'TL') else str(currency).upper()


def fmt_short_amount(amount, currency):
    from kap_triage.analysis.morning import tr_num

    cur = display_currency(currency)
    val = float(amount)
    abs_v = abs(val)
    if abs_v >= 1e9:
        s = tr_num(val / 1e9, 1).removesuffix(',0')
        unit = f'{s} milyar'
    elif abs_v >= 1e6:
        s = tr_num(val / 1e6, 1).removesuffix(',0')
        unit = f'{s} milyon'
    else:
        unit = tr_num(val, 0)
    return f'{unit} {cur}'.strip()


def fmt_full_amount(amount, currency):
    from kap_triage.analysis.morning import tr_num

    cur = display_currency(currency)
    return f'{tr_num(amount, 0)} {cur}'.strip()


def is_revision_item(item):
    return bool(item.get('is_revision') or item['importance'].get('kind') == 'revision')


def deal_type_label(item):
    if is_revision_item(item):
        return 'Revizyon'
    return EVENT_TYPE_TR.get((item.get('event_type') or '').lower(), 'Yeni iş ilişkisi')


def verification_status(item, reviews):
    """(code, Turkish label, css class) strictly from needs_review and latest review decision."""
    if not item['importance']['needs_review']:
        return 'clean', KONTROL_LABELS['clean'][0], KONTROL_LABELS['clean'][1]
    rev = reviews.get(item['news_id'])
    if rev and rev.get('decision') == 'confirm':
        return 'confirmed', KONTROL_LABELS['confirmed'][0], KONTROL_LABELS['confirmed'][1]
    if rev and rev.get('decision') == 'reject':
        return 'rejected', KONTROL_LABELS['rejected'][0], KONTROL_LABELS['rejected'][1]
    return 'pending', KONTROL_LABELS['pending'][0], KONTROL_LABELS['pending'][1]


def revenue_reason(item):
    return next((r for r in item['importance'].get('reasons', []) if r.get('code') == 'size_vs_revenue'), None)


def primary_reason_text(item):
    from kap_triage.analysis.morning import reason_text

    reasons = item['importance'].get('reasons', [])
    if not reasons:
        return 'Finansal gerekçe kaydedilmedi.'
    rank = {code: idx for idx, code in enumerate(REASON_ORDER)}
    best = min(reasons, key=lambda r: rank.get(r.get('code'), 99))
    txt = reason_text(best)
    return txt[0].upper() + txt[1:] if txt else 'Finansal gerekçe kaydedilmedi.'


def reaction_summary(item):
    from kap_triage.analysis.morning import tr_num

    rx = item.get('reaction')
    if not rx or rx.get('status') in ('no_symbol_bars', 'no_bar'):
        return 'Fiyat verisi yok'
    if rx.get('status') == 'too_early':
        return 'Tepki günü henüz oluşmadı (fiyat verisi bu tarihe ulaşmıyor)'
    if rx.get('ar0') is None:
        return 'Fiyat verisi yok'
    sign = '+' if rx['ar0'] >= 0 else ''
    text = f"Tepki günü XU100'e göre fark: {sign}{tr_num(rx['ar0'] * 100, 1)} yüzde puan"
    if rx.get('t0'):
        text += f' ({rx["t0"]})'
    if rx.get('status') != 'short_history' and rx.get('z0') is not None:
        text += f' · z {tr_num(rx["z0"], 1)}'
    if rx.get('possible_split'):
        text += ' · olası bölünme/bedelsiz uyarısı'
    return text


def filter_overview_items(items, reviews, params, watch=None):
    from kap_triage.analysis.morning import priority

    wset = set(watch or ())
    out = []
    for item in items:
        if params.get('sirket') and item['symbol'].upper() != params['sirket']:
            continue
        if params.get('onem') and item['importance']['level'] != params['onem']:
            continue
        if params.get('kontrol') and verification_status(item, reviews)[0] != params['kontrol']:
            continue
        if params.get('takip') == '1' and watch is not None and item['symbol'] not in wset:
            continue
        out.append(item)
    return sorted(out, key=priority)


def _amount_display(item, status_code):
    """(headline_text, full_text, warning_note) for an item's extracted amount."""
    imp = item['importance']
    amt = item.get('amount')
    cur = item.get('currency')
    if amt is None:
        if 'run_error' in imp.get('needs_review_reasons', []):
            return 'Tutar çıkarılamadı', 'Çıkarım başarısız oldu', 'Çıkarım hatası'
        return 'Tutar açıklanmadı', 'Bildirimde tutar belirtilmedi', ''
    short_s = fmt_short_amount(amt, cur)
    full_s = fmt_full_amount(amt, cur)
    note = ''
    if status_code == 'pending':
        note = 'Kontrol bekleyen çıkarım'
    elif status_code == 'rejected':
        note = 'Çıkarım hatalı olarak işaretlendi'
    if is_revision_item(item) and item.get('previous_amount') is not None:
        delta = amt - item['previous_amount']
        delta_s = fmt_short_amount(delta, cur)
        return (
            short_s,
            f'Yeni toplam: {full_s} · Revizyon artışı: {fmt_full_amount(delta, cur)} (önceki: {fmt_full_amount(item["previous_amount"], cur)})',
            f'Revizyon artışı: {delta_s}' + (f' · {note}' if note else ''),
        )
    return short_s, full_s, note


def _revenue_fact(item):
    from kap_triage.analysis.morning import tr_num

    rr = revenue_reason(item)
    rev_label = 'Revizyon artışı / yıllık ciro' if is_revision_item(item) else 'Tutar / yıllık ciro'
    if not rr:
        return rev_label, 'Ciro oranı hesaplanamadı', ''
    pct_s = f'%{tr_num(rr["ratio"] * 100, 1)}'
    src_s = 'İlgili bilanço' if rr.get('source') == 'own' else 'Son yıl sonu bilançosu'
    if rr.get('extreme'):
        src_s += ' · olağandışı oran'
    return rev_label, pct_s, src_s


def _price_url(base_params, news_id):
    p = {**base_params, 'fiyat': str(news_id)}
    q = encode_overview_query(p)
    return f'/genel?{q}#piyasa' if q else f'/genel?fiyat={e(news_id)}#piyasa'


def _render_featured_card(item, selected_day, reviews, base_params, card_cls, compact=False):
    from kap_triage.assistant.names import company_label

    imp = item['importance']
    nid = item['news_id']
    st_code, st_label, st_cls = verification_status(item, reviews)
    lvl_label = LEVEL_BADGE_TR.get(imp['level'], imp['level'])
    lvl_cls = 'high' if imp['level'] == 'high' else ''
    amt_short, amt_full, amt_note = _amount_display(item, st_code)
    rev_label, rev_val, rev_src = _revenue_fact(item)
    why = primary_reason_text(item)
    src_href = f'/day/{e(selected_day)}#s{e(nid)}'
    price_href = _price_url(base_params, nid)
    amt_cls = 'compact-amount' if compact else 'hero-amount'
    rev_extra = ''
    if is_revision_item(item) and item.get('previous_amount') is not None and item.get('amount') is not None:
        rev_extra = f'<div class="muted">Yeni toplam tutar: {e(amt_short)}</div>'
    if compact:
        return (
            f'<article class="dash-card {card_cls}"><div>'
            f'<div class="card-top"><span class="deal-kind">{e(deal_type_label(item))}</span>'
            f'<div class="pills"><span class="pill {lvl_cls}">{e(lvl_label)}</span>'
            f'<span class="pill {st_cls}">{e(st_label)}</span></div></div>'
            f'<div class="co-line"><span class="ticker">{e(item["symbol"])}</span> '
            f'<span>{e(company_label(item["symbol"], short=True))}</span></div>'
            f'<div class="{amt_cls}" title="{e(amt_full)}">{e(amt_short)}</div>'
            + (f'<div class="amount-note">{e(amt_note)}</div>' if amt_note else '')
            + f'<div class="muted">{e(rev_label)}: <b>{e(rev_val)}</b>'
            + (f' · {e(rev_src)}' if rev_src else '')
            + '</div></div>'
            + f'<div class="card-actions"><a href="{src_href}">Kaynağı incele →</a>'
            f'<a class="muted" href="{e(price_href)}">Fiyat grafiğini aç</a></div></article>'
        )
    long_note = ''
    if any(r.get('code') == 'long_contract' for r in imp.get('reasons', [])):
        long_note = '<div class="muted">Toplam sözleşme tutarının yıllık ciroya oranıdır; yıllık gelir tahmini değildir.</div>'
    return (
        f'<article class="dash-card {card_cls}"><div>'
        f'<div class="card-top"><span class="deal-kind">{e(deal_type_label(item))}</span>'
        f'<div class="pills"><span class="pill {lvl_cls}">{e(lvl_label)}</span>'
        f'<span class="pill {st_cls}">{e(st_label)}</span></div></div>'
        f'<div class="co-line"><span class="ticker">{e(item["symbol"])}</span> '
        f'<span>{e(company_label(item["symbol"], short=True))}</span></div>'
        f'<div class="{amt_cls}" title="{e(amt_full)}">{e(amt_short)}</div>'
        + (f'<div class="amount-note">{e(amt_note)}</div>' if amt_note else '')
        + rev_extra
        + f'<div class="facts"><div><small>{e(rev_label)}</small><b>{e(rev_val)}</b>'
        + (f'<small>{e(rev_src)}</small>' if rev_src else '')
        + f'</div><div><small>İşlem türü</small><b>{e(deal_type_label(item))}</b></div>'
        f'<div><small>Kontrol durumu</small><b>{e(st_label)}</b></div></div>'
        f'<p class="card-why"><b>Neden öne çıktı?</b> {e(why)}</p>{long_note}</div>'
        f'<div class="card-actions"><a class="action" href="{src_href}">Kaynağı incele →</a>'
        f'<a class="btn-sec" href="{e(price_href)}">Fiyat grafiğini aç</a></div></article>'
    )


def _render_result_item(item, selected_day, reviews, base_params, selected_price_id=None):
    from kap_triage.analysis.morning import REVIEW_TR, reason_text
    from kap_triage.assistant.names import company_label

    imp = item['importance']
    nid = item['news_id']
    st_code, st_label, st_cls = verification_status(item, reviews)
    lvl_label = LEVEL_BADGE_TR.get(imp['level'], imp['level'])
    lvl_cls = 'high' if imp['level'] == 'high' else ''
    amt_short, amt_full, amt_note = _amount_display(item, st_code)
    rev_label, rev_val, rev_src = _revenue_fact(item)
    rx_str = reaction_summary(item)
    src_href = f'/day/{e(selected_day)}#s{e(nid)}'
    price_href = _price_url(base_params, nid)
    sel_cls = ' is-selected' if selected_price_id == nid else ''

    all_reasons = [
        f'<li>{e(reason_text(r))}'
        + (f' <span class="muted">(+{e(r["points"])} puan)</span>' if r.get('points') else '')
        + '</li>'
        for r in imp.get('reasons', [])
    ]
    rev_rec = reviews.get(nid)
    review_detail = ''
    if imp['needs_review']:
        rcodes = ', '.join(REVIEW_TR.get(c, c) for c in imp.get('needs_review_reasons', []))
        review_detail += f'<p><b>Kontrol gerekçeleri:</b> {e(rcodes or "kayıtlı gerekçe yok")}</p>'
    if rev_rec:
        note_s = f' — {e(rev_rec["note"])}' if rev_rec.get('note') else ''
        review_detail += (
            f'<p><b>Analist kararı:</b> {e(DECISION_SHORT.get(rev_rec["decision"], rev_rec["decision"]))} '
            f'({e(tr_time(rev_rec["at"]))}){note_s}</p>'
        )
    detail_html = (
        '<details class="why-details"><summary>Neden öne çıktı? · tam tutar ve teknik ayrıntı</summary>'
        f'<p><b>Tam tutar:</b> {e(amt_full)}</p>'
        f'<p><b>Önem puanı:</b> {e(imp["score"])} ({e(lvl_label)})</p>'
        + (f'<ul>{"".join(all_reasons)}</ul>' if all_reasons else '')
        + review_detail
        + '<p class="muted">Ciro oranı toplam sözleşmenin (revizyonda artışın) yıllık ciroya oranıdır; '
        'yıllık gelir tahmini değildir. Kapanış farkı nedensellik kanıtlamaz.</p></details>'
    )
    return (
        f'<article class="result-item{sel_cls}">'
        f'<div class="result-main"><div class="co-line"><span class="ticker">{e(item["symbol"])}</span> '
        f'<b>{e(company_label(item["symbol"], short=True))}</b> '
        f'<span class="deal-kind">· {e(deal_type_label(item))}</span></div>'
        f'<div class="pills"><span class="pill {lvl_cls}">{e(lvl_label)}</span>'
        f'<span class="pill {st_cls}">{e(st_label)}</span></div></div>'
        f'<div class="result-amt" title="{e(amt_full)}">{e(amt_short)}</div>'
        + (f'<div class="amount-note">{e(amt_note)}</div>' if amt_note else '')
        + f'<div class="result-meta"><span>{e(rev_label)}: <b>{e(rev_val)}</b>'
        + (f' ({e(rev_src)})' if rev_src else '')
        + f'</span><span>{e(rx_str)}</span></div>'
        f'<div class="card-why">{e(primary_reason_text(item))}</div>'
        f'<div class="result-links"><a class="btn-sec" href="{src_href}">Kaynağı incele →</a>'
        f'<a class="btn-sec" href="{e(price_href)}">Fiyat grafiğini aç</a></div>'
        f'{detail_html}</article>'
    )


def control_donut_html(filtered_items, reviews):
    """SVG donut of the 4 verification statuses over filtered_items + accessible legend & table."""
    counts = {k: 0 for k in OVERVIEW_KONTROL}
    for item in filtered_items:
        counts[verification_status(item, reviews)[0]] += 1
    total = len(filtered_items)
    if total == 0:
        return (
            '<div class="dash-card span-4"><h2>Kontrol durumu</h2>'
            '<p class="muted">Filtrelenmiş sonuç dağılımı</p>'
            '<div class="empty-box">Eşleşen bildirim yok</div></div>'
        )
    colours = {'clean': 'var(--accent)', 'pending': 'var(--amber)', 'confirmed': 'var(--green)', 'rejected': 'var(--red)'}
    arcs, offset = [], 0.0
    for code in OVERVIEW_KONTROL:
        cnt = counts[code]
        if not cnt:
            continue
        pct = cnt / total * 100.0
        arcs.append(
            f'<circle cx="80" cy="80" r="56" fill="none" pathLength="100" '
            f'stroke="{colours[code]}" stroke-width="20" '
            f'stroke-dasharray="{pct:.2f} {100.0 - pct:.2f}" '
            f'stroke-dashoffset="{-offset:.2f}" transform="rotate(-90 80 80)"/>'
        )
        offset += pct
    svg_html = (
        f'<svg class="donut-svg" viewBox="0 0 160 160" role="img" '
        f'aria-label="Kontrol durumu dağılımı, toplam {total} bildirim">'
        '<circle cx="80" cy="80" r="56" fill="none" stroke="var(--q)" stroke-width="20"/>'
        + ''.join(arcs)
        + f'<text x="80" y="78" text-anchor="middle" style="fill:var(--ink);font-size:28px;font-weight:700">{total}</text>'
        '<text x="80" y="98" text-anchor="middle" style="fill:var(--muted);font-size:12px">bildirim</text></svg>'
    )
    leg_items, trs = [], []
    for code in OVERVIEW_KONTROL:
        lbl = KONTROL_LABELS[code][0]
        cnt = counts[code]
        share = fmt1(cnt / total * 100.0)
        leg_items.append(
            f'<li><span><i class="dot {code}"></i>{e(lbl)}</span><b>{cnt} (%{share})</b></li>'
        )
        trs.append(f'<tr><td>{e(lbl)}</td><td class="n">{cnt}</td><td class="n">%{share}</td></tr>')
    tbl = (
        '<details class="chart-table"><summary>Sayısal tablo</summary>'
        f'<table class="t"><tr><th>Durum</th><th class="n">Adet</th><th class="n">Pay</th></tr>{"".join(trs)}</table></details>'
    )
    return (
        '<div class="dash-card span-4"><h2>Kontrol durumu</h2>'
        f'<p class="muted">Filtrelenmiş {total} bildirimin doğrulama dağılımı</p>'
        f'<div class="donut-wrap">{svg_html}<ul class="donut-legend">{"".join(leg_items)}</ul></div>{tbl}</div>'
    )


def revenue_bars_html(filtered_items, reviews):
    """Top 5 eligible new deals by size_vs_revenue on a shared 0-based axis (excludes pending, rejected, revisions)."""
    from kap_triage.analysis.morning import tr_num
    from kap_triage.assistant.names import company_label

    eligible = []
    for item in filtered_items:
        if is_revision_item(item):
            continue
        st_code = verification_status(item, reviews)[0]
        if st_code in ('pending', 'rejected'):
            continue
        rr = revenue_reason(item)
        if not rr:
            continue
        eligible.append((rr['ratio'] * 100.0, rr, item))
    eligible.sort(key=lambda x: (-x[0], x[2]['symbol']))
    top_rows = eligible[:5]
    sub = (
        f'Dahil edilen: {len(top_rows)} / {len(eligible)} uygun yeni işlem '
        '(kontrol bekleyenler, hatalı çıkarımlar ve revizyonlar hariç; ortak 0 ekseni).'
    )
    if not top_rows:
        return (
            '<div class="dash-card span-6"><h2>Yıllık ciroya oran karşılaştırması</h2>'
            f'<p class="muted">{e(sub)}</p>'
            '<div class="empty-box">Karşılaştırmaya uygun yeni işlem bulunmuyor.</div></div>'
        )
    vmax = max(p for p, _, _ in top_rows) or 1.0
    bars, trs = [], []
    for pct, rr, item in top_rows:
        w = max(pct / vmax * 100.0, 2.0)
        co = f'{item["symbol"]} · {company_label(item["symbol"], short=True)}'
        pct_s = f'%{tr_num(pct, 1)}'
        src_s = 'İlgili bilanço' if rr.get('source') == 'own' else 'Son yıl sonu bilançosu'
        amt_s = fmt_short_amount(item['amount'], item.get('currency')) if item.get('amount') is not None else '—'
        bars.append(
            f'<div><div class="rev-head"><span><b>{e(co)}</b> <span class="muted">({e(amt_s)})</span></span>'
            f'<b>{e(pct_s)}</b></div>'
            f'<div class="rev-track"><span class="rev-fill" style="width:{w:.2f}%"></span></div></div>'
        )
        trs.append(
            f'<tr><td>{e(co)}</td><td class="n">{e(amt_s)}</td><td class="n">{e(pct_s)}</td><td>{e(src_s)}</td></tr>'
        )
    axis = f'<div class="muted" style="display:flex;justify-content:space-between"><span>%0</span><span>%{e(tr_num(vmax, 1))}</span></div>'
    tbl = (
        '<details class="chart-table"><summary>Sayısal tablo</summary><div class="scroll">'
        '<table class="t"><tr><th>Şirket</th><th class="n">Tutar</th><th class="n">Ciro oranı</th><th>Kaynak</th></tr>'
        f'{"".join(trs)}</table></div></details>'
    )
    return (
        '<div class="dash-card span-6"><h2>Yıllık ciroya oran karşılaştırması</h2>'
        f'<p class="muted">{e(sub)}</p><div class="rev-list">{"".join(bars)}</div>{axis}{tbl}</div>'
    )


def no_llm_comparison_html():
    """Existing 100-disclosure NO_LLM series for the collapsible analysis-notes section."""
    vmax = 30.0
    bars = []
    for label, k, n, live in reliability.NO_LLM:
        w = max(k / vmax * 100.0, 2.5)
        cls = 'nollm-fill live' if live else 'nollm-fill'
        bars.append(
            f'<div><div class="rev-head"><span>{e(label)}</span><b>{k}/{n}</b></div>'
            f'<div class="rev-track"><span class="{cls}" style="width:{w:.2f}%"></span></div></div>'
        )
    return (
        '<h3>LLM olmadan ve LLM ile (Set C · 100 bildirim)</h3>'
        '<p class="muted">Aynı 100 bildirimde uyarısız yanlış tutar/para birimi sayısı (tek tek bildirimlere güven yüzdesi olarak uygulanmaz).</p>'
        f'<div class="rev-list">{"".join(bars)}</div>'
    )


def render_overview(
    stats,
    last_items,
    reviews,
    rows,
    rstats,
    watch=None,
    watch_broken=False,
    query='',
    selected_day=None,
    filters=None,
    price_item=None,
    price_html='',
    price_note='',
):
    """Financial overview (/genel): KPIs, featured deals, GET filter form, charts and collapsible research notes."""
    from kap_triage.analysis.morning import LEVEL_TR
    from kap_triage.assistant.names import company_label

    days = sorted(stats, reverse=True)
    selected_day = selected_day if (selected_day and selected_day in stats) else (days[0] if days else None)
    watch_on = watch is not None or watch_broken
    params = dict(filters) if filters is not None else parse_overview_params(query, valid_days=set(days) if days else None)
    if selected_day:
        params_with_day = {**params, 'gun': selected_day} if selected_day != (days[0] if days else None) else {k: v for k, v in params.items() if k != 'gun'}
    else:
        params_with_day = {}
    base_params = {k: v for k, v in params_with_day.items() if k != 'fiyat'}
    filtered_items = filter_overview_items(
        last_items, reviews, params, watch=(watch if (watch is not None and not watch_broken) else None)
    )
    has_filters = any(params.get(k) for k in ('sirket', 'onem', 'kontrol', 'takip')) or (
        bool(selected_day) and bool(days) and selected_day != days[0]
    )

    body = [chat.NAV, '<div class="dashboard">']
    if selected_day:
        is_latest = selected_day == days[0]
        day_prefix = 'Son kayıtlı sabah listesi' if is_latest else 'Kayıtlı sabah listesi'
        day_line = f'<p class="dash-date">{day_prefix} · <a href="/day/{e(selected_day)}">{e(tr_day_full(selected_day))}</a></p>'
    else:
        day_line = '<p class="dash-date">Kayıtlı sabah listesi yok</p>'
    body.append(
        '<div class="dash-head"><div><div class="eyebrow">KAP Yeni İş İlişkileri</div>'
        f'<div class="dash-title"><h1>Finansal genel bakış</h1>{day_line}</div></div>'
        + (f'<a class="btn-sec" href="/day/{e(selected_day)}">Günün tam listesi →</a>' if selected_day else '')
        + '</div>'
    )

    if not selected_day:
        body.append('<div class="empty-box"><p>Kayıtlı sabah listesi yok.</p></div>')
    else:
        total_day = len(last_items)
        high_day = sum(1 for i in last_items if i['importance']['level'] == 'high')
        pending_day = sum(1 for i in last_items if i['importance']['needs_review'] and i['news_id'] not in reviews)
        body.append(
            '<section aria-label="Günlük özet göstergeleri"><div class="kpi-grid">'
            f'<div class="kpi-card"><b>{total_day}</b><span>Bildirim</span></div>'
            f'<div class="kpi-card warn"><b>{high_day}</b><span>Yüksek önem</span></div>'
            f'<div class="kpi-card flag"><b>{pending_day}</b><span>Analist kontrolü bekleyen</span></div>'
            f'</div><p class="muted kpi-scope">Seçili günün filtrelenmemiş özeti ({e(tr_day_full(selected_day))}).</p></section>'
        )

        # Section 3: Featured transactions (top 3 of filtered_items in priority order)
        featured = filtered_items[:3]
        if featured:
            if len(featured) == 1:
                hero_inner = _render_featured_card(featured[0], selected_day, reviews, base_params, 'hero-full')
            elif len(featured) == 2:
                hero_inner = _render_featured_card(
                    featured[0], selected_day, reviews, base_params, 'hero-half'
                ) + _render_featured_card(featured[1], selected_day, reviews, base_params, 'hero-half', compact=True)
            else:
                lead = _render_featured_card(featured[0], selected_day, reviews, base_params, 'hero-lead')
                side = (
                    '<div class="hero-stack">'
                    + _render_featured_card(featured[1], selected_day, reviews, base_params, '', compact=True)
                    + _render_featured_card(featured[2], selected_day, reviews, base_params, '', compact=True)
                    + '</div>'
                )
                hero_inner = lead + side
            body.append(f'<section><h2>Öne çıkan işlemler</h2><div class="hero-grid">{hero_inner}</div></section>')
        else:
            body.append(
                '<section><h2>Öne çıkan işlemler</h2><div class="empty-box">'
                '<p>Seçili filtrelere uyan öne çıkan bildirim yok.</p>'
                + ('<a class="btn-sec" href="/genel">Filtreleri temizle</a>' if has_filters else '')
                + '</div></section>'
            )

        # Section 4: Filter form + filtered disclosure list
        day_opts = ''.join(
            f'<option value="{e(d)}"{" selected" if d == selected_day else ""}>{e(tr_day_full(d))} ({stats[d]["n"]})</option>'
            for d in days
        )
        onem_opts = ''.join(
            f'<option value="{k}"{" selected" if params.get("onem") == k else ""}>{lbl}</option>'
            for k, lbl in (('', 'Tümü'), ('high', 'Yüksek'), ('medium', 'Orta'), ('low', 'Düşük'))
        )
        kontrol_opts = ''.join(
            f'<option value="{k}"{" selected" if params.get("kontrol") == k else ""}>{lbl}</option>'
            for k, lbl in (
                ('', 'Tümü'),
                ('clean', 'Uyarı yok'),
                ('pending', 'Kontrol bekliyor'),
                ('confirmed', 'Analist doğruladı'),
                ('rejected', 'Çıkarım hatalı'),
            )
        )
        takip_field = (
            '<div class="filter-field"><label class="filter-check" for="f-takip">'
            f'<input id="f-takip" type="checkbox" name="takip" value="1"{" checked" if params.get("takip") == "1" else ""}>'
            'Yalnızca takibimdekiler</label></div>'
        )
        body.append(
            '<section><h2>Bildirimleri incele</h2>'
            '<form class="filter-form" method="get" action="/genel">'
            f'<div class="filter-field"><label for="f-gun">Tarih</label><select id="f-gun" name="gun">{day_opts}</select></div>'
            f'<div class="filter-field"><label for="f-sirket">Şirket kodu</label>'
            f'<input id="f-sirket" type="text" name="sirket" maxlength="10" value="{e(params.get("sirket", ""))}" placeholder="Örn. SVN1"></div>'
            f'<div class="filter-field"><label for="f-onem">Finansal önem</label><select id="f-onem" name="onem">{onem_opts}</select></div>'
            f'<div class="filter-field"><label for="f-kontrol">Kontrol durumu</label><select id="f-kontrol" name="kontrol">{kontrol_opts}</select></div>'
            f'{takip_field}'
            '<div class="filter-actions"><button type="submit">Uygula</button>'
            '<a class="btn-sec" href="/genel">Filtreleri temizle</a></div></form>'
            f'<h3>{len(filtered_items)} / {total_day} bildirim · {e(tr_day_full(selected_day))}</h3>'
        )
        sel_pid = price_item['news_id'] if price_item else None
        if filtered_items:
            body.append(
                '<div class="result-list">'
                + ''.join(
                    _render_result_item(i, selected_day, reviews, base_params, selected_price_id=sel_pid)
                    for i in filtered_items
                )
                + '</div></section>'
            )
        else:
            body.append(
                '<div class="empty-box"><p>Seçili filtrelere uyan bildirim bulunamadı.</p>'
                '<a class="btn-sec" href="/genel">Filtreleri temizle</a></div></section>'
            )

        # Section 5: Market reaction + distribution + density + revenue comparison
        if price_item:
            p_head = f'Hisse ve XU100 · {e(price_item["symbol"])} ({e(company_label(price_item["symbol"], short=True))})'
            if price_html:
                p_body = price_html
            else:
                p_body = f'<div class="empty-box"><p>{e(price_note or "Fiyat grafiği şu an gösterilemiyor.")}</p></div>'
        else:
            p_head = 'Hisse ve XU100'
            quick_links = ''
            if filtered_items:
                top_it = filtered_items[0]
                quick_links = (
                    f'<p><a class="btn-sec" href="{e(_price_url(base_params, top_it["news_id"]))}">'
                    f'{e(top_it["symbol"])} fiyat grafiğini aç</a></p>'
                )
            p_body = (
                '<div class="empty-box"><p>Bir bildirimin <b>Fiyat grafiğini aç</b> bağlantısını seçerek '
                f'hisse ve XU100 kapanış karşılaştırmasını görün.</p>{quick_links}</div>'
            )

        scoped_days = {d: stats[d] for d in sorted(stats) if d <= selected_day}
        density_card = (
            '<div class="dash-card span-6"><h2>Bildirim yoğunluğu</h2>'
            f'{column_chart(stats, end_day=selected_day)}'
            f'<details class="chart-table"><summary>Bütün günler · sayısal tablo ({len(scoped_days)} gün)</summary>'
            f'{days_table(scoped_days)}</details></div>'
        )
        body.append(
            '<section><div class="dash-grid">'
            f'<div class="dash-card span-8" id="piyasa"><h2>{p_head}</h2>{p_body}</div>'
            f'{control_donut_html(filtered_items, reviews)}'
            f'{density_card}'
            f'{revenue_bars_html(filtered_items, reviews)}'
            '</div></section>'
        )

    # Optional watchlist management section (kept compatible with /takip POST and existing tests)
    if watch_on:
        wparts = ['<section class="dash-card"><h2>Takip ettiklerin</h2>']
        if watch_broken:
            wparts.append(f'<div class="card flag">{e(watchlist.MESSAGES["broken"])}</div>')
        else:
            msg = takip_message(query)
            if msg:
                wparts.append(msg)
            wset = set(watch)
            hits = [i for i in last_items if i['symbol'] in wset]
            if hits and selected_day:
                hrows = ''.join(
                    f'<li><a href="/day/{e(selected_day)}#c{e(i["news_id"])}"><b>{e(company_label(i["symbol"], short=True))}</b></a> '
                    f'<span class="muted">{e(i["symbol"])} · {e(LEVEL_TR.get(i["importance"]["level"], i["importance"]["level"]))}</span></li>'
                    for i in hits
                )
                wparts.append(f'<div class="card"><b>Son listede ({len(hits)})</b><ul>{hrows}</ul></div>')
            else:
                wparts.append('<p class="muted">Son listede takip ettiğin şirketlerden bildirim yok.</p>')
            if watch:
                chips = ''.join(
                    f'<li><b>{e(company_label(s, short=True))}</b> <span class="muted">{e(s)}</span>'
                    f'<form method="post" action="/takip" class="watch inline">'
                    f'<input type="hidden" name="symbol" value="{e(s)}">'
                    f'<input type="hidden" name="action" value="remove">'
                    f'<input type="hidden" name="back" value="/genel">'
                    f'<button>Çıkar</button></form></li>'
                    for s in watch
                )
                wparts.append(f'<ul>{chips}</ul>')
            else:
                wparts.append('<p class="muted">Takip listesi boş.</p>')
            wparts.append(
                '<form method="post" action="/takip" class="wadd">'
                '<input type="text" name="symbol" maxlength="6" placeholder="Şirket kodu (ör. ASELS)" required> '
                '<input type="hidden" name="action" value="add">'
                '<input type="hidden" name="back" value="/genel">'
                '<button>Takibe al</button></form>'
            )
        wparts.append('</section>')
        body.append(''.join(wparts))

    # Section 6: Analizin Arkasında — Meraklısına (collapsible <details>)
    body += [
        '<details class="analysis-notes"><summary>Analizin Arkasında — Meraklısına</summary>',
        '<p>Bildirimler gece işlenir ve sabah önem sırasına göre sunulur. Kontrol için işaretlenen çıkarımları '
        'analist KAP metniyle karşılaştırır.</p>',
        '<h2>Kontrol kararları</h2>'
        + review_summary(rows)
        + flag_chart(rstats)
        + '<p><a href="/kontroller">Bütün kararlar →</a></p>',
        '<h2>Ölçülmüş güvenilirlik</h2>'
        + f'<div class="tiles">{reliability.tiles_html(3)}</div>'
        + no_llm_comparison_html()
        + '<p><a href="/guvenilirlik">Tam araştırma raporu: Analizin Arkasında →</a></p></details>',
        '</div>',
    ]
    return page('Finansal genel bakış', ''.join(body), OVERVIEW_CSS + (OV_WATCH_CSS if watch_on else ''))


def load_day(day):
    from kap_triage.analysis.morning import load_saved

    return load_saved(day)


THEME_STATIC_PATHS = {'/days', '/kontroller', '/themes', '/guvenilirlik', '/sistem', '/onay'}


def _has_control_or_slash_risk(value):
    return (
        not isinstance(value, str)
        or not value.isascii()
        or '//' in value
        or '\\' in value
        or any(ord(c) < 0x20 or ord(c) == 0x7F for c in value)
    )


def theme_back(referer):
    """Where the theme switch returns: an allowlisted local page of this panel, never another site or header risk."""
    if not isinstance(referer, str) or not referer:
        return '/'
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in referer):
        return '/'
    try:
        ref = urlparse(referer)
    except ValueError:
        return '/'
    if ref.scheme not in ('http', 'https') or ref.hostname not in LOCAL_NAMES:
        return '/'
    path = ref.path
    if not path.startswith('/') or _has_control_or_slash_risk(path):
        return '/'
    if path == '/genel':
        q = encode_overview_query(parse_overview_params(ref.query))
        return '/genel' + (f'?{q}' if q else '')
    if path == '/':
        qs = parse_qs(ref.query)
        keep = []
        sc = (qs.get('senaryo') or [''])[0].strip().upper()
        if sc in chat.SCENARIO_BY_CODE:
            keep.append(('senaryo', sc))
        sym = (qs.get('sirket') or [''])[0].strip().upper()
        if sym and sym.isascii() and sym.isalnum() and len(sym) <= 8:
            keep.append(('sirket', sym))
        konu = ' '.join((qs.get('konu') or [''])[0].split())[:80]
        if konu:
            keep.append(('konu', konu))
        q = urlencode(keep)
        return '/' + (f'?{q}' if q else '')
    if path == '/kart':
        qs = parse_qs(ref.query)
        sc = (qs.get('senaryo') or [''])[0].strip().upper()
        if sc in chat.SCENARIO_BY_CODE:
            return f'/kart?{urlencode([("senaryo", sc)])}'
        ornek = (qs.get('ornek') or [''])[0].strip()
        if ornek.isascii() and ornek.isdigit():
            return f'/kart?{urlencode([("ornek", ornek)])}'
        return '/kart'
    if path == '/form':
        kind = (parse_qs(ref.query).get('type') or [''])[0].strip()
        return f'/form?{urlencode([("type", kind)])}' if kind in form.TYPES else '/form'
    if path in THEME_STATIC_PATHS:
        return path
    if path.startswith('/day/') and valid_day(path[5:]):
        only = (parse_qs(ref.query).get(FILTER_PARAM) or [''])[0] == '1'
        return path + (f'?{FILTER_PARAM}=1' if only else '')
    if path.startswith('/themes/') and valid_day(path[8:]):
        return path
    return '/'


FILTER_PARAM = 'takip'
MSG_PARAM = 'takip_msg'


def host_ok(value):
    """Host header check against DNS rebinding: only this computer's names (and the compose service name), any port."""
    try:
        return urlparse('//' + (value or '')).hostname in HOST_NAMES
    except ValueError:  # e.g. a malformed port or bracket
        return False


def safe_back(back):
    """Where a watchlist POST returns: an allowlisted local path (/genel or /day/YYYY-MM-DD), ASCII only."""
    if _has_control_or_slash_risk(back) or not back.startswith('/'):
        return '/genel'
    try:
        u = urlparse(back)
    except ValueError:
        return '/genel'
    if u.scheme or u.netloc:
        return '/genel'
    if u.path == '/genel':
        q = encode_overview_query(parse_overview_params(u.query))
        return '/genel' + (f'?{q}' if q else '')
    if u.path.startswith('/day/') and valid_day(u.path[5:]):
        only = (parse_qs(u.query).get(FILTER_PARAM) or [''])[0] == '1'
        return u.path + (f'?{FILTER_PARAM}=1' if only else '')
    return '/genel'


def with_message(back, status):
    """Append or replace MSG_PARAM=<status> in back; keeps FILTER_PARAM and other query parameters."""
    u = urlparse(back)
    params = [(k, v) for k, v in parse_qsl(u.query, keep_blank_values=True) if k != MSG_PARAM]
    if status in watchlist.MESSAGES:
        params.append((MSG_PARAM, status))
    q = urlencode(params)
    return u.path + ('?' + q if q else '') + ('#' + u.fragment if u.fragment else '')


def takip_message(query):
    """Message box for a known MSG_PARAM status code; unknown or missing codes render nothing."""
    code = (parse_qs(query or '').get(MSG_PARAM) or [''])[0]
    msg = watchlist.MESSAGES.get(code)
    return f'<div class="card">{e(msg)}</div>' if msg else ''


def stats(path=None):
    rv = load_reviews(path)
    c = {'reviewed': len(rv), 'confirm': 0, 'reject': 0}
    for r in rv.values():
        c[r['decision']] += 1
    return c


def reason_stats(reviews, load=None):
    """reason code -> {'confirm': n, 'reject': n}: which checks flag real errors (codes and counts only)."""
    load = load or load_day
    days = {}
    out = {}
    for nid, r in reviews.items():
        if 'reasons' in r:  # stored at review time (since 12 Nov)
            codes = r['reasons'] or ['no_reason_stored']
        else:  # older records: the day's current list, which a rebuild may have changed
            if r['day'] not in days:
                days[r['day']] = {i['news_id']: i for i in (load(r['day']) or [])}
            item = days[r['day']].get(nid)
            codes = (
                (item['importance']['needs_review_reasons'] or ['not_flagged_after_rebuild'])
                if item
                else ['unknown_item']
            )
        for code in codes:
            out.setdefault(code, {'confirm': 0, 'reject': 0})[r['decision']] += 1
    return dict(sorted(out.items()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--serve', action='store_true')
    ap.add_argument('--port', type=int, default=PORT)
    ap.add_argument('--stats', action='store_true')
    ap.add_argument(
        '--review-log',
        help='another review log, e.g. data/review_log_test.jsonl for a clean test (the real log stays untouched)',
    )
    ap.add_argument(
        '--sample',
        action='store_true',
        help='made-up sample data (main.py has already pointed the data folder to sample/data/)',
    )
    args = ap.parse_args()
    if args.sample:
        import kap_triage.sample as sample_data

        info = sample_data.ensure()
        if info:
            print(
                f'sample data built: {info["companies"]} companies, {info["disclosures"]} disclosures, {info["days"]} days',
                flush=True,
            )
        chat.EXAMPLES = sample_data.CHAT_EXAMPLES  # the real examples name real companies
        chat.WINDOW_GUARD = (
            False  # sample/data is not the nightly DB: no 23:40-23:50 block (all four checks use this switch)
        )
        global SAMPLE
        SAMPLE = True
    if args.review_log:
        global LOG_PATH
        LOG_PATH = args.review_log
    if args.stats:
        print(' '.join(f'{k}={v}' for k, v in stats().items()))
        for code, c in reason_stats(load_reviews()).items():
            print(f'  {code} confirm={c["confirm"]} reject={c["reject"]}')
    elif args.serve:
        print(
            f'panel on http://127.0.0.1:{args.port} (bind {HOST}; Ctrl+C to stop); days={len(available_days())} sectors={len(load_sectors())} '
            f'review log={LOG_PATH}' + (' data=sample/data (made up)' if SAMPLE else '')
        )
        if SAMPLE:
            print(f'start here: http://127.0.0.1:{args.port}/genel', flush=True)
        import uvicorn
        from kap_triage.web.app import app

        uvicorn.run(app, host=HOST, port=args.port, log_level='warning', access_log=False)  # no request log
    else:
        ap.error('give --serve, --stats')


if __name__ == '__main__':
    main()
