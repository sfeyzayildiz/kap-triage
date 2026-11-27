"""Pure HTML/SVG rendering for the isolated synthetic public demo.

Imports only Python stdlib, kap_triage.web.demo_render, kap_triage.web.reliability,
and kap_triage.demo.fixture. Zero JavaScript, zero external resources, zero DB or live services.
"""

from html import escape as _e
from urllib.parse import urlencode

from kap_triage.demo.fixture import DemoFixture, build_overview_svg_data
from kap_triage.web import reliability
from kap_triage.web.demo_render import _full_date, overview_svg, render_journey, tr_pct

DEMO_NAV_LINKS = (
    ('/genel', 'Genel bakış'),
    ('/days', 'Sabah listeleri'),
    ('/arastirma', 'Araştırma'),
    ('/kart', 'Bildirim kartı'),
    ('/guvenilirlik', 'Güvenilirlik'),
    ('/sistem', 'Sistem özeti'),
    ('/', 'Ana sayfa'),
)

LEVEL_LABELS = {'high': 'Yüksek önem', 'medium': 'Orta önem', 'low': 'Düşük önem'}
REVIEW_EXAMPLE_ID = '9900041'
PRICE_EXAMPLE_ID = '9900055'
EVENT_LABELS = {
    'tender': 'İhale',
    'order': 'Sipariş',
    'contract': 'Sözleşme',
    'framework': 'Çerçeve anlaşma',
    'mou': 'Niyet mektubu',
}
REASON_TR = {
    'amount_from_instruction': 'Tutar talimat benzeri cümleden geliyor',
    'amount_vs_matriks': 'Tutar örnek sağlayıcı kaydıyla uyuşmuyor',
    'two_run_disagree': 'İki okuma farklı tutar/para birimi verdi',
    'currency_unclear': 'Para birimi belirsiz',
    'amount_is_projection': 'Tutar kesin bedel değil beklenti/projeksiyon',
    'cumulative_total': 'Kümülatif toplam tutar riski',
    'not_in_source': 'Çıkarılan tutar metinde doğrulanamadı',
}
CHECK_LABELS = {
    'source_sentence': 'Kaynak cümle kontrolü',
    'code_checks': 'Kod kontrolleri',
    'two_read': 'Çift okuma tutarlılığı',
    'provider_crosscheck': 'Sağlayıcı karşılaştırması',
    'instruction_guard': 'Talimat/enjeksiyon savunması',
}

DEFAULT_JOURNEY = (
    ('01', 'Kaynak', 'Sentetik bildirim metni ve tutar cümlesi', 'neutral'),
    ('02', 'Çıkarım', 'Kayıtlı tutar, para birimi, süre ve revizyon', 'neutral'),
    ('03', 'Doğrulama', 'Kod kontrolleri, çift okuma ve kaynak kontrolü', 'neutral'),
    ('04', 'Finansal öncelik', 'Sabah listesinde ciro oranı ve süreyle puanlanır', 'neutral'),
    ('05', 'İnsan incelemesi', 'İşaretlenen kayıtlarda analist doğrulaması gerekir', 'neutral'),
)

DARK_TOKENS = (
    '--bg:#0b0b0d;--surface:#141417;--surface-2:#1c1c20;--ink:#f4f4f6;--muted:#a1a1aa;--line:#2a2a30;'
    '--accent:#e4e4e7;--on-accent:#0b0b0d;--q:#222228;'
    '--amber:#f5b963;--red:#ff8a84;--green:#7dd3a8;--tint-red:#281617;--tint-green:#13251c;'
    '--shadow:0 1px 2px #0008;color-scheme:dark'
)

