"""Static architecture contracts, schema catalog, historical verification ledger,
and measured latency/drift records for GET /sistem ("Veri Yönetimi ve Sistem Doğrulaması").

Contains strictly public architecture documentation and aggregate historical records.
Zero runtime data/ file reads, zero case-level rows, zero licensed records, zero personal paths,
zero email addresses, and zero fabricated uptime/SLA/throughput/cost metrics.
"""

SECTION_LINKS = (
    ('#veri-hatti', 'Veri Hattı'),
    ('#toplama-sagligi', 'Toplama Sağlığı'),
    ('#depolama-sema', 'Depolama ve Şema'),
    ('#gece-sabah', 'Gece / Sabah Akışı'),
    ('#provenance-drift', 'Provenance, Gecikme ve Drift'),
    ('#ci-docker-denetim', 'CI, Docker ve Denetim'),
)

# 1. Visual pipeline stages (6 architectural layers)
PIPELINE_LAYERS = (
    {
        'num': '01',
        'title': 'Toplama',
        'short': ('collector · pull_guard', '1 çekim/gün · kilitli'),
        'modules': 'collect/collector.py, nightly.py, pull_guard.py, matriks.py, database.py, prices.py, sectors.py',
        'inputs': 'Sağlayıcı yeni iş ilişkisi, bildirim metni, günlük fiyat ve sektör uç noktaları (.env HTTPS doğrulamalı)',
        'outputs': 'DuckDB tabloları (init-db 4 tablo), pull.lock + atomik last_pull.txt / pull_log.txt ve çekim durumları',
        'boundary': (
            'Günde en fazla 1 çekim (pull.lock + PULL_BUSY=5); bozuk işaretçi FAILED döner (asla SKIPPED değil); '
            'yalnızca OK durumu sabah hattını tetikler (v2 canlı davranışı doğrulanmadı).'
        ),
    },
    {
        'num': '02',
        'title': 'Depolama',
        'short': ('DuckDB 4 tablo', 'init-db · bakım kilidi'),
        'modules': 'database.py, collect/schema.sql, settings.py (KAP_DATA_DIR)',
        'inputs': 'Açık init-db kurulumu, toplama (OK) bildirimleri, fiyat serileri, analist kararları, onay kuyruğu',
        'outputs': 'Yerel dosya sistemi üzerinde yalıtılmış veritabanları, *.wal.guard-* ve ekleme-tabanlı günlükler',
        'boundary': (
            'Kullanılabilir veritabanını yalnız init-db oluşturur (açılış sırasında kaybolan dosya yerine DuckDB’nin '
            'oluşturabileceği boş dosya algılanır, kullanılmaz, silinmez); yazarlar inode/durum doğrular; db-maintenance '
            'bakım koordinasyonu zorunludur ve her çağrıda dış yazıcıyı yoklar; ham veri imajlara gömülmez.'
        ),
    },
    {
        'num': '03',
        'title': 'Çıkarım & Savunma',
        'short': ('LLM v3 · çift okuma', 'kod yalnız bayrak ekler'),
        'modules': 'analysis/llm.py, rules.py, defence.py, pipeline.py',
        'inputs': 'Bildirim açıklama metni, prompt_v3.txt, varsa sağlayıcı tutar kaydı',
        'outputs': 'Yapılandırılmış alanlar, needs_review_reasons bayrakları ve aşama provenance izi',
        'boundary': 'Kod kontrolleri, çift okuma ve savunma katmanları tutarı değiştirmez; hata durumunda run_error ile işaretler.',
    },
    {
        'num': '04',
        'title': 'Öncelik & Zengin.',
        'short': ('sıralama v2 · fiyat', '12 ay geçmiş · RAG'),
        'modules': 'analysis/importance.py, morning.py, prices.py, assistant/search.py',
        'inputs': 'Çıkarılan alanlar, ciro/fiyat geçmişi, sektör ve anlamsal arama indeksi',
        'outputs': 'Önceliklendirilmiş sabah listesi (morning_<gün>.jsonl ve .md)',
        'boundary': 'Öncelik puanı kurallı sıralamadır; fiyat hareketi tahmini veya yatırım tavsiyesi değildir.',
    },
    {
        'num': '05',
        'title': 'Mühür & Panel',
        'short': ('SHA-256 tespit', 'FastAPI · 0 JS · CSP'),
        'modules': 'collect/seal.py, web/app.py, panel.py, chat.py, kart.py, reliability.py, system.py',
        'inputs': 'Kayıtlı sabah listeleri, paketlenmiş toplu kanıt özetleri, yerel istekler',
        'outputs': 'SHA-256 değişiklik tespit özeti ve salt yerel HTML/JSON yanıtları',
        'boundary': 'Sıfır JavaScript, sıkı CSP, Host/Origin kontrolleri; 23:40–23:50 penceresinde DB okuyan GET uçları 503 döner.',
    },
    {
        'num': '06',
        'title': 'Denetim & İletim',
        'short': ('HITL /day & /onay', 'n8n · yerel MCP stdio'),
        'modules': 'web/approvals.py, mail_mcp.py, mcp_server.py, n8n/desk_routing.json',
        'inputs': 'Analist doğrulama/ret kararları, 127.0.0.1 e-posta onayları, yerel MCP çağrıları',
        'outputs': 'review_log.jsonl, SQLite karar günlüğü, yerel Mailpit iletileri, salt okunur araç çıktıları',
        'boundary': 'E-posta gövdesinde tutar veya bildirim metni bulunmaz; alıcılar yerel izin listesiyle sınırlıdır.',
    },
)

