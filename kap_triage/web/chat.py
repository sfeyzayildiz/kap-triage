"""Chat page for the triage agent: one question box, answers from assistant/agent.py.

Served by panel.py (the start page "/"). The question goes to the same LangGraph agent as the
terminal command (route -> validate -> one tool); numbers and links still come from code.
No JavaScript: a plain form, the server renders the whole conversation (strict CSP in panel.py).
History lives only in this process's memory (cleared on restart, never written to disk).
Every text is HTML-escaped; only kap.org.tr links become clickable.

Usage:
  python -m kap_triage.web.panel --serve        # http://127.0.0.1:8765
"""

import html
import math
import re
import threading
import time
from datetime import datetime

from kap_triage.analysis.review import CHECK_LABELS, REVIEW_TR

MAX_QUESTION = 500
MAX_HISTORY = 50
URL_RE = re.compile(r'https?://[^\s|<>"]+')
KAP_RE = re.compile(r'^https://(www\.)?kap\.org\.tr/')
SAMPLE_KAP_RE = re.compile(r'^https://(www\.)?kap\.org\.tr/tr/Bildirim/ornek-')
EXAMPLES = [
    'Bugün neye bakmalıyım?',
    '17 Eylül 2026 bildirimleri',
    'Aselsan son bir yılda hangi işleri aldı?',
    "Fonet'in Aydın sözleşmesinin süresi kaç ay?",
    "KONTR 28 Ekim'de neden yükseldi?",
    "Şa-Ra Enerji'ye bir bak",
    "Irak'taki projelerle ilgili bildirimler",
]
HINT = (
    'Şirket adı ya da hisse kodu, bir tarih ve sorduğunuz ayrıntıyı (süre, tutar, karşı taraf, ülke) yazabilirsiniz. '
    'Ayrıntı sorularında cevap, bildirimden çıkarılan alanlarla bir kart olarak gelir.'
)
HISTORY = []
INTENT_TR = {
    'morning': 'günün listesi',
    'company': 'son 12 ay',
    'brief': 'şirket özeti',
    'why_moved': 'fiyat hareketi',
    'search': 'konu araması',
    'detail': 'bildirim kartı',
    'unknown': 'yardım',
}
LOCK = threading.Lock()  # one question at a time: Ollama runs one model call at once anyway

e = lambda x: html.escape('' if x is None else str(x))

CSS = """.chat-intro{margin-bottom:24px}.chat-intro p{max-width:65ch}
.msg{border-radius:8px;padding:12px 16px;margin:12px 0;max-width:85%}
.q{background:var(--q);margin-left:auto}.a{background:var(--surface);border:1px solid var(--line)}
.ah{font-weight:600;margin-bottom:4px}.a div{margin:2px 0}.err{border-left:4px solid var(--red)}
.ask textarea{display:block;width:100%;padding:12px;margin-bottom:8px;resize:vertical}
.ex{display:inline-block;margin:4px 6px 4px 0}.ex button{padding:6px 12px;background:var(--surface);
color:var(--accent);border:1px solid var(--line);text-align:left}.ex button:hover{border-color:var(--accent)}
@media (max-width:640px){.msg{max-width:100%}.msg.q{max-width:90%}}"""


def linkify(line):
    """Escape a line; KAP links become "KAP bildirimi" links, other URLs stay plain text."""
    out, pos = [], 0
    for m in URL_RE.finditer(line):
        url = m.group(0).rstrip('.,;:)')
        out.append(e(line[pos : m.start()]))
        if SAMPLE_KAP_RE.match(url):
            out.append('<span class="badge">Örnek kaynak</span>')
        elif KAP_RE.match(url):
            out.append(f'<a href="{e(url)}" target="_blank" rel="noopener noreferrer">KAP bildirimi</a>')
        else:
            out.append(e(url))
        pos = m.start() + len(url)
    out.append(e(line[pos:]))
    return ''.join(out)


def render_answer(text):
    lines = []
    for raw in (text or '').splitlines():
        s = raw.rstrip()
        if not s:
            continue
        if s.startswith('# ') or s.startswith('## '):  # brief sections ("## 1. Son bildirim") are headings too
            lines.append(f'<div class="ah">{linkify(s.lstrip("#").strip())}</div>')
        else:
            lines.append(f'<div>{linkify(s)}</div>')
    return ''.join(lines)


def answer_explanations(answer):
    """Attach only analyst decisions for the matching saved morning-list record."""
    profiles = answer.get('explanations') or []
    if not any(p.get('saved_flagged') for p in profiles):
        return profiles
    from kap_triage.web.panel import load_reviews

    try:
        reviews = load_reviews()
    except (OSError, ValueError, KeyError, TypeError):
        return profiles
    attached = []
    for profile in profiles:
        review = reviews.get(profile.get('news_id'))
        day = (profile.get('published_at') or '')[:10]
        if profile.get('saved_flagged') and review and day and review.get('day') == day:
            profile = {**profile, 'review': review}
        attached.append(profile)
    return attached


