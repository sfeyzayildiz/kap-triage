"""The analyst panel as a FastAPI app. Local only: every request needs a local Host header
(DNS rebinding), a POST from another site's page is refused (Origin), and pages that read the
DB answer 503 during the nightly collection (23:40-23:50).

  HTML pages   rendered by panel.py, chat.py, form.py, reliability.py and kart.py
  /api/v1      JSON: the saved days, one morning list, the desk payload that n8n reads
  /kart        kap-kart: a card from a pasted disclosure text (no database, no Matriks)

Start: python main.py panel [--sample]   -> http://127.0.0.1:8765
"""

import json
from datetime import date, datetime
from urllib.parse import parse_qs, urlparse

from fastapi import FastAPI, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

import kap_triage.analysis.desks as desks
import kap_triage.assistant.themes as themes
import kap_triage.web.approvals as approvals
import kap_triage.web.chat as chat
import kap_triage.web.form as form
import kap_triage.web.kart as kart
import kap_triage.web.panel as panel
import kap_triage.web.reliability as reliability
import kap_triage.web.system as system
import kap_triage.web.watchlist as watchlist
from kap_triage.review_state import needs_review, review_lock, review_reasons

CSP = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'"  # no scripts, no outside resources
HTML = 'text/html; charset=utf-8'
JSON = 'application/json; charset=utf-8'
MAX_FORM = 4096  # bytes: review, watchlist, chat and form posts are short

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)  # the API docs page would load outside scripts


def theme(request):
    t = request.cookies.get('theme')
    return t if t in panel.THEMES else None


def send(request, code, body, ctype=HTML, location=None, cookie=None):
    """One response: the chosen theme on <html> (HTML pages only), the CSP header, an optional redirect and cookie."""
    t = theme(request)
    if ctype == HTML:
        if t:
            body = body.replace('<html lang="tr">', f'<html lang="tr" data-theme="{t}">', 1)
        label = panel.THEME_LABELS.get(t, panel.THEME_LABELS['light'])
        body = body.replace('>Tema: Açık</a>', f'>Tema: {label}</a>', 1)
    headers = {'Content-Type': ctype, 'Content-Security-Policy': CSP}
    if location:
        headers['Location'] = location
    if cookie:
        headers['Set-Cookie'] = cookie
    return Response(body.encode('utf-8'), status_code=code, headers=headers)


def page(request, code, title, html, css=''):
    return send(request, code, panel.page(title, html, css, current_path=request.url.path))


def kart_page(request, code, *args, **kwargs):
    return page(request, code, 'Bildirim Kartı', kart.render_body(*args, sample=panel.SAMPLE, **kwargs), kart.CSS)


def as_json(request, code, data):
    return send(request, code, json.dumps(data, ensure_ascii=False), ctype=JSON)


class BadBody(Exception):
    """A POST body the app does not read: 400 (Content-Length is not a non-negative number) or 413 (too large)."""

    def __init__(self, code):
        self.code = code


async def read_form(request, limit):
    """The urlencoded form fields of a body of at most `limit` bytes, also when it comes in chunks
    (no Content-Length). Raises BadBody; a body is never cut silently."""
    value = request.headers.get('content-length')
    if value is not None and not (value.isascii() and value.isdigit()):
        raise BadBody(400)
    if value is not None and int(value) > limit:
        raise BadBody(413)
    raw = b''
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > limit:
            raise BadBody(413)
    return {k: v[0] for k, v in parse_qs(raw.decode('utf-8', errors='replace')).items()}


def origin_ok(origin):
    """No Origin (same-site form, curl) or a local http(s) one; a malformed Origin is refused."""
    if not origin:
        return True
    try:
        u = urlparse(origin)
        return u.scheme in ('http', 'https') and u.hostname in panel.LOCAL_NAMES
    except ValueError:
        return False


@app.middleware('http')
async def local_only(request, call_next):
    if not panel.host_ok(request.headers.get('host')):
        return page(request, 403, 'Hayır', '<p>Yalnızca yerel istek.</p>')
    if request.url.path == '/onay' and request.url.hostname != '127.0.0.1':
        return page(request, 403, 'Hayır', '<p>Yalnızca 127.0.0.1.</p>')
    if request.method == 'POST' and not origin_ok(request.headers.get('origin')):
        return page(request, 403, 'Hayır', '<p>Yalnızca yerel istek.</p>')
    if request.method == 'GET':
        blocked = panel.window_block(request.url.path, request.url.query, datetime.now())
        if blocked:
            return send(request, *blocked)
    return await call_next(request)


