"""Data governance and system verification page (/sistem — "Veri Yönetimi ve Sistem Doğrulaması").

Pure server-rendered HTML + inline SVG (zero JavaScript, strict CSP). Never reads runtime data/
files, never opens DuckDB, and never makes live Ollama or external network calls during render.
Strictly separates configured model settings, recorded provenance contracts, live-verified identity
(unverified without live calls), historical commit-tagged verification records, and synthetic demo mode.
"""

import hashlib
import html

from kap_triage.analysis import llm
from kap_triage.web import system_data as SD

e = lambda x: html.escape('' if x is None else str(x))


def prompt_sha256():
    """SHA-256 of the packaged extraction prompt_v3.txt (in-memory package source only, zero data/ reads)."""
    return hashlib.sha256(llm.PROMPT.encode('utf-8')).hexdigest()


def correction_prompt_sha256():
    return hashlib.sha256(llm.CORRECTION_PROMPT.encode('utf-8')).hexdigest()


def runtime_snapshot(*, sample_mode=False, window_guard=True, in_window=False):
    """Safe in-memory runtime metadata only — never touches data/, DuckDB, SQLite, or Ollama."""
    return {
        'mode_label': 'Sentetik demo modu' if sample_mode else 'Yerel çalışma modu',
        'mode_detail': (
            'Uydurma örnek verilerle çalışan yerel demo; canlı toplama ve canlı model kimliği bağlı değildir.'
            if sample_mode
            else 'Yerel panel oturumu; bu ekran gerçek veri dosyalarını okumaz ve canlı servis çağrısı yapmaz.'
        ),
        'sample_mode': bool(sample_mode),
        'window_guard': bool(window_guard),
        'in_window': bool(in_window),
        'configured_model': llm.MODEL,
        'prompt_version': llm.PROMPT_VERSION,
        'prompt_sha256': prompt_sha256(),
        'correction_sha256': correction_prompt_sha256(),
    }


def _details_table(head, rows, summary='Teknik ayrıntı tablosu', note=''):
    th = ''.join(f'<th>{e(h)}</th>' for h in head)
    tr = ''.join('<tr>' + ''.join(f'<td>{e(c)}</td>' for c in r) + '</tr>' for r in rows)
    extra = f'<p class="sys-note">{e(note)}</p>' if note else ''
    return (
        f'<details class="sys-details"><summary>{e(summary)}</summary>'
        f'<div class="sys-table-wrap"><table class="t"><thead><tr>{th}</tr></thead>'
        f'<tbody>{tr}</tbody></table></div>{extra}</details>'
    )


# --- SVG 1: 6-Stage Visual Data Pipeline -------------------------------------


def render_pipeline_svg():
    w, h = 1020, 208
    layers = SD.PIPELINE_LAYERS
    box_w, box_h, gap, x0, y0 = 148, 114, 20, 16, 24
    svg = [
        f'<svg class="sys-svg" viewBox="0 0 {w} {h}" role="img" '
        'aria-label="Veri işleme hattı: Toplama, Depolama, Çıkarım ve Savunma, Önceliklendirme, Mühür ve Panel, Denetim ve İletim">'
    ]
    for i, layer in enumerate(layers):
        x = x0 + i * (box_w + gap)
        accent = i in (2, 4)
        stroke = 'var(--accent)' if accent else 'var(--line)'
        top_fill = 'var(--accent)' if accent else 'var(--muted)'
        svg.append(
            f'<g><title>{e(layer["num"])} {e(layer["title"])}: {e(layer["boundary"])}</title>'
            f'<rect x="{x}" y="{y0}" width="{box_w}" height="{box_h}" rx="7" '
            f'style="fill:var(--bg);stroke:{stroke};stroke-width:{"1.8" if accent else "1.2"}"/>'
            f'<rect x="{x}" y="{y0}" width="{box_w}" height="5" rx="2" style="fill:{top_fill};opacity:{"1" if accent else ".55"}"/>'
            f'<text x="{x + 11}" y="{y0 + 24}" class="sys-num">{e(layer["num"])}</text>'
            f'<text x="{x + 11}" y="{y0 + 44}" class="sys-title">{e(layer["title"])}</text>'
            f'<text x="{x + 11}" y="{y0 + 68}" class="sys-sub">{e(layer["short"][0])}</text>'
            f'<text x="{x + 11}" y="{y0 + 86}" class="sys-sub">{e(layer["short"][1])}</text>'
            '</g>'
        )
        if i < len(layers) - 1:
            ax1 = x + box_w + 3
            ax2 = x + box_w + gap - 3
            ay = y0 + box_h / 2
            svg.append(
                f'<line x1="{ax1}" y1="{ay:.1f}" x2="{ax2 - 4}" y2="{ay:.1f}" '
                'style="stroke:var(--muted);stroke-width:1.6"/>'
                f'<polygon points="{ax2},{ay:.1f} {ax2 - 6},{ay - 4:.1f} {ax2 - 6},{ay + 4:.1f}" '
                'style="fill:var(--muted)"/>'
            )
    svg.append(
        f'<rect x="16" y="156" width="{w - 32}" height="34" rx="5" '
        'style="fill:var(--q);stroke:var(--line);stroke-width:1"/>'
        f'<text x="{w / 2:.1f}" y="177" text-anchor="middle" class="sys-foot">'
        'Mimari sözleşme: Ham lisanslı veri yerel dizinde kalır · Kod kontrolleri ve savunma tutarı değiştirmez, yalnız bayrak ekler.'
        '</text></svg>'
    )
    return ''.join(svg)


