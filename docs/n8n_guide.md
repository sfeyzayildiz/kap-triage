# n8n desk e-mails: setup and run

See `docs/n8n_routing_rule.md` for the routing rule.

**Phase 8F.1 is for synthetic testing only.** An empty API list does not verify collection success. Collection verification is planned for 8F.2. Durable duplicate protection and SMTP reconciliation are planned for 8F.3. Keep this export inactive for live use.

## Workflow
The schedule runs at 07:30 in Europe/Istanbul. Monday requests Friday, Saturday and Sunday. Tuesday through Friday request the previous calendar day. The webhook requires one valid `?day=YYYY-MM-DD`.

Each date uses `GET http://panel:8765/api/v1/desks/<day>`. The workflow checks each response against its own requested date before sending through the existing SMTP node. The desk, order and text come from `kap_triage/analysis/desks.py`.

The summary includes every requested day. `empty` means the API returned a matching date and an empty desk list. `missing` means the API reported a missing list for that date. Date mismatches, malformed responses, collection-window responses and request errors appear separately. One day's error does not prevent the others from being processed. The `sent` count reflects SMTP acceptance. Investigate an `smtp_error` or `partial_failure` before retrying because some e-mails may already have been accepted.

## Isolated runtime test

Run the preparation blocks from the repository root in one shell. The lab gets a unique Compose project, a dedicated SQLite volume, an internal network and zero published host ports. The test uses a fake panel and an in-memory SMTP sink with no relay. Only the exported workflow and its local SMTP credential are copied from the repository. The lab uses neither the repository Compose file nor its environment or data files.

```sh
LAB=$(mktemp -d "${TMPDIR:-/tmp}/kap-8f1.XXXXXXXX")
LAB_PROJECT=$(basename "$LAB" | tr '[:upper:]' '[:lower:]' | tr . -)
lab_dc() {
  docker compose --env-file /dev/null --project-directory "$LAB" \
    --project-name "$LAB_PROJECT" --file "$LAB/compose.yml" "$@"
}
cp n8n/credentials_mailpit.json "$LAB/credentials.json"
python3 - "$LAB" <<'PY'
import json
import sys
from pathlib import Path

workflow = json.loads(Path("n8n/desk_routing.json").read_text())
assert workflow["active"] is False
schedule = next(node for node in workflow["nodes"] if node["type"] == "n8n-nodes-base.scheduleTrigger")
schedule.update(
    type="n8n-nodes-base.webhook", typeVersion=2, webhookId="35673925-859a-4f6e-810b-317446bd3627",
    parameters={"httpMethod": "GET", "path": "desk-routing-monday", "responseMode": "lastNode", "options": {}},
)
inject = "Synthetic Monday timestamp"
workflow["nodes"].append({
    "id": "0c80feda-c916-4b9e-abc7-ff95aeb211c5", "name": inject, "type": "n8n-nodes-base.code",
    "typeVersion": 2, "position": [100, 220],
    "parameters": {"jsCode": 'return [{json: {timestamp: "2026-11-30T07:30:00.000+03:00"}}];'},
})
workflow["connections"][inject] = workflow["connections"][schedule["name"]]
workflow["connections"][schedule["name"]] = {"main": [[{"node": inject, "type": "main", "index": 0}]]}
Path(sys.argv[1], "workflow.json").write_text(json.dumps(workflow))
PY
cat > "$LAB/compose.yml" <<'YAML'
services:
  n8n:
    image: n8nio/n8n:1.123.88
    environment:
      TZ: Europe/Istanbul
      GENERIC_TIMEZONE: Europe/Istanbul
      N8N_DIAGNOSTICS_ENABLED: "false"
      N8N_VERSION_NOTIFICATIONS_ENABLED: "false"
      N8N_TEMPLATES_ENABLED: "false"
    volumes:
      - n8n-state:/home/node/.n8n
      - ./workflow.json:/lab/workflow.json:ro
      - ./credentials.json:/lab/credentials.json:ro
      - ./smoke.cjs:/lab/smoke.cjs:ro
    networks: [isolated]
  panel:
    image: n8nio/n8n:1.123.88
    entrypoint: ["node", "/lab/fixture.cjs"]
    volumes:
      - ./fixture.cjs:/lab/fixture.cjs:ro
    networks:
      isolated:
        aliases: [mailpit]
networks:
  isolated:
    internal: true
volumes:
  n8n-state:
YAML
```

The derived workflow replaces the schedule trigger with a local webhook that supplies a fixed Monday timestamp. The manual webhook, date calculation, HTTP Request, item pairing, loop and Email Send nodes run in n8n. Cron registration and firing remain outside this deterministic test.

