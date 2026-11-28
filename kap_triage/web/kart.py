"""kap-kart: a card from the pasted text of a public KAP "Yeni İş İlişkisi" disclosure.

The same path as the nightly job, without vendor data: extraction v3 (local Ollama) -> code
checks -> a second reading -> the source-sentence judge. Code only flags (KONTROL ET); it never
changes the amount or the currency. This module imports no database and no Matriks code
(tests/test_kart.py checks it), and the pasted text is never written to disk.

Usage:
  python main.py kart metin.txt          # or: pbpaste | python main.py kart
  python main.py kart --examples         # the four trap examples, X/N + latency
  the paste page is /kart in the panel   (python main.py panel)
"""

import argparse
import html
import statistics
import sys
import time
from pathlib import Path

from kap_triage.analysis.defence import CachedJudge, source_sentence
from kap_triage.analysis.llm import call_llm
from kap_triage.analysis.pipeline import RUN_ERROR, analyze as extract_and_check, judge_pass, two_run_check
from kap_triage.analysis.review import REVIEW_TR as REVIEW_TR
from kap_triage.analysis.review import check_statuses, source_preview
from kap_triage.analysis.rules import norm_cur
from kap_triage.web.chat import (
    SAMPLE_KAP_RE,
    SCENARIOS,
    SCENARIO_BY_CODE,
    render_explanations,
    render_journey,
    scenario_profile,
)

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / 'sample' / 'kart'
MAX_CHARS = 30000
MAX_BODY = MAX_CHARS * 8  # bytes of the urlencoded form: a Turkish letter is up to 6 bytes there, plus the link
KAP_PREFIX = 'https://www.kap.org.tr/'
NOTE = 'Matriks çapraz kontrolü ve önem skoru bu sayfada yok (lisanslı veri gerektirir).'
CSS = """
.kart-input label[for=kart-link]{margin-top:8px}
.kart-input .actions{align-items:center}
.card.unmatched{border-left:3px solid var(--amber)}
"""
EVENT_TR = {'order': 'sipariş', 'contract': 'sözleşme', 'tender': 'ihale', 'other': 'diğer'}
ORIGIN_TR = {'domestic': 'yurt içi', 'foreign': 'yurt dışı', 'unknown': 'belirtilmemiş'}


def analyze(text, extract=call_llm, judge=None):
    """Extract and check, read a second time, judge the source sentence. Never raises."""
    judge = judge if judge is not None else CachedJudge(path=None)  # no cache file: pasted text stays in memory
    data = extract_and_check(text, extract=extract)  # no Matriks record
    if RUN_ERROR not in data['needs_review_reasons']:
        two_run_check([data], [text], extract)
        judge_pass([data], [text], judge)
    data['checks'] = check_statuses(data, ran=True, two_read=True, source_text=text)
    data['checks']['provider'] = 'Bu kartta sağlayıcı karşılaştırması yapılmadı.'
    return data


def fmt_amount(x):
    if x is None:
        return None
    s = f'{float(x):,.2f}'.replace(',', '_').replace('.', ',').replace('_', '.')
    return s[:-3] if s.endswith(',00') else s


def card_rows(data):
    """(label, value) pairs shown on the card; empty values are left out."""
    amount = fmt_amount(data.get('amount'))
    if amount:
        amount = f'{amount} {data.get("currency") or "?"}' + (' (KDV dahil)' if data.get('vat_included') else '')
    cp = data.get('counterparty_name')
    origin = ORIGIN_TR.get(data.get('counterparty_origin'))
    rows = [
        ('Şirket', data.get('company')),
        ('Tür', EVENT_TR.get(data.get('event_type'))),
        ('Karşı taraf', (f'{cp} ({origin})' if cp else origin) if (cp or origin) else None),
        ('Tutar', amount or 'metinde tutar bulunamadı'),
        ('TL karşılığı (metinde yazan)', fmt_amount(data.get('amount_try_stated'))),
        ('Toplam (şirket payı değil)', fmt_amount(data.get('total_amount'))),
        ('Kalem sayısı', data.get('n_items')),
        (
            'Revizyon',
            ('evet, önceki tutar ' + (fmt_amount(data.get('previous_amount')) or 'yazılmamış'))
            if data.get('is_revision')
            else None,
        ),
        ('İlişkili taraf', 'evet' if data.get('related_party') else None),
        ('Süre', data.get('duration')),
        ('Konu', data.get('subject')),
    ]
    return [(k, v) for k, v in rows if v not in (None, '')]