# --- SVG 2: Storage Topology & Lock Isolation --------------------------------


def render_storage_svg():
    w, h = 990, 220
    cols = (
        (
            'DuckDB · kap.duckdb',
            'Tek yazıcı: gece toplama (23:43)',
            ('new_business (PK: url · 13 sütun)', 'disclosures (PK: news_id · 10 sütun)', 'daily_bars (PK: symbol, date)', 'symbol_sectors (PK: symbol)'),
            'Panel: read_only (23:40–23:50 kapalı)',
            True,
        ),
        (
            'SQLite · Onay ve Durum',
            'DuckDB kilidinden tamamen bağımsız',
            ('mail_queue.sqlite (PRAGMA user_version=1)', 'requests(day, desk) + decisions günlüğü', 'final_decision kısmi benzersiz indeks', 'mail_checkpoints.sqlite (LangGraph SqliteSaver)'),
            'BEGIN IMMEDIATE işlem serileştirmesi',
            False,
        ),
        (
            'Yerel Dosyalar · KAP_DATA_DIR',
            'Panel yazması yalnız review_log ve watchlist',
            ('morning_<gün>.jsonl ve .md (sabah listesi)', 'review_log.jsonl (ekleme-tabanlı kararlar)', 'seals/<gün>.json + seal_log.jsonl (SHA-256)', 'rag_index.npz · clusters.json · last_pull.txt'),
            'SHA-256: değişiklik tespiti (değişmezlik değil)',
            False,
        ),
    )
    box_w, box_h, gap, x0, y0 = 306, 186, 20, 16, 16
    svg = [
        f'<svg class="sys-svg" viewBox="0 0 {w} {h}" role="img" '
        'aria-label="Depolama topolojisi: DuckDB tek yazıcı, SQLite onay kuyruğu ve yerel KAP_DATA_DIR dosyaları">'
    ]
    for i, (title, sub, lines, foot, accent) in enumerate(cols):
        x = x0 + i * (box_w + gap)
        stroke = 'var(--accent)' if accent else 'var(--line)'
        svg.append(
            f'<rect x="{x}" y="{y0}" width="{box_w}" height="{box_h}" rx="7" '
            f'style="fill:var(--bg);stroke:{stroke};stroke-width:{"1.8" if accent else "1.2"}"/>'
            f'<text x="{x + 14}" y="{y0 + 26}" class="sys-title">{e(title)}</text>'
            f'<text x="{x + 14}" y="{y0 + 44}" class="sys-num">{e(sub)}</text>'
            f'<line x1="{x + 14}" y1="{y0 + 54}" x2="{x + box_w - 14}" y2="{y0 + 54}" style="stroke:var(--line);stroke-width:1"/>'
        )
        for j, line in enumerate(lines):
            svg.append(f'<text x="{x + 14}" y="{y0 + 75 + j * 20}" class="sys-sub">• {e(line)}</text>')
        svg.append(
            f'<rect x="{x + 12}" y="{y0 + box_h - 32}" width="{box_w - 24}" height="22" rx="4" style="fill:var(--q)"/>'
            f'<text x="{x + box_w / 2:.1f}" y="{y0 + box_h - 17}" text-anchor="middle" class="sys-pill-txt">{e(foot)}</text>'
        )
    svg.append('</svg>')
    return ''.join(svg)


# --- SVG 3: Nightly Collection & Morning Schedule Timeline -------------------


