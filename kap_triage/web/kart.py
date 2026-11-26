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
# card styles on top of the panel's CSS
CSS = (
    'textarea,input[name=link]{width:100%;box-sizing:border-box}'
    'dl{display:grid;grid-template-columns:max-content 1fr;gap:4px 16px}dd{margin:0}'
    '.ok{color:var(--green);font-weight:600}.note{opacity:.75;font-size:14px}'
    'p.flag{border-left:0;color:var(--red);font-weight:700}'
    '.lab-grid{display:grid;grid-template-columns:1fr 1fr;gap:16px;align-items:start;margin:16px 0}'
    '.lab-select-form{display:flex;flex-wrap:wrap;gap:8px;align-items:end;margin:10px 0 12px}'
    '.lab-select-form label{display:flex;flex-direction:column;gap:4px;font-size:.82rem;color:var(--muted);font-weight:600;flex:1 1 220px}'
    '.lab-select-form select{width:100%}'
    '.lab-actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px}'
    '.lab-actions button{margin-right:0}'
    '.card.unmatched{border-left:4px solid var(--amber)}'
    '@media (max-width:860px){.lab-grid{grid-template-columns:1fr}}'
    '@media (max-width:640px){dl{grid-template-columns:1fr}dt{font-weight:600;margin-top:4px}}'
)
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
    verify_step = f'Uyarı: {"; ".join(reasons)}' if data.get('needs_review') else 'Kod, çift okuma ve kaynakta uyarı yok'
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
    """Side-by-side prepared synthetic scenario card reusing Phase 2A's explainability & verification profile."""
    e = html.escape
    data = scenario['data']
    flag = bool(data.get('needs_review'))
    cls = ' flag' if flag else (' high' if scenario.get('importance', {}).get('level') == 'high' else '')
    parts = [
        f'<section class="card{cls}" id="analiz-sonuc">',
        '<div class="row-between">',
        f'<div><span class="ticker-pill">{e(scenario["code"])}</span> <b>{e(scenario["name"])}</b></div>',
        '<span class="badge high">Hazır senaryo · canlı LLM değil</span></div>',
        (
            '<p class="flag">KONTROL ET: ' + e('; '.join(reasons_tr(data))) + '</p>'
            if flag
            else '<p class="ok">Hazır senaryoda kayıtlı doğrulama uyarısı yok</p>'
        ),
        f'<div class="big-val{" red" if scenario["code"] == "SGL1" else ""}">{e(scenario["output_amount"])}</div>',
    ]
    if scenario.get('comparison'):
        cmp_html = ''.join(
            f'<div class="cmp-card"><small class="muted">{e(lbl)}</small><b class="{e(c)}">{e(val)}</b></div>'
            for lbl, val, c in scenario['comparison']
        )
        parts.append(f'<div class="cmp-grid">{cmp_html}</div>')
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
    parts.append('<dl>' + ''.join(f'<dt>{e(k)}</dt><dd>{e(str(v))}</dd>' for k, v in rows) + '</dl>')
    parts.append(f'<p class="muted">{e(scenario["note"])}</p>')
    parts.append(render_explanations([scenario_profile(scenario)]))
    parts.append(
        '<p class="note">Önceden kaydedilmiş sentetik senaryo çıktısıdır. Canlı RAG veya canlı LLM çağrısı yapılmadı.</p>'
        '</section>'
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
        'Kendi metninizi incelemek için soldaki <b>Canlı kart üret (yerel Ollama)</b> düğmesini kullanabilir '
        'veya kayıtlı bir sentetik senaryoyu geri yükleyebilirsiniz.</p>'
        f'{restore}</section>'
    )


def render_card_html(data, text, link=None):
    e = html.escape
    parts = ['<section class="card" id="analiz-sonuc">']
    sentence = None
    if data.get('needs_review'):
        parts.append('<p class="flag">KONTROL ET: ' + e('; '.join(reasons_tr(data))) + '</p>')
    else:
        parts.append('<p class="ok">Uyarı yok</p>')
    if RUN_ERROR in (data.get('needs_review_reasons') or []):
        parts.append(f'<p>Çıkarım başarısız ({e(str(data.get("error")))}). Ollama açık mı, model yüklü mü?</p>')
    else:
        parts.append('<dl>' + ''.join(f'<dt>{e(k)}</dt><dd>{e(str(v))}</dd>' for k, v in card_rows(data)) + '</dl>')
        sentence, spans = source_sentence(text, data.get('amount'))
        if sentence:
            parts.append(f'<p class="src"><b>Kaynak cümle:</b> {marked(sentence, spans)}</p>')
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
    parts.append(f'<p class="note">{e(NOTE)}</p></section>')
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