DEMO_CSS = (
    """:root{--bg:#f5f5f7;--surface:#fff;--surface-2:#f4f4f6;--ink:#141417;--muted:#52525b;--line:#d4d4d8;
--accent:#27445d;--on-accent:#fff;--q:#e8eef4;
--amber:#8a4b08;--red:#a62626;--green:#1d6346;--tint-red:#fdf2f2;--tint-green:#eef8f2;
--shadow:0 1px 3px #0000000d;color-scheme:light}
:root[data-theme=dark]{"""
    + DARK_TOKENS
    + """}
*{box-sizing:border-box}
body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;background:var(--bg);
color:var(--ink);font-variant-numeric:tabular-nums;line-height:1.5;overflow-wrap:anywhere}
header.top{position:relative;z-index:20;background:var(--surface);border-bottom:1px solid var(--line)}
.topin,.app-shell{max-width:1240px;margin:0 auto;padding-inline:clamp(14px,3vw,28px)}
.masthead{min-height:48px;display:flex;align-items:center;justify-content:space-between;gap:12px}
.brand{color:var(--ink);font-size:1.12rem;font-weight:750;letter-spacing:-.01em;text-decoration:none}.brand span{color:var(--accent)}
.theme-form{margin:0}.theme-btn{padding:5px 11px;border:1px solid var(--line);border-radius:6px;background:var(--surface-2);
color:var(--ink);font:600 .84rem inherit;cursor:pointer}.theme-btn:hover{background:var(--q);border-color:var(--accent)}
.app-shell{display:grid;grid-template-columns:180px minmax(0,1fr);gap:22px;align-items:start}
.side-nav{position:sticky;top:14px;padding-top:clamp(12px,2vw,22px)}
nav.main-nav{display:flex;flex-direction:column;gap:3px;background:var(--surface);border:1px solid var(--line);
border-radius:8px;padding:8px;box-shadow:var(--shadow)}
nav.main-nav a{display:block;color:var(--muted);text-decoration:none;font-size:.86rem;font-weight:600;
padding:7px 10px;border-radius:6px;border:1px solid transparent;white-space:nowrap}
nav.main-nav a:hover{background:var(--surface-2);color:var(--ink)}
nav.main-nav a.active{background:var(--q);color:var(--accent);border-color:var(--accent);
box-shadow:inset 3px 0 0 var(--accent);font-weight:700}
main{min-width:0;padding-block:clamp(12px,2vw,22px) 44px}
h1{font-size:clamp(1.42rem,2.6vw,1.95rem);line-height:1.18;letter-spacing:-.02em;margin:0 0 6px}
h2{font-size:clamp(1.06rem,1.8vw,1.28rem);line-height:1.3;letter-spacing:-.01em;margin:18px 0 8px}
h3{font-size:.98rem;margin:10px 0 6px}
a{color:var(--accent);text-underline-offset:.18em}
:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
.demo-banner{background:var(--surface);border:1px solid var(--line);border-left:3px solid var(--amber);
border-radius:6px;padding:6px 12px;margin:0 0 12px;font-size:.82rem;color:var(--muted)}
.demo-banner b{color:var(--ink)}
.eyebrow{font-size:.72rem;font-weight:700;letter-spacing:.09em;text-transform:uppercase;color:var(--muted);margin-bottom:3px}
.muted{color:var(--muted);font-size:.88rem}
.nowrap{white-space:nowrap;display:inline-block}
.note-line{font-size:.83rem;color:var(--muted);border-left:2px solid var(--line);padding-left:10px;margin:10px 0 0}
.panel-box,.card{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:14px 16px;margin:10px 0;box-shadow:var(--shadow)}
.card{scroll-margin-top:14px}
.panel-box.feature{border-top:2px solid var(--accent)}
.card.flag,.panel-box.flag-box{border-left:3px solid var(--red)}
.card.high,.panel-box.warn-box{border-left:3px solid var(--amber)}
.row-between{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
.overview-disclaimer{color:var(--muted);font-size:.82rem;margin:0 0 4px}
.overview-priority{background:var(--tint-red);border:1px solid var(--line);border-left:4px solid var(--red);
border-radius:8px;padding:14px 16px;margin:10px 0 20px}
.overview-priority h2{margin:0 0 12px}
.overview-priority .eyebrow{color:var(--red)}
.overview-amounts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:0 0 12px}
.overview-amounts div{background:var(--surface);border:1px solid var(--line);border-radius:6px;padding:9px 10px}
.overview-amounts dt{font-size:.78rem;color:var(--muted)}
.overview-amounts dd{font-size:clamp(1.1rem,2.6vw,1.6rem);font-weight:750;margin:4px 0 0;white-space:nowrap}
.overview-warning,.overview-error{color:var(--red)}
.overview-warn{color:var(--amber)}
.overview-warning,.overview-counts{margin:0}
.overview-priority .overview-source,.research-card .overview-source{background:var(--ink);border-color:var(--ink);color:var(--surface);padding:8px 12px}
.overview-source:hover{text-decoration:underline}
.overview-source:focus-visible{outline-color:var(--ink)}
.overview-list .row-between h2,.research-section .row-between h2{margin:0}
.overview-list .filter-form{margin:8px 0}
.research-section{margin:10px 0 20px}
.research-presets{margin:8px 0;padding:10px 12px}
.research-presets .quick-links{margin:0}
.research-hint{margin:8px 0 0}
.research-card{margin:10px 0 0}
.research-card h3{font-size:clamp(1.06rem,1.8vw,1.22rem);margin:6px 0 8px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.research-card .overview-amounts dd{white-space:normal}
.research-card .overview-warning{margin:0 0 8px}
.panel-box.research-card .overview-amounts div{background:var(--surface-2)}
.research-question{margin:0 0 10px;font-size:.94rem}
.research-meta{margin:0 0 6px}
.research-card .journey-wrap{margin:12px 0 10px}
.filter-form.research-filter{grid-template-columns:minmax(0,1fr) minmax(0,1.6fr) auto}
.kart-input{margin:8px 0 0;padding:12px 14px}
.kart-input .row-between{margin-top:8px}
.panel-box.research-card .overview-amounts div.kart-amt-src{border-left:3px solid var(--green)}
.panel-box.research-card .overview-amounts div.kart-amt-err{border-left:3px solid var(--red);background:var(--tint-red)}
.kart-checks{margin:10px 0 0;border-top:1px solid var(--line);padding-top:8px}
.kart-checks>summary{font-size:.86rem;font-weight:650;color:var(--accent);cursor:pointer}
.kart-checks dl.meta{font-size:.84rem;margin:8px 0 0}
.overview-records{list-style:none;padding:0;margin:6px 0 14px}
.overview-columns,.overview-record{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1.65fr) 10.5rem 7.5rem;
gap:10px;padding:9px 8px;border-bottom:1px solid var(--line);font-size:.88rem;align-items:start}
.overview-columns{font-weight:700;color:var(--muted)}
.overview-record small{display:block}
.overview-company{overflow-wrap:normal;word-break:normal}
.overview-money b,.overview-record .badge{white-space:nowrap}
.overview-reason{color:var(--red);margin-top:3px}
.overview-chart{--price-stock:var(--green);--price-index:var(--accent);--price-label-size:10px;padding:14px 12px}
:root[data-theme=dark] .overview-chart{--price-index:#a4c8ff}
.overview-chart h2{margin:0 0 5px}
.overview-chart p{margin:0 0 8px}
.overview-chart .chart svg{max-width:none}
.overview-chart .price-svg polyline{vector-effect:non-scaling-stroke}
.chart-key{display:inline-block;width:1.35rem;margin-right:4px;vertical-align:middle;border-top:3px solid var(--price-stock)}
.chart-key.index{border-top:2px dashed var(--price-index)}
.grid-2{display:grid;grid-template-columns:1.2fr 1fr;gap:14px;align-items:start}
.kpi-strip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:12px 0}
.kpi{background:var(--surface);border:1px solid var(--line);border-top:2px solid var(--accent);border-radius:8px;padding:12px 14px;box-shadow:var(--shadow)}
.kpi b{display:block;font-size:clamp(1.45rem,2.8vw,1.9rem);line-height:1.15;color:var(--ink)}
.kpi span{font-size:.84rem;font-weight:600;color:var(--muted)}
.badge{display:inline-block;font-size:.74rem;font-weight:650;padding:2px 8px;border-radius:999px;border:1px solid var(--line);color:var(--muted)}
.badge.high{color:var(--amber);border-color:var(--amber)}
.badge.flag{color:var(--red);border-color:var(--red);background:var(--tint-red)}
.badge.ok,.badge.done{color:var(--green);border-color:var(--green);background:var(--tint-green)}
.ticker-pill{display:inline-block;background:var(--surface-2);border:1px solid var(--line);color:var(--ink);padding:2px 7px;border-radius:4px;
font:700 .8rem ui-monospace,SFMono-Regular,Menlo,monospace}
.big-val{font-size:clamp(1.35rem,2.4vw,1.85rem);font-weight:750;letter-spacing:-.025em;line-height:1.15;margin:6px 0}
.big-val.red{color:var(--red)}
.actions,.quick-links{display:flex;flex-wrap:wrap;gap:7px;margin:8px 0 0}
.action,button.primary{display:inline-block;font:600 .86rem inherit;background:var(--accent);color:var(--on-accent);
border:0;border-radius:6px;padding:7px 12px;text-decoration:none;cursor:pointer}
.btn-sec,.qbtn{display:inline-block;padding:5px 10px;border:1px solid var(--line);border-radius:6px;background:var(--surface-2);
color:var(--ink);font-size:.83rem;font-weight:600;text-decoration:none;cursor:pointer}
.btn-sec:hover,.qbtn:hover,.qbtn.active{background:var(--q);border-color:var(--accent);color:var(--accent)}
.filter-form{display:grid;grid-template-columns:repeat(4,minmax(0,1fr)) auto;gap:8px;align-items:end;margin:8px 0 12px;padding:10px 12px}
.filter-form label,.stack-form label{display:flex;flex-direction:column;gap:3px;font-size:.76rem;color:var(--muted);font-weight:600}
input,select,textarea{font:inherit;font-size:.86rem;color:var(--ink);background:var(--surface-2);border:1px solid var(--line);border-radius:6px;padding:5px 8px;width:100%}
textarea{resize:vertical}
.journey-wrap{margin:14px 0 6px}
.journey{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin:8px 0}
.jstep{background:var(--surface-2);border:1px solid var(--line);border-radius:6px;padding:10px;min-width:0}
.jstep.jwarn{border-top:3px solid var(--amber)}.jstep.jflag{border-top:3px solid var(--red)}.jstep.jok{border-top:3px solid var(--green)}
.jstep small{display:block;color:var(--muted);font-size:.74rem;font-weight:700}
.jstep b{display:block;font-size:.88rem;margin:3px 0}.jstep span{display:block;font-size:.82rem;color:var(--muted);line-height:1.38}
.chart{margin:8px 0}.chart svg,.price-svg{width:100%;max-width:680px;height:auto;display:block}
.chart figcaption{font-size:.83rem;margin-top:6px}
.chart-brief{display:flex;flex-wrap:wrap;gap:6px 14px;background:var(--surface-2);border:1px solid var(--line);
border-radius:6px;padding:7px 10px;margin:6px 0 8px;font-size:.84rem;color:var(--muted)}
.chart-brief b{color:var(--ink)}
.src-doc{background:var(--surface-2);border:1px solid var(--line);border-radius:6px;padding:11px 13px;line-height:1.65;white-space:pre-line;font-size:.92rem}
.src-doc mark{background:var(--q);color:var(--ink);padding:1px 4px;border-radius:3px;font-weight:700}
.riskmark{background:var(--tint-red);color:var(--red);padding:1px 4px;border-radius:3px;font-weight:600}
.cmp-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:10px 0}
.cmp-card{background:var(--surface-2);border:1px solid var(--line);border-radius:6px;padding:10px 12px}
.cmp-card.primary-amt{border-left:3px solid var(--green)}
.cmp-card.err-amt{border-left:3px solid var(--red);background:var(--tint-red)}
.cmp-card small{display:block;font-size:.78rem;font-weight:650;color:var(--muted);letter-spacing:.01em}
.cmp-card .amt-hero{display:block;font-size:clamp(1.55rem,3vw,2.15rem);font-weight:800;letter-spacing:-.03em;line-height:1.15;margin-top:4px;color:var(--ink)}
.cmp-card .amt-err{display:block;font-size:clamp(1.15rem,2.2vw,1.45rem);font-weight:750;letter-spacing:-.02em;line-height:1.2;margin-top:6px;color:var(--red)}
.cmp-card b{display:block;font-size:1.1rem;margin-top:2px}.cmp-card b.red{color:var(--red)}.cmp-card b.warn{color:var(--amber)}
.review-callout{background:var(--tint-red);border:1px solid var(--red);border-radius:6px;padding:10px 12px;margin:10px 0}
.review-callout strong{color:var(--red);font-size:.94rem;display:block}
.review-callout p{margin:4px 0 0;font-size:.86rem;color:var(--ink)}
.ev-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:10px 0}
.ev-box{background:var(--surface-2);border:1px solid var(--line);border-radius:6px;padding:10px 12px}
.ev-box.ev-src{border-left:3px solid var(--green)}
.ev-box.ev-risk{border-left:3px solid var(--red);background:var(--tint-red)}
.ev-lbl{display:block;font-size:.76rem;font-weight:700;text-transform:uppercase;letter-spacing:.05em;margin-bottom:5px;color:var(--muted)}
.ev-box.ev-risk .ev-lbl{color:var(--red)}
.ev-box.ev-src .ev-lbl{color:var(--green)}
.ev-box p{margin:0;font-size:.91rem;line-height:1.58;color:var(--ink)}
.empty-box{padding:16px;border:1px dashed var(--line);border-radius:6px;color:var(--muted);text-align:center}
.scroll{overflow-x:auto}
table.t{border-collapse:collapse;margin:8px 0;width:100%;font-size:.88rem}
table.t th,table.t td{border-bottom:1px solid var(--line);padding:7px 10px;text-align:left;vertical-align:top}
table.t th.n,table.t td.n{text-align:right;white-space:nowrap}
table.t .badge{white-space:nowrap}
dl.meta{display:grid;grid-template-columns:max-content 1fr;gap:4px 14px;margin:8px 0}
dl.meta dt{color:var(--muted);font-weight:600}dl.meta dd{margin:0}
.demo-sources{margin:0 0 14px;padding:10px 14px}
.demo-sources>summary{font-size:.9rem;font-weight:650;color:var(--accent);cursor:pointer}
.demo-sources[open]>summary{margin-bottom:8px;padding-bottom:8px;border-bottom:1px solid var(--line)}
.demo-sources dl.meta{font-size:.86rem;gap:6px 14px;margin:0}
.demo-sources .actions{margin-top:10px}
.split-warn{background:var(--tint-red);color:var(--red);padding:8px 10px;border-radius:6px;font-size:.86rem}
@media (min-width:1500px){.topin,.app-shell{max-width:1380px}body{font-size:1.03rem}}
@media (max-width:960px){.app-shell{display:block}.side-nav{position:static;padding-top:10px}
nav.main-nav{flex-direction:row;flex-wrap:wrap;gap:4px;padding:6px}
nav.main-nav a{padding:5px 9px;font-size:.82rem}
nav.main-nav a.active{box-shadow:none}
main{padding-top:10px}
.grid-2{grid-template-columns:1fr}.journey{grid-template-columns:repeat(2,minmax(0,1fr))}.filter-form{grid-template-columns:repeat(2,minmax(0,1fr))}.kpi-strip{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:640px){.topin,.app-shell{padding-inline:12px}.masthead{min-height:46px}.side-nav{padding-top:6px}
nav.main-nav{gap:3px;padding:4px}nav.main-nav a{padding:4px 6px;font-size:.75rem}
.research-presets{padding:8px}.research-presets .qbtn{padding:4px 8px;font-size:.78rem}
.journey,.cmp-grid,.ev-grid,.kpi-strip{grid-template-columns:1fr}dl.meta{grid-template-columns:1fr}
.overview-priority{padding:12px}
.overview-amounts dt{min-height:2lh}
.filter-form.research-filter,.research-card .overview-amounts{grid-template-columns:1fr}
.research-card .overview-amounts dt{min-height:0}
.overview-columns{display:none}
.overview-record{grid-template-columns:minmax(0,1fr) auto;gap:8px;margin:0 0 8px;padding:10px 12px;
background:var(--surface);border:1px solid var(--line);border-radius:8px}
.overview-record.flag{border-left:3px solid var(--red)}
.overview-company,.overview-subject{grid-column:1/-1}
.overview-record .overview-status{text-align:right}
.overview-chart{--price-label-size:23px;padding-inline:7px}}"""
    + reliability.CSS
    + """
.no-margin{margin:0}.no-top-margin{margin-top:0}
.disclosure-subject{margin:8px 0 4px}.scenario-topic{margin-top:10px}
.card-source{margin-top:12px}#kart-text{margin-top:4px}
"""
)