def render_schedule_svg():
    w, h = 960, 178
    nodes = (
        (110, '23:40', 'Pencere açılır', 'DB GET -> 503', 'var(--amber)'),
        (292, '23:43', 'launchd nightly', 'pull_guard + collector', 'var(--accent)'),
        (495, '23:45+', 'Çıkarım + mühür', 'TWO_RUN · SHA-256 · ntfy', 'var(--accent)'),
        (685, '07:30', 'n8n masa iletimi', 'isteğe bağlı · Mailpit', 'var(--muted)'),
        (855, '<10:00', 'Sabah incelemesi', '/genel · /day · /onay', 'var(--green)'),
    )
    ay = 72
    svg = [
        f'<svg class="sys-svg" viewBox="0 0 {w} {h}" role="img" '
        'aria-label="Gece toplama ve sabah önceliklendirme zaman çizelgesi: 23:40 pencere, 23:43 toplama, 23:45 çıkarım ve mühürleme, 07:30 masa iletimi, 10:00 öncesi inceleme">'
        # Shaded night-window band (wide enough for both 23:40 and 23:43 labels with comfortable margins)
        '<rect x="42" y="20" width="328" height="136" rx="6" style="fill:var(--tint-red);stroke:var(--amber);stroke-width:1;stroke-dasharray:4 3"/>'
        '<text x="206" y="38" text-anchor="middle" class="sys-num">GECE KİLİT PENCERESİ (23:40–23:50)</text>'
        f'<line x1="65" y1="{ay}" x2="900" y2="{ay}" style="stroke:var(--line);stroke-width:2.5"/>'
    ]
    for x, t_lbl, title, sub, colour in nodes:
        svg.append(
            f'<g><title>{e(t_lbl)} — {e(title)}: {e(sub)}</title>'
            f'<circle cx="{x}" cy="{ay}" r="8" style="fill:{colour};stroke:var(--surface);stroke-width:2.5"/>'
            f'<text x="{x}" y="{ay - 15}" text-anchor="middle" class="sys-title">{e(t_lbl)}</text>'
            f'<text x="{x}" y="{ay + 28}" text-anchor="middle" class="sys-lbl">{e(title)}</text>'
            f'<text x="{x}" y="{ay + 46}" text-anchor="middle" class="sys-sub">{e(sub)}</text></g>'
        )
    svg.append('</svg>')
    return ''.join(svg)


# --- SVG 4: Measured Latency Horizontal Bars ---------------------------------


def render_latency_svg():
    bars = SD.MEASURED_LATENCY['bars']
    width, left, right_pad, vmax = 660, 310, 112, 35.0
    row_h, bar_h = 26, 13
    h = row_h * len(bars) + 40
    svg = [
        f'<svg class="sys-svg" viewBox="0 0 {width} {h}" role="img" '
        'aria-label="Ölçülmüş yerel gecikme süreleri (saniye, tek Apple Silicon Mac)">'
    ]
    for tick in range(0, 36, 5):
        x = left + (tick / vmax) * (width - left - right_pad)
        svg.append(
            f'<line x1="{x:.1f}" x2="{x:.1f}" y1="6" y2="{h - 30}" class="sys-grid"/>'
            f'<text x="{x:.1f}" y="{h - 15}" text-anchor="middle" class="sys-axis">{tick} sn</text>'
        )
    for i, b in enumerate(bars):
        yy = 10 + i * row_h
        hi = b['highlight']
        colour = 'var(--accent)' if hi else 'var(--muted)'
        end = left + (b['sec'] / vmax) * (width - left - right_pad)
        bar_w = max(end - left, 2.5) if b['sec'] > 0 else 0
        svg.append(
            f'<g><title>{e(b["label"])}: {e(b["text"])}</title>'
            f'<text x="{left - 10}" y="{yy + bar_h - 2}" text-anchor="end" class="sys-lbl{" sys-strong" if hi else ""}">'
            f'{e(b["label"])}</text>'
            f'<rect x="{left}" y="{yy}" width="{bar_w:.1f}" height="{bar_h}" rx="3" '
            f'style="fill:{colour};opacity:{"1" if hi else ".68"}"/>'
            f'<text x="{left + bar_w + 7:.1f}" y="{yy + bar_h - 2}" class="sys-val{" sys-strong" if hi else ""}">'
            f'{e(b["text"])}</text></g>'
        )
    svg.append('</svg>')
    return ''.join(svg)


# --- Section Renderers -------------------------------------------------------


def render_collection_health():
    rows_html = ''.join(
        f'<tr><td><b>{e(r["dimension"])}</b></td><td>{e(r["mechanism"])}</td>'
        f'<td>{e(r["parameters"])}</td><td>{e(r["behavior"])}</td></tr>'
        for r in SD.COLLECTION_HEALTH
    )
    return (
        '<section class="sys-sec" id="toplama-sagligi">'
        '<h2>Toplama Sağlığı (Collection Health)</h2>'
        '<article class="sys-card">'
        '<div class="sys-head"><div><span class="sys-eyebrow-sm">02 · KODDA TANIMLI KORUMALAR</span>'
        '<h3>Eksik veri, tekrar, sıfır bildirim ve yeniden deneme politikası</h3></div>'
        '<span class="sys-pill">Kodda tanımlı sözleşme</span></div>'
        '<p class="sys-summary">Gece toplama hattı tek-çekim kuralını ve veri bütünlüğünü kodla zorlar: '
        'ağ beklemesi ve DuckDB kilit yeniden denemeleri çekim kaydından (claim) önce çalışır; '
        'yalnızca tam başarı (OK) sabah listesini üretir.</p>'
        '<div class="sys-table-wrap"><table class="t">'
        '<thead><tr><th>Boyut</th><th>Mekanizma</th><th>Kod Sabitleri</th><th>Hata / Koruma Davranışı</th></tr></thead>'
        f'<tbody>{rows_html}</tbody></table></div>'
        '<p class="sys-meta">Kaynak: collect/collector.py, collect/nightly.py, collect/pull_guard.py · '
        'Yerel dosya varlığı canlı toplama sağlığı göstergesi olarak yorumlanmaz.</p>'
        '</article></section>'
    )


