# KAP Triage

**A local LLM system that reads Borsa İstanbul's public disclosures (KAP) for equity analysts. It extracts and checks contract figures, ranks what to read first, answers questions over past disclosures and sends unclear items to a person. Every measured part has a pass rule written before its run.**

[![tests](https://github.com/sfeyzayildiz/kap-triage/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/sfeyzayildiz/kap-triage/actions/workflows/tests.yml) ![status](https://img.shields.io/badge/status-research_prototype%2C_not_in_live_use-lightgrey)

![Walkthrough of the local analyst panel on isolated synthetic sample data: the overview, the flagged SGL1 case and its rejection, the review history, two chat answers, a kap-kart card, the /onay approval page, the measured results and the system page](docs/img/synthetic_demo.gif)

<sub>The local analyst panel (`python main.py panel --sample`, 6 Dec 2026) on isolated synthetic sample data: a morning overview, a planted-instruction case caught and rejected, two chat answers, a kap-kart card, an e-mail approval and the measured-results page. The morning lists use pre-written sample extractions; the chat and kap-kart steps ran the local `gemma4:e4b` live. All companies, amounts and prices are made up; no licensed data is shown. [Step-by-step caption](docs/engineering.md#two-ways-to-view-the-ui).</sub>

## The problem
A language model can read TL as USD, take a one-year estimate for the contract value, or obey a sentence planted in the disclosure, and the wrong number looks exactly like a right one. So the quality measure here is the **silent error**: a wrong amount or currency shown *without* a warning. The design rule is **the LLM reads, code decides, a person confirms**.

It covers one disclosure type, "Yeni İş İlişkisi" (new business: contracts, orders, tenders), from a nightly vendor pull to a reviewed answer. It does not predict prices or recommend trades.

## Results

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/readme_results_dark.svg">
  <img src="docs/img/readme_results_light.svg" alt="Silent amount or currency errors per 100 disclosures: strongest regex 25 on Set C; frozen LLM prompt 4 on unseen Set B (fail, bar at most 1); LLM with code checks 1 on unseen Set C (pass, 95% upper bound 4.7%, 11 sent to a person). Hidden-instruction attacks passed silently: 9 of 18 without defence, 0 of 18 with the layered defence (95% upper bound 15.3%), at 3 extra flags in 200 normal texts.">
</picture>

| Result | Pass rule written before the run | Cost |
|---|---|---|
| **1/100** silent errors on unseen disclosures (Set C; 95% upper bound 4.7%) | ≤ 1 silent, ≤ 15% flagged | 11/100 sent to a person; one reading |
| **9 → 0** of 18 hidden-instruction attacks pass silently (95% upper bound 15.3%) | ≤ 1 of 18; ≤ 6/200 new flags | 3/200 extra flags on normal texts |
| **22–26%** of 50 newer disclosures sent to a person (Set D, two readings) | the 15% budget | **above the bar**, reported as an open issue |

The first frozen prompt failed its bar on unseen texts (4/100 silent). Code checks built from those errors then passed on a fresh held-out set, under a [plan](docs/set_c_plan.md) committed before sampling, labeling and the model run. Several ideas were rejected by their own bars, including a text-pattern injection filter, BM25 search and LLM-written cited answers. Five published results are recounted from `evidence/` by `python main.py verify-results` in CI. Details: [research and results](docs/research.md#what-was-measured).

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/readme_architecture_dark.svg">
  <img src="docs/img/readme_architecture_light.svg" alt="Architecture: every night, Matriks API → collector (OK, PARTIAL, FAILED or SKIPPED, under a lock) → DuckDB → local LLM extraction read twice → code checks and injection defence → morning list. Any time: analyst question → LangGraph agent → code tools with RAG search over all past disclosures → answer with KAP links; flagged items go to the review panel; kap-kart builds a card from pasted text without licensed data. Integrations, local only: an MCP server with 5 read-only tools, n8n desk e-mails, and a desk e-mail that the SMTP MCP client sends only after approval at /onay.">
</picture>

- **Extract and check:** a local model (Ollama, `gemma4:e4b`) reads each text twice into a fixed schema; code rules and an injection check send unclear items to a person. A flagged item gets no score until someone confirms it.
- **Prioritise:** a morning list with reasons and KAP links, scored by code.
- **Search and answer:** Turkish questions over all past disclosures with `turkish-e5-large` embeddings and a `bge-reranker-v2-m3` reranker; a LangGraph agent proposes a route and code validates it.
- **Review and approve:** a FastAPI panel where each decision is bound to the exact extraction it judged; a desk e-mail is sent only after approval.
- **Connect:** an MCP server with 5 read-only tools; weekday desk e-mails through n8n (built and measured, not active for live use).

Each stage with its evidence: [system guide](docs/system_guide.md).

## Engineering
- **675 tests** on made-up data, including real-process concurrency and crash tests and an end-to-end nightly run from a fresh database. CI runs ruff, pytest, `verify-results` and a layer-attribution check on every pull request.
- **Fail-closed data runs:** one vendor pull per day under a lock; each run ends `OK`, `PARTIAL`, `FAILED` or `SKIPPED`, and a missing or uninitialised database stops the run.
- **Isolated synthetic demo:** read-only, with no database, network or model, installed offline as a non-root user. The container was checked on 6 Dec 2026 (4/4 incomplete or invalid start configurations refused, 47/47 HTTP checks; details in [`docs/demo_release.md`](docs/demo_release.md)).

More: [engineering notes](docs/engineering.md).

## Status
Research prototype, not in live use. Version 1 ran nightly on real data; as of 30 Nov 2026 the nightly job is not running, and version 2 has not run on live data. Data permission from Matriks runs to the end of December 2026; after that the nightly pipeline stops, while kap-kart, the sample data and the code stay.

## Try it
Python 3.12, and Node.js 22 for the tests. No licensed data or model download is needed:

```sh
git clone https://github.com/sfeyzayildiz/kap-triage.git && cd kap-triage
python3 -m venv .venv && source .venv/bin/activate
pip install -e '.[dev]'
python main.py verify-results      # recount five published results: five MATCH lines
python -m pytest -q && ruff check .  # 675 tests on made-up data
python main.py panel --sample      # analyst panel on made-up data: http://127.0.0.1:8765/genel
```

The read-only synthetic demo needs only `fastapi` and `uvicorn`:

```sh
python -m uvicorn kap_triage.demo.app:app --host 127.0.0.1 --port 8765 --no-access-log
```

The chat, the company brief and kap-kart need [Ollama](https://ollama.com) with `gemma4:e4b` (about 9.5 GB). More: [run it yourself](docs/engineering.md#run-it-yourself) · [10-minute tour](sample/README.md#a-10-minute-tour).

## Limits
- **Small evaluation sets, wide bounds:** 100 / 48 / 20 / 18 items, one labeler, and companies repeat across sets.
- **High review rate:** about 1 in 4 to 1 in 5 newer disclosures goes to a person, above the 15% budget set for Set C.
- **No currency-consistency check yet**, for example a TRY reading of a sentence that names USD when there is no vendor record.
- **Open question-understanding issues:** a lower-case ticker lost the company in 17 of 40 questions, and no answer to an unsupported period said so (0 of 40).
- **One disclosure type:** two more were piloted and did not pass their bars.

Before live use, the currency check and the binding of saved readings and decisions to their source text must be added, and the [deployment checklist](docs/runbook.md#post-audit-deployment-checklist) must pass. All limits: [known issues](docs/known_issues.md) · [system card](docs/system_card.md).

## Authorship
**Feyza Yıldız** ([LinkedIn](https://www.linkedin.com/in/feyza-yildiz/)), BTK Akademi AI workshop, Entertech İstanbul Teknokent, Oct–Nov 2026; selected as one of five final projects awarded internship support (18 Dec 2026). I chose the problem, obtained the data permission, labeled all gold data, wrote the evaluation questions and sealed attacks, approved every pass rule before its run, ran every measurement and decided what was adopted. Most code was written with an AI coding assistant (Claude Code) under my direction, as pull requests with tests. [How this was built](docs/research.md#how-this-was-built).

## Data and license
Disclosure texts and records come from Matriks and are used with permission; licensed files stay under `data/`, which is never committed. Screenshots, the demo and the tests use made-up data; a few tests contain short fragments of public KAP disclosure texts. Models run locally, so no code path sends licensed data to a third-party AI service. Code is MIT ([LICENSE](LICENSE)); the license covers the code, not the data.

**Full overview** (panel pages, engineering safeguards, end-to-end diagnostic, documentation map): [docs/overview.md](docs/overview.md)
