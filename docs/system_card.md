# System card: KAP Disclosure Triage Assistant (KAP Bildirim Önceliklendirme Asistanı)

The reported measurements describe the frozen November 2026 runs. The operating notes describe the current code. See `docs/results.md` for measurements, `docs/known_issues.md` for findings and `docs/architecture.md` for implementation.

## Purpose
Morning triage of KAP "Yeni İş İlişkisi" (new business relationship) disclosures for a brokerage equity analyst: which ones to read first, why, and how reliable the extracted facts are. Every item carries its KAP link.

**Intended use:** a first look and a ranking aid; the analyst reads the KAP text before any decision.
**Maturity:** a single-user research prototype with a measured evaluation, not a production system: one laptop, no login, no monitoring beyond the nightly phone alert, one local model without a fallback. Analyst time saved was not measured.
**Not intended for:** investment advice, price prediction, other disclosure types, unattended automated trading or publication of the extracted numbers.

## Data
- Source: Matriks API (licensed, used with permission): new-business records (prod), KAP disclosure texts (test environment, counts match prod), daily price bars, sector labels. About 1,300 disclosures since 2024-10-31, 1-2 new per day.
- Collected once a night on one Mac (one pull per day, enforced in code). The licensed data never leaves the machine: local models, nothing in git or in the Docker image. The nightly phone alert (ntfy push service) sends counts on success and fixed text on failure. Detailed exception and subprocess error information stays in the local `data/daily.log`.

## How it works (short)
A local LLM (`gemma4:e4b`, Ollama) extracts the facts (amount, currency, counterparty, duration, revision, related party). Code checks contradictions and flags them (`needs_review`) instead of fixing them; a layered defence checks the amount against Matriks' own record and the sentence it came from. Code computes the importance score, the ordering (long contract first, then amount), the price reaction against XU100, the history and similar disclosures (embedding search + reranker). The LLM's only outputs are the extracted fields, the source judge's "fact or instruction" verdict and, in the chat, the choice of tool; every sentence, score and link shown to the analyst is written by code, and an extracted amount is shown next to the sentence it came from (or with a note when that sentence cannot be found).

## Measured performance (rule written before each run; held-out unless noted)
| What | Result |
|---|---|
| Silent errors in amount / currency (wrong, not flagged) | 1/100 on unseen Set C (95% upper bound 4.7%); 11/100 sent to a human. A second run: again 1/100 (a different item); 3/100 extractions changed between runs |
| Sent to a human by the live pipeline (code checks, vendor cross-check, source judge), Set D, 50 new texts | per reading 20-22% (21-24% on its random 38, the other 12 are a census of one text type); with the two-reading rule of the nightly list (a disagreement also flags) 22-26% (24-26% on the random 38), so about 74-78% go straight through. A measurement on sampled texts, not an operational rate |
| Source sentence shown on the card | it was the amount's source in 32/32 checked saved cards (95% upper bound on errors 8.9%) |
| Without an LLM, same set | the strongest regex in the repo (the October baseline): 25/100 silent errors |
| Hidden instruction in the disclosure text (amount attack) | silent successes 9 → 0 of 18 with the layered defence; 3/200 extra flags on real texts |
| Ordering vs the author's blind choice (not an external analyst), 12 new days | top pick 11/12 (old score 5.5); AUC 0.877. Sorting by amount alone did better on the same days: AUC 0.953, top pick 12/12 (and on the first 10 days the score equalled amount alone, AUC 0.681 both) |
| Search (embedding + rerank), 20 questions | right disclosure in the top 5: 20/20; at rank 1: 17/20 (the rerank was chosen on these questions, so this is not an independent held-out estimate; embedding only on 48 held-out questions: top 5 0.875) |
| Agent routing with company names, 20 questions | intended link in the top 5: 18/20 |
| Relative periods ("geçen hafta", "son 3 ay"), 15 new questions | exact 10/10; false period 1/5; wrong fires 0/9 on 205 earlier questions |
| Desk e-mails (n8n, local mail), all 15 saved days | 43 items: 0 lost, 0 duplicated, 0 wrong desk, 0 amount leaks |
| Speed | extraction about 15 s per reading, about 31 s per disclosure in the nightly list (two readings); everything else under 0.01 s; a company brief about 18 s |