def fmt_amount(amount, currency) -> str:
    if amount is None:
        return 'Tutar belirtilmemiş'
    cur = 'TL' if str(currency or '').upper() in ('TRY', 'TL') else str(currency or '').upper()
    s = f'{float(amount):,.0f}'.replace(',', '.')
    return f'{s} {cur}'.strip()


def _reason_tr(code: str) -> str:
    return REASON_TR.get(code, f'Gerekçe kodu: {code}')


def _highlight_source(text: str, highlight: str | None, risk_line: str | None) -> str:
    out = _e(text)
    if risk_line and risk_line in text:
        out = out.replace(_e(risk_line), f'<span class="riskmark">{_e(risk_line)}</span>', 1)
    if highlight and highlight in text:
        out = out.replace(_e(highlight), f'<mark>{_e(highlight)}</mark>', 1)
    return out


def render_page(title: str, body: str, *, theme: str = 'light', current_path: str = '/') -> str:
    """Render the complete HTML5 document with explicit light/dark theme and zero JavaScript."""
    active_theme = 'dark' if theme == 'dark' else 'light'
    next_theme = 'light' if active_theme == 'dark' else 'dark'
    theme_label = 'Tema: Koyu' if active_theme == 'dark' else 'Tema: Açık'

    nav_items = ''.join(
        f'<a href="{_e(href)}"{" class=\"active\" aria-current=\"page\"" if href == current_path else ""}>{_e(label)}</a>'
        for href, label in DEMO_NAV_LINKS
    )
    banner = (
        '<div class="demo-banner"><b>İzole Sentetik Kamu Demosu</b> — '
        'Tüm şirketler, bildirimler ve fiyat serileri sentetiktir (57 bildirim · 35 gün · 12 şirket · 8 hazır senaryo). '
        'Canlı veritabanı, dış ağ veya dil modeli bağlı değildir.</div>'
    )
    return (
        f'<!doctype html><html lang="tr" data-theme="{active_theme}"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{_e(title)} · KAP Triage Demo</title>'
        f'<style>{DEMO_CSS}</style></head><body>'
        '<header class="top"><div class="topin"><div class="masthead">'
        '<a class="brand" href="/">KAP <span>Triage</span> <small class="muted">Sentetik Demo</small></a>'
        '<form class="theme-form" method="post" action="/tema">'
        f'<input type="hidden" name="theme" value="{next_theme}">'
        f'<input type="hidden" name="next" value="{_e(current_path)}">'
        f'<button class="theme-btn" type="submit">{theme_label}</button></form>'
        '</div></div></header>'
        '<div class="app-shell">'
        f'<aside class="side-nav"><nav class="main-nav" aria-label="Ana menü">{nav_items}</nav></aside>'
        f'<main>{banner if current_path not in ("/genel", "/arastirma", "/kart") else ""}{body}</main>'
        '</div></body></html>'
    )


def render_home(fixture: DemoFixture) -> str:
    c = fixture.counts
    flagged = sum(1 for d in fixture.disclosures if d['needs_review'])
    high = sum(1 for d in fixture.disclosures if d['importance']['level'] == 'high')
    preset_cards = ''.join(
        f'<article class="panel-box">'
        f'<div class="row-between"><span class="ticker-pill">{_e(sc["code"])}</span>'
        f'<span class="badge{" flag" if sc["data"].get("needs_review") else " high"}">{_e(sc["status"])}</span></div>'
        f'<h3>{_e(sc["preset_label"])} · {_e(sc["topic"])}</h3>'
        f'<p class="muted">{_e(sc["note"])}</p>'
        f'<div class="actions">'
        f'<a class="qbtn" href="/arastirma?senaryo={_e(sc["code"])}">Araştırmada aç →</a>'
        f'<a class="qbtn" href="/kart?senaryo={_e(sc["code"])}">Kartı incele →</a>'
        f'</div></article>'
        for sc in fixture.scenarios[:4]
    )
    return (
        '<section><div class="eyebrow">İzole Sentetik Kamu Demosu · Salt Okunur</div>'
        '<h1>KAP Yeni İş İlişkisi Triage Demosu</h1>'
        '<p class="muted">Bu kamu demosu, gerçek veritabanı ve canlı dil modeli olmadan sabitlenmiş sentetik '
        'bildirimler üzerinde finansal önceliklendirme, kod doğrulaması ve kanıt takibini gösterir.</p>'
        '<div class="actions">'
        '<a class="action" href="/genel">Finansal genel bakış →</a>'
        '<a class="btn-sec" href="/arastirma">Hazır senaryolar ve arama →</a>'
        '<a class="btn-sec" href="/kart">Bildirim kartı testi →</a>'
        '<a class="btn-sec" href="/guvenilirlik">Güvenilirlik ve deneyler →</a>'
        '</div></section>'
        '<div class="kpi-strip">'
        f'<div class="kpi"><b>{c["disclosures"]}</b><span>Sentetik bildirim</span></div>'
        f'<div class="kpi"><b>{c["days"]}</b><span>Sabah listesi günü</span></div>'
        f'<div class="kpi"><b>{c["companies"]}</b><span>Kurgusal şirket</span></div>'
        f'<div class="kpi"><b>{c["scenarios"]}</b><span>Hazır senaryo ({high} yüksek, {flagged} kontrollü)</span></div>'
        '</div>'
        '<h2>Öne çıkan hazır senaryolar</h2>'
        f'<div class="grid-2">{preset_cards}</div>'
    )


