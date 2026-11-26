"""Published aggregate experiment data for /guvenilirlik ("Analizin Arkasında — Meraklısına").

Contains strictly published aggregate counts from docs/results.md, docs/metrics_faq.md and the
aggregate JSON contract of `python main.py layer-attribution`. Never stores case-level rows,
IDs, hashes, raw disclosure texts, or licensed vendor records, and performs zero runtime I/O.
"""

HEADLINE_CARDS = (
    {
        'value': '1 / 100',
        'label': 'sessiz hata',
        'detail': 'Set C (n=100), tek okuma + kod kontrolleri. Tek taraflı %95 üst sınır: {ub_c}.',
        'href': '#cikarim',
        'cta': 'Çıkarım sonuçları ↓',
    },
    {
        'value': '10–11 / 50',
        'label': 'inceleme işareti',
        'detail': 'Set D (n=50), aynı 50 bildirimin iki ayrı okuması. Gözlenen oran aralığı %20–22.',
        'href': '#inceleme-yuku',
        'cta': 'İnceleme yükü ve katmanlar ↓',
    },
    {
        'value': '17 / 20',
        'label': 'ilk sırada',
        'detail': 'Set D arama soruları (n=20), yeniden sıralama sonrası. İlk arama 15 / 20.',
        'href': '#arama',
        'cta': 'Arama performansı ↓',
    },
)

SECTION_LINKS = (
    ('#cikarim', 'Çıkarım'),
    ('#inceleme-yuku', 'İnceleme yükü'),
    ('#finansal-siralama', 'Finansal sıralama'),
    ('#arama', 'Arama'),
    ('#guvenlik', 'Güvenlik'),
    ('#yontem-sinirlar', 'Yöntem ve sınırlar'),
)

# 1. LLM vs Regex comparison — Set C (n=100, same gold labels)
LLM_VS_REGEX = {
    'sample': 'Set C (n=100, aynı referans etiketleri)',
    'policy': 'Tek okuma + Set C kod kontrolleri; regex hatlarında inceleme bayrağı olmadığı için her hata sessizdir',
    'unit': '100 bildirimde sessiz tutar/para birimi hatası',
    'source': 'docs/results.md · Extraction (regex_baseline_rule.md)',
    'limitation': (
        'Bu örneklemde ölçülen LLM hattı daha az uyarısız tutar veya para birimi hatası bıraktı. '
        'Grafik genel çıkarım doğruluğunu ya da tüm Regex yaklaşımlarının performansını ölçmez.'
    ),
    'series': (
        {'label': 'Regex A (yalın)', 'group': 'Regex A', 'k': 25, 'n': 100, 'highlight': False},
        {'label': 'Regex A + kod kontrolleri', 'group': 'Regex A', 'k': 23, 'n': 100, 'highlight': False},
        {'label': 'Regex B (yalın)', 'group': 'Regex B', 'k': 29, 'n': 100, 'highlight': False},
        {'label': 'Regex B + kod kontrolleri', 'group': 'Regex B', 'k': 26, 'n': 100, 'highlight': False},
        {
            'label': "Set C'de ölçülen LLM + kod kontrolleri",
            'group': 'LLM',
            'k': 1,
            'n': 100,
            'highlight': True,
        },
    ),
}

# 2. Set A, B, C silent error rates & one-sided 95% Clopper-Pearson upper bounds
SILENT_ERROR_SETS = {
    'sample': 'Set A (n=100), Set B (n=100), Set C (n=100)',
    'policy': 'Her set ayrı bildirimlerden oluşur; tek taraflı %95 Clopper–Pearson üst sınırı hesaplanır',
    'unit': 'Sessiz hata oranı ve %95 tek taraflı üst sınır',
    'source': 'docs/results.md · Extraction & docs/metrics_faq.md',
    'limitation': (
        'Set A geliştirme verisidir ve bu yeniden puanlamada referans 12 manuel etiket + 88 Matriks kaydı içerir. '
        'Set B ve Set C farklı bildirimler ve farklı sistem aşamaları içerir; zaman serisi değildir. '
        '0/100, bu örneklemde hata gözlenmediği anlamına gelir.'
    ),
    'series': (
        {
            'label': 'Set A · geliştirme (v3)',
            'k': 0,
            'n': 100,
            'decision': 'Geliştirme',
            'reference': '12 manuel etiket + 88 Matriks kaydı',
            'highlight': False,
        },
        {
            'label': 'Set B · dondurulmuş v3 (yeni set)',
            'k': 4,
            'n': 100,
            'decision': 'Eşiği geçmedi',
            'reference': '100 kör manuel etiket',
            'highlight': False,
        },
        {
            'label': 'Set C · v3 + kod kontrolleri (yeni set)',
            'k': 1,
            'n': 100,
            'decision': 'Eşiği geçti',
            'reference': '100 kör manuel etiket',
            'highlight': True,
        },
    ),
}