@app.exception_handler(BadBody)
async def bad_body(request, exc):
    msg = 'Geçersiz istek.' if exc.code == 400 else 'İstek çok büyük.'
    if request.url.path == '/kart':
        return kart_page(request, exc.code, card=f'<p class="review-callout">{msg}</p>')
    return page(request, exc.code, 'Hata', f'<p>{msg}</p>')


@app.exception_handler(HTTPException)
async def not_found(request, exc):
    # unknown path or wrong method: one plain page, as for every other "no such page"
    return page(request, 404, 'Yok', '<p>Sayfa yok.</p>')


# --- pages ------------------------------------------------------------------


def saved_research_items():
    """Saved morning-list items across available days (JSONL files only; never opens DuckDB)."""
    items = []
    for day in panel.available_days():
        for item in panel.load_day(day) or ():
            items.append({**item, '_day': day})
    return items


@app.get('/')
def home(request: Request):
    qs = parse_qs(request.url.query)
    raw_sc = (qs.get('senaryo') or [''])[0].strip().upper()
    scenario = raw_sc if raw_sc in chat.SCENARIO_BY_CODE else None
    company = (qs.get('sirket') or [''])[0].strip().upper() or None
    topic = (qs.get('konu') or [''])[0].strip()[:80]
    return page(
        request,
        200,
        'KAP asistanı',
        chat.render_body(
            chat.HISTORY,
            scenario=scenario,
            company=company,
            topic=topic,
            saved_items=saved_research_items(),
            reviews=panel.load_reviews(),
            sample=panel.SAMPLE,
        ),
    )


@app.get('/days')
def days(request: Request):
    return send(request, 200, panel.render_index(panel.available_days()))


@app.get('/genel')
@app.get('/kontroller')
def overview(request: Request):
    # Optional evidence and price reads use the same nightly window guard.
    reviews = panel.load_reviews()
    rows = panel.review_rows(reviews)
    rstats = panel.reason_stats(reviews)
    if request.url.path == '/kontroller':
        return send(request, 200, panel.render_reviews(rows, rstats))
    watch, broken = watchlist.load()
    all_days = panel.available_days()
    params = panel.parse_overview_params(request.url.query, valid_days=set(all_days))
    selected_day = params.get('gun') or (all_days[0] if all_days else None)
    items_by_day = {day: panel.load_day(day) or [] for day in all_days}
    day_items = items_by_day.get(selected_day, [])
    symbols = {item['symbol'] for items in items_by_day.values() for item in items}
    filtered_items = panel.filter_overview_items(day_items, reviews, params, watch=None if broken else watch)
    in_window = chat.in_collection_window(datetime.now())
    priority = panel.overview_priority(filtered_items, reviews)
    priority_source = None
    if priority is not None and not in_window:
        priority_source = panel.sources_for_items([priority]).get(priority['news_id'])
    price_item = None
    price_html, price_note = '', ''
    if params.get('fiyat'):
        price_item = next((i for i in filtered_items if i['news_id'] == params['fiyat']), None)
        if price_item is not None:
            if in_window:
                price_note = panel.WINDOW_MSG
            else:
                from kap_triage.web.charts import overview_chart_for_item

                price_html, price_note = overview_chart_for_item(price_item)
    return send(
        request,
        200,
        panel.render_overview(
            panel.all_day_stats(all_days, reviews, load=items_by_day.get),
            day_items,
            reviews,
            rows,
            rstats,
            watch=watch,
            watch_broken=broken,
            query=request.url.query,
            selected_day=selected_day,
            filters=params,
            price_item=price_item,
            price_html=price_html,
            price_note=price_note,
            priority_source=priority_source,
            company_symbols=symbols,
        ),
    )