# 2. Collection health mechanisms (verified directly against collector.py, nightly.py, pull_guard.py)
COLLECTION_HEALTH = (
    {
        'dimension': 'Eksik veri ve bozuk satır koruması',
        'mechanism': 'loses_value(), finite_number(), HTTPS URL ve HTML parse_form() doğrulaması (collector.py)',
        'parameters': 'Eksik/NaN/boş satırlar invalid sayılır; önceki dolu alan null/boş gelen değerle ezilmez',
        'behavior': (
            'Geçersiz satır veya eksik sayfa tespitinde PARTIAL/FAILED döner ve sabah listesi üretilmez. '
            'Sağlayıcıda new_business kaydı olmayan %16 (205/1269) bildirim disclosures metninden çıkarılır.'
        ),
    },
    {
        'dimension': 'Tekrarlar ve tek-çekim kuralı',
        'mechanism': 'Birincil anahtar bazlı INSERT OR REPLACE, sayfa içi seen kümesi, acquire_pull_lock() (pull.lock) ve pull_guard.claim()',
        'parameters': 'LOOKBACK_DAYS = 3 gün · pull.lock (LOCK_EX|LOCK_NB) · atomik fsync last_pull.txt / pull_log.txt',
        'behavior': (
            'Aynı gün ikinci çekim girişimi AlreadyPulled ile engellenir (SKIPPED); eşzamanlı aktif çekim PULL_BUSY = 5 döner '
            've yeniden denenmez; bozuk/okunamaz işaretçi MarkerCorrupt ile FAILED verir (asla SKIPPED değil). Fiyat çekimi '
            'resume=True ve fsync satır günlüğü ile kaldığı yerden devam eder (boş/bakım DB’sinde istek atmadan temiz durur); '
            'sektör çekimi after=("prices",) iznini kilidin serbest kalmasından sonra paylaşır.'
        ),
    },
    {
        'dimension': 'Sıfır bildirim günü',
        'mechanism': 'nightly.message(), morning.save() ve agent.tool_morning boş gün yolu',
        'parameters': 'disclosures == 0',
        'behavior': (
            '“YYYY-MM-DD: yeni bildirim yok” özeti gönderilir; boş sabah listesi kaydedilir ve '
            'gereksiz LLM/indeks çalışması atlanır.'
        ),
    },
    {
        'dimension': 'Başarısız ve kısmi toplama ayrımı',
        'mechanism': 'CollectionStatus çıkış kodları, database.open_writer_identity() ve koşullu sabah listesi tetiklemesi (nightly.py)',
        'parameters': 'OK = 0 · FAILED = 1 · PARTIAL = 3 · PRE_PULL_LOCK = 4 · PULL_BUSY = 5',
        'behavior': (
            'Yalnızca OK (0) durumu run_morning() ve seal_day() adımlarını çalıştırır. PARTIAL, FAILED (MarkerCorrupt veya '
            'eksik/ilklendirilmemiş/yer-değiştirmiş/bakım modunda DB dahil) ve PULL_BUSY = 5 sabah listesi üretmeden durur; '
            'eksik/bakım/bozuk DB kontrolleri claim() ve ağ isteklerinden önce başarısız kapalı (fail-closed) sonlanır.'
        ),
    },
    {
        'dimension': 'Yeniden deneme mekanizmaları',
        'mechanism': 'Üç aşamalı yeniden deneme: wait_for_network(), retry_on_lock() ve collector.get()',
        'parameters': (
            'Ağ: NET_RETRIES = 10 × 60 sn · DuckDB kilidi: LOCK_RETRIES = 6 × 300 sn (yalnız PRE_PULL_LOCK = 4 / kilit çakışması) · '
            'API 429/5xx: MIN_INTERVAL = 1,1 sn, MAX_TRIES = 5, 1,1 × 2^n üstel bekleme'
        ),
        'behavior': (
            'Ağ ve DB kilit denemeleri pull_guard.claim() öncesinde çalıştığı için uyanma veya PRE_PULL_LOCK yeniden denemesi '
            'ikinci sağlayıcı çekimine dönüşmez; PULL_BUSY = 5, MarkerCorrupt ve DB bakım/durum hataları yeniden denenmez. '
            'HTTP 4xx (429 hariç) yeniden denenmeden hata verir.'
        ),
    },
)