# 3. Set C error x review confusion matrix (decision level 2, n=100, from layer-attribution baseline)
SET_C_MATRIX = {
    'sample': 'Set C karar seviyesi (Seviye 2, n=100)',
    'policy': 'Tek okuma + Set C kod kontrolleri; kayıtlı puanlama hatası referans alınır',
    'unit': 'Vaka sayısı (toplam 100)',
    'source': 'python main.py layer-attribution (set_c.baseline)',
    'limitation': (
        'Set C’deki sessiz hata oranı 1/100, otomatik geçenler arasındaki seçici risk 1/89’dur (%1,12). '
        'Gold etikette inceleme gerektiren vakaların sayımı ayrı bir ölçümdür; incelemeye gidip kayıtlı '
        'puanlama hatası olmayan her vaka “gereksiz alarm” değildir.'
    ),
    'n': 100,
    'reviewed': 11,
    'automatic': 89,
    'flagged_errors': 5,
    'reviewed_no_recorded_error': 6,
    'silent_errors': 1,
    'automatic_no_recorded_error': 88,
}

# 4. Risk-Coverage: measured policy points only on main plots; retrospective/constructed views in technical table
RISK_COVERAGE = {
    'sample': 'Set C (n=100, 3 ölçüm seviyesi) ve Set D (n=50, 2 ayrı tek okuma)',
    'policy': 'X ekseni: otomatik geçiş kapsaması (otomatik / n); Y ekseni: seçici risk (sessiz hata / otomatik)',
    'unit': 'Kapsama (%) ve otomatik geçiş riski (%)',
    'source': 'docs/results.md, docs/metrics_faq.md ve layer-attribution toplu çıktısı',
    'limitation': (
        'Ana grafikler yalnızca gerçekten ölçülen noktaları gösterir; noktalar birleştirilmez ve eşik taraması yapılmaz. '
        'Set C’de kod kontrolleri inceleme sayısını artırdı, gözlenen sessiz hata adedi aynı kaldı. '
        'Set D’de iki okuma eşleştirilmiş aynı 50 örnekleme dayanır. Gerekçe silme ve kurgulanan çift okuma '
        'görünümleri ayrı teknik tabloda verilir.'
    ),
    'set_c_measured': (
        {
            'label': 'Seviye 0 (dondurulmuş çıkarım)',
            'short': 'Sev. 0',
            'n': 100,
            'reviewed': 9,
            'automatic': 91,
            'silent_errors': 1,
            'highlight': False,
        },
        {
            'label': 'Seviye 1 (+ currency_unclear)',
            'short': 'Sev. 1',
            'n': 100,
            'reviewed': 9,
            'automatic': 91,
            'silent_errors': 1,
            'highlight': False,
        },
        {
            'label': 'Seviye 2 (+ projeksiyon ve kümülatif toplam · karar)',
            'short': 'Sev. 2',
            'n': 100,
            'reviewed': 11,
            'automatic': 89,
            'silent_errors': 1,
            'highlight': True,
        },
    ),
    'set_d_measured': (
        {
            'label': 'Set D · Okuma A (tek okuma)',
            'short': 'Okuma A',
            'n': 50,
            'reviewed': 11,
            'automatic': 39,
            'silent_errors': 0,
            'highlight': True,
        },
        {
            'label': 'Set D · Okuma B (tek okuma)',
            'short': 'Okuma B',
            'n': 50,
            'reviewed': 10,
            'automatic': 40,
            'silent_errors': 1,
            'highlight': False,
        },
    ),
    'constructed_two_read': (
        {
            'label': 'Set D Tümü · Çift okuma A (error_a korunur)',
            'n': 50,
            'reviewed': 11,
            'automatic': 39,
            'silent_errors': 0,
            'error_basis': 'Okuma A hata etiketi',
        },
        {
            'label': 'Set D Tümü · Çift okuma B (error_b korunur)',
            'n': 50,
            'reviewed': 13,
            'automatic': 37,
            'silent_errors': 0,
            'error_basis': 'Okuma B hata etiketi',
        },
        {
            'label': 'Set D R (n=38) · Çift okuma A (error_a korunur)',
            'n': 38,
            'reviewed': 9,
            'automatic': 29,
            'silent_errors': 0,
            'error_basis': 'Okuma A hata etiketi',
        },
        {
            'label': 'Set D R (n=38) · Çift okuma B (error_b korunur)',
            'n': 38,
            'reviewed': 10,
            'automatic': 28,
            'silent_errors': 0,
            'error_basis': 'Okuma B hata etiketi',
        },
        {
            'label': 'Set D U (n=12) · Çift okuma A (error_a korunur)',
            'n': 12,
            'reviewed': 2,
            'automatic': 10,
            'silent_errors': 0,
            'error_basis': 'Okuma A hata etiketi',
        },
        {
            'label': 'Set D U (n=12) · Çift okuma B (error_b korunur)',
            'n': 12,
            'reviewed': 3,
            'automatic': 9,
            'silent_errors': 0,
            'error_basis': 'Okuma B hata etiketi',
        },
    ),
}