def render_storage_and_schema():
    store_rows = [(s['engine'], s['artifact'], s['access'], s['purpose']) for s in SD.STORAGE_STORES]
    lineage_items = ''.join(
        f'<div class="sys-lineage-item"><b>{e(step)}</b><span>{e(desc)}</span></div>'
        for step, desc in SD.LINEAGE_CHAIN
    )
    return (
        '<section class="sys-sec" id="depolama-sema">'
        '<h2>Depolama, Şema ve Veri İzlenebilirliği</h2>'
        '<article class="sys-card">'
        '<div class="sys-head"><div><span class="sys-eyebrow-sm">03 · DUCKDB, SQLITE VE YEREL DOSYALAR</span>'
        '<h3>Depolama topolojisi ve yazma kilidi izolasyonu</h3></div>'
        '<span class="sys-pill">Mimari sözleşme · DuckDB okunmadı</span></div>'
        f'<figure class="sys-fig">{render_storage_svg()}</figure>'
        '<p class="sys-summary">DuckDB yalnızca gece toplama hattı tarafından yazılır; web paneli analist '
        'kararlarını review_log.jsonl’ye, e-posta onaylarını ayrı mail_queue.sqlite veritabanına yazarak '
        'DuckDB kilit çakışmasını önler. SHA-256 mühürleri yerel özetlerdeki değişiklikleri tespit etmek için kullanılır; '
        'değiştirilemezlik garantisi vermez.</p>'
        '<h4>Veri izlenebilirliği (Lineage)</h4>'
        f'<div class="sys-lineage">{lineage_items}</div>'
        + _details_table(
            ('Motor', 'Dosya / Konum', 'Erişim ve Kilit Modeli', 'Görev'),
            store_rows,
            summary='Depolama motorları ve erişim sınırları',
        )
        + _details_table(
            ('Tablo', 'Birincil Anahtar / İndeks', 'Alanlar', 'Notlar'),
            SD.SCHEMA_TABLES,
            summary='Veri sözlüğü — DuckDB ve SQLite tablo şemaları',
            note='Kaynak: collect/schema.sql, collect/prices.py, collect/sectors.py, web/approvals.py.',
        )
        + '</article></section>'
    )


def render_schedule():
    cards = ''.join(
        f'<div class="sys-ms ms-{e(m["tone"])}"><small>{e(m["time"])}</small><b>{e(m["label"])}</b>'
        f'<span>{e(m["detail"])}</span></div>'
        for m in SD.SCHEDULE_MILESTONES
    )
    return (
        '<section class="sys-sec" id="gece-sabah">'
        '<h2>Gece Toplama ve Sabah Önceliklendirme Süreci</h2>'
        '<article class="sys-card">'
        '<div class="sys-head"><div><span class="sys-eyebrow-sm">04 · ZAMANLAMA VE ÖNCELİKLENDİRME</span>'
        '<h3>23:40 kilit penceresinden 10:00 piyasa açılışına kadar iş akışı</h3></div>'
        '<span class="sys-pill">Kodda tanımlı sözleşme</span></div>'
        f'<figure class="sys-fig">{render_schedule_svg()}</figure>'
        f'<div class="sys-ms-grid">{cards}</div>'
        '<p class="sys-summary">Sabah listesinde öncelik sıralaması (ORDER_V2=True) önce kontrol bayraklı veya '
        'yüksek önem puanlı bildirimleri üst gruba alır; grup içinde uzun süreli sözleşmeler ve ardından TL karşılığı '
        'tutar azalan sırayla listelenir. Fiyat tepkisi ve önem puanı karar desteğidir, getiri tahmini değildir.</p>'
        '<p class="sys-meta">Kaynak: collect/nightly.py, analysis/morning.py, collect/seal.py, n8n/desk_routing.json · '
        'Gece penceresi (23:40–23:50) sırasında bu sayfa (/sistem) DuckDB okumadığı için erişilebilir kalır.</p>'
        '</article></section>'
    )