```sh
cat > "$LAB/fixture.cjs" <<'JS'
const http = require('node:http');
const net = require('node:net');
const readline = require('node:readline');
const attempts = [];
const delivered = [];
const desk = (name) => ({ desk: name, to: `${name}@masa.local`, subject: 'Synthetic', text: 'Synthetic' });

http.createServer((req, res) => {
  if (req.url === '/smtp-results') return res.end(JSON.stringify({ attempts, delivered }));
  const day = /^\/api\/v1\/desks\/(\d{4}-\d{2}-\d{2})$/.exec(req.url)?.[1];
  if (day === '2026-12-04') return req.socket.destroy();
  const fixture = {
    '2026-11-27': [200, { day, desks: [desk('friday'), desk('reject')] }],
    '2026-11-29': [200, { day, desks: [desk('sunday')] }],
    '2026-12-01': [200, { day, desks: [desk('valid')] }],
    '2026-12-02': [200, { day, desks: [] }],
    '2026-12-03': [503, { error: 'collection window', retry_after: '23:50' }],
    '2026-12-05': [200, { day: '2026-12-02', desks: [desk('stale')] }],
    '2026-12-06': [200, '{broken'],
  };
  const [status, body] = fixture[day] ?? [404, { day, error: 'no morning list' }];
  res.writeHead(status, { 'content-type': 'application/json' });
  res.end(typeof body === 'string' ? body : JSON.stringify(body));
}).listen(8765, '0.0.0.0');

net.createServer((socket) => {
  const say = (line) => socket.write(line + '\r\n');
  let recipient, receiving = false;
  socket.on('error', () => socket.destroy());
  say('220 synthetic SMTP sink');
  readline.createInterface({ input: socket, crlfDelay: Infinity }).on('line', (line) => {
    if (receiving) {
      if (line === '.') {
        receiving = false;
        delivered.push(recipient);
        say('250 accepted by synthetic sink');
      }
    } else if (/^(EHLO|HELO|MAIL FROM:|RSET)/i.test(line)) {
      recipient = undefined;
      say('250 ok');
    } else if (/^RCPT TO:/i.test(line)) {
      const address = /<([^>]+)>/.exec(line)?.[1];
      attempts.push(address);
      if (/^(valid|friday|sunday)@masa\.local$/.test(address)) {
        recipient = address;
        say('250 ok');
      } else {
        say('550 rejected by synthetic sink');
      }
    } else if (line === 'DATA' && recipient) {
      receiving = true;
      say('354 send body');
    } else if (line === 'QUIT') {
      socket.end('221 bye\r\n');
    } else {
      say('503 unsupported sequence');
    }
  });
}).listen(1025, '0.0.0.0');
JS
cat > "$LAB/smoke.cjs" <<'JS'
const assert = require('node:assert/strict');
const { setTimeout: sleep } = require('node:timers/promises');
const url = 'http://127.0.0.1:5678';
const get = (path) => fetch(url + path, { signal: AbortSignal.timeout(40000) });
const result = (day, status, sent = 0, failedDesks = []) => ({ day, status, sent, failedDesks });

async function main() {
  for (let i = 0; i < 60; i++) {
    if (await fetch(url + '/healthz', { signal: AbortSignal.timeout(1000) }).then(r => r.ok, () => false)) break;
    if (i === 59) throw new Error('n8n did not become ready');
    await sleep(1000);
  }
  const cases = [
    result('2026-12-01', 'sent', 1), result('2026-12-02', 'empty'), result('2026-11-28', 'missing'),
    result('2026-12-03', 'collection_window'), result('2026-12-04', 'request_error'),
    result('2026-12-05', 'date_mismatch'), result('2026-12-06', 'invalid_response'),
  ];
  for (const day of cases) {
    const response = await get('/webhook/desk-routing?day=' + day.day);
    assert.equal(response.status, 200);
    assert.deepEqual(await response.json(), { day: day.day, sent: day.sent, days: [day] });
  }
  for (const query of ['', '?day=latest', '?day=2026-02-30']) {
    assert.equal((await get('/webhook/desk-routing' + query)).ok, false);
  }
  const monday = await get('/webhook/desk-routing-monday');
  assert.equal(monday.status, 200);
  assert.deepEqual(await monday.json(), { sent: 2, days: [
    result('2026-11-27', 'partial_failure', 1, ['reject']),
    result('2026-11-28', 'missing'),
    result('2026-11-29', 'sent', 1),
  ] });
  const sink = await fetch('http://panel:8765/smtp-results').then(response => response.json());
  assert.deepEqual(sink.attempts.sort(), ['friday', 'reject', 'sunday', 'valid'].map(name => name + '@masa.local'));
  assert.deepEqual(sink.delivered.sort(), ['friday', 'sunday', 'valid'].map(name => name + '@masa.local'));
  console.log('Isolated n8n runtime smoke test passed.');
}
main().catch(error => { console.error(error); process.exitCode = 1; });
JS
```

Run the Docker commands only after approval and with a local Docker context. `lab_dc pull` is needed only when the pinned image is unavailable locally and registry access is approved.

```sh
lab_dc config --quiet
lab_dc run --rm --no-deps --pull never n8n --version
lab_dc run --rm --no-deps --pull never n8n import:credentials --input=/lab/credentials.json
lab_dc run --rm --no-deps --pull never n8n import:workflow --input=/lab/workflow.json
lab_dc run --rm --no-deps --pull never n8n update:workflow --id=kapDeskRouting01 --active=true
lab_dc up -d --pull never
lab_dc exec -T n8n node /lab/smoke.cjs
```

The activation command applies only to the temporary database. Use `lab_dc logs n8n panel` for lab diagnostics. After capturing the test result, run `lab_dc down --volumes` to clean up this project's containers, network and SQLite volume. Prepare a fresh lab for each retry so SMTP assertions start with an empty sink.

## In a firm
Before live use, finish collection verification and duplicate protection. Configure the SMTP credential for the approved mail server and group sectors with `DESKS` in `kap_triage/web/panel.py`.