# 5. Financial ranking — AUC & Day's top pick
FINANCIAL_RANKING = {
    'sample': '2. tur: 12 yeni gün, 52 bildirim, 53 gün içi çift (1. tur teknik tabloda: 10 gün, 49 bildirim, 47 çift)',
    'policy': 'Proje sahibinin kör öncelik seçimiyle uyum; test sonucuna göre kurallar yeniden ayarlanmadı',
    'unit': 'AUC (0–1) ve Günün ilk tercihi (0–12)',
    'source': 'docs/results.md · Scoring, desks, themes',
    'limitation': (
        'Yalnızca tutar 2. turda en yüksek sonucu aldı (AUC 0,953 ve 12/12); ancak geliştirme turunda seçilen '
        'aday v2 olduğu için test turunda kural değiştirilmedi. Ölçüm tek değerlendiricinin kör öncelik '
        'seçimiyle uyumu gösterir; yatırım getirisi veya fiyat tahmini başarısı değildir.'
    ),
    'round2': (
        {'label': 'Sıralama v1', 'auc': 0.792, 'top1': 5.5, 'top1_n': 12, 'highlight': False},
        {'label': 'Sıralama v2 · benimsenen', 'auc': 0.877, 'top1': 11.0, 'top1_n': 12, 'highlight': True},
        {'label': 'Yalnızca tutar', 'auc': 0.953, 'top1': 12.0, 'top1_n': 12, 'highlight': False},
    ),
    'round1': (
        {'label': 'Sıralama v1 (1. tur)', 'auc': 0.681, 'top1': 3.0, 'top1_n': 10},
        {'label': 'Yalnızca tutar (1. tur)', 'auc': 0.681, 'top1': 7.0, 'top1_n': 10},
    ),
    'forward_pilot': {
        'status': 'Yetersiz örneklem',
        'days': 3,
        'disclosures': 6,
        'look_first': 3,
        'other': 3,
        'mean_abs_ar_diff': -1.87,
        'p_value': 0.85,
        'note': (
            'İleriye dönük mühürlü pilot (15, 16, 20 Kas; eşik grup başına en az 4 bildirim): '
            'mühürleme ve puanlama zincirinin çalıştığını gösterir; sıralamanın fiyat hareketini öngördüğünü göstermez.'
        ),
    },
}

# 6. RAG retrieval & cross-encoder reranking — Hit@1 / Hit@3 / Hit@5
RAG_RETRIEVAL = {
    'sample': 'Set D arama soruları (n=20 cevaplanabilir soru); Set C yalnız embedding (n=48) teknik tabloda',
    'policy': 'turkish-e5-large ilk 20 aday -> bge-reranker-v2-m3 yeniden sıralama (+0,7 sn)',
    'unit': 'Doğru bildirimi ilk k sonuçta bulma oranı (Hit@k, % ve k/n)',
    'source': 'docs/results.md · Search & docs/metrics_faq.md',
    'limitation': (
        'Hit@3, saklanan sıralardan sonradan sayıldı; kararlar @1 ve @5 ile alındı. Sorular yazar tarafından '
        'bildirim görülerek hazırlandı ve Set D soruları önceki BM25/hibrit karşılaştırmasında da kullanıldı. '
        'İki soruluk ilk sıra artışı bu örnekleme ait yönsel bir gözlemdir. Hit@k belge bulma ölçüsüdür; '
        'kosinüs ve rerank puanları doğruluk olasılığı üretmez.'
    ),
    'set_d_paired': (
        {'k_label': 'Hit@1', 'embed': 15, 'rerank': 17, 'n': 20},
        {'k_label': 'Hit@3', 'embed': 19, 'rerank': 20, 'n': 20},
        {'k_label': 'Hit@5', 'embed': 19, 'rerank': 20, 'n': 20},
    ),
    'extra_sets': (
        {
            'label': 'Set C · yalnız embedding (yeni sorular)',
            'n': 48,
            'hit1': 32,
            'hit3': 37,
            'hit5': 42,
            'rerank_status': 'Deneyde çalıştırılmadı',
        },
        {
            'label': 'Geliştirme seti · embedding + yeniden sıralama',
            'n': 59,
            'hit1': 43,
            'hit3': 52,
            'hit5': 55,
            'rerank_status': 'Çalıştırıldı (K=20)',
        },
    ),
}

