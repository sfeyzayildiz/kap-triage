# Running with Docker

One command starts the panel (overview, chat, guided form, morning lists, watchlist, review history, themes, reliability page) in a container, so the project does not depend on one Mac's Python setup.

```
docker compose up --build        # first build takes several minutes (torch CPU, sentence-transformers)
# open http://127.0.0.1:8765
```

## What stays outside the image, and why
| Part | Where | Why |
|---|---|---|
| `data/` (DuckDB, morning lists, logs) | mounted from the host (`./data:/app/data`) | Matriks data is licensed: it is never baked into an image or pushed to a registry. |
| `.env` (`KAP_TOKEN`) | passed at run time, optional | Only collection needs the token; the panel does not. |
| Ollama + `gemma4:e4b` | runs on the host; the container calls `OLLAMA_HOST=http://host.docker.internal:11434` | On a Mac, Docker cannot use the GPU; a model inside the container would be many times slower. On a Linux GPU server, Ollama (or vLLM) would run as a second service next to the app. |
| Embedding and reranker weights | named volume `model-cache` | Downloaded once on the first search, kept across rebuilds. |

With `docker-compose.yml` the port is published on `127.0.0.1` only, like the Mac setup, so the panel is not reachable from the network (a hand-written `docker run -p 8765:8765` would publish it more widely). Inside the container it binds `0.0.0.0` (`PANEL_HOST`), which is required for the port mapping. Requests must carry a `Host` of `127.0.0.1`, `localhost` or `panel` (the compose name n8n uses); POST forms also check `Origin` against `127.0.0.1` and `localhost`.

On Linux hosts, the container runs as the non-root `app` user (UID `1000` in this image). Ensure the bind-mounted `./data` directory is writable by UID `1000` (or match ownership / container user) so the panel can read `data/` and append to `data/review_log.jsonl`.

## n8n and Mailpit (desk e-mails)
The same compose file starts `n8n` (`127.0.0.1:5678`, telemetry, version checks, templates and personalization off) and `mailpit` (web inbox `127.0.0.1:8025` and local SMTP `127.0.0.1:1025` for `smtp-mcp`, version check off). n8n reaches the panel as `http://panel:8765` and Mailpit as `mailpit:1025` inside the Docker network; all published ports bind to `127.0.0.1` only. One-time import and the measured check: `docs/n8n_guide.md`; rule and result: `docs/n8n_routing_rule.md`.

## Other commands in the same image
```
docker compose run --rm panel python main.py agent "Bugün neye bakmalıyım?"
docker compose run --rm panel python -m kap_triage.analysis.morning --date 2026-09-17 --from-pipeline data/pipeline_2026-09-17.jsonl
docker compose run --rm panel python main.py panel --stats
```
The image holds the package, `main.py`, `docs/`, the five public frozen JSONL files in `evidence/` (`set_c.jsonl`, `regex_set_c.jsonl`, `set_d.jsonl`, `injection_set_c.jsonl`, `rag_set_d.jsonl` — used by `verify-results` and `layer-attribution`), and `sample/` (the kap-kart examples); private data and the test suite stay outside (`pytest` runs locally and in CI).

## Not in Docker (on purpose)
- **Nightly collection** stays on the Mac (launchd, `~/projects/kap-deploy`): Matriks allows one pull per day, and `pull_guard` enforces this via `pull.lock` and `last_pull.txt` (`docs/runbook.md` also documents `init-db` and `db-maintenance` coordination). Running collection from a container as well would risk a second pull.
- **Collection window:** do not use the panel between 23:40 and 23:50, the same rule as on the Mac (the nightly job writes to the same DuckDB file).

## How a company would run it
The same image on an internal server or a private cloud (Turkish banks and brokers usually keep data on premises): the app container, an Ollama or vLLM container on a GPU node, the database on a managed volume, a reverse proxy with single sign-on in front of the panel, and the nightly collection as a scheduled job. None of that is needed for this prototype; the image is the first step towards it.