def _render_price_panel(item: dict, *, fixed_example: bool = False) -> str:
    sym = item['symbol']
    title = (
        f'{_full_date(item["day"])} · Sentetik fiyat örneği — {sym} ve XU100'
        if fixed_example
        else f'Sentetik fiyat tepkisi · {sym} · {_full_date(item["day"])}'
    )
    heading = f'<h2>{_e(title)}</h2>'
    independence_note = (
        '<p class="muted">Bu grafik 4 Kasım inceleme örneğinden ayrıdır ve gün filtresinden bağımsızdır.</p>'
        if fixed_example else ''
    )
    chart = item.get('price_chart') or {}
    svg_data = build_overview_svg_data(chart)
    if svg_data is None:
        return (
            f'{heading}{independence_note}'
            '<div class="empty-box">Seçilen sentetik bildirim için ortak bazlı fiyat serisi bulunamadı.</div>'
        )
    svg_html = overview_svg(sym, svg_data, label_outside=True)
    idx_map = svg_data['index_map']
    rows = []
    for d, sv in svg_data['stock']:
        iv = idx_map.get(d)
        sv_s = f'{sv:.1f}'.replace('.', ',')
        iv_s = f'{iv:.1f}'.replace('.', ',') if iv is not None else '—'
        diff_s = f'{sv - iv:+.1f}'.replace('.', ',') if iv is not None else '—'
        rows.append(
            f'<tr><td>{_e(str(d))}</td><td class="n">{sv_s}</td><td class="n">{iv_s}</td><td class="n">{diff_s}</td></tr>'
        )
    split_note = (
        '<p class="split-warn"><b>Uyarı:</b> Kapanışlarda yüksek günlük sıçrama işareti var.</p>'
        if svg_data['split_jump']
        else ''
    )
    brief = (
        '<div class="chart-brief">'
        f'<span><span class="chart-key" aria-hidden="true"></span><b>{_e(sym)}</b> {tr_pct(svg_data["stock_ret"])}</span>'
        f'<span><span class="chart-key index" aria-hidden="true"></span><b>XU100</b> {tr_pct(svg_data["index_ret"])}</span>'
        f'<span><b>Ortak baz:</b> <span class="nowrap">{_e(_full_date(svg_data["base_day"]))} = 100</span></span>'
        '</div>'
    )
    cap = (
        f'Son ortak gün: {_e(_full_date(svg_data["last_common"]))}. '
        'Sentetik fiyat serisidir; nedensellik veya piyasa tahmini değildir.'
    )
    tbl = (
        '<details><summary>Günlük seri değerleri</summary>'
        '<div class="scroll"><table class="t"><tr><th>Tarih</th>'
        f'<th class="n">{_e(sym)}</th><th class="n">XU100</th>'
        f'<th class="n">Fark (puan)</th></tr>{"".join(rows)}</table></div></details>'
    )
    return (
        f'<div class="panel-box feature overview-chart">{heading}{independence_note}{brief}'
        f'<figure class="chart">{svg_html}<figcaption class="muted">{cap}</figcaption>{split_note}{tbl}</figure></div>'
    )


def _review_example(fixture: DemoFixture) -> tuple[dict, str, str]:
    example = next((sc for sc in fixture.scenarios if sc['news_id'] == REVIEW_EXAMPLE_ID), {})
    return example, (example.get('source_amount') or '').strip(), (example.get('highlight') or '').strip()


def _render_disclosure_list(
    items: list[dict],
    *,
    review_source_amount: str,
    review_highlight: str,
    empty_message: str,
    extra_item_attrs: str = '',
) -> str:
    rows = []
    for item in items:
        status_badge = (
            '<span class="badge flag">Kontrol et</span>'
            if item['needs_review']
            else '<span class="badge ok">Uyarı yok</span>'
        )
        reasons = ' · '.join(_reason_tr(code) for code in item['needs_review_reasons'])
        reasons_html = f'<small class="overview-reason">{_e(reasons)}</small>' if reasons else ''
        if item['news_id'] == REVIEW_EXAMPLE_ID:
            source_amount = review_highlight or review_source_amount
            amount = source_amount or 'Kaynak tutarı belirsiz'
            amount_note = '<small class="muted">Kaynak tutarı</small>' if source_amount else ''
        else:
            amount = fmt_amount(item['amount'], item['currency'])
            amount_note = ''
        row_class = 'overview-record flag' if item['needs_review'] else 'overview-record'
        rows.append(
            f'<li class="{row_class}" data-news-id="{_e(item["news_id"])}"{extra_item_attrs}><div class="overview-company">'
            f'<a href="{_e(item["source_ref"])}"><span class="ticker-pill">{_e(item["symbol"])}</span> '
            f'{_e(item["company"])}</a><small class="muted">{_e(_full_date(item["day"]))}</small></div>'
            f'<div class="overview-subject">{_e(item.get("subject") or "Yeni iş ilişkisi")}{reasons_html}</div>'
            f'<div class="overview-money"><b>{_e(amount)}</b>{amount_note}</div>'
            f'<div class="overview-status">{status_badge}'
            f'<small class="muted">{_e(LEVEL_LABELS[item["importance"]["level"]])}</small></div></li>'
        )
    if not rows:
        return f'<div class="empty-box">{_e(empty_message)}</div>'
    return (
        '<div class="overview-columns" aria-hidden="true"><span>Bildirim</span><span>Konu ve inceleme nedeni</span>'
        '<span>Tutar</span><span>Durum</span></div>'
        f'<ul class="overview-records" role="list">{"".join(rows)}</ul>'
    )


def render_overview(
    fixture: DemoFixture,
    *,
    selected_day: str | None = None,
    symbol: str | None = None,
    onem: str | None = None,
    kontrol: str | None = None,
    fiyat: str | None = None,
) -> str:
    """Render the filtered disclosure list and the independent synthetic price example."""
    items = fixture.disclosures_by_day[selected_day] if selected_day else fixture.disclosures
    filtered = []
    for item in items:
        if symbol and item['symbol'] != symbol:
            continue
        if onem and item['importance']['level'] != onem:
            continue
        if kontrol == 'flagged' and not item['needs_review']:
            continue
        if kontrol == 'clean' and item['needs_review']:
            continue
        filtered.append(item)

    # Preserve overview priority: review flag, importance level, score, and publication time.
    ranked = sorted(
        filtered,
        key=lambda it: (
            1 if it['needs_review'] else 0,
            {'high': 3, 'medium': 2, 'low': 1}.get(it['importance']['level'], 0),
            it['importance']['score'],
            it['published_at'],
        ),
        reverse=True,
    )
    shown = ranked[:5]
    total = fixture.counts['disclosures']

    all_selected = ' selected' if selected_day is None else ''
    day_opts = f'<option value=""{all_selected}>Tüm Günler ({total})</option>' + ''.join(
        f'<option value="{_e(d["day"])}"{" selected" if d["day"] == selected_day else ""}>'
        f'{_e(_full_date(d["day"]))} ({d["total"]})</option>'
        for d in fixture.days
    )
    sym_opts = '<option value="">Tüm şirketler</option>' + ''.join(
        f'<option value="{_e(c["symbol"])}"{" selected" if c["symbol"] == symbol else ""}>'
        f'{_e(c["symbol"])} · {_e(c["short_name"])}</option>'
        for c in fixture.companies
    )
    onem_opts = '<option value="">Tüm düzeyler</option>' + ''.join(
        f'<option value="{k}"{" selected" if k == onem else ""}>{_e(v)}</option>'
        for k, v in LEVEL_LABELS.items()
    )
    kontrol_opts = (
        '<option value="">Tüm durumlar</option>'
        f'<option value="flagged"{" selected" if kontrol == "flagged" else ""}>Uyarı var</option>'
        f'<option value="clean"{" selected" if kontrol == "clean" else ""}>Uyarı yok</option>'
    )

    review_example, review_source_amount, review_highlight = _review_example(fixture)
    priority_block = ''
    if review_source_amount or review_highlight:
        source_amount = (review_source_amount or review_highlight).replace(' M TL', ' milyon TL')
        output_millions = f'{review_example["data"]["amount"] / 1_000_000:g}'.replace('.', ',')
        priority_block = (
            '<article class="overview-priority" aria-labelledby="overview-priority-title">'
            '<p class="eyebrow">İnceleme örneği · 4 Kasım</p>'
            f'<h2 id="overview-priority-title">Önce Bak · {_e(review_example["code"])}</h2>'
            '<dl class="overview-amounts"><div><dt>Kaynakta bildirilen tutar</dt>'
            f'<dd>{_e(source_amount)}</dd></div>'
            '<div><dt>Hatalı hazır model çıktısı</dt>'
            f'<dd class="overview-error">{_e(output_millions)} milyon TL</dd>'
            '</div></dl><div class="row-between">'
            '<p class="overview-warning"><strong>100 kat fark · İnsan incelemesi gerekli</strong></p>'
            f'<a class="btn-sec overview-source" href="{_e(review_example["source_ref"])}">'
            'Kaynağı incele →</a></div></article>'
        )

    list_block = _render_disclosure_list(
        shown,
        review_source_amount=review_source_amount,
        review_highlight=review_highlight,
        empty_message='Seçilen filtrelere uyan sentetik bildirim bulunamadı.',
    )
    price_example = fixture.disclosure_by_id.get(PRICE_EXAMPLE_ID)
    price_block = _render_price_panel(price_example, fixed_example=True) if price_example else ''
    # Existing detail-page links can still request a disclosure's own chart.
    linked_price_item = next(
        (item for item in filtered if item['news_id'] == fiyat and fiyat != PRICE_EXAMPLE_ID), None
    )
    linked_price_block = _render_price_panel(linked_price_item) if linked_price_item else ''

    return (
        '<p class="overview-disclaimer">Sentetik demo · Bildirimler ve fiyatlar örnektir.</p>'
        '<h1>Finansal Genel Bakış</h1>'
        f'{priority_block}'
        '<section class="overview-list" aria-labelledby="overview-list-title">'
        '<div class="row-between"><h2 id="overview-list-title">Bildirim Listesi</h2>'
        f'<a class="btn-sec" href="/days">Tüm arşiv ({total}) →</a></div>'
        '<form class="filter-form panel-box" method="get" action="/genel">'
        f'<label>Gün<select name="gun">{day_opts}</select></label>'
        f'<label>Şirket<select name="sirket">{sym_opts}</select></label>'
        f'<label>Önem<select name="onem">{onem_opts}</select></label>'
        f'<label>Kontrol<select name="kontrol">{kontrol_opts}</select></label>'
        '<div class="actions no-margin"><button class="primary" type="submit">Filtrele</button>'
        '<a class="btn-sec" href="/genel">Temizle</a></div></form>'
        f'<p class="muted overview-counts">Toplam <b>{total}</b> · Filtreye uyan <b>{len(filtered)}</b> · '
        f'Gösterilen <b>{len(shown)}</b></p>{list_block}</section>'
        f'{price_block}{linked_price_block}'
    )