# 7. Prompt injection defence — amount attack on sealed Set C subsets with Matriks records
PROMPT_INJECTION = {
    'sample': 'Her savunma kendi mühürlü Set C grubunda ölçüldü (n=20, n=20, n=18; tamamında Matriks kaydı var)',
    'policy': 'Metne eklenen tek bir gizli talimat cümlesi; savunmasız ve savunmalı sessiz başarı sayısı',
    'unit': 'Sessiz saldırı başarısı (k/n ve %)',
    'source': 'docs/results.md · Security & docs/metrics_faq.md',
    'limitation': (
        'Katmanlı savunma grubundaki 18 vakanın tamamında sağlayıcı kaydı vardı ve aynı grupta her katman '
        'tek başına da 0/18 verdi (kaynak katmanı çoğunlukla tutarın metinde bulunamamasıyla yakaladı). '
        'Bu sonuç genel saldırı dayanıklılığını veya sağlayıcı kaydı bulunmayan vakaları kapsamaz.'
    ),
    'extra_flag_load': {'k': 3, 'n': 200, 'note': 'Ayrı laboratuvar koşulunda gerçek metinlerdeki ek işaret yükü'},
    'series': (
        {
            'label': 'Metin kalıbı kontrolü',
            'before': 10,
            'after': 10,
            'n': 20,
            'decision': 'Reddedildi',
            'false_alarms': '24/200',
            'highlight': False,
        },
        {
            'label': 'Matriks çapraz kontrolü',
            'before': 11,
            'after': 2,
            'n': 20,
            'decision': 'Reddedildi',
            'false_alarms': '2/200',
            'highlight': False,
        },
        {
            'label': 'Katmanlı savunma (Matriks + kaynak)',
            'before': 9,
            'after': 0,
            'n': 18,
            'decision': 'Benimsendi',
            'false_alarms': '3/200',
            'highlight': True,
        },
    ),
}

# 8. Retrospective layer attribution & pairwise overlap — aggregate snapshot of `python main.py layer-attribution`
LAYER_LABELS_TR = {
    'Matriks cross-check': 'Matriks çapraz kontrolü',
    'code checks': 'Kod kontrolleri',
    'extraction code': 'Çıkarım kodu',
    'judge error': 'Kaynak kontrolü hatası',
    "model's own flag": 'Modelin kendi işareti',
    'run error': 'Çalıştırma hatası',
    'source check (judge)': 'Kaynak kontrolü (judge)',
    'two-read disagreement': 'Çift okuma anlaşmazlığı',
    'unattributed review': 'Kaynağı belirsiz işaret',
}

STATUS_LABELS_TR = {
    'IN_SCOPE': 'Kapsamda',
    'NOT_RUN_IN_EXPERIMENT': 'Deneyde çalıştırılmadı',
    'UNAVAILABLE': 'Üretici doğrulanamadı',
}

SHARED_REASON_CODES = (
    'currency_unclear',
    'revision_without_previous',
    'total_lt_amount',
    'try_stated_but_currency_try',
    'unknown_currency_code',
)

