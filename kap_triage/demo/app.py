"""Isolated synthetic public demo ASGI application (kap_triage.demo.app:app).

Security and operational boundaries:
- Completely separate from kap_triage.web.app and kap_triage.web.system (never imported or mounted).
- Validates the versioned synthetic fixture (v1.json) at startup; invalid fixtures halt startup.
- Strict Host allowlist and exact Origin validation for POST requests before reading the body.
  KAP_DEMO_PUBLIC=1 requires explicit HTTPS configuration. HTTP POSTs are local-loopback only.
- Strict security headers (CSP, X-Frame-Options: DENY, X-Content-Type-Options: nosniff,
  Referrer-Policy: strict-origin) on every response including errors.
- __Host-kap_demo_theme cookie with Secure, HttpOnly, SameSite=Strict, Path=/, no Domain.
  Direct loopback HTTP (local mode only) uses kap_demo_theme_local without Secure, because browsers drop
  Secure and __Host- cookies on a non-HTTPS origin. Public mode never reads or sets that cookie.
- Cache-Control: no-store on theme and user-input-dependent responses.
- Strict input limits: raw query <= 2 KiB, streamed raw body <= 16 KiB, <= 16 form fields,
  kart text <= 1,200 decoded chars; rejects duplicate, unknown, and malformed inputs.
- Per-worker concurrency caps: max 16 concurrent content requests and max 8 concurrent POST requests,
  returning 503 when saturated and releasing slots on error or client disconnect.
- No application logging or persistence of user input, query strings, cookies, or request bodies.
  Run with Uvicorn access logging disabled and keep query strings out of any reverse proxy logs.
"""

import base64
import hashlib
import json
import os
import re
from html import escape
from pathlib import Path
from urllib.parse import parse_qsl

from fastapi import FastAPI, Request
from fastapi.responses import Response
from starlette.exceptions import HTTPException

from kap_triage.demo.fixture import DemoFixture, load_fixture
from kap_triage.demo import render
from kap_triage.web.demo_render import normalize_text

