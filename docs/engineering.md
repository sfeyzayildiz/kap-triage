# Engineering quality, reproduction and the code

[← README](../README.md) · [documentation index](README.md)

What keeps a wrong number from reaching a decision silently, what the test suite covers, what can be rerun from this repository, the two ways to see the UI, and how the code is organised. Moved here from the README in December 2026 without changes to the claims.

## Engineering for trust
The parts that keep a wrong number from reaching a decision silently, and the parts that let a reader check the claims. Each item names the file where it lives.

- **A review decision belongs to one extraction**: see [human review](system_guide.md#6-human-review-and-the-panel).
- **Collection states, not silent gaps** ([`kap_triage/collect/collector.py`](../kap_triage/collect/collector.py), [`nightly.py`](../kap_triage/collect/nightly.py), [runbook](runbook.md#nightly-automatic)). In the version 2 code (covered by tests; its live behaviour has not been verified), a nightly run ends `OK`, `PARTIAL`, `FAILED` or `SKIPPED` (the daily pull guard already recorded a pull); only `OK` starts a new morning list, and only database lock contention before the pull is retried. An incoming vendor row that would clear a value already stored is rejected. The phone alert carries counts or fixed failure text, never an exception or data.
- **Fail-closed database lifecycle and pull guard** ([`kap_triage/database.py`](../kap_triage/database.py), [`kap_triage/collect/pull_guard.py`](../kap_triage/collect/pull_guard.py)). Only `init-db` creates a usable database: a writer that finds no database stops instead of creating one, and the blank file DuckDB itself can create if the database vanishes during the open is detected, never used and never deleted. A missing, uninitialized (no KAP tables), replaced, unreadable or in-maintenance database stops the run before the day's pull is claimed; an initialized database with no rows yet is valid; a committed write-ahead log is kept by a hard-link guard, and `db-maintenance` coordinates moves and restores and refuses while an outside DuckDB writer holds the file (an inconclusive check refuses too, unless overridden for a damaged database). The day's single vendor pull runs under a non-blocking lock with an atomically written, `fsync`ed marker; a second puller stops at once, and a corrupt marker means `FAILED`, never `SKIPPED`. Tests use real processes and count the requests reaching a fake vendor, and an end-to-end `main.py nightly` run starts from a fresh `init-db`. Scope: one user on one host, protecting against accidental concurrent runs and crashes, not a same-UID adversary; the live behaviour of version 2 is unverified.
- **Model provenance in saved runs** ([architecture](architecture.md#model-provenance-in-saved-runs)). Each saved row records the Git `HEAD`, SHA-256 hashes of the fixed prompt templates, and the model digest and Ollama version observed on the running server; anything unavailable is `UNVERIFIED`, and cache hits and mock clients are labelled. Disclosure text, prompts and model answers are not written to the trace. A batch observation cannot prove that the model did not change between calls; that limit is stated.
- **Code, not an LLM, where an error would be silent.** Relative periods ("geçen ay", "son 3 ay") come from a fixed phrase table; the desk, the order and the e-mail text come from code, and n8n only delivers. The tests run the exported n8n Code nodes in Node.js on synthetic items to check the routing and that no amount leaks.
- **An isolated, hardened synthetic demo** ([`docs/demo_release.md`](demo_release.md)). A separate read-only app with no database, network calls or model. Public mode refuses to start without a Host allowlist and HTTPS origins (4/4 incomplete or invalid configurations refused). Responses carry a hash-pinned CSP (`default-src 'none'`, no JavaScript); inputs and concurrency are capped (query 2 KiB, body 16 KiB, 16 fields; 16 page requests and 8 POSTs at a time, then 503). The wheel is built from an allowlist with a `RECORD` audit and input-drift manifest (`deploy/demo/inputs.sha256`); `Dockerfile.demo` installs offline (`--network=none`) and runs as a non-root user. The wheel is byte-identical on macOS and Linux, pinned in `Dockerfile.demo` and drift-guarded; the hardened container was checked on 6 Dec 2026 (4/4 incomplete or invalid start configurations refused, 47/47 HTTP checks; hashes and the historical 29 Nov record are in [`docs/demo_release.md`](demo_release.md)). The demo fixture is rebuilt byte for byte from the sample-data builder.
- **kap-kart: the card without licensed data**: see [kap-kart](system_guide.md#9-kap-kart-the-card-from-any-public-kap-text).
- **Tests and CI**: see [what the 675 tests cover](#what-the-675-tests-cover).

## What the 675 tests cover
38 test files with 390 test functions, 675 tests after parametrization on the 6 Dec 2026 release candidate (macOS and a CI-equivalent non-root Linux run): review binding and stale forms (35 functions), demo security, packaging and pin-drift guard (72), real-process concurrency and crash tests asserting vendor request counts, the `main.py nightly` end-to-end gate on fresh `init-db` output, a simulated inode-reuse WAL-recovery test, and the n8n Code nodes run in Node.js. CI runs ruff, pytest, `verify-results` (five `MATCH` lines) and a schema and count check of `layer-attribution`. The tests use a fake model and made-up data: they check the software, not accuracy, which comes from the measured sets.

| area | tests | what they check (examples) | files |
|---|---:|---|---|
| Data collection and storage | 169 | only `init-db` creates a database; a missing, replaced, vanished or uninitialized database stops the run before the pull is claimed; crash-WAL recovery, including inode reuse; one vendor pull per day under a lock with real processes; a corrupt marker fails closed; a vendor row cannot clear a stored value; run states; `main.py nightly` end to end from fresh `init-db` output | `test_collector`, `test_database`, `test_nightly`, `test_pull_guard`, `test_nightly_e2e`, `test_collect_prices`, `test_sectors`, `test_seal` |
| Analyst review and decision integrity | 166 | a decision binds the six fields that drive importance; a stale form is refused; an evidence outage fails closed; parallel submissions write complete records; atomic publication; the log is locked and synced; what each surface shows for pending, confirmed and rejected items | `test_review_binding` |
| Synthetic demo: security, rendering, packaging | 134 | fixture integrity; registered routes and security headers; the CSP hash matches both themes; public mode refuses incomplete or invalid configurations; cross-origin forms are refused; the wheel's pin and input manifest | `test_demo`, `test_demo_pin` |
| Desk e-mails and approvals | 59 | the exported n8n Code nodes run in Node.js (Istanbul calendar days, date validation, failure isolation); desk routing; nothing is sent before approval, a decline sends nothing, a second approval does not send twice, an amount stops the message | `test_desks`, `test_approvals`, `test_mail_mcp` |
| Panel pages | 52 | local hosts only; cross-site posts refused; security headers; the reliability page's numbers come from one source and avoid forbidden claims; system page, charts, chat and guided form with a fake agent | `test_app`, `test_reliability`, `test_panel`, `test_system`, `test_charts`, `test_form`, `test_chat`, `test_watchlist`, `test_themes` |
| Agent, search and MCP | 35 | route validation; names decide the ticker; one tool per route; relative periods; the card cache is bound to a source fingerprint and fails closed; the date-broadening notice; honest rerank wording; MCP tool list | `test_agent`, `test_search`, `test_mcp_server`, `test_names`, `test_periods`, `test_clusters` |
| Extraction, rules, importance, kap-kart | 34 | money parsing and the amount rules (projection, cumulative total, currency); the vendor cross-check and source check; importance points; saved-run provenance; kap-kart flags failures, imports no database or vendor code and escapes its output | `test_kart`, `test_pipeline`, `test_rules`, `test_importance`, `test_defence`, `test_morning`, `test_analysis_prices` |
| Published evidence | 25 | each published evidence file holds only safe fields; the recount matches `docs/results.md`, and a changed number is detected; layer attribution | `test_evidence` |
| Sample data | 1 | the made-up sample builds | `test_sample_data` |

Counted per file with `pytest --collect-only` on 6 Dec 2026; the column sums to 675. CI runs on every pull request and every push to `main`.

## Run it yourself
### What you can rerun here and what is frozen evidence
| Runs from this repository without licensed data | Frozen evidence only |
|---|---|
| `verify-results`: recounts Set C, the regex comparison, Set D, prompt injection and Set D search from `evidence/` | the licensed texts and gold labels (they stay on the author's machine) |
| `layer-attribution`: reason-code groups of the Set C and D evidence, with leave-one-out and empirical risk–coverage (descriptive) | the end-to-end diagnostic harness and its raw outputs (protocol and report are public) |
| pytest, ruff, the synthetic demo and most of the sample panel (no model download; [what works without a model](../sample/README.md#what-works-without-a-model)); kap-kart, the chat and the company brief need a local model (`gemma4:e4b`, about 9.5 GB) | measurement scripts kept in the development repository |

Use Python 3.12 and, for the tests, Node.js 22 (the tests run the exported n8n Code nodes; without `node` those tests fail). This is the same install the CI uses; it leaves out the search models (`torch`, several GB).

```sh
git clone https://github.com/sfeyzayildiz/kap-triage.git
cd kap-triage
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e '.[dev]'
python main.py verify-results      # five MATCH lines
python main.py layer-attribution   # reason-code groups of the Set C and D evidence (JSON)
python -m pytest -q
ruff check .
python main.py panel --sample      # open http://127.0.0.1:8765/genel
```

The method and limits of the layer attribution: [`docs/metrics_faq.md`](metrics_faq.md#retrospective-layer-attribution). The sample panel runs on 12 invented companies and 57 invented disclosures; their morning lists were made by the real nightly chain, and only the model's answers were written in advance. A 10-minute guided tour: [`sample/README.md`](../sample/README.md). Queue a desk e-mail with `python main.py mail --send --day YYYY-MM-DD --desk DESK --sample`, then approve it or enter a rejection reason at `http://127.0.0.1:8765/onay`. `requirements.txt` pins the direct dependencies and search packages used in the clean-clone checks and Docker.

### Two ways to view the UI
- **Full local analyst panel (`kap_triage.web.app:app`):** the walkthrough GIF below. Runs locally with DuckDB, Ollama queries, watchlists, analyst confirm / reject logging and e-mail approvals (`python main.py panel --sample`).
- **Isolated synthetic presentation demo (`kap_triage.demo.app:app`):** the two screenshots below. A read-only app (`fastapi` + `uvicorn` only) serving 57 synthetic disclosures, 35 days, 12 fictional companies and 8 prepared scenarios from a validated JSON fixture.

![Walkthrough of the local analyst panel on isolated synthetic sample data: the overview, the flagged SGL1 case and its rejection, the review history, two chat answers, a kap-kart card, the /onay approval page, the measured results and the system page](img/synthetic_demo.gif)

*Eight steps in the local analyst panel on isolated synthetic sample data (`python main.py panel --sample`, dark theme, 6 Dec 2026): (1) the morning overview and an importance score computed in code (SVN1); (2) the hidden-instruction case SGL1 with its price chart, rejected by an analyst; (3) the review history (`/kontroller`); (4) two chat questions answered by the LangGraph agent; (5) a kap-kart card for a currency-trap text; (6) a desk e-mail waiting for approval at `/onay`; (7) the measured results (`/guvenilirlik`); (8) the system page with its six layers and the verification ledger (675 passed, 5 `MATCH`). The label above each frame was added for this recording; it is not part of the panel. All companies, amounts and prices are made up. The morning lists use pre-written sample extractions; the chat and kap-kart steps ran the local `gemma4:e4b` live. No licensed data is shown.*

![Synthetic presentation demo — /genel financial overview in dark theme with left navigation](img/demo_genel_dark.png)

**1. Financial overview (`/genel`):** flagged items first (without an importance level, because their amount is not confirmed), then unflagged items by importance, with filters for day, company, importance and review status.

![Synthetic presentation demo — SGL1 disclosure detail and human-review warning in dark theme with left navigation](img/demo_sgl1_dark.png)

**2. Flagged hidden-instruction case (`/day/2026-11-04#s9900041`):** the reported amount (`8.400.000 TL`) next to the prepared, misled model output (`840.000.000 TL`, synthetic, not confirmed), the warning `UYARI · İnsan incelemesi gerekli · 100 kat fark` with both reasons, the real source sentence and the planted line, and no importance score until an analyst confirms the amount.

Run the demo locally from the repo root (Python 3.12 with `fastapi==0.160.0` and `uvicorn==0.37.0`; no DuckDB or Ollama required):

```sh
python -m uvicorn kap_triage.demo.app:app --host 127.0.0.1 --port 8765 --no-access-log
# open http://127.0.0.1:8765/genel
```

## More
<details>
<summary>Archived screenshots from the v1 panel</summary>

The v1 panel used a masking mode to hide licensed values. Version 2 provides a separate presentation demo that uses only synthetic data. See [Two ways to view the UI](#two-ways-to-view-the-ui) above.

| Morning list per desk | Guided form: company brief | Reliability page |
|---|---|---|
| ![Day page in demo mode](img/day_demo.png) | ![Company brief in demo mode](img/brief_demo.png) | ![Reliability page](img/reliability.png) |

<img src="img/overview_demo.png" alt="Overview page in demo mode" width="640">

Overview, the panel's start page (demo mode, real data, 22 Nov). The last list (21 Nov) had no new disclosures, so its counts are 0; the chart and the 8 review decisions are real (in 5, the flag caught a real extraction error).

</details>

<details>
<summary>How to run with a Matriks token</summary>

Needs Python 3.12, Ollama with `gemma4:e4b`, and `KAP_TOKEN` in `.env`.
```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pip install --no-deps -e .
.venv/bin/python main.py init-db                                       # once, on a new installation: creates 4-table data/kap.duckdb (never overwrites)
.venv/bin/python main.py nightly                                       # nightly collection + morning list (launchd: deploy/)
.venv/bin/python -m kap_triage.analysis.morning --date 2026-10-30      # morning list for one day
.venv/bin/python main.py agent "Bugün neye bakmalıyım?"                 # ask the agent ("What should I look at today?")
.venv/bin/python main.py panel                                         # panel: http://127.0.0.1:8765
```
Before moving, restoring or retargeting `kap.duckdb` or `data/`, follow the mandatory [`db-maintenance` procedure](runbook.md#changing-the-database-mandatory-procedure); before updating the live deploy clone, run the [post-audit deployment checklist](runbook.md#post-audit-deployment-checklist). With Docker: `docker compose up --build` ([`docs/docker.md`](docker.md)). Full operations: [`docs/runbook.md`](runbook.md). For hosted demos (HTTPS, access logs, reverse proxies), the reproducible wheel, the container check and the demo's limits, see [`docs/demo_release.md`](demo_release.md).

</details>

<details>
<summary>The code</summary>

| path | what is there |
|---|---|
| `main.py` | entry points: `panel`, `sample`, `init-db`, `db-maintenance`, `nightly`, `agent`, `mcp`, `mail`, `index`, `kart`, `verify-results`, `layer-attribution` |
| `kap_triage/database.py` | explicit `init-db`, fail-closed state and inode checks, WAL hard-link guard, `db-maintenance` |
| `kap_triage/collect/` | Matriks collection (`matriks.py`, `collector.py`), `pull_guard.py`, `nightly.py`, price and sector pulls, forward-test seal |
| `kap_triage/analysis/` | extraction (`llm.py` + `prompt_v3.txt`, frozen), code rules, defences, importance, morning list, desks |
| `kap_triage/assistant/` | search index, clustering and weekly themes, the LangGraph agent and its question parsing |
| `kap_triage/web/` | FastAPI app (`app.py`), page rendering, chat, guided form, watchlist, kap-kart, reliability, system, MCP |
| `kap_triage/review_state.py` | review decisions bound to one extraction, review history states |
| `kap_triage/demo/`, `deploy/demo/` | isolated read-only synthetic presentation demo (`kap_triage.demo.app:app`), versioned fixture `v1.json`, and demo wheel builder |
| `tests/` | pytest, made-up data only (CI: ruff, pytest, `verify-results` and the layer-attribution check) |
| `sample/` | made-up sample data for the panel (built on your computer by `main.py sample`), kap-kart examples |
| `docs/` | rules, results, architecture details, development log: [index](README.md) |
| `n8n/`, `mcp/smtp/`, `deploy/` | desk e-mail workflow, the pinned e-mail MCP server, the nightly launchd job |
| `data/` | local only, never committed |

New to the code? Read `collect/nightly.py` → `analysis/pipeline.py` → `analysis/llm.py` → `analysis/importance.py` → `analysis/morning.py` → `assistant/agent.py`: the path of one disclosure from collection to answer. The operational safety core is `database.py` and `collect/pull_guard.py`; what each failure means for the operator is in the [runbook's failure table](runbook.md#if-an-alert-says-partial-or-failed).

</details>

## Post-audit corrections (Dec 2026)
An audit after the release (3-6 Dec 2026) checked the README against the code and evidence and the operational paths against failure cases. What it found and what changed:
- **Claims stronger than their evidence** → the bars are described as pre-specified where only the working repository shows the order, the regex row became a comparison, the postprocessing is described as it behaves (it never changes an amount) ([`41becc7`](https://github.com/sfeyzayildiz/kap-triage/commit/41becc7)); the Set D review rate is split into one reading (20-22%) and two readings (22-26%) on the reliability page, and the 29 Nov demo record is scoped to its commit ([`b2de2bf`](https://github.com/sfeyzayildiz/kap-triage/commit/b2de2bf)).
- **Fail-open database paths** → a writer could silently create a new, empty database where the real one was missing (for example under a wrong data folder); now only `init-db` creates a usable one, a missing or unusable database stops the run before the pull is claimed, a write-ahead log is guarded, moves go through `db-maintenance`, and the CLI and the nightly job read the vendor URLs from one place ([`f1fe181`](https://github.com/sfeyzayildiz/kap-triage/commit/f1fe181)); the price pull stops cleanly on a database with no disclosures yet ([`752e196`](https://github.com/sfeyzayildiz/kap-triage/commit/752e196)).
- **A daily pull rule that was not atomic** → a corrupt marker re-enabled a second pull and two pullers could overlap; now one lock, an atomic durable marker and a fresh-install end-to-end test ([`5814319`](https://github.com/sfeyzayildiz/kap-triage/commit/5814319)).
- **A card cache that could go stale** → a corrected disclosure could keep its old card and old answers; cards and answers are now bound to a fingerprint of the source text and vendor record ([`6f06d30`](https://github.com/sfeyzayildiz/kap-triage/commit/6f06d30)).
- **Diagnostic finding H5 and a search claim** → the CLI now shows the date-broadening notice, and search answers no longer call the 20 questions the reranker was chosen on an independent test ([`6f06d30`](https://github.com/sfeyzayildiz/kap-triage/commit/6f06d30)).
- **A demo pin behind the source** → the demo wheel was rebuilt (byte-identical on macOS and Linux) and re-pinned, a test now fails when its inputs drift, and the hardened container was checked again ([`c5d74bc`](https://github.com/sfeyzayildiz/kap-triage/commit/c5d74bc)); after the documentation audit it was rebuilt once more to correct a reliability-page sentence that said only the nightly list reads twice (`/kart` does too).
- **A maintenance retry that skipped its own check** (found by an independent pre-release audit) → a second `db-maintenance on` reported success while an outside writer still held the database; now every call probes, an identified writer always refuses, and an inconclusive probe refuses unless explicitly overridden for a damaged database. The same audit's other findings are recorded with their status in [`known_issues.md`](known_issues.md#pre-release-audit-findings-6-dec-2026).

Threat model for the operational fixes: one user on one host; accidental concurrent runs and crashes are in scope, a same-UID adversary is not. Details: [`docs/known_issues.md`](known_issues.md#post-audit-operational-corrections-6-dec-2026); deployment steps: [`docs/runbook.md`](runbook.md#post-audit-deployment-checklist).