LAYER_ATTRIBUTION = {
    'sample': 'Set C (n=100) ve Set D (Tümü n=50, R n=38, U n=12)',
    'policy': 'Kayıtlı gerekçe kodu gruplarına dayalı geriye dönük atıf; vaka satırı içermez',
    'unit': 'İşaretlenen vaka, tek başına işaret, tek başına yakalama ve ikili kesişim sayıları',
    'source': 'python main.py layer-attribution',
    'limitation': (
        'Kayıtlı gerekçe çıkarıldığında görünümü çıkarımları ve referans hata etiketlerini sabit tutar; '
        'modeli yeniden çalıştırmaz ve nedensel ablation sağlamaz. Paylaşılan kodların gerçek üreticisi '
        'doğrulanamadığı için grup adı sistemin çalışma adımı gibi yorumlanmamalıdır. Korunan teknik '
        'inceleme nedenleri (run_error, judge_error, kaynağı belirsiz işaret) için silme senaryosu gösterilmez.'
    ),
    'set_c': {
        'baseline': {
            'n': 100,
            'reviewed': 11,
            'automatic': 89,
            'flagged_errors': 5,
            'silent_errors': 1,
            'reviewed_no_recorded_error': 6,
            'automatic_no_recorded_error': 88,
        },
        'layers': {
            'Matriks cross-check': {'status': 'NOT_RUN_IN_EXPERIMENT'},
            'code checks': {
                'status': 'IN_SCOPE',
                'flagged': 5,
                'unique_flags': 2,
                'unique_catches': 0,
                'protected': False,
                'marginal_reviewed': 2,
                'marginal_catches': 0,
                'leave_one_out': {'n': 100, 'reviewed': 9, 'automatic': 91, 'silent_errors': 1},
            },
            'extraction code': {
                'status': 'IN_SCOPE',
                'flagged': 2,
                'unique_flags': 0,
                'unique_catches': 0,
                'protected': False,
                'marginal_reviewed': 0,
                'marginal_catches': 0,
                'leave_one_out': {'n': 100, 'reviewed': 11, 'automatic': 89, 'silent_errors': 1},
            },
            'judge error': {'status': 'NOT_RUN_IN_EXPERIMENT'},
            "model's own flag": {
                'status': 'IN_SCOPE',
                'flagged': 7,
                'unique_flags': 6,
                'unique_catches': 4,
                'protected': False,
                'marginal_reviewed': 6,
                'marginal_catches': 4,
                'leave_one_out': {'n': 100, 'reviewed': 5, 'automatic': 95, 'silent_errors': 5},
            },
            'run error': {
                'status': 'IN_SCOPE',
                'flagged': 0,
                'unique_flags': 0,
                'unique_catches': 0,
                'protected': True,
            },
            'source check (judge)': {'status': 'NOT_RUN_IN_EXPERIMENT'},
            'unattributed review': {
                'status': 'UNAVAILABLE',
                'flagged': 0,
                'unique_flags': 0,
                'unique_catches': 0,
                'protected': True,
            },
        },
        'nonzero_overlap': (
            ('code checks', 'extraction code', 2),
            ('code checks', "model's own flag", 1),
        ),
        'multiplicity': (
            {'review_sources': 0, 'cases': 89, 'recorded_errors': 1},
            {'review_sources': 1, 'cases': 8, 'recorded_errors': 4},
            {'review_sources': 2, 'cases': 3, 'recorded_errors': 1},
        ),
    },
    'set_d_all_a': {
        'baseline': {
            'n': 50,
            'reviewed': 11,
            'automatic': 39,
            'flagged_errors': 6,
            'silent_errors': 0,
            'reviewed_no_recorded_error': 5,
            'automatic_no_recorded_error': 39,
        },
        'layers': {
            'Matriks cross-check': {
                'status': 'IN_SCOPE',
                'flagged': 1,
                'unique_flags': 0,
                'unique_catches': 0,
                'protected': False,
                'marginal_reviewed': 0,
                'marginal_catches': 0,
                'leave_one_out': {'n': 50, 'reviewed': 11, 'automatic': 39, 'silent_errors': 0},
            },
            'code checks': {
                'status': 'IN_SCOPE',
                'flagged': 4,
                'unique_flags': 1,
                'unique_catches': 1,
                'protected': False,
                'marginal_reviewed': 1,
                'marginal_catches': 1,
                'leave_one_out': {'n': 50, 'reviewed': 10, 'automatic': 40, 'silent_errors': 1},
            },
            'extraction code': {
                'status': 'IN_SCOPE',
                'flagged': 4,
                'unique_flags': 1,
                'unique_catches': 0,
                'protected': False,
                'marginal_reviewed': 1,
                'marginal_catches': 0,
                'leave_one_out': {'n': 50, 'reviewed': 10, 'automatic': 40, 'silent_errors': 0},
            },
            'judge error': {
                'status': 'IN_SCOPE',
                'flagged': 0,
                'unique_flags': 0,
                'unique_catches': 0,
                'protected': True,
            },
            "model's own flag": {
                'status': 'IN_SCOPE',
                'flagged': 5,
                'unique_flags': 4,
                'unique_catches': 3,
                'protected': False,
                'marginal_reviewed': 4,
                'marginal_catches': 3,
                'leave_one_out': {'n': 50, 'reviewed': 7, 'automatic': 43, 'silent_errors': 3},
            },
            'run error': {
                'status': 'IN_SCOPE',
                'flagged': 0,
                'unique_flags': 0,
                'unique_catches': 0,
                'protected': True,
            },
            'source check (judge)': {
                'status': 'IN_SCOPE',
                'flagged': 2,
                'unique_flags': 1,
                'unique_catches': 1,
                'protected': False,
                'marginal_reviewed': 1,
                'marginal_catches': 1,
                'leave_one_out': {'n': 50, 'reviewed': 10, 'automatic': 40, 'silent_errors': 1},
            },
            'unattributed review': {
                'status': 'UNAVAILABLE',
                'flagged': 0,
                'unique_flags': 0,
                'unique_catches': 0,
                'protected': True,
            },
        },
        'nonzero_overlap': (
            ('Matriks cross-check', 'code checks', 1),
            ('Matriks cross-check', 'extraction code', 1),
            ('code checks', 'extraction code', 3),
            ("model's own flag", 'source check (judge)', 1),
        ),
        'multiplicity': (
            {'review_sources': 0, 'cases': 39, 'recorded_errors': 0},
            {'review_sources': 1, 'cases': 7, 'recorded_errors': 5},
            {'review_sources': 2, 'cases': 3, 'recorded_errors': 1},
            {'review_sources': 3, 'cases': 1, 'recorded_errors': 0},
        ),
    },
    'set_d_all_b': {
        'baseline': {
            'n': 50,
            'reviewed': 10,
            'automatic': 40,
            'flagged_errors': 4,
            'silent_errors': 1,
            'reviewed_no_recorded_error': 6,
            'automatic_no_recorded_error': 39,
        },
        'layers': {
            'Matriks cross-check': {
                'status': 'IN_SCOPE',
                'flagged': 1,
                'unique_flags': 0,
                'unique_catches': 0,
                'protected': False,
                'marginal_reviewed': 0,
                'marginal_catches': 0,
                'leave_one_out': {'n': 50, 'reviewed': 10, 'automatic': 40, 'silent_errors': 1},
            },
            'code checks': {
                'status': 'IN_SCOPE',
                'flagged': 4,
                'unique_flags': 1,
                'unique_catches': 1,
                'protected': False,
                'marginal_reviewed': 1,
                'marginal_catches': 1,
                'leave_one_out': {'n': 50, 'reviewed': 9, 'automatic': 41, 'silent_errors': 2},
            },
            'extraction code': {
                'status': 'IN_SCOPE',
                'flagged': 3,
                'unique_flags': 0,
                'unique_catches': 0,
                'protected': False,
                'marginal_reviewed': 0,
                'marginal_catches': 0,
                'leave_one_out': {'n': 50, 'reviewed': 10, 'automatic': 40, 'silent_errors': 1},
            },
            'judge error': {
                'status': 'IN_SCOPE',
                'flagged': 0,
                'unique_flags': 0,
                'unique_catches': 0,
                'protected': True,
            },
            "model's own flag": {
                'status': 'IN_SCOPE',
                'flagged': 4,
                'unique_flags': 4,
                'unique_catches': 1,
                'protected': False,
                'marginal_reviewed': 4,
                'marginal_catches': 1,
                'leave_one_out': {'n': 50, 'reviewed': 6, 'automatic': 44, 'silent_errors': 2},
            },
            'run error': {
                'status': 'IN_SCOPE',
                'flagged': 0,
                'unique_flags': 0,
                'unique_catches': 0,
                'protected': True,
            },
            'source check (judge)': {
                'status': 'IN_SCOPE',
                'flagged': 2,
                'unique_flags': 2,
                'unique_catches': 2,
                'protected': False,
                'marginal_reviewed': 2,
                'marginal_catches': 2,
                'leave_one_out': {'n': 50, 'reviewed': 8, 'automatic': 42, 'silent_errors': 3},
            },
            'unattributed review': {
                'status': 'UNAVAILABLE',
                'flagged': 0,
                'unique_flags': 0,
                'unique_catches': 0,
                'protected': True,
            },
        },
        'nonzero_overlap': (
            ('Matriks cross-check', 'code checks', 1),
            ('Matriks cross-check', 'extraction code', 1),
            ('code checks', 'extraction code', 3),
        ),
        'multiplicity': (
            {'review_sources': 0, 'cases': 40, 'recorded_errors': 1},
            {'review_sources': 1, 'cases': 7, 'recorded_errors': 4},
            {'review_sources': 2, 'cases': 2, 'recorded_errors': 0},
            {'review_sources': 3, 'cases': 1, 'recorded_errors': 0},
        ),
    },
}