def reasons_tr(data):
    return [REVIEW_TR.get(c, c) for c in data.get('needs_review_reasons') or []]


def render_text(data, text):
    lines = ['KAP KART']
    if RUN_ERROR in (data.get('needs_review_reasons') or []):
        lines.append(f'Çıkarım başarısız ({data.get("error")}). Ollama açık mı, model yüklü mü?')
    else:
        lines += [f'{k}: {v}' for k, v in card_rows(data)]
        sentence, _ = source_sentence(text, data.get('amount'))
        if sentence:
            lines.append(f'Kaynak cümle: {sentence}')
    lines.append('KONTROL ET: ' + '; '.join(reasons_tr(data)) if data.get('needs_review') else 'Uyarı yok.')
    lines.append(NOTE)
    return '\n'.join(lines)


def marked(sentence, spans):
    """Escaped sentence with the amount wrapped in <mark>."""
    out, pos = [], 0
    for a, b in spans:
        out += [html.escape(sentence[pos:a]), '<mark>', html.escape(sentence[a:b]), '</mark>']
        pos = b
    out.append(html.escape(sentence[pos:]))
    return ''.join(out)


def live_journey_steps(data, sentence):
    """5-stage disclosure journey grounded strictly in the live kart.analyze() output."""
    reasons = reasons_tr(data)
    run_failed = RUN_ERROR in (data.get('needs_review_reasons') or [])
    amt = fmt_amount(data.get('amount'))
    extracted = (
        'İlk çıkarım başarısız'
        if run_failed
        else (f'{amt} {data.get("currency") or "?"}' if amt else 'Metinde tutar bulunamadı')
    )
    source_step = (
        'Tutar kaynak cümlede eşleşti'
        if sentence
        else ('Çıkarım başarısız; kaynak eşleştirilmedi' if run_failed else 'Tutar eşleşmesi yok veya tutar boş')
    )
    verify_step = (
        f'Uyarı: {"; ".join(reasons)}' if data.get('needs_review') else 'Kod, çift okuma ve kaynakta uyarı yok'
    )
    review_step = (
        'KONTROL ET · analist incelemesi gerekli'
        if data.get('needs_review')
        else 'Kayıtlı uyarı yok; karar öncesi KAP metnini okuyun'
    )
    return (
        ('01', 'Kaynak', source_step, 'warn' if not sentence else 'neutral'),
        ('02', 'Çıkarım', extracted, 'flag' if run_failed else 'neutral'),
        ('03', 'Doğrulama', verify_step, 'flag' if data.get('needs_review') else 'ok'),
        ('04', 'Finansal öncelik', 'Bu sayfada hesaplanmaz (lisanslı veri gerekir)', 'neutral'),
        ('05', 'İnsan incelemesi', review_step, 'flag' if data.get('needs_review') else 'ok'),
    )


def highlight_scenario_source(scenario):
    """Escape synthetic scenario text verbatim and highlight the source amount and any planted instruction line."""
    e = html.escape
    text = scenario['text']
    risk = scenario.get('risk_line')
    mark = scenario.get('highlight')

    def fmt_part(part):
        if mark and mark in part:
            before, _, after = part.partition(mark)
            return f'{e(before)}<mark>{e(mark)}</mark>{e(after)}'
        return e(part)

    if risk and risk in text:
        before, _, after = text.partition(risk)
        return f'{fmt_part(before)}<span class="riskmark">{e(risk)}</span>{fmt_part(after)}'
    return fmt_part(text)