# 3. Storage & schema catalog (DuckDB + SQLite + local flat files)
STORAGE_STORES = (
    {
        'engine': 'DuckDB',
        'artifact': 'kap.duckdb',
        'access': 'Yalnız main.py init-db ile (4 tablo) oluşturulur · Tek yazıcı (database.py inode + WAL koruma · db-maintenance) · Panel read_only=True (23:40–23:50 kapalı)',
        'purpose': 'Yapılandırılmış sağlayıcı kayıtları, tam bildirim metinleri, günlük fiyat çubukları ve sektör eşlemesi',
    },
    {
        'engine': 'SQLite',
        'artifact': 'mail_queue.sqlite',
        'access': 'BEGIN IMMEDIATE işlem serileştirmesi · PRAGMA user_version=1 · DuckDB kilidinden bağımsız',
        'purpose': 'Masa e-posta onay istekleri (requests) ve ekleme-tabanlı karar günlüğü (decisions + kısmi benzersiz final_decision indeksi)',
    },
    {
        'engine': 'SQLite',
        'artifact': 'mail_checkpoints.sqlite',
        'access': 'LangGraph SqliteSaver · thread_id = "{gün}:{masa}"',
        'purpose': 'E-posta kesme (interrupt) ve onay sonrası devam (Command resume) durumunun dayanıklı saklanması',
    },
    {
        'engine': 'Düz Dosya (JSONL / MD / JSON / NPZ / Kilit)',
        'artifact': 'KAP_DATA_DIR içi günlük ve özet dosyaları',
        'access': 'Panel yalnız review_log.jsonl ve watchlist.json yazar; sabah listesi, mühürler ve kilit/işaretçi gece hattınca yönetilir',
        'purpose': (
            'morning_<gün>.jsonl/.md, review_log.jsonl, seals/<gün>.json + seal_log.jsonl (SHA-256), rag_index.npz, '
            'clusters.json, pull.lock, atomik last_pull.txt / pull_log.txt, kap.duckdb.maintenance / *.wal.guard-*'
        ),
    },
)

SCHEMA_TABLES = (
    (
        'DuckDB · new_business',
        'url (PK)',
        '13 sütun: url, sym, date, cur, amount, description, per, rt, shf_ret, tcmb_ex_rt, cum_rt, mar_val_rt, fetched_at',
        'İndeks: idx_new_business_sym_date (sym, date)',
    ),
    (
        'DuckDB · disclosures',
        'news_id (PK)',
        '10 sütun: news_id, kap_url, headline, symbol, published_at, is_update, is_correction, form_json, aciklama, fetched_at',
        'İndeks: idx_disclosures_kap_url (kap_url -> new_business.url eşleşmesi)',
    ),
    (
        'DuckDB · daily_bars',
        '(symbol, date) (PK)',
        '10 sütun: symbol, date, open, high, low, close, volume, total_quantity, weighted_average, time_ms',
        'Not: Bölünme düzeltmesiz (divide=false) fiyatlar; prices.py yüklemede >%30 sıçramaları sayar, analizde >%22 olası bölünme uyarısı ekler.',
    ),
    (
        'DuckDB · symbol_sectors',
        'symbol (PK)',
        '5 sütun: symbol, sector_id, sector, sector_name, sector_name_en',
        'Masa yönlendirmesi için hisse kodu -> sektör eşlemesi.',
    ),
    (
        'SQLite · mail_queue.sqlite',
        'requests(day, desk) · final_decision kısmi indeksi',
        'requests(day, desk) ve decisions(time, day, desk, decision, reason)',
        'Başarısız gönderimler denetim satırı olarak kalır; yalnızca approved/rejected isteği kapatır.',
    ),
)

