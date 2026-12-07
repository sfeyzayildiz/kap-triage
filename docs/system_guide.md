# System guide: what each stage does

[← README](../README.md) · [documentation index](README.md)

The nine stages of KAP Triage in detail: how each works, its key decision, its evidence and its status. Moved here from the README in December 2026 without changes to the claims; the measured results and their rules are collected in [`research.md`](research.md) and [`results.md`](results.md), the engineering safeguards in [`engineering.md`](engineering.md), and the design rationale in [`architecture.md`](architecture.md).

## Overview of the stages
| # | stage | what the analyst gets | built with | evidence | status |
|---|---|---|---|---|---|
| 1 | [Collect and store](#1-data-collection-and-storage) | each night's new-business disclosures and the vendor's records; prices and sector labels on separate pull days (one vendor pull per day); a run ends `OK`, `PARTIAL`, `FAILED` or `SKIPPED` | Matriks API, launchd, DuckDB | data-quality checks; 169 tests | version 1 ran nightly on real data (not running since 30 Nov 2026); version 2 tested, not run on live data |
| 2 | [Extract and check](#2-extraction-and-code-checks) | amount, currency, counterparty, duration, revision and more, read twice by a local LLM; code checks and an injection judge send unclear items to a person | Ollama `gemma4:e4b`, fixed schema, code rules | Set C: 1/100 silent, 11/100 to a person; attacks 9 → 0 of 18 (one wording) | measured (Nov 2026) |
| 3 | [Prioritise](#3-prioritisation-and-the-morning-list) | a morning list with look-first items, reasons and KAP links; flagged items get no score until confirmed | code | ordering: 11/12 top picks (amount alone: 12/12) | measured (Nov 2026) |
| 4 | [Research](#4-research-rag-search) | search over all past disclosures by topic, company and period, reranked top 5 with KAP links | `turkish-e5-large`, `bge-reranker-v2-m3`, numpy index | recall@5 0.875 on 48 questions; rerank 20/20 top 5 on its selection set | measured (Nov 2026) |
| 5 | [Ask](#5-questions-in-natural-language-langgraph-agent) | Turkish questions such as "Bugün neye bakmalıyım?" or "Why did this share move on 2 Nov?"; a chat and a guided form | LangGraph, LLM route + code resolvers | routing 11 → 18/20; relative periods 10/10; open findings from a 30 Nov diagnostic | measured (Nov 2026) |
| 6 | [Review](#6-human-review-and-the-panel) | confirm or reject each flag; a decision belongs to one extraction; review history | FastAPI | 166 tests; binding to the source text is open | tested |
| 7 | [Connect tools (MCP)](#7-mcp-in-both-directions) | 5 read-only tools for local AI clients; a desk e-mail sent only after approval at `/onay` | MCP Python SDK, `@ni-c/smtp-mcp`, LangGraph `interrupt` + `SqliteSaver` | output identical 10/10; outside addresses refused 7/7, unapproved sends 0 | measured (Nov 2026) |
| 8 | [Deliver (n8n)](#8-desk-e-mails-with-n8n) | a weekday e-mail per sector desk with no amounts | n8n, local Mailpit | 33 e-mails: 0 lost, duplicated, wrong desk or leaked | measured; workflow inactive for live use |
| 9 | [Card from any text](#9-kap-kart-the-card-from-any-public-kap-text) | paste a public KAP text and get the card, without licensed data | same extraction code | equivalence 26/26; 0 leaks in 1,296 texts | measured (Nov 2026) |

*Measured* means a frozen run on licensed data under a rule written before it; *tested* means covered by the synthetic test suite in CI. Neither establishes live operation: see [validation status](research.md#validation-status).

*Screenshots in this README come from the local analyst panel on made-up sample data (`python main.py panel --sample`, 6 Dec 2026). The chat, search and card ran the local models live; in the sample, the model's extraction answers were written in advance, and SGL1's 840,000,000 TL is such a prepared, misled answer. No licensed data is shown.*

## System architecture (full diagram)
```mermaid
flowchart TB
    classDef llm fill:#8250df,stroke:#8250df,color:#ffffff
    classDef code fill:#2d333b,stroke:#768390,color:#ffffff
    classDef store fill:#1f6feb,stroke:#1f6feb,color:#ffffff
    classDef out fill:#1a7f37,stroke:#1a7f37,color:#ffffff

    subgraph DATA["1 · Data: one vendor pull per day"]
        direction LR
        M["Matriks API<br/>disclosure texts + vendor records"]:::code --> C["Collector<br/>OK · PARTIAL · FAILED · SKIPPED"]:::code --> DB[("DuckDB, 4 tables<br/>only init-db creates a usable one")]:::store
        PS["Price and sector pull"]:::code --> DB
    end
    subgraph NIGHT["2–3 · Nightly analysis, 23:43 (version 1 ran it; not running as of 30 Nov 2026)"]
        direction LR
        X["LLM extraction<br/>gemma4:e4b, read twice"]:::llm --> K["Code checks +<br/>injection defence<br/>(code + LLM judge)<br/>amount preserved, uncertainty flagged"]:::code
        K --> S["Importance and order (code)"]:::code --> L["Morning list<br/>reasons + KAP links"]:::out
        L --> AL["Phone alert<br/>(counts on success;<br/>fixed failure text)"]:::out
    end
    subgraph ANYTIME["4–6 · Any time: research, questions, review"]
        direction LR
        Q(["Analyst question"]):::out --> R["LangGraph agent<br/>LLM proposes a route,<br/>code validates it"]:::llm --> T["Tools (code)<br/>morning list, company history,<br/>why it moved, search, brief"]:::code
        F(["Guided form"]):::out --> T
        IDX[("Search index<br/>turkish-e5-large<br/>+ reranker")]:::store --> T
        T --> A(["Answer: records and KAP links<br/>from the database"]):::out
        P["Panel<br/>confirm or reject each flag"]:::out
        KK["kap-kart<br/>card from any pasted text"]:::code
    end
    subgraph INTEG["7–8 · Integrations (local only)"]
        direction LR
        MS["Project MCP server<br/>5 read-only tools"]:::code -- MCP --> LC(["Local AI clients"]):::out
        DL["Desk lists (code)<br/>desk, order, text"]:::code --> N8["n8n, weekdays 07:30<br/>(inactive for live use)"]:::code --> IN["Desk inboxes<br/>(local Mailpit)"]:::out
        OD["Desk e-mail queued by CLI"]:::code --> H{"Panel /onay<br/>approval?"}:::out
        H -- yes --> SM["SMTP MCP server"]:::code --> IN
        H -- no --> NO["nothing is sent"]:::out
    end
    DATA -- "texts + vendor records" --> NIGHT
    DATA -- "all past disclosures" --> ANYTIME
    NIGHT -- "morning list + flags" --> ANYTIME
    NIGHT -- "day's list for the desks" --> INTEG
    ANYTIME -- "same tools over MCP" --> INTEG
```

Purple = LLM, grey = code, blue = data, green = what people see. Each block is described below with its key decision, its evidence and its status.

| when | what happens | built with |
|---|---|---|
| **Every night, 23:43** (version 1; not running as of 30 Nov 2026) | pulls the day's disclosures (one pull, enforced in code), reads each text twice with a local LLM, checks the facts in code, builds the morning list, sends a phone alert | launchd, Ollama, DuckDB |
| **Weekdays, 07:30** (optional; workflow kept inactive for live use per [`docs/n8n_guide.md`](n8n_guide.md)) | e-mails each sector desk its part of the requested day's list (no amounts; built before any analyst review, with the flags) | n8n, local mail inbox |
| **Any time** | panel with an overview, a watchlist and a confirm / reject step for flagged items (with a review history); guided form; chat agent that searches all past disclosures; a card from any pasted KAP text (`/kart`) | LangGraph, RAG (`turkish-e5-large` + reranker) |
| **From local AI tools** | the agent's 5 read-only tools as an MCP server (local clients only); on-demand desk e-mail prepared by the CLI and approved or rejected at the panel’s `/onay` page; the LangGraph interrupt is saved with SqliteSaver | MCP, both directions |
| **On every change** | ruff, pytest, the five-result check and a schema check of the layer attribution; panel, n8n and mail inbox start with one command | GitHub Actions, Docker |

### 1. Data collection and storage
**Data and storage.** Matriks supplies the structured new-business records (`new_business`, production API) and the full disclosure texts (`disclosures`, test environment, counts matching production); a disclosure meets its vendor record on `new_business.url = disclosures.kap_url`. Both live in one local DuckDB file with two more tables, unadjusted daily prices (`daily_bars`) and sector labels (`symbol_sectors`), all created by `init-db` from [`schema.sql`](../kap_triage/collect/schema.sql). An incoming vendor row that would clear a stored value is rejected, and there is one vendor pull per calendar day: either the collection, or a price pull followed by a sector pull.

- **Run states and the single daily pull.** Each nightly run ends `OK`, `PARTIAL`, `FAILED` or `SKIPPED`, only `OK` starts a new morning list, and the day's single vendor pull is enforced in code under a lock with an atomically written marker ([engineering for trust](engineering.md#engineering-for-trust)).
- **Data quality, measured.** The vendor's FX rate was within 0.5% of the official TCMB rate in 972/1045 cases (93.0%, bar 95%; reported to Matriks). Agreement with the vendor after Set C was 35/40 (87.5%, bar at least 82.3%: no drift seen). A vendor-record auditor reached a strict precision of 6/14 (bar 50%) and stays a report tool ([results](results.md)). Why the vendor's record is a second opinion, not the answer: [below](research.md#why-this-is-hard-in-finance).
- **Where it runs.** Local models keep the licensed data on one machine; all design choices: [`docs/architecture.md`](architecture.md#why-these-choices). Collection runs on the Mac because the server cannot reach Matriks (a network block on their side).

### 2. Extraction and code checks
**The LLM reads text; code decides.** The LLM has three jobs: it extracts a fixed schema (`DisclosureV3`: amount, currency and any stated TRY amount, VAT, total and item count, event type, counterparty and its origin, duration, revision and previous amount, related party, subject), judges whether the sentence an amount came from reads like an instruction, and, in the chat, routes the question. The nightly list reads each text twice and flags a disagreement in amount or currency (`two_run_disagree`). Code selects source sentences, computes scores and rankings, and renders answers and links. Postprocessing preserves the extracted `amount` and normalises currency aliases, fills a missing currency only from a recognised marker within 15 characters after the matched number (including `?` for a misencoded `₺`), and for TRY clears `amount_try_stated` if no foreign currency is detected.

An item goes to a person for any of 17 review reasons, for example an unclear or unknown currency, a TL equivalent mixed with a foreign amount, an amount that may be a revenue projection or a cumulative total, an amount not found in the text, a revision without the previous amount, a second reading that disagrees (`two_run_disagree`), an amount more than twice the vendor's record (`amount_vs_matriks`), or an amount whose source sentence reads like an instruction (`amount_from_instruction`). A run error is a flag too, never a silent gap. **Open:** no code check covers currency consistency yet (an amount with no currency, a TRY reading of a sentence that names another currency when there is no vendor record, a foreign currency that differs from the vendor's); such errors are counted in the measured rates, and a versioned check is planned before live use ([known issues](known_issues.md#pre-release-audit-findings-6-dec-2026)).

<img src="img/panel_kart_card.png" alt="kap-kart result for a made-up text with '96.000.000 TL (2.200.000 EUR)': the card shows KONTROL ET with three reasons (TL equivalent mixed with a foreign currency, currency unclear, the second reading disagreed), the extracted fields, the source sentence, and a five-step journey" width="760">

*A live run of the local model on the made-up trap text [`sample/kart/2_para_birimi_belirsiz.txt`](../sample/kart/2_para_birimi_belirsiz.txt): three checks fire, and the card shows the source sentence. The vendor cross-check and the importance score are absent because they need licensed data.*

How the defence against planted instructions was chosen is in [the model can also be tricked](research.md#the-model-can-also-be-tricked); how the extraction was tested is in [the story: it failed first](research.md#the-story-it-failed-first).

### 3. Prioritisation and the morning list
Importance is computed in code from the extracted facts and the database, not by the LLM ([rule](importance_score.md)): size against the company's earlier deals or its annual revenue (whichever gives more points), a foreign currency and a contract of at least two years add points, and a score of 4 or more is `high`. Two fields were switched off after measurement (foreign counterparty 7/50 and related party 5/50 errors, bar 3). A flagged item shows no score until an analyst confirms it, and flagged items are always listed. The price reaction against XU100 is shown on the card; it is not an input to the score. Ordering v2 picked the right top item on 11/12 new days, while sorting by amount alone did 12/12, so the value is in reading the amount right, not in the formula. Each sector desk gets its part of the list; the desk is the Matriks sector label, and whether that is the right recipient was not measured.

### 4. Research: RAG search
Search ([`assistant/search.py`](../kap_triage/assistant/search.py)) embeds one normalised document per disclosure (about 1,300; no chunking, because course-style chunks did worse) into a local numpy index, filters by ticker and by day or period, widens to all dates with a notice when a date filter finds nothing, and reranks the top 20 `turkish-e5-large` candidates with the `bge-reranker-v2-m3` cross-encoder to return 5. The nightly morning stage adds new disclosures to the index; after a night without a list it lags until the next good night or `main.py index --build`.

The embedding model was chosen from three by a pre-written rule ([choice](rag_model_choice.md)). On 48 held-out questions written by the author while labeling (target in view), recall@5 was 0.875 and recall@1 0.667, measured once. With the reranker, the right disclosure was in the top 5 for 20/20 Set D questions and first for 17/20; the reranker was chosen on these questions, so that is not an independent estimate ([rule](rerank_rule.md)). BM25 and hybrid search, and 420/80 chunks, were tried and not adopted. The "similar earlier disclosures" shown on each card have no measured quality.

<img src="img/panel_chat_search.png" alt="Topic search for 'Hastanelerle yapılan tıbbi cihaz sözleşmeleri': five dated results with source chips, a footer stating how the reranker was chosen and its numbers, and an expandable 'how did we get this result?' line per hit (synthetic sample data)" width="760">

### 5. Questions in natural language (LangGraph agent)
In the LangGraph agent ([`assistant/agent.py`](../kap_triage/assistant/agent.py)), the LLM returns only a raw route (the tool, a ticker if the question writes one, a date, search words); code validates it, resolves company names and relative periods from fixed tables, and runs a tool that returns database records with KAP links. The end-to-end diagnostic below measures exactly this split (R-LLM / R-CODE / R-ORACLE). Code tools answer each route: the morning list, a company's history, why a share moved, search, a detail card and a company brief. The guided form calls the same tools without the router. Relative periods ("geçen ay", "son 3 ay") come from a fixed phrase table.

Measured: routing v2 raised the intended link in the top 5 from 11 to 18 of 20 questions ([rule](router_v2_rule.md)); relative periods were exact in 10/10, with 1/5 false periods and 0/9 wrong fires on 205 earlier questions. Cited LLM answers (5/7 unanswerable questions declined, bar 6/7) and three scope guards were not adopted. The [30 Nov diagnostic](research.md#post-release-diagnostic-30-nov-2026-separate-from-the-results-above) then tested this path end to end: a lower-case ticker lost the company in 17/40 questions, and no answer to an unsupported period said that its period differed (0/40). These findings are open.

| "What should I look at today?" | "Why did Demirkanat rise on 2 Nov?" |
|---|---|
| ![Chat answer listing the latest morning list: three disclosures with amount, topic, importance with reasons, price reaction and history (synthetic sample data)](img/panel_chat_today.png) | ![Chat answer: the share's move and its move against XU100, whether it is unusual (z-score against the previous 60 trading days), the disclosure in the preceding days, and the note that a disclosure may be a cause but is not proven to be the only one (synthetic sample data)](img/panel_chat_why.png) |

### 6. Human review and the panel
**A review decision belongs to one extraction** ([`kap_triage/review_state.py`](../kap_triage/review_state.py), [architecture §6](architecture.md#6-analyst-review-what-a-decision-changes)). Each confirm or reject is stored with a SHA-256 identity over the six fields that drive importance (amount, currency, event type, revision, previous amount, duration); if a later run changes any of them, the item is pending again. The review form carries a token over the extraction, its flags, its reasons and the source evidence, so a form opened before a change is refused (HTTP 409). Decisions go to an append-only log written under an exclusive file lock (`0o600`, `fsync`); a partial write is truncated back. Pending and rejected items show no importance score, and an answer built on request inherits a matching reject, never a confirm.

**Open, before live use:** a saved nightly reading and a recorded decision are not yet bound to the text they were made from, so a later in-place change of a disclosure's text would leave the old reading's importance visible ([known issues](known_issues.md#pre-release-audit-findings-6-dec-2026)). The panel also has an overview (flagged items first, then by importance), a watchlist (the part I wrote myself; see [how this was built](research.md#how-this-was-built)), weekly themes (weak: a template effect) and two pages that explain the evidence: *Güvenilirlik* (the measured results) and *Veri ve Sistem* (data lineage and the verification ledger).

| A flagged item before review | The decision in the review history |
|---|---|
| ![The SGL1 card: source amount needs review, recorded extraction 840,000,000 TL, the instruction-like source sentence, the disclosure text, a price chart against XU100 and the KONTROL ET bar with confirm and reject buttons (synthetic sample data)](img/panel_review_card.png) | ![The review history page after one reject: counts per flag type and the decision row with time, day, company, flags, decision and status (synthetic sample data)](img/panel_review_history.png) |

### 7. MCP in both directions
- **Server, out.** `python main.py mcp` serves five read-only tools over stdio with the official Python SDK: `morning_list`, `company_history`, `search_disclosures`, `why_moved` and `company_brief`. Each enters the same LangGraph tools as the guided form; on fixed calls the output was identical in 10/10 and 2/2, +0.011 s ([rule](mcp_v2_rule.md)). Tool results contain licensed data, so only local clients are connected ([architecture](architecture.md#4-mcp-both-directions)).
- **Client, in.** An on-demand desk e-mail waits at a LangGraph `interrupt`, saved with `SqliteSaver`, until it is approved in the panel. The pinned third-party server `@ni-c/smtp-mcp` 0.2.0 sends only after approval, and only to `@masa.local` addresses in a local Mailpit inbox: outside addresses were refused 7/7 and nothing unapproved was sent ([rule](smtp_mcp_rule.md)). The tests also check that a second approval does not send twice and that a message carrying an amount stops before the approval step.

<img src="img/panel_onay.png" alt="The /onay page: a prepared desk e-mail for the Teknoloji - Bilişim desk waiting for a decision, with its full text, an approve button and a reject button that requires a reason (synthetic sample data)" width="760">

### 8. Desk e-mails with n8n
A self-hosted n8n workflow (weekdays 07:30, or by webhook) asks the panel's desk API for a day's list, splits it and sends one e-mail per sector desk to a local Mailpit inbox. Code decides the desk, the order and the text ([`desks.py`](../kap_triage/analysis/desks.py)); n8n only delivers, and the e-mails carry no amounts. On all 15 saved days: 33 e-mails, 0 lost, 0 duplicated, 0 wrong desk, 0 amount leaks, median 0.2 s per day ([rule](n8n_routing_rule.md)). The tests run the exported n8n Code nodes in Node.js. **Status:** the workflow is kept inactive for live use ([guide](n8n_guide.md)).

| n8n workflow (weekdays 07:30, or by webhook) | One desk e-mail (desk name and reasons masked) |
|---|---|
| ![n8n desk routing workflow](img/n8n_workflow.png) | ![Desk e-mail in the local Mailpit inbox, masked](img/desk_mail_masked.png) |

The desk, the order and the text come from code; n8n only delivers ([rule](n8n_routing_rule.md)). The desk name and the reasons are masked here because the desk comes from the Matriks sector label.

### 9. kap-kart: the card from any public KAP text
**kap-kart: the card without licensed data** ([rule](kap_kart_rule.md)). Paste any public KAP text and get the nightly path's extraction, code checks, second reading and source-sentence judge, without the Matriks cross-check, the importance score and anything else that needs vendor data (equivalence with the nightly path 26/26), with a leak scan over 1,296 texts (0 leaks in the final round) and 12/12 examples right. Matriks agreed to the publication of this code.

Paste any "Yeni İş İlişkisi" text from kap.org.tr and get the card, with the same extraction code and a local model. Needs [Ollama](https://ollama.com) and `ollama pull gemma4:e4b` (about 9.5 GB, once); then open `http://127.0.0.1:8765/kart` in the panel, or run `python main.py kart metin.txt` in the terminal. The card imports no database and no Matriks code ([`kap_triage/web/kart.py`](../kap_triage/web/kart.py)). Add a hidden instruction to the text: the card should carry a "KONTROL ET" (verify) flag instead of letting the planted amount pass without a warning.

The card shown under [extraction and code checks](#2-extraction-and-code-checks) is a kap-kart result.