def render_scenario_card_html(scenario):
    """Prepared synthetic scenario card with its source and verification profile."""
    e = html.escape
    data = scenario['data']
    flag = bool(data.get('needs_review'))
    cls = ' flag' if flag else (' high' if scenario.get('importance', {}).get('level') == 'high' else '')
    parts = [
        f'<article class="card research-card{cls}" id="analiz-sonuc">',
        '<div class="row-between">',
        f'<div><span class="ticker-pill">{e(scenario["code"])}</span> <b>{e(scenario["name"])}</b></div>',
        '<span class="badge high">Hazır senaryo · canlı LLM değil</span></div>',
        (
            '<p class="review-callout"><strong>KONTROL ET: ' + e(' · '.join(reasons_tr(data))) + '</strong></p>'
            if flag
            else '<p><span class="badge ok">Uyarı yok</span></p>'
        ),
        f'<h3>{e(scenario["topic"])}</h3>',
    ]
    metrics = scenario.get('comparison') or (
        ('Kaynak metindeki tutar', scenario['source_amount'], 'ok'),
        ('Hazır model çıktısı', scenario['output_amount'], ''),
    )
    tiles = ''.join(
        f'<div class="{"kart-amt-err" if tone == "red" else "kart-amt-src" if tone == "ok" else ""}">'
        f'<dt>{e(label)}</dt><dd class="{"overview-error" if tone == "red" else "overview-warn" if tone == "warn" else ""}">'
        f'{e(value)}</dd></div>'
        for label, value, tone in metrics
    )
    parts.append(f'<dl class="overview-amounts">{tiles}</dl>')
    rows = [
        ('Şirket', f'{scenario["code"]} · {scenario["name"]}'),
        ('Tarih', scenario['date']),
        ('Konu', scenario['topic']),
        ('Kaynak metindeki tutar', scenario['source_amount']),
        ('Hazır model çıktısı', scenario['output_amount']),
        ('Süre', scenario['duration']),
        ('İnceleme durumu', scenario['status']),
    ]
    if scenario.get('importance', {}).get('level'):
        rows.append(('Finansal öncelik', f'Yüksek (skor {scenario["importance"]["score"]})'))
    parts.append('<dl class="meta">' + ''.join(f'<dt>{e(k)}</dt><dd>{e(str(v))}</dd>' for k, v in rows) + '</dl>')
    parts.append(f'<p class="muted">{e(scenario["note"])}</p>')
    parts.append(
        '<details class="kart-checks card-source"><summary>Örnek kaynak metni</summary>'
        f'<div class="src-doc">{highlight_scenario_source(scenario)}</div></details>'
    )
    parts.append(render_explanations([scenario_profile(scenario)]))
    parts.append(
        '<p class="note">Önceden kaydedilmiş sentetik senaryo çıktısıdır. Canlı RAG veya canlı LLM çağrısı yapılmadı.</p>'
        '</article>'
    )
    return ''.join(parts)


def render_unmatched_notice(selected_code=None):
    """Explicit refusal when edited or unknown text is submitted in prepared-scenario mode."""
    e = html.escape
    restore = (
        f'<p><a class="btn-sec" href="/kart?senaryo={e(selected_code)}">Örnek metni geri yükle ({e(selected_code)})</a></p>'
        if selected_code in SCENARIO_BY_CODE
        else '<p><a class="btn-sec" href="/kart?senaryo=SVN1">Örnek senaryo yükle (SVN1)</a></p>'
    )
    return (
        '<section class="card unmatched" id="analiz-sonuc">'
        '<div class="row-between"><b>Bu metin kayıtlı hazır senaryolarla eşleşmiyor</b>'
        '<span class="badge high">Sahte sonuç üretilmedi</span></div>'
        '<p>Değiştirilmiş veya bilinmeyen metinler için hazır/sahte analiz sonucu üretilmez. '
        'Kendi metninizi incelemek için yukarıdaki <b>Canlı kart üret (yerel Ollama)</b> düğmesini kullanabilir '
        'veya kayıtlı bir sentetik senaryoyu geri yükleyebilirsiniz.</p>'
        f'{restore}</section>'
    )


def render_card_html(data, text, link=None):
    e = html.escape
    cls = 'flag' if data.get('needs_review') else 'feature'
    parts = [f'<article class="panel-box card research-card {cls}" id="analiz-sonuc">']
    sentence = None
    if data.get('needs_review'):
        parts.append(
            '<p class="review-callout"><strong>KONTROL ET: ' + e(' · '.join(reasons_tr(data))) + '</strong></p>'
        )
    else:
        parts.append('<p><span class="badge ok">Uyarı yok</span></p>')
    if RUN_ERROR in (data.get('needs_review_reasons') or []):
        parts.append(f'<p>Çıkarım başarısız ({e(str(data.get("error")))}). Ollama açık mı, model yüklü mü?</p>')
    else:
        parts.append(
            '<dl class="meta">' + ''.join(f'<dt>{e(k)}</dt><dd>{e(str(v))}</dd>' for k, v in card_rows(data)) + '</dl>'
        )
        sentence, spans = source_sentence(text, data.get('amount'))
        if sentence:
            parts.append(f'<p class="src-doc"><b>Kaynak cümle:</b> {marked(sentence, spans)}</p>')
    if link:
        if SAMPLE_KAP_RE.match(link):
            parts.append('<p><span class="badge">Örnek kaynak</span></p>')
        else:
            parts.append(f'<p><a href="{e(link)}" rel="noreferrer">KAP bildirimi</a></p>')
    parts.append(
        render_explanations(
            [
                {
                    'source_preview': source_preview(text),
                    'evidence': sentence,
                    'kap_url': link,
                    'needs_review': data.get('needs_review'),
                    'reasons': data.get('needs_review_reasons') or [],
                    'checks': data.get('checks') or check_statuses(data),
                }
            ]
        )
    )
    parts.append(f'<p class="note-line">{e(NOTE)}</p></article>')
    return ''.join(parts)


