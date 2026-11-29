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


COUNTED_STATES = frozenset({'latest', 'legacy'})


def decision_states(reviews):
    """[(record, state)] for every stored record in log order; no record is dropped (audit trail).

    latest: the newest record for its disclosure and extraction identity.
    superseded: a newer record exists for the same disclosure and identity.
    legacy: no extraction identity (recorded before decisions were bound to extractions); the newest such record
        of a disclosure that has no record with an identity.
    legacy_uncounted: any other record without identity. Its extraction is unknown, so it could repeat a judgment
        that is already counted.
    Statistics count COUNTED_STATES only: each known extraction once, and a disclosure without any identified
    record once. A record's reasons come from the record itself, never from today's list.
    """
    out = []
    for records in reviews.values():
        identified = any(record.get('extraction_id') is not None for record in records)
        seen, newer_legacy, states = set(), False, []
        for record in reversed(records):
            identity = record.get('extraction_id')
            if identity is None:
                state = 'legacy_uncounted' if identified or newer_legacy else 'legacy'
                newer_legacy = True
            else:
                state = 'superseded' if identity in seen else 'latest'
                seen.add(identity)
            states.append((record, state))
        out.extend(reversed(states))
    return out


def latest_decision(news_id, identity, reviews):
    records = reviews.get(str(news_id), ())
    return next((r for r in reversed(records) if r.get('extraction_id') == identity), None)


def decision_for(item, reviews):
    return latest_decision(item['news_id'], extraction_id(item), reviews)


def has_reject(news_id, identity, reviews):
    decision = latest_decision(news_id, identity, reviews)
    return decision is not None and decision['decision'] == 'reject'


def live_reviews(items, reviews):
    """Live extractions inherit a matching human reject, never a human confirm."""
    inherited = {}
    for item in items:
        decision = decision_for(item, reviews)
        if decision is not None and decision['decision'] == 'reject':
            inherited[str(item['news_id'])] = [decision]
    return inherited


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


def financial_digest(item, reviews):
    """Digest of exactly the importance fields a renderer may show (None while hidden)."""
    view = financial_view(item, reviews)
    canonical = json.dumps(view, sort_keys=True, ensure_ascii=False, separators=(',', ':'), default=str)
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def version(item, reviews):
    """(extraction identity, review status, shown importance); [:2] is the review identity."""
    if item is not None:
        return extraction_id(item), status(item, reviews), financial_digest(item, reviews)
    return None


def live_version(item, reviews):
    return version(item, live_reviews((item,), reviews))


def snapshot_entry(item, day, reviews, *, source, saved=None, cached=False):
    """Capture the same record and review state that generated the answer."""
    return {
        'day': str(day),
        'source': source,
        'version': version(item, reviews) if source == 'saved' else live_version(item, reviews),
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
