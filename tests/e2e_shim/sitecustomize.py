"""Test-only sitecustomize shim for Phase 3B subprocess concurrency, crash, and E2E tests.

Activated ONLY when KAP_TEST_SHIM_CONFIG points to a JSON config file inside a test's temp directory.
Never touches real data/, .env, or external networks.
"""

from datetime import datetime
import fcntl
import gzip
import importlib.abc
import importlib.machinery
import json
import os
import sys
import time
from zoneinfo import ZoneInfo


def _record_request(log_path, url, params):
    if not log_path:
        return
    entry = json.dumps({'pid': os.getpid(), 'url': url, 'params': params or {}}, sort_keys=True) + '\n'
    fd = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.write(fd, entry.encode('utf-8'))
    finally:
        os.close(fd)


class _FakeResponse:
    def __init__(self, status_code, payload=None, content=None):
        self.status_code = status_code
        self._payload = payload
        self.content = content if content is not None else json.dumps(payload).encode('utf-8')

    def json(self):
        return self._payload


def _install_shim(cfg):
    # Skip 1.1s+ rate-limit sleeps inside tests while keeping small polling sleeps intact.
    if cfg.get('fast_sleep', True):
        real_sleep = time.sleep

        def _fast_sleep(seconds):
            if seconds >= 0.9:
                return
            real_sleep(seconds)

        time.sleep = _fast_sleep
    else:
        real_sleep = time.sleep

    # Patch requests.get before any collector/prices/sectors code runs.
    import requests

    req_log = cfg.get('request_log')
    mode = cfg.get('mode', 'ok')
    day_str = cfg.get('day') or datetime.now(ZoneInfo('Europe/Istanbul')).date().isoformat()
    hold_ready = cfg.get('hold_ready')
    hold_release = cfg.get('hold_release')
    crash_on_symbol = cfg.get('crash_on_symbol')
    crash_marker = cfg.get('crash_marker')
    raise_on_call = cfg.get('raise_on_call')
    call_counter = {'n': 0}

    def _maybe_hold():
        if not hold_ready or not hold_release:
            return
        # Only the first writer that creates hold_ready waits (atomically via O_EXCL).
        try:
            fd = os.open(hold_ready, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            return
        try:
            os.write(fd, f'{os.getpid()}\n'.encode('utf-8'))
        finally:
            os.close(fd)
        deadline = time.monotonic() + 20.0
        while not os.path.exists(hold_release):
            if time.monotonic() >= deadline:
                break
            real_sleep(0.01)

    def fake_get(url, params=None, headers=None, timeout=None, **kwargs):
        call_counter['n'] += 1
        _record_request(req_log, url, params)
        _maybe_hold()

        if raise_on_call and call_counter['n'] == raise_on_call:
            raise requests.ConnectionError(f'synthetic transport failure on call {call_counter["n"]}')

        if url.endswith('/v1/new-business-api'):
            if mode == 'nb_fail':
                raise requests.ConnectionError('synthetic new-business failure')
            return _FakeResponse(
                200,
                [
                    {
                        'url': 'https://www.kap.org.tr/Bildirim/999001',
                        'sym': 'SYNT',
                        'date': day_str,
                        'cur': 'TRY',
                        'amount': 250_000_000.0,
                        'desc': 'Synthetic test contract',
                        'per': 202609,
                        'rt': 0.12,
                        'shfRet': 2_000_000_000.0,
                        'tcmbExRt': 1.0,
                        'cumRt': 0.12,
                        'marValRt': 0.05,
                    }
                ],
            )

        if url.endswith('/v2/news/search'):
            if mode == 'partial':
                return _FakeResponse(200, {'id': 'q-partial', 'err': 'synthetic partial search error'})
            return _FakeResponse(200, {'id': 'q-syn-1', 'messageCount': 1})

        if url.endswith('/v2/news/search/page'):
            html = (
                '<table>'
                '<tr><td>Açıklama</td><td>Şirketimiz 250.000.000 TL tutarında yeni iş ilişkisi imzalamıştır.</td></tr>'
                '<tr><td>Yapılan Açıklama Güncelleme mi?</td><td>Hayır (No)</td></tr>'
                '<tr><td>Yapılan Açıklama Düzeltme mi?</td><td>Hayır (No)</td></tr>'
                '</table>'
                '<a href="https://www.kap.org.tr/Bildirim/999001">KAP</a>'
            )
            return _FakeResponse(
                200,
                [
                    {
                        'id': 'syn-news-1',
                        'date': f'{day_str}T12:00:00Z',
                        'headline': 'KAP: SYNT Yeni İş İlişkisi',
                        'symbol': ['SYNT'],
                        'content': html,
                    }
                ],
            )

        if url.endswith('/v1/tick/bar.gz'):
            sym = (params or {}).get('symbol', 'SYNT')
            if crash_on_symbol and sym == crash_on_symbol:
                # Crash only once (guarded by crash_marker so resume succeeds).
                if not crash_marker or not os.path.exists(crash_marker):
                    if crash_marker:
                        with open(crash_marker, 'w', encoding='utf-8') as f:
                            f.write(sym)
                    os._exit(99)
            bars = [
                {
                    'date': day_str,
                    'time': 1700000000,
                    'open': 10.0,
                    'high': 11.0,
                    'low': 9.5,
                    'close': 10.5,
                    'volume': 1000,
                    'totalQuantity': 100,
                    'weightedAverage': 10.2,
                }
            ]
            return _FakeResponse(200, content=gzip.compress(json.dumps(bars).encode('utf-8')))

        if url.endswith('/v4/meta/symbols.gz'):
            return _FakeResponse(
                200, content=gzip.compress(json.dumps([{'sC': 'SYNT', 'sT': 'S', 'seI': 1, 'seC': 'TECH'}]).encode())
            )

        if url.endswith('/v4/meta/sectors.gz'):
            return _FakeResponse(
                200, content=gzip.compress(json.dumps([{'sI': 1, 'd': 'Teknoloji', 'dE': 'Technology'}]).encode())
            )

        raise AssertionError(f'unexpected fake_get url: {url}')

    requests.get = fake_get

    # Import hook for optional module-level stubs (morning LLM/RAG, collection window, kill hooks).
    stub_morning = cfg.get('stub_morning', False)
    allow_window = cfg.get('allow_window', False)
    kill_before_claim = cfg.get('kill_before_claim', False)
    kill_after_claim = cfg.get('kill_after_claim', False)

    if stub_morning or allow_window or kill_before_claim or kill_after_claim:

        class _HookLoader(importlib.abc.Loader):
            def __init__(self, orig_loader):
                self._orig = orig_loader

            def __getattr__(self, name):
                return getattr(self._orig, name)

            def create_module(self, spec):
                return self._orig.create_module(spec)

            def exec_module(self, module):
                self._orig.exec_module(module)
                name = module.__name__
                if allow_window and name in ('kap_triage.collect.prices', 'kap_triage.collect.sectors'):
                    module.in_collection_window = lambda now: False
                if name == 'kap_triage.collect.pull_guard' and (kill_before_claim or kill_after_claim):
                    orig_claim = module.claim

                    def _wrapped_claim(*args, **kwargs):
                        if kill_before_claim:
                            os._exit(99)
                        res = orig_claim(*args, **kwargs)
                        if kill_after_claim:
                            os._exit(99)
                        return res

                    module.claim = _wrapped_claim
                if stub_morning and name == 'kap_triage.analysis.pipeline':
                    module.defence_context = lambda ids: ({}, {})

                    def _stub_analyze_rows(rows, matriks, judge, two_run=False, provenance=False):
                        return [
                            {
                                'amount': 250_000_000.0,
                                'currency': 'TRY',
                                'subject': 'Synthetic test contract',
                                'duration_years': None,
                                'is_related_party': False,
                                'is_foreign_counterparty': False,
                                'is_revision': False,
                                'previous_amount': None,
                                'needs_review': False,
                                'needs_review_reasons': [],
                            }
                            for _ in rows
                        ]

                    module.analyze_rows = _stub_analyze_rows
                if stub_morning and name == 'kap_triage.assistant.search':
                    module.update = lambda *a, **k: (None, 0)
                    module.similar_earlier = lambda *a, **k: []

        class _HookFinder(importlib.abc.MetaPathFinder):
            TARGETS = {
                'kap_triage.collect.prices',
                'kap_triage.collect.sectors',
                'kap_triage.collect.pull_guard',
                'kap_triage.analysis.pipeline',
                'kap_triage.assistant.search',
            }

            def __init__(self):
                self._busy = False

            def find_spec(self, fullname, path, target=None):
                if self._busy or fullname not in self.TARGETS:
                    return None
                self._busy = True
                try:
                    spec = importlib.machinery.PathFinder.find_spec(fullname, path)
                finally:
                    self._busy = False
                if spec is None or spec.loader is None:
                    return None
                spec.loader = _HookLoader(spec.loader)
                return spec

        sys.meta_path.insert(0, _HookFinder())


_CFG_PATH = os.environ.get('KAP_TEST_SHIM_CONFIG')
if _CFG_PATH:
    with open(_CFG_PATH, encoding='utf-8') as _f:
        _install_shim(json.load(_f))