def render_provenance_latency_drift(snap):
    # Three-way model identity separation card
    id_rows = (
        (
            '1. Yapılandırılmış model (kod / ortam)',
            f'{snap["configured_model"]} · prompt {snap["prompt_version"]}',
            f'prompt_v3 SHA-256: {snap["prompt_sha256"][:12]}… (paket dosyasından anlık hesaplandı)',
            'Yapılandırma ayarıdır; çalışan Ollama örneğinin aynı ağırlıkları yüklediğini tek başına kanıtlamaz.',
        ),
        (
            '2. Kayıtlı model provenance (çalıştırma ve deney izi)',
            'pipeline.analyze_rows(..., provenance=True) + docs/results.md',
            'Her aşamada source, prompt_sha256, model_digest, ollama_version ve git_commit şeması kaydedilir.',
            'Yayımlanan deney sürümleri (gemma4:e4b eb2177adf764, turkish-e5-large, bge-reranker-v2-m3) geçmiş deney kayıtlarıdır.',
        ),
        (
            '3. Canlı doğrulanmış model kimliği',
            'Doğrulanmadı',
            'Sayfa açılışında canlı Ollama /api/ps veya /api/version çağrısı yapılmaz.',
            'Gerçek çalışma zamanı verileri ve canlı model digest’i bu ekrandan sorgulanmaz.',
        ),
    )
    prov_card = (
        '<article class="sys-card">'
        '<div class="sys-head"><div><span class="sys-eyebrow-sm">05A · MODEL PROVENANCE VE KİMLİK AYRIMI</span>'
        '<h3>Yapılandırılmış, kayıtlı ve canlı doğrulanmış model kimliği</h3></div>'
        '<span class="sys-pill">Canlı Ollama sorgusu yok</span></div>'
        '<div class="sys-table-wrap"><table class="t">'
        '<thead><tr><th>Kimlik Düzeyi</th><th>Değer</th><th>Kanıt / Mekanizma</th><th>Sınır</th></tr></thead>'
        '<tbody>'
        + ''.join(
            f'<tr><td><b>{e(a)}</b></td><td>{e(b)}</td><td>{e(c)}</td><td>{e(d)}</td></tr>'
            for a, b, c, d in id_rows
        )
        + '</tbody></table></div>'
        + _details_table(
            ('Aşama / Bileşen', 'Model', 'Yayımlanmış Sürüm / Ayar', 'Kaynak'),
            SD.FROZEN_MODEL_VERSIONS,
            summary='Yayımlanmış deney model sürümleri (docs/results.md)',
        )
        + _details_table(
            ('Provenance Alanı', 'Kod Sözleşmesi (llm.py & pipeline.py)'),
            SD.PROVENANCE_CONTRACT
            + (
                ('prompt_v3.txt SHA-256 (tam)', snap['prompt_sha256']),
                ('correction_prompt SHA-256 (tam)', snap['correction_sha256']),
            ),
            summary='Kayıtlı provenance alan sözleşmesi ve tam prompt hash’leri',
        )
        + '</article>'
    )

    # Latency + Drift card
    bd = SD.MEASURED_LATENCY['busy_day_estimate']
    dr = SD.MEASURED_DRIFT
    lat_drift_card = (
        '<article class="sys-card">'
        '<div class="sys-head"><div><span class="sys-eyebrow-sm">05B · ÖLÇÜLMÜŞ GECİKME VE DRİFT</span>'
        '<h3>Gecikme profili (latency) ve tarihsel drift kontrolü</h3></div>'
        '<span class="sys-pill">Geçmiş ölçüm · canlı telemetri değil</span></div>'
        f'<figure class="sys-fig">{render_latency_svg()}</figure>'
        '<div class="sys-strip">'
        f'<div><small>{e(bd["label"])}</small><b>{e(bd["value"])}</b> '
        f'<span class="badge high">{e(bd["badge"])}</span></div>'
        f'<div><small>Drift kontrolü ({e(dr["date"])})</small>'
        f'<b>{dr["baseline_k"]}/{dr["baseline_n"]} ({e(dr["baseline_pct"])}) → '
        f'{dr["new_k"]}/{dr["new_n"]} ({e(dr["new_pct"])}) · {e(dr["decision"])}</b></div>'
        '</div>'
        f'<p class="sys-summary">{e(dr["limitation"])}</p>'
        f'<p class="sys-meta">Gecikme koşulu: {e(SD.MEASURED_LATENCY["condition"])}. '
        f'Drift eşiği: {e(dr["threshold"])}. {e(bd["note"])}</p>'
        + _details_table(
            ('Ölçülmeyen Operasyonel Metrik', 'Durum'),
            SD.UNMEASURED_OPS,
            summary='Ölçülmedi — Uptime, SLA, Throughput ve Maliyet',
            note='Bu metrikler ölçülmediği için sayısal değer veya yüzde üretilmez.',
        )
        + '</article>'
    )

    return (
        '<section class="sys-sec" id="provenance-drift">'
        '<h2>Model Provenance, Gecikme ve Drift</h2>'
        f'<div class="sys-grid2">{prov_card}{lat_drift_card}</div>'
        '</section>'
    )


