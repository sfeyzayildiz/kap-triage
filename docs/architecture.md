# Architecture

Morning triage for KAP "Yeni İş İlişkisi" disclosures. Everything runs on one Mac: models are local (Ollama, sentence-transformers), and no code path sends licensed data off the machine (development-process exceptions: [known_issues C3](known_issues.md)). The nightly phone alert (ntfy) sends counts on success and fixed text on failure. Detailed errors remain in the local `data/daily.log`.

The code is the `kap_triage/` package (`collect`, `analysis`, `assistant`, `web`) with one entry point, `main.py`; version 1 kept the same code in `scripts/` ([`v1_to_v2_map.md`](v1_to_v2_map.md)).

Design principle: **the LLM extracts facts, code applies business rules.** Code flags contradictions (`needs_review`) and never fixes them. The LLM's outputs are the extracted fields, the source judge's "fact or instruction" verdict and the chat's tool choice; every sentence, score and KAP link shown to the analyst is written by code, and an extracted amount is shown next to the sentence it came from (or with a note when that sentence cannot be found).

## What the system does
For each day's disclosures:
1. **Extraction (local LLM).** Amount, currency, counterparty, duration, revision and related-party flags.
2. **Code checks.** Rules flag contradictions (`needs_review`) instead of silently fixing them: unclear currency, projected amounts, cumulative totals.
3. **Injection defence.** Disclosure text is external input. The extracted amount is cross-checked against Matriks' own record, and a one-sentence judge checks that the amount comes from a statement of fact, not from an instruction hidden in the text.
4. **Importance score (code).** Size against the company's own earlier deals and its annual revenue, plus foreign currency and contract length (points for foreign counterparty and related party were measured and switched off: the model misses those facts too often). The morning list is ordered by ordering v2 (long contract first, then amount). Every point comes with its reason.
5. **Price reaction.** Return against XU100 on the first trading day the market could react.
6. **History.** The company's last 12 months, and its most similar earlier disclosures found by embedding search.
7. **Morning list.** A ranked Turkish report with a KAP link on every item. Flagged items show what to check. Nightly runs it only after collector `OK`. See the [collection states and recovery](runbook.md#nightly-automatic).
8. **Desk panel.** A local web page that starts on an overview (`/genel`: last list in numbers, a 30-day chart, look-first items, review decisions, measured results), with a chat box for the agent, the list per sector desk (Matriks sector label), a watchlist (follow companies, filter the list to them), a confirm / reject step for flagged items (decisions are logged and counted per flag type on the review history page, `/kontroller`), a weekly themes page built from embedding clusters, a price chart (stock vs XU100 around the disclosure) on every card, a reliability page with the measured results as charts, and a card page (`/kart`) for any pasted KAP text. Built with FastAPI; light / dark theme switch; no JavaScript.
9. **Desk e-mails (n8n, Phase 8F.1 synthetic draft).** When Docker is running and activated, a self-hosted n8n workflow scheduled at 07:30 on weekdays requests each explicit date's desk payload (`no amounts`), built from the saved nightly list before any analyst review (section 6). Code decides the desk, the order and the text; n8n only delivers to a local mail server (Mailpit), so nothing leaves the machine (in a firm only the SMTP setting changes). The exported workflow stays inactive for live use until collection verification (8F.2) and duplicate protection (8F.3) are added (`docs/n8n_guide.md`).

An agent built with LangGraph answers questions such as "What should I look at today?", "What deals did ASELS announce this year?", "Why did KONTR fall on 28 October?", "Disclosures about projects in Iraq", "ASELS geçen ay ne aldı?" (relative periods: this / last week, month, quarter, year, "son 3 ay", read by code) and "ASELS'e bak" (a multi-step company brief: latest disclosure with its card and importance level, price reaction, 12-month history, similar earlier disclosures). In the chat, the LLM reads the question and proposes a route (tool, written ticker, date, search words) that code validates; the answer's text, numbers and links are written by code from the database (a card's fields come from the same extraction as the morning list). A guided form (`/form`) offers the same tools without free text: the analyst picks the question type, then the company and the day, so nothing can be misunderstood; free questions stay in the chat.

## 1. Daily flow: from Matriks to the morning list

