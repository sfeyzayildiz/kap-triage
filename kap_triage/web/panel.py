"""Panel pages: chat with the agent (start page) and the morning list per sector desk, with a human
confirm step for flagged items. The routes are in app.py (FastAPI); this module renders the HTML.

Local only (binds 127.0.0.1). Reads the saved morning list data/morning_<day>.jsonl (no LLM,
no network). Desk = Matriks sector of the symbol (table symbol_sectors), optionally grouped by
DESKS below ({"sector name": "desk name"}, filled after the sector load); no sector -> "Atanmamış".
Reviewer decisions for flagged items are appended to data/review_log.jsonl (not the DB, so the
panel never holds a DB lock the nightly job needs). Latest decision per news_id wins, but only for the
extraction it was made on: a decision on other extracted values counts as no decision (decision_for).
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
from kap_triage.demo.render import DARK_TOKENS, DEMO_CSS
from kap_triage.review_state import (
    COUNTED_STATES,
    append_review,
    decision_for,
    decision_states,
    extraction_id,
    extraction_key,
    financial_view,
    form_token,
    history,
    is_revision as is_revision_item,
    load_reviews as read_reviews,
    needs_review,
    review_reasons,
    status as review_status,
)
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
    '<div class="demo-banner"><b>Örnek veri.</b> Şirketler, bildirimler, tutarlar, sektörler ve fiyatlar '
    'uydurmadır; gerçek veri lisans gereği paylaşılmaz. Sabah listeleri gerçek gece zinciriyle üretildi, '
    'yalnızca model cevapları önceden yazıldı. KAP linkleri gerçek bir bildirime gitmez. Sohbet, konu araması, '
    'bildirim kartı ve şirket özeti yerel Ollama ister (arama ve benzer bildirimler ayrıca embedding modeli); '
    'diğer sayfalar modelsiz çalışır. '
    'Başlamak için: <a href="/genel">Genel bakış</a>.</div>'
)
OVERVIEW_SAMPLE_BANNER = (
    '<div class="demo-banner"><b>Örnek veri.</b> Şirketler, bildirimler, tutarlar ve fiyatlar sentetiktir. '
    'Kaynak bağlantıları yerel örnekleri açar.</div>'
)
# Permanent data badge in the top bar; the public demo shows 'SENTETİK DEMO' in the same place.
REAL_ENV_PILL = (
    '<span class="env-pill real" title="Bu panel gerçek KAP bildirimlerini ve lisanslı Matriks verisini gösterir; '
    'yalnız yerel kullanım içindir.">'
    '<i aria-hidden="true"></i>GERÇEK · Matriks</span>'
)
SAMPLE_ENV_PILL = (
    '<span class="env-pill" title="Şirketler, bildirimler, tutarlar ve fiyatlar uydurmadır.">'
    '<i aria-hidden="true"></i>ÖRNEK VERİ · gerçek veri yok</span>'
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
        return not priority(i)[0]

    return dict(sorted(groups.items(), key=lambda kv: (-sum(look(i) for i in kv[1]), kv[0] == UNASSIGNED, kv[0])))


def load_reviews(path=None):
    return read_reviews(LOG_PATH if path is None else path)


def stale_decision(item, reviews):
    return bool(reviews.get(str(item['news_id']))) and decision_for(item, reviews) is None


def record_review(news_id, day, decision, note, path=None, now=None, reasons=None, extraction=None, token=None):
    if decision not in DECISIONS:
        raise ValueError('decision')
    record = {
        'news_id': str(news_id),
        'day': day,
        'decision': decision,
        'note': (note or '')[:500],
        'at': (now or datetime.now()).isoformat(timespec='microseconds'),
    }
    if reasons is not None:
        record['reasons'] = list(reasons)
    if extraction is not None:
        record.update(extraction=extraction_key(extraction), extraction_id=extraction_id(extraction))
    if token is not None:
        record['form_token'] = token
    append_review(LOG_PATH if path is None else path, record)
    return record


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


THEMES = ('auto', 'dark', 'light')  # the switch cycles in this order
THEME_LABELS = {'light': 'Açık', 'dark': 'Koyu', 'auto': 'Sistem'}
CSS = (
    DEMO_CSS
    + '@media (prefers-color-scheme: dark){:root[data-theme=auto]{'
    + DARK_TOKENS
    + '}}'
    + chat.CSS
    + """