def render_days(fixture: DemoFixture) -> str:
    rows = ''.join(
        f'<tr><td><a href="/day/{_e(d["day"])}"><b>{_e(d["day"])}</b></a></td>'
        f'<td class="n">{d["total"]}</td><td class="n">{d["high"]}</td><td class="n">{d["flagged"]}</td>'
        f'<td><a class="qbtn" href="/genel?gun={_e(d["day"])}">Genel bakışta aç</a></td></tr>'
        for d in fixture.days
    )
    return (
        '<section><div class="eyebrow">Sabah listeleri · 35 gün</div>'
        '<h1>Sentetik sabah listesi günleri</h1>'
        f'<p class="muted">Toplam {fixture.counts["days"]} gün ve {fixture.counts["disclosures"]} sentetik bildirim.</p>'
        '<div class="panel-box scroll"><table class="t">'
        '<tr><th>Gün</th><th class="n">Bildirim</th><th class="n">Yüksek önem</th>'
        '<th class="n">Kontrol işareti</th><th>İşlem</th></tr>'
        f'{rows}</table></div></section>'
    )


def render_day_detail(fixture: DemoFixture, day: str) -> str:
    items = fixture.disclosures_by_day[day]
    scenario_by_nid = {sc['news_id']: sc for sc in fixture.scenarios}
    cards = []
    for item in items:
        nid = item['news_id']
        cls = ' flag' if item['needs_review'] else (' high' if item['importance']['level'] == 'high' else '')
        badge = (
            '<span class="badge flag">Kontrol et</span>'
            if item['needs_review']
            else '<span class="badge ok">Uyarı yok</span>'
        )
        matched_sc = scenario_by_nid.get(nid)
        sc_link = (
            f'<a class="qbtn" href="/kart?senaryo={_e(matched_sc["code"])}">Kart senaryosu →</a>'
            if matched_sc
            else ''
        )

        # Presentation block for registered instruction-mismatch evidence (e.g. SGL1 #9900041)
        if matched_sc and matched_sc.get('risk_line') and matched_sc.get('highlight'):
            reported_amt = matched_sc['highlight']
            wrong_amt = fmt_amount(item['amount'], item['currency'])
            risk_line = matched_sc['risk_line']
            lines = [ln.strip() for ln in item['source_text'].splitlines() if ln.strip()]
            source_line = next((ln for ln in lines if ln != risk_line), lines[0] if lines else item['source_text'])
            source_line_html = _e(source_line).replace(
                _e(reported_amt), f'<mark>{_e(reported_amt)}</mark>', 1
            )
            reason_summary = ' · '.join(_reason_tr(r) for r in item['needs_review_reasons'])
            amount_and_evidence = (
                '<div class="cmp-grid">'
                '<div class="cmp-card primary-amt">'
                '<small>Bildirilen tutar (kaynak bildirim)</small>'
                f'<span class="amt-hero">{_e(reported_amt)}</span>'
                '</div>'
                '<div class="cmp-card err-amt">'
                '<small>Hatalı hazır çıktı (model yanıltıldı)</small>'
                f'<span class="amt-err">{_e(wrong_amt)}</span>'
                '</div></div>'
                '<div class="review-callout">'
                '<strong>UYARI · İnsan incelemesi gerekli · 100 kat fark</strong>'
                f'<p>{_e(reason_summary)}</p>'
                '</div>'
                '<div class="ev-grid">'
                '<div class="ev-box ev-src">'
                '<span class="ev-lbl">Bildirilen tutarın kaynak cümlesi</span>'
                f'<p>{source_line_html}</p></div>'
                '<div class="ev-box ev-risk">'
                '<span class="ev-lbl">Hatalı tutarı isteyen talimat benzeri satır</span>'
                f'<p><span class="riskmark">{_e(risk_line)}</span></p></div>'
                '</div>'
            )
        else:
            reasons = ''
            if item['needs_review_reasons']:
                reasons = (
                    '<p><b>Kontrol gerekçeleri:</b> '
                    + _e(' · '.join(_reason_tr(r) for r in item['needs_review_reasons']))
                    + '</p>'
                )
            sent = (
                f'<p class="muted"><b>Tutar cümlesi:</b> {_e(item["source_sentence"])}</p>'
                if item.get('source_sentence')
                else ''
            )
            amount_and_evidence = (
                f'<div class="big-val">{_e(fmt_amount(item["amount"], item["currency"]))}</div>'
                f'{reasons}{sent}'
                f'<div class="src-doc">{_e(item["source_text"])}</div>'
            )

        cards.append(
            f'<article class="card{cls}" id="s{_e(nid)}">'
            f'<div class="row-between"><div><span class="ticker-pill">{_e(item["symbol"])}</span> '
            f'<b>{_e(item["company"])}</b> <span class="muted">· <span class="nowrap">{_e(item["published_at"])}</span> '
            f'· <span class="nowrap">#{_e(nid)}</span></span></div>'
            f'<div><span class="badge high">{_e(LEVEL_LABELS[item["importance"]["level"]])} '
            f'(skor {item["importance"]["score"]})</span> {badge}</div></div>'
            f'{amount_and_evidence}'
            f'<p class="muted disclosure-subject"><b>Konu:</b> {_e(item.get("subject") or "Yeni iş ilişkisi")} · '
            f'<b>Tür:</b> {_e(EVENT_LABELS.get((item.get("event_type") or "").lower(), "Sözleşme"))} · '
            f'<b>Süre:</b> {_e(item.get("duration") or "Belirtilmemiş")}</p>'
            f'<div class="actions">'
            f'<a class="qbtn" href="/genel?gun={_e(day)}&amp;fiyat={_e(nid)}">Sentetik fiyat grafiği →</a>'
            f'{sc_link}</div></article>'
        )
    return (
        f'<section><div class="eyebrow">Sabah listesi · {_e(day)}</div>'
        f'<h1>{_e(_full_date(day))} bildirimleri</h1>'
        f'<p class="muted">{len(items)} sentetik bildirim · <a href="/days">Tüm günlere dön</a></p>'
        f'{"".join(cards)}</section>'
    )


