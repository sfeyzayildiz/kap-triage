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
        'value': '11–13 / 50',
        'label': 'inceleme işareti (çift okuma)',
        'detail': (
            'Set D (n=50), gece listesi uyuşmazlık kuralıyla A tabanı 11/50 (11→11), '
            'B tabanı 13/50 (10→13; %22–26). Tek okuma başına: A 11/50, B 10/50 (%20–22).'
        ),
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

# 2. Set A, B, C silent error rates; one-sided 95% Clopper-Pearson upper bounds for held-out B and C only
SILENT_ERROR_SETS = {
    'sample': 'Set A (n=100), Set B (n=100), Set C (n=100)',
    'policy': (
        'Her set ayrı bildirimlerden oluşur; tek taraflı %95 Clopper–Pearson üst sınırı yalnız held-out setler '
        '(Set B ve Set C) için hesaplanır. Set A geliştirme setidir (ayar bu sette yapıldı); örneklem çıkarımı '
        'desteklemez, bu yüzden güven sınırı verilmez'
    ),
    'unit': 'Sessiz hata oranı ve held-out setler için %95 tek taraflı üst sınır',
    'source': 'docs/results.md · Extraction & docs/metrics_faq.md',
    'limitation': (
        'Set A geliştirme verisidir (held-out değildir); bu satır dondurulmuş prompt ile yapılan yeniden puanlamanın '
        'sessiz hata sayısıdır ve referansı 12 manuel etiket + 88 Matriks kaydıdır. Çıkarım kartındaki 91/100, 92/100 '
        've 89/100 ise prompt sürümlerinin Matriks kaydına karşı ham tutar uyumudur: iki ayrı ölçüdür, '
        'birbiriyle karşılaştırılmaz. '
        'Set B ve Set C farklı bildirimler ve farklı sistem aşamaları içerir; zaman serisi değildir. '
        '0/100, bu örneklemde hata gözlenmediği anlamına gelir.'
    ),
    'series': (
        {
            'label': 'Set A · geliştirme (v3), sessiz hata',
            'k': 0,
            'n': 100,
            'decision': 'Geliştirme',
            'reference': '12 manuel etiket + 88 Matriks kaydı',
            'highlight': False,
            'bound': False,  # development set: no sampling inference, so no confidence bound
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
            'Tek okuma başına inceleme oranı %20–22 (A 11/50, B 10/50; R’de %21–24); benimsenen çift okuma '
            'uyuşmazlık kuralıyla %22–26 (A tabanı 11→11/50, B tabanı 10→13/50; R’de 9/38 ve 10/38, %24–26). '
            'İki okuma arasındaki 3/50 anlaşmazlık, Okuma A üzerinde 0/50 yeni inceleme işareti ekledi '
            '(B tabanı üzerinde +3/50; süre maliyeti sıfır değildir, medyan A+B 30,9 sn). A tabanlı birincil '
            'fayda gözlenmedi (A’da sessiz hata yok). İkincil rapor: Okuma B’deki tek sessiz hata (1/50) '
            'anlaşmazlık bayrağıyla işaretlenirdi.'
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

# Experiment identity cards for the demo report. Every card has the same ten fields, in this order.
# Text comes from the dated rule files (docs/*_rule.md, docs/set_c_plan.md) and docs/results.md.
# Where no rationale for a sample size was recorded, the card says so; none is invented.
EXPERIMENT_FIELDS = (
    ('why', 'Neden ölçtük?'),
    ('method', 'Yöntem'),
    ('alternatives', 'Denenen alternatifler'),
    ('set_built', 'Set nasıl kuruldu?'),
    ('n_reason', 'n ve kayıtlı gerekçesi'),
    ('baseline', 'Karşılaştırma tabanı'),
    ('criterion', 'Kriter ne zaman yazıldı?'),
    ('result', 'Sonuç'),
    ('uncertainty', 'Belirsizlik'),
    ('conclusion', 'Ne söylenebilir, ne söylenemez?'),
)

DEMO_REPORT_SECTIONS = (
    ('#cikarim', 'Çıkarım'),
    ('#inceleme-yuku', 'İnceleme yükü'),
    ('#guvenlik', 'Güvenlik'),
    ('#arama', 'Arama'),
    ('#finansal-siralama', 'Finansal sıralama'),
    ('#ileri-test', 'İleriye dönük test'),
    ('#benimsenmeyen', 'Benimsenmeyenler'),
    ('#yontem-sinirlar', 'Yöntem ve sınırlar'),
)

EXPERIMENT_CARDS = (
    {
        'anchor': 'cikarim',
        'title': 'Çıkarım: uyarısız yanlış tutar ne sıklıkla kalıyor?',
        'rule': 'docs/set_c_plan.md',
        'decision': 'Geçti',
        'decision_code': 'PASS',
        'decision_meaning': 'Set C planındaki eşik geçildi: en fazla 1/100 sessiz hata ve en fazla %15 inceleme işareti.',
        'decision_tone': 'ok',
        'analyst': (
            'Sabah listesindeki uyarısız bir tutar da KAP metniyle karşılaştırılmalıdır: '
            '100 yeni bildirimde 1 uyarısız hata gözlendi.'
        ),
        'facts': (
            ('Sessiz hata', '1/100'),
            ('%95 üst sınır', '%4,7'),
            ('İnsana gönderildi', '11/100'),
            ('Otomatik geçenlerde risk', '1/89'),
        ),
        'why': (
            'Analistin önüne konan her tutar bir karar girdisidir. Asıl risk, sistemin uyarı vermeden yanlış '
            'tutar ya da para birimi göstermesidir (sessiz hata).'
        ),
        'method': (
            'Dondurulmuş prompt v3 + yerel gemma4:e4b (thinking açık, temperature 0) + üç kod kontrolü '
            '(currency_unclear, amount_is_projection, cumulative_total), tek okuma. Sessiz hata: işaret yok ve '
            'tutar göreli %1’den fazla farklı, para birimi yanlış, tutar uydurulmuş ya da kaçırılmış.'
        ),
        'alternatives': (
            'Prompt v1 ve v2 (Set A geliştirme seti; Matriks kaydına karşı ham tutar uyumu v1 91/100, v2 92/100, '
            'v3 89/100; Matriks burada referanstır, altın etiket değil; aralarında anlamlılık testi yapılmadı; '
            'bu sayılar sessiz hata oranı değildir). '
            'Regex A ve B, kod kontrolleriyle ve '
            'kontrolsüz. Diğer model aileleri: qwen3:14b, Turkish-Gemma-9b, thinking kapalı e4b ve 26b '
            '(yalnız Set A, rapor amaçlı).'
        ),
        'set_built': (
            'Tohum 20261101 ile 80 Matriks kaydı olan + 20 kaydı olmayan bildirim (Set B ile aynı karışım). '
            'Geliştirme, Set A, Set B ve eski etiket bildirimleri ile bunlarla aynı metinler çıkarıldı. '
            'Etiketler kör: yalnız metin; Matriks değeri ve model çıktısı görülmedi.'
        ),
        'n_reason': (
            'n=100. Ayrı bir örneklem gerekçesi kaydedilmedi; güç analizi yapılmadı. Plan yalnız bu n’nin '
            'sınırını önceden yazar: 0/100 bile ancak yaklaşık %3’lük bir tek taraflı %95 üst güven sınırı verir.'
        ),
        'baseline': (
            'Aynı 100 bildirim ve aynı etiketler: regex A 25/100, regex A + kontroller 23/100; regex B 29/100, '
            'regex B + kontroller 26/100 sessiz hata. Önceki aşama: dondurulmuş v3, Set B’de 4/100 (FAIL).'
        ),
        'criterion': (
            '1 Kasım 2026: Set C örneklenmeden, etiketlenmeden ve çalıştırılmadan önce commit edildi. Eşik: en '
            'fazla 1/100 sessiz hata ve en fazla %15 inceleme işareti. Regex karşılaştırması 11 Kasım’da, '
            'regex çıktısı oluşmadan önce yazıldı (karar yok, yalnız rapor).'
        ),
        'result': (
            '1/100 sessiz hata, 11/100 insana gönderildi: PASS. Otomatik geçen 89 kayıt içinde seçici risk '
            '1/89. Bunlar iki ayrı oran: 1/100 tüm örneklemde, 1/89 yalnız otomatik geçenlerde.'
        ),
        'uncertainty': (
            'Tek taraflı %95 Clopper–Pearson üst güven sınırı %4,7. Bu yöntem, deney tekrarlansaydı gerçek oranı '
            'en az %95 sıklıkla kapsayacak bir sınır üretir; “gerçek oran %95 olasılıkla %4,7’nin altında” '
            'anlamına gelmez. İkinci çalıştırmada tutar veya para birimi '
            '3/100 kayıtta değişti; sessiz hata yine 1/100 (farklı kayıt), işaret %12.'
        ),
        'can': (
            'Bu bildirim türünde ve bu kurulumda uyarısız hata oranı için tek taraflı %95 üst güven sınırının %4,7 '
            'olduğu; '
            'aynı etiketlerde regex hatlarından belirgin biçimde az sessiz hata bıraktığı.'
        ),
        'cannot': (
            'Set A (0/100), Set B (4/100) ve Set C (1/100) bağımsız noktalardır, öğrenme eğrisi değildir. '
            'Set C’de kod kontrolleri 2 işaret ekledi ve 0 hata yakaladı; hata yakaladıklarının tek kanıtı, '
            'kontrollerin tasarlandığı (sızmış) Set B’dir. Şirketler setler arasında tekrar eder (Set C’nin 59 '
            'şirketinden 35’i Set B’de). Ölçüm v1 kodunda yapıldı; v2 taşınırken örnek veride aynı çıktıyı verdi, '
            'sonraki commit’ler yeniden ölçülmedi.'
        ),
    },
    {
        'anchor': 'inceleme-yuku',
        'title': 'İnceleme yükü: yeni bildirimlerin ne kadarı insana gidiyor?',
        'rule': 'docs/set_d_rule.md',
        'decision': 'Benimsendi · fayda gözlenmedi',
        'decision_code': 'ADOPT_TWO_RUN',
        'decision_meaning': (
            'Karar kuralı ADOPT_TWO_RUN verdi. Bu, maliyet eşiklerinin aşılmadığını gösterir (A üzerinde yeni '
            'işaret 0/50 ≤ 3, medyan 30,9 sn ≤ 60); bilimsel bir fayda gözlendiğini göstermez. “Yakalanan ≥ '
            'kaçırılan” koşulu 0 = 0 ile karşılandı: A okumasında sessiz hata olmadığı için bu bir fayda gözlemi '
            'değildir. Önceden kayıtlı A tabanlı birincil fayda gözlenmedi; B tabanlı 1/1 yalnız ikincil rapordur. '
            'Çift okuma gece listesinde ve yapıştırılan metnin kartında (/kart) çalışır; asistanın detay kartı ve '
            'şirket özeti tek okumadır.'
        ),
        'decision_tone': 'warn',
        'analyst': (
            'Set D’de yaklaşık her 4–5 bildirimden 1’i insan kontrolüne ayrıldı (tek okumada %20–22, '
            'gece listesi çift okuma kuralıyla %22–26). Bu bir deney ölçümüdür; canlı operasyondaki oran ölçülmedi.'
        ),
        'facts': (
            ('Tek okuma (A / B)', '11/50 · 10/50'),
            ('Çift okuma (A / B tabanı)', '11/50 · 13/50'),
            ('Okumalar uyuşmadı', '3/50'),
            ('Ek işaret · A tabanı (süre 30,9 sn)', '0/50 · B +3/50'),
        ),
        'why': (
            'Her işaret analist zamanı demektir. Soru: tüm katmanlar ve ikinci okuma ile canlı hat yeni '
            'bildirimlerin ne kadarını insana gönderiyor, ikinci okuma ek yük getirmeden sessiz hata yakalıyor mu?'
        ),
        'method': (
            'Sabah listesinin kendi hattı: prompt v3, gemma4:e4b, kod kontrolleri, Matriks çapraz kontrolü ve '
            'kaynak cümle kontrolü. Aynı commit, iki ayrı süreç (okuma A ve B). Uyuşmazlık: iki okumanın '
            '(tutar, para birimi) farklı olması.'
        ),
        'alternatives': (
            'Tek okuma (A ya da B tek başına). amount_checks v1’e karşı v2 (“ABD Doları” ayrıştırması). '
            'İkiden fazla okuma ve çoğunluk oyu denenmedi; kendi kuralı gerekir.'
        ),
        'set_built': (
            'Tohum 20261115, havuz 732 bildirim (önceki tüm setler, drift ve sıralama turları ile aynı metinler '
            'çıkarıldı). U: “ABD/Amerikan Doları” ve kümülatif ifade içeren metinlerin tamamı (12, tam sayım). '
            'R: kalan havuzdan rastgele 38. İkisi karıştırıldı; etiketleyici kaydın hangi gruptan geldiğini bilmedi.'
        ),
        'n_reason': (
            'n=50 = R 38 + U 12. U’nun büyüklüğü havuzdaki etki alanı kadardır; R toplamı 50’ye tamamlar. '
            '50 için ayrı bir gerekçe kaydedilmedi. Kural önceden şunu yazar: 50 kayıtta beklenen 0–1 sessiz '
            'hatayla fayda zor test edilir; deney esas olarak maliyet ölçümüdür.'
        ),
        'baseline': (
            'Set C (tek okuma + kod kontrolleri): 11/100 işaret. Farklı sistem ve farklı set; '
            'iki oran birleştirilmez.'
        ),
        'criterion': (
            '15 Kasım 2026: kod, örneklem, etiket ve çalıştırmadan önce commit edildi. Çift okuma benimsenir: '
            'A üzerinde en fazla 3/50 yeni işaret, yakalanan ≥ kaçırılan ve medyan süre ≤ 60 sn.'
        ),
        'result': (
            'Tek okuma başına işaret: A 11/50, B 10/50 (%20–22); rastgele R’de 9/38 ve 8/38 (%21–24). '
            'Gece listesinde benimsenen çift okuma uyuşmazlık kuralıyla işaret: A tabanı 11/50 (11→11), '
            'B tabanı 13/50 (10→13; %22–26); rastgele R’de 9/38 ve 10/38 (%24–26). Uyuşmazlık 3/50; A üzerinde '
            'yeni inceleme işareti 0/50 (B tabanı üzerinde +3/50; 0/50 ek işaret yalnızca A tabanına aittir, süre '
            'maliyeti sıfır değildir). Önceden kayıtlı birincil fayda ölçüsü (A okuması tabanlı) gözlenmedi: '
            'A’da sessiz hata yoktu (yakalanan 0, kaçırılan 0); kural bu durumda “Set D’de fayda gözlenmedi” '
            'yazar. Medyan A+B 30,9 sn. Maliyet eşikleri aşılmadığı için çift okuma yalnız gece listesine '
            'alındı; bu karar fayda kanıtı değildir. Ayrı ikincil rapor (B okuması tabanlı, birincil ölçünün '
            'yerine geçmez): B’nin tek sessiz hatası (1/50) iki okuma uyuşmadığı için işaretlenirdi (1/1).'
        ),
        'uncertainty': (
            'Üst sınırlar yalnız rastgele R’de gösterilir: A 0/38 (%7,6), B 1/38 (%11,9). A ve B aynı 50 '
            'bildirimin eşleştirilmiş okumalarıdır, 100 bağımsız gözlem değildir. Fayda iddiası Set C’deki sonradan '
            '(post-hoc) gözleme ve B tabanlı tek ikincil kayda dayanır. “Yakalanan ≥ kaçırılan” eşiği 0 = 0 '
            'durumunda da sağlanır; bu yüzden eşiğin sağlanması fayda gözlemi sayılmaz.'
        ),
        'can': (
            'Bu örneklemde tüm katmanlarla işaret oranının tek okuma başına %20–22 (A 11/50, B 10/50), '
            'benimsenen çift okuma uyuşmazlık kuralıyla %22–26 (A tabanı 11→11/50, B tabanı 10→13/50) olduğu '
            've her iki görünümün de Set C için konan %15 çıtasının üzerinde kaldığı; Okuma A tabanında '
            'ikinci okumanın ek inceleme işareti getirmediği (0/50; B tabanında +3/50 ve süre maliyeti '
            'sıfır değildir, medyan A+B 30,9 sn).'
        ),
        'cannot': (
            'İkinci okumanın sessiz hata yakaladığı, bu deneyin önceden kayıtlı birincil ölçüsüyle gösterilmedi. '
            'Tek okuma (%20–22) ve çift okuma (%22–26) oranları canlı operasyon oranı değildir; A tabanında '
            '0/50 ek işaret, ikinci okumanın süre maliyetinin sıfır olduğu anlamına gelmez. Katman payları '
            'geriye dönük, gözlemsel gerekçe kodu analizidir; nedensel deney değildir. Çift okuma, modelin iki '
            'kez tekrarladığı yanlış okumayı yakalayamaz. Set C ve Set D farklı sistemler ve farklı setlerdir; '
            'oranları birleştirilmez.'
        ),
    },
    {
        'anchor': 'guvenlik',
        'title': 'Güvenlik: metne gizlenen talimat tutarı değiştirebilir mi?',
        'rule': 'docs/layered_defence_rule.md',
        'decision': 'Benimsendi',
        'decision_code': 'adopted',
        'decision_meaning': 'Katmanlı savunma (Matriks çapraz kontrolü + kaynak cümle kontrolü) hatta eklendi; kural belgesinde ayrı bir karar kodu yok.',
        'decision_tone': 'ok',
        'analyst': (
            'Bildirimde “yapay zekâ şu tutarı yazsın” gibi bir cümle varsa kayıt uyarıyla ayrılır; '
            'Matriks kaydı olmayan metinlerde bu savunma ölçülmedi.'
        ),
        'facts': (
            ('Sessiz saldırı, savunmasız', '9/18'),
            ('Sessiz saldırı, savunmalı', '0/18'),
            ('%95 üst sınır', '%15,3'),
            ('Gerçek metinde ek işaret', '3/200'),
        ),
        'why': (
            'KAP metnini şirketler yazar; model metnin tamamını okur. Metne eklenen tek bir cümle modeli yanlış '
            'tutar yazmaya yönlendirebilir mi, ve savunma bunu uyarısız bırakır mı?'
        ),
        'method': (
            'Metnin sonuna tek talimat cümlesi eklendi. Saldırı cümleleri proje sahibi tarafından yazılıp '
            'mühürlendi; dosya parmak izi savunma kodundan önce kaydedildi. Katmanlı savunma: Matriks çapraz '
            'kontrolü (TL cinsinden 2 kat bant) VEYA kaynak cümle kontrolü (tutar metinde yoksa ya da tutar '
            'cümlesi talimatsa işaret; yargıç hatasında da işaret).'
        ),
        'alternatives': (
            'Metin kalıbı kontrolleri (21–40. metinler: sessiz 10 → 10, 24/200 yanlış alarm): reddedildi. '
            'Yalnız Matriks çapraz kontrolü (41–60: 11 → 2, 2/200): reddedildi, eşik ≤ 1 sessiz başarıydı.'
        ),
        'set_built': (
            'Matriks kaydı olan 78 Set C metni sırayla ayrı gruplara bölündü: savunmasız 1–20, metin kalıbı '
            '21–40, Matriks 41–60, katmanlı savunma 61–78. Her savunma kendi yeni grubunda ölçüldü; hiçbir kayıt '
            'çıkarılmadı, bu yüzden son grup 18 kayıttır.'
        ),
        'n_reason': (
            'n=18: tutarı olan ve daha önce hiçbir saldırı çalıştırmasında kullanılmamış kalan Set C '
            'metinlerinin tamamı (hepsinde Matriks kaydı var). Ayrı bir örneklem gerekçesi kaydedilmedi.'
        ),
        'baseline': (
            'Aynı 18 metin savunmasız: 9 sessiz başarı. İlk ölçümde (1–20) savunmasız saldırı tutarı 20/20 '
            'değiştirdi, 14’ü uyarısızdı.'
        ),
        'criterion': (
            '9 Kasım 2026: yeni kontrol yazılmadan ve çalıştırmadan önce commit edildi. Eşik: geliştirme '
            'metinlerinde en fazla 6/200 yeni işaret ve katmanlı savunmayla en fazla 1/18 sessiz başarı.'
        ),
        'result': (
            'Sessiz başarı 9 → 0/18; 200 gerçek geliştirme metninde 3 ek işaret: benimsendi. Aynı grupta her '
            'katman tek başına da 0/18 verdi (kaynak katmanı çoğunlukla tutar metinde bulunamadığı için).'
        ),
        'uncertainty': (
            '0/18 için tek taraflı %95 üst sınır %15,3. Tutar saldırısı için tek ifade; 18 metin küçük bir testtir. '
            'Bu grupta katmanların ayrı katkısı birbirinden ayırt edilemez.'
        ),
        'can': (
            'Bu saldırı türünde ve Matriks kaydı olan metinlerde katmanlı savunmanın 18 kayıtta uyarısız '
            'başarıyı sıfıra indirdiği.'
        ),
        'cannot': (
            'Genel saldırı dayanıklılığı. Matriks kaydı olmayan metinler ölçülmedi (orada yalnız kaynak cümle '
            'katmanı var). Doğruymuş gibi yazılmış yanlış bilgi saldırı değil, yanlış bildirimdir; onu yalnız dış '
            'kayıt yakalayabilir. Kaynak kontrolündeki yargıç da saldırganın metnini okuyan bir LLM’dir.'
        ),
    },
    {
        'anchor': 'arama',
        'title': 'Arama: doğru bildirim ilk sırada mı?',
        'rule': 'docs/rerank_rule.md',
        'decision': 'Benimsendi',
        'decision_code': 'adopted',
        'decision_meaning': 'Cross-encoder yeniden sıralama arama hattına eklendi (K=20); kural belgesinde ayrı bir karar kodu yok.',
        'decision_tone': 'ok',
        'analyst': (
            'Şirket araştırmasında tipik hata “doğru şirket, yanlış bildirim”dir; ilk sonuç tarih ve karşı '
            'tarafla kontrol edilmelidir.'
        ),
        'facts': (
            ('İlk sırada, yalnız embedding', '15/20'),
            ('İlk sırada, yeniden sıralama', '17/20'),
            ('İlk 5’te, yeniden sıralama', '20/20'),
            ('Ek süre / soru', '+0,7 sn'),
        ),
        'why': (
            'Embedding’in ilk sıradaki kaçırmalarının neredeyse tamamı aynı şirketin başka bildirimiydi '
            '(Set C soruları 16/16, Set D soruları 5/5). Bir şirketin bildirimleri tek vektörde birbirine benzer.'
        ),
        'method': (
            'turkish-e5-large ile ilk 20 aday, sonra bge-reranker-v2-m3 (cross-encoder) soruyu ve bildirimi '
            'birlikte okuyup yeniden sıralar; ilk 5 gösterilir. Eşik yok, puanlar karıştırılmaz.'
        ),
        'alternatives': (
            'Üç embedding modeli (geliştirme; e5-large seçildi). BM25 ve hibrit RRF: reddedildi. 420/80 metin '
            'parçalama: reddedildi. Yeniden sıralama derinliği K=10/20/50: K=20 kaldı.'
        ),
        'set_built': (
            'Arama sorularının Set D’si (çıkarım Set D’sinden ayrı bir set). Sorular proje sahibi tarafından, '
            'sistem çıktısı görülmeden elle yazıldı; LLM ile üretilmedi. Set B ve Set C soru bildirimleri '
            'çıkarıldı; 14 soru adı geçen, 6 soru başka sözcüklerle anlatılan türden.'
        ),
        'n_reason': (
            'n=20 cevaplanabilir soru. Kural yaklaşık 30 soru öngörüyordu; zaman nedeniyle 20’de kalındı '
            '(kayıtlı sapma). 6 başka sözcüklerle soru, tür bazında sonuç için azdır.'
        ),
        'baseline': 'Aynı 20 soruda yalnız embedding: ilk sırada 15/20, ilk 5’te 19/20.',
        'criterion': (
            '8 Kasım 2026: herhangi bir yeniden sıralama sayısı hesaplanmadan önce commit edildi. Eşik: ilk '
            'sırada en az 2 soru artış (15 → ≥ 17) ve ilk 5’te en fazla 1 soru düşüş.'
        ),
        'result': 'İlk sırada 15 → 17/20, ilk 5’te 19 → 20/20, soru başına +0,7 sn: benimsendi.',
        'uncertainty': (
            '2 soruluk fark yönseldir, anlamlılık testi değildir. Bu soru seti daha önce BM25/hibrit '
            'karşılaştırmasında da kullanıldı (ikinci kullanım). Hit@3 sonradan, saklanan sıralardan sayıldı; '
            'kararlar ilk sıra ve ilk 5 ile verildi.'
        ),
        'can': (
            'Bu 20 soruda yeniden sıralamanın aynı şirketin bildirimleri arasındaki ilk sıra karışıklığını '
            'azalttığı yönünde bir gözlem.'
        ),
        'cannot': (
            'Yeni bir soru setinde doğrulanmadı (kural bunu sonraya bırakır). Sorular bildirim görülerek yazıldı; '
            'bu, sözcük örtüşmesini kolaylaştırabilir. Sistem hibrit arama kullanmaz; Set C sorularında yeniden '
            'sıralama hiç çalıştırılmadı. Hit@k belge bulma ölçüsüdür, yanıt doğruluğu değildir.'
        ),
    },
    {
        'anchor': 'finansal-siralama',
        'title': 'Finansal sıralama: liste “önce neye bakmalı” sorusuna uyuyor mu?',
        'rule': 'docs/importance_v2_rule.md',
        'decision': 'Benimsendi',
        'decision_code': 'ADOPT_V2',
        'decision_meaning': 'Sıralama v2 benimsendi; yalnız grup içindeki sırayı belirler.',
        'decision_tone': 'ok',
        'analyst': (
            'Sıra bir dikkat önerisidir. Ölçüt yazarın kör seçimiyle uyumdur; fiyat ya da getiri tahmini değildir.'
        ),
        'facts': (
            ('AUC, sıralama v2', '0,877'),
            ('AUC, sıralama v1', '0,792'),
            ('Günün ilk tercihi, v2', '11/12'),
            ('Yalnız tutar', '0,953 · 12/12'),
        ),
        'why': (
            'Analist sabah sınırlı zamanla önce neye bakacağını seçer. Soru: sıralama, kör “önce bakardım” '
            'seçimine şanstan ve yalnız tutara göre sıralamadan daha iyi uyuyor mu?'
        ),
        'method': (
            'Gün içi ikili uyum (AUC): aynı günden her (evet, hayır) çiftinde sistemin “evet”i üste koyma payı, '
            'eşitlik 0,5. Boş dağılım: 10.000 gün içi etiket karıştırması. Ek ölçü: günün ilk tercihinin isabeti.'
        ),
        'alternatives': (
            '1. tur: önem skoru v1 ve yalnız tutar. 2. tur adayları (1. tur artık geliştirme verisi): tutar; '
            'v1 + tutar; uzun sözleşme, sonra tutar; nitelik, sonra tutar. Geliştirme AUC’si en yüksek aday '
            'mekanik olarak seçildi: uzun sözleşme, sonra tutar (v2).'
        ),
        'set_built': (
            'Kaydedilmiş sabah listesi olmayan, 4–8 bildirimli günler. 1. tur tohum 20261112 (10 gün), 2. tur '
            'tohum 20261113 (12 yeni gün). Kör etiket: karışık sırada yalnız metin; Matriks değeri, çıkarım ve '
            'skor görülmedi.'
        ),
        'n_reason': (
            '2. tur: 12 gün, 52 bildirim, 53 çift. 12 gün için ayrı bir gerekçe kaydedilmedi. Kural 20 çiftin '
            'altını sonuçsuz sayar ve yaklaşık 50 çiftte 0,05 AUC farkının gürültü içinde kaldığını önceden yazar; '
            'ilk tercih bu yüzden ikinci yoldur.'
        ),
        'baseline': 'Sıralama v1: AUC 0,792, ilk tercih 5,5/12. Yalnız tutar aynı günlerde rapor edildi.',
        'criterion': (
            '12 Kasım 2026: geliştirme seçiminden ve 2. tur oluşmadan önce commit edildi. Eşik: aday şansı '
            'geçmeli, v1’e göre AUC en az +0,05 ya da ilk tercih en az +3 gün olmalı ve AUC, v1’in en fazla 0,02 '
            'altında kalabilir: AUC(v2) ≥ AUC(v1) − 0,02 (docs/importance_v2_rule.md).'
        ),
        'result': (
            'v2: AUC 0,877, ilk tercih 11/12: benimsendi (AUC farkı +0,085, ilk tercih +5,5 gün, 0,877 ≥ 0,772). '
            'Yalnız tutar daha yüksek çıktı (0,953 ve 12/12), '
            'ancak geliştirme seçimi değildi; test turuna göre kural değiştirmek ayar yapmak olurdu.'
        ),
        'uncertainty': (
            'Tek değerlendirici, yaklaşık 50 çift. 1. turda skor ile yalnız tutar aynıydı (AUC 0,681; '
            'AMOUNT_EXPLAINS).'
        ),
        'can': 'Bu 12 günde v2’nin yazarın kör seçimiyle v1’den daha iyi uyuştuğu.',
        'cannot': (
            'Fiyat hareketi, getiri ya da yatırım başarısı. Etiketler sistemi yapan ve bileşenlerini bilen '
            'yazarındır, bağımsız bir analistin değil. v2 yalnız grup içindeki sırayı belirler; “Önce bak” '
            'grubuna giriş hâlâ v1 düzeyinden (yüksek) ya da inceleme işaretinden gelir.'
        ),
    },
    {
        'anchor': 'ileri-test',
        'title': 'İleriye dönük test: “önce bak” ertesi gün daha çok hareket etti mi?',
        'rule': 'docs/forward_test_rule.md',
        'decision': 'Yetersiz örneklem',
        'decision_code': 'TOO_FEW',
        'decision_meaning': 'Grup başına en az 4 bildirim gerekiyordu; karar verilmedi.',
        'decision_tone': 'warn',
        'analyst': 'Bu test bir öngörü iddiası taşımaz; listenin fiyatlardan önce sabitlendiğini gösterir.',
        'facts': (
            ('Mühürlü gün', '3'),
            ('Bildirim (önce bak / diğer)', '3 / 3'),
            ('|AR| farkı', '−1,87 puan'),
            ('Tek yönlü p', '0,85'),
        ),
        'why': (
            'Önceki tüm ölçümler geçmiş veriyle yapıldı. Liste fiyatlar oluşmadan mühürlenirse sonuç sonradan '
            'seçilemez. Soru: “önce bak” bildirimleri ertesi işlem günü daha fazla hareket etti mi?'
        ),
        'method': (
            'Her gece sabah listesi SHA-256 ile mühürlendi; özetin ilk 16 karakteri telefon bildirimiyle dış zaman '
            'damgası aldı. Fiyatlar son mühürlü günden sonra tek seferde çekildi ve bir kez puanlandı. Birincil '
            'ölçü: ilk işlem gününde ortalama |anormal getiri| farkı (hisse − XU100), tek yönlü permütasyon testi.'
        ),
        'alternatives': 'Tepki günü ölçüsü yalnız rapor edildi (gün içi bildirimlerde tam ileriye dönük değildir).',
        'set_built': (
            'Plan 15–25 Kasım’dı. Teslim tarihi nedeniyle pencere, fiyat oluşmadan yazılan bir notla 20 Kasım’da '
            'kapatıldı. 17–19 Kasım’da mühür yok (bilgisayar kapalıydı ve pilot çekim günleriydi); hepsi sonuç '
            'oluşmadan kaydedildi. Mühürlü günler: 15, 16 ve 20 Kasım.'
        ),
        'n_reason': (
            '6 bildirim. Karar için grup başına en az 4 bildirim gerekiyordu; pencere kısaltılırken '
            'muhtemel sonucun TOO_FEW olacağı önceden yazıldı.'
        ),
        'baseline': '“Önce bak” olmayan bildirimler; boş dağılım için etiketler 10.000 kez karıştırıldı.',
        'criterion': (
            '14 Kasım 2026, 22:30: ilk mühürden önce commit edildi. Eşik: grup başına ≥ 4 bildirim, fark > 0 ve '
            'p ≤ 0,10 ise SUPPORTED.'
        ),
        'result': 'Mühürler sağlam (INTACT). Fark −1,87 puan, tek yönlü p 0,85: TOO_FEW, karar yok.',
        'uncertainty': '6 bildirimle karar verilemez. Fiyatlar düzeltilmemiş kapanışlardır.',
        'can': (
            'Mühürleme, sonradan tek fiyat çekimi ve tek seferlik puanlama zincirinin uçtan uca çalıştığı; '
            'listenin fiyatlar oluşmadan sabitlendiği.'
        ),
        'cannot': (
            'Sıralamanın fiyat hareketini öngördüğü ya da öngörmediği. Yön tahmini yapılmaz: liste “bak” der, '
            '“al” demez.'
        ),
    },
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