def render_ci_docker_governance():
    ledger_rows = ''.join(
        f'<tr><td><b>{e(r["check"])}</b></td><td><code>{e(r["commit"])}</code></td>'
        f'<td>{e(r["scope"])}</td><td><span class="sys-st">{e(r["result"])}</span></td>'
        f'<td>{e(r["freshness"])}</td></tr>'
        for r in SD.VERIFICATION_LEDGER
    )
    gov_rows = ''.join(
        f'<tr><td><b>{e(g["component"])}</b></td><td>{e(g["mechanism"])}</td><td>{e(g["safeguard"])}</td></tr>'
        for g in SD.GOVERNANCE_CONTROLS
    )
    return (
        '<section class="sys-sec" id="ci-docker-denetim">'
        '<h2>CI, Docker, Yeniden Üretilebilirlik ve Denetim Mekanizmaları</h2>'
        '<article class="sys-card sys-wide">'
        '<div class="sys-head"><div><span class="sys-eyebrow-sm">06 · DOĞRULAMA KAYIT DEFTERİ</span>'
        '<h3>GitHub Actions, Docker, testler ve yeniden üretilebilirlik (commit bazlı)</h3></div>'
        '<span class="sys-pill">Geçmiş kayıtlar · güncel HEAD ile karıştırılmaz</span></div>'
        '<p class="sys-summary">Her doğrulama kaydı çalıştırıldığı commit ile etiketlenir. '
        'Önceki commit’lerdeki CI (#31, main) veya ARM64 Docker (2ce9448) geçişleri güncel geliştirme dalı '
        'veya AMD64 için yeniden doğrulanmış sayılmaz. 5 MATCH sonucu yalnızca sayısal yeniden sayım tutarlılığını '
        'kontrol eder; kanıt dosyalarının özgünlüğünün garantisi değildir.</p>'
        '<div class="sys-table-wrap"><table class="t">'
        '<thead><tr><th>Doğrulama</th><th>Commit</th><th>Kapsam</th><th>Sonuç</th><th>Güncellik ve Sınır</th></tr></thead>'
        f'<tbody>{ledger_rows}</tbody></table></div>'
        '</article>'
        '<article class="sys-card sys-wide">'
        '<div class="sys-head"><div><span class="sys-eyebrow-sm">07 · İNSAN DENETİMİ, AGENT, MCP, N8N VE WEB GÜVENLİĞİ</span>'
        '<h3>Yönetişim ve denetim mekanizmaları</h3></div>'
        '<span class="sys-pill">Kodda tanımlı sınırlar · mutlak güvenlik iddiası yok</span></div>'
        '<div class="sys-table-wrap"><table class="t">'
        '<thead><tr><th>Bileşen</th><th>Mekanizma</th><th>Koruma Sınırı</th></tr></thead>'
        f'<tbody>{gov_rows}</tbody></table></div>'
        f'<div class="sys-limit-box"><b>Sınırlar ve kapsam notu:</b> {e(SD.GOVERNANCE_LIMITS_NOTE)}</div>'
        '<div class="sys-links">'
        '<a class="btn-sec" href="/guvenilirlik">Analizin Arkasında (Deneyler) →</a>'
        '<a class="btn-sec" href="/kontroller">Kontrol geçmişi →</a>'
        '<a class="btn-sec" href="/onay">E-posta onayı (/onay) →</a>'
        '<a class="btn-sec" href="/genel">Finansal genel bakış →</a></div>'
        '</article></section>'
    )


# --- Main Page Renderer ------------------------------------------------------


