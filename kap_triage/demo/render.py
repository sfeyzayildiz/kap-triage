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
    ('/', 'Ana sayfa'),
    ('/genel', 'Genel bakış'),
    ('/days', 'Sabah listeleri'),
    ('/arastirma', 'Araştırma'),
    ('/kart', 'Bildirim kartı'),
    ('/guvenilirlik', 'Güvenilirlik'),
    ('/sistem', 'Sistem özeti'),
)

LEVEL_LABELS = {'high': 'Yüksek önem', 'medium': 'Orta önem', 'low': 'Düşük önem'}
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
    '--bg:#14171a;--surface:#1d2227;--ink:#f0f3f5;--muted:#b5bfc9;--line:#424c56;'
    '--accent:#adc7dc;--on-accent:#141b22;--q:#283845;'
    '--amber:#f0bc82;--red:#ffa7a3;--green:#91d2b4;--tint-red:#302527;--tint-green:#23312c;'
    '--shadow:0 2px 8px #0004;color-scheme:dark'
)

DEMO_CSS = (
    """:root{--bg:#f4f6f7;--surface:#fff;--ink:#191e23;--muted:#4e5a65;--line:#cdd5dc;
--accent:#375771;--on-accent:#fff;--q:#e8eff4;
--amber:#824610;--red:#a13a3a;--green:#25644e;--tint-red:#fbefee;--tint-green:#eaf5ef;
--shadow:0 2px 8px #1727350d;color-scheme:light}
:root[data-theme=dark]{"""
    + DARK_TOKENS
    + """}
*{box-sizing:border-box}
body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;margin:0;background:var(--bg);
color:var(--ink);font-variant-numeric:tabular-nums;line-height:1.55;overflow-wrap:anywhere}
header.top{position:relative;z-index:20;background:var(--surface);border-bottom:1px solid var(--line)}
.topin,main{max-width:1200px;margin:0 auto;padding-inline:clamp(14px,3.5vw,36px)}
.masthead{min-height:60px;display:flex;align-items:center;justify-content:space-between;gap:12px;border-bottom:1px solid var(--line)}
.brand{color:var(--ink);font-size:1.2rem;font-weight:750;text-decoration:none}.brand span{color:var(--accent)}
.theme-form{margin:0}.theme-btn{padding:6px 12px;border:1px solid var(--line);border-radius:6px;background:var(--surface);
color:var(--ink);font:600 .88rem inherit;cursor:pointer}.theme-btn:hover{background:var(--q);color:var(--accent);border-color:var(--accent)}
nav.main-nav{display:flex;flex-wrap:wrap;align-items:center;gap:2px 6px;padding:6px 0}
nav.main-nav a{display:block;color:var(--ink);text-decoration:none;font-size:.93rem;font-weight:600;padding:8px 10px;border-radius:6px}
nav.main-nav a:hover,nav.main-nav a.active{background:var(--q);color:var(--accent)}
main{padding-block:clamp(18px,3.5vw,36px) 48px}
h1{font-size:clamp(1.65rem,3.6vw,2.45rem);line-height:1.18;margin:0 0 10px}
h2{font-size:clamp(1.12rem,2.1vw,1.4rem);line-height:1.3;margin:22px 0 10px}
h3{font-size:1rem;margin:12px 0 6px}
a{color:var(--accent);text-underline-offset:.18em}
:focus-visible{outline:2px solid var(--accent);outline-offset:3px}
.demo-banner{background:var(--surface);border:1px solid var(--line);border-left:4px solid var(--amber);
border-radius:8px;padding:8px 14px;margin:0 0 18px;font-size:.86rem;color:var(--muted)}
.demo-banner b{color:var(--ink)}
.eyebrow{font-size:.75rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--accent);margin-bottom:4px}
.muted{color:var(--muted);font-size:.9rem}
.note-line{font-size:.83rem;color:var(--muted);border-left:2px solid var(--line);padding-left:10px;margin:10px 0 0}
.panel-box,.card{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:16px 18px;margin:12px 0;box-shadow:var(--shadow)}
.panel-box.feature{border-top:3px solid var(--accent)}
.card.flag,.panel-box.flag-box{border-left:4px solid var(--red)}
.card.high,.panel-box.warn-box{border-left:4px solid var(--amber)}
.row-between{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
.grid-2{display:grid;grid-template-columns:1.2fr 1fr;gap:16px;align-items:start}
.grid-3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.kpi-strip{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:14px 0}
.kpi{background:var(--surface);border:1px solid var(--line);border-top:3px solid var(--accent);border-radius:8px;padding:12px 14px;box-shadow:var(--shadow)}
.kpi b{display:block;font-size:clamp(1.5rem,3vw,2rem);line-height:1.15;color:var(--ink)}
.kpi span{font-size:.86rem;font-weight:600;color:var(--muted)}
.badge{display:inline-block;font-size:.76rem;font-weight:600;padding:2px 8px;border-radius:10px;border:1px solid var(--line);color:var(--muted)}
.badge.high{color:var(--amber);border-color:var(--amber)}
.badge.flag{color:var(--red);border-color:var(--red)}
.badge.ok,.badge.done{color:var(--green);border-color:var(--green)}
.ticker-pill{display:inline-block;background:var(--q);color:var(--ink);padding:2px 8px;border-radius:4px;
font:700 .84rem ui-monospace,SFMono-Regular,Menlo,monospace}
.big-val{font-size:clamp(1.35rem,2.6vw,1.9rem);font-weight:700;letter-spacing:-.02em;margin:6px 0}
.big-val.red{color:var(--red)}
.actions,.quick-links{display:flex;flex-wrap:wrap;gap:8px;margin:10px 0}
.action,button.primary{display:inline-block;font:600 .92rem inherit;background:var(--accent);color:var(--on-accent);
border:0;border-radius:6px;padding:8px 14px;text-decoration:none;cursor:pointer}
.btn-sec,.qbtn{display:inline-block;padding:6px 11px;border:1px solid var(--line);border-radius:6px;background:var(--surface);
color:var(--ink);font-size:.86rem;font-weight:600;text-decoration:none;cursor:pointer}
.btn-sec:hover,.qbtn:hover,.qbtn.active{background:var(--q);border-color:var(--accent);color:var(--accent)}
.filter-form{display:grid;grid-template-columns:repeat(4,minmax(0,1fr)) auto;gap:10px;align-items:end;margin:12px 0}
.filter-form label,.stack-form label{display:flex;flex-direction:column;gap:4px;font-size:.82rem;color:var(--muted);font-weight:600}
input,select,textarea{font:inherit;color:var(--ink);background:var(--surface);border:1px solid var(--line);border-radius:6px;padding:7px 9px;width:100%}
textarea{resize:vertical}
.journey-wrap{margin:16px 0 6px}
.journey{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin:8px 0}
.jstep{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:10px;min-width:0}
.jstep.jwarn{border-top:3px solid var(--amber)}.jstep.jflag{border-top:3px solid var(--red)}.jstep.jok{border-top:3px solid var(--green)}
.jstep small{display:block;color:var(--muted);font-size:.74rem;font-weight:700}
.jstep b{display:block;font-size:.88rem;margin:3px 0}.jstep span{display:block;font-size:.82rem;color:var(--muted);line-height:1.38}
.chart{margin:10px 0}.chart svg,.price-svg{width:100%;max-width:680px;height:auto;display:block}
.chart figcaption{font-size:.84rem;margin-top:6px}.k.s{color:var(--accent)}.k.i{color:var(--muted)}
.src-doc{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:12px 14px;line-height:1.7;white-space:pre-line;font-size:.94rem}
.src-doc mark{background:var(--q);color:var(--ink);padding:1px 3px;border-radius:3px;font-weight:700}
.riskmark{background:var(--tint-red);color:var(--red);padding:1px 4px;border-radius:3px;font-weight:600}
.cmp-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:10px 0}
.cmp-card{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:10px 12px}
.cmp-card b{display:block;font-size:1.1rem;margin-top:2px}.cmp-card b.red{color:var(--red)}.cmp-card b.warn{color:var(--amber)}
.rel-list{list-style:none;padding:0;margin:10px 0 0;display:flex;flex-direction:column;gap:8px}
.rel-item{border:1px solid var(--line);border-radius:6px;padding:10px 12px;background:var(--bg)}
.rel-item.flag{border-left:3px solid var(--red)}.rel-item.high{border-left:3px solid var(--amber)}
.rel-meta{display:flex;flex-wrap:wrap;gap:6px 10px;align-items:center;font-size:.84rem;color:var(--muted);margin-top:4px}
.empty-box{padding:16px;border:1px dashed var(--line);border-radius:6px;color:var(--muted);text-align:center}
.scroll{overflow-x:auto}
table.t{border-collapse:collapse;margin:8px 0;width:100%;font-size:.9rem}
table.t th,table.t td{border-bottom:1px solid var(--line);padding:7px 10px;text-align:left;vertical-align:top}
table.t th.n,table.t td.n{text-align:right;white-space:nowrap}
dl.meta{display:grid;grid-template-columns:max-content 1fr;gap:4px 14px;margin:8px 0}
dl.meta dt{color:var(--muted);font-weight:600}dl.meta dd{margin:0}
.split-warn{background:var(--tint-red);color:var(--red);padding:8px 10px;border-radius:6px;font-size:.86rem}
@media (min-width:1500px){.topin,main{max-width:1360px}body{font-size:1.05rem}}
@media (max-width:960px){.grid-2,.grid-3{grid-template-columns:1fr}.journey{grid-template-columns:repeat(2,minmax(0,1fr))}.filter-form{grid-template-columns:repeat(2,minmax(0,1fr))}.kpi-strip{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:640px){.masthead{min-height:52px}nav.main-nav a{padding:7px 8px;font-size:.88rem}.filter-form,.journey,.cmp-grid,.kpi-strip{grid-template-columns:1fr}dl.meta{grid-template-columns:1fr}}"""
    + reliability.CSS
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
        f'<a href="{_e(href)}"{" class=\"active\"" if href == current_path else ""}>{_e(label)}</a>'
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
        f'</div><nav class="main-nav" aria-label="Ana menü">{nav_items}</nav></div></header>'
        f'<main>{banner}{body}</main></body></html>'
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


def _render_price_panel(item: dict) -> str:
    chart = item.get('price_chart') or {}
    svg_data = build_overview_svg_data(chart)
    if svg_data is None:
        return '<div class="empty-box">Seçilen sentetik bildirim için ortak bazlı fiyat serisi bulunamadı.</div>'
    sym = item['symbol']
    svg_html = overview_svg(sym, svg_data)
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
    cap = (
        f'<span class="badge high">Sentetik · Ortak bazlı (100)</span> '
        f'<span class="k s">━</span> <b>{_e(sym)}</b> {tr_pct(svg_data["stock_ret"])} · '
        f'<span class="k i">┅</span> <b>XU100 (sentetik)</b> {tr_pct(svg_data["index_ret"])} '
        f'(taban: {_e(_full_date(svg_data["base_day"]))} = 100 · tepki günü: {_e(_full_date(svg_data["reaction_day"]))} · '
        f'son ortak gün: {_e(_full_date(svg_data["last_common"]))}). '
        'Sentetik fiyat serisidir; nedensellik veya piyasa tahmini değildir.'
    )
    tbl = (
        '<details><summary>Sentetik ortak bazlı seri tablosu</summary>'
        '<div class="scroll"><table class="t"><tr><th>Tarih</th>'
        f'<th class="n">{_e(sym)} (100 tabanlı)</th><th class="n">XU100 sentetik (100 tabanlı)</th>'
        f'<th class="n">Fark (puan)</th></tr>{"".join(rows)}</table></div></details>'
    )
    return (
        f'<div class="panel-box feature"><div class="row-between">'
        f'<h2>Sentetik fiyat tepkisi · {_e(sym)}</h2>'
        f'<span class="badge high">Ortak bazlı · Sentetik seri</span></div>'
        f'<figure class="chart">{svg_html}<figcaption class="muted">{cap}</figcaption>{split_note}{tbl}</figure></div>'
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
    """Render /genel with day/company/importance/control/price filters, max 3 featured items, and 1 price chart."""
    effective_day = selected_day or fixture.days[0]['day']

    filtered = []
    for item in fixture.disclosures_by_day[effective_day]:
        if symbol and item['symbol'] != symbol:
            continue
        if onem and item['importance']['level'] != onem:
            continue
        if kontrol == 'flagged' and not item['needs_review']:
            continue
        if kontrol == 'clean' and item['needs_review']:
            continue
        filtered.append(item)

    # Sort featured candidates: flagged/high importance first, then score desc, then newest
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
    featured = ranked[:3]

    selected_price_item = None
    if fiyat:
        selected_price_item = next((it for it in filtered if it['news_id'] == fiyat), None)
    if selected_price_item is None and featured:
        selected_price_item = featured[0]

    day_opts = ''.join(
        f'<option value="{_e(d["day"])}"{" selected" if d["day"] == effective_day else ""}>'
        f'{_e(d["day"])} ({d["total"]} kayıt)</option>'
        for d in fixture.days
    )
    sym_opts = '<option value="">Tüm şirketler (12)</option>' + ''.join(
        f'<option value="{_e(c["symbol"])}"{" selected" if c["symbol"] == symbol else ""}>'
        f'{_e(c["symbol"])} · {_e(c["short_name"])}</option>'
        for c in fixture.companies
    )
    onem_opts = '<option value="">Tüm önem düzeyleri</option>' + ''.join(
        f'<option value="{k}"{" selected" if k == onem else ""}>{_e(v)}</option>'
        for k, v in LEVEL_LABELS.items()
    )
    kontrol_opts = (
        '<option value="">Tüm kontrol durumları</option>'
        f'<option value="flagged"{" selected" if kontrol == "flagged" else ""}>Kontrol işareti var</option>'
        f'<option value="clean"{" selected" if kontrol == "clean" else ""}>Uyarı yok</option>'
    )

    base_params = {'gun': effective_day}
    if symbol:
        base_params['sirket'] = symbol
    if onem:
        base_params['onem'] = onem
    if kontrol:
        base_params['kontrol'] = kontrol

    cards_html = []
    for item in featured:
        nid = item['news_id']
        cls = ' flag' if item['needs_review'] else (' high' if item['importance']['level'] == 'high' else '')
        status_badge = (
            '<span class="badge flag">Kontrol et</span>'
            if item['needs_review']
            else '<span class="badge ok">Uyarı yok</span>'
        )
        lvl = LEVEL_LABELS.get(item['importance']['level'], item['importance']['level'])
        p_query = urlencode({**base_params, 'fiyat': nid})
        is_chart = selected_price_item is not None and selected_price_item['news_id'] == nid
        reasons_html = ''
        if item['needs_review_reasons']:
            reasons_html = (
                '<p class="muted"><b>Kontrol gerekçeleri:</b> '
                + _e(' · '.join(_reason_tr(r) for r in item['needs_review_reasons']))
                + '</p>'
            )
        cards_html.append(
            f'<article class="card{cls}" data-featured="1">'
            f'<div class="row-between"><div><span class="ticker-pill">{_e(item["symbol"])}</span> '
            f'<b>{_e(item["company"])}</b> <span class="muted">· {_e(item["day"])}</span></div>'
            f'<div><span class="badge high">{_e(lvl)} (skor {item["importance"]["score"]})</span> {status_badge}</div></div>'
            f'<div class="big-val">{_e(fmt_amount(item["amount"], item["currency"]))}</div>'
            f'<p>{_e(item.get("subject") or "Yeni iş ilişkisi")} · '
            f'{_e(EVENT_LABELS.get((item.get("event_type") or "").lower(), "Sözleşme"))}</p>'
            f'{reasons_html}'
            f'<div class="actions">'
            f'<a class="qbtn{" active" if is_chart else ""}" href="/genel?{_e(p_query)}">Fiyat grafiğini göster</a>'
            f'<a class="qbtn" href="{_e(item["source_ref"])}">Kaynak bildirime git →</a>'
            '</div></article>'
        )

    featured_block = (
        f'<div class="grid-3">{"".join(cards_html)}</div>'
        if cards_html
        else '<div class="empty-box">Seçilen filtrelere uyan sentetik bildirim bulunamadı.</div>'
    )
    price_block = _render_price_panel(selected_price_item) if selected_price_item else ''

    return (
        '<section><div class="eyebrow">Finansal genel bakış · Sentetik veri</div>'
        '<h1>Sabah özeti ve filtreleme</h1>'
        f'<p class="muted">Eşleşen kayıt: <b>{len(filtered)}</b> / {fixture.counts["disclosures"]} · '
        f'Öne çıkan en fazla <b>3</b> kayıt ve <b>1</b> ortak bazlı sentetik fiyat grafiği gösterilir.</p>'
        '<form class="filter-form panel-box" method="get" action="/genel">'
        f'<label>Gün<select name="gun">{day_opts}</select></label>'
        f'<label>Şirket<select name="sirket">{sym_opts}</select></label>'
        f'<label>Önem<select name="onem">{onem_opts}</select></label>'
        f'<label>Kontrol<select name="kontrol">{kontrol_opts}</select></label>'
        '<div><button class="primary" type="submit">Filtrele</button> '
        '<a class="btn-sec" href="/genel">Temizle</a></div></form></section>'
        '<h2>Öne çıkan kayıtlar (en fazla 3)</h2>'
        f'{featured_block}'
        f'{price_block}'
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
    cards = []
    for item in items:
        nid = item['news_id']
        cls = ' flag' if item['needs_review'] else (' high' if item['importance']['level'] == 'high' else '')
        badge = (
            '<span class="badge flag">Kontrol et</span>'
            if item['needs_review']
            else '<span class="badge ok">Uyarı yok</span>'
        )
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
        sc_link = (
            f'<a class="qbtn" href="/kart?senaryo={_e(item["symbol"])}">Kart senaryosu →</a>'
            if item['symbol'] in fixture.scenario_by_code
            and fixture.scenario_by_code[item['symbol']]['news_id'] == nid
            else ''
        )
        cards.append(
            f'<article class="card{cls}" id="s{_e(nid)}">'
            f'<div class="row-between"><div><span class="ticker-pill">{_e(item["symbol"])}</span> '
            f'<b>{_e(item["company"])}</b> <span class="muted">· {_e(item["published_at"])} · #{_e(nid)}</span></div>'
            f'<div><span class="badge high">{_e(LEVEL_LABELS[item["importance"]["level"]])} '
            f'(skor {item["importance"]["score"]})</span> {badge}</div></div>'
            f'<div class="big-val">{_e(fmt_amount(item["amount"], item["currency"]))}</div>'
            f'<p><b>Konu:</b> {_e(item.get("subject") or "Yeni iş ilişkisi")} · '
            f'<b>Tür:</b> {_e(EVENT_LABELS.get((item.get("event_type") or "").lower(), "Sözleşme"))} · '
            f'<b>Süre:</b> {_e(item.get("duration") or "Belirtilmemiş")}</p>'
            f'{reasons}{sent}'
            f'<div class="src-doc">{_e(item["source_text"])}</div>'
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
    """Render /arastirma: prepared scenarios + lexical search (max 5 results), explicitly labeled."""
    active = fixture.scenario_by_code.get(scenario_code) if scenario_code else None
    base_search = {}
    if symbol:
        base_search['sirket'] = symbol
    if topic:
        base_search['konu'] = topic

    preset_links = ''.join(
        f'<a class="qbtn{" active" if active and active["code"] == sc["code"] else ""}" '
        f'href="/arastirma?{_e(urlencode({"senaryo": sc["code"], **base_search}))}">'
        f'{_e(sc["code"])} · {_e(sc["preset_label"])}</a>'
        for sc in fixture.scenarios
    )

    if active:
        cmp_html = ''
        if active.get('comparison'):
            cmp_html = '<div class="cmp-grid">' + ''.join(
                f'<div class="cmp-card"><small class="muted">{_e(lbl)}</small><b class="{_e(cls)}">{_e(val)}</b></div>'
                for lbl, val, cls in active['comparison']
            ) + '</div>'
        scenario_panel = (
            f'<div class="panel-box {"flag-box" if active["data"].get("needs_review") else "warn-box"}">'
            '<div class="row-between">'
            f'<div><span class="ticker-pill">{_e(active["code"])}</span> <b>{_e(active["name"])}</b> '
            f'<span class="muted">· {_e(active["date"])}</span></div>'
            '<span class="badge high">Hazır senaryo · canlı RAG/LLM değil</span></div>'
            f'<p><b>Örnek soru:</b> {_e(active["question"])}</p>'
            f'<div class="big-val{" red" if active["code"] == "SGL1" else ""}">{_e(active["output_amount"])}</div>'
            f'<p>{_e(active["topic"])} — Kaynak tutar: {_e(active["source_amount"])} · Süre: {_e(active["duration"])}</p>'
            f'<p class="muted">{_e(active["note"])}</p>'
            f'{cmp_html}'
            f'{render_journey(active["journey"], caption="Hazır sentetik senaryo yolculuğudur; canlı arama veya model çağrısı yapılmadı.")}'
            '<div class="actions">'
            f'<a class="qbtn" href="/kart?senaryo={_e(active["code"])}">Bildirim kartında aç →</a>'
            f'<a class="qbtn" href="{_e(active["source_ref"])}">Kaynak bildirime git →</a>'
            '</div></div>'
        )
    else:
        scenario_panel = (
            '<div class="empty-box">Yukarıdaki 8 hazır sentetik senaryodan birini seçerek kanıtı ve '
            '5 adımlı yolculuğu canlı model olmadan inceleyin.</div>'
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

    if shown:
        result_items = ''.join(
            f'<li class="rel-item{" flag" if it["needs_review"] else (" high" if it["importance"]["level"] == "high" else "")}" '
            f'data-search-result="1">'
            f'<div class="row-between"><div><span class="ticker-pill">{_e(it["symbol"])}</span> '
            f'<b>{_e(fmt_amount(it["amount"], it["currency"]))}</b></div>'
            f'<span class="badge{" flag" if it["needs_review"] else " ok"}">'
            f'{"Kontrol et" if it["needs_review"] else "Uyarı yok"}</span></div>'
            f'<div class="rel-meta"><span>{_e(it["day"])}</span>'
            f'<span>{_e(it.get("subject") or "Yeni iş ilişkisi")}</span>'
            f'<a href="{_e(it["source_ref"])}">Kaynak bildirim →</a></div></li>'
            for it in shown
        )
        search_results = (
            f'<p class="muted">{len(matches)} sentetik kayıt eşleşti (en fazla 5 gösteriliyor: {len(shown)}).</p>'
            f'<ul class="rel-list">{result_items}</ul>'
        )
    else:
        search_results = '<div class="empty-box">Seçilen şirket/konu filtresiyle eşleşen sentetik kayıt bulunamadı.</div>'

    return (
        '<section><div class="eyebrow">Araştırma · Hazır senaryo ve sözlüksel arama</div>'
        '<h1>Sentetik araştırma ve senaryolar</h1>'
        '<div class="grid-2">'
        '<div class="panel-box feature"><div class="row-between"><h2>Hazır senaryolar (8)</h2>'
        '<span class="badge high">Hazır senaryo</span></div>'
        f'<div class="quick-links">{preset_links}</div>{scenario_panel}</div>'
        '<div class="panel-box"><div class="row-between"><h2>Sözlüksel arama</h2>'
        '<span class="badge">Sözlüksel arama · canlı RAG değil</span></div>'
        '<p class="muted">Şirket ve konu filtresiyle 57 sentetik bildirim içinde en fazla 5 sözlüksel eşleşme listelenir.</p>'
        f'<form class="stack-form" method="get" action="/arastirma">{hidden_sc}'
        f'<label>Şirket<select name="sirket">{sym_opts}</select></label>'
        f'<label>Konu<input type="text" name="konu" maxlength="80" value="{_e(topic)}" '
        'placeholder="ör. enerji, yazılım, revizyon"></label>'
        '<div class="actions"><button class="primary" type="submit">Ara</button>'
        '<a class="btn-sec" href="/arastirma">Temizle</a></div></form>'
        f'{search_results}</div></div></section>'
    )


def _render_scenario_card(sc: dict) -> str:
    data = sc['data']
    status = (
        '<p class="split-warn"><b>KONTROL ET:</b> '
        + _e(' · '.join(_reason_tr(r) for r in data.get('needs_review_reasons') or ()))
        + '</p>'
        if data.get('needs_review')
        else '<p><span class="badge ok">Kayıtlı uyarı yok (hazır senaryo)</span></p>'
    )
    rows = [
        ('Şirket', f'{sc["code"]} · {sc["name"]}'),
        ('Tarih', sc['date']),
        ('Konu', sc['topic']),
        ('Kaynak tutar', sc['source_amount']),
        ('Kayıtlı çıkarım', sc['output_amount']),
        ('Süre', sc['duration']),
        ('Durum', sc['status']),
    ]
    dl_rows = ''.join(f'<dt>{_e(k)}</dt><dd>{_e(v)}</dd>' for k, v in rows)
    checks_dl = ''.join(
        f'<dt>{_e(CHECK_LABELS.get(k, k))}</dt><dd>{_e(v)}</dd>'
        for k, v in (sc.get('checks') or {}).items()
    )
    ev_html = f'<p class="muted"><b>Kaynak cümlesi:</b> {_e(sc["evidence"])}</p>' if sc.get('evidence') else ''
    return (
        '<div class="panel-box feature" id="kart-sonuc">'
        '<div class="row-between"><h3>Kayıtlı sentetik bildirim kartı</h3>'
        '<span class="badge high">Hazır senaryo · canlı model değil</span></div>'
        f'{status}'
        f'<dl class="meta">{dl_rows}</dl>'
        f'{ev_html}'
        f'<p class="muted">{_e(sc["note"])}</p>'
        f'<details><summary>Doğrulama profili</summary><dl class="meta">{checks_dl}</dl></details>'
        f'<div class="actions"><a class="qbtn" href="{_e(sc["source_ref"])}">Kaynak bildirime git →</a></div>'
        '</div>'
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
        f'<a class="qbtn{" active" if matched and matched["code"] == sc["code"] else ""}" '
        f'href="/kart?senaryo={_e(sc["code"])}">{_e(sc["code"])} · {_e(sc["topic"])}</a>'
        for sc in fixture.scenarios
    )
    if error_msg:
        result_html = f'<div class="panel-box flag-box" id="kart-sonuc"><p><b>Hata:</b> {_e(error_msg)}</p></div>'
        journey_html = render_journey(
            DEFAULT_JOURNEY,
            caption='Geçerli bir kayıtlı örnek gönderildiğinde ilgili 5 adımlı yolculuk gösterilir.',
        )
    elif matched is not None:
        result_html = _render_scenario_card(matched)
        journey_html = render_journey(
            matched['journey'],
            caption='Kayıtlı sentetik senaryo yolculuğudur; canlı dil modeli çalıştırılmadı.',
        )
    elif not_found:
        result_html = (
            '<div class="panel-box warn-box" id="kart-sonuc">'
            '<h3>Kayıtlı örnek bulunamadı</h3>'
            '<p class="muted">Bu kamu demosu yalnızca boşluk normalizasyonundan sonra 8 kayıtlı sentetik metinden '
            'biriyle tam eşleşen girdiler için önceden kaydedilmiş kartı döndürür; serbest metin için sahte analiz üretmez.</p>'
            '</div>'
        )
        journey_html = render_journey(
            DEFAULT_JOURNEY,
            caption='Eşleşme bulunmadığı için genel mimari akış gösteriliyor.',
        )
    else:
        result_html = (
            '<div class="empty-box">Yukarıdan 8 hazır sentetik örnekten birini seçin veya tam metnini '
            'aşağıdaki alana yapıştırıp gönderin.</div>'
        )
        journey_html = render_journey(
            DEFAULT_JOURNEY,
            caption='Genel 5 adımlı mimari akış özetidir.',
        )

    source_preview_html = ''
    if matched is not None:
        source_preview_html = (
            '<div class="muted" style="margin:8px 0 4px"><b>İşaretli örnek kaynak metni</b></div>'
            f'<div class="src-doc">{_highlight_source(matched["text"], matched.get("highlight"), matched.get("risk_line"))}</div>'
        )

    return (
        '<section><div class="eyebrow">Bildirim kartı · Salt kayıtlı sentetik eşleşme</div>'
        '<h1>Bildirim kartı inceleme</h1>'
        '<p class="muted">Yalnızca boşluk normalizasyonu sonrası kayıtlı 8 sentetik metinden biriyle tam eşleşen '
        'girdiler kayıtlı kart ve yolculuğu döndürür. Diğer metinler için “Kayıtlı örnek bulunamadı” gösterilir.</p>'
        f'<div class="panel-box"><div class="quick-links">{pills}</div></div>'
        '<div class="grid-2">'
        '<div class="panel-box feature"><h2>1. Metin girişi (en fazla 1.200 karakter)</h2>'
        f'{source_preview_html}'
        '<form class="stack-form" method="post" action="/kart">'
        '<label for="kart-text">Sentetik bildirim metni</label>'
        f'<textarea id="kart-text" name="text" rows="8" maxlength="1200" required>{_e(text)}</textarea>'
        '<div class="actions"><button class="primary" type="submit">Kayıtlı örneği kontrol et</button></div>'
        '</form></div>'
        f'<div class="panel-box"><h2>2. Sonuç</h2>{result_html}</div>'
        '</div>'
        f'<section class="panel-box">{journey_html}</section></section>'
    )


def render_reliability_page() -> str:
    """Reuse kap_triage.web.reliability.render_body unmodified inside the demo layout."""
    return reliability.render_body('')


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