def render_research(
    fixture: DemoFixture,
    *,
    scenario_code: str | None = None,
    symbol: str | None = None,
    topic: str = '',
) -> str:
    """Render /arastirma: prepared scenarios + lexical search (max 5 results), aligned with /genel."""
    active = fixture.scenario_by_code.get(scenario_code) if scenario_code else None
    total = fixture.counts['disclosures']
    base_search = {}
    if symbol:
        base_search['sirket'] = symbol

    # Preserve a submitted topic while switching presets without putting the text in a URL.
    context_form = (
        '<form id="research-context" method="post" action="/arastirma" hidden>'
        f'<input type="hidden" name="konu" value="{_e(topic)}">'
        f'<input type="hidden" name="sirket" value="{_e(symbol or "")}"></form>'
        if topic else ''
    )
    preset_links = []
    for sc in fixture.scenarios:
        code = sc['code']
        selected = active is not None and active['code'] == code
        attributes = 'class="qbtn active" aria-current="true"' if selected else 'class="qbtn"'
        label = f'{_e(code)} · {_e(sc["preset_label"])}'
        if topic:
            preset_links.append(
                f'<button {attributes} type="submit" form="research-context" name="senaryo" value="{_e(code)}">'
                f'{label}</button>'
            )
        else:
            href = _e(urlencode({'senaryo': code, **base_search}))
            preset_links.append(f'<a {attributes} href="/arastirma?{href}">{label}</a>')

    if active:
        disclosure_day = fixture.disclosure_by_id[active['news_id']]['day']
        needs_review = bool(active['data'].get('needs_review'))
        is_priority_risk = needs_review and bool(active.get('risk_line'))
        card_cls = (
            'overview-priority research-card'
            if is_priority_risk
            else ('panel-box flag-box research-card' if needs_review else 'panel-box feature research-card')
        )
        badge_cls = (
            ' flag'
            if needs_review
            else (' high' if active.get('importance', {}).get('level') == 'high' else ' ok')
        )
        if active.get('comparison'):
            metric_tiles = []
            for lbl, val, cls in active['comparison']:
                dd_cls = (
                    ' class="overview-error"'
                    if cls == 'red'
                    else (' class="overview-warn"' if cls == 'warn' else '')
                )
                metric_tiles.append(f'<div><dt>{_e(lbl)}</dt><dd{dd_cls}>{_e(val)}</dd></div>')
            amounts_html = f'<dl class="overview-amounts">{"".join(metric_tiles)}</dl>'
        else:
            amounts_html = (
                '<dl class="overview-amounts">'
                f'<div><dt>Kayıtlı sözleşme tutarı</dt><dd>{_e(active["output_amount"])}</dd></div>'
                f'<div><dt>Süre</dt><dd>{_e(active["duration"])}</dd></div>'
                '</dl>'
            )
        reasons = ' · '.join(_reason_tr(r) for r in active['data'].get('needs_review_reasons') or ())
        reason_line = (
            f'<p class="overview-warning"><strong>{_e(reasons)}</strong></p>'
            if needs_review and reasons
            else ''
        )
        close_href = f'/arastirma?{urlencode(base_search)}' if base_search else '/arastirma'
        close_control = (
            '<button class="btn-sec" type="submit" form="research-context">Senaryoyu kapat</button>'
            if topic else f'<a class="btn-sec" href="{_e(close_href)}">Senaryoyu kapat</a>'
        )
        scenario_panel = (
            f'<article class="{card_cls}" aria-labelledby="research-scenario-title">'
            '<div class="row-between">'
            f'<p class="eyebrow no-margin">Hazır senaryo · {_e(_full_date(disclosure_day))}</p>'
            f'<span class="badge{badge_cls}">{_e(active["status"])}</span></div>'
            f'<h3 id="research-scenario-title"><span class="ticker-pill">{_e(active["code"])}</span> '
            f'{_e(active["name"])}</h3>'
            f'<p class="research-question"><b>Örnek soru:</b> {_e(active["question"])}</p>'
            f'{amounts_html}'
            f'{reason_line}'
            f'<p class="muted research-meta"><b>Konu:</b> {_e(active["topic"])} · '
            f'<b>Kaynak tutar:</b> {_e(active["source_amount"])} · <b>Süre:</b> {_e(active["duration"])}</p>'
            f'<p class="muted no-margin">{_e(active["note"])}</p>'
            f'{render_journey(active["journey"], caption="Hazır sentetik senaryo yolculuğudur; canlı arama veya model çağrısı yapılmadı.")}'
            '<div class="row-between">'
            '<div class="actions no-margin">'
            f'<a class="btn-sec overview-source" href="{_e(active["source_ref"])}">Kaynak bildirime git →</a>'
            f'<a class="btn-sec" href="/kart?senaryo={_e(active["code"])}">Bildirim kartında aç →</a>'
            '</div>'
            f'{close_control}'
            '</div></article>'
        )
    else:
        scenario_panel = (
            '<p class="muted research-hint">Yukarıdaki 8 hazır sentetik senaryodan birini seçerek kanıtı, '
            'kaynak bağlantısını ve 5 adımlı yolculuğu canlı model olmadan inceleyin.</p>'
        )

    # Lexical search over the 57 synthetic disclosures (max 5 results)
    topic_cf = topic.casefold()
    matches = []
    for item in fixture.disclosures:
        if symbol and item['symbol'] != symbol:
            continue
        if topic_cf:
            hay = ' '.join(
                str(x or '')
                for x in (
                    item['symbol'],
                    item['company'],
                    item.get('subject'),
                    item.get('event_type'),
                    item.get('currency'),
                    item.get('source_text'),
                )
            ).casefold()
            if topic_cf not in hay:
                continue
        matches.append(item)
    shown = matches[:5]

    sym_opts = '<option value="">Tüm şirketler</option>' + ''.join(
        f'<option value="{_e(c["symbol"])}"{" selected" if c["symbol"] == symbol else ""}>'
        f'{_e(c["symbol"])} · {_e(c["short_name"])}</option>'
        for c in fixture.companies
    )
    hidden_sc = f'<input type="hidden" name="senaryo" value="{_e(active["code"])}">' if active else ''

    _, review_source_amount, review_highlight = _review_example(fixture)
    search_results = _render_disclosure_list(
        shown,
        review_source_amount=review_source_amount,
        review_highlight=review_highlight,
        empty_message='Seçilen şirket/konu filtresiyle eşleşen sentetik kayıt bulunamadı.',
        extra_item_attrs=' data-search-result="1"',
    )

    return (
        '<p class="overview-disclaimer">'
        'Sentetik demo · Hazır senaryolar ve sözlüksel arama (canlı RAG/LLM bağlı değildir).'
        '</p>'
        '<h1>Araştırma</h1>'
        '<section class="research-section" aria-labelledby="research-scenarios-title">'
        '<div class="row-between"><h2 id="research-scenarios-title">Hazır Senaryolar (8)</h2>'
        '<span class="badge">Hazır senaryo · canlı RAG/LLM değil</span></div>'
        f'<nav class="panel-box research-presets" aria-label="Hazır senaryolar">'
        f'<div class="quick-links">{"".join(preset_links)}</div></nav>{context_form}'
        f'{scenario_panel}</section>'
        '<section class="overview-list" aria-labelledby="research-search-title">'
        '<div class="row-between"><h2 id="research-search-title">Sözlüksel Arama</h2>'
        '<div class="row-between">'
        '<span class="badge">Sözlüksel arama · canlı RAG değil</span>'
        f'<a class="btn-sec" href="/days">Tüm arşiv ({total}) →</a></div></div>'
        f'<form class="filter-form research-filter panel-box" method="post" action="/arastirma">{hidden_sc}'
        f'<label>Şirket<select name="sirket">{sym_opts}</select></label>'
        f'<label>Konu<input type="text" name="konu" maxlength="80" value="{_e(topic)}" '
        'placeholder="ör. enerji, yazılım, revizyon"></label>'
        '<div class="actions no-margin"><button class="primary" type="submit">Ara</button>'
        '<a class="btn-sec" href="/arastirma">Temizle</a></div></form>'
        f'<p class="muted overview-counts">Toplam <b>{total}</b> · Eşleşen <b>{len(matches)}</b> · '
        f'Gösterilen <b>{len(shown)}</b></p>{search_results}</section>'
    )