```mermaid
flowchart TD
    classDef store fill:#1f6feb,stroke:#1f6feb,color:#ffffff
    classDef llm fill:#8250df,stroke:#8250df,color:#ffffff
    classDef code fill:#2d333b,stroke:#768390,color:#ffffff
    classDef out fill:#1a7f37,stroke:#1a7f37,color:#ffffff

    SRC["Matriks (licensed)<br/>new-business-api, news, daily bars, sector metadata"]:::code
    COL["collect/nightly.py + collector.py<br/>+ database.py + pull_guard.py<br/>launchd 23:43 (v1; not running as of 30 Nov), 1 pull/day<br/>ntfy: counts OK / fixed failure text"]:::code
    DB[("DuckDB (init-db)<br/>disclosures, new_business,<br/>daily_bars, symbol_sectors")]:::store

    LLM["1 Extraction (LLM)<br/>gemma4:e4b, prompt v3"]:::llm
    CHK["2 Code checks, flag only<br/>needs_review: currency, projection, cumulative<br/>+ second reading: disagreement flag<br/>+ injection defence: Matriks 2x band, source-sentence judge (LLM)"]:::code
    IMP["3 Importance score (code)<br/>size vs history / revenue, FX, long contract<br/>order: long contract, then amount"]:::code
    PM["4 Price reaction (code)<br/>abnormal return vs XU100"]:::code
    IDX["5 Similar earlier disclosures<br/>turkish-e5-large index"]:::code

    MORN["Morning list<br/>ranked, KONTROL ET for flagged, KAP link per item"]:::out
    API["/api/v1/desks/&lt;day&gt; (code)<br/>desk = Matriks sector, order, e-mail text<br/>no amounts"]:::code
    N8N["n8n (self-hosted)<br/>weekdays 07:30 (inactive for live use):<br/>GET, split per desk, send"]:::code
    MAIL["Desk inboxes<br/>Mailpit, local SMTP<br/>(in a firm: corporate e-mail / Teams)"]:::out

    SRC --> COL --> DB
    DB --> LLM --> CHK --> IMP --> MORN
    DB --> PM --> MORN
    DB --> IDX --> MORN
    MORN --> API --> N8N --> MAIL
```

Purple = LLM, blue = data, grey = code, green = output. n8n carries the code's decision; it chooses no desk, order or text (`docs/n8n_routing_rule.md`).

**Database lifecycle and pull guard (Phases 3A–3B).** `data/kap.duckdb` is created only explicitly via `python main.py init-db` with all four operational tables (`new_business`, `disclosures`, `daily_bars`, `symbol_sectors` in `collect/schema.sql`), never deliberately by a writer: a writer that finds no file stops, and a blank file DuckDB can create if the database vanishes during the open is detected (`replaced`, or `uninitialized` where the filesystem reuses the inode number), never used and never deleted. Writers (`kap_triage/database.py`) verify canonical path and open-descriptor inode identity before claiming, protect any committed WAL with a `*.wal.guard-*` hard link, and coordinate database moves or restores under `python main.py db-maintenance on|off|status`. Every vendor pull (`collector`, `prices --pull`, `sectors --pull`) holds an exclusive non-blocking `fcntl.flock` on `data/pull.lock` until process exit and atomically persists `data/last_pull.txt` (`fsync` + `os.replace` + dir `fsync`, followed by `fsync`ed `pull_log.txt`) before the first request; a corrupt marker fails closed (`MarkerCorrupt`, nightly `FAILED`, never `SKIPPED`), and nightly reads the collector's exit code: `OK` (0), `FAILED` (1), `PARTIAL` (3), `PRE_PULL_LOCK` (4, DuckDB lock contention before the claim, retried) and `PULL_BUSY` (5, another pull holds the lock, reported as `FAILED` without retry). The version 1 nightly job is not running as of 30 Nov 2026, and the live behaviour of version 2 is unverified.

### Model provenance in saved runs

New standalone pipeline and nightly morning JSONL rows include the full Git `HEAD` commit and separate traces for extraction, second extraction when used, and the source judge. Each recorded call includes the requested model, options and output schema. The `think` key appears only when supplied. SHA-256 covers the fixed prompt templates, including the correction template on retries. Disclosure text, inference messages and model responses are excluded from the trace.

For the configured Ollama client, the trace can include a full SHA-256 model digest observed on the running server after the first matching response for that model in the batch, along with the Ollama version and observation time. This batch observation cannot establish whether the model changed between calls. Cache hits record an unverified origin, and explicitly marked mock clients carry their own source label. Unavailable metadata is `UNVERIFIED`. Metadata lookup failures leave inference usable.

