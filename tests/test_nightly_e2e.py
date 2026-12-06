"""Joint Phase 3A + 3B end-to-end entry-point gate via `python main.py nightly`.

Runs real subprocesses (`main.py init-db`, `main.py db-maintenance`, `main.py nightly`,
`kap_triage.collect.collector`, `kap_triage.analysis.morning`, and `kap_triage.collect.seal`)
against isolated temp folders with localhost API URLs and a test-only `sitecustomize.py` shim.

Stubbed inside child processes via `tests/e2e_shim/sitecustomize.py`:
- `requests.get`: fake Matriks responses + cross-process request counter log;
- `kap_triage.analysis.pipeline.analyze_rows` & `defence_context`: deterministic extraction (no Ollama);
- `kap_triage.assistant.search.update` & `similar_earlier`: empty index (no sentence-transformers).
"""

from contextlib import closing
from datetime import datetime
import subprocess
import sys
from zoneinfo import ZoneInfo

import duckdb

from kap_triage.collect.collector import CollectionStatus
from kap_triage.collect.nightly import ISTANBUL, list_day
from tests.pull_test_helpers import PROCESS_TIMEOUT, REPO_ROOT, read_request_log, shim_env, write_shim_config


def _run_main(args, env):
    return subprocess.run(
        [sys.executable, '-B', str(REPO_ROOT / 'main.py'), *args],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=PROCESS_TIMEOUT,
    )


def _prepare_db(tmp_path):
    init = _run_main(['init-db'], shim_env(tmp_path))
    assert init.returncode == 0, init.stderr
    assert (tmp_path / 'kap.duckdb').is_file()


def test_nightly_e2e_normal_flow(tmp_path):
    _prepare_db(tmp_path)
    day = list_day(datetime.now(ISTANBUL))
    req_log = tmp_path / 'requests.jsonl'
    cfg = write_shim_config(tmp_path, request_log=str(req_log), mode='ok', day=day, stub_morning=True)

    res = _run_main(['nightly'], shim_env(tmp_path, cfg))

    assert res.returncode == 0, f'stdout={res.stdout}\nstderr={res.stderr}'
    assert 'KAP collector OK' in res.stdout
    assert 'KAP morning list' in res.stdout

    reqs = read_request_log(req_log)
    assert len(reqs) == 3

    with closing(duckdb.connect(str(tmp_path / 'kap.duckdb'), read_only=True)) as con:
        nb = con.execute('SELECT sym, amount FROM new_business').fetchall()
        dc = con.execute('SELECT news_id, symbol FROM disclosures').fetchall()
    assert nb == [('SYNT', 250_000_000.0)]
    assert dc == [('syn-news-1', 'SYNT')]

    assert (tmp_path / f'morning_{day}.md').is_file()
    jsonl_path = tmp_path / f'morning_{day}.jsonl'
    assert jsonl_path.is_file()
    assert 'syn-news-1' in jsonl_path.read_text(encoding='utf-8')

    marker_lines = (tmp_path / 'last_pull.txt').read_text(encoding='utf-8').splitlines()
    log_lines = (tmp_path / 'pull_log.txt').read_text(encoding='utf-8').splitlines()
    assert len(marker_lines) == 1 and ' collector ' in marker_lines[0]
    assert len(log_lines) == 1 and log_lines[0] == marker_lines[0]


def test_nightly_e2e_partial_flow_skips_morning_and_keeps_marker(tmp_path):
    _prepare_db(tmp_path)
    day = list_day(datetime.now(ZoneInfo('Europe/Istanbul')))
    req_log = tmp_path / 'requests.jsonl'
    cfg = write_shim_config(tmp_path, request_log=str(req_log), mode='partial', day=day, stub_morning=True)

    res = _run_main(['nightly'], shim_env(tmp_path, cfg))

    assert res.returncode == CollectionStatus.PARTIAL
    assert 'KAP collector PARTIAL' in res.stdout
    assert 'KAP morning list' not in res.stdout
    assert not (tmp_path / f'morning_{day}.md').exists()
    assert len(read_request_log(req_log)) == 2  # new-business succeeded + news/search returned err

    marker_lines = (tmp_path / 'last_pull.txt').read_text(encoding='utf-8').splitlines()
    assert len(marker_lines) == 1 and ' collector ' in marker_lines[0]


