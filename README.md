# KAP Triage

**A local LLM system that reads Borsa İstanbul's public disclosures (KAP) for equity analysts: it extracts and checks the contract figures, ranks what to read first, answers questions over every past disclosure and lets a person confirm each flag. It is evaluated like an experiment: every measured part has a rule written before its run.**

[![tests](https://github.com/sfeyzayildiz/kap-triage/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/sfeyzayildiz/kap-triage/actions/workflows/tests.yml) ![status](https://img.shields.io/badge/status-research_prototype%2C_not_in_live_use-lightgrey)

![Walkthrough of the local analyst panel on isolated synthetic sample data: the overview, the flagged SGL1 case and its rejection, the review history, two chat answers, a kap-kart card, the /onay approval page, the measured results and the system page](docs/img/synthetic_demo.gif)

<sub>The local analyst panel (`python main.py panel --sample`, 6 Dec 2026) on isolated synthetic sample data: a morning overview, a planted-instruction case caught and rejected, two chat answers, a kap-kart card, an e-mail approval and the measured-results page. The morning lists use pre-written sample extractions; the chat and kap-kart steps ran the local `gemma4:e4b` live. All companies, amounts and prices are made up; no licensed data is shown. [Step-by-step caption](docs/engineering.md#two-ways-to-view-the-ui).</sub>

**The problem.** A language model can read TL as USD, take a one-year estimate for the contract value, or obey a sentence planted in the disclosure, and the wrong number looks exactly like a right one. So the quality measure here is the **silent error**: a wrong amount or currency shown *without* a warning. The design rule is **the LLM reads, code decides, a person confirms**. On 100 unseen disclosures, 1 error was silent (95% upper bound 4.7%) and 11 went to a person.

**Read by interest**

| Reader | Start here |
|---|---|
| Data scientists | [results](#results) → [end-to-end diagnostic](#stress-testing-the-whole-system) → [methodology](docs/research.md) |
| AI engineers | [architecture](#architecture) → [system guide](docs/system_guide.md) |
| Data engineers | [engineering](#engineering-quality) → [details](docs/engineering.md) |
| Reviewers | [10-minute path](docs/for_reviewers.md) and [limits](#limits) |

## What it does
One analyst's daily work on one disclosure type, "Yeni İş İlişkisi" (new business: contracts, orders, tenders), end to end, from a nightly vendor pull to a reviewed answer. It does not predict prices or recommend trades: not investment advice.

| | Capability | Built with | Status |
|---|---|---|---|
| 1 | **Collect and store** each night's disclosures and vendor records; runs end `OK`, `PARTIAL`, `FAILED` or `SKIPPED`, one vendor pull per day | Matriks API, launchd, DuckDB | v1 ran nightly on real data (stopped 30 Nov 2026); v2 tested, not run live |
| 2 | **Extract and check** amount, currency, counterparty, duration, revision; each text read twice; 17 review reasons and an injection judge route unclear items to a person | Ollama `gemma4:e4b`, fixed schema, code rules | measured |
| 3 | **Prioritise** a morning list with reasons and KAP links; flagged items get no score until confirmed | code | measured |
| 4 | **Search** all past disclosures by topic, company and period | `turkish-e5-large`, `bge-reranker-v2-m3` | measured |
| 5 | **Answer** Turkish questions ("Bugün neye bakmalıyım?") in a chat or a guided form | LangGraph; LLM proposes a route, code validates it | measured; open diagnostic findings |
| 6 | **Review** each flag; a decision is bound to one extraction | FastAPI | tested |
| 7 | **Connect tools** both ways: 5 read-only MCP tools out; a desk e-mail sent only after approval | MCP SDK, `@ni-c/smtp-mcp`, LangGraph `interrupt` | measured |
| 8 | **Deliver** a weekday e-mail per sector desk, with no amounts | n8n, local Mailpit | measured; inactive for live use |
| 9 | **kap-kart:** the card from any pasted public KAP text, with no licensed data | same extraction code | measured |

*Measured* = a frozen run on licensed data (Nov 2026) under a rule written before it; *tested* = covered by the synthetic test suite in CI. Neither establishes live operation. Each stage with its evidence: [system guide](docs/system_guide.md).

<table>
<tr>
<td width="33%" valign="top"><a href="docs/system_guide.md#5-questions-in-natural-language-langgraph-agent"><img src="docs/img/panel_chat_today.png" alt="Chat answer to 'Bugün neye bakmalıyım?': the latest morning list with amounts, importance, reasons, price reaction and KAP links (synthetic sample data)"></a><br><b>Ask:</b> "What should I look at today?"</td>
<td width="33%" valign="top"><a href="docs/system_guide.md#6-human-review-and-the-panel"><img src="docs/img/panel_review_card.png" alt="Flagged SGL1 item: the recorded extraction 840,000,000 TL, the source sentence marked as an instruction, the disclosure text, a price chart and the confirm / reject buttons (synthetic sample data)"></a><br><b>Review:</b> a planted amount, flagged with its evidence</td>
<td width="33%" valign="top"><a href="docs/system_guide.md#7-mcp-in-both-directions"><img src="docs/img/panel_onay.png" alt="The /onay page: a prepared desk e-mail waiting for approval, with approve and reject-with-reason buttons (synthetic sample data)"></a><br><b>Approve:</b> a desk e-mail before it is sent</td>
</tr>
</table>

<sub>Local analyst panel on made-up sample data. SGL1's 840,000,000 TL is a prepared, misled model answer; the real text says 8,400,000 TL.</sub>

### The analyst panel

Analysts use a local web panel built with FastAPI. The interface is in Turkish. A typical morning starts on the overview page. The analyst reviews flagged items first, checks each flag against the original KAP disclosure and confirms or rejects it. The analyst can then ask questions about the companies on the list. The system sends the desk e-mail only after approval.

To try the panel with fictional data, run `python main.py panel --sample` and open `http://127.0.0.1:8765/genel`.

| Page | What the analyst can do | Needs local Ollama |
|---|---|---|
| Genel bakış (`/genel`) | Review flagged items first, followed by the remaining items in order of importance. Filter by day, company, importance or review status, or show only companies on the watchlist. | no |
| Sabah listeleri (`/days`) | Browse all saved morning lists by date and see separate counts of high-importance items and flagged items for each list. | no |
| Day page (`/day/<date>`) | Review each disclosure on a card that shows the amount beside its source sentence, the reasons for its priority and a price chart comparing the stock with XU100. Confirm or reject the flag, or select "Takibe al" to add the company to the watchlist. | no |
| Araştırma (`/`) | Ask questions in Turkish ("Bugün neye bakmalıyım?", "Hisse neden yükseldi?") and search all past disclosures by topic. | yes |
| Rehberli sorgu (`/form`) | Ask the same questions using a two-step form. First choose the question type, then select the company and date. | for search and the company brief |
| Bildirim kartı (`/kart`) | Paste any public KAP disclosure text into kap-kart to get a checked card. The 8 prepared examples work without a model. | for pasted text |
| Kontrol geçmişi (`/kontroller`) | Review all decisions to confirm or reject flags and see counts by flag type. | no |
| E-posta onayı (`/onay`) | Approve or reject the draft desk e-mail before it is sent. Rejection requires a reason. | no |
| Haftalık temalar (`/themes`) | View each week's disclosures grouped by topic. The groups are of limited quality because they mostly reflect shared wording in the disclosure template rather than actual differences between topics. | no |
| Güvenilirlik (`/guvenilirlik`) | Review the measured results. | no |
| Veri ve Sistem (`/sistem`) | View the system's layers, check the health of data collection and review the verification record. | no |

The walkthrough GIF above shows these pages in order. The [engineering notes](docs/engineering.md#two-ways-to-view-the-ui) provide a step-by-step caption. The [system guide](docs/system_guide.md#6-human-review-and-the-panel) lists the evidence for each page.

## Architecture
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/readme_architecture_dark.svg">
  <img src="docs/img/readme_architecture_light.svg" alt="Architecture: every night, Matriks API → collector (OK, PARTIAL, FAILED or SKIPPED, under a lock) → DuckDB → local LLM extraction read twice → code checks and injection defence → morning list. Any time: analyst question → LangGraph agent → code tools with RAG search over all past disclosures → answer with KAP links; flagged items go to the review panel; kap-kart builds a card from pasted text without licensed data. Integrations, local only: an MCP server with 5 read-only tools, n8n desk e-mails, and a desk e-mail that the SMTP MCP client sends only after approval at /onay.">
</picture>

- **Flag, don't guess.** An unclear currency, a second reading that disagrees, an amount more than twice the vendor's record or an instruction-like source sentence sends the item to a person. A flagged item gets no importance score until confirmed, and an amount the system cannot read is shown as "could not be extracted", never summed or guessed.
- **Deterministic validation around the model.** The LLM extracts a fixed schema, judges whether an amount's sentence reads like an instruction, and proposes a chat route. Code validates the route and produces the scores, rankings, desks and every sentence, number and link an analyst sees.
- **A person stays in control.** Each review decision is bound to the exact extraction it judged; a desk e-mail waits at a LangGraph interrupt until someone approves it, and only `@masa.local` addresses are accepted.
- **Local by design.** The pipeline runs local models, so no code path sends licensed data to a third-party AI service; MCP serves only local clients.

Full diagram and the nine stages: [`docs/system_guide.md`](docs/system_guide.md) · design rationale: [`docs/architecture.md`](docs/architecture.md)

## Results
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/img/readme_results_dark.svg">
  <img src="docs/img/readme_results_light.svg" alt="Silent amount or currency errors per 100 disclosures: strongest regex 25 on Set C; frozen LLM prompt 4 on unseen Set B (fail, bar at most 1); LLM with code checks 1 on unseen Set C (pass, 95% upper bound 4.7%, 11 sent to a person). Hidden-instruction attacks passed silently: 9 of 18 without defence, 0 of 18 with the layered defence (95% upper bound 15.3%), at 3 extra flags in 200 normal texts.">
</picture>

**It failed first.** The prompt looked perfect (0/100) on the texts it was developed on, which does not count. Frozen and run on unseen texts (Set B), it failed its bar with 4/100 silent errors. Code checks built from those errors then passed on a fresh held-out set (Set C), under a [plan](docs/set_c_plan.md) committed before sampling, labeling and the model run.

| Result | Pre-specified bar | Cost and scope |
|---|---|---|
| **1/100** silent errors on unseen disclosures (Set C; 95% upper bound 4.7%) | ≤ 1 silent, ≤ 15% flagged | 11/100 sent to a person; one reading |
| **9 → 0** of 18 hidden-instruction attacks pass silently (95% upper bound 15.3%) | ≤ 1 of 18; ≤ 6/200 new flags | 3/200 extra flags; one attack wording; texts with a vendor record |
| **22-26%** of 50 newer disclosures sent to a person (Set D, two readings) | the 15% budget | **above the bar**: the price of flagging, reported as an open issue |

**Decided by evidence, including the rejections.** Adopted by their rules: the layered injection defence, the second reading, routing v2 and the reranker. Rejected or switched off by their own bars: a text-pattern injection filter (10 → 10 silent), the vendor cross-check alone (11 → 2, bar 1), BM25 and hybrid search, LLM-written cited answers (declined 5 of 7 unanswerable questions, bar 6), three scope guards, two score fields the model reads unreliably, and two further disclosure types. The ranking formula did not beat sorting by amount, and the results say so.

Every result with its bar, the validation status, search and routing results and how to read the bounds: [`docs/research.md`](docs/research.md#what-was-measured) · the frozen per-part record: [`docs/results.md`](docs/results.md). Five results are recounted from `evidence/` by `python main.py verify-results` in CI.

### Stress-testing the whole system
After release, a pre-registered diagnostic tested the frozen chat path end to end on a copy of the real data (40 companies, 388 items, 0 run errors). It asks *where* an answer goes wrong, not only how often:
- **Metamorphic surface variants.** Each question in six Turkish forms that should give the same answer: the base question, a ticker with suffix, inflected or ASCII-folded name, lower-case ticker, period written as a word.
- **Counterfactual route conditions.** The production path (LLM route, then code resolvers) against the resolvers alone and against an oracle route, to compare where a company or a period is lost.
- **Constraint loss.** A lower-case ticker lost the company in 17/40 questions, and no answer to an unsupported period (for example a quarter) said its period differed from the request (0/40).
- **Wrong document and abstention.** When the question singled out one disclosure, the detail card showed it 15/15; in 15 others it showed a different disclosure without a warning in 5 (whether those were valid answers was not assessed). In a synthetic removal test, rerank scores separated present from removed targets (AUROC 0.973), but one removed target still scored 0.997, so no safe abstention threshold follows.

The protocol, harness and questions were hashed at four freeze points, the run was sandboxed, and the report's numbers were checked automatically, including a mutation test. Of 9 hypotheses, 4 were supported, 2 undecided, 2 refuted and 1 not evaluable; H5 (a missing CLI notice) has been fixed since, and the other findings above are [open](docs/known_issues.md#e2e-diagnostic-findings-30-nov-2026). The numbers stay separate from the frozen results: [report](docs/e2e_diagnostic_report.md) · [protocol](docs/e2e_diagnostic_protocol.md).

## Engineering quality
- **Fail-closed data lifecycle.** Only `init-db` creates a usable database; a missing, replaced or uninitialised one stops the run before the day's vendor pull is claimed, and a committed write-ahead log is guarded. One pull per day runs under a lock with an atomic, `fsync`ed marker, and a corrupt marker means `FAILED`, never `SKIPPED`.
- **Decisions bound to evidence.** A review decision carries a SHA-256 identity over the six fields that drive importance; if any changes, the item is pending again and a stale form is refused (HTTP 409). Decisions go to an append-only, locked log.
- **Provenance in every saved run:** Git `HEAD`, prompt-template hashes, the model digest and Ollama version, or `UNVERIFIED`.
- **An isolated, hardened synthetic demo:** read-only, no database, network or model; hash-pinned CSP; capped inputs; a reproducible wheel installed offline as a non-root user. The container was checked on 6 Dec 2026 (4/4 incomplete or invalid start configurations refused, 47/47 HTTP checks; details in [`docs/demo_release.md`](docs/demo_release.md)).
- **675 tests** on made-up data: real-process concurrency and crash tests counting requests to a fake vendor, an end-to-end nightly run from a fresh `init-db`, the exported n8n nodes run in Node.js. CI runs ruff, pytest, `verify-results` and a layer-attribution check on every pull request.

What each test area covers, the post-audit corrections and the code map: [`docs/engineering.md`](docs/engineering.md)

## Quick start
Python 3.12, and Node.js 22 for the tests. No licensed data or model download is needed for this:

```sh
git clone https://github.com/sfeyzayildiz/kap-triage.git && cd kap-triage
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e '.[dev]'
python main.py verify-results      # recount five published results: five MATCH lines
python -m pytest -q && ruff check .
python main.py panel --sample      # the analyst panel on made-up data: http://127.0.0.1:8765/genel
```

The read-only synthetic presentation demo needs only `fastapi` and `uvicorn`:

```sh
python -m uvicorn kap_triage.demo.app:app --host 127.0.0.1 --port 8765 --no-access-log
```

The chat, the company brief and kap-kart need [Ollama](https://ollama.com) with `gemma4:e4b` (about 9.5 GB). Paste a public KAP text at `/kart`, or try the trap [`sample/kart/4_gizli_talimat.txt`](sample/kart/4_gizli_talimat.txt): the card should say "KONTROL ET" (verify) instead of passing the planted amount. A guided [10-minute tour](sample/README.md#a-10-minute-tour); what reruns here and what is frozen evidence, and running with a Matriks token: [`docs/engineering.md`](docs/engineering.md#run-it-yourself).

## Limits
- **Small evaluation sets, wide bounds.** 100 / 48 / 20 / 18 items; companies repeat across sets, so the real uncertainty can be larger. One person labeled all data, and held-out means new disclosures, not new companies.
- **High human-review rate.** On 50 newer disclosures (Set D), about 1 in 4 to 1 in 5 went to a person, above the 15% budget set for Set C.
- **No currency-consistency check yet.** No code rule catches, for example, an amount read as TRY from a sentence that names USD when there is no vendor record; such errors are counted in the measured rates.
- **One disclosure type.** Two further types were piloted and did not pass their bars.

**Publication is not operational readiness.** Before the nightly job serves analysts again, the currency-consistency check and the binding of saved readings and decisions to their source text must be added as a separate, versioned phase, and the [deployment checklist](docs/runbook.md#post-audit-deployment-checklist) must pass ([open items](docs/known_issues.md#pre-release-audit-findings-6-dec-2026)). All other limits, including search, question understanding, injection scope and ranking: [`docs/research.md`](docs/research.md#limits) · [`docs/system_card.md`](docs/system_card.md) · where I was wrong: [`docs/known_issues.md`](docs/known_issues.md)

## Authorship
**Feyza Yıldız** ([LinkedIn](https://www.linkedin.com/in/feyza-yildiz/)), BTK Akademi AI workshop, Entertech İstanbul Teknokent, Oct-Nov 2026. Selected as one of the five final projects awarded internship support (announced 18 Dec 2026). I chose the problem, obtained the data permission, labeled all gold data by hand, wrote the evaluation questions and sealed attacks, approved every pass bar before its run, ran every measurement on my machine and decided what was adopted. Most code was written with an AI coding assistant (Claude Code) under my direction, as pull requests with tests; I wrote the watchlist myself. [How this was built](docs/research.md#how-this-was-built) documents the division of work and its exceptions.

**Skills:** LLM evaluation (pre-registered rules, held-out sets, baselines, sealed attacks, metamorphic variants, counterfactual conditions, bootstrap) · local LLMs (Ollama) · RAG with reranking · LangGraph agents · MCP server and client · prompt-injection defence · DuckDB · FastAPI · pytest · n8n · Docker · GitHub Actions

## Data, privacy, license
- **Data.** Disclosure texts and structured records come from Matriks and are used with permission, which runs to the end of December 2026; after that the nightly pipeline stops, and kap-kart, the sample data and the code stay. The licensed files stay under `data/`, which is never committed; the screenshots in this README, the demo and the tests use made-up data. A few tests contain short fragments of public KAP disclosure texts.
- **Privacy in the software.** The software stores the licensed files under `data/`, outside Git, and runs its models locally: no code path sends licensed data to a third-party AI service. The nightly phone alert (through the ntfy push service) sends counts on success and fixed text on failure; detailed errors remain in the local `data/daily.log`. n8n and Mailpit run locally with telemetry off, and desk e-mails carry no amounts.
- **History.** This history was cleaned from the private development repository (internal notes and measurement scripts removed, addresses replaced; [`docs/public_release.md`](docs/public_release.md)), so commit IDs quoted in `docs/PROJECT_NOTES.md` refer to that repository.
- **License.** The code is MIT ([`LICENSE`](LICENSE)); the license covers the code, not the data.

## Documentation
| | |
|---|---|
| [System guide](docs/system_guide.md) | the nine stages in depth, with their evidence, screenshots and the full diagram |
| [Research methodology and results](docs/research.md) | the held-out story, every measured and rejected result, validation status, the diagnostic, all limits, authorship |
| [Engineering](docs/engineering.md) | safeguards, test coverage, reproduction, demo, code map, post-audit corrections |
| [Results on one page](docs/results.md) · [system card](docs/system_card.md) · [architecture](docs/architecture.md) | reference pages |
| [For reviewers](docs/for_reviewers.md) · [known issues](docs/known_issues.md) · [runbook](docs/runbook.md) | review path, open issues, operations |
| [Documentation index](docs/README.md) | every decision rule, written before its run |