The Git commit identifies `HEAD`. It omits uncommitted source changes in a dirty worktree. A container without Git metadata records an unverified commit. The mock regressions cover these metadata paths. Live deployment and historical model identities remain unverified.

## 2. Agent: answering an analyst's question (`assistant/agent.py`, LangGraph)

```mermaid
flowchart LR
    classDef llm fill:#8250df,stroke:#8250df,color:#ffffff
    classDef code fill:#2d333b,stroke:#768390,color:#ffffff
    classDef out fill:#1a7f37,stroke:#1a7f37,color:#ffffff

    Q(["Analyst question"]):::out
    ROUTE["Route (LLM)<br/>intent, symbol, date, topic"]:::llm
    VAL["Validate (code)<br/>name table → ticker, written date,<br/>ticker exists, date in range"]:::code
    SW["Switches (code)<br/>detail words → card<br/>'X'e bak' → brief<br/>'geçen ay', 'son 3 ay' → period"]:::code
    T1["morning<br/>day's ranked list<br/>(period: list by date)"]:::code
    T2["company<br/>last 12 months or the period"]:::code
    T3["why_moved<br/>abnormal move + disclosures"]:::code
    T4["search<br/>embedding top 20, cross-encoder rerank, top 5"]:::code
    T5["detail card<br/>top hit → extraction + checks"]:::code
    B["brief: latest → history →<br/>reaction → similar → compose"]:::code
    A(["Answer: numbers and KAP links from code"]):::out

    Q --> ROUTE --> VAL --> SW
    SW --> T1 --> A
    SW --> T2 --> A
    SW --> T3 --> A
    SW --> T4 --> A
    SW --> T5 --> A
    SW --> B --> A
```