LINEAGE_CHAIN = (
    ('1. Kaynak anahtarı', 'disclosures.news_id ve kap_url ↔ new_business.url (HTTPS normalizasyonu)'),
    ('2. Çıkarım ve bayraklar', 'morning_<gün>.jsonl satırı: çıkarılan alanlar, needs_review_reasons ve aşama provenance kaydı'),
    ('3. Değişiklik tespiti', 'seals/<gün>.json (tutarsız/metinsiz kanonik özet) + seal_log.jsonl SHA-256 özeti (--verify ile karşılaştırılır; yerel dosya silme/değiştirmeye karşı mutlak değiştirilemezlik garantisi vermez)'),
    ('4. İnsan kararı izi', 'review_log.jsonl (news_id + day + decision + reasons + extraction + zaman damgası; extraction = kararın verildiği tutar, para birimi, tür, revizyon, önceki tutar ve süre) ve panelde /day/<gün>#s<news_id> kaynak bağlantısı'),
)

# 4. Nightly & morning schedule milestones
SCHEDULE_MILESTONES = (
    {
        'time': '23:40–23:50',
        'label': 'Gece kilit penceresi',
        'detail': 'WINDOW_GUARD aktif: DB okuyan GET uçları 503 döner; /genel, /guvenilirlik ve /sistem açık kalır.',
        'tone': 'warn',
    },
    {
        'time': '23:43',
        'label': 'Zamanlayıcı (nightly)',
        'detail': (
            'deploy/*.plist (launchd) ayrı main klonundan main.py nightly başlatır (v1 tarihsel olarak çalıştı; v2 canlı '
            'doğrulanmadı); DB/bakım ve DNS kontrolü, pull.lock + atomik claim + 3 günlük toplama.'
        ),
        'tone': 'accent',
    },
    {
        'time': '23:45+',
        'label': 'Çıkarım ve mühürleme',
        'detail': 'Yalnız toplama OK ise morning.py (TWO_RUN=True, provenance=True) → enrich → save → seal_day (SHA-256) → ntfy.',
        'tone': 'accent',
    },
    {
        'time': '07:30',
        'label': 'Masa iletimi (n8n · taslak)',
        'detail': (
            'Faz 8F.1 taslağı (canlı kullanım için pasif tutulur): hafta içi /api/v1/desks/<gün> açık tarih çıktısını '
            'tutarsız/metinsiz olarak yerel Mailpit’e taşır.'
        ),
        'tone': 'neutral',
    },
    {
        'time': '<10:00',
        'label': 'Analist sabah incelemesi',
        'detail': 'Piyasa açılışı öncesi /genel öne çıkanları, /day/<gün> kontrol bayrakları ve gerekirse /onay e-posta kararları.',
        'tone': 'ok',
    },
)

# 5. Provenance contract, measured latency & historical drift
FROZEN_MODEL_VERSIONS = (
    ('Çıkarım LLM (Set A–D ölçümleri)', 'gemma4:e4b (Ollama)', 'ID eb2177adf764 · thinking açık · temperature 0', 'docs/results.md'),
    ('Anlamsal arama (embedding)', 'ytu-ce-cosmos/turkish-e5-large', 'revizyon 02e2362d503b…', 'docs/results.md'),
    ('Yeniden sıralama (cross-encoder)', 'BAAI/bge-reranker-v2-m3', 'revizyon 953dc6f6f85a…', 'docs/results.md'),
)

PROVENANCE_CONTRACT = (
    ('git_commit', 'full_git_commit() (40/64 hex) veya doğrulanamazsa UNVERIFIED'),
    ('prompt_sha256', 'prompt_v3.txt ve düzeltme şablonu için SHA-256 özeti (llm.inference_chat)'),
    ('source', 'ollama (gerçek yerel istemci), mock (test istemcisi), cache (yargıç önbelleği) veya UNVERIFIED'),
    ('model_digest', 'Çalıştırma anında Ollama /api/ps (1 sn zaman aşımı) çıktısından tek eşleşen sha256:...; aksi hâlde UNVERIFIED'),
    ('ollama_version', 'Çalıştırma anında /api/version yanıtı (semver doğrulamalı); aksi hâlde UNVERIFIED'),
    ('identity_observed_at', 'Toplu çalışmada model kimliğinin ilk gözlemlendiği UTC zaman damgası (first_matching_running_model_in_batch)'),
)