def render_body(nav, *, sample_mode=False, window_guard=True, in_window=False):
    snap = runtime_snapshot(sample_mode=sample_mode, window_guard=window_guard, in_window=in_window)
    mode_badge = 'badge high' if snap['sample_mode'] else 'badge'
    win_status = (
        'Pencere aktif (23:40–23:50 · DB GET -> 503)'
        if snap['in_window']
        else ('Koruma açık · pencere dışı' if snap['window_guard'] else 'Koruma kapalı (örnek veri modu)')
    )
    jumps = ''.join(f'<a class="sys-jump" href="{e(href)}">{e(lbl)}</a>' for href, lbl in SD.SECTION_LINKS)

    hero_cards = (
        '<div class="sys-kpi-grid">'
        '<div class="sys-kpi">'
        f'<div class="sys-kpi-top"><small>Çalışma Modu (Yerel)</small><span class="{mode_badge}">{e(snap["mode_label"])}</span></div>'
        f'<b>{e(win_status)}</b>'
        f'<span>{e(snap["mode_detail"])}</span></div>'
        '<div class="sys-kpi">'
        '<div class="sys-kpi-top"><small>Yapılandırılmış Model</small><span class="badge">Canlı kimlik doğrulanmadı</span></div>'
        f'<b>{e(snap["configured_model"])} · {e(snap["prompt_version"])}</b>'
        f'<span>prompt_v3 SHA-256: <code>{e(snap["prompt_sha256"][:12])}…</code> · canlı Ollama çağrısı yapılmaz.</span></div>'
        '<div class="sys-kpi">'
        '<div class="sys-kpi-top"><small>Doğrulama Kayıtları</small><span class="badge">Commit etiketli</span></div>'
        '<b>CI #31 (26fb731) · ARM64 (2ce9448)</b>'
        '<span>Geçmiş kayıtlar güncel dal için doğrulanmış sayılmaz; 5 MATCH yeniden sayım tutarlılığıdır.</span></div>'
        '</div>'
    )

    pipeline_rows = [(l['num'] + ' · ' + l['title'], l['modules'], l['inputs'], l['outputs'], l['boundary']) for l in SD.PIPELINE_LAYERS]
    sec1 = (
        '<section class="sys-sec" id="veri-hatti">'
        '<h2>Veri İşleme Hattı ve Katmanların Görevleri</h2>'
        '<article class="sys-card">'
        '<div class="sys-head"><div><span class="sys-eyebrow-sm">01 · UÇTAN UCA MİMARİ AKIŞ</span>'
        '<h3>Toplamadan insan incelemesine 6 katmanlı yerel mimari</h3></div>'
        '<span class="sys-pill">Mimari gösterim · canlı işlem izi değil</span></div>'
        f'<figure class="sys-fig">{render_pipeline_svg()}</figure>'
        '<p class="sys-summary">Dil modeli yalnızca serbest metinden alan çıkarır; deterministik kod kontrolleri, '
        'çift okuma, sağlayıcı çapraz kontrolü ve kaynak cümle yargıcı tutarı değiştirmez, belirsizlik veya '
        'uyuşmazlık hâlinde bildirimi insan incelemesine ayırır.</p>'
        + _details_table(
            ('Katman', 'Modüller', 'Girdi', 'Çıktı', 'Görev ve Sınır'),
            pipeline_rows,
            summary='Katman sorumlulukları ve hata sınırları',
        )
        + '</article></section>'
    )

    parts = [
        nav,
        '<div class="system-view">',
        '<header class="sys-hero">',
        '<div class="sys-eyebrow">VERİ YÖNETİMİ VE SİSTEM DOĞRULAMASI · MİMARİ, SAĞLIK VE DENETİM</div>',
        '<h1>Veri Yönetimi ve Sistem Doğrulaması</h1>',
        '<p class="sys-lead">Veri toplama sağlığı, yerel depolama ve kilit sınırları, model provenance sözleşmesi, '
        'ölçülmüş gecikme/drift sonuçları ile geçmiş doğrulama kayıtları. Bu ekran gerçek veri dosyalarını okumaz '
        've yerel dosya varlığını sistem sağlığı olarak yorumlamaz.</p>',
        hero_cards,
        f'<nav class="sys-jumps" aria-label="Sistem bölümleri">{jumps}</nav>',
        '</header>',
        sec1,
        render_collection_health(),
        render_storage_and_schema(),
        render_schedule(),
        render_provenance_latency_drift(snap),
        render_ci_docker_governance(),
        '</div>',
    ]
    return ''.join(parts)