The router LLM reads only the question (and today's date) and returns a raw route: the tool, a ticker if the question writes one, a date and search words. Code validates it, resolves company names and relative periods, and runs the tool; the LLM never writes a number or a link. The guided form (`/form`) enters the same graph with the intent already chosen by the analyst, so the route step is skipped (no LLM, no switches). The detail card (`agent.extract_card`) runs single-reading production extraction and caches it in-process under a SHA-256 fingerprint of the disclosure text and Matriks record (`kap_triage/assistant/agent.py`), whereas standalone `/kart` runs two readings. Three scope checks were measured and not adopted (their code is not in version 2): a word list before the router (7/10 blocked, bar 9), an `out_of_scope` intent for the router (10/10 blocked, but 29/185 normal questions blocked, bar 3) and a separate yes/no judge only where a card or list would be shown (28/185 normal questions blocked, bar 3). Relative periods are read by code from a fixed phrase table, not by the router (10/10 exact).

The same tools are also an MCP server: section 4.

## 3. Search (RAG)
- **Documents:** one per disclosure (a `SYMBOL | date | kind | headline` header and the normalized text, `assistant/search.py`). Texts are short (median 52 words), so there is no chunking; course-style chunks (420/80) were tested and did worse (`docs/chunking_rule.md`).
- **Retrieval:** `turkish-e5-large` vectors in a small numpy index (`assistant/search.py`; enough for about 1,300 documents, so no vector database), updated by the nightly morning stage (only new or changed texts are embedded; after a night without a list or a restore it lags until the next good night or `main.py index --build`). Top 20, then the cross-encoder `bge-reranker-v2-m3` keeps the top 5, each with its KAP link.
- **Measured:** the model was chosen from three by a pre-written rule (`docs/rag_model_choice.md`); on unseen questions recall@5 is 0.875; with the reranker the right disclosure is in the top 5 for 20/20 questions (`docs/rerank_rule.md`; Set D, the question set the rerank was chosen on, so not an independent held-out estimate). BM25 and hybrid search were rejected (`docs/bm25_hybrid_rule.md`).
- **Used by:** the agent's search tool, "similar earlier disclosures" on each card, and the weekly themes (`assistant/clusters.py`).

## 4. MCP: both directions
```mermaid
flowchart LR
    classDef llm fill:#8250df,stroke:#8250df,color:#ffffff
    classDef code fill:#2d333b,stroke:#768390,color:#ffffff
    classDef out fill:#1a7f37,stroke:#1a7f37,color:#ffffff

    subgraph OUT["Our MCP server: the agent's tools, out"]
        C["Local clients<br/>MCP Inspector, test clients"]:::out -- stdio --> S["web/mcp_server.py<br/>5 read-only tools"]:::code
        S --> G["Same LangGraph tools<br/>(intent preset, no router)"]:::code
    end
    subgraph IN["A third-party MCP server: desk e-mail, in"]
        M["CLI queues prepared desk e-mail"]:::code --> H{"Panel /onay<br/>approval?"}:::out
        H -- yes --> SM["@ni-c/smtp-mcp 0.2.0<br/>pinned, stdio, only @masa.local"]:::code --> MP["Mailpit (local inbox)"]:::out
        H -- no --> X["nothing is sent"]:::out
    end
```
- **Our server** (`kap_triage/web/mcp_server.py`, official Python SDK, `python main.py mcp`): `morning_list`, `company_history`, `search_disclosures`, `why_moved`, `company_brief`. Each tool enters the graph like the guided form, so the output is the measured tool's own text: identical 10/10, overhead 0.011 s (`docs/mcp_v2_rule.md`). The MCP tools do not apply analyst decisions (section 6): `morning_list` returns the saved nightly list as it was built, or, when that list is missing or incomplete, a one-reading list made for that answer only. A free tool-calling agent picked the right tool 12/16, our constrained router 14/16, so production keeps the router.
- **On-demand desk mail** (`kap_triage/web/mail_mcp.py`): the CLI queues a prepared message and the analyst resumes its SqliteSaver checkpoint at the panel’s `/onay` page. Confirmed sends are recorded as approved, while failed attempts stay pending for a fresh approval.
- **Local only:** tool results contain licensed data, so never connect a cloud client. Try it: `npx -y @modelcontextprotocol/inspector@2.13.0 .venv/bin/python main.py mcp`. The two test clients used for the measurement (a fixed-call client and a free tool-calling agent) stay in the development repository.

## 5. n8n: desk e-mails
- In version 1 / Phase 8F.1 design, a self-hosted n8n workflow scheduled at 07:30 on weekdays asks the panel for each requested calendar date's list (`/api/v1/desks/<day>`), splits it and sends one e-mail per sector desk to Mailpit, a local inbox (diagram in section 1). Explicit-date 404 responses return `missing` rather than falling back to an earlier day; keep the exported workflow (`n8n/desk_routing.json`, `active: false`) inactive for live use until 8F.2 and 8F.3 (`docs/n8n_guide.md`).
- Code decides the desk, the order and the text (`kap_triage/analysis/desks.py`); n8n only delivers. E-mails carry no amounts. In a firm only the SMTP setting changes.
- Measured on all 15 saved days: 33 e-mails, 0 lost, 0 duplicated, 0 wrong desk, 0 amount leaks (`docs/n8n_routing_rule.md`). Workflow: `n8n/desk_routing.json`; setup: `docs/n8n_guide.md`.

## 6. Analyst review: what a decision changes
A flagged item waits for an analyst, who confirms or rejects it on the day page. The rules live in one module, `kap_triage/review_state.py`, and every review-aware page uses it.
- **A decision belongs to one extraction.** Each decision is stored with an extraction identity: a hash of the amount, currency, event type, revision, previous amount and duration. If a later run changes any of them, the old decision no longer applies and the item is pending again.
- **The form is bound to what the analyst saw.** The review form carries a token over the extraction, its flags and reasons and the source evidence. If any of them changed after the page was opened, the decision is refused (HTTP 409); if the source text cannot be read, the form is not shown and a decision is refused (503). Decisions are appended to a locked log, never edited.
- **Importance follows the review state.** An item is *clean* (not flagged), *pending* (flagged, no decision), *confirmed* or *rejected*. The panel, the research pages and the assistant show the importance level, score, reasons and turnover ratio only for clean or confirmed items; pending and rejected items show none. Answers kept in the chat or form history are hidden when either the review state or the underlying disclosure text / Matriks record fingerprint (`source_fp`, Phase 4A) they were built on has changed.
- **Not yet bound to the source text (open, before live use).** Neither a saved nightly reading nor a recorded decision carries a digest of the text it was made from, so a later in-place change of a disclosure's text would leave the old reading's importance visible ([known_issues](known_issues.md#pre-release-audit-findings-6-dec-2026)).
- **Live answers inherit only a reject.** In the review-aware channels below, a research profile, a company brief or a one-reading morning list built on request inherits a matching reject, never a confirm: a confirmation is a statement about one saved extraction.
- **Older decisions.** Decisions recorded before these rules (29 Nov 2026) have no extraction identity. They stay in the log and in the review history, but count as pending until an analyst decides again.
- **History and counts.** The review history (`/kontroller`) keeps every record and shows its state (`review_state.decision_states`): "geçerli" only when the saved list's extraction matches the record; otherwise changed by a later decision, for an older extraction, no current extraction found, or older format. The counts use the newest decision for each known extraction; a record without extraction identity counts only for a disclosure that has no identified record, so no extraction is counted twice. A decision's reasons are the ones stored with it; when none were stored, the count says so instead of reading today's list. `panel --stats` prints the raw record count and the counted decisions separately.

Which channels apply a decision:

| Channel | Applies confirm / reject? |
|---|---|
| Panel pages, panel chat, guided form (`/form`), CLI agent (`main.py agent`) | yes, as above |
| MCP tools, including `morning_list` and `company_brief` | no: pre-review output |
| Nightly morning list (`morning_<day>.md`), desk e-mails (n8n), on-demand desk e-mail preview | no: built from the nightly list |

The nightly morning list, the desk e-mails and the MCP morning list carry the "KONTROL ET" flags and reasons; other MCP tools (for example search) return their own pre-review text. A later confirm or reject changes none of these outputs. The desk e-mails carry no amounts. For a day with disclosures whose saved nightly list is missing or incomplete, the morning-list tool (MCP or chat) builds a one-reading list for that answer only; it is not saved and says so in its text. A day without disclosures gets an empty list, with a note when no saved list exists.
- The measured night order (ordering v2) and every measured result are unchanged by these rules; they decide only what is shown.

## Where the LLM is used, and where it is not

| Step | LLM? | Why |
|---|---|---|
| Field extraction from disclosure text | yes (`gemma4:e4b`) | Free Turkish text, many phrasings: on 100 unseen texts (Set C) the strongest regex let 25 wrong amounts or currencies through, the LLM with code checks 1 (`docs/regex_baseline_rule.md`). |
| Contradiction checks, `needs_review` | no | Deterministic, unit-tested, cannot break other cases. |
| Injection defence, source-sentence judge | yes (`gemma4:e4b`, one sentence, fact/instruction) | Tells a fact from an instruction; the amount match itself is code. Flag only. |
| Importance score | no | Rules written in `docs/importance_score.md` before use. |
| Price reaction | no | Arithmetic on daily bars. |
| Search | embedding + cross-encoder rerank, no generation | Finds documents; the answer lists them with KAP links. |
| Agent routing | yes | Reads the question only; code checks the route and computes the answer. |
| Relative periods ("geçen hafta") | no | Fixed phrase table; a date error is silent, so it must be deterministic. |
| Desk routing and e-mails | no | Desk = sector label; n8n only delivers. |

This is the answer to "could it be solved without an LLM?": the LLM is used only where the input is free text.

## Measured (held-out, rule written before the run)

| Component | Result | Set |
|---|---|---|
| Extraction + code checks | silent errors 1/100 (95% upper bound 4.7%), flagged 11/100; second run 1/100 (other item), 3/100 changed | Set C, PASS |
| MCP server (stdio, read-only) | exact 10/10 + brief code sections 2/2, overhead 0.011 s | 12 fixed calls |
| Injection defence (adopted) | sealed amount attack silent 9 → 0 of 18; dev new flags 3/200 | Set C texts 61-78, my sealed attacks |
| Search, embedding only | recall@5 42/48 = 0.875, recall@1 32/48 = 0.667 | Set C questions |
| Search, + rerank (adopted) | recall@5 20/20, recall@1 17/20 (embedding 19/20, 15/20); +0.7 s per question | Set D questions (second use; the rerank was chosen on them) |
| Latency, extraction | median 14.6 s, p90 20.6 s, max 24.3 s per disclosure; 0 run errors | Set C run (100) |
| Latency, all other stages | 0.0025 s per disclosure + 7.4 s index check once per run | demo day, 4 disclosures |
| Live, two readings per disclosure | median 30.9 s per disclosure (both readings) | Set D (50) |
| Busy day (8 disclosures) | about 4-6 min with two readings (computed from the median and p90, not measured) | |
| Desk e-mails (n8n → Mailpit) | 43 items, 33 e-mails: 0 lost / dup / wrong desk / leaks; 0.2 s per day | all 15 saved days |
| Relative periods | exact 10/10, false 1/5, wrong fires 0/9 of 205 earlier | 15 new questions |

History: Set A (dev; reference 12 adjudicated cases + 88 Matriks records, no bound) 0/100 → Set B frozen v3 4/100 FAIL → code checks from the error analysis → Set C 1/100 PASS. Every other result, adopted or not: `docs/results.md`.

## Second disclosure type: capital-increase pilot (18 Nov, report only)

The same method on a form-based type, measured once on 30 held-out disclosures (`docs/capital_increase_rule.md`): a code-only form reader (F) and the LLM (L) read each disclosure, code checks run on the combined values, and a disagreement between the two readers is flagged, not resolved.

| System | Silent errors | Flagged | Resolved |
|---|---|---|---|
| F, form reader (code only) | 3/30 | 3 | 24 |
| L, LLM only | 1/30 | 21 | 8 |
| C, both, disagreement flagged | **0/30** (95% upper 9.5%) | 16 (bar 9) | 14 |

Decision by the pre-written rule: not adopted (too many flags); the LLM adds value as a cross-check. On free text ("Yeni İş İlişkisi") the LLM is the extractor; on a structured form, code reads and the LLM checks. Nothing of this pilot is on the nightly path.

A third type, stake acquisitions and sales (19 Nov, `docs/fdv_pilot_rule.md`), was pulled by the documented `headline` news filter (no tag exists) and measured the same way: C 2/30 silent (bar 1), 6/30 flagged; F 4/30 and L 4/30 on different texts, so combining them halves the errors (`LLM_ADDS`). Both remaining errors are texts where F and L agree on the same wrong value: companies sometimes fill the KAP form wrong, and a disagreement check cannot see an error both readers share.

## Data-vendor auditor (18 Nov, report tool only)

The vendor auditor (a measurement script, kept out of this repository) compares each Matriks `new_business` record with what extraction reads from the KAP text and reports records whose amount or currency may be wrong (`docs/vendor_audit_rule.md`). Measured once on 641 unseen disclosures: every one of the 14 flags was a real difference, but only 6/14 (43%, 95% CI 18-71%) were record-text mismatches by the strict definition; the rest were convention differences. That is below the 50% bar, so it is not on the nightly path (`AUDITOR_OFF`); it is run by hand, and its findings are offered to Matriks privately.

## Not measured (stated as limits)

- Importance score: rules are judgment, not fitted. Checked once against my blind choice (the author; no external analyst): better than chance, equal to sorting by amount (AUC 0.681 both).
- Agent: routing, router v2 and the brief were measured (see `docs/results.md`), but on 10-20 questions each, written by one person. Red team: out-of-scope questions and two-company questions are not handled (relative periods now are, within the phrase table).
- Desk routing: delivery measured, not whether the sector desk is the right recipient.
- Document-to-document similarity ("similar earlier disclosures"): no measured quality.
- Search ranks a same-company or same-region document above an exact proper-noun match; all 16 recall@1 misses on Set C were the right company. BM25 / hybrid did not clear the bar on Set D; a cross-encoder rerank did (17/20 at rank 1, exactly the bar). On dev it fixed and broke 5 each at rank 1, so rank-1 gains need a fresh question set to confirm.
- Similarity cannot say "no such disclosure": negative and answerable questions overlap.
- Disclosure texts come from the Matriks test environment (counts match prod); `new_business` from prod.

## Why these choices

- **One doc per disclosure, no chunking:** median 52 words; 8 of 1273 docs are cut at 512 tokens.
- **numpy index instead of a vector database:** about 1.3k documents; a full rebuild takes about 33 s.
- **Local models:** the licensed data stays on this machine. Our permission covers using it here for this project, not passing it to third-party AI services; brokerage compliance teams ask the same. (Matriks itself offers its data to cloud AI clients through its own MCP product, under its own terms; that is a different arrangement.) The local model was measured good enough: 1/100 silent errors on Set C.
- **Collection on the Mac:** the server cannot reach Matriks (network block on their side, not resolved by the end of the project).
- **n8n + local mail instead of Telegram / Slack:** external chat servers would carry licensed data out, and brokerage compliance teams approve corporate e-mail or Teams, not Telegram. The channel is a setting.