@app.get('/day/{day}')
def day_page(request: Request, day: str):
    items = panel.load_day(day) if panel.valid_day(day) else None
    if items is None:
        return page(request, 404, 'Yok', '<p>Bu gün için sabah listesi yok.</p>')
    from kap_triage.web.charts import charts_for_items

    query = request.url.query
    only = (parse_qs(query).get(panel.FILTER_PARAM) or [''])[0] == '1'
    watch, broken = watchlist.load()
    documents = panel.disclosure_texts([item['news_id'] for item in items])
    return send(
        request,
        200,
        panel.render_day(
            day,
            items,
            panel.load_sectors(),
            panel.DESKS,
            panel.load_reviews(),
            charts_for_items(items),
            panel.sources_for_items(items, documents=documents),
            watch=watch,
            only_watched=only,
            query=query,
            watch_broken=broken,
            documents=documents,
        ),
    )


@app.get('/tema')
def switch_theme(request: Request):
    # theme switch without JavaScript: the next theme in a cookie, back to the same page
    current = theme(request) or 'auto'  # first click from the default light theme selects dark
    nxt = panel.THEMES[(panel.THEMES.index(current) + 1) % len(panel.THEMES)]
    return send(
        request,
        303,
        '',
        location=panel.theme_back(request.headers.get('referer')),
        cookie=f'theme={nxt}; Path=/; Max-Age=31536000; SameSite=Strict',
    )


@app.get('/guvenilirlik')
def reliability_page(request: Request):
    return page(request, 200, 'Analizin Arkasında — Meraklısına', reliability.render_body(chat.NAV))


@app.get('/sistem')
def system_page(request: Request):
    body = system.render_body(
        chat.NAV,
        sample_mode=panel.SAMPLE,
        window_guard=chat.WINDOW_GUARD,
        in_window=chat.in_collection_window(datetime.now()),
    )
    return page(request, 200, 'Veri Yönetimi ve Sistem Doğrulaması', body, system.CSS)


@app.get('/form')
def form_page(request: Request):
    kind = (parse_qs(request.url.query).get('type') or [None])[0]
    kind = kind if kind in form.TYPES else None  # unknown type -> step 1
    symbols = panel.load_symbols() if kind and 'symbol' in form.FIELDS[kind] else set()
    return page(
        request,
        200,
        'Rehberli sorgu',
        form.render_body(symbols, form.display_names(), form.LAST, chat.NAV, chat.render_answer, kind=kind),
    )


@app.get('/themes')
def themes_index(request: Request):
    out = themes.load_clusters()
    if out is None:
        return send(request, 200, panel.render_themes_index([], None, 0))
    last = themes.last_clustered(out['assign'])
    return send(request, 200, panel.render_themes_index(themes.weeks(out['assign']), last, themes.count_after(last)))


@app.get('/themes/{week}')
def theme_week(request: Request, week: str):
    out = themes.load_clusters()
    start = date.fromisoformat(week) if panel.valid_day(week) else None
    if out is None or start is None or themes.week_start(start) != start:
        return page(request, 404, 'Yok', '<p>Bu hafta yok (hafta pazartesi ile başlar).</p>')
    view = themes.week_view(out, start)
    urls = themes.load_meta([a['news_id'] for v in view for a in v['items']])
    return send(request, 200, panel.render_week(str(start), view, panel.load_sectors(), urls))


@app.get('/kart')
def kart_form(request: Request):
    qs = parse_qs(request.url.query)
    ornek = (qs.get('ornek') or [''])[0]
    if ornek:
        return kart_page(request, 200, kart.example_text(ornek))
    raw_sc = (qs.get('senaryo') or [''])[0].strip().upper()
    sc = chat.SCENARIO_BY_CODE.get(raw_sc)
    if sc:
        journey = chat.render_journey(
            sc['journey'],
            caption='Hazır sentetik senaryo akışıdır; canlı model çıkarımı veya doğrulaması çalıştırılmadı.',
        )
        return kart_page(
            request,
            200,
            sc['text'],
            card=kart.render_scenario_card_html(sc),
            scenario=sc,
            journey=journey,
        )
    return kart_page(request, 200)


@app.get('/onay')
def mail_approvals(request: Request):
    return page(request, 200, 'E-posta onayı', approvals.render())


# --- forms (POST, answered with a redirect) -----------------------------------