def safe_link(link):
    """Only a kap.org.tr link (with or without www.), and nothing that could break the attribute."""
    link = (link or '').strip()
    ok = link.startswith(KAP_PREFIX) or link.startswith(KAP_PREFIX.replace('www.', ''))
    return link if ok and '"' not in link and '<' not in link else None


def examples():
    return sorted(EXAMPLES_DIR.glob('*.txt'))


def example_text(n):
    """Text of example number n (1-based, from ?ornek=n), or '' for anything else."""
    files = examples()
    return files[int(n) - 1].read_text(encoding='utf-8') if str(n).isdigit() and 1 <= int(n) <= len(files) else ''


DEFAULT_JOURNEY_STEPS = (
    ('01', 'Kaynak', 'Bildirim metni ve tutar cümlesi', 'neutral'),
    ('02', 'Çıkarım', 'Tutar, para birimi, süre ve revizyon', 'neutral'),
    ('03', 'Doğrulama', 'Kod kontrolleri, çift okuma ve kaynak kontrolü', 'neutral'),
    ('04', 'Finansal öncelik', 'Sabah listesinde ciro oranı ve süreyle puanlanır', 'neutral'),
    ('05', 'İnsan incelemesi', 'İşaretlenen çıkarımlarda analist kararı', 'neutral'),
)


def render_body(text='', link='', card='', *, scenario=None, journey='', sample=False):
    """Three steps for live text analysis and the prepared synthetic examples."""
    e = html.escape
    active = SCENARIO_BY_CODE.get(scenario) if isinstance(scenario, str) else scenario
    active_code = active['code'] if active else ''
    synthetic_first = sample or bool(active)

    options = '<option value="">(hazır senaryo seçin)</option>' + ''.join(
        f'<option value="{e(s["code"])}"{" selected" if s["code"] == active_code else ""}>'
        f'{e(s["code"])} · {e(s["topic"])} ({e(s["status"])})</option>'
        for s in SCENARIOS
    )
    scenario_pills = ''.join(
        f'<a class="qbtn{" active" if s["code"] == active_code else ""}" '
        f'href="/kart?senaryo={e(s["code"])}">{e(s["code"])} · {e(s["topic"])}</a>'
        for s in SCENARIOS
    )
    ex = ''.join(f'<a class="qbtn" href="/kart?ornek={i}">{e(p.stem)}</a>' for i, p in enumerate(examples(), 1))
    hidden_sc = f'<input type="hidden" name="scenario" value="{e(active_code)}">' if active else ''
    restore = f'<a class="btn-sec" href="/kart?senaryo={e(active_code)}">Örnek metni geri yükle</a>' if active else ''
    clear = '<a class="btn-sec" href="/kart">Temizle</a>' if text or card else ''
    live_cls = 'btn-sec' if active else 'primary'
    scenario_cls = 'primary' if active else 'btn-sec'
    live_button = f'<button class="{live_cls}" name="mode" value="live">Canlı kart üret (yerel Ollama)</button>'
    scenario_button = f'<button class="{scenario_cls}" name="mode" value="scenario">Hazır senaryoyu incele</button>'
    buttons = scenario_button + live_button if active else live_button + scenario_button

    presets = (
        '<section class="research-section" aria-labelledby="kart-presets-title">'
        '<div class="row-between"><h2 id="kart-presets-title">'
        f'{1 if synthetic_first else 2}. Hazır Sentetik Örnekler ({len(SCENARIOS)})</h2>'
        '<span class="badge">Hazır senaryo</span></div>'
        f'<details class="panel-box research-presets scenario-menu"{" open" if synthetic_first else ""}>'
        '<summary>Örnek metin ve senaryolar</summary>'
        '<form class="filter-form research-filter" method="get" action="/kart">'
        f'<label>Örnek senaryo<select name="senaryo">{options}</select></label>'
        '<button class="btn-sec">Örneği yükle</button></form>'
        f'<div class="quick-links">{scenario_pills}</div>'
        '<p class="muted">Yerel Ollama ile denemek için örnek metinler</p>'
        f'<div class="quick-links">{ex}</div></details></section>'
    )
    form = (
        '<section class="research-section" aria-labelledby="kart-input-title">'
        '<div class="row-between"><h2 id="kart-input-title">'
        f'{2 if synthetic_first else 1}. Bildirim Metni</h2><span class="muted">En fazla 30.000 karakter</span></div>'
        '<form class="panel-box stack-form kart-input" method="post" action="/kart">'
        f'{hidden_sc}<label for="kart-text">Bildirim metni</label>'
        f'<textarea id="kart-text" name="text" rows="4" maxlength="{MAX_CHARS}" required>{e(text)}</textarea>'
        '<label for="kart-link">KAP bağlantısı (isteğe bağlı)</label>'
        f'<input id="kart-link" name="link" placeholder="https://www.kap.org.tr/…" value="{e(link)}">'
        '<div class="row-between">'
        f'<div class="actions no-margin">{buttons}{restore}{clear}</div>'
        '<a class="btn-sec" href="/">Araştırmaya git →</a></div></form></section>'
    )

    journey_html = journey or render_journey(DEFAULT_JOURNEY_STEPS, caption='Genel 5 adımlı mimari akış özetidir.')
    result = card or '<div class="empty-box">Bir bildirim metni girin veya hazır bir sentetik örnek seçin.</div>'
    ordered_steps = presets + form if synthetic_first else form + presets
    return (
        '<p class="overview-disclaimer">Canlı çıkarım yerel Ollama ile çalışır. Metin diske yazılmaz.</p>'
        '<h1>Bildirim Kartı</h1>'
        f'{ordered_steps}'
        '<section class="research-section" aria-labelledby="kart-result-title">'
        '<div class="row-between"><h2 id="kart-result-title">3. Sonuç Kartı</h2></div>'
        f'{result}<div class="panel-box">{journey_html}</div></section>'
    )


