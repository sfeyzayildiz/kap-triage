"""Tests for kap_triage/collect/pull_guard.py: single daily pull, fail-closed marker, pull.lock, and durability."""

from datetime import date
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

import pytest

from kap_triage.collect import pull_guard
from kap_triage.collect.pull_guard import AlreadyPulled, MarkerCorrupt, claim, pulled_today, read_marker
from tests.pull_test_helpers import PROCESS_TIMEOUT, REPO_ROOT, shim_env


@pytest.fixture(autouse=True)
def release_locks():
    yield
    pull_guard.release_pull_locks()


def test_pull_guard():
    d1, d2 = date(2026, 11, 11), date(2026, 11, 12)
    with tempfile.TemporaryDirectory() as tmp:
        p, l = os.path.join(tmp, 'm.txt'), os.path.join(tmp, 'l.txt')
        assert read_marker(p) is None and pulled_today(d1, p) is None
        assert claim('prices', today=d1, path=p, log=l) is None
        assert pulled_today(d1, p) == 'prices' and pulled_today(d2, p) is None
        for kind, kw in (('collector', {}), ('prices', {}), ('prod_refresh', {'after': ('sectors',)})):
            with pytest.raises(AlreadyPulled) as exc:
                claim(kind, today=d1, path=p, log=l, **kw)
            assert 'prices' in str(exc.value) and p in str(exc.value)
        assert claim('prices', resume=True, today=d1, path=p, log=l) == 'prices'  # resumable same-kind session
        assert claim('sectors', after=('prices',), today=d1, path=p, log=l) == 'prices'  # same approved session
        assert pulled_today(d1, p) == 'sectors'
        assert claim('collector', today=d2, path=p, log=l) is None  # next day is free
        with open(l, encoding='utf-8') as f:
            lines = f.read().splitlines()
        assert len(lines) == 4 and lines[-1].startswith('2026-11-12 collector ')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('garbage')
        with pytest.raises(MarkerCorrupt):
            read_marker(p)
        with pytest.raises(MarkerCorrupt):
            claim('collector', today=d1, path=p, log=l)
        assert Path(p).read_text(encoding='utf-8') == 'garbage'


@pytest.mark.parametrize(
    ('payload', 'chmod_zero'),
    [
        (b'garbage\xff\x00bytes', False),
        (b'', False),
        (b'2026-11-11 Bad-Kind 12:00\n', False),
        (b'2026-11-11 9x 12:00\n', False),
        (b'2026-11-11 x! 12:00\n', False),
        (b'2026-11-11 collector\n', False),
        (b'2026-11-11 collector 12:00\n', True),
    ],
    ids=[
        'garbage-bytes',
        'empty-file',
        'malformed-kind-upper-hyphen',
        'malformed-kind-leading-digit',
        'malformed-kind-punct',
        'wrong-field-count',
        'chmod-000',
    ],
)
def test_corrupt_marker_fails_closed_in_claim_and_cli(tmp_path, payload, chmod_zero):
    if chmod_zero and os.geteuid() == 0:
        pytest.skip('root bypasses file modes')
    marker = tmp_path / 'last_pull.txt'
    log = tmp_path / 'pull_log.txt'
    marker.write_bytes(payload)
    if chmod_zero:
        os.chmod(marker, 0)
    try:
        with pytest.raises(MarkerCorrupt) as caught:
            claim('collector', today=date(2026, 11, 11), path=marker, log=log)
        assert 'inspect pull_log.txt' in str(caught.value)
        assert 'delete' in str(caught.value)
        assert not log.exists()

        cli = subprocess.run(
            [sys.executable, '-B', '-m', 'kap_triage.collect.pull_guard'],
            cwd=REPO_ROOT,
            env=shim_env(tmp_path),
            capture_output=True,
            text=True,
            timeout=PROCESS_TIMEOUT,
        )
        assert cli.returncode != 0
        assert 'corrupt' in cli.stderr.lower()
    finally:
        if chmod_zero:
            os.chmod(marker, stat.S_IRUSR | stat.S_IWUSR)
    assert marker.read_bytes() == payload


