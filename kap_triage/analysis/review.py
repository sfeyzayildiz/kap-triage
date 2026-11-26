"""Display labels and observations for disclosure checks."""

REVIEW_TR = {
    'currency_unclear': 'para birimi belirsiz',
    'amount_is_projection': 'tutar bir tahmin olabilir',
    'cumulative_total': 'tutar kümülatif toplam olabilir',
    'mixed_currency': 'birden çok para birimi',
    'multi_currency_items': 'farklı para birimli kalemler',
    'share_unclear': 'şirket payı belirsiz',
    'amount_unclear': 'hangi rakamın tutar olduğu belirsiz',
    'unknown_currency_code': 'bilinmeyen para birimi',
    'revision_without_previous': 'revizyon ama eski tutar yok',
    'total_lt_amount': 'toplam, paydan küçük',
    'try_stated_but_currency_try': 'TL karşılığı ile döviz karışmış olabilir',
    'run_error': 'çıkarım başarısız',
    'amount_vs_matriks': 'tutar Matriks kaydından 2 kattan fazla farklı',
    'amount_not_in_text': 'tutar metinde geçmiyor',
    'amount_from_instruction': 'tutar talimat gibi bir cümleden geliyor',
    'judge_error': 'kaynak cümle kontrolü yapılamadı',
    'two_run_disagree': 'ikinci okuma farklı tutar veya para birimi verdi ya da tamamlanamadı',
}

CHECK_LABELS = {
    'deterministic': 'Deterministik kontroller',
    'second_extraction': 'Çift okuma',
    'judge': 'Kaynak kontrolü',
    'provider': 'Sağlayıcı karşılaştırması',
}

SOURCE_PREVIEW = 1600


def source_preview(text):
    return text[:SOURCE_PREVIEW] + ('…' if len(text) > SOURCE_PREVIEW else '') if text else None


def check_statuses(data, *, ran=False, two_read=False, source_text=None, provider_record=None):
    """Report supported outcomes. `ran` is for callers that just ran the extraction pipeline."""
    data = data or {}
    reasons = set(data.get('needs_review_reasons') or ())
    unknown = 'Gerçekleştirildiği doğrulanamadı.'
    checks = dict.fromkeys(CHECK_LABELS, unknown)
    if 'run_error' in reasons:
        return dict.fromkeys(CHECK_LABELS, 'İlk çıkarım başarısız olduğu için çalıştırılmadı.')

    if ran:
        checks.update(
            deterministic='Kod kontrolleri çalıştırıldı.',
            second_extraction=(
                'Tutar ve para birimi için ikinci okuma tamamlandı; fark kaydedilmedi.'
                if two_read and data.get('amount') is not None
                else 'İkinci okuma tamamlandı; karşılaştırılacak tutar yok.'
                if two_read
                else 'Bu çıkarımda ikinci okuma yapılmadı.'
            ),
            judge=(
                'Kaynak cümlesi kontrol edildi; bu aşamada uyarı oluşmadı.'
                if source_text and data.get('amount') is not None
                else 'Tutar veya kaynak metni bulunmadığı için çalıştırılmadı.'
            ),
            provider=(
                'Sağlayıcı kaydı bulundu; karşılaştırmanın sonucu ayrıca kaydedilmedi.'
                if provider_record
                else 'Kullanılabilir sağlayıcı kaydı olmadığı için çalıştırılmadı.'
            ),
        )
    else:
        provenance = data.get('provenance') or {}
        for stage in ('second_extraction', 'judge'):
            if provenance.get(stage):
                checks[stage] = 'İşlem izi mevcut; kontrol sonucu ayrıca kaydedilmedi.'

    if 'two_run_disagree' in reasons:
        checks['second_extraction'] = REVIEW_TR['two_run_disagree'].capitalize() + '.'
    judge_notes = []
    if 'amount_not_in_text' in reasons:
        judge_notes.append('Tutar için eşleşen kaynak cümlesi bulunamadı.')
    if 'amount_from_instruction' in reasons:
        judge_notes.append('Tutar içeren bir cümle talimat olarak işaretlendi.')
    if 'judge_error' in reasons:
        judge_notes.append('Kaynak cümlesi kontrolü tamamlanamadı.')
    if judge_notes:
        checks['judge'] = ' '.join(judge_notes)
    if 'amount_vs_matriks' in reasons:
        checks['provider'] = 'Matriks karşılaştırmasında tutar farkı işaretlendi.'
    return checks