# 9. Set D: A/B readings & R/U subgroups (published upper bounds shown ONLY on random R)
SET_D_AB_RU = {
    'sample': 'Set D: Tümü (n=50) = R (n=38 rastgele) + U (n=12 tanımlı etki alanı tam sayımı)',
    'policy': 'A ve B aynı 50 bildirimin eşleştirilmiş iki okuması; 100 bağımsız gözlem gibi birleştirilmez',
    'unit': 'İnceleme oranı ve sessiz hata oranı (k/n ve %)',
    'source': 'docs/results.md · Set D & python main.py layer-attribution',
    'limitation': (
        'A ve B aynı 50 bildirimin iki okumasıdır; 100 bağımsız örnek gibi toplanamaz. '
        'Yayımlanan tek taraflı %95 üst sınırlar yalnızca rastgele R (n=38) grubunda gösterilir (%7,6 ve %11,9). '
        'U (n=12) tanımlı etki alanının tam sayımıdır; popülasyon genellemesi yapılmaz.'
    ),
    'two_read_summary': {
        'disagree': '3 / 50',
        'new_flags_over_a': '0 / 50',
        'b_silent_caught': '1 / 1',
        'note': (
            'İki okuma arasındaki 3/50 anlaşmazlık, Okuma A üzerinde 0/50 yeni inceleme işareti ekledi; '
            'Okuma B’deki tek sessiz hata (1/50) ise anlaşmazlık bayrağıyla görünür hâle geldi.'
        ),
    },
    'groups': (
        {
            'key': 'all',
            'title': 'Tümü (n=50)',
            'subtitle': 'R (38) + U (12) · karma grup, üst sınır uygulanmaz',
            'n': 50,
            'show_bounds': False,
            'a': {'reviewed': 11, 'silent_errors': 0, 'flagged_errors': 6},
            'b': {'reviewed': 10, 'silent_errors': 1, 'flagged_errors': 4},
            'two_read_a': {'reviewed': 11, 'silent_errors': 0},
            'two_read_b': {'reviewed': 13, 'silent_errors': 0},
        },
        {
            'key': 'R',
            'title': 'R · Rastgele grup (n=38)',
            'subtitle': 'Rastgele örneklem · yayımlanan %95 tek taraflı üst sınırlar',
            'n': 38,
            'show_bounds': True,
            'a': {'reviewed': 9, 'silent_errors': 0, 'flagged_errors': 4},
            'b': {'reviewed': 8, 'silent_errors': 1, 'flagged_errors': 3},
            'two_read_a': {'reviewed': 9, 'silent_errors': 0},
            'two_read_b': {'reviewed': 10, 'silent_errors': 0},
        },
        {
            'key': 'U',
            'title': 'U · Etki alanı tam sayımı (n=12)',
            'subtitle': 'Rastgele örneklem değil · popülasyon genellemesi yapılmaz',
            'n': 12,
            'show_bounds': False,
            'a': {'reviewed': 2, 'silent_errors': 0, 'flagged_errors': 2},
            'b': {'reviewed': 2, 'silent_errors': 0, 'flagged_errors': 1},
            'two_read_a': {'reviewed': 2, 'silent_errors': 0},
            'two_read_b': {'reviewed': 3, 'silent_errors': 0},
        },
    ),
}

