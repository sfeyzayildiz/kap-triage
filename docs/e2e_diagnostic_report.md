# KAP Triage: end-to-end diagnostic, run 1 (report, version 4, final)

> **Public edition.** This is the public edition of the final report (version 4) of the 30 Nov 2026 end-to-end
> diagnostic (frozen original `KAP_E2E_REPORT_v4_2026-11-30.md`, sha256 `3923cd2d605eb9d71e7fb98e41ea83448cebc3f12f779c197087bbabd04292a9`, kept in the
> author's archive with versions 1–3, the anonymised run outputs and the number-check evidence). The only edits:
> 13 replacements that name local folders and internal record files neutrally and name the external reviewer
> "an independent AI reviewer". No number, verdict, finding or limit was changed; the number check of version 4 passes
> on this edition. The protocol is [`e2e_diagnostic_protocol.md`](e2e_diagnostic_protocol.md). These results are not
> merged with [`results.md`](results.md).

**Label:** post-release diagnostic on frozen `64044f7f`, not merged with `results.md`.
**Status:** version 4 (final), after the independent audit (an independent AI reviewer, "GO with changes",
audit record sha256 `29ef96e4…4bb33`) and its targeted re-check of version 2 (the same reviewer,
"GO with changes", record sha256 `1f9b58a2…7e32`). A third check of version 3 by the same reviewer
(reported by Feyza on 30 Nov; "GO with changes", two text corrections; no separate file) is handled in Appendix E. Not
published. Versions 1 (`0badd57d…262c`), 2 (`ec1229e5…665c`) and 3 (`ce3d279e…702c`) are kept unchanged. Appendix B
lists the changes; Appendices C, D and E give the decision on every finding of the three checks.
**Authors:** written by Claude (technical lead) from the `share/` outputs only; the run was operated by Feyza.
**Protocol:** `KAP_E2E_PROTOCOL_v4_2026-11-30.md` (sha256 `6bf0ba3b…0498`, frozen as F1).
**Frozen results are unchanged.** Every verdict below is the one computed by the frozen scorer. Where the audit found a
limit of a measure, the limit is stated and, where possible, a descriptive recount is added next to the frozen value.

---

## 1. What this study is, and what it does not claim

A **bounded diagnostic study** of a frozen KAP chat system (public main `64044f7f`), in three parts:

- **E1:** do Turkish question constraints (company, period) survive the way from the question to the answer, and
  under which route condition are they lost? 40 companies, 388 items, three route conditions.
- **E2:** does the answer show the disclosure that the question was written for? 30 pre-selected targets, one
  question writer.
- **E3:** how do retrieval scores respond when that disclosure is removed from the archive? This is a **synthetic**
  condition, not a set of verified unanswerable questions.

**It does not claim** (protocol §1): the correctness of facts in an answer (Set C measures extraction); a reliable
abstention threshold for real analyst questions; performance on questions written by other people; workload effects.

**Separation from earlier results.** No number here is pooled with `docs/results.md` (Set A–D, the search selection
set, the injection set).

## 2. Provenance and integrity

| Item | Value |
|---|---|
| Frozen system | `64044f7f2e185c41adb3b4b29207e5e72cf59df3` (clean clone) |
| Protocol (F1) | `6bf0ba3b314d86239be2b802468a7389194d2efacd39dd64a9c3ee0bb02a0498` |
| Harness code (F2) | `47fe32b6c0405c191b69d5398d79b41804c404e2dd20ca3ecf13ea0636f00b8a` (unchanged during the run) |
| F3 record | `KAP_E2E_F3_FREEZE_2026-11-30.txt`, sha256 `8f4e82c4…5ffa3` |
| F3 private manifest | `8f467d978fcb29c17a445b10062478e106275992321fda28d6483712fe31dec8` |
| F4 record | `KAP_E2E_F4_FREEZE_2026-11-30.txt`, sha256 `38e4a8da…2e66a` |
| F4 questions file | `8148f4c4277574412bacb74a94609cbfb967ed3f5ccf132fc2d1aeda856af21b` |
| Raw E1 | `6dd93579…1c7b37`: 1229 records, 0 errors, 36.9 min |
| Raw E2 | `90947c7b…9616e`: 60 records, 0 errors, 22.5 min |
| `metrics.json` | `663323a43879f4f0a22c9b12e4d23be7eb908c496673ef16424c657b43c2f734` |
| `metrics_e1_sensitivity.json` | `0e0d04d09d89d667e3a5cca2fe7a35a07cc68fd074416ba2452bde78b6a8ef86` |
| Share copy (read-only) | local backup folder, not published (5 files, byte-equal to the run folder) |

**Environment** (frozen manifest): `D_ref` = 2026-11-23; index of 1308 disclosures (2024-10-31 to 2026-11-23); router
`gemma4:e4b` (digest `eb2177adf764…`); embedding `ytu-ce-cosmos/turkish-e5-large` (rev `02e2362d503b`); reranker
`BAAI/bge-reranker-v2-m3` (rev `953dc6f6f85a`); sandbox profile `470a0b14…` (outbound network only to the local model
port). Hardware: Apple M2 Max, 32 GB (self-attested, D-2).

**Order of events (30 Nov, +03):** F1 03:20 → F2 03:42 → sample 11:04 → F3 11:33 → run-e1 (finished before F4) →
F4 12:20 → run-e2 (finished about 12:45) → score and S-1 about 17:15 → audit → this version. Timestamps are
self-attested; no external time anchor was used.

**Blinding.** E1 outputs were not scored or inspected during the E2 writing session (Feyza's statement). Claude never
read `private/`; all numbers come from `share/`. The independent audit reproduced the nine verdicts and the hashes
from the same files.

## 3. Results by hypothesis

**Decision rules.** The rate-based verdicts use point estimates against the zones frozen in protocol §8; no
significance test is used (§10). H4 uses the bounds of the company-block bootstrap interval (10,000 resamples, seed
20261130). Wilson 95 % intervals are given only where there is one binary observation per company (§10). H2a and H2d
count variant records, several of which can come from one company, so no interval is given for them.

### 3.1 Supported

| ID | Prediction | Result |
|---|---|---|
| H2a | G4 names: under R-CODE the resolvers keep the company for V2 and V3 (non-exact ≤ 10 %) | **0/65** non-exact variant records, from 38 companies |
| H2b | Under R-CODE the resolvers lose the company for V4, a lower-case ticker (non-exact ≥ 90 %) | **37/37** non-exact [90.6 %, 100 %] |
| H2d | Among R-LLM company deviations in V1–V5, R-ORACLE is `exact` (≥ 80 %; ≥ 5 deviations) | **19/19** variant records (from at least 17 companies) |
| H5 | Broadened D cases carry N-BR in the panel channel and not in the CLI channel | panel **15/15**, CLI **0/15** |

### 3.2 Undecided

| ID | Prediction | Result |
|---|---|---|
| H1b | Under R-LLM, U items end `silent` or `scope-stated` (supported ≥ 90 %, refuted < 70 %) | **29/40 = 72.5 %** [57.2 %, 83.9 %] |
| H2c | Under R-LLM, V4 keeps the company (supported ≥ 80 %, refuted < 50 %) | **20/37 = 54.1 %** [38.4 %, 69.0 %] |

The Wilson intervals extend into the refuted zones. Both verdicts follow the pre-specified point-estimate rules.

### 3.3 Refuted

| ID | Prediction | Result |
|---|---|---|
| H1a | With the raw intent set to `company`, unsupported periods end `scope-stated`; with the raw intent set to `search`, they end `silent` (≥ 95 % each) | raw intent `company`: **27/40 = 67.5 %** [52.0 %, 79.9 %]; raw intent `search`: 40/40 [91.2 %, 100 %] |
| H4 | In the PE4 population, `s1` separates target-present from target-removed instances **weakly** (bootstrap upper bound < 0.80) | AUROC **0.973**, bootstrap [0.92, 1.00]; the lower bound is ≥ 0.80, so the separation is "strong" and the prediction of weakness fails |

### 3.4 Not evaluable

| ID | Reason |
|---|---|
| H3 as scored (U-coded QD) | No non-target card among the U-coded QD (0/15), so the share of same-company non-target cards is undefined. Whether the five non-target cards among A/X questions came from the same company is not visible in the share outputs. |

## 4. Primary endpoints

### 4.1 PE1: unsupported periods (U items, R-LLM, one per company)

| Outcome | Count (n = 40) |
|---|---|
| `scope-stated` | 27 |
| `no-answer` | 11 |
| `silent` | 2 |
| `exact` | 0 |
| `deviation-notified` | 0 |

- **No answer carried a period-deviation notice** (N-PD or N-BR: 0/40). The company tool's default window is labelled
  in the answer ("son 12 ayda … itibarıyla"), but it is not marked as a deviation.
- **The 11 `no-answer` cases** reached the company tool and carried its default-window label (N-PE in all 11). The
  scorer checks for a no-answer before it checks the scope label (§2.2). An empty SQL result in the default window
  is one way to produce this code; the share outputs cannot confirm the cause for each case.
- **The 2 `silent` cases** are the U items of the two D-1 companies, whose final intent was `detail` (§6.1). This is a
  descriptive statement, not a cause attribution.
- By family (TC1–TC4), `no-answer` counts are 2, 2, 3 and 4; no family pattern is claimed at this n.

**H1a (R-CODE contrast).** With the raw intent set to `company`, 27/40 were `scope-stated`, 11 were `no-answer` with a
company-window label, and 2 were `silent` with final intent `detail`. With the raw intent set to `search`, 40/40 were
`silent`, including two with final intent `detail`. H1a is refuted by the frozen rule. The prediction did not
anticipate answers without a list; this is a limit of the hypothesis's wording, and the verdict is not changed.

### 4.2 PE2: company constraint under surface variants (R-LLM)

**Control gate.** The frozen CC/CP control pass was **40/40** [91.2 %, 100 %], using the stored period of the final
graph state, so PE2 is interpretable. The audit found that this stored period does not show a broadened search (D-5,
§4.5): two R-LLM CC and two R-LLM CP records on four distinct design rows were broadened beyond the requested period.
Counting those four company blocks as failures gives **36/40 (90 %)**, still above the pre-specified 80 % gate.
The frozen 40/40 is the primary gate; 36/40 is a sensitivity check under the effective-filter reading (§4.5). It is a
different measure from the S-1 control count (36/36, §5.1).

| Variant | Company non-exact | Wilson 95 % | Flip vs V0 | Condition patterns (CODE \| ORACLE \| LLM) |
|---|---|---|---|---|
| V1 capital ticker | 0/40 | [0 %, 8.8 %] | 4/40 | exact \| exact \| exact: 40 |
| V2 no apostrophe | 1/29 | [0.6 %, 17.2 %] | 1/29 | 28 all exact; 1 dev \| exact \| dev |
| V3 ASCII lower case | 1/40 | [0.4 %, 12.9 %] | 5/40 | 39 all exact; 1 dev \| exact \| dev |
| V4 lower-case ticker | **17/40** | [28.5 %, 57.8 %] | 19/40 | 17 dev \| exact \| dev; 20 dev \| exact \| exact; 3 all exact |
| V5 number as word | 0/24 | [0 %, 13.8 %] | 6/24 | exact \| exact \| exact: 24 |

Reading:
- **V4 is the only variant with frequent company loss.** Under R-CODE the resolvers alone did not recover a
  lower-case ticker that is not a name word (H2b, 37/37). Under R-LLM the final company outcome was `exact` in 20/37
  eligible V4 cases (H2c).
- **Non-exact company outcomes.** Of the 19 non-exact company outcomes under R-LLM (V2 1, V3 1, V4 17), 18 were
  scored `no-answer` and one `silent`. By final tool: 17 `unknown` (the answer "Soruda veritabanında olan bir hisse
  kodu bulamadım"), 1 `company`, 1 `search`.
  - **Correction of version 1:** version 1 said that no answer with another company's ticker was observed. That
    statement is withdrawn. The V4 record that reached the company tool must carry a ticker (`validate` turns a
    company intent without a ticker into `unknown`), and its company outcome is not `exact`. The company query
    therefore used a ticker other than the expected one. The scorer found no recognised HTTP(S) link in the response
    (notices N-CP and N-PE, no N-NO); the share files do not show whether the SQL query returned zero rows. For the
    `silent` search record the applied ticker is not in the share outputs.
- **Oracle repair:** in all 19 records the correct raw route gives `exact` (H2d). Replacing the router output by the
  correct raw route removes the deviation; this does not show that the router is the single cause (§3, §4.6).
- **V2 and V3:** the two deviation records fall in the short-name group (H2a short-name group: 2/4 variant records).
- **Flips** count any change of the stored tuple (final tool, symbol, span). V1: four tool changes with the company
  retained. V3: five tool changes, one of which also had a non-exact company outcome.

#### V4 denominators (four, by design)

| Measure | Denominator | Why | Value |
|---|---|---|---|
| PE2 V4 company non-exact | 40 companies | all companies (§9) | 17/40 = 42.5 % |
| H2b (R-CODE) | 37 | §8 excludes companies whose folded ticker is itself a listed name word (`ticker_is_name`, 3 companies) | 37/37 non-exact |
| H2c (R-LLM) | 37 | same subgroup as H2b | 20/37 exact = 54.1 % |
| S-1, PE2 V4 / H2b–H2c subgroup | 36 / 35 | four companies excluded by S-1 | 17/36 non-exact; H2c 18/35 |

The three `ticker_is_name` companies are `exact` in all conditions (pattern "exact | exact | exact": 3). So 23/40 are
exact overall (20 + 3), and all 17 deviations are inside the H2b/H2c subgroup (17/37 = 45.9 % non-exact there).

### 4.3 PE3: document identity in questions the writer judged distinguishable (E2, QD)

Codes written by the author: **U 15, A 11, X 4**.

| Measure (U-coded QD, n = 15) | Value | Wilson 95 % |
|---|---|---|
| Non-target card rate | **0/15** | [0 %, 20.4 %] |
| Card coverage | 15/15 | [79.6 %, 100 %] |
| No-answer rate | 0/15 | [0 %, 20.4 %] |
| Non-target cards / cards shown | 0/15 | [0 %, 20.4 %] |

Scored separately (§5.3), from `items_e2.jsonl`:

| Code | QD | Card = selected target | Card ≠ selected target |
|---|---|---|---|
| U | 15 | 15 | 0 |
| A | 11 | 8 | 3 |
| X | 4 | 2 | 2 |

- Among the 15 questions the writer judged distinguishable from the listed same-company descriptions, all 15 cards
  matched the selected target. Eight of those writing cards lacked a vendor description for at least one listed
  alternative, and three lacked descriptions for all listed alternatives; none of the 15 lists was truncated (3 of all
  30 lists were). There were three non-target cards among the 11 A questions and two among the four X questions.
  Whether those alternatives were valid answers was not assessed.
- **Every non-target card is unflagged by construction:** no code string reports that a card may belong to another
  disclosure (§2.1). The only text is the general sentence "Kart ilk sıradaki bildirime aittir; KAP metnini okuyarak
  doğrulayın", which is not a notice.
- The observed Hit@1 was 15/15 in each compared condition for U QD (end-to-end, `direct-applied`, `direct-none`,
  `direct-oracle-matched`, `direct-oracle`; all paired differences 0). All 15 carried the company filter; none carried
  a day or period filter.
- **Lexical overlap** (share of the question's content words found in the target's indexed text): U-coded QD mean
  0.592 (median 0.60, range 0.412–0.692); all 30 QD mean 0.576 (median 0.60, range 0.308–0.786). The writer saw the
  target's vendor description, which shares words with the KAP text (frozen covariate: 1.0 for 29 targets, 0.986 for
  one). The size of any advantage over prospectively written analyst questions is unknown.

### 4.4 PE4: score response to controlled removal (E3)

**Funnel:** sampled 30 → QD written 30 → U 15 → present top-1 = target 15 → both instances scored 15 (0 empty, 0
excluded). The scorer does not publish a separate score-or-empty statistic (§6.2); this run had zero empty pairs.

| Measure | Value |
|---|---|
| AUROC of `s1` (present vs ablation-2, unpaired) | **0.973** (219/225 pairs, 0 ties) |
| Company block bootstrap 95 % | [0.92, 1.00]; 0 skipped replicates |
| Paired share (check only) | 1.0 |
| Top-1 after ablation-2 came from outside the present candidate set | 0/15 |
| Equivalence checks (candidates, order, tolerance), ablation-1 and ablation-2 | 15/15 each |
| `s1` range, target present | 0.981346–0.999973 |
| `s1` range, ablation-2 | 0.286815–0.997129 |

Secondary (§6.3, diagnostic, not used for claims): AUROC of `s1` for ablation-1 0.969; `s0` (top-1 cosine) 0.924;
`s2` (top-1 minus top-2) 0.569. Selective-prediction diagnostic on U QD: AURC 0.173; risk 0.50 at 100 % coverage,
0.44 at 90 %, 0.375 at 80 %. Risk here is the share of accepted instances without the target shown, under the
artificial 1:1 mixture of present and removed instances.

**Limits on generalisation (read with the result):**
1. **Pre-selection:** the population is U-coded questions whose true-ticker search already ranked the selected target
   first (15/15 here). The present scores are scores of already successful target retrievals.
2. **Synthetic removal:** the removed condition is a corpus without the target and its possible duplicates, not a set
   of real unanswerable questions. One ablated instance retained a score of 0.997; the suitability of its remaining
   top-ranked disclosure was not assessed.
3. **Writer effects:** the 15 questions come from one writer who saw the vendor description and owns the system
   (overlap mean 0.592); the present scores sit at the top of the scale.
4. **Small n:** 15 questions from 15 companies; the bootstrap upper bound is the ceiling 1.00. The interval does not
   describe score calibration.
5. **No threshold** is chosen, proposed or tested (§6.3). A strong separation in this matched synthetic set does not
   show that a fixed score threshold would work for analyst questions.
6. **Not a revision of earlier results:** the 8 Nov cosine abstention analysis used another population and question
   set; this study does not compare with it or revise it.

### 4.5 Period coding of broadened searches (deviation D-5, found in the audit)

Protocol §2.2 defines the applied period as the date span of the **final graph state**. When the search tool or the
detail tool finds nothing in the requested period, it searches again without a date filter. The final state still
holds the requested period, so the frozen scorer codes the period `exact` (and the answer carries N-BR). The frozen
harness follows the final-state reading of §2.2 for records with a stored period. That state can retain the requested
period after the actual search drops the date filter. The returned-item clause of §2.2 ("for returned items it is
their symbol and date") and the result-satisfaction check in §4.6 expose this measurement gap.

- **Affected records:** 73 of 1189 E1 records are broadened and coded period `exact`; all 73 carry N-BR, and all 73
  have `satisfaction` 0 (no returned item matched the expected company and period). By condition: R-LLM 15, R-CODE 29,
  R-ORACLE 29. They are the D-1 items routed to `detail` (12 per condition), S items in the search tool under R-CODE
  and R-ORACLE (17 each), and three R-LLM V1/V3 items that the router sent to search (12 + 3 = 15 under R-LLM).
- **Not affected:** the company outcomes (PE2 rates, H2a–H2d), the U items (H1a, H1b), E1-D and H5, E2 and E3.
- **Affected:** the stored control gate (see §4.2: 36/40 when the four blocks are counted as failures), the
  "both exact" rates and the period statements on S items.

Descriptive recount under the effective-filter reading: the 73 affected records lost their requested date filter
and carried N-BR, so they are counted as period `deviation-notified`. The frozen outputs and decisions are retained.
The flips in §4.2 are differences of the frozen stored tuple and were not recomputed under this reading.

| R-LLM measure | Frozen (stored state) | Recount (broadened = deviation) |
|---|---|---|
| V1 both exact | 40/40 | 39/40 |
| V2 both exact | 28/29 | 27/29 |
| V3 both exact | 39/40 | 35/40 |
| V4 both exact | 23/40 | 23/40 |
| V5 both exact | 18/24 | 17/24 |
| V0, CC, CP period exact (each) | 40/40 | 38/40 |
| S period exact | 40/40 | 38/40 |
| CC/CP control pass | 40/40 | 36/40 |

Under R-CODE and R-ORACLE, S period exact is 40/40 frozen and 21/40 in the recount.

## 5. Secondary analyses

### 5.1 S-1: secondary E1 analysis of company item blocks without a listed trigger collision

Fixed in F3 after sampling and trigger detection, and before the first LLM call of the run; not part of protocol v4.
Rule: exclude every company row that owns an item of the frozen trigger list (D-1). Rows 11, 12, 14, 15 → 4 companies,
41 items, 128 records removed; 36 companies and 347 items remain. Scored with the unchanged harness scorer.

| Hypothesis / endpoint | Primary (full sample) | S-1 |
|---|---|---|
| H1a raw intent `company`, scope-stated | 27/40 = 67.5 % (refuted) | 26/36 = 72.2 % (refuted) |
| H1b / PE1 | 29/40 = 72.5 % (undecided) | 26/36 = 72.2 % (undecided) |
| H2a | 0/65 records (supported) | 0/58 records (supported) |
| H2b | 37/37 (supported) | 35/35 (supported) |
| H2c | 20/37 = 54.1 % (undecided) | 18/35 = 51.4 % (undecided) |
| H2d | 19/19 records (supported) | 19/19 records (supported) |
| PE2 control pass (stored) | 40/40 | 36/36 |
| PE2 V4 non-exact | 17/40 | 17/36 |

The frozen primary verdicts and the PE2 control gate come from the full sample. S-1 describes company item blocks
without a collision on the F3 list; its contrasts with the full sample are descriptive, and it is not an estimate for
a corrected system. In S-1, PE1 has no `silent` outcome (26 `scope-stated`, 10 `no-answer`). The wrapper recorded
primary reproduction as true for run 1. It can write when that comparison is false or missing, and it records the raw
E1 hash without comparing it with an expected raw E1 digest (the recorded hash equals the F4 record's value).

### 5.2 Other checks
- **Stability:** V0 rerun under R-LLM with an empty router cache: raw route 40/40 and final tuple 40/40 agree.
- **Definition check** (V0 under R-CODE, supported phrases): no disagreement between the code's period table and the
  independent reference, as coded from the stored state (D-5).
- **QT (unchecked distinguishability, secondary):** Hit@1 23/30, Hit@5 29/30 end-to-end; the Hit@1 indicators of
  `direct-applied` and `direct-none` agreed on all 30 QT; final tool `search` 28, `detail` 2.

## 6. Observations (not hypotheses; reported as found)

### 6.1 O-1: company names collide with the detail keyword rule
Two sampled companies have short names that start with "Kim-". The frozen `DETAIL_RE` has a word boundary only at the
start, so "kim" matches the name. In every condition (R-LLM, R-CODE, R-ORACLE) the production `detail_switch` then sends
company and search questions about these companies to the detail tool. For the 14 listed items: final intent
`detail` in all records; company outcome `exact` in all of them (the ticker is set from the name before the switch).
The frozen scorer assigned period `exact` to 36 listed records and `silent` to eight U records; the 36 `exact` records
carried N-BR after the search broadened beyond the requested period (D-5). No ticker and no `BRIEF_RE` collision
occurred in this sample.

### 6.2 The number word "otuz" is missing
The six companies with the phrase "son otuz günde" (V5 of S-30D) get the company tool's 12-month window
(`scope-stated`) in all conditions, because the number table has no "otuz". This was known before the run.

### 6.3 Search template under R-LLM
Under R-LLM, 38/40 S items ("… ile ilgili bildirimleri") reached the company tool, which queries by company and date;
the topic word is not a filter there. Two reached `detail` (the D-1 companies) and broadened beyond the requested date.
The topic constraint is not scored by the protocol; this is exploratory.

### 6.4 Channel difference (H5)
In all 15 E1-D cases the search had to broaden (by design: the chosen day has no disclosure of the company). These 15
`detail` cases used stub card extraction as specified in §4.5 of the protocol. The panel showed the broadening notice
15/15 (period `deviation-notified`); the CLI channel showed it 0/15 (period `silent`). The notice difference follows the
`sources` check in `agent.py` (lines 726–727 and 750–756 at `64044f7f`).

## 7. Deviation log

| ID | When (+03) | What | Handling |
|---|---|---|---|
| D-1 | 11:04 | 14 rendered E1 items fire `DETAIL_RE` through company names ("kim"); the fixed template parts are clean (125/125 renders) | items kept; primary unchanged; S-1 and O-1 fixed in F3 |
| D-2 | 11:04 | `env.hardware` is null: the runner PATH lacks `/usr/sbin` (harness metadata defect) | not fixed; hardware self-attested |
| D-3 | F3 | protocol §4.5 says that R-CODE holds the tool fixed; for D-1 items only the raw intent is fixed | for the affected R-CODE and R-ORACLE contrasts, T denotes the raw intent; the final intent is reported from the executed route |
| D-4 | 11:23 | `share/items_e1.jsonl` has no company id (duplicate key `company` in `score.py` lines 213–217); `metrics.json` not affected | not fixed; company-level counts from O-1 |
| D-5 | audit | the applied period is taken from the final graph state (§2.2), which does not show a broadened search; 73 records coded `exact` carry N-BR | frozen values kept; descriptive recount in §4.5 |
| D-6 | audit | the scorer does not publish the QT E3 diagnostics or the count of questions excluded from `s2` (protocol §6.3) | reporting gap; PE4/H4 not affected |
| P-1 | 11:06 | Claude's diagnostic import wrote `harness/e2e/__pycache__` | removed 11:26; harness sha unchanged |
| P-2 | ~10:58 | Claude ran one metadata-only check on the operational data folder | no content read |
| P-3 | writing | the writer used 10 synthetic question pairs from Claude (invented companies) as method training | these examples may have influenced phrasing |
| P-4 | writing | the questions file copy lost its first line before any writing | copy verified identical to the 30-ref template before writing |
| P-5 | before F4 | a JSON syntax error was corrected | final file passed the format check before F4 |
| P-6 | before F4 | a TextEdit duplicate was deleted; whether it equalled the final file was not stated | the frozen file is the checked and hashed one |
| P-7 | 12:50 (reported) | post-run process note: shutdown (battery) and clearance of the session scratch folder were reported after run-e2; at 17:38 Claude observed that the scratch folder no longer held the earlier files | backup timing and completeness at shutdown were not independently verified; all five anonymised share files and all freeze records passed hash verification at the re-check |

The one harness fix allowed per set (§12) was not used. The system was not changed.

## 8. Threats to validity and limits (protocol §13, with what this run adds)

- **One author, who owns the system:** Feyza owns the system and wrote the E2 questions and the U/A/X codes; Claude
  worked on the system as technical lead and wrote the protocol, the harness and this analysis. Nobody independent of
  the system took part in the run; the audit was independent of the run.
- **Questions written with the vendor description available:** the E2/E3 results are conditional on such questions.
- **Small n, company-weighted:** 40 companies in E1, 30 targets in E2, 15 U questions in PE3/PE4. Wilson half-widths
  reach ±17 points near 50 %.
- **E2 frame and exclusions** (§5.1): 1308 indexed disclosures; 980 eligible before exclusions; 267 ids from earlier
  question sets given and found among the disclosure rows of the data copy; 417 further indexed disclosures in their
  ±30-day same-company families; 450 eligible after exclusions; 397 in the frame (67 companies) after the rule of at
  least two other indexed disclosures with text. The counters have different scopes: the 267 ids were found among all
  disclosure rows (not only indexed or eligible ones); the 417 are further indexed disclosures in the families of those
  ids, excluding the ids themselves; the 530 is the drop in the eligible pool (980 − 450). The share outputs do not
  split the 530 by source list. The frozen F3 record gives aggregate counts only. The exclusion files passed
  to `sample` were the earlier search-question files and the Set B, C and D files (operator instructions, step 3); according
  to the internal session handoff record (§7, item 4), raw id lists for Set A and the injection set were not found and were not
  passed. The supplied evidence does not establish which list contributed which ids. Disclosures without a vendor
  record (about 1 in 6) are outside the frame.
- **Measure definitions:** period coding from the stored state (D-5); H1a's wording did not anticipate answers without
  a list (§4.1); H2a/H2d count variant records.
- **One run, past reference date** (`D_ref` = 2026-11-23); LLM non-determinism is measured only by the 40 stability
  reruns.
- **Synthetic removal** in E3; no threshold claim.
- **Self-attested timestamps;** no external time anchor.

## 9. What the results mean for financial NLP

Each point gives the measured result first; the sentence marked *Interpretation* is not a measured claim.

1. **Unsupported periods.** In the 40 R-LLM unsupported-period items, no answer carried a period-deviation notice;
   27 were `scope-stated`, 11 `no-answer` and 2 `silent`. *Interpretation:* a reader who does not notice the default
   window label may take an answer for the asked period.
2. **Names and tickers.** For the sampled G4 names, 0/65 V2/V3 records had a non-exact company outcome under R-CODE.
   Among the 37 eligible lower-case ticker cases, 37/37 were non-exact under R-CODE and 20/37 were exact under R-LLM;
   most non-exact R-LLM outcomes were explicit "no ticker found" answers, and one applied another ticker.
   *Interpretation:* under a null raw route, company resolution held for the sampled G4 V2/V3 records and failed for
   the 37 eligible V4 records.
3. **Keyword rules and entity names.** In this run, two sampled names matched the detail-rule prefix, affecting 14
   rendered items. *Interpretation:* routing rules on surface strings can collide with company names.
4. **Channels.** For the 15 broadened detail cases, the notice appeared in the panel on every case and in the CLI on
   none. *Interpretation:* for these 15 broadened detail cases, the visible date-broadening notice differed between the
   panel and the CLI.
5. **Document identity.** Five of the 15 A/X cards differed from the selected target (A 3/11, X 2/4); none of the U
   cards did. The tool has no document-identity warning. *Interpretation:* a reader could attribute a detail to the
   pre-selected disclosure when the card refers to a different one.
6. **Scores after removal.** In the synthetic, pre-selected setting, top-1 rerank scores separated target-present from
   target-removed instances (AUROC 0.973). *Interpretation:* this does not give an abstention threshold for real
   questions.

## 10. Not in this study (future work, §14)
- Prospective questions written by analysts who never saw the target.
- An independently verified set of unanswerable questions.
- A second annotator for target uniqueness.
- An effect-based period outcome (applied retrieval filter) next to the state-based one.
- An external time anchor for the freeze records.

## Appendix A: files
- Share copy (local, not published): (`items_e1.jsonl` `7ef57d34…`, `items_e2.jsonl` `85864ad5…`,
  `manifest_f3.json` `3a933f26…`, `metrics.json` `663323a4…`, `metrics_e1_sensitivity.json` `0e0d04d0…`)
- Freeze records: F1 `4cc67ae3…`, F2 `67b23e95…`, F3 `8f4e82c4…`, F4 `38e4a8da…`
- F3 evidence (synthetic validation of the S-1 tools): `KAP_E2E_F3_evidence_2026-11-30.tar.gz` `9554a4c5…`
- Analysis tools (read-only, local): `sensitivity_e1.py` `d88bd657…`, `list_trigger_items.py`
  `e0424d76…`, `check_questions_format.py` `e19b3a00…`
- Report version 1: `KAP_E2E_REPORT_2026-11-30.md` `0badd57d…`; audit record:
  `29ef96e4…`
- Report version 2: `KAP_E2E_REPORT_v2_2026-11-30.md` `ec1229e5…`; re-check record:
  `1f9b58a2…`
- Report version 3: `KAP_E2E_REPORT_v3_2026-11-30.md` `ce3d279e…`, with its number check
  `KAP_E2E_REPORT_v3_evidence_2026-11-30.tar.gz` `59f7ea2b…`
- Number check of this version: `KAP_E2E_REPORT_v4_evidence_2026-11-30.tar.gz`. (1) Claims: each is a string computed
  from the share files (and, where stated, the F3/F4 records) in the report's format with its row or sentence context,
  and must occur in the report (whitespace collapsed, bold removed); the verdicts must sit in the right subsection of §3.
  (2) Mutation test: every number written in digits in §3–§6, §8 and §9 is changed one at a time; each change must be
  detected or the number must belong to a documented non-data class (heading, list or section number, identifier,
  protocol threshold or constant, code line); all non-data cases are listed and were reviewed by hand. **Not covered
  by the mutation test:** numbers written as words ("one", "two", …) and digits outside those sections (header, §1–§2,
  §7, §10, appendices); these are checked only where a claim covers them. The version 2 check compared structured
  values only with constants in the script; that weakness is the reason for the version 3 check.

## Appendix B: changes

### B.1 From version 1 to version 2 (complete list)
1. Header and status: version, audit reference, v1 kept; "frozen results are unchanged" paragraph.
2. §1: "under which route condition" instead of "in which layer"; wording only.
3. §2: share copy marked read-only; order of events extended (run-e2 end, audit); blinding paragraph mentions the
   audit's reproduction.
4. §3: decision rules stated; Wilson intervals removed for H2a and H2d (record-level counts); H3 scope "as scored".
5. §3.3, §4.1: H1a described by raw intent; the cause of the 11 `no-answer` cases narrowed to "one way".
6. §4.2: control gate with the D-5 recount; the claim "no answer with another company's ticker" withdrawn and
   corrected; flip wording; H2c wording; S-1 subgroup denominator added.
7. §4.3: PE3 wording without "easier"; missing descriptions and truncation added; overlap split into U and all QD.
8. §4.4: pre-selection added as limit 1; counter label corrected; exact score ranges; risk definition.
9. New §4.5 (D-5) with the descriptive recount; new D-6 and P-7; D-3, P-3, P-4, P-5 reworded.
10. §5.1: S-1 timing (after trigger detection, before the first LLM call) and the wrapper guard; §5.2: QT stated as
    Hit@1 indicators; definition check marked as coded from the stored state.
11. §6.1, §6.3, §6.4: period coding of listed records; 38/40 S items; stub extraction and code lines for H5.
12. §8: exclusion counts and the conditional wording; §9: measured result first, interpretation marked.
13. §10: an effect-based period outcome added as future work. Appendix A: v1, audit and number-check files added.
    Appendices B and C new.
14. Editorial changes without new content: the "does not claim" list in §1 joined into one sentence; §2 environment
    sentence reworded; §4.2 heading "V4 denominators (four, by design)" and a shorter reconciliation sentence; §4.4
    secondary-analysis line rewrapped; §6.1 closing sentence on keyword rules removed (its content moved to §9.3);
    §6.3 heading "Search template under R-LLM".
The full line diff can be reproduced from the two frozen files.

### B.2 From version 2 to version 3 (after the re-check)
1. Header and status: version 3, re-check reference, v1 and v2 kept.
2. §4.2: 40/40 labelled the frozen primary gate and 36/40 a sensitivity check, distinct from S-1's 36/36; the V4
   company-tool record narrowed to "no recognised HTTP(S) link" (zero SQL rows not visible in the share files).
3. §4.4: the unpublished score-or-empty statistic stated (zero empty pairs in this run).
4. §4.5: classification of D-5 reworded (final-state reading of §2.2; the returned-item clause and §4.6 expose the
   gap); recount labelled "effective-filter reading"; flips not recomputed.
5. §5.1: the wrapper records the raw E1 hash without comparing it with an expected digest.
6. §7: P-7 marked as reported, with what Claude observed and what was not verified.
7. §8: exclusion sources narrowed: aggregate counts only; source of the Set A / injection statement corrected (the
   internal session handoff record, not F3); 267 and 417 are not parts of the 530.
8. §9: interpretations 2 and 4 narrowed to the measured scope.
9. Appendix A: version 2, re-check and the new number check; Appendices B, C, D updated or added.
### B.3 From version 3 to version 4 (after the third check)
1. Header and status: version 4 (final), third check, v3 kept.
2. §8: the scopes of the exclusion counters separated (267 among all disclosure rows; 417 indexed family records;
   530 the drop in the eligible pool).
3. Appendix A: version 3 files added; the number check described exactly, including what the mutation test does not
   cover; Appendix D row R0 reworded to match; Appendix E added.

No frozen number or verdict changed between any two versions.

## Appendix C: decision on each finding of the first audit

| Audit item | Audit | Decision | Where |
|---|---|---|---|
| A1, A3, B1, B3, C1, C2, D1, D3, E2, E3 | PASS | no change needed; B1 and E3 wording sharpened | §3.2, §5.1 |
| A2 numbers (overlap ranges, V3 flips, counter label) | FAIL | accepted | §4.2, §4.3, §4.4 |
| B2 H1a mechanism, raw intent | FAIL | accepted | §3.3, §4.1 |
| C3 wrong-ticker claim | FAIL | accepted and extended: the company query used another ticker; no recognised link in the response | §4.2 |
| D2 PE4 pre-selection | FAIL | accepted | §4.4 |
| E1 wrapper guard | FAIL | accepted: false/missing comparison and unchecked raw E1 hash disclosed; no effect on run 1 | §5.1 |
| E4 deviation wording | FAIL | accepted | §7 |
| F1, F2 overreach in §4.3, §8, §9 | FAIL | accepted in part: measured result first; one marked interpretation sentence kept per point, narrowed after the re-check | §4.3, §8, §9 |
| F3 "easier" | FAIL | accepted | §4.3 |
| High: period coding of broadened searches | finding | accepted: the frozen state-based implementation misses the effective retrieval scope after broadening (D-5); frozen values kept, recount added | §4.5 |
| High: Wilson for variant records | finding | accepted | §3 |
| High: outcome-to-mechanism leaps | finding | accepted | §4.2, §9 |
| Medium: selection, overlap, exclusion counts, QT E3/s2, H3 scope | finding | accepted | §4.3, §8, D-6, §3.4 |
| Low: labels, E1-D stub, QT Hit@1 wording, empty-pair branch | finding | accepted; the scorer does not publish a separate score-or-empty statistic, and this run had zero empty pairs | §4.4, §6.4, §5.2 |

## Appendix D: decision on each item of the re-check of version 2

| Item | Re-check | Decision | Where |
|---|---|---|---|
| R0 number check | FAIL: structured values were compared with constants in the script, not with the report; two in-memory mutations were not detected | accepted; new check: every claim is a computed string with context that must occur in the report; digit-written numbers in §3–§6, §8, §9 are mutated one at a time; uncovered numbers are listed; scope limits stated in Appendix A | Appendix A, v3 and v4 evidence |
| R1 D-5 classification | FAIL | accepted: final-state reading; the returned-item clause and §4.6 expose the gap | §4.5, Appendix C |
| R2 V4 ticker | FAIL (inference PASS) | accepted: "no recognised HTTP(S) link"; zero rows not visible | §4.2 |
| R3 interpretations 2 and 4 | FAIL | accepted | §9 |
| R4 Appendix C | FAIL | accepted: C3, D-5, E1 (raw hash), empty-pair rows updated | Appendix C |
| R5 new text | FAIL: source of the Set A / injection statement; P-7 not verifiable | accepted; source corrected to the internal session handoff record; P-7 marked as reported | §8, §7 |
| R6 changes outside Appendix B | FAIL: list incomplete; no frozen number or verdict changed | accepted; complete list in B.1 and B.2 | Appendix B |

## Appendix E: decision on the third check (version 3)

| Finding | Decision | Where |
|---|---|---|
| §8 exclusion counters described as counts over the index; the 267 ids were found among the disclosure rows, the 417 family records were counted in the index, the 530 is the drop in the eligible pool | accepted (confirmed in `design.e2_frame`: `excluded_ids_found` uses all disclosure rows, `excluded_family` the indexed rows minus the ids) | §8 |
| Mutation scope overstated: number words ("one" → "two" in §9) and digits outside the tested sections ("73" → "74" in §7) were not detected | accepted; the scope is stated exactly in Appendix A; Appendix A also no longer says that claims are mutated (numbers are) | Appendix A, Appendix D |
| Confirmations: hashes matched; 146/146 claims and the archived output reproduced byte for byte; the AUROC, 36/40 and verdict-placement mutations that the version 2 check missed were detected; no frozen result or verdict changed from v2 to v3 | noted | — |
