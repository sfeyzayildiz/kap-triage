"""kap_triage/analysis/morning.py: the checks of the v1 self-test in morning.py, on made-up data (no network, no real data)."""

from datetime import datetime
import duckdb
from kap_triage.analysis.morning import history, priority, render


def test_morning():
    con = duckdb.connect()
    con.execute(
        'CREATE TABLE disclosures (symbol VARCHAR, published_at TIMESTAMP, is_update BOOLEAN, is_correction BOOLEAN)'
    )
    con.executemany(
        'INSERT INTO disclosures VALUES (?,?,?,?)',
        [
            ('AAA', datetime(2026, 5, 1, 9), False, False),
            ('AAA', datetime(2026, 9, 1, 9), True, False),
            ('AAA', datetime(2025, 1, 1, 9), False, False),
            ('BBB', datetime(2026, 9, 1, 9), False, False),
        ],
    )
    h = history(con, 'AAA', datetime(2026, 10, 1, 9))
    assert h == {'n': 2, 'n_updates': 1, 'last': '2026-09-01'}
    assert history(con, 'CCC', datetime(2026, 10, 1, 9)) == {'n': 0, 'n_updates': 0, 'last': None}
    con.close()

    imp = {
        'score': 5,
        'level': 'high',
        'kind': 'new',
        'needs_review': False,
        'needs_review_reasons': [],
        'amount_try': 6.3e7,
        'reasons': [
            {'code': 'size_vs_history', 'ratio': 3.5, 'n_history': 4, 'points': 3},
            {'code': 'foreign_currency', 'currency': 'USD', 'points': 1},
        ],
    }
    low = {
        'score': 0,
        'level': 'low',
        'kind': 'new',
        'needs_review': True,
        'needs_review_reasons': ['currency_unclear'],
        'reasons': [{'code': 'no_amount', 'points': 0}],
    }
    hist = {'n': 0, 'n_updates': 0, 'last': None}
    items = [
        {
            'symbol': 'LOW',
            'kap_url': 'u2',
            'amount': None,
            'importance': {**low, 'needs_review': False, 'needs_review_reasons': []},
            'reaction': {'status': 'too_early'},
            'history': hist,
        },
        {
            'symbol': 'FLAG',
            'kap_url': 'u3',
            'amount': None,
            'importance': low,
            'reaction': {'status': 'no_bar'},
            'history': hist,
        },
        {
            'symbol': 'BIG',
            'kap_url': 'u1',
            'amount': 1500000.0,
            'currency': 'USD',
            'importance': imp,
            'reaction': {'status': 'ok', 't0': '2026-10-30', 'ar0': 0.021, 'z0': 2.4, 'possible_split': False},
            'history': hist,
            'similar': [{'published_at': '2026-05-01 09:00:00', 'score': 0.914, 'kap_url': 'u9'}],
        },
    ]
    text = render('2026-10-30', items)
    assert '3 bildirim; önce bakılacak: 2' in text
    assert text.index('BIG') < text.index('FLAG') < text.index('LOW')
    assert '1.500.000 USD' in text and 'medyanının 3,5 katı' in text and '+2,1%' in text
    assert 'KONTROL ET: para birimi belirsiz' in text
    assert 'Benzer eski bildirim: 2026-05-01 (benzerlik 0,91) u9' in text
    assert 'Bugün yeni iş ilişkisi bildirimi yok.' in render('2026-11-01', [])
    # ordering v2: inside a group, a long contract first, then the larger TRY amount; no amount last
    mk = lambda a, long=False: {
        'importance': {
            'needs_review': False,
            'level': 'low',
            'score': 9 if a is None else 0,
            'amount_try': a,
            'reasons': [{'code': 'long_contract'}] if long else [],
        }
    }
    order = sorted([mk(None), mk(5e6), mk(9e8), mk(1e6, long=True)], key=priority)
    assert [i['importance']['amount_try'] for i in order] == [1e6, 9e8, 5e6, None]


