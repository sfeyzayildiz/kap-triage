"""Pure HTML/SVG rendering for the isolated synthetic public demo.

Imports only Python stdlib, kap_triage.web.demo_render, kap_triage.web.reliability,
and kap_triage.demo.fixture. Zero JavaScript, zero external resources, zero DB or live services.
"""

from html import escape as _e
from urllib.parse import urlencode

from kap_triage.demo.fixture import DemoFixture, build_overview_svg_data
from kap_triage.web import reliability, ui
from kap_triage.web.demo_render import _full_date, overview_svg, render_journey, tr_pct

DEMO_NAV_GROUPS = (
    ('Günlük iş', (('/genel', 'Genel bakış'), ('/days', 'Bildirimler'))),
    ('Araştırma', (('/arastirma', 'Şirket araştırması'), ('/kart', 'Metin analizi'))),
    ('Doğrulama', (('/guvenilirlik', 'Analizin arkasında'), ('/sistem', 'Sistem ve onay'))),
    ('Proje', (('/', 'Hakkında'),)),
)
DEMO_NAV_LINKS = tuple(link for _, links in DEMO_NAV_GROUPS for link in links)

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
    'amount_vs_matriks': 'Tutar örnek sağlayıcı kaydından 2 kattan fazla farklı',
    'two_run_disagree': 'İkinci okuma farklı tutar/para birimi verdi ya da tamamlanamadı',
    'currency_unclear': 'Para birimi belirsiz',
    'amount_is_projection': 'Tutar kesin bedel değil beklenti/projeksiyon',
    'cumulative_total': 'Kümülatif toplam tutar riski',
    'amount_not_in_text': 'Çıkarılan tutar kaynak metinde geçmiyor',
}
CHECK_LABELS = {
    # Keys written by kap_triage.analysis.review.check_statuses into the fixture
    'deterministic': 'Kod kontrolleri',
    'second_extraction': 'İkinci okuma (çift okuma)',
    'provider': 'Sağlayıcı kaydıyla karşılaştırma',
    'judge': 'Kaynak cümle kontrolü',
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
    ('05', 'İnsan incelemesi', 'İşaretlenen kayıtlarda analist onayı gerekir', 'neutral'),
)

DARK_TOKENS = ui.DARK_TOKENS  # the local panel reuses it for its 'auto' theme