CSS = """.system-view{--sys-gap:16px}
.system-view .sys-eyebrow{font-size:.75rem;font-weight:700;letter-spacing:.09em;text-transform:uppercase;color:var(--accent);margin-bottom:6px}
.system-view .sys-eyebrow-sm{display:inline-block;font-size:.72rem;font-weight:750;letter-spacing:.08em;color:var(--accent)}
.system-view .sys-lead{font-size:1.02rem;color:var(--muted);max-width:74ch;margin:0 0 16px}
.system-view .sys-kpi-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin:14px 0 16px}
.system-view .sys-kpi{display:flex;flex-direction:column;gap:5px;padding:15px 16px;background:var(--surface);border:1px solid var(--line);border-top:3px solid var(--accent);border-radius:8px;box-shadow:var(--shadow);min-width:0}
.system-view .sys-kpi-top{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.system-view .sys-kpi-top small{font-size:.78rem;font-weight:650;color:var(--muted)}
.system-view .sys-kpi b{font-size:1.05rem;line-height:1.3;color:var(--ink)}
.system-view .sys-kpi span{font-size:.84rem;color:var(--muted);line-height:1.42}
.system-view .sys-jumps{display:flex;flex-wrap:wrap;gap:8px;padding:10px 0 4px;border-top:1px solid var(--line)}
.system-view .sys-jump{display:inline-block;padding:6px 12px;border:1px solid var(--line);border-radius:6px;background:var(--surface);color:var(--ink);font-size:.88rem;font-weight:600;text-decoration:none}
.system-view .sys-jump:hover{background:var(--q);border-color:var(--accent);color:var(--accent)}
.system-view .sys-sec{margin-top:26px;scroll-margin-top:16px}
.system-view .sys-sec>h2{margin:0 0 12px;padding-bottom:6px;border-bottom:1px solid var(--line)}
.system-view .sys-grid2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--sys-gap);align-items:start}
.system-view .sys-card{background:var(--surface);border:1px solid var(--line);border-radius:8px;padding:18px;min-width:0;box-shadow:var(--shadow)}
.system-view .sys-wide{margin-bottom:var(--sys-gap)}
.system-view .sys-head{display:flex;align-items:flex-start;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:10px}
.system-view .sys-head h3{margin:2px 0 0;font-size:1.08rem;line-height:1.3}
.system-view .sys-pill{display:inline-block;font-size:.78rem;font-weight:600;color:var(--muted);background:var(--bg);border:1px solid var(--line);border-radius:5px;padding:3px 8px}
.system-view .sys-fig{margin:10px 0}
.system-view .sys-svg{width:100%;height:auto;display:block}
.system-view .sys-num{fill:var(--accent);font-size:11px;font-weight:750;font-family:inherit}
.system-view .sys-title{fill:var(--ink);font-size:13px;font-weight:700;font-family:inherit}
.system-view .sys-lbl{fill:var(--ink);font-size:12px;font-family:inherit}
.system-view .sys-val{fill:var(--ink);font-size:12px;font-family:inherit;font-variant-numeric:tabular-nums}
.system-view .sys-strong{font-weight:700}
.system-view .sys-sub{fill:var(--muted);font-size:11px;font-family:inherit}
.system-view .sys-axis{fill:var(--muted);font-size:11px;font-family:inherit}
.system-view .sys-foot{fill:var(--ink);font-size:11.5px;font-weight:600;font-family:inherit}
.system-view .sys-pill-txt{fill:var(--ink);font-size:10.5px;font-weight:600;font-family:inherit}
.system-view .sys-grid{stroke:var(--line);stroke-width:1;stroke-dasharray:2 3}
.system-view .sys-summary{margin:10px 0 6px;font-size:.93rem;line-height:1.5}
.system-view .sys-meta{margin:8px 0 0;font-size:.82rem;color:var(--muted);border-left:2px solid var(--line);padding-left:10px}
.system-view .sys-note{margin:8px 0 2px;font-size:.82rem;color:var(--muted)}
.system-view .sys-details{margin-top:10px;border-top:1px solid var(--line);padding-top:8px}
.system-view .sys-details summary{font-size:.88rem;font-weight:650;color:var(--accent);cursor:pointer}
.system-view .sys-table-wrap{overflow-x:auto;margin-top:8px}
.system-view .sys-table-wrap table,.system-view .sys-table-wrap th,.system-view .sys-table-wrap td{overflow-wrap:normal;word-break:normal}
.system-view .sys-table-wrap table.t{min-width:520px;font-size:.87rem}
.system-view .sys-table-wrap th{white-space:nowrap;background:var(--bg);font-size:.8rem}
.system-view .sys-table-wrap td{min-width:110px}
.system-view .sys-lineage{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin:8px 0 12px}
.system-view .sys-lineage-item{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:10px 12px}
.system-view .sys-lineage-item b{display:block;font-size:.88rem;margin-bottom:3px}
.system-view .sys-lineage-item span{display:block;font-size:.83rem;color:var(--muted);line-height:1.42}
.system-view .sys-ms-grid{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px;margin:10px 0}
.system-view .sys-ms{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:10px;min-width:0}
.system-view .ms-warn{border-top:3px solid var(--amber)}.system-view .ms-accent{border-top:3px solid var(--accent)}.system-view .ms-ok{border-top:3px solid var(--green)}
.system-view .sys-ms small{display:block;font-size:.76rem;font-weight:750;color:var(--accent)}
.system-view .sys-ms b{display:block;font-size:.88rem;margin:2px 0}.system-view .sys-ms span{display:block;font-size:.8rem;color:var(--muted);line-height:1.38}
.system-view .sys-strip{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;margin:10px 0}
.system-view .sys-strip>div{background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:10px 12px}
.system-view .sys-strip small{display:block;font-size:.78rem;color:var(--muted);margin-bottom:2px}
.system-view .sys-strip b{font-size:.98rem;font-variant-numeric:tabular-nums}
.system-view .sys-st{display:inline-block;font-size:.76rem;font-weight:650;padding:2px 8px;border-radius:4px;border:1px solid var(--line);white-space:nowrap;background:var(--bg)}
.system-view .sys-limit-box{margin-top:12px;padding:11px 13px;background:var(--bg);border:1px solid var(--line);border-left:3px solid var(--amber);border-radius:6px;font-size:.87rem;line-height:1.48}
.system-view .sys-links{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.system-view code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.84em;background:var(--q);padding:1px 5px;border-radius:4px}
@media (max-width:960px){.system-view .sys-grid2,.system-view .sys-kpi-grid,.system-view .sys-lineage{grid-template-columns:1fr}.system-view .sys-ms-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media (max-width:600px){.system-view .sys-ms-grid{grid-template-columns:1fr}}"""