@app.post('/onay')
async def mail_decision(request: Request):
    data = await read_form(request, MAX_FORM)
    status = await run_in_threadpool(
        approvals.decide, data.get('day', ''), data.get('desk', ''), data.get('decision', ''), data.get('reason', '')
    )
    if status == 303:
        return send(request, 303, '', location='/onay')
    messages = {
        400: 'Kararı ve ret gerekçesini kontrol edin.',
        409: 'Bu e-posta karar beklemiyor.',
        502: 'Gönderim doğrulanamadı. E-posta onay bekliyor. Yeniden onaylamadan önce yerel posta kutusunu kontrol edin.',
        503: 'İşlem tamamlanamadı. Yerel posta kutusunu ve onay listesini kontrol edin.',
    }
    return page(request, status, 'E-posta onayı', f'<p>{messages[status]}</p>')


@app.post('/review')
async def review(request: Request):
    data = await read_form(request, MAX_FORM)
    day = data.get('day', '')
    if (
        not panel.valid_day(day)
        or data.get('decision') not in panel.DECISIONS
        or not data.get('news_id')
        or not data.get('token')
    ):
        return page(request, 400, 'Hata', '<p>Geçersiz istek.</p>')
    code = await run_in_threadpool(save_review, day, data)
    if code == 503:
        return page(
            request, code, 'Kontrol kaydedilemedi',
            '<p>Kaynağa veya karar günlüğüne erişilemedi. Daha sonra tekrar deneyin.</p>',
        )
    if code == 409:
        return page(
            request,
            code,
            'Bildirim değişti',
            '<p>Bildirim veya inceleme kanıtı sayfa açıldıktan sonra değişti; karar kaydedilmedi. '
            f'<a href="/day/{panel.e(day)}#r{panel.e(data["news_id"])}">Sayfayı yenileyip yeniden kontrol edin.</a></p>',
        )
    return send(request, 303, '', location=f'/day/{day}')


def save_review(day, data):
    nid = data['news_id']
    try:
        with review_lock(panel.LOG_PATH):
            if chat.in_collection_window(datetime.now()):
                return 503
            item = next((i for i in panel.load_day(day) or () if str(i['news_id']) == nid), None)
            if item is None or not needs_review(item):
                return 409
            documents = panel.disclosure_texts([nid])
            document = documents.get(nid)
            if not isinstance(document, str) or not document.strip():
                return 503
            source = panel.sources_for_items([item], documents=documents).get(nid)
            _, token = panel.review_context(item, day, document=document, source=source)
            if token != data['token']:
                return 409
            panel.record_review(
                nid, day, data['decision'], data.get('note'), reasons=review_reasons(item), extraction=item, token=token,
            )
    except (OSError, ValueError):
        return 503
    return 303


@app.post('/takip')
async def follow(request: Request):
    data = await read_form(request, MAX_FORM)
    if data.get('action') not in ('add', 'remove'):
        return page(request, 400, 'Hata', '<p>Geçersiz istek.</p>')
    fn = watchlist.add if data['action'] == 'add' else watchlist.remove
    status = fn(watchlist.PATH, data.get('symbol', ''))
    return send(request, 303, '', location=panel.with_message(panel.safe_back(data.get('back')), status))


@app.post('/chat/clear')
def chat_clear(request: Request):
    chat.HISTORY.clear()
    return send(request, 303, '', location='/')


@app.post('/chat')
async def chat_ask(request: Request):
    data = await read_form(request, MAX_FORM)
    q = (data.get('q') or '').strip()
    if not q or len(q) > chat.MAX_QUESTION:
        return page(request, 400, 'Hata', '<p>Soru boş ya da çok uzun.</p>')
    rec = await run_in_threadpool(chat.ask, q)  # the model call takes seconds; keep other pages answering
    print(f'chat: intent={rec["intent"]} seconds={rec["seconds"]} error={rec["error"]}', flush=True)  # no text
    return send(request, 303, '', location='/#son')