def test_nightly_e2e_maintenance_fails_before_any_request(tmp_path):
    _prepare_db(tmp_path)
    maint = _run_main(['db-maintenance', 'on', '--wait', '1'], shim_env(tmp_path))
    assert maint.returncode == 0, maint.stderr

    req_log = tmp_path / 'requests.jsonl'
    cfg = write_shim_config(tmp_path, request_log=str(req_log), mode='ok', stub_morning=True)

    res = _run_main(['nightly'], shim_env(tmp_path, cfg))

    assert res.returncode != 0
    assert 'KAP collector FAILED' in res.stdout
    assert 'database maintenance' in res.stderr
    assert read_request_log(req_log) == []
    assert not (tmp_path / 'last_pull.txt').exists()
    assert not list(tmp_path.glob('morning_*.md'))


def test_nightly_e2e_corrupt_marker_fails_with_zero_requests(tmp_path):
    _prepare_db(tmp_path)
    marker = tmp_path / 'last_pull.txt'
    marker.write_bytes(b'corrupt marker bytes\n')

    req_log = tmp_path / 'requests.jsonl'
    cfg = write_shim_config(tmp_path, request_log=str(req_log), mode='ok', stub_morning=True)

    res = _run_main(['nightly'], shim_env(tmp_path, cfg))

    assert res.returncode != 0
    assert 'KAP collector FAILED' in res.stdout
    assert 'SKIPPED' not in res.stdout
    assert 'MarkerCorrupt' in res.stderr
    assert read_request_log(req_log) == []
    assert marker.read_bytes() == b'corrupt marker bytes\n'
    assert not list(tmp_path.glob('morning_*.md'))


def test_first_night_readers_on_pure_init_db(tmp_path):
    """After a single first-night run on pure `init-db`, panel routes, charts, and agent readers work without error."""
    _prepare_db(tmp_path)
    day = list_day(datetime.now(ISTANBUL))
    req_log = tmp_path / 'requests.jsonl'
    cfg = write_shim_config(tmp_path, request_log=str(req_log), mode='ok', day=day, stub_morning=True)

    res = _run_main(['nightly'], shim_env(tmp_path, cfg))
    assert res.returncode == 0, f'stdout={res.stdout}\nstderr={res.stderr}'

    probe_script = """
import sys
from fastapi.testclient import TestClient

import kap_triage.web.app as web_app
import kap_triage.web.chat as chat
import kap_triage.web.charts as charts
import kap_triage.web.panel as panel
import kap_triage.assistant.agent as agent

day = sys.argv[1]
chat.in_collection_window = lambda now: False

client = TestClient(web_app.app, base_url='http://127.0.0.1:8765')
for route in (
    f'/day/{day}',
    '/api/v1/desks/latest',
    f'/api/v1/desks/{day}',
    f'/api/desks/{day}',
    '/genel?fiyat=syn-news-1',
):
    resp = client.get(route)
    assert resp.status_code == 200, f'{route} -> {resp.status_code}'

items = panel.load_day(day)
assert items and len(items) == 1
assert charts.charts_for_items(items) == {'syn-news-1': ''}
assert charts.chart_for_state({'intent': 'why_moved', 'symbol': 'SYNT', 'day': day}) == ''
assert charts.chart_for_state({'intent': 'brief', 'symbol': 'SYNT'}) == ''

ctx = agent.load_context()
assert 'SYNT' in ctx['symbols']
assert ctx['last_bar'] is None
moved_msg = agent.tool_why_moved({'symbol': 'SYNT', 'day': day})
assert 'fiyat verisi yok' in moved_msg
print('FIRST_NIGHT_READERS_OK')
"""
    probe = subprocess.run(
        [sys.executable, '-B', '-c', probe_script, day],
        cwd=REPO_ROOT,
        env=shim_env(tmp_path),
        capture_output=True,
        text=True,
        timeout=PROCESS_TIMEOUT,
    )
    assert probe.returncode == 0, f'stdout={probe.stdout}\nstderr={probe.stderr}'
    assert 'FIRST_NIGHT_READERS_OK' in probe.stdout
