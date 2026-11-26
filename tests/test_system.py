"""Regression tests for GET /sistem (kap_triage/web/system.py & system_data.py):
strict route security, zero DB / zero runtime data/ reads, three-way model identity separation,
SHA-256 tamper-detection wording, commit-tagged historical verification records, source-code
parameter parity, privacy scan on rendered HTML, and SVG/accessibility checks.
"""

import hashlib
import re

import duckdb
from fastapi.testclient import TestClient

import kap_triage.analysis.llm as llm
import kap_triage.analysis.morning as morning
import kap_triage.collect.collector as collector
import kap_triage.collect.nightly as nightly
import kap_triage.web.app as app_module
import kap_triage.web.chat as chat
import kap_triage.web.kart as kart
import kap_triage.web.panel as panel
import kap_triage.web.system as system
import kap_triage.web.system_data as SD

LOCAL = 'http://127.0.0.1:8765'
client = TestClient(app_module.app, base_url=LOCAL)


def test_system_route_security_csp_and_night_window(monkeypatch):
    # /sistem never reads DuckDB and stays 200 during the 23:40-23:50 night collection window
    assert panel.reads_db('/sistem') is False
    monkeypatch.setattr(chat, 'in_collection_window', lambda now: True)
    monkeypatch.setattr(duckdb, 'connect', lambda *a, **kw: (_ for _ in ()).throw(AssertionError('DB must not open')))

    r = client.get('/sistem')
    assert r.status_code == 200
    assert r.headers['content-security-policy'] == app_module.CSP
    assert r.headers['content-type'] == 'text/html; charset=utf-8'
    assert '<script' not in r.text
    assert '<title>Veri Yönetimi ve Sistem Doğrulaması</title>' in r.text
    assert '<h1>Veri Yönetimi ve Sistem Doğrulaması</h1>' in r.text
    assert 'href="/sistem">Veri ve Sistem</a>' in r.text
    assert 'Pencere aktif (23:40–23:50' in r.text

    # DNS rebinding guard still applies
    assert client.get('/sistem', headers={'Host': 'evil.example:8765'}).status_code == 403

    # Theme switch returns to /sistem cleanly
    r_theme = client.get('/tema', headers={'Referer': f'{LOCAL}/sistem'}, follow_redirects=False)
    assert r_theme.status_code == 303 and r_theme.headers['location'] == '/sistem'


def test_system_never_reads_runtime_data_files(clean_data_dir, monkeypatch):
    import builtins

    real_open = builtins.open

    def guarded_open(file, *args, **kwargs):
        if str(clean_data_dir) in str(file):
            raise AssertionError(f'GET /sistem must not read runtime data file: {file}')
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, 'open', guarded_open)
    monkeypatch.setattr(panel, 'SAMPLE', True)
    r_sample = client.get('/sistem')
    assert r_sample.status_code == 200 and 'Sentetik demo modu' in r_sample.text

    monkeypatch.setattr(panel, 'SAMPLE', False)
    r_local = client.get('/sistem')
    assert r_local.status_code == 200 and 'Yerel çalışma modu' in r_local.text


def test_system_honesty_guarantees_and_privacy_hygiene():
    body = system.render_body('', sample_mode=False, window_guard=True, in_window=False)

    # All 6 section jump links match real section IDs
    for href, label in SD.SECTION_LINKS:
        assert f'href="{href}"' in body and f'id="{href.lstrip("#")}"' in body and label in body

    # 1. SHA-256 seals framed as tamper-detection, NEVER immutability guarantee
    assert 'değişiklik' in body and 'değiştirilemezlik garantisi vermez' in body

    # 2. Three-way model identity separation
    assert '1. Yapılandırılmış model' in body
    assert '2. Kayıtlı model provenance' in body
    assert '3. Canlı doğrulanmış model kimliği' in body
    assert 'Doğrulanmadı' in body
    expected_prompt_hash = hashlib.sha256(llm.PROMPT.encode('utf-8')).hexdigest()
    assert system.prompt_sha256() == expected_prompt_hash
    assert expected_prompt_hash[:12] in body and expected_prompt_hash in body

    # 3. Historical verification records explicitly commit-tagged and never attributed to newer commits/AMD64
    assert '26fb731' in body and '2ce9448' in body and 'eb9593c' in body
    assert 'AMD64' in body and 'doğrulanmadı' in body.lower()

    # 4. 5 MATCH honesty (recount consistency, NOT evidence authenticity guarantee)
    assert '5 MATCH' in body and 'kanıt dosyalarının özgünlüğünün garantisi değildir' in body

    # 5. Local file presence is NOT system health
    assert 'yerel dosya varlığını sistem sağlığı olarak yorumlamaz' in body

    # 6. No fabricated uptime/SLA/throughput/cost — explicitly Ölçülmedi
    for metric in ('Uptime', 'SLA', 'Throughput', 'maliyeti'):
        assert metric in body
    assert body.count('Ölçülmedi') >= 5

    # 7. No absolute-security or production-readiness claims
    assert 'mutlak güvenlik' in body and 'production readiness' in body

    # 8. Privacy hygiene: zero personal paths, usernames, or personal email addresses in rendered HTML
    privacy_re = re.compile(r'(?i)(/Users/|/home/|@gmail\.|@hotmail\.|@outlook\.|@users\.noreply)')
    assert not privacy_re.findall(body)


def test_system_svgs_accessibility_and_source_parameter_parity():
    body = system.render_body('')

    # 4 institutional inline SVGs, all accessible, zero Turkish-comma SVG coordinates
    assert body.count('<svg ') == 4
    assert body.count('<svg ') == body.count('role="img"')
    assert body.count('viewBox="') == 4 and len(re.findall(r'<svg [^>]*role="img"[^>]*aria-label="', body)) == 4
    assert not re.search(r'\b(?:x|y|x1|x2|y1|y2|cx|cy|width|height)="[0-9]+,[0-9]+"', body)

    # Documented operational constants match actual source code constants
    health_blob = ' '.join(f'{r["mechanism"]} {r["parameters"]}' for r in SD.COLLECTION_HEALTH)
    assert f'LOOKBACK_DAYS = {nightly.LOOKBACK_DAYS}' in health_blob
    assert f'NET_RETRIES = {nightly.NET_RETRIES} × {nightly.NET_WAIT} sn' in health_blob
    assert f'LOCK_RETRIES = {nightly.LOCK_RETRIES} × {nightly.LOCK_WAIT} sn' in health_blob
    assert f'MAX_TRIES = {collector.MAX_TRIES}' in health_blob
    assert f'MIN_INTERVAL = {str(collector.MIN_INTERVAL).replace(".", ",")} sn' in health_blob
    assert f'OK = {int(collector.CollectionStatus.OK)}' in health_blob
    assert f'FAILED = {int(collector.CollectionStatus.FAILED)}' in health_blob
    assert f'PARTIAL = {int(collector.CollectionStatus.PARTIAL)}' in health_blob
    assert f'PRE_PULL_LOCK = {collector.PRE_PULL_LOCK}' in health_blob
    assert morning.TWO_RUN is True and morning.ORDER_V2 is True
    assert str(app_module.MAX_FORM) in ' '.join(g['safeguard'] for g in SD.GOVERNANCE_CONTROLS)
    assert f'{kart.MAX_BODY:,}'.replace(',', '.') in ' '.join(g['safeguard'] for g in SD.GOVERNANCE_CONTROLS)

    # Cross-link from /guvenilirlik to /sistem exists
    assert 'href="/sistem"' in client.get('/guvenilirlik').text
