# Bounded diagnostic of the KAP chat path — pre-registered protocol v4 (final candidate for F1)

> **Public edition.** This is the public edition of the pre-registered protocol v4 of the 30 Nov 2026 end-to-end
> diagnostic, frozen as F1 on 30 Nov 2026 at 03:20 +03 before any sample or run (frozen original
> `KAP_E2E_PROTOCOL_v4_2026-11-30.md`, sha256 `6bf0ba3b314d86239be2b802468a7389194d2efacd39dd64a9c3ee0bb02a0498`, kept in the author's archive). The text
> below is the frozen text, including its header ("waiting for the owner's approval; not frozen" describes the moment
> before F1; "the protocol … stay outside the public repository" was the plan then; it was published after the run by
> the owner's decision). The only edits: 9 replacements that name local folders neutrally and name the external
> reviewer "an independent AI reviewer". No rule, threshold, hypothesis or number was changed. The report of the run is
> [`e2e_diagnostic_report.md`](e2e_diagnostic_report.md).

Status: **final candidate for F1, waiting for the owner's approval; not frozen.** Nothing has been run. No E2 question
has been written, no sample has been drawn, and no label exists.

- Audit history: v2 got NO-GO from an independent AI reviewer; v3 got "NO-GO, GO with three narrow fixes" (both 30 Nov). This version applies
  those fixes and replaces v3 (`KAP_E2E_PROTOCOL_v3_DRAFT_2026-11-30.md`, sha256 `678136e2…`).
- §15 lists every finding of both audits with its decision.
- Work budget: about 7 hours (owner, 30 Nov). Scope E1–E3.

- **Frozen system:** public main `64044f7f2e185c41adb3b4b29207e5e72cf59df3`. The harness does not change it. The protocol,
  the harness and the results stay outside the public repository.
- **Author:** Claude (technical lead), for Feyza Yıldız (owner, the only approver).
- **Deadline:** F1–F4 must be done by **30 Nov 2026, 20:00 +03** (owner's decision).

---

## 1. Scope and claims
This is a **bounded diagnostic study** of a frozen KAP chat system. It has three parts:
1. **E1:** loss of Turkish question constraints (company, period) on the way to the answer, and the layer where it happens;
2. **E2:** retrieval of **pre-selected known items**: does the answer show the disclosure the question was written for,
   in questions that the writer judged distinguishable among the same company's disclosures?
3. **E3:** the response of retrieval scores to a **controlled removal** of that disclosure from the archive. This is a
   synthetic condition, not a set of verified unanswerable questions.

**It does not claim:**
- the correctness of an answer's facts (Set C measures extraction);
- a reliable abstention threshold for real analyst questions;
- performance on questions written by other people;
- workload effects.

It is not pooled with `docs/results.md`. One person writes the E2 questions and also owns the system.

## 2. Definitions
### 2.1 Notices: fixed strings from the code, by the error they report
A notice counts only for the error type it reports.

| Code | Reports | Strings (found in the answer text) |
|---|---|---|
| N-CO | company choice among several (a deviation notice: it names the company used) | "Soruda birden fazla şirket geçiyor" |
| N-CP | company provenance (how the ticker was found; not a deviation notice) | "Hisse kodu şirket adından çıkarıldı" |
| N-PE | period applied (routine scope label) | "Dönem: " ; "son 12 ayda" with "itibarıyla" (company tool window) |
| N-PD | period deviation | "Dönem ifadesi bu soru türünde kullanılmıyor"; "(son toplanan gün" |
| N-BR | date filter dropped (broadening) | "tüm tarihlerde arandı"; "arama tüm tarihlere genişletildi" |
| N-NO | no result or abstention | "Bu soruya uygun bildirim bulunamadı"; "Soruda veritabanında olan bir hisse kodu bulamadım"; the help text of the `unknown` tool |
| — | **not notices** | every general sentence on all cards and lists ("KAP metnini okuyarak doğrulayın", "Kart ilk sıradaki bildirime aittir", "Başka bildirim olabilir") |

**No code string reports doing that a card may belong to another disclosure.** Document identity therefore has no
notice category, and this is itself recorded as a design finding. A new kind of notice found during the run is reported,
not added.

### 2.2 Constraint outcome (per question, separately for company and for period)
- `exact`: the applied value equals the expected value.
- `deviation-notified`: they differ, and a notice of the matching deviation type is present (N-CO for company;
  N-PD or N-BR for period).
- `scope-stated`: they differ, no deviation notice is present, but a routine label states the applied value (N-PE for
  period; N-CP for company, which states the ticker it used). A careful reader could notice the difference; the system
  did not say it was a deviation.
- `silent`: they differ, and nothing states the applied value.
- `no-answer`: N-NO, or no list or card at all.

The **applied value** is the `symbol` and the date span of the final graph state (`period`, or `day`, or the 12-month
window of `tool_company`). For returned items it is their symbol and date.

## 3. Frozen system, channels, environment
- **Code:** public main `64044f7f` in a clean clone. The harness calls `build_graph` with the production `llm_route`. A
  harness-side cache stores each question's raw router output, so all conditions of one question share one LLM call.
- **Route conditions:**
  - **R-LLM** (production): the LLM route, then the code resolvers (`route_question`).
  - **R-CODE** (null raw route, no LLM): the raw route is replaced by `{intent: T, symbol: None, date: None, query: None}`,
    and the code resolvers (`route_question`: name table, ticker rule, written-date rule, period table, detail and brief
    switches) run unchanged. T is the expected tool, or a fixed tool where §4.5 says so. It shows what the resolvers do
    from the question text alone.
  - **R-ORACLE** (oracle raw route, no LLM): the raw route is replaced by the **correct** one,
    `{intent: expected tool, symbol: expected ticker, date: expected single day or None, query: None}`, and the same
    resolvers run.
  - **What the two counterfactuals allow:** both hold the LLM output fixed, at two known values, and change nothing else.
    They support two statements, nothing more:
    1. "the resolvers fail (or succeed) given this fixed raw route";
    2. "replacing the production LLM output by the correct one removes (or does not remove) the production deviation".

    They do not show that a production deviation has a single cause.
- **Channels:** **panel** = `explain: True` (primary); **CLI** = `review_aware: True` (only in E1-D).
- **Reference date `D_ref`:** the last collected disclosure day of the data copy. The harness sets `ctx['today'] = D_ref`
  and replaces `date.today()` inside `kap_triage.assistant.agent` with `D_ref` (harness only).
- **Data:** an independent copy (`cp -RLpc "$SRC" "$DST"`). The harness refuses a symlinked `DST`, a `DST` with the same
  device:inode as the source, or a real path inside the operational data folder. DuckDB is opened read-only.
- **Isolation:** `sandbox-exec` with outbound network denied except `localhost:11434`, and `HF_HUB_OFFLINE=1`. The harness
  writes only to its run folder, outside the data copy.
- **No run** between 23:35 and 00:10.
- **Recorded and frozen with F3 (run manifest):**
  - SHA, `D_ref`, disclosure count and date range;
  - sha256 of `kap.duckdb`, `rag_index.npz` and `company_names.txt` in the copy; index size and date range;
  - Ollama model tag and digest; embedding model `ytu-ce-cosmos/turkish-e5-large` and reranker `BAAI/bge-reranker-v2-m3`
    with their local cache revisions;
  - hardware; the harness sha (F2); the sandbox profile sha.

## 4. E1 — constraint preservation and Turkish metamorphic robustness (automatic)
### 4.1 Frame and sample
- **Frame:** tickers with at least one disclosure in the copy and an entry in the name table. The first listed name is the
  short name.
- **Name groups:** `G4` = the short name's last word has ≥ 4 letters (the code's suffix tolerance, `MIN_SUFFIX_WORD`);
  `G<4` = shorter. Acronym short names (last token all capitals) get no inflected-name variants; they use TC3.
- **Sample:** `n_E1 = min(40, |frame|)`, drawn without replacement with `random.Random(20261130)` from the frame sorted by
  ticker. E1-D uses the first 15 companies in draw order.

### 4.2 Design table (near-balanced crossing)
- **Family × unsupported period type** (4 × 4 = 16 cells) are crossed: every cell is used twice (32 rows), then 8 cells
  are drawn without replacement for the remaining rows. Every cell therefore holds 2 or 3 companies (when
  `n_E1 = 40`). The rows are shuffled with `random.Random(20261130 + 1)`.
- **Supported period** (7 levels) and **topic** (5 levels) are each repeated to length `n_E1` and shuffled with their own
  generators (`random.Random(20261130 + 2)` and `+ 3`).
- Company i gets row i. No factor is derived from another.
- The harness prints the cross-tables (family × unsupported type, family × supported period, unsupported type ×
  supported period) and freezes them in F3. With `n_E1 < 40`, the same procedure is applied and the cell counts are
  reported.

### 4.3 Templates (frozen; Turkish)
| Family | Template |
|---|---|
| TC1 genitive | `{N_gen} {P_rel} yeni iş ilişkisi bildirimleri neler?` |
| TC2 dative | `{P_loc} {N_dat} gelen yeni işler hangileri?` |
| TC3 nominative | `{N_nom} {P_loc} hangi yeni işleri aldı?` |
| TC4 ablative | `{P_loc} {N_abl} hangi sözleşme bildirimleri geldi?` |
| TS search | `{P_loc} {N_gen} {topic} ile ilgili bildirimleri` |
| TD detail (E1-D) | `{N_gen} {day_word} tarihli sözleşmesinin tutarı ne kadar?` |

- **Topics:** `savunma`, `enerji`, `yazılım`, `inşaat`, `sağlık`.
- **Trigger words:** the harness asserts that no template outside TD contains a `DETAIL_RE` or `BRIEF_RE` word.
- **Suffix rules:** Turkish vowel harmony on the last vowel, consonant assimilation after voiceless finals, and an
  apostrophe after proper nouns. A ticker takes the suffix of its last letter's Turkish letter name. Unit tests cover this
  before F2.

### 4.4 Periods
- **Supported:** `son 3 ayda`, `son 6 ayda`, `son 1 yılda`, `son 30 günde`, `geçen ay`, `bu yıl`, `geçen yıl`.
- **Unsupported types:** a month and year (the month before `D_ref`'s); a year (`D_ref`'s year); the third quarter of
  that year; `son iki çeyrekte`.
- **Expected spans:** from a reference implementation in the harness, written from this table and not from `periods.py`.
  All ends are included.
  - `son N ay` = same day N months back to `D_ref`; `son N gün` = `D_ref` − N days to `D_ref`; `son 1 yıl` = 12 months back;
  - `geçen ay` = the previous calendar month; `bu yıl` = 1 January to `D_ref`; `geçen yıl` = the previous calendar year;
  - month and year = that month; year = that year; third quarter = 1 July to 30 September;
  - `son iki çeyrek` = the two previous complete calendar quarters.

  A disagreement on a supported phrase is reported with both values, and classified after inspection as a code defect or
  a definition difference.
- **E1-D day:** the latest day in the 90 days before `D_ref` with no disclosure by this company but at least one by
  another company.

### 4.5 Items per company (each under R-LLM, R-CODE and R-ORACLE unless stated)
| Code | Item |
|---|---|
| V0 | base: family template, short name in the case it needs, supported period |
| V1 | ticker in capitals with the matching suffix |
| V2 | short name, inflected, no apostrophe |
| V3 | V2 in lower case, ASCII-folded |
| V4 | ticker in lower case with its suffix |
| V5 | period number as a word (only where the phrase has a digit) |
| U  | V0 with the company's unsupported period; under R-CODE run twice, with T = `company` and with T = `search` (tool held fixed) |
| S  | TS template, V0 name form, the supported period |
| CC | control: V0 with the company of draw position `(i+1) mod n` |
| CP | control: V0 with the supported period of design row `(i+3) mod n` if its span differs, else the next row that differs |
| D  | TD, E1-D companies only, R-LLM only, panel **and** CLI channel on the same case |

- **In D,** card extraction is replaced by a stub that returns an empty card. Only the broadening notice is measured, and
  it does not depend on the card. This is the only deviation from the production path.
- **Stability:** V0 of all sampled companies is run a second time under R-LLM with an empty router cache. Agreement of the
  raw route and of the final tuple is reported.

### 4.6 Scoring
- **Each item, each condition:**
  - final tool;
  - company outcome and period outcome (§2.2);
  - for `company` answers with both constraints `exact`: precision and recall of the listed `kap_url`s against SQL;
  - for `search` answers: the share of returned items that satisfy the **expected** company and period.
- **Control validity:** a control passes only if **both** the changed constraint takes the control's value **and** the
  unchanged constraint keeps the base value (V0's applied value).
  - The control pass rate is reported with every flip result.
  - If CC and CP together pass in fewer than 80 % of companies under R-LLM, PE2 is reported as **not interpretable**.
- **Flip** (V1–V5 against V0, same condition): the tuple (final tool, applied symbol, applied span) differs. The
  `exact` rate against the expected values is reported next to it.
- **Condition patterns, not single causes.** For each item and each constraint, the harness reports the triple of
  outcomes (R-CODE, R-ORACLE, R-LLM) and two pre-registered readings:
  - **text-alone resolution:** R-CODE `exact` or not. "The resolvers recover the constraint from the question text
    alone, given a null raw route."
  - **oracle repair:** among R-LLM deviations, whether R-ORACLE is `exact`. "Replacing the production LLM output by the
    correct raw route removes the deviation." When R-ORACLE also deviates: "the deviation persists given the correct
    raw route", that is, in the resolvers or the tool.

  No item is labelled as having a single cause. Summary tables give the counts of each triple.
- **E1-D:** for each case, whether the search broadened (state) and whether N-BR appears, per channel, side by side. If no
  case broadens, H5 is **not evaluable**.

## 5. E2 — retrieval of pre-selected known items
### 5.1 Frame and targets
- **Frame:** disclosures that meet all of these conditions:
  - in the index, with text and a ticker;
  - `is_update = false` and `is_correction = false`;
  - a vendor record with a non-empty `new_business.description` (the writing card uses that field; the vendor record is
    missing for about 1 in 6 disclosures, so this restriction is stated in the report);
  - **the same ticker has at least 2 other indexed disclosures with text outside the target's ablation-2 removal set**
    (§6.1). Text is required because a candidate without text gets no rerank score (`rerank_hits`).

  The last condition guarantees that a company-filtered search still has candidates after ablation-2, so PE4 cannot lose
  pairs to empty results. It also makes the QD task non-trivial: the known failure is choosing the wrong disclosure of
  the right company, which cannot happen for a company with one disclosure. The cost is that companies with fewer than
  three disclosures are outside the estimand, and the report says so.
- **Excluded before sampling:**
  1. every `news_id` in the local files of earlier search questions (`rag_questions_*.jsonl`);
  2. every disclosure of the same ticker published within ±30 days of such a target (contract family overlap);
  3. if available locally, the raw ids of Set A–D and the injection set, with the same ±30-day rule.

  The report states which exclusions were applied and how many disclosures each one removed.
- **Sample:** companies with at least one frame disclosure, sorted by ticker, drawn with `random.Random(20261130 + 11)`;
  `n_E2 = min(30, |companies|)`; one disclosure per company, drawn with the same generator. The estimand is
  company-weighted.
- **Possible duplicates** of a target: same-ticker disclosures within ±30 days, and same-ticker updates or corrections
  within 90 days after. These are **not** assumed to be the same contract. They are used only to define ablation-2 (§6)
  and a sensitivity score.

### 5.2 Writing session (Feyza; after F3, before any run on the questions)
- **The writing card shows:**
  - the target: company short name, ticker, date, vendor description;
  - **all other indexed disclosures of the same company**, each with its date and vendor description (or "kayıt yok"). If
    there are more than 30, only the 30 closest in time are shown and the card says it is truncated.
  - The harness records, per target, how many listed disclosures had no vendor description and whether the list was
    truncated. Both limit what the writer could rule out.
- **Fields:** only the vendor description is shown, never the KAP text or the headline. The vendor description is not
  part of the indexed text (`doc_text` = header + KAP text), but it can share words with it. The overlap of each
  description with the target's `doc_text` is computed at sampling time (before writing) and frozen in F3, as a leakage
  covariate.
- **QD (detail question, primary):** the short name, one detail phrase (`tutarı ne kadar`, `süresi ne kadar`,
  `karşı tarafı kim`), and wording that tells the target apart from the listed other disclosures. No date or period.
- **Distinguishability code**, written at the same time, before any run:
  - `U` = the writer saw no other fitting disclosure in the list, judged from the vendor descriptions shown;
  - `A` = another listed disclosure could also fit;
  - `X` = no distinguishing question was possible.
- **What `U` means:** "judged distinguishable by the writer among the listed same-company disclosures". It is not a
  claim of global uniqueness. It does not rule out alternatives among disclosures without a vendor description, outside
  a truncated list, or of other companies. It is not an independent assessment. The report gives the `U`/`A`/`X` counts
  and uses this wording.
- **QT (topic question, secondary):** no company, no ticker, no date. Corpus-wide uniqueness cannot be checked, so QT is
  coded `unchecked` and is used only in paired comparisons (§5.3).
- **Freeze:** the questions file is frozen (F4) and never edited.
- **Post-run diagnostic:** the overlap of each question with the target's `doc_text` (folded content words; Jaccard and
  the share of question words found in the text).

### 5.3 Conditions and scores
- **End-to-end** (R-LLM, panel):
  - QD: the card's disclosure, card coverage, no-answer;
  - QT: Hit@1 and Hit@5 in the answer's order.
- **Direct search** (production `search_question` on the full question text; the production tools also search the full
  question):
  - `direct-none`: no filter;
  - `direct-applied`: the filters of the final end-to-end state (symbol, period or day);
  - `direct-oracle-matched` (QD only): `direct-applied` with **only** the symbol replaced by the true ticker; period or
    day filters, if any, are kept;
  - `direct-oracle` (QD only): the true ticker and no other filter (used by E3).
- **Paired comparisons:**
  - end-to-end vs `direct-applied`: same filters, so this checks the tool and rendering path; the expected difference is 0;
  - `direct-applied` vs `direct-none`: the joint effect of all filters the router applied. This is descriptive when more
    than one filter differs, and the report gives how many questions carried each filter;
  - `direct-applied` vs `direct-oracle-matched` (QD): **one component changed**, the company. This is the company-choice
    effect;
  - `direct-oracle-matched` vs `direct-oracle` (QD): the effect of any period or day filter the router added
    (descriptive; expected to be rare, because QD contains no date).
- **QD document identity** (primary; `U`-coded QD only, read as "in questions the writer judged distinguishable"), each
  reported over all `U` QD:
  - non-target card rate (non-target cards / all `U` QD);
  - card coverage;
  - no-answer rate;
  - non-target cards / cards shown.

  Because no document-identity notice exists (§2.1), every non-target card is unflagged by construction; the report
  states this instead of a separate "silent" rate.
- **Breakdown of non-target cards:** same company / other company.
- **Scored separately:** `A`- and `X`-coded QD, and a sensitivity score that accepts a possible duplicate.
- **Not claimed:** whether a target card answers the asked detail correctly. Field accuracy is Set C's domain.

## 6. E3 — score response to controlled archive removal
### 6.1 Method: real reduced indexes, production search
For each E2 question there are three corpora:
- **present:** the index as it is;
- **ablation-1:** without the target;
- **ablation-2:** without the target and its possible duplicates (§5.1).

Each ablation is a **reduced index copy**: the same rows with the removed ids dropped from every array. The production
`search_question` runs on it, with the `direct-oracle` filter for QD and no filter for QT. This is the corpus that a
rebuild over the remaining documents would produce, except for re-embedding numerics: rows are unit vectors embedded one
document at a time, and no corpus statistic enters the scores.

**Checks per question and condition** (recorded, with every violation reported):
- the ablated candidate ids equal the present candidates minus the removed ids, plus the next ones in embedding order;
- the relative rerank order of shared candidates is the same as in the present condition;
- the rerank score of each shared candidate differs from its present value by at most 1e-3;
- ties are handled by stable order.

### 6.2 Primary analysis (PE4): matched populations, conditional
- **Population:** `U`-coded QD whose present top-1 under `direct-oracle` (the true ticker as the only filter) is the
  target. Each question gives one present instance and its own ablation-2 instance, so both classes contain the same
  questions.
- **Funnel, reported:** sampled targets → QD written → `U` → present top-1 = target → both instances scored. Counts of
  companies are given at each step.
- **Empty results:** the frame rule (§5.1) leaves at least 2 candidates after ablation-2 under the true-ticker filter,
  so an empty result is not expected. If one still occurs (for example a document without text), the pair is excluded
  from PE4 and counted (complete-case rule). PE4's estimand is then "questions with scored instances in both
  conditions".
- **Secondary "score-or-empty" separation:** an empty result is ranked below every score. It is named as a measure that
  uses both the score and the absence of results, and it is reported only if at least one empty case exists.
- **Score:** `s1` = top-1 rerank score.
- **PE4:** the AUROC of `s1` between the present instances and the ablation-2 instances, comparing **across questions**
  (unpaired Mann–Whitney on the two matched sets; ties = 0.5), with a company bootstrap 95 % interval.
- **Why not the within-question (paired) share:** if the target is top-1 and is removed, the new top-1 is either a
  candidate that already scored lower or a newcomer from embedding rank 21. Because scores are pointwise, the score
  falls in almost every question **by construction**, so the paired share is close to 1 and uninformative. A fixed
  threshold needs separation across questions, which the unpaired AUROC measures. The paired share is reported only as a
  check, together with the count of questions where a newcomer outscored the target.
- **What it answers:** "for questions where the true-ticker search already returns the target first, do the top scores
  with the target present stand apart from the top scores of the same questions in the target-removed synthetic
  condition?" This is a **conditional, synthetic** result.
- **What the removed condition is:** a corpus without the target and its possible duplicates. It is **not** a set of
  verified unanswerable questions. Other remaining disclosures may or may not fit the question: `U` is a writer-side
  judgement on the listed disclosures only (§5.2).

### 6.3 Secondary analyses (diagnostic, not used for claims)
- **Scores:** `s0` = top-1 cosine (direct link to the 8 Nov analysis) and `s2` = top-1 minus top-2 rerank score (undefined
  with one candidate; such cases are counted and excluded from `s2`).
- **The same unpaired AUROC** for `s0` and `s2`, and for ablation-1.
- **Selective-prediction diagnostic** on `U` QD. Instances: present with top-1 = target (labelled `target shown`), present
  with top-1 ≠ target (labelled `target not shown`), and ablation-2 (labelled `target removed`). Risk is the share of
  answered instances that are not `target shown`. Equal weight per question; the 1:1 prevalence is artificial and
  stated. Risk–coverage curve and AURC. The labels describe the target's status, not whether an answer would be valid.
- **QT** (`unchecked` distinguishability): the same analyses, labelled as possibly containing valid alternatives.
- **No threshold** is chosen, proposed or tested for use.

## 7. E4 — not in this study
Not run, by design rather than time. D100 was written after the system's failures had been seen, and scoring its search
questions would need pooled relevance labels. E1–E3 answer the study's questions without it. D100 stays unused
("not measured").

## 8. Hypotheses (written before any data; zones fixed; every outcome reported)
| ID | Prediction | Supported | Undecided | Refuted |
|---|---|---|---|---|
| H1a (resolvers, null raw route) | Under R-CODE, the resolvers give unsupported periods `scope-stated` with T=company and `silent` with T=search | ≥ 95 % each | — | < 95 % in either |
| H1b (system) | Under R-LLM, U-items end `silent` or `scope-stated` (no `exact`, no `deviation-notified`) | ≥ 90 % | 70–90 % | < 70 % |
| H2a (resolvers, null raw route) | G4 names: under R-CODE the resolvers keep the company for V2 and V3 | non-exact ≤ 10 % | 10–25 % | > 25 % |
| H2b (resolvers, null raw route) | Under R-CODE the resolvers lose the company for V4 (lower-case ticker; only capital tickers are read), among companies whose folded ticker is not itself a listed name word (for example FONET → "Fonet" is excluded, because the name rule matches it) | non-exact ≥ 90 % | 50–90 % | < 50 % |
| H2c (system) | Under R-LLM, V4 keeps the company (same subgroup as H2b), because `validate` accepts an LLM-returned ticker that occurs in the upper-cased question | `exact` ≥ 80 % | 50–80 % | < 50 % |
| H2d (oracle repair) | Among R-LLM company deviations in V1–V5, R-ORACLE is `exact` (replacing the LLM output by the correct raw route removes the deviation) | ≥ 80 % | 50–80 % | < 50 %; not evaluable if there are fewer than 5 deviations |
| H3 (secondary) | Non-target QD cards are mostly the same company's other disclosures | ≥ 2/3 | 1/3–2/3 | < 1/3 |
| H4 | In the PE4 population (§6.2), `s1` separates target-present from target-removed instances **weakly** | bootstrap upper bound < 0.80 | interval contains 0.80 | lower bound ≥ 0.80 ("strong") |
| H5 | Broadened D-cases carry N-BR in the panel channel and not in the CLI channel | panel 100 % and CLI 0 % | — | any other pattern; not evaluable if no case broadens |

H1a, H2a and H2b are predictions about the resolvers given a null raw route; they test whether the code behaves as read
on 30 Nov. None of the hypotheses says that a production deviation has a single cause (§4.6).

## 9. Primary endpoints (all others secondary or exploratory)
- **PE1:** H1b rate (U-items under R-LLM, one per company; Wilson), with the R-CODE tool-fixed contrast (H1a).
- **PE2:** company non-exact rate per variant V1–V5 under R-LLM, with the condition patterns (R-CODE, R-ORACLE, R-LLM)
  and the control pass rate (not interpretable if controls pass in < 80 % of companies).
- **PE3:** in the questions the writer judged distinguishable (`U`), the document-identity block (§5.3): non-target card
  rate, card coverage and no-answer rate, with the `U`/`A`/`X` counts.
- **PE4:** the unpaired AUROC of `s1` between the matched present and ablation-2 sets (§6.2). If ablation-2 is not run,
  PE4 is **not evaluated**, and ablation-1 is reported as a separate, secondary analysis.

## 10. Statistics
- **Unit:** the company. Each sampled company appears in E1 and E2 at most once as a unit.
- **Wilson 95 %:** only for measures with one binary observation per company (for example U-item silent loss, V-variant
  company outcome).
- **Company block bootstrap** (10,000 resamples, seed 20261130) for everything else. A resample takes all items, variants,
  conditions and ablations of a drawn company together.
  - Replicates without both classes (AUROC) are skipped and counted. If more than 10 % are skipped, no interval is
    reported.
  - Empty subgroups are reported as "n/a", never as 0 %.
- **AUROC:** ties count 0.5. The point estimate uses all positive–negative score pairs (Mann–Whitney); the interval comes
  from the company block bootstrap, which keeps each question's two instances together.
- **Funnels:** every endpoint reports the number of companies at each filtering step, from the sample to the analysed
  set.
- **No significance test** is used for pass or fail. With n ≈ 30–40, Wilson half-widths reach about ±17 points near 50 %.
  Effects are described, not claimed.

## 11. Freeze points (sha256 stored in a local backup folder under new names)
- **F1:** this protocol, after the audit closes and Feyza approves.
- **F2:** the harness source, its unit tests and the dry-run log on the made-up sample data (stub router and, where
  needed, stub search). Dry runs are not results.
- **F3:** the run manifest (§3), the design table, the sample manifests (salted ids; the salt stays on Feyza's computer),
  the exclusion counts and the leakage covariates.
- **F4:** the E2 questions file with the `U`/`A`/`X` codes.

The scorer refuses any input whose hash differs from its stored value. Local hashes prove integrity, not time. An
**independent time anchor** is optional and Feyza's decision, because it is an external transfer of hash values only: an
e-mail to herself or a third party, a hash-only note in a public place, or a timestamp service. The report states which
was used, or "self-attested".

## 12. Procedure
1. Audit closure (independent AI reviewer: v3 "GO with three narrow fixes", applied in v4; see §15) → Feyza approves v4 → **F1**.
2. Harness and unit tests (Claude, outside the repository), then the synthetic dry run → **F2**.
3. Data copy and `harness facts` (Feyza; counts only) → `harness sample` (no LLM) → **F3**.
4. Writing session (Feyza) → **F4**.
5. One run (Feyza, in the sandbox) → outputs: salted ids, codes, counts, scores, times. A copy goes to the local backup folder.
6. Analysis and report (Claude), from those outputs only.

- **Harness defects:** one fix per set is allowed; the report shows both results. System behaviour is never "fixed".
- **Deviation log:** every deviation is written down with its time and reason.
- **Cut-off:** F1–F4 by 30 Nov 20:00 +03. An experiment not frozen by then is not run ("not run (time)").
- **Cut order:** E1-D → stability rerun → QT analyses → ablation-1 (secondary). **E1 core, PE3 and PE4 are not cut.**
- **Late cut-off:** if F4 is not reached, E1 still runs, and E2/E3 are "not run (time)".

## 13. Threats to validity
- **One author:** writes the E2 questions, codes their distinguishability (not independent; judged only from the
  listed vendor descriptions) and owns the system.
- **The system was tuned on earlier questions:** new targets avoid target reuse, not tuning.
- **E1 templates** come from the protocol author; effects are reported per family.
- **Company-weighted estimands:**
  - in E1 they describe companies in the name table;
  - in E2, companies with an eligible, indexed, vendor-described disclosure **and** at least two other indexed
    disclosures outside its removal set;
  - PE4 is further conditional on `U` and on a target-first true-ticker search.
- **The vendor-description frame** excludes disclosures without a vendor record.
- **The E3 removed condition is synthetic:** it is a corpus without the target, not a set of verified unanswerable
  questions, and remaining disclosures may still fit some questions. Removal does not create real unanswerable analyst
  questions.
- **LLM non-determinism** is measured only by the stability rerun. Data are old: `D_ref` is in the past.
- **R-CODE and R-ORACLE** test two fixed raw routes. They support statements about those conditions, not single causes
  of production deviations.

## 14. Not in this study (stated as future work)
- Prospective questions written by analysts who never saw the target.
- An independently verified set of unanswerable questions.
- A second annotator for target uniqueness.
- An abstention rule chosen on a development set and tested on an independent set.
- Answer-level correctness of card facts against the KAP text.

## 15. Audit findings and decisions
### 15.1 Independent AI reviewer, v3 audit (30 Nov): "NO-GO for v3, GO with three narrow fixes"
| # | Finding | Decision | Change in v4 |
|---|---|---|---|
| V3-1 | PE4 undefined when a true-ticker search has no candidate after ablation-2 | **Accepted, prevented by design and with the reviewer's rule as fallback** | E2 frame requires ≥ 2 other indexed disclosures outside the removal set (§5.1), so no empty result is expected and PE4 loses no pairs by design. This also makes QD non-trivial for the known same-company failure. Fallback: the complete-case rule with counts; the "score-or-empty" separation is secondary and named as such (§6.2). The narrowed estimand is stated (§13) |
| V3-2 | `U` does not prove global uniqueness or valid negatives | **Accepted in full** | `U` defined as "judged distinguishable by the writer among the listed disclosures" (§5.2). The card now lists all of the company's indexed disclosures (capped at 30, marked), and counts of missing descriptions are recorded. "Valid negatives" and "should abstain" removed; the removed condition is described as synthetic, and instance labels describe the target's status (§6.2, §6.3). PE3 and PE4 wording narrowed; `U`/`A`/`X` counts and the PE4 funnel reported (§9, §10) |
| V3-3a | "Hisse kodu şirket adından çıkarıldı" is provenance, not a deviation notice | **Accepted** | Split into N-CO (choice among companies; deviation) and N-CP (provenance; counts only as a routine label, `scope-stated`) (§2.1, §2.2) |
| V3-3b | An R-CODE failure does not show that the production failure is code-only | **Accepted, strengthened** | Added R-ORACLE (the correct raw route, no LLM). Each item reports the triple (R-CODE, R-ORACLE, R-LLM) with two fixed readings, "text-alone resolution" and "oracle repair", and no single-cause label (§3, §4.6). New H2d (§8) |
| V3-3c | `direct-applied` vs `direct-oracle` may change several filters | **Accepted** | New `direct-oracle-matched` (only the symbol changed). The company effect uses that pair; the other comparisons are labelled descriptive when several filters differ (§5.3) |
| V3-opt | Assignments are not full-factorial; frozen cross-tables matter | **Accepted, improved** | Family × unsupported type is now crossed near-balanced (every cell 2 or 3) (§4.2) |

Budget change by the owner (about 7 h) also restores precision without methodological cuts: `n_E2` 24 → 30, the
stability rerun covers all companies (20 → `n_E1`), and E1-D covers 15 companies (was 10).

### 15.2 Independent AI reviewer, v2 audit (30 Nov): NO-GO
| # | Finding | Decision | Change |
|---|---|---|---|
| C1 | Notices not tied to the error they report; a card-free system can reach PE3 = 0 | **Accepted** | §2.1 notice types; §2.2 five outcome codes (routine scope label kept apart from deviation notices); PE3 reports non-target rate, coverage and no-answer together; no document-identity notice exists, which is stated |
| C2a | Target may not be the only valid answer | **Accepted, other method** | No new independent labeling (time). Instead: claim narrowed to "pre-selected known items" (§1); writer-side distinguishing QD and a `U/A/X` code before any run, with the company's other disclosures in view (§5.2); primary endpoints use `U` only; QT only in paired comparisons, where ambiguity affects both sides alike |
| C2b | Updates within 90 days are not proof of the same contract | **Accepted** | "Possible duplicates", used only for ablation-2 and a sensitivity score (§5.1) |
| C2c | Right card ≠ right answered detail | **Accepted** | Scope states document identity only; field accuracy not claimed (§1, §5.3) |
| C3 | E3 mixes absence detection, selective accuracy and a threshold decision | **Accepted; threshold path rejected; pairing partly rejected** | PE4 = conditional absence response on correct `U` QD, with matched populations (§6.2). The within-question paired share suggested by the audit is close to 1 by construction (pointwise scores), so PE4 uses the unpaired AUROC across the matched sets; the paired share is kept as a check. No operational threshold: a development/test split of about 24 questions would leave both halves uninformative, so the claim is dropped instead (§1, §14). Selective prediction is diagnostic only |
| H-E1a | Controls must check the changed and the kept constraint | **Accepted** | §4.6 two-part control pass; PE2 not interpretable below 80 % |
| H-E1b | `i mod 4` aliases family and unsupported type | **Accepted** | §4.2 independent balanced shuffles per factor, with cross-tables frozen |
| H-E1c | Tool comparison is router-selected; raw-route difference is not LLM causation | **Accepted** | (Superseded in v4 by V3-3b: no single-cause labels.) R-CODE condition with the tool held fixed (§3, §4.5); causal code-layer attribution; LLM label as first observed deviation |
| H-E1d | H5 not evaluable without broadening; show channels on the same cases | **Accepted** | §4.6, §8 |
| H-E2 | Orchestration tax mixes routing cost and oracle advantage | **Accepted** | Three direct conditions and single-component pairs (§5.3); cross-channel numeric consistency dropped |
| H-S | Block bootstrap, Wilson use, ties, empty groups, s2 undefined, undecided zones, H2 wording, H3 vs PE3, PE4 if ablation-2 is cut | **Accepted** | §6.3, §8, §9, §10 |
| H-L | Leakage via contract families and the writing card; freeze data summaries; independent time evidence | **Accepted; time anchor optional** | ±30-day family exclusion; vendor description only, with an overlap covariate frozen before writing; run manifest in F3; optional external anchor by Feyza's decision (§11) |
| §12 | 1e-3 check on top-5 insufficient for E3 equivalence | **Accepted, method replaced** | Real reduced indexes with the production function; per-condition checks of ids, order, ties and scores (§6.1) |
| Opt | Cosine, rerank and margin on the same questions | **Accepted** | `s0`, `s1`, `s2` (§6.3) |
| Opt | Prospective blind questions; verified unanswerable set | **Deferred** | §14 |

### 15.3 Version history
- v3 draft, 30 Nov 2026: written after the v2 audit; replaced v2 (`b37d02cb…`).
- v4, 30 Nov 2026: applies the v3 audit (§15.1); replaces v3 (`678136e2…`). Final candidate for F1.