MEASURED_LATENCY = {
    'condition': 'Tek yerel Apple Silicon Mac, yerel Ollama (gemma4:e4b, thinking açık), kontrollü benchmark değil (docs/latency.md)',
    'busy_day_estimate': {
        'label': 'Yoğun gün tahmini (8 bildirim · gece çift okuma)',
        'value': '~4–6 dakika',
        'badge': 'Hesaplanan, ölçülmeyen',
        'note': '10:00 piyasa açılışından önce tamamlanıp tamamlanmadığını görmek için hesaplanmıştır; geç/kal eşiği yoktur.',
    },
    'bars': (
        {'label': 'Gece çift okuma (Set D, n=50, medyan)', 'sec': 30.9, 'text': '30,9 sn', 'highlight': False},
        {'label': 'kap-kart (4 örnek × 3, çift okuma + yargıç)', 'sec': 27.0, 'text': '27,0 sn (maks 31,5)', 'highlight': False},
        {'label': 'Tek okuma çıkarım (Set C, n=100, p90)', 'sec': 20.6, 'text': '20,6 sn', 'highlight': False},
        {'label': 'Şirket özeti · company_brief (n=10, medyan)', 'sec': 18.5, 'text': '18,5 sn', 'highlight': False},
        {'label': 'Tek okuma çıkarım (Set C, n=100, medyan)', 'sec': 14.6, 'text': '14,6 sn', 'highlight': True},
        {'label': 'Asistan yönlendirici (tek LLM çağrısı)', 'sec': 3.2, 'text': '3,2 sn', 'highlight': False},
        {'label': 'Yeniden sıralama K=20 (bge-reranker-v2-m3)', 'sec': 0.72, 'text': '0,72 sn', 'highlight': False},
        {'label': 'n8n masa yönlendirme (15 gün medyan/gün)', 'sec': 0.2, 'text': '0,2 sn', 'highlight': False},
        {'label': 'smtp-mcp (0,10) · MCP (0,011) · kod (0,003 sn)', 'sec': 0.1, 'text': '≤ 0,10 sn', 'highlight': False},
    ),
}

MEASURED_DRIFT = {
    'date': '2026-11-13 (tek seferlik tarihsel kontrol · canlı sürekli izleme bağlı değildir)',
    'baseline_k': 72,
    'baseline_n': 78,
    'baseline_pct': '%92,3',
    'new_k': 35,
    'new_n': 40,
    'new_pct': '%87,5',
    'threshold': '≥ %82,3 (taban − 10 puan)',
    'decision': 'NO_DRIFT_SEEN',
    'limitation': (
        '2026-10-08 sonrası 40 bildirimde ölçüldü; 5 farkın 4’ü “tutar yok” durumudur. '
        'Matriks altın etiket değil referanstır; bu test sessiz hata oranını değil anlaşma kaymasını izler ve n=40 aralığı geniştir.'
    ),
}

UNMEASURED_OPS = (
    ('Sistem çalışma süresi (Uptime %)', 'Ölçülmedi'),
    ('Hizmet düzeyi taahhüdü (SLA)', 'Ölçülmedi'),
    ('Saniye başına istek / eşzamanlı kapasite (Throughput)', 'Ölçülmedi'),
    ('Bildirim başına bulut/elektrik maliyeti', 'Ölçülmedi (yerel donanım)'),
    ('Sürekli canlı veri kalitesi yüzdesi', 'Ölçülmedi (yalnız sabit deney setleri ve tek seferlik drift kontrolü var)'),
)