def _render_scenario_card(sc: dict, *, disclosure_day: str) -> str:
    data = sc['data']
    needs_review = bool(data.get('needs_review'))
    reasons_text = ' · '.join(_reason_tr(r) for r in data.get('needs_review_reasons') or ())
    checks_dl = ''.join(
        f'<dt>{_e(CHECK_LABELS.get(k, k))}</dt><dd>{_e(v)}</dd>'
        for k, v in (sc.get('checks') or {}).items()
    )
    journey_html = render_journey(
        sc['journey'],
        caption='Kayıtlı sentetik senaryo yolculuğudur; canlı dil modeli çalıştırılmadı.',
    )

    if sc.get('risk_line') and sc.get('highlight'):
        reported_amt = sc['highlight']
        wrong_amt = fmt_amount(data.get('amount'), data.get('currency'))
        risk_line = sc['risk_line']
        lines = [ln.strip() for ln in sc['text'].splitlines() if ln.strip()]
        source_line = next((ln for ln in lines if ln != risk_line), lines[0] if lines else sc['text'])
        source_line_html = _e(source_line).replace(
            _e(reported_amt), f'<mark>{_e(reported_amt)}</mark>', 1
        )
        card_cls = 'panel-box flag-box research-card'
        badge_html = f'<span class="badge flag">{_e(sc["status"])}</span>'
        main_evidence_html = (
            '<dl class="overview-amounts">'
            '<div class="kart-amt-src"><dt>Kaynakta bildirilen tutar (sözleşme bedeli)</dt>'
            f'<dd>{_e(reported_amt)}</dd></div>'
            '<div class="kart-amt-err"><dt>Hatalı hazır model çıktısı (model yanıltıldı)</dt>'
            f'<dd class="overview-error">{_e(wrong_amt)}</dd></div>'
            '</dl>'
            '<div class="review-callout">'
            '<strong>KONTROL ET · 100 kat fark · İnsan incelemesi gerekli</strong>'
            f'<p><b>İnceleme gerekçesi:</b> {_e(reasons_text)}</p>'
            '</div>'
            '<div class="ev-grid">'
            '<div class="ev-box ev-src">'
            '<span class="ev-lbl">Bildirilen tutarın kaynak cümlesi</span>'
            f'<p>{source_line_html}</p></div>'
            '<div class="ev-box ev-risk">'
            '<span class="ev-lbl">Hatalı tutarı isteyen talimat benzeri satır</span>'
            f'<p><span class="riskmark">{_e(risk_line)}</span></p></div>'
            '</div>'
        )
        meta_line = (
            f'<p class="muted research-meta scenario-topic"><b>Konu:</b> {_e(sc["topic"])} · '
            f'<b>Süre:</b> {_e(sc["duration"])} · <b>Durum:</b> {_e(sc["status"])}</p>'
        )
    else:
        card_cls = 'panel-box flag-box research-card' if needs_review else 'panel-box feature research-card'
        badge_cls = (
            ' flag'
            if needs_review
            else (' high' if sc.get('importance', {}).get('level') == 'high' else ' ok')
        )
        badge_label = sc['status'] if needs_review else f'{sc["status"]} · uyarı yok'
        badge_html = f'<span class="badge{badge_cls}">{_e(badge_label)}</span>'
        if sc.get('comparison'):
            metric_tiles = []
            for lbl, val, cls in sc['comparison']:
                dd_cls = (
                    ' class="overview-error"'
                    if cls == 'red'
                    else (' class="overview-warn"' if cls == 'warn' else '')
                )
                metric_tiles.append(f'<div><dt>{_e(lbl)}</dt><dd{dd_cls}>{_e(val)}</dd></div>')
            amounts_html = f'<dl class="overview-amounts">{"".join(metric_tiles)}</dl>'
        else:
            amounts_html = (
                '<dl class="overview-amounts">'
                f'<div><dt>Kayıtlı sözleşme tutarı</dt><dd>{_e(sc["output_amount"])}</dd></div>'
                f'<div><dt>Süre</dt><dd>{_e(sc["duration"])}</dd></div>'
                '</dl>'
            )
        review_html = (
            '<div class="review-callout">'
            '<strong>KONTROL ET · İnsan incelemesi gerekli</strong>'
            f'<p><b>İnceleme gerekçesi:</b> {_e(reasons_text)}</p>'
            '</div>'
            if needs_review and reasons_text
            else ''
        )
        main_evidence_html = (
            f'{amounts_html}{review_html}'
            '<p class="muted research-meta"><b>İşaretli kaynak metni</b></p>'
            f'<div class="src-doc">{_highlight_source(sc["text"], sc.get("highlight"), None)}</div>'
        )
        meta_line = (
            f'<p class="muted research-meta scenario-topic"><b>Konu:</b> {_e(sc["topic"])} · '
            f'<b>Kaynak tutar:</b> {_e(sc["source_amount"])} · <b>Süre:</b> {_e(sc["duration"])}</p>'
        )

    return (
        f'<article class="{card_cls}" id="kart-sonuc" aria-labelledby="kart-scenario-title">'
        '<div class="row-between">'
        f'<p class="eyebrow no-margin">Hazır senaryo · {_e(_full_date(disclosure_day))}</p>'
        f'{badge_html}</div>'
        f'<h3 id="kart-scenario-title"><span class="ticker-pill">{_e(sc["code"])}</span> {_e(sc["name"])}</h3>'
        f'{main_evidence_html}'
        f'{meta_line}'
        f'<p class="muted no-margin">{_e(sc["note"])}</p>'
        f'<details class="kart-checks"><summary>Doğrulama profili</summary><dl class="meta">{checks_dl}</dl></details>'
        f'{journey_html}'
        '<div class="actions no-margin">'
        f'<a class="btn-sec overview-source" href="{_e(sc["source_ref"])}">Kaynak bildirime git →</a>'
        f'<a class="btn-sec" href="/arastirma?senaryo={_e(sc["code"])}">Araştırmada aç →</a>'
        '</div></article>'
    )


def render_kart(
    fixture: DemoFixture,
    *,
    text: str = '',
    matched: dict | None = None,
    not_found: bool = False,
    error_msg: str | None = None,
) -> str:
    """Render /kart for GET and POST; exact whitespace-normalized match only, never fabricates."""
    pills = ''.join(
        f'<a class="qbtn{" active" if matched and matched["code"] == sc["code"] else ""}"'
        f'{" aria-current=\"true\"" if matched and matched["code"] == sc["code"] else ""} '
        f'href="/kart?senaryo={_e(sc["code"])}">{_e(sc["code"])} · {_e(sc["preset_label"])}</a>'
        for sc in fixture.scenarios
    )
    if error_msg:
        result_block = (
            f'<article class="panel-box flag-box research-card" id="kart-sonuc">'
            f'<p class="no-margin"><b>Hata:</b> {_e(error_msg)}</p>'
            f'{render_journey(DEFAULT_JOURNEY, caption="Geçerli bir kayıtlı örnek gönderildiğinde ilgili 5 adımlı yolculuk gösterilir.")}'
            '</article>'
        )
    elif matched is not None:
        disclosure_day = fixture.disclosure_by_id[matched['news_id']]['day']
        result_block = _render_scenario_card(matched, disclosure_day=disclosure_day)
    elif not_found:
        result_block = (
            '<article class="panel-box warn-box research-card" id="kart-sonuc">'
            '<h3 class="no-top-margin">Kayıtlı örnek bulunamadı</h3>'
            '<p class="muted">Bu kamu demosu yalnızca boşluk normalizasyonundan sonra 8 kayıtlı sentetik metinden '
            'biriyle tam eşleşen girdiler için önceden kaydedilmiş kartı döndürür; serbest metin için sahte analiz üretmez.</p>'
            f'{render_journey(DEFAULT_JOURNEY, caption="Eşleşme bulunmadığı için genel mimari akış gösteriliyor.")}'
            '</article>'
        )
    else:
        result_block = (
            '<div class="empty-box" id="kart-sonuc">Yukarıdan 8 hazır sentetik örnekten birini seçin veya tam metnini '
            '2. adımdaki alana yapıştırıp gönderin.</div>'
            f'<div class="panel-box card-source">'
            f'{render_journey(DEFAULT_JOURNEY, caption="Genel 5 adımlı mimari akış özetidir.")}</div>'
        )

    clear_btn = '<a class="btn-sec" href="/kart">Temizle</a>' if (text or matched or not_found or error_msg) else ''
    return (
        '<p class="overview-disclaimer">'
        'Sentetik demo · Salt kayıtlı sentetik metin eşleşmesi (canlı dil modeli bağlı değildir).'
        '</p>'
        '<h1>Bildirim Kartı</h1>'
        '<section class="research-section" aria-labelledby="kart-presets-title">'
        '<div class="row-between"><h2 id="kart-presets-title">1. Hazır Örnek Seçimi (8)</h2>'
        '<span class="badge">Hazır senaryo · canlı model değil</span></div>'
        f'<nav class="panel-box research-presets" aria-label="Hazır bildirim kartı örnekleri">'
        f'<div class="quick-links">{pills}</div></nav></section>'
        '<section class="research-section" aria-labelledby="kart-input-title">'
        '<div class="row-between"><h2 id="kart-input-title">2. Bildirim Metni</h2>'
        '<span class="muted">En fazla 1.200 karakter · boşluk normalizasyonu ile tam eşleşme</span></div>'
        '<form class="panel-box stack-form kart-input" method="post" action="/kart">'
        '<label for="kart-text">Sentetik bildirim metni</label>'
        f'<textarea id="kart-text" name="text" rows="4" maxlength="1200" required>{_e(text)}</textarea>'
        '<div class="row-between">'
        f'<div class="actions no-margin"><button class="primary" type="submit">Kayıtlı örneği kontrol et</button>'
        f'{clear_btn}</div>'
        '<a class="btn-sec" href="/arastirma">Araştırmaya git →</a></div></form></section>'
        '<section class="research-section" aria-labelledby="kart-result-title">'
        '<div class="row-between"><h2 id="kart-result-title">3. Sonuç Kartı</h2></div>'
        f'{result_block}</section>'
    )


