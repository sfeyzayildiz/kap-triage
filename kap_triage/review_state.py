"""Review identity, state and append-only decision storage."""

import fcntl
import hashlib
import json
import os
from contextlib import contextmanager


EXTRACTION_FIELDS = ('amount', 'currency', 'event_type', 'is_revision', 'previous_amount', 'duration')


def digest(value):
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def extraction_key(item):
    return {field: item.get(field) for field in EXTRACTION_FIELDS}


def extraction_id(item):
    return digest(extraction_key(item))


def needs_review(item):
    return bool((item.get('importance') or {}).get('needs_review', item.get('needs_review')))


def review_reasons(item):
    return (item.get('importance') or {}).get('needs_review_reasons', item.get('needs_review_reasons')) or ()


def is_revision(item):
    return bool(item.get('is_revision') or (item.get('importance') or {}).get('kind') == 'revision')


def form_token(item, day, evidence):
    return digest({
        'v': 1,
        'news_id': str(item['news_id']),
        'day': str(day),
        'extraction_id': extraction_id(item),
        'needs_review': needs_review(item),
        'needs_review_reasons': sorted(review_reasons(item)),
        'evidence': digest(evidence),
    })


def load_reviews(path):
    """Keep every record, including legacy decisions, in per-disclosure append order."""
    records = {}
    try:
        log = open(path, encoding='utf-8')
    except FileNotFoundError:
        return records
    with log:
        fcntl.flock(log, fcntl.LOCK_SH)
        for line in log:
            if line.strip():
                record = json.loads(line)
                records.setdefault(str(record['news_id']), []).append(record)
    return records


def history(reviews):
    return (record for records in reviews.values() for record in records)


def decision_for(item, reviews):
    records = reviews.get(str(item['news_id']), ())
    if not records:
        return None
    identity = extraction_id(item)
    return next((r for r in reversed(records) if r.get('extraction_id') == identity), None)


def status(item, reviews):
    decision = decision_for(item, reviews)
    if decision and decision['decision'] == 'reject':
        return 'rejected'
    if not needs_review(item):
        return 'clean'
    return 'confirmed' if decision and decision['decision'] == 'confirm' else 'pending'


def financial_view(item, reviews):
    importance = item.get('importance')
    if not importance or status(item, reviews) not in ('clean', 'confirmed'):
        return None
    reasons = importance.get('reasons') or ()
    turnover = next((reason for reason in reasons if reason.get('code') == 'size_vs_revenue'), None)
    return {
        'level': importance.get('level'),
        'score': importance.get('score'),
        'reasons': reasons,
        'ratio': turnover.get('ratio') if turnover is not None else None,
    }


def version(item, reviews):
    if item is not None:
        return extraction_id(item), status(item, reviews)
    return None


def snapshot_entry(item, day, reviews, *, source, saved=None, cached=False):
    """Capture the same record and review state that generated the answer."""
    return {
        'day': str(day),
        'source': source,
        'version': version(item, reviews if source == 'saved' else {}),
        'saved_version': version(saved, reviews) if source == 'live' else None,
        'cached': cached,
        'kap_url': item.get('kap_url'),
    }


@contextmanager
def review_lock(path):
    """Serialize submissions before opening the append-only log."""
    with open(os.fspath(path) + '.lock', 'ab') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def append_review(path, record):
    payload = (json.dumps(record, ensure_ascii=False) + '\n').encode('utf-8')
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        offset = os.fstat(fd).st_size
        try:
            if os.write(fd, payload) != len(payload):
                raise OSError('Incomplete review record write')
            os.fsync(fd)
        except OSError:
            if os.fstat(fd).st_size != offset:
                os.ftruncate(fd, offset)
                os.fsync(fd)
            raise
    finally:
        os.close(fd)