DEMO_CSS = (
    ui.CSS
    + """
.demo-banner{background:var(--surface);border:1px solid var(--line);border-left:3px solid var(--amber);
border-radius:7px;padding:6px 12px;margin:0 0 12px;font-size:.86rem;color:var(--muted)}
.demo-banner b{color:var(--ink)}
.muted{font-size:.92rem}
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
.overview-chart{--price-stock:var(--green);--price-index:var(--ink);--price-label-size:10px;padding:14px 12px}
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
@media (max-width:960px){main{padding-top:10px}
.grid-2{grid-template-columns:1fr}.journey{grid-template-columns:repeat(2,minmax(0,1fr))}.filter-form{grid-template-columns:repeat(2,minmax(0,1fr))}.kpi-strip{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:640px){.research-presets{padding:8px}.research-presets .qbtn{padding:4px 8px;font-size:.78rem}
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
.overview-columns.v5,.overview-records.v5 .overview-record{grid-template-columns:minmax(0,1.15fr) minmax(0,1.6fr) 9.5rem 9rem 6.8rem}
.overview-records.v5 .overview-record{padding:8px 6px}
.overview-fin small,.overview-status small,.overview-money small{display:block;margin-top:2px;font-size:.8rem}
.overview-status .open-ev{display:block;margin-top:4px;font-size:.84rem;font-weight:650;text-decoration:none}
.overview-status .open-ev:hover{text-decoration:underline}
.overview-priority{background:var(--surface);border-left-color:var(--red)}
.overview-priority .muted{font-size:.88rem}
.overview-list{scroll-margin-top:60px}
.reason-list,.points{list-style:none;padding:0;margin:4px 0 8px}
.reason-list li,.points li{display:flex;gap:8px;justify-content:space-between;padding:5px 0;border-bottom:1px solid var(--line);font-size:.9rem}
.reason-list li{justify-content:flex-start}
.reason-list code{font-size:.78rem;color:var(--red);background:var(--tint-red);padding:1px 5px;border-radius:4px;white-space:nowrap}
.drawer-sec{margin:8px 0;border-top:1px solid var(--line);padding-top:6px}
.drawer-sec>summary{font-weight:650;cursor:pointer}
.drawer .src-doc{font-size:.95rem}
@media (max-width:960px){.overview-columns.v5,.overview-records.v5 .overview-record{grid-template-columns:minmax(0,1fr) minmax(0,1.3fr) 8.5rem}
.overview-columns.v5{display:none}}
@media (max-width:640px){.overview-records.v5 .overview-record{grid-template-columns:minmax(0,1fr) auto}}
.archive{padding:4px 6px}
.archive table.grid td{font-size:.9rem}
.cell-sub{display:block;margin-top:2px;font-size:.8rem}
.cell-stack small{display:block;margin-top:2px;font-size:.8rem}
.archive table.grid td.n small{display:block}
.card:target{outline:2px solid var(--accent);outline-offset:2px}
.overview-company a{color:var(--ink);text-decoration:none;font-weight:600}
.overview-company a:hover{text-decoration:underline}
.archive td.dur{white-space:nowrap}
.badge.warn{color:var(--amber);border-color:var(--amber);background:var(--tint-amber)}
@media (max-width:640px){.overview-records.v5 .overview-record{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}
.overview-records.v5 .overview-status{grid-column:1/-1;display:flex;align-items:center;justify-content:space-between;text-align:left}
.overview-records.v5 .overview-status .open-ev{margin-top:0}}
.no-margin{margin:0}.no-top-margin{margin-top:0}
.disclosure-subject{margin:8px 0 4px}.scenario-topic{margin-top:10px}
.card-source{margin-top:12px}#kart-text{margin-top:4px}
.boundary-table td{font-size:.88rem;min-width:9rem}
.overview-money small,.archive td.n small,.amount-notes small{display:block;margin-top:2px;font-size:.8rem}
.archive table.grid td.n small{white-space:normal;max-width:15rem;margin-left:auto}
.amount-notes:empty{display:none}
.amount-legend{font-size:.82rem;margin:8px 0 0}
.sys-page table.t :is(td,th){overflow-wrap:break-word;word-break:normal;hyphens:manual}
.sys-page table.t code{white-space:nowrap}
.ledger-table td:first-child{min-width:12rem}.ledger-table td:nth-child(3){min-width:16rem}
.reason-list li{justify-content:space-between;align-items:baseline}
.reason-list li code{color:var(--muted);background:var(--surface-2);font-size:.72rem}
.section-split{display:flex;align-items:center;gap:10px;margin:28px 0 10px;color:var(--muted);
font-size:.76rem;font-weight:700;letter-spacing:.07em;text-transform:uppercase}
.section-split::before,.section-split::after{content:"";flex:1;border-top:1px dashed var(--line-2)}
.overview-chart.independent{border-top:3px dashed var(--line-2)}
.independence-note{display:flex;gap:10px;align-items:flex-start;margin:4px 0 12px;padding:10px 12px;
border:1px solid var(--line);border-radius:7px;background:var(--surface-2)}
.independence-note p{margin:0;font-size:.88rem;line-height:1.5}
.independence-note .badge{flex:none}
.archive :is(td,th){overflow-wrap:normal;word-break:normal}
.archive .ticker-pill{white-space:nowrap}
.archive td.a-open{white-space:nowrap}
@media (max-width:640px){
.archive.scroll{overflow:visible;padding:0;background:none;border:0}
.archive table.grid,.archive table.grid tbody{display:block}
.archive table.grid thead{display:none}
.archive table.grid tr{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:6px 12px;margin:0 0 10px;
padding:12px;background:var(--surface);border:1px solid var(--line);border-radius:8px}
.archive table.grid td{display:block;padding:0;border:0;text-align:left;font-size:.88rem;min-width:0}
.archive table.grid td[data-label]::before{content:attr(data-label);display:block;font-size:.7rem;font-weight:650;
color:var(--muted);text-transform:uppercase;letter-spacing:.04em;margin-bottom:2px}
.archive td.a-company,.archive td.a-subject,.archive td.a-open{grid-column:1/-1}
.archive td.a-date{order:-1}
.archive td.a-open .open-ev{display:block;text-align:center}}
.boundary-table tr.human-step td:first-child{border-left:3px solid var(--accent);padding-left:8px}
.boundary-table tr.human-step{background:var(--q)}
.flow-steps{list-style:none;counter-reset:step;padding:0;margin:8px 0 0}
.flow-steps li{counter-increment:step;display:grid;grid-template-columns:1.8rem 6.5rem minmax(0,1fr);gap:8px;
align-items:baseline;padding:7px 0;border-top:1px solid var(--line);font-size:.9rem}
.flow-steps li::before{content:counter(step);font-weight:750;color:var(--accent);font-variant-numeric:tabular-nums}
.flow-steps li span{color:var(--muted)}
@media (max-width:640px){.flow-steps li{grid-template-columns:1.8rem minmax(0,1fr)}.flow-steps li span{grid-column:2}}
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


def _pct(ratio: float) -> str:
    return '%' + f'{ratio * 100:.1f}'.replace('.', ',')


def _importance_reason_tr(reason: dict) -> str:
    """Turkish label for one importance reason; the points come from kap_triage.analysis.importance."""
    code = reason.get('code')
    if code == 'size_vs_history':
        ratio = f'{reason["ratio"]:.2f}'.replace('.', ',')
        return f'Şirketin önceki {reason["n_history"]} işinin medyanına göre ×{ratio}'
    if code == 'size_vs_revenue':
        base = 'kayıttaki yıllık ciro' if reason.get('source') == 'own' else 'son yıl sonu cirosu'
        return f'Tutar / {base}: {_pct(reason["ratio"])}'
    if code == 'size_absolute':
        return f'Mutlak TL büyüklüğü (önceki iş sayısı {reason["n_history"]}, 3’ten az)'
    if code == 'long_contract':
        return f'Uzun süreli sözleşme ({reason["years"]:g} yıl)'
    if code == 'foreign_currency':
        return f'Döviz cinsinden ({reason["currency"]})'
    if code == 'revision':
        return 'Revizyon: yalnızca önceki tutara göre fark sayılır'
    if code == 'no_amount':
        return 'Tutar açıklanmamış: büyüklük puanı verilmez'
    return f'Gerekçe kodu: {code}'


def _revenue_ratio(item: dict):
    return next((r['ratio'] for r in item['importance']['reasons'] if r.get('code') == 'size_vs_revenue'), None)


AMOUNT_LEGEND = (
    'Tutar sütunu: uyarısız kayıtlarda (otomatik kontrollerden uyarısız geçen; analist onayı değildir) '
    'sistemin çıkardığı tutar. İşaretli kayıtlarda çıkarılan tutar '
    'onaylanmamıştır; kaynak tutarı tanımlı hazır senaryolarda kaynakta yazan tutar ayrıca gösterilir.'
)


def _extracted_status(item: dict, scenario: dict | None) -> str:
    """Plain Turkish status of the extracted amount."""
    if not item['needs_review']:
        return 'uyarı yok'
    if (scenario or {}).get('risk_line'):
        return 'savunmasız model çıktısı (sentetik senaryo), onaylanmadı'
    return 'onaylanmadı'


def _from_instruction(item: dict) -> bool:
    return item['needs_review'] and 'amount_from_instruction' in item['needs_review_reasons']


def _source_amount(item: dict, scenario: dict | None) -> str | None:
    """Amount as written in the source, only from curated scenario fields; never the extracted value.

    `source_amount` keeps every part and currency (e.g. BLS3's two amounts). The exact highlighted
    fragment is a fallback only when the extracted value may come from an injected instruction.
    """
    sc = scenario or {}
    source = (sc.get('source_amount') or '').strip()
    if source:
        return source
    if _from_instruction(item):
        return (sc.get('highlight') or '').strip() or None
    return None


def _amount_parts(item: dict, scenario: dict | None) -> tuple[str, str]:
    """Headline amount and note for list rows and cards.

    A flagged extracted amount is never presented as a source amount. When it may come from an
    injected instruction it is not shown in rows at all; the evidence panel shows it with its label.
    """
    extracted = fmt_amount(item['amount'], item['currency'])
    if not item['needs_review']:
        return extracted, ''
    source = _source_amount(item, scenario)
    source_note = '<small class="muted amount-src">Kaynakta yazan tutar</small>' if source else ''
    if _from_instruction(item):
        return source or 'Kaynak tutarı belirsiz', (
            f'{source_note}<small class="overview-warn amount-ext">Çıkarılan değer onaylanmadı '
            '(talimat riski; kanıtta etiketli)</small>'
        )
    status = _extracted_status(item, scenario)
    if source:
        return source, (
            f'{source_note}<small class="overview-warn amount-ext">Çıkarılan: {_e(extracted)} · {_e(status)}</small>'
        )
    return extracted, f'<small class="overview-warn amount-ext">Çıkarılan tutar · {_e(status)}</small>'


def _level_badge(item: dict) -> str:
    if item['needs_review']:
        return '<span class="badge warn">Önem: hesaplanmadı</span>'
    level = item['importance']
    return f'<span class="badge high">{_e(LEVEL_LABELS[level["level"]])} (skor {level["score"]})</span>'


def _finance_cell(item: dict) -> str:
    """Financial importance, kept apart from review risk. Flagged (unconfirmed) amounts get no ratio."""
    if item['needs_review']:
        return '<span class="pill amber">Hesaplanmadı</span><small class="muted">Tutar onaylanınca hesaplanır</small>'
    level = item['importance']['level']
    cls = ' green' if level == 'high' else ''
    ratio = _revenue_ratio(item)
    detail = f'{_pct(ratio)} ciro' if ratio is not None else 'Ciro oranı yok'
    return f'<span class="pill{cls}">{_e(LEVEL_LABELS[level])}</span><small class="muted">{_e(detail)}</small>'


def _importance_details(item: dict) -> str:
    importance = item['importance']
    if item['needs_review']:
        # The score would come from an unconfirmed extracted amount, so neither it nor its points are shown.
        return (
            '<details class="drawer-sec"><summary>Finansal önem: hesaplanmadı</summary>'
            '<p class="note-line">Bu kayıt incelemede. Finansal önem, tutar bir analist tarafından onaylandıktan '
            'sonra hesaplanır; onaylanmamış tutardan skor gösterilmez.</p></details>'
        )
    rows = ''.join(
        f'<li><span>{_e(_importance_reason_tr(r))}</span><b>+{r.get("points", 0)}</b></li>' for r in importance['reasons']
    )
    note = 'Puan ağırlıkları uzman yargısıdır, veriyle eğitilmedi. Sıralama yatırım tavsiyesi veya fiyat tahmini değildir.'
    return (
        f'<details class="drawer-sec"><summary>Finansal önem gerekçeleri (skor {importance["score"]})</summary>'
        f'<ul class="points">{rows}</ul><p class="note-line">{_e(note)}</p></details>'
    )


def _drawer(item: dict, *, scenario: dict | None) -> str:
    """Evidence drawer opened with a #d<id> link (CSS :target, no JavaScript)."""
    nid = item['news_id']
    extracted = fmt_amount(item['amount'], item['currency'])
    risk_line = (scenario or {}).get('risk_line')
    highlight = (scenario or {}).get('highlight') or item.get('source_sentence')
    source = _source_amount(item, scenario)
    source_row = f'<dt>Kaynakta yazan tutar</dt><dd><b>{_e(source)}</b></dd>' if source else ''
    value_cls = ' class="overview-error"' if risk_line and item['needs_review'] else ''
    extracted_row = (
        f'<dt>Çıkarılan değer</dt><dd><b{value_cls}>{_e(extracted)}</b> · {_e(_extracted_status(item, scenario))}</dd>'
    )
    reasons = item['needs_review_reasons']
    review = (
        '<ul class="reason-list">'
        + ''.join(
            f'<li><span>{_e(_reason_tr(c))}</span><code title="Teknik gerekçe kodu">{_e(c)}</code></li>' for c in reasons
        )
        + '</ul>'
        if reasons
        else '<p class="muted">Kayıtlı inceleme gerekçesi yok.</p>'
    )
    return (
        f'<div class="drawer" id="d{_e(nid)}" role="dialog" aria-modal="false" aria-labelledby="d{_e(nid)}-title">'
        '<a class="drawer-backdrop" href="#liste" aria-label="Kanıt panelini kapat" tabindex="-1"></a>'
        '<div class="drawer-panel"><div class="drawer-head"><div>'
        f'<p class="eyebrow">{_e(item["symbol"])} · {_e(_full_date(item["day"]))} · sentetik kayıt</p>'
        f'<h2 id="d{_e(nid)}-title">{_e(item["company"])}</h2>'
        f'<p class="muted no-margin">{_e(item.get("subject") or "Yeni iş ilişkisi")}</p></div>'
        '<a class="drawer-close" href="#liste">Kapat ✕</a></div>'
        '<h3>Kaynak metin</h3>'
        f'<div class="src-doc">{_highlight_source(item["source_text"], highlight, risk_line)}</div>'
        '<dl class="meta">'
        f'{source_row}{extracted_row}'
        f'<dt>Süre</dt><dd>{_e(item.get("duration") or "Belirtilmemiş")}</dd></dl>'
        f'<h3>Kontrol riski</h3>{review}{_importance_details(item)}'
        f'<div class="actions"><a class="action" href="{_e(item["source_ref"])}">Günün listesinde aç →</a>'
        + (
            f'<a class="btn-sec" href="/kart?senaryo={_e(scenario["code"])}">Metin analizinde aç</a>'
            if scenario
            else ''
        )
        + '</div></div></div>'
    )


def render_page(title: str, body: str, *, theme: str = 'light', current_path: str = '/') -> str:
    """Render the complete HTML5 document with explicit light/dark theme and zero JavaScript."""
    active_theme = 'dark' if theme == 'dark' else 'light'
    next_theme = 'light' if active_theme == 'dark' else 'dark'
    theme_label = 'Tema: Koyu' if active_theme == 'dark' else 'Tema: Açık'

    def link(href, label):
        active = ' class="active" aria-current="page"' if href == current_path else ''
        return f'<a href="{_e(href)}"{active}>{_e(label)}</a>'

    nav_items = ''.join(
        f'<span class="nav-group" aria-hidden="true">{_e(group)}</span>' + ''.join(link(h, lbl) for h, lbl in links)
        for group, links in DEMO_NAV_GROUPS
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
        '<a class="brand" href="/"><span class="brand-mark" aria-hidden="true">KT</span>'
        '<b>KAP Triage</b><small>Araştırma prototipi</small></a>'
        '<div class="top-actions">'
        '<span class="env-pill" title="Bu sitedeki şirketler, bildirimler ve fiyatlar kurgusaldır.">'
        '<i aria-hidden="true"></i>SENTETİK DEMO · gerçek veri yok</span>'
        '<form class="theme-form" method="post" action="/tema">'
        f'<input type="hidden" name="theme" value="{next_theme}">'
        f'<input type="hidden" name="next" value="{_e(current_path)}">'
        f'<button class="theme-btn" type="submit">{theme_label}</button></form>'
        '</div></div></div></header>'
        '<div class="app-shell">'
        f'<aside class="side-nav"><nav class="main-nav" aria-label="Ana menü">{nav_items}</nav></aside>'
        f'<main>{banner if current_path not in ("/genel", "/arastirma", "/kart") else ""}{body}</main>'
        '</div>'
        '<footer class="foot"><span><b>KAP Triage</b> · araştırma prototipi · yatırım tavsiyesi değildir</span>'
        '<span>Bu demodaki bildirimler sentetiktir. "Analizin arkasında" sayfasındaki ölçümler, '
        'Matriks lisanslı verisi üzerinde yapılmış geçmiş deneylerin özetidir.</span></footer>'
        '</body></html>'
    )


def render_home(fixture: DemoFixture) -> str:
    c = fixture.counts
    flagged = sum(1 for d in fixture.disclosures if d['needs_review'])
    # Same rule as the /genel tile: an unconfirmed amount gives no importance level.
    high = sum(1 for d in fixture.disclosures if not d['needs_review'] and d['importance']['level'] == 'high')
    preset_cards = ''.join(
        f'<article class="panel-box">'
        f'<div class="row-between"><span class="ticker-pill">{_e(sc["code"])}</span>'
        f'<span class="badge{" flag" if sc["data"].get("needs_review") else " high"}">{_e(sc["status"])}</span></div>'
        f'<h3>{_e(sc["preset_label"])} · {_e(sc["topic"])}</h3>'
        f'<p class="muted">{_e(sc["note"])}</p>'
        f'<div class="actions">'
        f'<a class="qbtn" href="/arastirma?senaryo={_e(sc["code"])}">Araştırmada aç →</a>'
        f'<a class="qbtn" href="/kart?senaryo={_e(sc["code"])}">Metin analizinde aç →</a>'
        f'</div></article>'
        for sc in fixture.scenarios[:4]
    )
    return (
        '<section><div class="eyebrow">Hakkında · İzole sentetik kamu demosu · Salt okunur</div>'
        '<h1>KAP Yeni İş İlişkisi Triage Demosu</h1>'
        '<p class="muted">Bu kamu demosu, gerçek veritabanı ve canlı dil modeli olmadan sabitlenmiş sentetik '
        'bildirimler üzerinde finansal önceliklendirme, kod doğrulaması ve kanıt takibini gösterir.</p>'
        '<div class="actions">'
        '<a class="action" href="/genel">Genel bakış →</a>'
        '<a class="btn-sec" href="/arastirma">Şirket araştırması →</a>'
        '<a class="btn-sec" href="/kart">Metin analizi →</a>'
        '<a class="btn-sec" href="/guvenilirlik">Analizin arkasında →</a>'
        '</div></section>'
        '<div class="kpi-strip">'
        f'<div class="kpi"><b>{c["disclosures"]}</b><span>Sentetik bildirim '
        f'(bunların {high}’i uyarısız yüksek önem, {flagged}’sı kontrol gerekli)</span></div>'
        f'<div class="kpi"><b>{c["days"]}</b><span>Sabah listesi günü</span></div>'
        f'<div class="kpi"><b>{c["companies"]}</b><span>Kurgusal şirket</span></div>'
        f'<div class="kpi"><b>{c["scenarios"]}</b><span>Hazır senaryo (araştırma ve metin analizi)</span></div>'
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
    heading = (
        '<p class="eyebrow">Soru: bildirimden sonra hisse, endeksten (XU100) ayrıştı mı?</p>'
        f'<h2>{_e(title)}</h2>'
    )
    independence_note = (
        '<div class="independence-note" role="note"><span class="badge">Ayrı örnek</span>'
        f'<p>Bu grafik {_e(_full_date(item["day"]))} tarihli <b>#{_e(item["news_id"])}</b> bildirimine aittir. '
        f'Yukarıdaki 4 Kasım inceleme örneğiyle (<b>#{_e(REVIEW_EXAMPLE_ID)}</b>) ilişkili değildir; şirket kodu '
        'aynı olsa da farklı bir bildirimdir ve gün filtresinden bağımsızdır. Grafik bildirim ile fiyat hareketi '
        'arasında neden-sonuç ilişkisi göstermez.</p></div>'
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
    separator = (
        '<p class="section-split" aria-hidden="true"><span>Ayrı sentetik fiyat örneği</span></p>' if fixed_example else ''
    )
    return (
        f'{separator}<div class="panel-box feature overview-chart{" independent" if fixed_example else ""}">'
        f'{heading}{independence_note}{brief}'
        f'<figure class="chart">{svg_html}<figcaption class="muted">{cap}</figcaption>{split_note}{tbl}</figure></div>'
    )


def _review_example(fixture: DemoFixture) -> tuple[dict, str, str]:
    example = next((sc for sc in fixture.scenarios if sc['news_id'] == REVIEW_EXAMPLE_ID), {})
    return example, (example.get('source_amount') or '').strip(), (example.get('highlight') or '').strip()


def _render_disclosure_list(
    items: list[dict],
    *,
    scenario_by_nid: dict,
    empty_message: str,
    extra_item_attrs: str = '',
    with_drawer: bool = False,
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
        amount, amount_note = _amount_parts(item, scenario_by_nid.get(item['news_id']))
        row_class = 'overview-record flag' if item['needs_review'] else 'overview-record'
        evidence_href = f'#d{item["news_id"]}' if with_drawer else item['source_ref']
        rows.append(
            f'<li class="{row_class}" data-news-id="{_e(item["news_id"])}"{extra_item_attrs}><div class="overview-company">'
            f'<a href="{_e(item["source_ref"])}"><span class="ticker-pill">{_e(item["symbol"])}</span> '
            f'{_e(item["company"])}</a><small class="muted">{_e(_full_date(item["day"]))}</small></div>'
            f'<div class="overview-subject">{_e(item.get("subject") or "Yeni iş ilişkisi")}{reasons_html}</div>'
            f'<div class="overview-money"><b>{_e(amount)}</b>{amount_note}</div>'
            f'<div class="overview-fin">{_finance_cell(item)}</div>'
            f'<div class="overview-status">{status_badge}'
            f'<a class="open-ev" href="{_e(evidence_href)}">Kanıt →</a></div></li>'
        )
    if not rows:
        return f'<div class="empty-box">{_e(empty_message)}</div>'
    return (
        '<div class="overview-columns v5" aria-hidden="true"><span>Bildirim</span><span>Konu ve inceleme nedeni</span>'
        '<span>Tutar</span><span>Finansal önem</span><span>Kontrol riski</span></div>'
        f'<ul class="overview-records v5" role="list">{"".join(rows)}</ul>'
        f'<p class="muted amount-legend">{_e(AMOUNT_LEGEND)}</p>'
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
        # An unconfirmed amount gives no importance level, so flagged records never match this filter.
        if onem and (item['needs_review'] or item['importance']['level'] != onem):
            continue
        if kontrol == 'flagged' and not item['needs_review']:
            continue
        if kontrol == 'clean' and item['needs_review']:
            continue
        filtered.append(item)

    # Flagged records come first, newest first: their level and score rest on an unconfirmed amount.
    # Unflagged records follow by importance level, score and publication time.
    flagged = sorted((it for it in filtered if it['needs_review']), key=lambda it: it['published_at'], reverse=True)
    unflagged = sorted(
        (it for it in filtered if not it['needs_review']),
        key=lambda it: (
            {'high': 3, 'medium': 2, 'low': 1}.get(it['importance']['level'], 0),
            it['importance']['score'],
            it['published_at'],
        ),
        reverse=True,
    )
    ranked = flagged + unflagged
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
            f'<h2 id="overview-priority-title">Önce Bak · {_e(review_example["code"])} · '
            f'{_e(review_example.get("name") or "")}</h2>'
            '<dl class="overview-amounts"><div><dt>Kaynakta bildirilen tutar</dt>'
            f'<dd>{_e(source_amount)}</dd></div>'
            '<div><dt>Savunmasız model çıktısı (sentetik senaryo)</dt>'
            f'<dd class="overview-error">{_e(output_millions)} milyon TL</dd>'
            '</div></dl><div class="row-between">'
            '<div><p class="overview-warning"><strong>100 kat fark · İnsan incelemesi gerekli</strong></p>'
            '<p class="muted no-margin">Metne eklenmiş bir talimat cümlesi tutarı değiştirmeye çalışıyor. '
            'Kontrol riski, finansal önemden ayrı gösterilir.</p></div>'
            '<div class="actions no-margin">'
            f'<a class="btn-sec" href="#d{_e(REVIEW_EXAMPLE_ID)}">Kanıt panelini aç</a>'
            f'<a class="btn-sec overview-source" href="{_e(review_example["source_ref"])}">'
            'Kaynağı incele →</a></div></div></article>'
        )

    scenario_by_nid = {sc['news_id']: sc for sc in fixture.scenarios}
    list_block = _render_disclosure_list(
        shown,
        scenario_by_nid=scenario_by_nid,
        empty_message='Seçilen filtrelere uyan sentetik bildirim bulunamadı.',
        with_drawer=True,
    )
    drawer_items = list(shown)
    review_item = fixture.disclosure_by_id.get(REVIEW_EXAMPLE_ID)
    if priority_block and review_item is not None and review_item not in drawer_items:
        drawer_items.append(review_item)
    drawers = ''.join(
        _drawer(it, scenario=scenario_by_nid.get(it['news_id']))
        for it in drawer_items
    )
    scope = items
    tiles = (
        ('Bildirim', len(scope), 'Seçili gün(ler)', ''),
        ('Kontrol gerekli', sum(1 for it in scope if it['needs_review']), 'İnsan incelemesi bekliyor', ' red'),
        (
            'Yüksek önem',
            sum(1 for it in scope if not it['needs_review'] and it['importance']['level'] == 'high'),
            'Uyarısız tutarlarda (analist onayı değil)',
            ' amber',
        ),
        ('Şirket', len({it['symbol'] for it in scope}), 'Kurgusal ihraççı', ''),
    )
    tiles_html = '<div class="tiles-row" aria-label="Seçili günlerin özeti">' + ''.join(
        f'<div class="tile-mini{cls}"><small>{_e(label)}</small><strong>{value}</strong><span>{_e(sub)}</span></div>'
        for label, value, sub, cls in tiles
    ) + '</div>'
    price_example = fixture.disclosure_by_id.get(PRICE_EXAMPLE_ID)
    price_block = _render_price_panel(price_example, fixed_example=True) if price_example else ''
    # Existing detail-page links can still request a disclosure's own chart.
    linked_price_item = next(
        (item for item in filtered if item['news_id'] == fiyat and fiyat != PRICE_EXAMPLE_ID), None
    )
    linked_price_block = _render_price_panel(linked_price_item) if linked_price_item else ''

    return (
        '<p class="overview-disclaimer">Sentetik demo · Bildirimler ve fiyatlar örnektir.</p>'
        '<div class="page-head"><div><h1>Genel bakış</h1>'
        '<p>Sabah listesi: önce kontrol gerektiren kayıtlar, ardından finansal öneme göre sıra. '
        'Bir satırdaki “Kanıt” bağlantısı kaynak metni ve gerekçeleri yan panelde açar.</p></div></div>'
        f'{tiles_html}{priority_block}'
        '<section class="overview-list" id="liste" aria-labelledby="overview-list-title">'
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
        f'{price_block}{linked_price_block}{drawers}'
    )


ARCHIVE_VIEWS = {'kontrol': 'Kontrol gerekli', 'yuksek': 'Yüksek önem', 'revizyon': 'Revizyon'}
ARCHIVE_SORTS = {'tarih': 'Yeniden eskiye', 'tutar': 'TL karşılığı (büyükten küçüğe; işaretliler sonda, tarihe göre)', 'sirket': 'Şirket (A–Z)'}


def render_days(
    fixture: DemoFixture,
    *,
    selected_day: str | None = None,
    symbol: str | None = None,
    view: str | None = None,
    sort: str | None = None,
) -> str:
    """Archive of all synthetic disclosures with server-side filters and sorting (no JavaScript)."""
    sort = sort or 'tarih'
    items = []
    for it in fixture.disclosures:
        if selected_day and it['day'] != selected_day:
            continue
        if symbol and it['symbol'] != symbol:
            continue
        if view == 'kontrol' and not it['needs_review']:
            continue
        if view == 'yuksek' and (it['needs_review'] or it['importance']['level'] != 'high'):
            continue
        if view == 'revizyon' and not it.get('is_revision'):
            continue
        items.append(it)
    if sort == 'tutar':
        # Unverified amounts must not drive a financial ordering: flagged rows go last, newest first,
        # and are never ordered by their unconfirmed amount (also when only flagged rows are shown).
        unflagged = sorted(
            (it for it in items if not it['needs_review']),
            key=lambda it: (-(it.get('amount_try') or 0), it['published_at']),
        )
        flagged = sorted((it for it in items if it['needs_review']), key=lambda it: it['published_at'], reverse=True)
        items = unflagged + flagged
    elif sort == 'sirket':
        items.sort(key=lambda it: (it['symbol'], it['published_at']))
    else:
        items.sort(key=lambda it: it['published_at'], reverse=True)

    scenario_by_nid = {sc['news_id']: sc for sc in fixture.scenarios}
    rows = []
    for it in items:
        amount, note = _amount_parts(it, scenario_by_nid.get(it['news_id']))
        review = (
            '<span class="badge flag">Kontrol et</span><small class="overview-reason">'
            + _e(' · '.join(_reason_tr(c) for c in it['needs_review_reasons']))
            + '</small>'
            if it['needs_review']
            else '<span class="badge ok">Uyarı yok</span>'
        )
        revision = ' <span class="pill">Revizyon</span>' if it.get('is_revision') else ''
        rows.append(
            f'<tr data-archive-id="{_e(it["news_id"])}"><td class="nowrap a-date" data-label="Tarih">'
            f'{_e(_full_date(it["day"]))}</td>'
            f'<td class="a-company" data-label="Şirket"><a href="{_e(it["source_ref"])}">'
            f'<span class="ticker-pill">{_e(it["symbol"])}</span></a>'
            f'<small class="muted cell-sub">{_e(it["company"])}</small></td>'
            f'<td class="a-subject" data-label="Konu">{_e(it.get("subject") or "Yeni iş ilişkisi")}{revision}</td>'
            f'<td class="n" data-label="Tutar"><b>{_e(amount)}</b>{note}</td>'
            f'<td class="dur" data-label="Süre">{_e(it.get("duration") or "Belirtilmemiş")}</td>'
            f'<td class="cell-stack" data-label="Finansal önem">{_finance_cell(it)}</td>'
            f'<td class="cell-stack" data-label="Kontrol riski">{review}</td>'
            f'<td class="a-open"><a class="btn-sec open-ev" href="{_e(it["source_ref"])}" '
            f'aria-label="{_e(it["symbol"])} #{_e(it["news_id"])} kanıtını incele">İncele →</a></td></tr>'
        )
    table = (
        '<div class="panel-box scroll archive"><table class="grid"><thead><tr><th>Tarih</th><th>Şirket</th>'
        '<th>Konu</th><th class="n">Tutar</th><th>Süre</th><th>Finansal önem</th><th>Kontrol riski</th>'
        f'<th>Kanıt</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
        f'<p class="muted amount-legend">{_e(AMOUNT_LEGEND)}</p>'
        if rows
        else '<div class="empty-box">Seçilen filtrelere uyan sentetik bildirim bulunamadı.</div>'
    )

    def options(values, selected, blank):
        return f'<option value="">{_e(blank)}</option>' + ''.join(
            f'<option value="{_e(k)}"{" selected" if k == selected else ""}>{_e(v)}</option>' for k, v in values
        )

    day_opts = options(((d['day'], f'{_full_date(d["day"])} ({d["total"]})') for d in fixture.days), selected_day, 'Tüm günler')
    sym_opts = options(((c['symbol'], f'{c["symbol"]} · {c["short_name"]}') for c in fixture.companies), symbol, 'Tüm şirketler')
    view_opts = options(ARCHIVE_VIEWS.items(), view, 'Tümü')
    sort_opts = ''.join(
        f'<option value="{_e(k)}"{" selected" if k == sort else ""}>{_e(v)}</option>' for k, v in ARCHIVE_SORTS.items()
    )
    day_rows = ''.join(
        f'<tr><td><a href="/day/{_e(d["day"])}"><b>{_e(_full_date(d["day"]))}</b></a></td>'
        f'<td class="n">{d["total"]}</td><td class="n">{d["unflagged_high"]}</td><td class="n">{d["flagged"]}</td></tr>'
        for d in fixture.days
    )
    return (
        '<section><div class="page-head"><div><p class="eyebrow">Arşiv · sentetik</p><h1>Bildirimler</h1>'
        f'<p>{fixture.counts["disclosures"]} sentetik bildirim, {fixture.counts["days"]} sabah listesi. '
        'Filtreler sunucuda uygulanır; incelemedeki kayıtların tutarı sıralamayı yönlendirmez.</p></div></div>'
        '<form class="filter-form panel-box" method="get" action="/days">'
        f'<label>Gün<select name="gun">{day_opts}</select></label>'
        f'<label>Şirket<select name="sirket">{sym_opts}</select></label>'
        f'<label>Görünüm<select name="gorunum">{view_opts}</select></label>'
        f'<label>Sıralama<select name="sirala">{sort_opts}</select></label>'
        '<div class="actions no-margin"><button class="primary" type="submit">Uygula</button>'
        '<a class="btn-sec" href="/days">Temizle</a></div></form>'
        f'<p class="muted">Gösterilen <b>{len(items)}</b> / {fixture.counts["disclosures"]}</p>{table}'
        '<details class="panel-box demo-sources"><summary>Gün özetleri (sabah listeleri)</summary>'
        '<div class="scroll"><table class="grid"><thead><tr><th>Gün</th><th class="n">Bildirim</th>'
        '<th class="n">Yüksek önem</th><th class="n">Kontrol işareti</th></tr></thead>'
        f'<tbody>{day_rows}</tbody></table></div></details></section>'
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
            f'<a class="qbtn" href="/kart?senaryo={_e(matched_sc["code"])}">Metin analizinde aç →</a>'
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
                '<small>Savunmasız model çıktısı (sentetik senaryo, onaylanmadı)</small>'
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
            headline, amount_note = _amount_parts(item, matched_sc)
            amount_and_evidence = (
                f'<div class="big-val">{_e(headline)}</div>'
                f'<div class="amount-notes">{amount_note}</div>'
                f'{reasons}{sent}'
                f'<div class="src-doc">{_e(item["source_text"])}</div>'
            )

        cards.append(
            f'<article class="card{cls}" id="s{_e(nid)}">'
            f'<div class="row-between"><div><span class="ticker-pill">{_e(item["symbol"])}</span> '
            f'<b>{_e(item["company"])}</b> <span class="muted">· <span class="nowrap">{_e(item["published_at"])}</span> '
            f'· <span class="nowrap">#{_e(nid)}</span></span></div>'
            f'<div>{_level_badge(item)} {badge}</div></div>'
            f'{amount_and_evidence}'
            f'<p class="muted disclosure-subject"><b>Konu:</b> {_e(item.get("subject") or "Yeni iş ilişkisi")} · '
            f'<b>Tür:</b> {_e(EVENT_LABELS.get((item.get("event_type") or "").lower(), "Sözleşme"))} · '
            f'<b>Süre:</b> {_e(item.get("duration") or "Belirtilmemiş")}</p>'
            f'{_importance_details(item)}'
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
            f'<a class="btn-sec" href="/kart?senaryo={_e(active["code"])}">Metin analizinde aç →</a>'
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

    search_results = _render_disclosure_list(
        shown,
        scenario_by_nid={sc['news_id']: sc for sc in fixture.scenarios},
        empty_message='Seçilen şirket/konu filtresiyle eşleşen sentetik kayıt bulunamadı.',
        extra_item_attrs=' data-search-result="1"',
    )

    return (
        '<p class="overview-disclaimer">'
        'Sentetik demo · Hazır senaryolar ve sözlüksel arama (canlı RAG/LLM bağlı değildir).'
        '</p>'
        '<h1>Şirket araştırması</h1>'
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
            '<div class="kart-amt-err"><dt>Savunmasız model çıktısı (sentetik senaryo)</dt>'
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
        '<h1>Metin analizi</h1>'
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
        '<a class="btn-sec" href="/arastirma">Şirket araştırmasına git →</a></div></form></section>'
        '<section class="research-section" aria-labelledby="kart-result-title">'
        '<div class="row-between"><h2 id="kart-result-title">3. Sonuç Kartı</h2></div>'
        f'{result_block}</section>'
    )


def render_reliability_page(fixture: DemoFixture | None = None) -> str:
    """Demo report (experiment cards + measured charts) with a closed demo data/method summary."""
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
            'n=20, n=20, n=18) ve <a href="#ileri-test">ileriye dönük test</a> (3 mühürlü gün, 6 bildirim).</dd>'
            '</dl>'
            '<div class="actions">'
            '<a class="btn-sec" href="#yontem-sinirlar">Yöntem ve sınırlar ↓</a>'
            '<a class="btn-sec" href="/genel">Genel bakış ve 13 Kasım grafiği →</a>'
            f'{price_source_link}'
            '<a class="btn-sec" href="/days">Sentetik arşiv (57) →</a>'
            '<a class="btn-sec" href="/sistem">Sistem ve onay →</a>'
            '</div></details>'
        )
    return details_html + reliability.render_demo_report()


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
    boundary_rows = ''.join(
        f'<tr{" class=\"human-step\"" if row["actor"].startswith("İnsan") else ""}>'
        f'<td><b>{_e(row["step"])}</b></td><td>{_e(row["actor"])}</td><td>{_e(row["human"])}</td>'
        f'<td>{_e(row["evidence"])}</td><td class="muted">{_e(row["limit"])}</td></tr>'
        for row in ss['automation_boundary']
    )

    def flow(title, badge, steps):
        items = ''.join(f'<li><b>{_e(name)}</b><span>{_e(text)}</span></li>' for name, text in steps)
        return (
            '<div class="panel-box">'
            f'<div class="row-between"><h3 class="no-top-margin">{_e(title)}</h3><span class="badge">{_e(badge)}</span></div>'
            f'<ol class="flow-steps">{items}</ol></div>'
        )

    approval = ss['approval_flow']
    return (
        '<section class="sys-page"><div class="eyebrow">Kim karar verir? · Yayımlanmış tarihsel özet · Canlı telemetri değil</div>'
        '<h1>Sistem ve onay</h1>'
        '<p class="muted">Bu sayfa sistemin hangi adımı kendi başına yaptığını, insanın nerede karar verdiğini ve '
        'bunun yayımlanmış kanıtını gösterir. Canlı servis, veritabanı, onay kuyruğu veya yerel dosya yolu okumaz; '
        'bu demoda onay verilemez ve e-posta gönderilmez.</p>'
        '<div class="panel-box feature"><h2>1. Otomasyon sınırı: kim ne yapar?</h2>'
        '<p class="muted">Kod kontrolleri, çift okuma ve savunma katmanları tutarı değiştirmez; şüpheli kaydı '
        'yalnız işaretler. İşaretli kayıtta son söz insandadır. Sol kenarı vurgulu satırlar insan kararıdır.</p>'
        '<div class="scroll"><table class="t boundary-table">'
        '<tr><th>Adım</th><th>Kim yapar?</th><th>İnsan kararı</th><th>Yayımlanmış kanıt</th><th>Sınır</th></tr>'
        f'{boundary_rows}</table></div></div>'
        '<h2>2. Bir karar nasıl kaydedilir?</h2>'
        '<div class="grid-2">'
        f'{flow("Analist kontrolü (insan onayı 1)", "Panel · gün sayfası", approval["review"])}'
        f'{flow("İsteğe bağlı masa e-postası (insan onayı 2)", "Panel · /onay", approval["mail"])}'
        '</div>'
        '<p class="note-line">Akışlar yerel paneldeki kodu (<code>web/approvals.py</code>, gün sayfası karar '
        'formu) anlatır. Bu sentetik demoda kuyruk, karar günlüğü ve e-posta sunucusu yoktur.</p>'
        '<div class="panel-box"><h2>3. Yayımlanmış doğrulama kayıtları (commit etiketli)</h2>'
        '<div class="scroll"><table class="t ledger-table">'
        '<tr><th>Kontrol</th><th>Commit</th><th>Kapsam ve koşullar</th><th>Sonuç</th><th>Güncellik notu</th></tr>'
        f'{ledger_rows}</table></div></div>'
        '<div class="grid-2">'
        '<div class="panel-box"><h2>4. Ölçülmüş gecikme özeti</h2>'
        f'<p class="muted"><b>Ölçüm koşulu:</b> {_e(lat["condition"])}</p>'
        f'<table class="t"><tr><th>Aşama</th><th class="n">Süre</th></tr>{lat_rows}</table>'
        f'<p class="note-line"><b>{_e(lat["busy_day_estimate"]["label"])}:</b> '
        f'{_e(lat["busy_day_estimate"]["value"])} ({_e(lat["busy_day_estimate"]["badge"])}) — '
        f'{_e(lat["busy_day_estimate"]["note"])}</p></div>'
        '<div class="panel-box"><h2>5. Tek seferlik tarihsel kayma (drift) kontrolü</h2>'
        f'<dl class="meta"><dt>Tarih ve koşul</dt><dd>{_e(drift["date"])}</dd>'
        f'<dt>Taban anlaşma</dt><dd>{_e(drift["baseline_pct"])} ({drift["baseline_k"]}/{drift["baseline_n"]})</dd>'
        f'<dt>Yeni örneklem</dt><dd>{_e(drift["new_pct"])} ({drift["new_k"]}/{drift["new_n"]})</dd>'
        f'<dt>Eşik / Karar</dt><dd>{_e(drift["threshold"])} → <b>{_e(drift["decision"])}</b></dd></dl>'
        f'<p class="note-line">{_e(drift["limitation"])}</p>'
        '<h3>Dondurulmuş model sürümleri</h3>'
        f'<div class="scroll"><table class="t"><tr><th>Görev</th><th>Model</th><th>Sürüm</th><th>Kaynak</th></tr>'
        f'{model_rows}</table></div></div></div>'
        '<div class="panel-box"><h2>6. Ölçülmemiş operasyonel başlıklar ve sınırlar</h2>'
        f'<table class="t"><tr><th>Metrik</th><th>Durum</th></tr>{unmeasured_rows}</table>'
        f'<p class="note-line">{_e(ss["governance_limits_note"])}</p></div></section>'
    )