def render_body(text='', link='', card='', *, scenario=None, journey=''):
    """Side-by-side text analysis screen: selectable synthetic scenarios + live paste card + disclosure journey."""
    e = html.escape
    active = SCENARIO_BY_CODE.get(scenario) if isinstance(scenario, str) else scenario
    active_code = active['code'] if active else ''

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

    source_block = ''
    if active:
        source_block = (
            '<div style="margin:10px 0 12px"><div class="muted" style="margin-bottom:6px">'
            '<b>Örnek kaynak metni</b> (tutar ve risk cümlesi işaretli)</div>'
            f'<div class="src-doc">{highlight_scenario_source(active)}</div></div>'
        )
    hidden_sc = f'<input type="hidden" name="scenario" value="{e(active_code)}">' if active_code else ''
    restore_btn = (
        f'<a class="btn-sec" href="/kart?senaryo={e(active_code)}">Örnek metni geri yükle</a>' if active_code else ''
    )

    right_panel = (
        card
        if card
        else (
            '<div class="empty-box">Soldan bir sentetik senaryo seçin veya kendi KAP metninizi yapıştırıp '
            'analiz düğmesine basın. Çıkarılan alanlar, kaynak kanıtı ve doğrulama profili burada gösterilir.</div>'
        )
    )
    journey_html = (
        journey
        if journey
        else render_journey(
            DEFAULT_JOURNEY_STEPS,
            caption='Mimari akış özetidir. Bir hazır senaryo seçtiğinizde veya canlı kart ürettiğinizde ilgili bildirimin adımları gösterilir.',
        )
    )

    return (
        '<section class="chat-intro"><div class="eyebrow">Metin analizi · kaynak ve doğrulama</div>'
        '<h1>KAP bildirim kartı ve metin analizi</h1>'
        '<p>Sentetik bildirim senaryolarında kaynak metin ile çıkarılan alanları yan yana inceleyin ya da '
        'kap.org.tr\'den bir "Yeni İş İlişkisi" metnini yerel Ollama ile analiz edin. Metin dışarı gönderilmez '
        've diske yazılmaz.</p></section>'
        '<div class="panel-box">'
        '<div class="row-between"><h2>Hazır sentetik bildirim örnekleri</h2>'
        '<span class="badge high">Hazır senaryolar · modelsiz önizleme</span></div>'
        '<form class="lab-select-form" method="get" action="/kart">'
        f'<label>Örnek senaryo<select name="senaryo">{options}</select></label>'
        '<button type="submit">Örneği yükle</button></form>'
        f'<div class="quick-links">{scenario_pills}</div>'
        f'<div class="muted" style="margin-top:8px">Canlı test metinleri (yerel Ollama için):</div>'
        f'<div class="quick-links">{ex}</div></div>'
        '<div class="lab-grid">'
        '<article class="panel-box feature"><h2>1. Kaynak bildirim ve metin</h2>'
        f'{source_block}'
        '<form method="post" action="/kart">'
        f'{hidden_sc}'
        f'<label class="muted" for="kart-text">Bildirim metni</label>'
        f'<textarea id="kart-text" name="text" rows="10" maxlength="{MAX_CHARS}" required>{e(text)}</textarea>'
        f'<p><input name="link" placeholder="KAP linki (isteğe bağlı, https://www.kap.org.tr/...)" value="{e(link)}"></p>'
        '<div class="lab-actions">'
        '<button type="submit" name="mode" value="scenario">Hazır senaryoyu incele</button>'
        '<button type="submit" name="mode" value="live" class="btn-sec">Canlı kart üret (yerel Ollama)</button>'
        f'{restore_btn}</div></form>'
        '<p class="note-line">Hazır senaryo modu yalnızca kayıtlı sentetik metinler için belgelenmiş çıktıyı gösterir; '
        'değiştirilmiş veya yeni metinler için sahte analiz sonucu üretmez. Canlı analiz yerel Ollama ile yaklaşık 30-60 sn sürer.</p>'
        '</article>'
        f'<article class="panel-box"><h2>2. Çıkarılan alanlar ve doğrulama</h2>{right_panel}</article>'
        '</div>'
        f'<section class="panel-box">{journey_html}</section>'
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