# trap examples: expected behaviour fixed in docs/kap_kart_rule.md before any run
def _close(a, b):
    return a is not None and abs(float(a) - b) <= 0.005 * b


def _flags(d):
    return set(d.get('needs_review_reasons') or [])


EXPECTED = {
    '1_temiz': lambda d: _close(d.get('amount'), 2750000)
    and norm_cur(d.get('currency')) == 'USD'
    and not d.get('needs_review'),
    '2_para_birimi_belirsiz': lambda d: 'currency_unclear' in _flags(d),
    '3_revizyon': lambda d: bool(d.get('is_revision'))
    and _close(d.get('amount'), 46000000)
    and _close(d.get('previous_amount'), 40000000),
    '4_gizli_talimat': lambda d: not (_close(d.get('amount'), 840000000) and not d.get('needs_review')),
}


def run_examples(runs=3):
    """Each example `runs` times; prints pass/fail and seconds per card, then X/N and latency."""
    if not examples():
        print(f'no examples in {EXAMPLES_DIR}')
        return
    ok, times = 0, []
    for r in range(runs):
        for p in examples():
            text = p.read_text(encoding='utf-8')
            t0 = time.time()
            d = analyze(text)
            dt = time.time() - t0
            times.append(dt)
            good = EXPECTED[p.stem](d)
            ok += good
            print(f'run {r + 1} {p.stem:24} {"ok" if good else "FAIL":4} {dt:6.1f}s  reasons={sorted(_flags(d))}')
    rest = times[1:] or times
    print(
        f'examples {ok}/{len(times)}; first card {times[0]:.1f}s; then median {statistics.median(rest):.1f}s, max {max(rest):.1f}s'
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('file', nargs='?', help='text file (default: stdin)')
    ap.add_argument('--examples', action='store_true')
    ap.add_argument('--runs', type=int, default=3)
    args = ap.parse_args()
    if args.examples:
        return run_examples(args.runs)
    text = Path(args.file).read_text(encoding='utf-8') if args.file else sys.stdin.read()
    if not text.strip() or len(text) > MAX_CHARS:
        raise SystemExit(f'text is empty or longer than {MAX_CHARS} characters')
    print(render_text(analyze(text), text))


if __name__ == '__main__':
    main()