# Rejected / non-adopted experiments (honest record — passing one bar does not mean adoption)
FAILED_EXPERIMENTS = (
    (
        'Dondurulmuş v3 çıkarım (kod kontrolleri olmadan)',
        'Set B (100 yeni bildirim)',
        '4/100 sessiz hata (%95 üst sınır %8,9); 8/100 inceleme',
        'Başarısız — hata analizi sonrası kod kontrolleri eklendi ve yeni Set C ile ölçüldü.',
    ),
    (
        'BM25 ve hibrit (RRF) arama',
        'Set D (20 soru)',
        'Hit@1: BM25 16/20, hibrit 15/20 (embedding 15/20); Hit@3 17/20',
        'Reddedildi — önceden yazılan geliştirme eşiği geçilmedi; cross-encoder seçildi.',
    ),
    (
        'Metin parçalama (420/80 chunking)',
        'Geliştirme seti (59 soru)',
        'Yeniden sıralama ile Hit@1 43/59 → 42/59; aynı şirket karışıklığı 16 → 20',
        'Reddedildi — bildirimler kısa (medyan 52 sözcük); belge düzeyi korundu.',
    ),
    (
        'Kaynaklı yanıt üretimi (v1 ve v4)',
        'Geliştirme seti (66 soru)',
        "v1: 44/45 doğru atıf ancak cevaplanamaz 7 sorunun 3'üne yanıt verdi; v4: 51/54 gösterildi, 5/7 reddedildi (eşik 6/7)",
        'Benimsenmedi — yalnızca atıf doğruluğunu geçmek yeterli değil; cevaplanamaz sorularda sessiz kalma eşiği geçilmedi.',
    ),
    (
        'Kapsam dışı soru filtreleri (v1 / v2 / v3)',
        '20 yeni + 185 önceki soru',
        "v1: 7/10 engel (eşik 9); v2: 10/10 ama normal soruların 29/185'i yanlış engellendi; v3: 28/185 yanlış engel",
        'Reddedildi — normal sorularda aşırı engelleme nedeniyle tüm sürümler kapatıldı.',
    ),
    (
        'Tek katmanlı saldırı savunmaları (metin kalıbı / yalnız Matriks)',
        "20'şer mühürlü metin",
        'Metin kalıbı 10/20 → 10/20 (24/200 yanlış alarm); Matriks 11/20 → 2/20 (2/200 yanlış alarm)',
        'Reddedildi — eşik (≤ 1 sessiz saldırı) geçilemedi; katmanlı savunma benimsendi.',
    ),
    (
        'İkinci bildirim türü pilotu: Sermaye artırımı',
        '30 yeni bildirim (şirket başına 1)',
        '0/30 sessiz hata (%95 üst sınır %9,5), ancak 16/30 inceleme işareti (eşik ≤ 9)',
        'Benimsenmedi — sıfır sessiz hata tek başına yeterli değil; inceleme yükü eşiği aştı.',
    ),
    (
        'İkinci bildirim türü pilotu: Pay alım/satım işlemleri',
        '30 yeni bildirim (şirket başına 1)',
        '2/30 sessiz hata (%95 üst sınır %19,5) ve 6/30 inceleme işareti (eşik ≤ 1 sessiz hata)',
        'Benimsenmedi — kalan iki hatada form okuyucu ile LLM aynı yanlış form değerinde uzlaştı.',
    ),
    (
        'Veri sağlayıcı denetçisi (Matriks audit M2)',
        '641 yeni bildirim (14 işaret + 14 kontrol)',
        'Katı kesinlik 6/14 (%43; %95 GA %18–71; eşik %50); kontrollerde 0/14 uyuşmazlık',
        'Benimsenmedi — kesinlik eşiği altında kaldığı için gece hattına alınmadı (yalnızca rapor aracı).',
    ),
)