summary{cursor:pointer}
button:where(:not([class])){font:inherit;background:var(--accent);color:var(--on-accent);
border:0;border-radius:6px;padding:7px 12px;cursor:pointer}
button.primary{font-family:inherit;font-weight:600}
a.theme-btn{font:.84rem Arial,sans-serif;text-decoration:none}
nav.main-nav .tools{min-width:0}
nav.main-nav summary{font-size:.86rem;font-weight:600;color:var(--muted);padding:7px 10px}
nav.main-nav summary:hover{color:var(--ink)}
nav.main-nav .tool-links{padding-left:6px}
nav.main-nav .tool-links a{white-space:normal}
.card,.source-box,.review,#son,#piyasa,#analiz-sonuc{scroll-margin-top:14px}
a.badge{text-decoration:none}
.badge.warn{color:var(--amber);border-color:var(--amber)}
.badge.clean{color:var(--accent);border-color:var(--accent)}
.status-pending{--review-tone:var(--amber);--review-tint:color-mix(in srgb,var(--amber) 9%,var(--surface))}
.status-rejected{--review-tone:var(--red);--review-tint:var(--tint-red)}
.status-confirmed{--review-tone:var(--green);--review-tint:var(--tint-green)}
.card:is(.status-pending,.status-rejected,.status-confirmed),
.overview-priority:is(.status-pending,.status-rejected,.status-confirmed),
.overview-record:is(.status-pending,.status-rejected,.status-confirmed){border-left:3px solid var(--review-tone)}
.overview-priority:is(.status-pending,.status-rejected,.status-confirmed){background:var(--review-tint)}
.review.review-callout{color:var(--review-tone)}
:is(.status-pending,.status-rejected,.status-confirmed) :is(.overview-warning,.overview-reason,.overview-error,.amt-err,.big-val),
.overview-priority:is(.status-pending,.status-rejected,.status-confirmed) .eyebrow,
:is(.status-pending,.status-rejected,.status-confirmed) :is(.overview-amounts dd,.review-callout>b),
article[aria-labelledby=overview-priority-title]:is(.status-pending,.status-rejected,.status-confirmed) .note-line,
.overview-record:is(.status-pending,.status-rejected,.status-confirmed) .overview-money b{color:var(--review-tone)}
:is(.status-pending,.status-rejected,.status-confirmed) :is(.err-amt,.source-box,.review-callout){
border-color:var(--review-tone);background:var(--review-tint)}
:is(.status-pending,.status-rejected,.status-confirmed) :is(.review-callout strong,.source-box>.row-between .ev-lbl){color:var(--review-tone)}
.status-pending .ev-risk,.status-confirmed .ev-risk{border-color:var(--amber);background:var(--surface-2)}
.status-pending .ev-risk .ev-lbl,.status-confirmed .ev-risk .ev-lbl{color:var(--amber)}
.review form{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin-top:6px}
.review input[type=text]{flex:1 1 180px;width:auto;min-width:0}
.review button[value=confirm]{color:var(--green);border-color:var(--green)}
.review button[value=reject]{color:var(--red);border-color:var(--red)}
.choices{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr));gap:10px}
.choice{display:flex;flex-direction:column;gap:4px;background:var(--surface);border:1px solid var(--line);
border-radius:8px;padding:14px;color:var(--ink);text-decoration:none;box-shadow:var(--shadow)}
.choice:hover{border-color:var(--accent)}.choice .ic{font-size:1.4rem;color:var(--accent)}.choice.free{border-style:dashed}
form.guided{display:grid;grid-template-columns:1fr 1fr;gap:10px 16px;background:var(--surface);
border:1px solid var(--line);border-radius:8px;padding:14px}
form.guided label{display:flex;flex-direction:column;font-size:.85rem;color:var(--muted);gap:4px}
form.guided .wide{grid-column:1/-1}form.guided button{justify-self:start}
.overview-amounts dd{white-space:normal}
.overview-record .overview-money b{white-space:normal}
.chart-table{margin-top:10px}
.archive-table table.t :is(th,td){white-space:nowrap}
.approval-copy{white-space:pre-wrap;overflow-wrap:anywhere}
.stack-form .actions{align-items:end}
.stack-form .actions label{flex:1 1 14rem;min-width:0}
@media (prefers-color-scheme: dark){:root[data-theme=auto] .overview-chart{--price-index:#a4c8ff}}
@media (max-width:960px){nav.main-nav .tools[open]{flex-basis:100%}
nav.main-nav summary{padding:5px 9px;font-size:.82rem}nav.main-nav .tool-links{display:flex;flex-wrap:wrap}}
@media (max-width:640px){nav.main-nav summary{padding:4px 6px;font-size:.75rem}
form.guided{grid-template-columns:1fr}.review input[type=text]{flex-basis:100%}
.overview-chart .price-svg text[y="14"]{transform:translateY(8px)}
.overview-chart .price-svg text[x="40"]{font-size:19px}}
"""
)


def page(title, body, extra_css='', *, current_path=''):
    """Render the shared frame with optional page-specific styles."""
    sample_banner = OVERVIEW_SAMPLE_BANNER if current_path == '/genel' else SAMPLE_BANNER
    return (
        f'<!doctype html><html lang="tr"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)}</title>'
        f'<style>{CSS}{extra_css}</style></head><body>{chat.header(SAMPLE_ENV_PILL if SAMPLE else REAL_ENV_PILL)}'
        '<div class="app-shell">'
        f'<aside class="side-nav">{chat.render_menu(current_path)}</aside><main>'
        f'{sample_banner if SAMPLE else ""}{body}</main></div></body></html>'
    )


WINDOW_MSG = "Gece toplama penceresi (23:40-23:50): veritabanına dokunulmuyor. 23:50'den sonra tekrar deneyin."


def reads_db(path, query=''):
    """GET routes that open the DB (day page: sectors, prices, source sentences; desks JSON: sectors;
    form step 2 with a company: symbols; themes: counts, sectors, links)."""
    if re.match(r'^/(day|api/(v1/)?desks)/', path) or path == '/themes' or path.startswith('/themes/'):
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
    return (503, page('Gece toplama', f'<p>{WINDOW_MSG}</p>', current_path=path))


def disclosure_texts(ids, db=DB_PATH):
    """Read source documents for a saved list in one read-only query."""
    import duckdb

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
    return {str(nid): text for nid, text in rows}


def sources_for_items(items, db=DB_PATH, *, documents=None):
    """Find the sentence containing the recorded amount, using already-read documents when available."""
    from kap_triage.analysis.defence import source_sentence

    amounts = {str(item['news_id']): item['amount'] for item in items if item.get('amount') is not None}
    if documents is None:
        documents = disclosure_texts(list(amounts), db)
    return {nid: source_sentence(documents[nid], amount) for nid, amount in amounts.items() if nid in documents}


def review_context(item, day, *, document, source):
    """Bind the form to the same source context the card uses to render its evidence."""
    evidence = {
        'source': source if item.get('amount') is not None else None,
        'instruction': 'amount_from_instruction' in review_reasons(item),
        'document': document or None,
    }
    return evidence, form_token(item, day, evidence)


def source_html(source, *, instruction=False):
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
    if instruction:
        return (
            '<div class="ev-box ev-risk"><b class="ev-lbl">Talimat riski işaretli tutar cümlesi</b>'
            f'<p>“{"".join(parts)}”</p></div>'
        )
    return f'<div class="src src-doc">Kaynak cümle: “{"".join(parts)}”</div>'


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


NO_SOURCE_REVIEW = (
    'Kaynak bildirim metni okunamadığı için karar şu an kaydedilemez. '
    'KAP bildirimini okuyun; kaynak erişilebilir olduğunda sayfayı yenileyip karar verin.'
)


def render_item(item, day, reviews, chart='', source=None, watched=None, back=None, *, document=None):
    from kap_triage.analysis.morning import REVIEW_TR, reaction_text, reason_text
    from kap_triage.assistant.names import company_label

    reviews = reviews or {}
    nid = item['news_id']
    status_code, status, status_cls = verification_status(item, reviews)
    decided = decision_for(item, reviews)
    view = financial_view(item, reviews)
    cls = f'status-{status_code}' if status_code != 'clean' else ('high' if view and view['level'] == 'high' else '')
    context, token = review_context(item, day, document=document, source=source)
    source, instruction, document = context['source'], context['instruction'], context['document']
    attention = status_code in ('pending', 'rejected')
    badges = (
        (
            f'<span class="badge {"high" if view["level"] == "high" else ""}">'
            f'{e(LEVEL_BADGE_TR.get(view["level"], view["level"]))} (skor {e(view["score"])})</span> '
            if view
            else f'<span class="badge">{e(NO_LEVEL_TR.get(status_code, 'Önem puanı bulunmuyor'))}</span> '
        )
        + f'<span class="badge {status_cls}">{e(status)}</span>'
    )
    if status_code == 'pending':
        badges += f' <a class="badge warn" href="#r{e(nid)}">kontrol et ↓</a>'
    if watched:
        badges += ' <span class="badge">takipte</span>'
    published = item.get('published_at')
    timing = f' · <span class="nowrap">{e(tr_time(published))}</span>' if published else ''
    amount = (
        fmt_full_amount(item['amount'], item.get('currency'))
        if item.get('amount') is not None
        else _amount_display(item, status_code)[0]
    )
    out = [
        f'<article class="card {cls}" id="c{e(nid)}"><div class="row-between">'
        f'<div><span class="ticker-pill">{e(item["symbol"])}</span> '
        f'<b>{e(company_label(item["symbol"], short=True))}</b>'
        f'<span class="muted">{timing} · <span class="nowrap">#{e(nid)}</span></span></div>'
        f'<div>{badges}</div></div>'
    ]
    if attention:
        label, evidence = source_amount_display(source, instruction=instruction)
        out.append(
            '<div class="cmp-grid"><div class="cmp-card"><small>' + e(label) + '</small>'
            f'<b>{e(evidence)}</b></div><div class="cmp-card err-amt">'
            f'<small>Kayıtlı çıkarım</small><span class="amt-err">{e(amount)}</span></div></div>'
        )
    else:
        out.append(f'<div class="big-val">{e(amount)}</div>')
    if item.get('amount') is not None:
        if source is None:
            src_body = '<div class="src muted">Kaynak metin okunamadı; KAP bildirimini kontrol edin.</div>'
        else:
            src_body = source_html(source, instruction=instruction)
            if source[0] is not None and not instruction:
                src_body += '<div class="muted">Tutar kaynak metinde eşleşti (analist onayından ayrıdır).</div>'
    else:
        src_body = '<div class="src muted">Tutar çıkarılmadığı için kaynak cümle eşleştirmesi yapılmadı.</div>'
    if document:
        src_body += (
            f'<details class="kart-checks"{" open" if instruction else ""}><summary>KAP bildirim metni</summary>'
            f'<div class="src-doc">{e(document)}</div></details>'
        )
    out.append(
        f'<div class="source-box ev-box" id="s{e(nid)}">'
        '<div class="row-between"><b class="ev-lbl">Kaynak bölümü</b>'
        f'<div>{kap_link(item.get("kap_url"), news_id=nid)}</div></div>{src_body}</div>'
        f'<p class="muted disclosure-subject"><b>Konu:</b> {e(item.get("subject") or "Yeni iş ilişkisi")} · '
        f'<b>Tür:</b> {e(deal_type_label(item))} · <b>Süre:</b> {e(item.get("duration") or "Belirtilmemiş")}</p>'
    )
    reasons = [reason_text(r) for r in view['reasons']] if view else []
    if status_code in NO_REASONS_TR:
        out.append(f'<div class="muted">{e(NO_REASONS_TR[status_code])}</div>')
    elif reasons:
        out.append(f'<div>Neden: {e("; ".join(reasons))}</div>')
    if item.get('reaction'):
        out.append(f'<div class="muted">Fiyat: {e(reaction_text(item["reaction"]))}</div>')
    price_href = _price_url({'gun': day}, nid)
    out.append(f'<div class="actions"><a class="qbtn" href="{e(price_href)}">Fiyat grafiğini aç →</a></div>')
    out.append(chart or '')  # built by charts.py from numbers only
    if needs_review(item) or status_code == 'rejected':
        codes = '; '.join(REVIEW_TR.get(c, c) for c in review_reasons(item))
        if decided:
            out.append(
                f'<div class="review review-callout">Kontrol edildi: {e(DECISIONS[decided["decision"]])} '
                f'({e(tr_time(decided["at"]))}){" - " + e(decided["note"]) if decided.get("note") else ""}</div>'
            )
        else:
            review = reviews.get(str(nid), ())
            stale = (
                f'Önceki karar ({e(DECISION_SHORT.get(review[-1].get("decision"), review[-1].get("decision")))}, '
                f'{e(tr_time(review[-1].get("at")))}) başka çıkarılan değerlere ait; değerleri yeniden kontrol edin.<br>'
                if review
                else ''
            )
            # POST /review needs the same readable source document; without it a decision cannot be recorded.
            form = (
                f'<form method="post" action="/review">'
                f'<input type="hidden" name="news_id" value="{e(item["news_id"])}">'
                f'<input type="hidden" name="day" value="{e(day)}">'
                f'<input type="hidden" name="token" value="{e(token)}">'
                f'<input type="text" name="note" maxlength="500" aria-label="İnceleme notu" placeholder="Not (isteğe bağlı)"> '
                + ''.join(
                    f'<button class="btn-sec" name="decision" value="{k}">{e(v)}</button>' for k, v in DECISIONS.items()
                )
                + '</form>'
                if isinstance(document, str) and document.strip()
                else f'<div class="muted">{e(NO_SOURCE_REVIEW)}</div>'
            )
            out.append(
                f'<div class="review review-callout" id="r{e(item["news_id"])}"><b>KONTROL ET:</b> {e(codes)}<br>'
                f'{stale}{form}</div>'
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
    out.append('</article>')
    return ''.join(out)


LOOK_FIRST_MAX = 3


def look_first_box(items, reviews, base=''):
    """ "Önce bak": up to 3 look-first items (high or flagged) in the morning list's order, each with its reasons
    through the same path as the cards and a link to its card.
    base: the day page's address when the box is shown elsewhere (overview); '' on the day page itself."""
    from kap_triage.analysis.morning import REVIEW_TR, priority, reason_text
    from kap_triage.assistant.names import company_label

    look = sorted((i for i in items if not priority(i)[0]), key=priority)
    if not look:
        return ''
    rows = []
    for i in look[:LOOK_FIRST_MAX]:
        view = financial_view(i, reviews)
        status = review_status(i, reviews)
        # importance reasons only with a financial level; the box keeps the measured order either way
        if status == 'pending':
            head = 'kontrol et (karar eski çıkarıma ait)' if stale_decision(i, reviews) else 'kontrol et'
            why = [head + ': ' + ', '.join(REVIEW_TR.get(c, c) for c in review_reasons(i))]
        elif status == 'rejected':
            why = ['çıkarım hatalı bulundu; önem hesaplanmadı']
        else:
            why = [reason_text(r) for r in view['reasons']] if view else []
        rows.append(
            f'<li><a href="{e(base)}#c{e(i["news_id"])}"><b>{e(company_label(i["symbol"], short=True))}</b></a> '
            f'<span class="muted">{e(i["symbol"])}</span>: {e("; ".join(why) or level_label(i, reviews))}</li>'
        )
    more = (
        f'<p class="muted">Günün listesinde {len(look) - LOOK_FIRST_MAX} öncelikli bildirim daha var.</p>'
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
    documents=None,
):
    watch_set = set(watch or ())
    watch_active = watch is not None and not watch_broken
    watched_items = [i for i in items if i['symbol'] in watch_set] if watch_active else []
    filtered = only_watched and watch_active
    shown = watched_items if filtered else items
    groups = by_desk(shown, sectors, desks)
    flagged = [i for i in shown if needs_review(i)]
    done = sum(decision_for(i, reviews) is not None for i in flagged)
    body = [
        f'<div class="eyebrow">Sabah listesi · {e(day)}</div><h1>{e(tr_day_full(day))} bildirimleri</h1>'
        f'<p class="muted">{len(items)} bildirim · <a href="/days">Tüm günlere dön</a></p>'
    ]
    if watch_broken:
        body.append(f'<div class="card flag">{e(watchlist.MESSAGES["broken"])}</div>')
    elif watch_active:
        all_a = f'<a class="qbtn{" active" if not filtered else ""}" href="/day/{e(day)}">Tümü</a>'
        only_a = (
            f'<a class="qbtn{" active" if filtered else ""}" href="/day/{e(day)}?{FILTER_PARAM}=1">'
            f'Sadece takip ettiklerim ({len(watched_items)})</a>'
        )
        body.append(f'<div class="quick-links">{all_a}{only_a}</div>')
        msg = takip_message(query)
        if msg:
            body.append(msg)
    body.append(
        f'<p class="muted">{len(shown)} bildirim, {len(groups)} masa; kontrol gereken {len(flagged)}, kontrol edilen {done}.</p>'
    )
    if not shown:
        body.append(
            '<p>Bu gün takip listenizdeki şirketlerden bildirim yok.</p>'
            if filtered and items
            else '<p>Bu gün yeni iş ilişkisi bildirimi yok.</p>'
        )
    body.append(
        '<p class="muted">Sıra: ölçülmüş gece sırası (sıralama v2, inceleme öncesi; benimsenen karar ADOPT_V2). '
        'Finansal genel bakış ise inceleme kararlarını uygular.</p>'
    )
    body.append(look_first_box(shown, reviews))
    back = f'/day/{day}?{FILTER_PARAM}=1' if filtered else f'/day/{day}'
    for desk, its in groups.items():
        body.append(f'<h2>{e(desk)} ({len(its)})</h2>')
        body += [
            render_item(
                i,
                day,
                reviews,
                (charts or {}).get(i['news_id'], ''),
                (sources or {}).get(i['news_id']),
                watched=(i['symbol'] in watch_set) if watch_active else None,
                back=back if watch_active else None,
                document=(documents or {}).get(i['news_id']),
            )
            for i in its
        ]
    body.append(
        f'<p class="muted">{"Sentetik bildirimler ve örnek kapanış verileri" if SAMPLE else "Kaynak: KAP bildirimleri ve Matriks verisi"}. '
        'Skor kurallı bir sıralamadır, tahmin değildir; '
        'karar öncesi KAP metnini okuyun.</p>'
    )
    return page(f'Sabah listesi {day}', ''.join(body), WATCH_CSS if watch_active else '', current_path=f'/day/{day}')


def render_index(days):
    lists = {day: load_day(day) or [] for day in days}
    reviews = load_reviews()
    total = sum(map(len, lists.values()))
    rows = ''.join(
        f'<tr><td><a href="/day/{e(day)}"><b>{e(day)}</b></a></td>'
        f'<td class="n">{len(items)}</td><td class="n">{sum(financial_level(i, reviews) == "high" for i in items)}</td>'
        f'<td class="n">{sum(needs_review(i) for i in items)}</td>'
        f'<td><a class="qbtn" href="/genel?gun={e(day)}">Genel bakışta aç</a></td></tr>'
        for day, items in lists.items()
    )
    archive = (
        '<div class="panel-box scroll archive-table" role="region" aria-label="Sabah listesi arşivi" tabindex="0">'
        '<table class="t"><thead><tr><th>Gün</th><th class="n">Bildirim</th>'
        '<th class="n">Yüksek önem</th><th class="n">Kontrol işareti</th><th>İşlem</th></tr></thead>'
        f'<tbody>{rows}</tbody></table></div>'
        if lists
        else '<div class="empty-box">Kayıtlı sabah listesi yok.</div>'
    )
    return page(
        'Sabah listeleri',
        f'<section><div class="eyebrow">Sabah listeleri · {len(lists)} gün</div>'
        f'<h1>Sabah listesi günleri</h1><p class="muted">Toplam {len(lists)} gün ve {total} bildirim.</p>'
        f'{archive}</section>',
        current_path='/days',
    )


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
        current_path='/themes',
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
    return page(f'Temalar {start}', ''.join(body), current_path=f'/themes/{start}')


# --- overview (/genel) and review history (/kontroller) ---
CHART_DAYS = 30
OVERVIEW_CSS = """
.kpi-grid{grid-template-columns:repeat(3,minmax(0,1fr))}
.overview-record.is-selected{border-left:3px solid var(--review-tone,var(--accent));background:var(--surface-2)}
.overview-record details{margin-top:6px}
.overview-record .actions{margin-top:5px}
.overview-list .filter-check{display:flex;flex-direction:row;align-items:center;gap:6px;grid-column:1/-1}
.filter-check input{width:auto;margin:0}
@media(max-width:960px){.overview-list .filter-actions{grid-column:1/-1}}
@media(max-width:640px){.kpi-grid{grid-template-columns:1fr}}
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
@media (max-width:640px){.hr{grid-template-columns:1fr auto}.hr .hv{order:2}.hr .hbar{order:3;grid-column:1/-1}}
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
    """Counts of one saved list: disclosures, look first (high or flagged), flagged, flagged with a decision
    on its current extraction."""
    from kap_triage.analysis.morning import priority

    look = [i for i in items if not priority(i)[0]]
    flagged = [i for i in items if needs_review(i)]
    return {
        'n': len(items),
        'look': len(look),
        'flagged': len(flagged),
        'done': sum(decision_for(i, reviews) is not None for i in flagged),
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
    """[(decision record, its item from the saved list or None, record state)], newest decision first.

    Every stored record is kept (audit trail); the state comes from review_state.decision_states."""
    load = load or load_day
    lists = {}
    rows = []
    for position, (r, state) in enumerate(decision_states(reviews)):
        if r['day'] not in lists:
            lists[r['day']] = {i['news_id']: i for i in (load(r['day']) or [])}
        rows.append((position, r, lists[r['day']].get(r['news_id']), state))
    # equal timestamps keep log order, so the newest record of an extraction stays on top
    rows.sort(key=lambda row: (row[1]['at'], row[0]), reverse=True)
    return [row[1:] for row in rows]


DECISION_STATE_TR = {
    'current': 'geçerli',
    'stale': 'eski çıkarıma ait',
    'unmatched': 'son karar · güncel çıkarım bulunamadı',
    'superseded': 'sonraki kararla değişti',
    'legacy': 'eski biçim (çıkarıma bağlı değil)',
    'legacy_uncounted': 'eski biçim · sayılmaz',
}


def decision_state_label(record, item, state):
    """The record's state for the history table. 'geçerli' only when the saved list's extraction matches it."""
    if state == 'latest':
        if item is None:
            state = 'unmatched'
        else:
            state = 'current' if record.get('extraction_id') == extraction_id(item) else 'stale'
    return DECISION_STATE_TR[state]


def stored_reasons(record):
    """The reasons stored with a decision; without them the reason is unknown (today's list may differ)."""
    return record.get('reasons') or ['no_reason_stored']


def review_summary(rows):
    if not rows:
        return (
            '<p>Henüz kontrol kararı yok. Sabah listesinde "kontrol et" işaretli bir bildirimde Doğru veya Yanlış seçin; '
            'karar burada görünür.</p>'
        )
    counted = [r for r, _, state in rows if state in COUNTED_STATES]
    wrong = sum(r['decision'] == 'reject' for r in counted)
    total = (
        f' Sayım her bildirim ve çıkarım için son kararı kullanır; günlükte {len(rows)} kayıt var, hiçbiri silinmez.'
        if len(counted) != len(rows)
        else ''
    )
    return (
        f'<p>{len(counted)} karar: {wrong} kararda çıkarım hatalıydı (işaret gerçek bir hatayı yakaladı), '
        f'{len(counted) - wrong} kararda çıkarım doğruydu (gereksiz alarm).{total}</p>'
    )


def render_reviews(rows, rstats):
    from kap_triage.assistant.names import company_label

    body = [chat.NAV, '<h1>Kontrol geçmişi</h1>', review_summary(rows)]
    if rows:
        body.append('<h2>İşaret türüne göre</h2>' + flag_chart(rstats))
        trs = []
        for r, item, state in rows:
            codes = stored_reasons(r)
            who = (
                f'{e(company_label(item["symbol"], short=True))} <span class="muted">{e(item["symbol"])}</span>'
                if item
                else '<span class="muted">listede yok</span>'
            )
            note = r.get('note') or ''  # free text
            trs.append(
                f'<tr><td>{e(tr_time(r["at"]))}</td><td><a href="/day/{e(r["day"])}#c{e(r["news_id"])}">{e(tr_day(r["day"]))}</a></td>'
                f'<td>{who}</td><td>{e("; ".join(code_text(c) for c in codes))}</td>'
                f'<td>{e(DECISION_SHORT.get(r["decision"], r["decision"]))}</td>'
                f'<td>{e(decision_state_label(r, item, state))}</td><td>{e(note)}</td></tr>'
            )
        body.append(
            '<h2>Kararlar</h2><div class="scroll"><table class="t"><tr><th>Karar zamanı</th><th>Gün</th><th>Şirket</th>'
            f'<th>İşaret</th><th>Karar</th><th>Durum</th><th>Not</th></tr>{"".join(trs)}</table></div>'
        )
    body.append(f'<p class="muted">{e(REVIEW_NOTE)}</p>')
    return page('Kontrol geçmişi', ''.join(body), OVERVIEW_CSS, current_path='/kontroller')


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
    'clean': ('Uyarı yok', 'clean'),
    'pending': ('Kontrol bekliyor', 'warn'),
    'confirmed': ('Analist onayladı', 'done'),
    'rejected': ('Çıkarım hatalı', 'flag'),
}
STALE_PENDING_LABEL = 'Kontrol bekliyor (karar eski çıkarıma ait)'
# importance reasons (points, turnover ratio, history multiple) come from the extracted amount: shown only with a level
NO_REASONS_TR = {
    'pending': 'Önem gerekçeleri: hesaplanmadı · çıkarım onaylanmadı',
    'rejected': 'Önem gerekçeleri: hesaplanmadı · çıkarım hatalı bulundu',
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


def deal_type_label(item):
    if is_revision_item(item):
        return 'Revizyon'
    return EVENT_TYPE_TR.get((item.get('event_type') or '').lower(), 'Yeni iş ilişkisi')


def verification_status(item, reviews):
    code = review_status(item, reviews)
    label, cls = KONTROL_LABELS[code]
    if code == 'pending' and stale_decision(item, reviews):
        label = STALE_PENDING_LABEL
    return code, label, cls


NO_LEVEL_TR = {'pending': 'Önem: inceleme bekliyor', 'rejected': 'Önem: çıkarım reddedildi'}


def financial_level(item, reviews):
    view = financial_view(item, reviews)
    return view['level'] if view else None


def level_label(item, reviews):
    code = review_status(item, reviews)
    if code in NO_LEVEL_TR:
        return NO_LEVEL_TR[code]
    level = financial_level(item, reviews)
    return LEVEL_BADGE_TR.get(level, level or 'Önem puanı bulunmuyor')


def overview_order(items, reviews):
    """Put pending and rejected records first by recency, then eligible items by financial importance."""
    rank = {'high': 0, 'medium': 1, 'low': 2}
    newest_first = sorted(items, key=lambda i: str(i.get('published_at') or ''), reverse=True)
    without_level, with_level = [], []
    for item in newest_first:
        view = financial_view(item, reviews)
        if view is None:
            without_level.append(item)
        else:
            with_level.append((rank.get(view['level'], 3), -(view['score'] or 0), item))
    with_level.sort(key=lambda row: row[:2])
    return without_level + [item for _, _, item in with_level]


def revenue_reason(view):
    return next((r for r in view['reasons'] if r.get('code') == 'size_vs_revenue'), None) if view else None


def primary_reason_text(reasons):
    from kap_triage.analysis.morning import reason_text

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
    wset = set(watch or ())
    out = []
    for item in items:
        if params.get('sirket') and item['symbol'].upper() != params['sirket']:
            continue
        if params.get('onem') and financial_level(item, reviews) != params['onem']:
            continue
        if params.get('kontrol') and verification_status(item, reviews)[0] != params['kontrol']:
            continue
        if params.get('takip') == '1' and watch is not None and item['symbol'] not in wset:
            continue
        out.append(item)
    return overview_order(out, reviews)


def _amount_display(item, status_code):
    """(headline_text, full_text, warning_note) for an item's extracted amount."""
    amt = item.get('amount')
    cur = item.get('currency')
    note = ''
    if status_code == 'pending':
        note = 'Kontrol bekleyen çıkarım'
    elif status_code == 'rejected':
        note = 'Çıkarım hatalı olarak işaretlendi'
    if amt is None:
        # An empty amount is what the system read, not a fact about the source text.
        if 'run_error' in review_reasons(item):
            return 'Tutar çıkarılamadı', 'Çıkarım başarısız oldu', 'Çıkarım hatası'
        if needs_review(item):
            check = ' KAP metnini kontrol edin.' if status_code == 'pending' else ''
            full = 'Sistem tek bir tutar çıkaramadı; metinde birden çok ya da belirsiz tutar olabilir.' + check
            return 'Tutar çıkarılamadı', full, note
        return 'Tutar bulunamadı', 'Otomatik okumada metinde tutar bulunmadı', note
    short_s = fmt_short_amount(amt, cur)
    full_s = fmt_full_amount(amt, cur)
    if is_revision_item(item) and item.get('previous_amount') is not None:
        delta = amt - item['previous_amount']
        delta_s = fmt_short_amount(delta, cur)
        return (
            short_s,
            f'Yeni toplam: {full_s} · Revizyon artışı: {fmt_full_amount(delta, cur)} (önceki: {fmt_full_amount(item["previous_amount"], cur)})',
            f'Revizyon artışı: {delta_s}' + (f' · {note}' if note else ''),
        )
    return short_s, full_s, note


def _revenue_fact(item, view):
    from kap_triage.analysis.morning import tr_num

    rr = revenue_reason(view)
    rev_label = 'Revizyon artışı / yıllık ciro' if is_revision_item(item) else 'Tutar / yıllık ciro'
    if view is None:
        return rev_label, 'hesaplanmadı · çıkarım onaylanmadı', ''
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


def overview_priority(items, reviews):
    """Prefer an outstanding review (the newest one), then the first item of the overview's UI order."""
    ranked = overview_order(items, reviews)
    return next(
        (item for item in ranked if verification_status(item, reviews)[0] == 'pending'),
        ranked[0] if ranked else None,
    )


def source_amount_display(source, *, instruction=False):
    if instruction:
        return 'Kaynak metindeki tutar', 'İnceleme gerekli'
    if source and source[0] and source[1]:
        a, b = source[1][0]
        return 'Kaynak metindeki tutar eşleşmesi', source[0][a:b]
    return 'Kaynak metindeki tutar', 'Tutar eşleşmesi yok' if source is not None else 'Kaynakta incele'


def _render_featured_card(item, day, reviews, source=None):
    from kap_triage.analysis.morning import REVIEW_TR, reason_text

    nid = item['news_id']
    status_code, status, status_cls = verification_status(item, reviews)
    amount, full_amount, note = _amount_display(item, status_code)
    needs_attention = status_code in ('pending', 'rejected')
    cls = 'overview-priority' if needs_attention else 'panel-box feature'
    cls += f' status-{status_code}'
    title = f'Önce Bak · {item["symbol"]}'
    codes = review_reasons(item)
    reasons = ' · '.join(REVIEW_TR.get(code, code) for code in codes)
    view = financial_view(item, reviews)
    financial = primary_reason_text(view['reasons']) if view else ''
    if view and view['reasons'] and status_code == 'clean':
        financial = 'Kayıtlı çıkarıma göre ' + financial[0].lower() + financial[1:]
    if view:
        long_contract = next((r for r in view['reasons'] if r['code'] == 'long_contract'), None)
        if long_contract:
            duration = reason_text(long_contract)
            if duration.casefold() not in financial.casefold():
                financial += f' · Kayıtlı {duration}'
    elif item.get('duration'):
        financial = f'Kayıtlı süre: {item["duration"]}'
    note_line = ' · '.join(filter(None, (reasons or note, financial)))
    source_label, evidence = source_amount_display(source, instruction='amount_from_instruction' in codes)
    warning = ' İnsan incelemesi gerekli.' if status_code == 'pending' else ''
    source_href = f'/day/{e(day)}#s{e(nid)}'
    return (
        f'<article class="{cls}" aria-labelledby="overview-priority-title">'
        f'<p class="eyebrow">Öncelikli bildirim · {e(tr_day_full(day))}</p>'
        f'<h2 id="overview-priority-title">{e(title)}</h2>'
        f'<dl class="overview-amounts"><div><dt>{e(source_label)}</dt>'
        f'<dd>{e(evidence)}</dd></div><div><dt>Kayıtlı çıkarım</dt>'
        f'<dd class="{"overview-error" if needs_attention else ""}" title="{e(full_amount)}">{e(amount)}</dd>'
        '</div></dl><div class="row-between">'
        f'<p class="{"overview-warning" if needs_attention else "muted"}">'
        f'<span class="badge {status_cls}">{e(status)}</span>{e(warning)}</p>'
        f'<a class="btn-sec overview-source" href="{source_href}">Kaynağı incele →</a></div>'
        + (f'<p class="note-line">{e(note_line)}</p>' if note_line else '')
        + '</article>'
    )


def _render_result_item(item, selected_day, reviews, base_params, selected_price_id=None):
    from kap_triage.analysis.morning import REVIEW_TR, reason_text
    from kap_triage.assistant.names import company_label

    view = financial_view(item, reviews)
    nid = item['news_id']
    st_code, st_label, st_cls = verification_status(item, reviews)
    lvl_label = level_label(item, reviews)
    amt_short, amt_full, amt_note = _amount_display(item, st_code)
    rev_label, rev_val, rev_src = _revenue_fact(item, view)
    rx_str = reaction_summary(item)
    src_href = f'/day/{e(selected_day)}#s{e(nid)}'
    price_href = _price_url(base_params, nid)
    sel_cls = ' is-selected' if selected_price_id == nid else ''
    status_cls = f' status-{st_code}'
    published = item.get('published_at')
    timing = f' · {e(tr_time(published))}' if published else ''

    all_reasons = (
        [
            f'<li>{e(reason_text(r))}'
            + (f' <span class="muted">(+{e(r["points"])} puan)</span>' if r.get('points') else '')
            + '</li>'
            for r in view['reasons']
        ]
        if view
        else []
    )
    no_reasons = NO_REASONS_TR.get(st_code)
    rev_rec = decision_for(item, reviews)
    rcodes = ' · '.join(REVIEW_TR.get(c, c) for c in review_reasons(item))
    review_detail = ''
    if rev_rec:
        note_s = f' — {e(rev_rec["note"])}' if rev_rec.get('note') else ''
        review_detail += (
            f'<p><b>Analist kararı:</b> {e(DECISION_SHORT.get(rev_rec["decision"], rev_rec["decision"]))} '
            f'({e(tr_time(rev_rec["at"]))}){note_s}</p>'
        )
    detail_html = (
        '<details class="why-details"><summary>Neden öne çıktı? · tam tutar ve teknik ayrıntı</summary>'
        f'<p><b>Tam tutar:</b> {e(amt_full)}</p>'
        + (
            f'<p><b>Önem puanı:</b> {e(view["score"])} ({e(lvl_label)})</p>'
            if view
            else f'<p><b>Önem puanı:</b> hesaplanmadı ({e(lvl_label)})</p>'
        )
        + (f'<ul>{"".join(all_reasons)}</ul>' if all_reasons else '')
        + (f'<p class="muted">{e(no_reasons)}</p>' if no_reasons else '')
        + review_detail
        + '<p class="muted">Ciro oranı toplam sözleşmenin (revizyonda artışın) yıllık ciroya oranıdır; '
        'yıllık gelir tahmini değildir. Kapanış farkı nedensellik kanıtlamaz.</p></details>'
    )
    return (
        f'<li class="overview-record{status_cls}{sel_cls}" data-news-id="{e(nid)}">'
        f'<div class="overview-company"><a href="{src_href}"><span class="ticker-pill">{e(item["symbol"])}</span> '
        f'{e(company_label(item["symbol"], short=True))}</a>'
        f'<small class="muted">{e(tr_day_full(selected_day))}{timing}</small></div>'
        f'<div class="overview-subject">{e(item.get("subject") or deal_type_label(item))}'
        + (f'<small class="overview-reason">{e(rcodes)}</small>' if rcodes else '')
        + f'<small class="muted">{e(rev_label)}: <b>{e(rev_val)}</b>'
        + (f' ({e(rev_src)})' if rev_src else '')
        + f' · {e(rx_str)}</small>'
        f'<div class="actions"><a class="qbtn" href="{e(price_href)}">Fiyat grafiğini aç</a></div>'
        f'{detail_html}</div>'
        f'<div class="overview-money"><b title="{e(amt_full)}">{e(amt_short)}</b>'
        + (f'<small class="muted">{e(amt_note)}</small>' if amt_note else '')
        + '</div>'
        f'<div class="overview-status"><span class="badge {st_cls}">{e(st_label)}</span>'
        f'<small class="muted">{e(lvl_label)}</small></div></li>'
    )


def disclosure_records(rows):
    """The demo's four-column disclosure list, which becomes a card list on narrow screens."""
    return (
        '<div class="overview-columns" aria-hidden="true"><span>Bildirim</span><span>Konu ve inceleme nedeni</span>'
        '<span>Tutar</span><span>Durum</span></div>'
        f'<ul class="overview-records" role="list">{"".join(rows)}</ul>'
    )


def control_donut_html(filtered_items, reviews):
    """SVG donut of the 4 verification statuses over filtered_items + accessible legend & table."""
    counts = {k: 0 for k in OVERVIEW_KONTROL}
    for item in filtered_items:
        counts[verification_status(item, reviews)[0]] += 1
    total = len(filtered_items)
    if total == 0:
        return (
            '<div class="panel-box"><h2>Kontrol durumu</h2>'
            '<p class="muted">Filtrelenmiş sonuç dağılımı</p>'
            '<div class="empty-box">Eşleşen bildirim yok</div></div>'
        )
    colours = {
        'clean': 'var(--accent)',
        'pending': 'var(--amber)',
        'confirmed': 'var(--green)',
        'rejected': 'var(--red)',
    }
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
        leg_items.append(f'<li><span><i class="dot {code}"></i>{e(lbl)}</span><b>{cnt} (%{share})</b></li>')
        trs.append(f'<tr><td>{e(lbl)}</td><td class="n">{cnt}</td><td class="n">%{share}</td></tr>')
    tbl = (
        '<details class="chart-table"><summary>Sayısal tablo</summary>'
        f'<table class="t"><tr><th>Durum</th><th class="n">Adet</th><th class="n">Pay</th></tr>{"".join(trs)}</table></details>'
    )
    return (
        '<div class="panel-box"><h2>Kontrol durumu</h2>'
        f'<p class="muted">Filtrelenmiş {total} bildirimin kontrol durumu dağılımı</p>'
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
        view = financial_view(item, reviews)
        rr = revenue_reason(view)
        if rr is not None:
            eligible.append((view['ratio'] * 100.0, rr, item))
    eligible.sort(key=lambda x: (-x[0], x[2]['symbol']))
    top_rows = eligible[:5]
    sub = (
        f'Dahil edilen: {len(top_rows)} / {len(eligible)} uygun yeni işlem '
        '(kontrol bekleyenler, hatalı çıkarımlar ve revizyonlar hariç; ortak 0 ekseni).'
    )
    if not top_rows:
        return (
            '<div class="panel-box"><h2>Yıllık ciroya oran karşılaştırması</h2>'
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
        '<div class="panel-box"><h2>Yıllık ciroya oran karşılaştırması</h2>'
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
    priority_source=None,
    company_symbols=None,
):
    """Financial overview (/genel): KPIs, featured deals, GET filter form, charts and collapsible research notes."""
    from kap_triage.assistant.names import company_label

    days = sorted(stats, reverse=True)
    selected_day = selected_day if (selected_day and selected_day in stats) else (days[0] if days else None)
    watch_on = watch is not None or watch_broken
    params = (
        dict(filters) if filters is not None else parse_overview_params(query, valid_days=set(days) if days else None)
    )
    if selected_day:
        params_with_day = (
            {**params, 'gun': selected_day}
            if selected_day != (days[0] if days else None)
            else {k: v for k, v in params.items() if k != 'gun'}
        )
    else:
        params_with_day = {}
    base_params = {k: v for k, v in params_with_day.items() if k != 'fiyat'}
    filtered_items = filter_overview_items(
        last_items, reviews, params, watch=(watch if (watch is not None and not watch_broken) else None)
    )
    disclaimer = (
        'Sentetik bildirimler ve örnek kapanış verileri' if SAMPLE else 'KAP bildirimleri ve Matriks kapanış verileri'
    )
    body = [f'<div class="dashboard"><p class="overview-disclaimer">{disclaimer}</p><h1>Finansal Genel Bakış</h1>']
    if not selected_day:
        body.append('<div class="empty-box">Kayıtlı sabah listesi yok.</div>')
    else:
        total_day = len(last_items)
        total_archive = sum(c['n'] for c in stats.values())
        high_day = sum(financial_level(i, reviews) == 'high' for i in last_items)
        pending_day = sum(verification_status(i, reviews)[0] == 'pending' for i in last_items)
        featured = overview_priority(filtered_items, reviews)
        if featured:
            body.append(_render_featured_card(featured, selected_day, reviews, priority_source))

        body.append(
            '<section class="overview-list" aria-labelledby="overview-list-title">'
            '<div class="row-between"><h2 id="overview-list-title">Bildirim Listesi</h2>'
            f'<a class="btn-sec" href="/days">Tüm arşiv ({total_archive}) →</a></div>'
        )
        day_opts = ''.join(
            f'<option value="{e(d)}"{" selected" if d == selected_day else ""}>{e(tr_day_full(d))} ({stats[d]["n"]})</option>'
            for d in days
        )
        symbols = set(company_symbols) if company_symbols is not None else {i['symbol'] for i in last_items}
        selected_symbol = params.get('sirket', '')
        if selected_symbol:
            symbols.add(selected_symbol)
        symbol_opts = '<option value="">Tüm şirketler</option>' + ''.join(
            f'<option value="{e(sym)}"{" selected" if sym == selected_symbol else ""}>{e(company_label(sym))}</option>'
            for sym in sorted(symbols)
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
                ('confirmed', 'Analist onayladı'),
                ('rejected', 'Çıkarım hatalı'),
            )
        )
        body.append(
            '<form class="filter-form panel-box" aria-label="Bildirim filtreleri" method="get" action="/genel">'
            f'<label>Gün<select name="gun">{day_opts}</select></label>'
            f'<label>Şirket<select name="sirket">{symbol_opts}</select></label>'
            f'<label>Önem<select name="onem">{onem_opts}</select></label>'
            f'<label>Kontrol<select name="kontrol">{kontrol_opts}</select></label>'
            '<div class="actions filter-actions no-margin"><button type="submit" class="primary">Filtrele</button>'
            '<a class="btn-sec" href="/genel" aria-label="Filtreleri temizle">Temizle</a></div>'
            '<label class="filter-check">'
            f'<input type="checkbox" name="takip" value="1"{" checked" if params.get("takip") == "1" else ""}>'
            'Yalnızca takibimdekiler</label></form>'
            f'<p class="muted overview-counts">{len(filtered_items)} / {total_day} bildirim · '
            f'<a href="/day/{e(selected_day)}">Günün tam listesi →</a></p>'
        )

        sel_pid = price_item['news_id'] if price_item else None
        if filtered_items:
            body.append(
                disclosure_records(
                    _render_result_item(i, selected_day, reviews, base_params, selected_price_id=sel_pid)
                    for i in filtered_items
                )
            )
        else:
            body.append('<div class="empty-box">Eşleşen bildirim yok.</div>')
        body.append('</section>')

        # Section 5: Market reaction + distribution + density + revenue comparison
        if price_item:
            p_head = f'Fiyat tepkisi · {price_item["symbol"]} ve XU100 · {tr_day_full(selected_day)}'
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
            '<div class="panel-box"><h2>Bildirim yoğunluğu</h2>'
            f'{column_chart(stats, end_day=selected_day)}'
            f'<details class="chart-table"><summary>Bütün günler · sayısal tablo ({len(scoped_days)} gün)</summary>'
            f'{days_table(scoped_days)}</details></div>'
        )
        body.append(
            f'<section id="piyasa"><div class="panel-box feature overview-chart"><h2>{e(p_head)}</h2>{p_body}</div></section>'
            '<section aria-label="Günlük özet göstergeleri"><div class="kpi-strip kpi-grid">'
            f'<div class="kpi"><b>{total_day}</b><span>Bildirim</span></div>'
            f'<div class="kpi"><b>{high_day}</b><span>Yüksek önem</span></div>'
            f'<div class="kpi"><b>{pending_day}</b><span>Analist kontrolü bekleyen</span></div>'
            f'</div><p class="muted">Seçili günün filtrelenmemiş özeti ({e(tr_day_full(selected_day))}).</p></section>'
            f'<section class="grid-2">{control_donut_html(filtered_items, reviews)}'
            f'{density_card}{revenue_bars_html(filtered_items, reviews)}</section>'
        )

    # Optional watchlist management section (kept compatible with /takip POST and existing tests)
    if watch_on:
        wparts = ['<section class="panel-box"><h2>Takip ettiklerin</h2>']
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
                    f'<span class="muted">{e(i["symbol"])} · {e(level_label(i, reviews))}</span></li>'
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
        '<details class="panel-box analysis-notes"><summary>Analizin Arkasında — Meraklısına</summary>',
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
    styles = OVERVIEW_CSS + (OV_WATCH_CSS if watch_on else '')
    return page('Finansal genel bakış', ''.join(body), styles, current_path='/genel')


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
    """Raw record counts of the decision log (every record, including superseded ones)."""
    c = {'reviewed': 0, 'confirm': 0, 'reject': 0}
    for r in history(load_reviews(path)):
        c['reviewed'] += 1
        c[r['decision']] += 1
    return c


def reason_stats(reviews):
    """reason code -> {'confirm': n, 'reject': n}: which checks flag real errors (codes and counts only).

    Counted decisions only (review_state.decision_states); reasons as stored with each decision."""
    out = {}
    for r, state in decision_states(reviews):
        if state not in COUNTED_STATES:  # one judgment per extraction; the log keeps the rest
            continue
        for code in stored_reasons(r):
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
        reviews = load_reviews()
        counted = [r for r, state in decision_states(reviews) if state in COUNTED_STATES]
        rejects = sum(r['decision'] == 'reject' for r in counted)
        print(f'records={stats()["reviewed"]} counted_decisions={len(counted)} reject={rejects} confirm={len(counted) - rejects}')
        for code, c in reason_stats(reviews).items():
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