def score_text(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return f'{value:.3f}'.replace('.', ',')


def render_explanations(profiles):
    parts = []
    for profile in profiles:
        label = ' · '.join(filter(None, (profile.get('symbol'), (profile.get('published_at') or '')[:10])))
        summary = 'Bu sonuca nasıl ulaştık?' + (f' · {label}' if label else '')
        parts.append(f'<details><summary>{e(summary)}</summary><dl>')

        cosine, rerank = score_text(profile.get('score')), score_text(profile.get('rerank_score'))
        search = []
        if cosine is not None or profile.get('search_rank') is not None or rerank is not None:
            search.append(f'Kosinüs benzerliği: {cosine}' if cosine is not None else 'Kosinüs benzerliği kaydedilmedi.')
            if profile.get('search_rank') is not None:
                search.append(f'İlk arama sırası: {profile["search_rank"]}')
            search.append(f'Yeniden sıralama puanı: {rerank}' if rerank is not None else 'Yeniden sıralama puanı yok.')
            if rerank is not None and profile.get('rerank_rank') is not None:
                search.append(f'Yeniden sıralama sonrası konum: {profile["rerank_rank"]}')
            search.append('Arama belge düzeyinde sıralandı; eşleşme cümlesi kaydedilmedi.')
        parts.append(f'<dt>Arama uygunluğu</dt><dd>{e(" · ".join(search) or "Arama puanı bulunmuyor.")}</dd>')

        importance = profile.get('importance') or {}
        points = importance.get('score')
        level = {'high': 'yüksek', 'medium': 'orta', 'low': 'düşük'}.get(importance.get('level'))
        imp = ' · '.join(filter(None, (str(points) if points is not None else None, level)))
        if imp and profile.get('importance_saved'):
            imp += ' (sabah listesi kaydı)'
        parts.append(f'<dt>Finansal önem puanı</dt><dd>{e(imp or "Puan kaydı bulunmuyor.")}</dd>')
        if profile.get('importance_reasons'):
            parts.append(f'<dt>Finansal önem gerekçeleri</dt><dd>{e(" · ".join(profile["importance_reasons"]))}</dd>')

        needs_review = profile.get('needs_review')
        status = (
            'Kontrol işareti var.'
            if needs_review is True
            else ('Kayıtlı uyarı yok.' if needs_review is False else 'Doğrulama kaydı bulunmuyor.')
        )
        origin = profile.get('verification_origin')
        if search and origin != 'Bildirim kartı':
            status += ' Arama sırasında kontroller yeniden çalıştırılmadı.'
        parts.append(f'<dt>Doğrulama durumu</dt><dd>{e(f"{origin} · " if origin else "")}{e(status)}</dd>')
        decision = {'confirm': 'Analist doğruladı', 'reject': 'Analist çıkarımı hatalı buldu'}.get(
            (profile.get('review') or {}).get('decision')
        )
        if decision:
            parts.append(f'<dt>Sabah listesi analist kararı</dt><dd>{e(decision)}</dd>')
        elif profile.get('saved_flagged'):
            parts.append('<dt>Sabah listesi analist kararı</dt><dd>Kayıtlı karar bulunamadı.</dd>')
        if profile.get('reasons'):
            reasons = [REVIEW_TR.get(code, f'Kayıtlı gerekçe kodu: {code}') for code in profile['reasons']]
            parts.append(f'<dt>Kontrol gerekçeleri</dt><dd>{e(" · ".join(reasons))}</dd>')
        for key, title in CHECK_LABELS.items():
            value = (profile.get('checks') or {}).get(key) or 'Gerçekleştirildiği doğrulanamadı.'
            parts.append(f'<dt>{e(title)}</dt><dd>{e(value)}</dd>')
        parts.append('</dl>')

        if profile.get('evidence'):
            parts.append(
                f'<p><b>Tutarla eşleşen kaynak cümlesi</b></p><blockquote>{e(profile["evidence"])}</blockquote>'
            )
        excerpt = profile.get('source_preview')
        parts.append(
            f'<p><b>Kaynak metninden alıntı</b></p><blockquote>{e(excerpt)}</blockquote>'
            if excerpt
            else '<p>Kaynak metni bu sonuç için gösterilemiyor.</p>'
        )
        url = profile.get('kap_url') or ''
        if SAMPLE_KAP_RE.match(url) and URL_RE.fullmatch(url):
            parts.append('<p><span class="badge">Örnek kaynak</span></p>')
        elif KAP_RE.match(url) and URL_RE.fullmatch(url):
            parts.append(f'<p><a href="{e(url)}" target="_blank" rel="noopener noreferrer">KAP bildirimi</a></p>')
        parts.append('</details>')
    return ''.join(parts)


WINDOW_GUARD = (
    True  # panel --sample sets False: sample/data is not the nightly DB, so the 23:40-23:50 window does not apply
)


def in_collection_window(now):
    """The one switch for every night-window check (panel GET routes and form context, form.run, chat.ask)."""
    return WINDOW_GUARD and now.hour == 23 and 40 <= now.minute <= 50


def default_runner(question):
    from kap_triage.assistant.agent import TOOLS, build_graph, llm_route, load_context

    ctx = load_context()  # one short read-only DB read per question, so a new night's data is seen
    return build_graph(llm_route, TOOLS, ctx).invoke({'question': question, 'explain': True})


def ask(question, runner=None, now=None, history=None):
    """Run one question and append the record to the history; never raises."""
    history = HISTORY if history is None else history
    now = now or datetime.now()
    rec = {'q': question, 'at': now.strftime('%H:%M'), 'intent': None, 'seconds': 0.0, 'error': False}
    if in_collection_window(now):
        rec.update(
            a="Gece toplama penceresi (23:40-23:50): veritabanına dokunulmuyor. 23:50'den sonra tekrar sorun.",
            error=True,
        )
    else:
        t0 = time.time()
        try:
            with LOCK:
                out = (runner or default_runner)(question)
            rec.update(a=out.get('answer') or '', intent=out.get('intent'))
            rec['explanations'] = answer_explanations(out)
        except Exception as ex:  # Ollama down, DB locked, ...: show the type, keep the page alive
            rec.update(
                a=f'Cevap üretilemedi ({type(ex).__name__}). Ollama açık mı? Terminalde "ollama list" ile kontrol edin.',
                error=True,
            )
        rec['seconds'] = round(time.time() - t0, 1)
    history.append(rec)
    del history[:-MAX_HISTORY]
    return rec


LINKS = (
    ('/genel', 'Finansal genel bakış'),
    ('/days', 'Sabah listeleri'),
    ('/themes', 'Haftalık temalar'),
    ('/', 'Araştırma asistanı'),
)
TOOLS = (
    ('/form', 'Rehberli sorgu'),
    ('/kart', 'Bildirim kartı'),
    ('/kontroller', 'Kontrol geçmişi'),
    ('/onay', 'E-posta onayı'),
    ('/guvenilirlik', 'Güvenilirlik'),
)
HEADER = (
    '<header class="top"><div class="topin"><div class="masthead">'
    '<a class="brand" href="/genel">KAP <span>Triage</span></a>'
    '<a class="theme" href="/tema" title="Açık, koyu ve sistem temaları arasında geçiş">Tema: Açık</a></div>'
    '<nav aria-label="Ana menü">'
    + ''.join(f'<a href="{u}">{t}</a>' for u, t in LINKS)
    + '<details class="tools"><summary>Diğer araçlar</summary><div class="tool-links">'
    + ''.join(f'<a href="{u}">{t}</a>' for u, t in TOOLS)
    + '</div></details>'
    '</nav></div></header>'
)
NAV = ''  # the navigation lives in HEADER (panel.page); kept so callers stay unchanged


def render_body(history):
    out = [
        NAV,
        '<section class="chat-intro"><h1>Araştırma asistanı</h1>',
        '<p>Şirketlerin yeni iş ilişkilerini, sözleşme tutarlarını ve ilgili KAP bildirimlerini sorgulayın.</p>',
        '<a class="action" href="/genel">Son bildirimleri inceleyin →</a></section>',
    ]
    for i, r in enumerate(history):
        anchor = ' id="son"' if i == len(history) - 1 else ''
        out.append(f'<div class="msg q"{anchor}>{e(r["q"])}</div>')
        meta = f'{e(r["at"])} · {r["seconds"]:.1f} sn'.replace('.', ',') + (
            f' · {e(INTENT_TR.get(r["intent"], r["intent"]))}' if r['intent'] else ''
        )
        out.append(
            f'<div class="msg a{" err" if r["error"] else ""}">{render_answer(r["a"])}'
            f'{render_explanations(r.get("explanations") or [])}'
            f'<div class="muted">{meta}</div></div>'
        )
    out.append(
        '<form class="ask" method="post" action="/chat">'
        f'<textarea name="q" rows="2" maxlength="{MAX_QUESTION}" required '
        'aria-label="Sorunuz" placeholder="Sorunuzu yazın, ör. Bugün neye bakmalıyım?"></textarea>'
        '<button>Sor</button> <span class="muted">Cevap birkaç saniye sürer; ilk arama modelleri yüklediği için daha uzun.</span>'
        '</form>'
    )
    out.append(f'<p class="muted">{e(HINT)}</p>')
    if not history:
        out.append('<p class="muted">Örnek sorular:</p>')
    out += [
        f'<form class="ex" method="post" action="/chat"><input type="hidden" name="q" value="{e(q)}">'
        f'<button>{e(q)}</button></form>'
        for q in EXAMPLES
    ]
    if history:
        out.append('<form class="ex" method="post" action="/chat/clear"><button>Sohbeti temizle</button></form>')
    out.append('<p class="muted">Kaynak: KAP bildirimleri ve Matriks verisi. Karar öncesi KAP metnini okuyun.</p>')
    return ''.join(out)