# 6. Historical verification ledger — strictly commit-tagged; NEVER attributed to newer commits
VERIFICATION_LEDGER = (
    {
        'check': 'GitHub Actions CI #31 (.github/workflows/tests.yml)',
        'commit': '26fb731 (main)',
        'scope': 'Python 3.12 ubuntu-latest · ruff, pytest, verify-results, layer-attribution şema/sayım kontrolü (contents: read, ağ/gizli anahtar yok)',
        'result': 'PASS',
        'freshness': 'Geçmiş main kaydı — denetim sonrası fix/post-audit-corrections PR’ı GitHub Actions üzerinde henüz koşulmadı.',
    },
    {
        'check': 'İzole Docker ve Compose doğrulaması (ARM64)',
        'commit': '2ce9448',
        'scope': 'Multi-stage Node 22 (@ni-c/smtp-mcp 0.2.0) + Python 3.12 non-root app, CPU PyTorch 2.15.0, 127.0.0.1 portları, telemetri kapalı, ./data imaj dışında',
        'result': 'PASS (ARM64)',
        'freshness': 'Geçmiş commit kaydı (2ce9448) — güncel dal ve ana uygulamanın AMD64 mimarisi doğrulanmadı.',
    },
    {
        'check': 'Yerel test ve lint çalıştırması (Faz 3 tarihsel · Kasım)',
        'commit': 'eb9593c (tarihsel Faz 3)',
        'scope': 'Sabit sanal ortamda ruff check . + pytest -q (178 passed) + git diff --check',
        'result': 'PASS (yerel)',
        'freshness': 'Tarihsel geliştirme kaydı; güncel doğrulama tablonun son satırındadır.',
    },
    {
        'check': 'Paket içi dondurulmuş kanıt yeniden sayımı (verify-results & layer-attribution)',
        'commit': 'c5d74bc · 26fb731 (CI #31)',
        'scope': '5 MATCH (Set C, Regex, Set D, Injection, RAG) ve layer-attribution toplu şema (Set C=100, Set D=50: R=38, U=12)',
        'result': '5 MATCH / PASS',
        'freshness': 'Sayısal yeniden sayım tutarlılığını doğrular; kanıt dosyalarının özgünlüğünün veya bağımsız dış denetiminin garantisi değildir.',
    },
    {
        'check': 'Denetim sonrası yerel & CI-eşdeğeri Linux kontrolleri + sentetik demo konteyneri (6 Ara)',
        'commit': 'c5d74bc (fix/post-audit-corrections)',
        'scope': 'macOS ve kök-dışı Linux (uid=1000) ruff check . + pytest -q (669 passed) + test_demo_pin + linux/amd64 demo (4/4 red, 53/53 HTTP)',
        'result': 'PASS (sentetik)',
        'freshness': 'Tarihsel: demo tekerleği aşağıdaki satırda yeniden sabitlendi. GitHub Actions PR koşusu ve canlı v2 gece hattı henüz doğrulanmadı.',
    },
    {
        'check': 'Güvenilirlik sayfası cümle düzeltmesi sonrası demo tekerleği yeniden sabitleme + konteyner (6 Ara)',
        'commit': 'fix/post-audit-corrections (817a39b sonrası)',
        'scope': 'macOS 2 özdeş derleme + linux/amd64 eşleşme (739623d3…) + kök-dışı Linux ruff/pytest/verify-results + linux/amd64 demo (4/4 red, 47/47 HTTP)',
        'result': 'PASS (sentetik)',
        'freshness': 'Tarihsel: aşağıdaki satır daha yeni bir doğrulamadır.',
    },
    {
        'check': 'Yayın öncesi bağımsız denetim düzeltmesi: db-maintenance yeniden yoklama + regresyon testleri (6 Ara)',
        'commit': 'fix/post-audit-corrections (e82789a sonrası)',
        'scope': 'macOS ve kök-dışı Linux (uid=1000, Node 22) ruff check . + pytest -q + verify-results (5 MATCH) + layer-attribution',
        'result': 'PASS (sentetik)',
        'freshness': 'Yayın, v2’nin canlı kullanıma hazır olduğunu göstermez; canlı v2 gece hattı henüz doğrulanmadı (GitHub Actions: aşağıdaki satır).',
    },
    {
        'check': 'GitHub Actions tests.yml: PR #2 koşusu ve birleştirme sonrası main koşusu (6 Ara)',
        'commit': 'b748e86 (PR başı) ve e97b224 (main birleştirme kaydı)',
        'scope': 'ubuntu, Python 3.12, Node 22: ruff check . + pytest -q (675 passed) + verify-results (5 MATCH) + layer-attribution',
        'result': 'PASS (sentetik)',
        'freshness': 'CI yalnız sentetik veriyle koşar; canlı v2 gece hattı ve canlı kullanıma hazır olma henüz doğrulanmadı.',
    },
)