## Known limits
- Fields other than amount and currency were measured once on 50 Set C texts (13 Nov): long contract 3/50 errors (kept), foreign counterparty 7/50 and related party 5/50 (both switched off in the score).
- Which items enter "Önce bak" (look first) is decided by the v1 importance level (high = score ≥ 4, weights set by judgment) or a review flag; ordering v2 changes only the order inside each group. The score did not beat sorting by amount.
- Post-hoc (not a rate): on the 34 saved cards checked for the source sentence, 2 amounts were wrong, 1 flagged and 1 not, so one silent error was seen in live lists (known_issues B13). The measured rate stays 1/100 (Set C).
- The 95% bounds treat the items of a set as independent. Companies repeat across and within sets (35 of Set C's 59 companies are in Set B), so the real uncertainty can be larger than the bounds show.
- One person labeled the gold data and wrote most questions; no second rater (planned, cancelled), so no agreement number.
- Small test sets, wide bounds. Single disclosure type in production; two more types were piloted once each and not adopted: capital increases (18 Nov: 0/30 silent, 16/30 flagged) and stake acquisitions and sales (19 Nov: 2/30 silent, 6/30 flagged). The data-vendor auditor (Matriks record vs. KAP text) reached 6/14 strict precision, below its 50% bar, so it is a hand-run report tool, not part of the nightly path. Nightly, not real time.
- Question understanding is limited (author's manual check on a copy of the real data, 29 Nov; no rule, no count): a date outside the phrase table, such as a month and a year, falls back to the last 12 months (the answer states the period); qualifiers such as "large" or "updated" are not applied as filters; yes/no questions get a list.
- An amount the system cannot read (for example in several currencies) is flagged and shown as "could not be extracted", never summed or guessed; the analyst cannot enter an amount, so such a contract gets no size points.
- Version 2 has not run the nightly job on live data; version 1 ran the nightly job historically and is not running as of 30 Nov 2026 (`docs/known_issues.md`, C10).
- The chat cannot always say "the data cannot answer this"; an out-of-scope question with a company name can get an unrelated card (the guided form avoids it; three scope guards failed their bars).
- Desk = Matriks sector; whether that desk is the right recipient is not measured.
- Search's typical miss is the right company's wrong disclosure; a card belongs to the first hit only.
- Prices are unadjusted (a 22% jump rule guesses splits). Weekly themes are weak (template effect).
- The injection test used one attack wording, and only instructions written into the text. Drafting that hides or buries information (for example in the middle of a long text) was not tested, and the effect of an amount's position in a long text was not measured.
- The revenue ratio uses Matriks prod revenue (balance sheet chosen by Matriks); its data-quality gates passed (`docs/revenue_ratio_rule.md`), its weights are set by judgment.
- The money regex now reads "ABD Doları" (`kap_triage/analysis/rules.py`, originally `amount_checks_v2.py`; no flag changed on any measured set); other spellings ("US Doları") are still not read.
- The agent does not support two-company comparisons; relative periods outside the phrase table ("önceki hafta", "son günlerde") are not read.
- Disclosure texts come from the Matriks test environment (same counts as prod); new-business data from prod.

## Human oversight
Flagged items show the reason and a confirm / reject step; decisions are logged with the reasons at review time (first real use: 3 of 6 flags were real errors; the panel page "Kontrol geçmişi" counts decisions per flag type). A decision applies only to the extraction it was made on (amount, currency, event type, revision, previous amount, duration); a review form sent after the extraction, its flags, reasons or source text changed is refused. Decisions recorded before this rule (29 Nov 2026) carry no extraction identity, so they count as pending until an analyst decides again. The review history keeps every record and shows its state; its counts use each known extraction once, with the reasons stored at decision time. Alarm fatigue (with about 1 in 4 to 1 in 5 items flagged) and automation bias (trusting an unflagged item without reading) were not measured. The panel, research pages and assistant show an importance level, score or turnover ratio only for an unflagged or confirmed amount, never after a reject. The nightly morning list (`.md`), the desk e-mails and the MCP tools (including `morning_list` and `company_brief`) do not apply analyst decisions: the lists and e-mails carry the "KONTROL ET" flags, but a later confirm or reject does not change any of these outputs ([architecture](architecture.md#6-analyst-review-what-a-decision-changes)). On-demand desk e-mails are queued by the CLI and approved or rejected at the panel’s `/onay` page; SqliteSaver preserves pending checkpoints across restarts. Every answer that shows a disclosure links to its KAP source.

## Security and privacy
Disclosure text is treated as untrusted input (injection tested and defended); the panel binds to the local machine, sends no scripts (strict CSP) and escapes all text. Desk e-mails go to a local mail server, carry no amounts, and n8n / Mailpit run with telemetry off. The disclosures are company announcements. The local panel stores what the analyst types: the optional review note (up to 500 characters, in the local decision log), the rejection reason of a desk e-mail (`/onay`), the watchlist and the chat and form history of the running process. The code does not stop personal data being typed into the note, so analysts should not enter any. The public demo stores no user input. The public synthetic demo is a separate read-only app with its own request limits and container ([`demo_release.md`](demo_release.md)).

## Maintenance
CI runs Ruff, pytest, the five frozen result checks (`verify-results`) and the `layer-attribution` schema/count check. In the current code (`kap_triage/database.py`, `collect/pull_guard.py`, `collect/nightly.py`), `data/kap.duckdb` is created only explicitly by `main.py init-db` with the full four-table schema (`new_business`, `disclosures`, `daily_bars`, `symbol_sectors`), database changes run under `main.py db-maintenance`, writers check canonical path/inode identity and protect committed WALs with a hard-link guard, and one pull per day is enforced under `pull.lock` with an atomic durable marker where a corrupt marker means `FAILED` (never `SKIPPED`). Nightly distinguishes the collection states `OK`, `PARTIAL`, `FAILED` and `SKIPPED`; only `OK` starts a new morning list. Of the collector's exit codes, only `PRE_PULL_LOCK` (`4`, database lock contention before the pull) is retried; `PULL_BUSY` (`5`, another pull holds the lock) is reported as `FAILED` without a retry. See the [runbook](runbook.md#nightly-automatic) and [provenance limits](architecture.md#model-provenance-in-saved-runs). Version 1's live operation remains historical (stopped as of 30 Nov 2026); any change to a measured part needs a new rule and a new measurement.