def run_form(data):
    from kap_triage.assistant.agent import load_context

    try:
        ctx = None if chat.in_collection_window(datetime.now()) else load_context()  # no DB read in the window
        return form.run(data, ctx)
    except Exception as ex:  # DB missing or locked: show the type, keep the page alive
        rec = {
            'form': {k: data.get(k, '') for k in ('type', 'symbol', 'day', 'text')},
            'seconds': 0.0,
            'error': True,
            'at': datetime.now().strftime('%H:%M'),
            'answer': f'Veritabanı okunamadı ({type(ex).__name__}).',
        }
        form.LAST.clear()
        form.LAST.update(rec)
        return rec


@app.post('/form')
async def form_ask(request: Request):
    data = await read_form(request, MAX_FORM)
    rec = await run_in_threadpool(run_form, data)
    print(f'form: type={rec["form"]["type"]} seconds={rec["seconds"]} error={rec["error"]}', flush=True)  # no text
    kind = rec['form'].get('type')
    return send(request, 303, '', location=f'/form?type={kind}#son' if kind in form.TYPES else '/form')


@app.post('/kart')
async def kart_card(request: Request):
    data = await read_form(request, kart.MAX_BODY)
    text, link = data.get('text', ''), data.get('link', '')
    mode = (data.get('mode') or 'live').strip().lower()
    raw_sc = (data.get('scenario') or '').strip().upper()
    if not text.strip() or len(text) > kart.MAX_CHARS:
        return kart_page(
            request,
            200,
            text[: kart.MAX_CHARS],
            link,
            '<p class="review-callout">Metin boş ya da 30.000 karakterden uzun.</p>',
            scenario=raw_sc if raw_sc in chat.SCENARIO_BY_CODE else None,
        )
    if mode == 'scenario':
        matched = chat.match_scenario_text(text)
        if matched:
            journey = chat.render_journey(
                matched['journey'],
                caption='Hazır sentetik senaryo akışıdır; canlı model çıkarımı veya doğrulaması çalıştırılmadı.',
            )
            return kart_page(
                request,
                200,
                text,
                link,
                kart.render_scenario_card_html(matched),
                scenario=matched,
                journey=journey,
            )
        return kart_page(request, 200, text, link, kart.render_unmatched_notice(selected_code=raw_sc))
    card = await run_in_threadpool(kart.analyze, text)
    sentence = None
    if kart.RUN_ERROR not in (card.get('needs_review_reasons') or []):
        sentence = kart.source_sentence(text, card.get('amount'))[0]
    journey = chat.render_journey(
        kart.live_journey_steps(card, sentence),
        caption='Yerel çıkarım ve doğrulama sonuçlarına dayalı bildirim yolculuğudur.',
    )
    return kart_page(
        request,
        200,
        text,
        link,
        kart.render_card_html(card, text, kart.safe_link(link)),
        journey=journey,
    )


# --- JSON API -----------------------------------------------------------------


@app.get('/api/v1/days')
def api_days(request: Request):
    return as_json(request, 200, {'days': panel.available_days()})


@app.get('/api/v1/day/{day}')
def api_day(request: Request, day: str):
    items = panel.load_day(day) if panel.valid_day(day) else None
    if items is None:
        return as_json(request, 404, {'error': 'no morning list', 'day': day})
    return as_json(request, 200, {'day': day, 'items': items})


def _desks_response(request: Request, day: str | None):
    items = panel.load_day(day) if day and panel.valid_day(day) else None
    if items is None:
        return as_json(request, 404, {'error': 'no morning list', 'day': day})
    return as_json(request, 200, desks.payload(day, items, panel.load_sectors(), panel.DESKS))


@app.get('/api/v1/desks/{day}')
def api_desks(request: Request, day: str):
    # docs/n8n_routing_rule.md: what n8n reads (no amounts, no disclosure text)
    if day == 'latest':
        all_days = panel.available_days()
        day = all_days[0] if all_days else None
    return _desks_response(request, day)


@app.get('/api/desks/{day}')
def api_desks_compat(request: Request, day: str):
    # Compatibility alias for explicit YYYY-MM-DD dates only; reject 'latest' to prevent stale resends.
    if day == 'latest':
        return as_json(request, 400, {'error': 'explicit day required', 'day': day})
    if not panel.valid_day(day):
        return as_json(request, 404, {'error': 'no morning list', 'day': day})
    return _desks_response(request, day)