def test_log_append_failure_propagates_and_preserves_marker(tmp_path):
    marker = tmp_path / 'last_pull.txt'
    log = tmp_path / 'pull_log.txt'
    log.mkdir()  # appending to a directory raises IsADirectoryError (OSError)

    with pytest.raises(OSError):
        claim('collector', today=date(2026, 11, 11), path=marker, log=log)

    assert marker.exists()
    assert read_marker(marker)[:2] == (date(2026, 11, 11), 'collector')


def test_fsync_failure_after_marker_replace_propagates_and_preserves_marker(tmp_path, monkeypatch):
    marker = tmp_path / 'last_pull.txt'
    log = tmp_path / 'pull_log.txt'
    real_fsync = os.fsync
    calls = {'n': 0}

    def fail_on_dir_fsync(fd):
        calls['n'] += 1
        if calls['n'] == 2:  # 1st fsync is temp marker file; 2nd is directory fsync after os.replace
            raise OSError('synthetic fsync failure after replace')
        return real_fsync(fd)

    monkeypatch.setattr(pull_guard.os, 'fsync', fail_on_dir_fsync)
    with pytest.raises(OSError, match='synthetic fsync failure'):
        claim('collector', today=date(2026, 11, 11), path=marker, log=log)

    assert marker.exists()
    assert read_marker(marker)[:2] == (date(2026, 11, 11), 'collector')
    assert not log.exists()


def test_historical_unknown_kinds_read_valid_and_block_same_day_claim(tmp_path):
    marker = tmp_path / 'last_pull.txt'
    log = tmp_path / 'pull_log.txt'

    marker.write_text('2026-11-19 fdv 18:00\n', encoding='utf-8')
    assert read_marker(marker) == (date(2026, 11, 19), 'fdv', '18:00')

    marker.write_text('2026-11-18 capital 12:05\n', encoding='utf-8')
    assert read_marker(marker) == (date(2026, 11, 18), 'capital', '12:05')
    assert pulled_today(today=date(2026, 11, 18), path=marker) == 'capital'

    with pytest.raises(AlreadyPulled) as caught:
        claim('collector', today=date(2026, 11, 18), path=marker, log=log)
    assert 'capital' in str(caught.value)

    assert claim('sectors', after=('capital',), today=date(2026, 11, 18), path=marker, log=log) == 'capital'

    with pytest.raises(ValueError, match='unknown pull kind'):
        claim('capital', today=date(2026, 11, 19), path=marker, log=log)


def test_unreadable_marker_permission_error_fails_closed_regardless_of_uid(tmp_path, monkeypatch, capsys):
    import builtins
    import errno

    payload = b'2026-11-11 collector 12:00\n'
    marker = tmp_path / 'last_pull.txt'
    log = tmp_path / 'pull_log.txt'
    marker.write_bytes(payload)
    real_open = builtins.open

    def deny_marker_open(file, *args, **kwargs):
        try:
            target = os.fspath(file)
        except TypeError:
            target = None
        if target == str(marker):
            raise PermissionError(errno.EACCES, 'Permission denied', target)
        return real_open(file, *args, **kwargs)

    with monkeypatch.context() as scoped:
        scoped.setattr(builtins, 'open', deny_marker_open)
        scoped.setattr(pull_guard, 'MARKER', str(marker))
        with pytest.raises(MarkerCorrupt) as caught:
            claim('collector', today=date(2026, 11, 11), path=marker, log=log)
        assert 'Permission' in str(caught.value)
        assert not log.exists()

        rc = pull_guard.main()
        assert rc != 0
        assert 'corrupt' in capsys.readouterr().err.lower()

    assert marker.read_bytes() == payload
