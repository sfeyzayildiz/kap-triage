"""Shared subprocess & shim helpers for Phase 3B pull-guard, concurrency, crash, and E2E tests."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SHIM_DIR = Path(__file__).resolve().parent / 'e2e_shim'
PROCESS_TIMEOUT = 25


def write_shim_config(tmp_path, name='shim.json', **config):
    cfg_path = tmp_path / name
    cfg_path.write_text(json.dumps(config), encoding='utf-8')
    return cfg_path


def shim_env(data_dir, shim_config_path=None, extra=None):
    env = {k: v for k, v in os.environ.items() if k != 'NTFY_URL'}
    env['KAP_DATA_DIR'] = str(data_dir)
    env['KAP_TOKEN'] = 'synthetic-phase3b-token'
    env['MATRIKS_NB_API'] = 'https://localhost/dumrul'
    env['MATRIKS_NEWS_API'] = 'https://localhost/dumrul'
    env['LOCK_WAIT'] = '1'
    existing_pp = env.get('PYTHONPATH')
    parts = [str(SHIM_DIR), str(REPO_ROOT)]
    if existing_pp:
        parts.append(existing_pp)
    env['PYTHONPATH'] = os.pathsep.join(parts)
    if shim_config_path is not None:
        env['KAP_TEST_SHIM_CONFIG'] = str(shim_config_path)
    else:
        env.pop('KAP_TEST_SHIM_CONFIG', None)
    if extra:
        env.update(extra)
    return env


def read_request_log(log_path):
    p = Path(log_path)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding='utf-8').splitlines() if line.strip()]


def wait_for_file(path, timeout=PROCESS_TIMEOUT):
    deadline = time.monotonic() + timeout
    p = Path(path)
    while not p.exists():
        if time.monotonic() >= deadline:
            raise TimeoutError(f'timed out waiting for {p}')
        time.sleep(0.01)


def reap_child(child):
    try:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=PROCESS_TIMEOUT)
    finally:
        for pipe in (child.stdin, child.stdout, child.stderr):
            if pipe is not None and not pipe.closed:
                pipe.close()


def run_module(module_name, args, env, timeout=PROCESS_TIMEOUT):
    return subprocess.run(
        [sys.executable, '-B', '-m', module_name, *args],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