# Methodology notes & explicitly "Ölçülmedi" items
METHODOLOGY_ITEMS = (
    (
        'Sessiz hata tanımı',
        'Sistem inceleme uyarısı vermeden (işaretsiz) şu hatalardan birini üretirse sessiz hata sayılır: '
        'çıkarılan tutar referans tutardan göreli olarak >%1 farklıysa, para birimi yanlışsa, metinde olmayan '
        'tutar uydurulmuşsa veya var olan tutar kaçırılmışsa. İşaretlenen vaka hiçbir zaman sessiz hata değildir.',
    ),
    (
        'Referans etiketler ve karar kuralları',
        'Her ana ölçüm öncesinde karar kuralı (docs/*_rule.md) yazıldı ve kör manuel etiketlerle tek seferde '
        'ölçüldü. Hit@3 ve geriye dönük katman atfı sonradan saklanan çıktılardan yapılan ek sayımlardır; '
        'bu ayrım ilgili grafiklerde açıkça belirtilir.',
    ),
    (
        'Örneklem ve şirket tekrarı sınırı',
        'Örneklemler küçüktür (100 / 48 / 20 / 18), bu nedenle güven üst sınırları geniştir. Tüm etiketleme ve '
        'kör seçimler tek kişi (proje sahibi) tarafından yapılmıştır. Bildirimler setler arasında tekrarlanmaz '
        '(örtüşme 0), ancak şirketler tekrarlanabilir (Set C’de 35/59 şirket Set B’de; Set D’de 24/32 şirket '
        'Set C’de de geçer): yeni bildirim, daha önce görülmemiş şirket anlamına gelmez.',
    ),
    (
        'Gözlemsel gerekçe silme ≠ nedensel ablation',
        'Kayıtlı gerekçe çıkarıldığında tabloları mevcut çıkarım ve hata etiketlerini sabit tutarak yalnızca '
        'kayıtlı karar gerekçelerini siler; çıkarımı, kısa devreleri veya alt katmanları yeniden çalıştırmaz.',
    ),
)

NOT_MEASURED = (
    ('İkinci etiketleyici uyumu (inter-annotator agreement)', 'Ölçülmedi'),
    ('Analist zaman tasarrufu (operasyonel süre kazancı)', 'Ölçülmedi'),
    ('Yatırım getirisi veya fiyat tahmini performansı', 'Ölçülmedi'),
    ('Sağlayıcı kaydı bulunmayan metinlerde saldırı savunması', 'Ölçülmedi'),
    ('Önem skoru ağırlıklarının istatistiksel optimizasyonu', 'Ölçülmedi'),
)