def test_save_atomic_jsonl_and_preserves_existing_on_failure(tmp_path, monkeypatch):
    import json
    import os
    import stat
    import pytest
    from kap_triage.analysis import morning
    from kap_triage.settings import settings

    monkeypatch.setattr(settings, 'data_dir', tmp_path)
    item = {
        'news_id': '1',
        'symbol': 'AAA',
        'kap_url': 'https://www.kap.org.tr/tr/Bildirim/ornek-1',
        'amount': None,
        'importance': {'score': 1, 'level': 'low', 'needs_review': False, 'needs_review_reasons': [], 'reasons': []},
        'reaction': {'status': 'too_early'},
        'history': {'n': 0, 'n_updates': 0, 'last': None},
    }
    real_replace = os.replace

    def fail_on_jsonl(src, dst):
        if str(dst).endswith('.jsonl'):
            raise OSError('simulated disk error')
        return real_replace(src, dst)

    # 1. First publication failure on second rename: rolls back .md so no orphan .md or .tmp remains
    monkeypatch.setattr(morning.os, 'replace', fail_on_jsonl)
    with pytest.raises(OSError, match='simulated disk error'):
        morning.save('2026-11-11', [item])
    assert not (tmp_path / 'morning_2026-11-11.md').exists()
    assert not (tmp_path / 'morning_2026-11-11.jsonl').exists()
    assert not list(tmp_path.glob('*.tmp')) and not list(tmp_path.glob('.*.tmp'))
    monkeypatch.setattr(morning.os, 'replace', real_replace)

    # 2. First publication permissions match open(..., 'w') umask contract (Docker USER app readable under 0o022)
    old_umask = os.umask(0o022)
    try:
        ref_file = tmp_path / 'ref.txt'
        with open(ref_file, 'w', encoding='utf-8') as f:
            f.write('x')
        expected_mode = stat.S_IMODE(os.stat(ref_file).st_mode)
        morning.save('2026-11-12', [item])
    finally:
        os.umask(old_umask)
    md_path = tmp_path / 'morning_2026-11-12.md'
    jsonl_path = tmp_path / 'morning_2026-11-12.jsonl'
    md_mode = stat.S_IMODE(os.stat(md_path).st_mode)
    jsonl_mode = stat.S_IMODE(os.stat(jsonl_path).st_mode)
    assert md_mode == expected_mode == 0o644 and jsonl_mode == expected_mode == 0o644
    assert (jsonl_mode & stat.S_IROTH) and not (jsonl_mode & (stat.S_IWGRP | stat.S_IWOTH))

    # Restrictive umask (0o077) is respected on first publication (never widened)
    old_umask = os.umask(0o077)
    try:
        morning.save('2026-11-13', [item])
    finally:
        os.umask(old_umask)
    assert stat.S_IMODE(os.stat(tmp_path / 'morning_2026-11-13.jsonl').st_mode) == 0o600

    # 3. Existing permissions (0o640 / 0o600) are preserved on normal update
    os.chmod(md_path, 0o640)
    os.chmod(jsonl_path, 0o600)
    morning.save('2026-11-12', [item])
    assert stat.S_IMODE(os.stat(md_path).st_mode) == 0o640
    assert stat.S_IMODE(os.stat(jsonl_path).st_mode) == 0o600

    # 4. Update failure on second rename: restores previous .md content & mode AND preserves .jsonl
    original_md = md_path.read_text(encoding='utf-8')
    original_jsonl = jsonl_path.read_text(encoding='utf-8')
    assert json.loads(original_jsonl.strip())['news_id'] == '1'
    monkeypatch.setattr(morning.os, 'replace', fail_on_jsonl)
    with pytest.raises(OSError, match='simulated disk error'):
        morning.save('2026-11-12', [{**item, 'news_id': '2', 'symbol': 'BBB'}])

    assert md_path.read_text(encoding='utf-8') == original_md
    assert jsonl_path.read_text(encoding='utf-8') == original_jsonl
    assert stat.S_IMODE(os.stat(md_path).st_mode) == 0o640
    assert stat.S_IMODE(os.stat(jsonl_path).st_mode) == 0o600
    assert not list(tmp_path.glob('*.tmp')) and not list(tmp_path.glob('.*.tmp'))

    # 5. Double failure (JSONL replace fails AND Markdown rollback also fails):
    # preserves previous Markdown backup with its original permissions, exposes both errors, cleans unused temps
    md_replace_calls = 0

    def fail_jsonl_and_rollback(src, dst):
        nonlocal md_replace_calls
        if str(dst).endswith('.jsonl'):
            raise OSError('simulated jsonl replace error')
        if str(dst).endswith('.md'):
            md_replace_calls += 1
            if md_replace_calls == 2:
                raise OSError('simulated md rollback error')
        return real_replace(src, dst)

    monkeypatch.setattr(morning.os, 'replace', fail_jsonl_and_rollback)
    with pytest.raises(OSError, match='simulated md rollback error') as caught:
        morning.save('2026-11-12', [{**item, 'news_id': '3', 'symbol': 'CCC'}])

    assert isinstance(caught.value.__context__, OSError)
    assert 'simulated jsonl replace error' in str(caught.value.__context__)
    assert jsonl_path.read_text(encoding='utf-8') == original_jsonl
    assert stat.S_IMODE(os.stat(jsonl_path).st_mode) == 0o600
    md_backups = list(tmp_path.glob('.morning_2026-11-12.md.*.tmp'))
    assert len(md_backups) == 1
    assert md_backups[0].read_text(encoding='utf-8') == original_md
    assert stat.S_IMODE(os.stat(md_backups[0]).st_mode) == 0o640
    assert not list(tmp_path.glob('.morning_2026-11-12.jsonl.*.tmp'))