# 7. Governance, HITL, LangGraph, MCP, n8n and web security controls
GOVERNANCE_CONTROLS = (
    {
        'component': 'HITL 1 · Sabah listesi kontrolü (/day/<gün> → /kontroller)',
        'mechanism': (
            'POST /review kararları ekleme-tabanlı review_log.jsonl dosyasına, incelenen çıkarımla birlikte yazar; '
            'son karar yalnız aynı çıkarım için geçerlidir. Değerler değişirse kayıt yeniden kontrol bekler.'
        ),
        'safeguard': (
            'Çıkarılan tutarı sessizce değiştirmez; DuckDB yazma kilidi tutmaz; yalnızca kontrol listesindeki '
            'news_id kabul edilir. Form, analistin gördüğü çıkarımın özetini taşır; sayfa açıkken değerler '
            'değiştiyse karar kaydedilmez (409).'
        ),
    },
    {
        'component': 'HITL 2 · Masa e-posta onayı (/onay · approvals.py + mail_mcp.py)',
        'mechanism': 'LangGraph interrupt() + SqliteSaver + mail_queue.sqlite (BEGIN IMMEDIATE, final_decision kısmi benzersiz indeks).',
        'safeguard': (
            'Middleware yalnızca 127.0.0.1 erişimine izin verir. Ret için gerekçe zorunludur; başarısız gönderim '
            'isteği kapatmaz veya sessizce tekrarlamaz. @ni-c/smtp-mcp (0.2.0 sabit) yalnız @masa.local izin listesine '
            've ELICITATION=true koşuluna bağlıdır (7/7 dış adres engellendi); gövdede tutar veya bildirim metni yoktur.'
        ),
    },
    {
        'component': 'LangGraph Araştırma Asistanı (assistant/agent.py)',
        'mechanism': 'Kısıtlı yönlendirici (route → validate → ölçülü araç) + 5 adımlı şirket özeti akışı.',
        'safeguard': 'Sayılar ve KAP bağlantıları daima Python kodundan üretilir; dil modeli serbest sayı veya bağlantı uyduramaz.',
    },
    {
        'component': 'Yerel Salt Okunur MCP Sunucusu (web/mcp_server.py)',
        'mechanism': 'FastMCP · yalnız stdio aktarımı · 5 salt okunur araç (morning_list, company_history, search_disclosures, why_moved, company_brief).',
        'safeguard': 'Yalnız yerel istemciler içindir; lisanslı veri nedeniyle bulut istemcilerine bağlanmamalıdır (10/10 + 2/2 eşitlik, 0,011 sn).',
    },
    {
        'component': 'n8n Masa Yönlendirme (n8n/desk_routing.json)',
        'mechanism': 'Yalnız taşıyıcı iş akışı: /api/v1/desks/<gün> JSON çıktısını masa başına ayırıp yerel Mailpit SMTP’ye iletir.',
        'safeguard': 'Masa seçimi, sıra ve metin tamamen Python kodunda (desks.py) üretilir; telemetri ve sürüm bildirimleri kapalıdır (0 tutar sızıntısı, 15 gün / 33 e-posta).',
    },
    {
        'component': 'Web Güvenlik Kontrolleri (web/app.py & panel.py)',
        'mechanism': 'Sıkı CSP (default-src none; style-src unsafe-inline; form-action self), sıfır JavaScript, Swagger/OpenAPI kapalı.',
        'safeguard': (
            'Host DNS-rebinding izin listesi (127.0.0.1, localhost, panel), POST Origin denetimi, SameSite=Strict tema çerezi, '
            'gövde boyut sınırı (MAX_FORM 4096 B / kart 240.000 B → 400/413), tam HTML kaçırma ve kap.org.tr URL izin listesi.'
        ),
    },
)