_CSS_HASH = base64.b64encode(hashlib.sha256(render.DEMO_CSS.encode('utf-8')).digest()).decode('ascii')
CSP = (
    f"default-src 'none'; style-src 'sha256-{_CSS_HASH}'; style-src-attr 'none'; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)
HTML_CT = 'text/html; charset=utf-8'
JSON_CT = 'application/json; charset=utf-8'
THEME_COOKIE = '__Host-kap_demo_theme'
LOCAL_THEME_COOKIE = 'kap_demo_theme_local'  # loopback HTTP only
VALID_THEMES = frozenset({'light', 'dark'})

MAX_QUERY_BYTES = 2 * 1024  # 2 KiB
MAX_BODY_BYTES = 16 * 1024  # 16 KiB
MAX_FORM_FIELDS = 16
MAX_KART_CHARS = 1200
MAX_TOPIC_CHARS = 80

MAX_CONCURRENT_CONTENT = 16
MAX_CONCURRENT_POST = 8

_DEFAULT_HOSTS = ('127.0.0.1', 'localhost', 'testserver')
_LOCAL_HTTP_HOSTS = frozenset({'127.0.0.1', 'localhost'})
_LOOPBACK_PEERS = frozenset({'127.0.0.1', '::1'})
_HOST_LABEL = r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
_HOST_RE = re.compile(rf'{_HOST_LABEL}(?:\.{_HOST_LABEL})*(?::[0-9]{{1,5}})?', re.ASCII)
_BAD_PCT_RE = re.compile(r'%(?![0-9A-Fa-f]{2})')
_DAY_RE = re.compile(r'^\d{4}-\d{2}-\d{2}\Z')
_SYM_RE = re.compile(r'^[A-Z0-9]{1,10}\Z')
_ID_RE = re.compile(r'^[A-Za-z0-9_-]{1,32}\Z')
_STATIC_REDIRECT_PATHS = frozenset({'/', '/genel', '/days', '/arastirma', '/kart', '/guvenilirlik', '/sistem'})

_ALLOWED_QUERY_KEYS = {
    '/': frozenset(),
    '/genel': frozenset({'gun', 'sirket', 'onem', 'kontrol', 'fiyat'}),
    '/days': frozenset({'gun', 'sirket', 'gorunum', 'sirala'}),
    '/arastirma': frozenset({'senaryo', 'sirket'}),
    '/kart': frozenset({'senaryo'}),
    '/guvenilirlik': frozenset(),
    '/sistem': frozenset(),
    '/healthz': frozenset(),
}


class _BadInput(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _has_forbidden_ctrl(value: str, *, allow_newlines: bool = False) -> bool:
    for ch in value:
        code = ord(ch)
        if code == 0 or code == 127:
            return True
        if code < 32:
            if allow_newlines and ch in ('\n', '\r', '\t'):
                continue
            return True
    return False


def _configured_values(env_key: str) -> frozenset[str]:
    return frozenset(part.strip().lower() for part in os.environ.get(env_key, '').split(',') if part.strip())


def _valid_host(host: str) -> bool:
    if len(host) > 255 or not _HOST_RE.fullmatch(host):
        return False
    _, _, port = host.partition(':')
    return not port or (not port.startswith('0') and int(port) <= 65535)


def _allowed_host(request: Request, hosts: frozenset[str], *, public_mode: bool) -> str | None:
    values = request.headers.getlist('host')
    if len(values) != 1 or not _valid_host(host := values[0].lower()):
        return None
    if host in hosts:
        return host
    # Local runs may use an arbitrary loopback port. Public authorities must match exactly.
    hostname, _, port = host.partition(':')
    if not public_mode and port and hostname in _LOCAL_HTTP_HOSTS and hostname in hosts:
        return host
    return None


def _post_origin_ok(
    request: Request,
    canonical_host: str,
    allowed_origins: frozenset[str],
    *,
    public_mode: bool,
) -> bool:
    """Validate a single HTTPS origin or require an exact origin on direct loopback HTTP."""
    origin_values = request.headers.getlist('origin')
    if len(origin_values) != 1:
        return False
    origin = origin_values[0]
    if origin.startswith('http://'):
        return (
            not public_mode
            and request.scope.get('scheme') == 'http'
            and canonical_host.partition(':')[0] in _LOCAL_HTTP_HOSTS
            and request.client is not None
            and request.client.host in _LOOPBACK_PEERS
            and origin == f'http://{canonical_host}'
        )
    # Compare the browser's HTTPS Origin to Host directly. TLS can terminate at the ingress.
    return origin == f'https://{canonical_host}' and (not allowed_origins or origin in allowed_origins)


def _safe_redirect_target(value: str | None, valid_days: set[str]) -> str:
    if not value or _has_forbidden_ctrl(value) or '\\' in value or '//' in value or '?' in value or '#' in value:
        return '/'
    if value in _STATIC_REDIRECT_PATHS:
        return value
    if value.startswith('/day/'):
        day = value[5:]
        if _DAY_RE.match(day) and day in valid_days:
            return value
    return '/'


def _security_headers(content_type: str, *, no_store: bool = False, location: str | None = None, cookie: str | None = None) -> dict:
    headers = {
        'Content-Type': content_type,
        'Content-Security-Policy': CSP,
        'X-Frame-Options': 'DENY',
        'X-Content-Type-Options': 'nosniff',
        # Preserve the Origin of native forms without disclosing a URL path or query in the Referer.
        'Referrer-Policy': 'strict-origin',
    }
    if no_store:
        headers['Cache-Control'] = 'no-store'
        headers['Pragma'] = 'no-cache'
    if location is not None:
        headers['Location'] = location
    if cookie is not None:
        headers['Set-Cookie'] = cookie
    return headers


def _read_theme(request: Request, cookie_name: str = THEME_COOKIE) -> tuple[str, bool]:
    raw = request.cookies.get(cookie_name)
    if raw in VALID_THEMES:
        return raw, True
    return 'light', raw is not None


def _validate_percent_encoding(text: str) -> None:
    if _BAD_PCT_RE.search(text):
        raise _BadInput(400, 'Bozuk yüzde kodlaması.')


def _parse_strict_query(raw_query: bytes, allowed_keys: frozenset[str]) -> dict[str, str]:
    if len(raw_query) > MAX_QUERY_BYTES:
        raise _BadInput(414, 'Sorgu dizisi 2 KiB sınırını aşıyor.')
    if not raw_query:
        return {}
    try:
        text = raw_query.decode('utf-8', errors='strict')
    except UnicodeDecodeError as exc:
        raise _BadInput(400, 'Geçersiz UTF-8 sorgu dizisi.') from exc
    if _has_forbidden_ctrl(text):
        raise _BadInput(400, 'Sorgu dizisinde geçersiz kontrol karakteri var.')
    _validate_percent_encoding(text)
    try:
        pairs = parse_qsl(text, keep_blank_values=True, strict_parsing=True, encoding='utf-8', errors='strict')
    except UnicodeDecodeError as exc:
        raise _BadInput(400, 'Geçersiz UTF-8 sorgu dizisi.') from exc
    except ValueError as exc:
        raise _BadInput(400, 'Bozuk sorgu dizisi.') from exc
    out: dict[str, str] = {}
    for key, val in pairs:
        if key not in allowed_keys:
            raise _BadInput(400, 'Bilinmeyen sorgu parametresi.')
        if key in out:
            raise _BadInput(400, 'Yinelenen sorgu parametresi.')
        if _has_forbidden_ctrl(val):
            raise _BadInput(400, 'Sorgu değerinde geçersiz karakter var.')
        out[key] = val
    return out


async def _read_strict_form(request: Request, allowed_keys: frozenset[str]) -> dict[str, str]:
    encodings = [v.strip().lower() for v in request.headers.getlist('content-encoding') if v.strip()]
    if encodings and any(enc != 'identity' for enc in encodings):
        raise _BadInput(415, 'Desteklenmeyen Content-Encoding.')
    content_types = request.headers.getlist('content-type')
    if len(content_types) > 1:
        raise _BadInput(400, 'Yinelenen Content-Type başlığı.')
    ctype = content_types[0].split(';', 1)[0].strip().lower() if content_types else ''
    if ctype != 'application/x-www-form-urlencoded':
        raise _BadInput(415, 'Yalnızca application/x-www-form-urlencoded desteklenir.')
    lengths = request.headers.getlist('content-length')
    if len(lengths) > 1:
        raise _BadInput(400, 'Yinelenen Content-Length başlığı.')
    if lengths:
        cl = lengths[0]
        if not (cl.isascii() and cl.isdigit()):
            raise _BadInput(400, 'Geçersiz Content-Length başlığı.')
        digits = cl.lstrip('0') or '0'
        if len(digits) > len(str(MAX_BODY_BYTES)) or int(digits) > MAX_BODY_BYTES:
            raise _BadInput(413, 'İstek gövdesi 16 KiB sınırını aşıyor.')
    chunks = bytearray()
    async for chunk in request.stream():
        if len(chunks) + len(chunk) > MAX_BODY_BYTES:
            raise _BadInput(413, 'İstek gövdesi 16 KiB sınırını aşıyor.')
        chunks.extend(chunk)
    if not chunks:
        return {}
    try:
        text = bytes(chunks).decode('utf-8', errors='strict')
    except UnicodeDecodeError as exc:
        raise _BadInput(400, 'Geçersiz UTF-8 istek gövdesi.') from exc
    _validate_percent_encoding(text)
    try:
        pairs = parse_qsl(text, keep_blank_values=True, strict_parsing=True, encoding='utf-8', errors='strict')
    except UnicodeDecodeError as exc:
        raise _BadInput(400, 'Geçersiz UTF-8 istek gövdesi.') from exc
    except ValueError as exc:
        raise _BadInput(400, 'Bozuk form gövdesi.') from exc
    if len(pairs) > MAX_FORM_FIELDS:
        raise _BadInput(400, 'Form alan sayısı 16 sınırını aşıyor.')
    out: dict[str, str] = {}
    for key, val in pairs:
        if key not in allowed_keys:
            raise _BadInput(400, 'Bilinmeyen form alanı.')
        if key in out:
            raise _BadInput(400, 'Yinelenen form alanı.')
        if _has_forbidden_ctrl(val, allow_newlines=(key == 'text')):
            raise _BadInput(400, 'Form değerinde geçersiz kontrol karakteri var.')
        out[key] = val
    return out


def create_app(
    *,
    fixture_path: Path | str | None = None,
    allowed_hosts: frozenset[str] | None = None,
    allowed_origins: frozenset[str] | None = None,
    public_mode: bool | None = None,
    max_concurrent_content: int = MAX_CONCURRENT_CONTENT,
    max_concurrent_post: int = MAX_CONCURRENT_POST,
) -> FastAPI:
    """Create and validate the isolated synthetic public demo FastAPI app."""
    fixture: DemoFixture = load_fixture(fixture_path)
    hosts = allowed_hosts if allowed_hosts is not None else _configured_values('KAP_DEMO_ALLOWED_HOSTS')
    origins = allowed_origins if allowed_origins is not None else _configured_values('KAP_DEMO_ALLOWED_ORIGINS')
    if public_mode is None:
        mode = os.environ.get('KAP_DEMO_PUBLIC')
        if mode not in (None, '0', '1'):
            raise ValueError('KAP_DEMO_PUBLIC must be 0 or 1')
        public_mode = mode == '1' or (mode is None and bool(hosts - frozenset(_DEFAULT_HOSTS) or origins))
    if any(not _valid_host(host) for host in hosts):
        raise ValueError('Demo Host allowlist contains an invalid authority')
    if public_mode and (not hosts or not origins):
        raise ValueError('Public demo requires explicit Host and HTTPS Origin allowlists')
    if origins - {f'https://{host}' for host in hosts}:
        raise ValueError('Every configured demo Origin must be HTTPS and match an allowed Host')
    hosts = hosts or frozenset(_DEFAULT_HOSTS)
    valid_days = set(fixture.day_by_id.keys())
    valid_symbols = set(fixture.company_by_symbol.keys())

    # Per-worker in-memory concurrency counters (not shared user state).
    state = {'content': 0, 'post': 0}

    demo_app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
    demo_app.state.fixture = fixture

    def _html_response(
        request: Request,
        status_code: int,
        title: str,
        body_html: str,
        *,
        current_path: str = '/',
        no_store: bool = False,
        cookie: str | None = None,
    ) -> Response:
        theme, has_cookie = _read_theme(request, _theme_cookie_name(request))
        must_no_store = no_store or has_cookie or bool(request.scope.get('query_string')) or request.method == 'POST'
        doc = render.render_page(title, body_html, theme=theme, current_path=current_path)
        headers = _security_headers(HTML_CT, no_store=must_no_store, cookie=cookie)
        headers['Vary'] = 'Cookie'
        return Response(
            doc.encode('utf-8'),
            status_code=status_code,
            headers=headers,
        )

    def _theme_cookie_name(request: Request) -> str:
        """The Secure __Host- cookie, except on direct loopback HTTP in local mode (never in public mode)."""
        local_http = (
            not public_mode
            and request.scope.get('scheme') == 'http'
            and request.headers.get('host', '').partition(':')[0] in _LOCAL_HTTP_HOSTS
            and request.client is not None
            and request.client.host in _LOOPBACK_PEERS
        )
        return LOCAL_THEME_COOKIE if local_http else THEME_COOKIE

    def _error_response(request: Request, status_code: int, message: str) -> Response:
        body = f'<section class="panel-box flag-box"><h1>Hata ({status_code})</h1><p>{escape(message)}</p></section>'
        return _html_response(request, status_code, f'Hata {status_code}', body, current_path='/', no_store=True)

    @demo_app.middleware('http')
    async def security_and_limits(request: Request, call_next):
        canonical_host = _allowed_host(request, hosts, public_mode=public_mode)
        if canonical_host is None:
            return _error_response(request, 403, 'İzin verilmeyen Host başlığı.')

        raw_query = request.scope.get('query_string', b'')
        if len(raw_query) > MAX_QUERY_BYTES:
            return _error_response(request, 414, 'Sorgu dizisi 2 KiB sınırını aşıyor.')

        is_post = request.method == 'POST'
        if is_post and not _post_origin_ok(request, canonical_host, origins, public_mode=public_mode):
            return _error_response(request, 403, 'POST için izinli bir Origin gerekir. HTTP yalnızca yerel kullanım içindir.')

        is_health = request.scope['path'] == '/healthz' and request.method == 'GET'
        acquired_content = False
        acquired_post = False
        try:
            if not is_health:
                if state['content'] >= max_concurrent_content:
                    return _error_response(request, 503, 'Sunucu şu anda yoğun; lütfen tekrar deneyin.')
                if is_post and state['post'] >= max_concurrent_post:
                    return _error_response(request, 503, 'POST kapasitesi dolu; lütfen tekrar deneyin.')
                state['content'] += 1
                acquired_content = True
                if is_post:
                    state['post'] += 1
                    acquired_post = True
            return await call_next(request)
        except _BadInput as exc:
            return _error_response(request, exc.status_code, exc.message)
        except Exception:
            return _error_response(request, 500, 'Beklenmeyen sunucu hatası.')
        finally:
            if acquired_post:
                state['post'] = max(0, state['post'] - 1)
            if acquired_content:
                state['content'] = max(0, state['content'] - 1)

    @demo_app.exception_handler(_BadInput)
    async def handle_bad_input(request: Request, exc: _BadInput):
        return _error_response(request, exc.status_code, exc.message)

    @demo_app.exception_handler(HTTPException)
    async def handle_http_exc(request: Request, exc: HTTPException):
        code = exc.status_code
        msg = 'Sayfa bulunamadı.' if code == 404 else ('Yöntem desteklenmiyor.' if code == 405 else 'İstek reddedildi.')
        return _error_response(request, code, msg)

    @demo_app.get('/healthz')
    async def healthz(request: Request):
        _parse_strict_query(request.scope.get('query_string', b''), _ALLOWED_QUERY_KEYS['/healthz'])
        payload = json.dumps({'status': 'ok'}).encode('utf-8')
        return Response(payload, status_code=200, headers=_security_headers(JSON_CT, no_store=True))

    @demo_app.get('/')
    async def home(request: Request):
        _parse_strict_query(request.scope.get('query_string', b''), _ALLOWED_QUERY_KEYS['/'])
        return _html_response(request, 200, 'Hakkında', render.render_home(fixture), current_path='/')

    @demo_app.get('/genel')
    async def overview(request: Request):
        q = _parse_strict_query(request.scope.get('query_string', b''), _ALLOWED_QUERY_KEYS['/genel'])
        selected_day = q.get('gun') or None
        if selected_day is not None:
            if not _DAY_RE.match(selected_day) or selected_day not in valid_days:
                raise _BadInput(400, 'Geçersiz gün filtresi.')
        symbol = q.get('sirket') or None
        if symbol is not None:
            symbol = symbol.strip().upper()
            if not _SYM_RE.match(symbol) or symbol not in valid_symbols:
                raise _BadInput(400, 'Geçersiz şirket filtresi.')
        onem = q.get('onem') or None
        if onem is not None and onem not in ('high', 'medium', 'low'):
            raise _BadInput(400, 'Geçersiz önem filtresi.')
        kontrol = q.get('kontrol') or None
        if kontrol is not None and kontrol not in ('flagged', 'clean'):
            raise _BadInput(400, 'Geçersiz kontrol filtresi.')
        fiyat = q.get('fiyat') or None
        if fiyat is not None:
            if not _ID_RE.match(fiyat) or fiyat not in fixture.disclosure_by_id:
                raise _BadInput(400, 'Geçersiz fiyat grafiği kimliği.')

        body = render.render_overview(
            fixture,
            selected_day=selected_day,
            symbol=symbol,
            onem=onem,
            kontrol=kontrol,
            fiyat=fiyat,
        )
        return _html_response(request, 200, 'Genel bakış', body, current_path='/genel')

    @demo_app.get('/days')
    async def days_list(request: Request):
        q = _parse_strict_query(request.scope.get('query_string', b''), _ALLOWED_QUERY_KEYS['/days'])
        selected_day = q.get('gun') or None
        if selected_day is not None and (not _DAY_RE.match(selected_day) or selected_day not in valid_days):
            raise _BadInput(400, 'Geçersiz gün filtresi.')
        symbol = q.get('sirket') or None
        if symbol is not None:
            symbol = symbol.strip().upper()
            if not _SYM_RE.match(symbol) or symbol not in valid_symbols:
                raise _BadInput(400, 'Geçersiz şirket filtresi.')
        view = q.get('gorunum') or None
        if view is not None and view not in render.ARCHIVE_VIEWS:
            raise _BadInput(400, 'Geçersiz görünüm filtresi.')
        sort = q.get('sirala') or None
        if sort is not None and sort not in render.ARCHIVE_SORTS:
            raise _BadInput(400, 'Geçersiz sıralama.')
        body = render.render_days(fixture, selected_day=selected_day, symbol=symbol, view=view, sort=sort)
        return _html_response(request, 200, 'Bildirimler', body, current_path='/days')

    @demo_app.get('/day/{day}')
    async def day_detail(request: Request, day: str):
        _parse_strict_query(request.scope.get('query_string', b''), frozenset())
        if not _DAY_RE.match(day) or day not in valid_days:
            return _error_response(request, 404, 'Bu gün için sentetik sabah listesi bulunamadı.')
        return _html_response(
            request,
            200,
            f'Sabah listesi · {day}',
            render.render_day_detail(fixture, day),
            current_path='/days',
        )

    def _research_response(request: Request, params: dict[str, str]) -> Response:
        senaryo = params.get('senaryo') or None
        if senaryo is not None:
            senaryo = senaryo.strip().upper()
            if senaryo not in fixture.scenario_by_code:
                raise _BadInput(400, 'Geçersiz hazır senaryo kodu.')
        symbol = params.get('sirket') or None
        if symbol is not None:
            symbol = symbol.strip().upper()
            if not _SYM_RE.match(symbol) or symbol not in valid_symbols:
                raise _BadInput(400, 'Geçersiz şirket filtresi.')
        konu = params.get('konu', '').strip()
        if len(konu) > MAX_TOPIC_CHARS:
            raise _BadInput(400, 'Konu filtresi en fazla 80 karakter olabilir.')
        body = render.render_research(fixture, scenario_code=senaryo, symbol=symbol, topic=konu)
        return _html_response(request, 200, 'Şirket araştırması', body, current_path='/arastirma')

    @demo_app.get('/arastirma')
    async def research_page(request: Request):
        params = _parse_strict_query(request.scope.get('query_string', b''), _ALLOWED_QUERY_KEYS['/arastirma'])
        return _research_response(request, params)

    @demo_app.post('/arastirma')
    async def research_post(request: Request):
        _parse_strict_query(request.scope.get('query_string', b''), frozenset())
        form = await _read_strict_form(request, frozenset({'senaryo', 'sirket', 'konu'}))
        return _research_response(request, form)

    @demo_app.get('/kart')
    async def kart_get(request: Request):
        q = _parse_strict_query(request.scope.get('query_string', b''), _ALLOWED_QUERY_KEYS['/kart'])
        senaryo = q.get('senaryo') or None
        matched = None
        text = ''
        if senaryo is not None:
            senaryo = senaryo.strip().upper()
            if senaryo not in fixture.scenario_by_code:
                raise _BadInput(400, 'Geçersiz hazır senaryo kodu.')
            matched = fixture.scenario_by_code[senaryo]
            text = matched['text']
        body = render.render_kart(fixture, text=text, matched=matched)
        return _html_response(request, 200, 'Metin analizi', body, current_path='/kart')

    @demo_app.post('/kart')
    async def kart_post(request: Request):
        _parse_strict_query(request.scope.get('query_string', b''), frozenset())
        form = await _read_strict_form(request, frozenset({'text'}))
        if 'text' not in form:
            raise _BadInput(400, 'Metin alanı gereklidir.')
        text = form['text']
        if len(text) > MAX_KART_CHARS:
            raise _BadInput(400, 'Bildirim metni en fazla 1.200 karakter olabilir.')
        norm = normalize_text(text)
        if not norm:
            raise _BadInput(400, 'Bildirim metni boş olamaz.')
        matched = fixture.scenario_by_norm_text.get(norm)
        body = render.render_kart(fixture, text=text, matched=matched, not_found=(matched is None))
        return _html_response(request, 200, 'Metin analizi', body, current_path='/kart', no_store=True)

    @demo_app.post('/tema')
    async def theme_post(request: Request):
        _parse_strict_query(request.scope.get('query_string', b''), frozenset())
        form = await _read_strict_form(request, frozenset({'theme', 'next'}))
        chosen = form.get('theme')
        if chosen not in VALID_THEMES:
            raise _BadInput(400, 'Tema yalnızca light veya dark olabilir.')
        location = _safe_redirect_target(form.get('next'), valid_days)
        if _theme_cookie_name(request) == LOCAL_THEME_COOKIE:
            cookie = f'{LOCAL_THEME_COOKIE}={chosen}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict'
        else:
            cookie = f'{THEME_COOKIE}={chosen}; Path=/; Max-Age=31536000; Secure; HttpOnly; SameSite=Strict'
        return Response(
            b'',
            status_code=303,
            headers=_security_headers(HTML_CT, no_store=True, location=location, cookie=cookie),
        )

    @demo_app.get('/guvenilirlik')
    async def reliability_page(request: Request):
        _parse_strict_query(request.scope.get('query_string', b''), _ALLOWED_QUERY_KEYS['/guvenilirlik'])
        return _html_response(
            request,
            200,
            'Analizin arkasında',
            render.render_reliability_page(fixture),
            current_path='/guvenilirlik',
        )

    @demo_app.get('/sistem')
    async def system_page(request: Request):
        _parse_strict_query(request.scope.get('query_string', b''), _ALLOWED_QUERY_KEYS['/sistem'])
        return _html_response(
            request,
            200,
            'Sistem ve onay',
            render.render_system_summary(fixture),
            current_path='/sistem',
        )

    return demo_app


app = create_app()