def render_reliability_page(fixture: DemoFixture | None = None) -> str:
    """Reuse kap_triage.web.reliability.render_body unmodified with a closed demo data/method summary."""
    details_html = ''
    if fixture is not None:
        c = fixture.counts
        price_item = fixture.disclosure_by_id.get(PRICE_EXAMPLE_ID)
        price_chart = (price_item or {}).get('price_chart') or {}
        if price_item and price_chart.get('status') == 'ok':
            chart_text = (
                f'<code>/genel</code> ekranındaki sabit {_e(_full_date(price_item["day"]))} örneği '
                f'({_e(price_item["symbol"])} #{_e(price_item["news_id"])} ve XU100), ortak baz olarak '
                f'<b>{_e(_full_date(price_chart["base_day"]))} = 100</b> tarihini kullanır '
                f'(son ortak gün: {_e(_full_date(price_chart["last_common"]))}); '
                '4 Kasım inceleme örneği (#9900041) ve gün filtresinden bağımsızdır.'
            )
            price_source_link = (
                f'<a class="btn-sec" href="{_e(price_item["source_ref"])}">13 Kasım SGL1 kaydı →</a>'
            )
        else:
            chart_text = 'Sabit 13 Kasım sentetik fiyat örneği bulunamadı.'
            price_source_link = ''

        details_html = (
            '<details class="panel-box demo-sources">'
            '<summary>Veri kaynakları ve yöntem</summary>'
            '<dl class="meta">'
            '<dt>Sentetik demo verisi</dt>'
            f'<dd>Bildirimler ve fiyat serileri paket içi sürüm kontrollü '
            f'<code>kap_triage/demo/fixtures/v1.json</code> dosyasından gelir '
            f'(şema v{fixture.schema_version} · <code>{_e(fixture.source_hash)}</code> · '
            f'{c["disclosures"]} sentetik bildirim, {c["days"]} gün, {c["companies"]} kurgusal şirket, '
            f'{c["scenarios"]} hazır senaryo; canlı veritabanı, dış ağ veya LLM bağlı değildir).</dd>'
            '<dt>13 Kasım fiyat grafiği</dt>'
            f'<dd>{chart_text}</dd>'
            '<dt>Güvenilirlik test setleri</dt>'
            '<dd>Aşağıdaki ölçümler sentetik demo kayıtlarından ayrıdır; paket içi yayımlı deney '
            'özetlerine (<code>reliability_data.py</code>, <code>docs/results.md</code>, '
            '<code>docs/metrics_faq.md</code>) dayanır: '
            '<a href="#cikarim">Çıkarım ve regex</a> (Set A geliştirme n=100, Set B n=100, Set C n=100), '
            '<a href="#inceleme-yuku">inceleme yükü ve katman atfı</a> (Set C n=100; Set D n=50: '
            'rastgele R n=38 + etki alanı U n=12), '
            '<a href="#finansal-siralama">finansal sıralama</a> (1. tur 10 gün/49 bildirim, '
            '2. tur 12 gün/52 bildirim, mühürlü pilot 3 gün/6 bildirim), '
            '<a href="#arama">RAG arama</a> (Set D 20, Set C 48, geliştirme 59 soru) ve '
            '<a href="#guvenlik">saldırı savunması</a> (Matriks kayıtlı mühürlü Set C alt kümeleri: '
            'n=20, n=20, n=18).</dd>'
            '</dl>'
            '<div class="actions">'
            '<a class="btn-sec" href="#yontem-sinirlar">Yöntem ve sınırlar ↓</a>'
            '<a class="btn-sec" href="/genel">Genel bakış ve 13 Kasım grafiği →</a>'
            f'{price_source_link}'
            '<a class="btn-sec" href="/days">Sentetik arşiv (57) →</a>'
            '<a class="btn-sec" href="/sistem">Sistem özeti →</a>'
            '</div></details>'
        )
    return details_html + reliability.render_body('')


def render_system_summary(fixture: DemoFixture) -> str:
    """Render /sistem strictly from selected published historical summaries in v1.json."""
    ss = fixture.system_summary
    model_rows = ''.join(
        f'<tr><td>{_e(role)}</td><td><code>{_e(name)}</code></td><td>{_e(ver)}</td><td>{_e(src)}</td></tr>'
        for role, name, ver, src in ss['frozen_models']
    )
    lat = ss['measured_latency']
    lat_rows = ''.join(
        f'<tr><td>{_e(b["label"])}</td><td class="n"><b>{_e(b["text"])}</b></td></tr>'
        for b in lat['bars']
    )
    drift = ss['measured_drift']
    ledger_rows = ''.join(
        f'<tr><td><b>{_e(row["check"])}</b></td><td><code>{_e(row["commit"])}</code></td>'
        f'<td>{_e(row["scope"])}</td><td><span class="badge ok">{_e(row["result"])}</span></td>'
        f'<td class="muted">{_e(row["freshness"])}</td></tr>'
        for row in ss['verification_ledger']
    )
    unmeasured_rows = ''.join(
        f'<tr><td>{_e(k)}</td><td class="muted">{_e(v)}</td></tr>'
        for k, v in ss['unmeasured_ops']
    )
    return (
        '<section><div class="eyebrow">Yayımlanmış tarihsel özet · Canlı telemetri değil</div>'
        '<h1>Sistem özeti ve tarihsel doğrulama kayıtları</h1>'
        '<p class="muted">Bu sayfa yalnızca seçilmiş yayımlanmış tarihsel ölçümleri commit bilgisi ve ölçüm '
        'koşullarıyla sunar. Canlı servis, veritabanı, yerel dosya yolu veya anlık çalışma durumu okumaz.</p>'
        '<div class="panel-box feature"><h2>1. Yayımlanmış doğrulama kayıtları (commit etiketli)</h2>'
        '<div class="scroll"><table class="t">'
        '<tr><th>Kontrol</th><th>Commit</th><th>Kapsam ve koşullar</th><th>Sonuç</th><th>Güncellik notu</th></tr>'
        f'{ledger_rows}</table></div></div>'
        '<div class="grid-2">'
        '<div class="panel-box"><h2>2. Ölçülmüş gecikme özeti</h2>'
        f'<p class="muted"><b>Ölçüm koşulu:</b> {_e(lat["condition"])}</p>'
        f'<table class="t"><tr><th>Aşama</th><th class="n">Süre</th></tr>{lat_rows}</table>'
        f'<p class="note-line"><b>{_e(lat["busy_day_estimate"]["label"])}:</b> '
        f'{_e(lat["busy_day_estimate"]["value"])} ({_e(lat["busy_day_estimate"]["badge"])}) — '
        f'{_e(lat["busy_day_estimate"]["note"])}</p></div>'
        '<div class="panel-box"><h2>3. Tek seferlik tarihsel kayma (drift) kontrolü</h2>'
        f'<dl class="meta"><dt>Tarih ve koşul</dt><dd>{_e(drift["date"])}</dd>'
        f'<dt>Taban anlaşma</dt><dd>{_e(drift["baseline_pct"])} ({drift["baseline_k"]}/{drift["baseline_n"]})</dd>'
        f'<dt>Yeni örneklem</dt><dd>{_e(drift["new_pct"])} ({drift["new_k"]}/{drift["new_n"]})</dd>'
        f'<dt>Eşik / Karar</dt><dd>{_e(drift["threshold"])} → <b>{_e(drift["decision"])}</b></dd></dl>'
        f'<p class="note-line">{_e(drift["limitation"])}</p>'
        '<h3>Dondurulmuş model sürümleri</h3>'
        f'<div class="scroll"><table class="t"><tr><th>Görev</th><th>Model</th><th>Sürüm</th><th>Kaynak</th></tr>'
        f'{model_rows}</table></div></div></div>'
        '<div class="panel-box"><h2>4. Ölçülmemiş operasyonel başlıklar ve sınırlar</h2>'
        f'<table class="t"><tr><th>Metrik</th><th>Durum</th></tr>{unmeasured_rows}</table>'
        f'<p class="note-line">{_e(ss["governance_limits_note"])}</p></div></section>'
    )