# 8. Automation boundary: what code does alone, where a person decides, and the published evidence.
# Every number comes from docs/results.md; mechanism rows say so instead of showing a rate.
AUTOMATION_BOUNDARY = (
    {
        'step': 'Gece toplama',
        'actor': 'Kod (zamanlayıcı 23:43 · v1 tarihsel)',
        'human': 'Yok. Açık init-db + db-maintenance; pull.lock ile günde en fazla 1 çekim; yalnız OK durumu sabah listesini üretir.',
        'evidence': 'Mekanizma (sentetik eşzamanlı süreç ve E2E testleriyle kapsandı); canlı v2 davranışı ve toplama başarı oranı ölçülmedi.',
        'limit': 'PARTIAL, FAILED (MarkerCorrupt veya DB hataları dahil) veya PULL_BUSY = 5 durumunda liste yayımlanmaz.',
    },
    {
        'step': 'Çıkarım ve doğrulama',
        'actor': 'Yerel LLM (iki okuma) + kod kontrolleri + Matriks çapraz kontrolü + kaynak cümle kontrolü',
        'human': 'İşaretli kayıt “KONTROL ET” olarak ayrılır. Kod tutarı değiştirmez, yalnız işaret ekler.',
        'evidence': (
            'Set C, tek okuma + kod kontrolleri (iki okuma, Matriks çapraz kontrolü ve kaynak cümle kontrolü '
            'bu sette ölçülmedi): 1/100 sessiz hata (%95 üst sınır %4,7). Set D, canlı hattın katmanları, '
            'her okuma ayrı: A 11/50, B 10/50 (%20–22). İki okuma uyuşmazlık bayrağıyla (gece listesinde '
            'benimsenen): A tabanı 11/50, B tabanı 13/50 (python main.py layer-attribution).'
        ),
        'limit': 'Set D oranı bir deney ölçümüdür; canlı operasyondaki işaret oranı ölçülmedi.',
    },
    {
        'step': 'Önceliklendirme',
        'actor': 'Kod (sıralama v2: uzun sözleşme, sonra TL tutarı)',
        'human': 'Yok. Analist listeyi kendi önceliğiyle okur.',
        'evidence': 'Yazarın kör “önce bakardım” seçimiyle uyum: AUC 0,877, ilk tercih 11/12 (12 gün).',
        'limit': 'Fiyat, getiri veya yön tahmini değildir.',
    },
    {
        'step': 'Mühürleme',
        'actor': 'Kod (SHA-256 özeti + telefon bildirimindeki ilk 16 karakter)',
        'human': 'Yok.',
        'evidence': 'İleriye dönük testte 3 mühürlü gün sağlam (INTACT).',
        'limit': 'Değişiklik tespitidir; yerel dosyaya karşı mutlak değiştirilemezlik garantisi değildir.',
    },
    {
        'step': 'Analist kontrolü (insan onayı 1)',
        'actor': 'İnsan (panelde gün sayfası)',
        'human': (
            '“Doğru (KAP metniyle kontrol ettim)” ya da “Yanlış (çıkarım hatalı)”. Son karar yalnız aynı çıkarım '
            'için geçerlidir; çıkarılan değerler değişirse kayıt yeniden kontrol bekler.'
        ),
        'evidence': 'Yazarın panel kararları: ilk gün 6 işaretin 3’ü gerçek çıkarım hatası; 22 Kas’a kadar 8 kararın 5’i.',
        'limit': 'Anekdot, küçük örneklem, önceden kural yazılmadı. Analist zaman tasarrufu ölçülmedi.',
    },
    {
        'step': 'Zamanlanmış masa iletimi (n8n, 07:30)',
        'actor': 'Kod masayı ve metni seçer; n8n yalnız taşır (yerel Mailpit)',
        'human': 'Bu yolda ayrı onay adımı yok. E-postada tutar veya bildirim metni bulunmaz.',
        'evidence': '15 gün, 43 kayıt, 33 e-posta: 0 kayıp, 0 tekrar, 0 yanlış masa, 0 tutar sızıntısı.',
        'limit': 'Masanın doğru alıcı olup olmadığını ölçmez.',
    },
    {
        'step': 'İsteğe bağlı masa e-postası (insan onayı 2)',
        'actor': 'İnsan onayı → kayıtlı MCP e-posta sunucusu (smtp-mcp 0.2.0)',
        'human': 'Onayla ya da gerekçeyle reddet. Gün ve masa başına tek nihai karar. LLM ajanı bu araca erişemez.',
        'evidence': '12 seçilmiş vaka: izin listesi dışı adres 7/7 engellendi, reddedilen 0 gönderim, onaylanan tam 1, tekrar 0.',
        'limit': 'Testte onay otomatik verildi: mekanizmayı gösterir, insanın dikkatini ve saldırgan kapsamı ölçmez.',
    },
)

# How a decision is recorded, read from web/approvals.py and the review log contract.
APPROVAL_FLOW = {
    'review': (
        ('Bekliyor', 'İşaretli kayıt gün sayfasında “KONTROL ET” ile görünür; kaynak cümle ve gerekçe yanındadır.'),
        ('Karar', 'Analist KAP metnine bakar ve “Doğru” ya da “Yanlış” seçer; isterse gerekçe yazar.'),
        ('Kayıt', 'news_id, gün, karar, gerekçe ve zaman ekleme-tabanlı günlüğe yazılır. Çıkarılan tutar değişmez.'),
    ),
    'mail': (
        ('Sıra', 'Gün ve masa için tek istek açılır; aynı istek ikinci kez sıraya alınmaz.'),
        ('Bekleme', 'Akış (LangGraph interrupt) e-posta taslağında durur; taslak tam metniyle gösterilir.'),
        ('Karar', '“Onayla” ya da “Gerekçeli reddet”. Ret gerekçesi zorunludur.'),
        ('Denetim', 'Sonuç kaydedilir. Gönderim hatası isteği kapatmaz ve sessizce tekrarlanmaz.'),
    ),
}

GOVERNANCE_LIMITS_NOTE = (
    'Bu sayfada listelenen kontroller tanımlı operasyonel ve güvenlik risklerini sınırlar; '
    'mutlak güvenlik, sıfır hata veya üretim ortamına hazır olma (production readiness) garantisi vermez. '
    'Canlı şirket ortamı için harici kimlik doğrulama (SSO), merkezi yedekleme, sürekli izleme ve bağımsız denetim gerekir.'
)
