# Reviewing this project in 10 minutes

For a grader or a company reviewer who has not seen the project. Everything below is in the repository; no licensed data is in it (`data/` is never committed, checked over the full git history).

## Minutes 0-3: what and why
1. Start with the [README](../README.md) for the problem, the limits of the vendor's structured record, and the test results (Set B failed, Set C passed). The walkthrough GIF and the two dark screenshots show the isolated synthetic presentation demo (`kap_triage.demo.app:app`): the Financial Overview and the SGL1 review example, among other screens. The local analyst panel can be tried on the sample data with `python main.py panel --sample`.
2. `docs/results.md`, first two sections: what Matriks gives vs what the system adds, and how to read the numbers (bounds, small sets, one annotator).

## Minutes 3-6: is it measured honestly?
3. `docs/results.md`, tables "Extraction" and "Security": Set B failed (4/100 silent), the fix was designed from its errors, Set C (unseen) passed (1/100, 95% upper bound 4.7%; recount it with `python main.py verify-results` from `evidence/set_c.jsonl`); the regex baseline gets 25/100; Set D results are recounted from `evidence/set_d.jsonl`; prompt injection is 9/18 → 0/18 from `evidence/injection_set_c.jsonl`; and Set D search is recounted from `evidence/rag_set_d.jsonl`. `python main.py verify-results` checks all five results. Rejected attempts are listed next to adopted ones.
4. Pick a rule file, for example `docs/fdv_pilot_rule.md` or `docs/source_sentence_rule.md`, and run `git log -- <file>`: the rule, the bar and the decision line come in one commit, the notes and the result in later ones (FDV: rule 19 Nov 02:27, freeze 16:19, result 17:07; source sentence: rule 20 Nov 02:19, result 02:42). Every pull request was squash-merged, so where a rule and its result were merged in the same pull request (for example `scope_guard_v3_rule.md`, `kap_kart_rule.md`, `demo_mode_rule.md`), `main` shows one commit for both. For those, the rule's own earlier commit is kept in the pull request of the private working repository (kap-kart rule 19 Nov 00:12, scope guard v3 rule 01:21, demo mode rule 18 Nov 21:03), and `docs/PROJECT_NOTES.md` has a dated "rule before code" entry for each.
5. `docs/known_issues.md`: what went wrong and what was done, including what an outside review found.

## Minutes 6-8: how it is built
6. `docs/architecture.md`: nightly path, analyst tools, where the LLM is used and where code decides.
7. `kap_triage/analysis/pipeline.py` (extraction, checks, defence and saved-run provenance) and `kap_triage/collect/pull_guard.py` (one vendor pull per day, enforced in code). The running system is the `kap_triage/` package in four folders (`collect`, `analysis`, `assistant`, `web`) with one entry point, `main.py`; README, "The code", gives the reading order. Version 1 kept the same code in one `scripts/` folder; [`v1_to_v2_map.md`](v1_to_v2_map.md) says where each file went. CI runs `ruff check .`, `pytest -q` and `python main.py verify-results` on every pull request (`.github/workflows/tests.yml`). `tests/test_sample_data.py` runs the real nightly chain (extraction with postprocessing, code checks, vendor cross-check, two readings, source-sentence judge, importance, morning list) on the made-up sample data, with only the model replaced by pre-written answers, then reads the result through the panel and the agent. To click through the panel yourself: `.venv/bin/python main.py panel --sample`, then open `http://127.0.0.1:8765/genel` (made-up data; setup and a 10-minute tour in `sample/README.md`). On-demand desk e-mails appear at `http://127.0.0.1:8765/onay`; their LangGraph checkpoints use SqliteSaver.

## Minutes 8-10: try it without our data
8. README, "Check the claims in 2 minutes": recount the five frozen results, inspect reason-code contributions with `python main.py layer-attribution`, and run the tests. These checks use public evidence and mocks. See the [attribution method](metrics_faq.md#retrospective-layer-attribution).
9. `/kart` in the panel (or `python main.py kart text.txt`): paste a public KAP "Yeni İş İlişkisi" text and get the same card the nightly job builds, on your own computer (needs Ollama). Four made-up trap examples are in `sample/kart/`.

## What is not claimed
- No user or time study; analyst time saved is not measured, so no reduction in workload is claimed.
- A single-user research prototype, not a production system. The nightly job is version 1 and is not running as of 30 Nov 2026; version 2 was checked on the sample data and, by the author, on a copy of the real data.
- One person labeled all gold data; the development Set A has no full gold set (12 adjudicated cases, the Matriks record for the rest). Held-out sets are new disclosures, not new companies.
- The rerank's search result (17/20 at rank 1) is measured on the 20 questions it was chosen on, not on an independent held-out set.
- The nightly morning list, the desk e-mails and the MCP tools do not apply analyst decisions ([architecture](architecture.md#6-analyst-review-what-a-decision-changes)).
- The importance score did not beat sorting by amount; the live order is a simple, measured rule.
- The forward test (lists sealed each night before prices exist) was shortened to end with 20 Nov and scored once on 24 Nov (rule Notes 7-9): seals intact, 3 look-first and 3 other items, so the decision is `TOO_FEW` (the bar needs 4 per group). It shows that sealing, the later price pull and the one-time scoring work end to end; it is not a trading claim.
- Running the full system on licensed data requires a Matriks token. The local analyst panel also runs on sample data. The separate v2 presentation demo uses only synthetic data ([`demo_release.md`](demo_release.md): how it is built and verified, and its limits), and the archived v1 screenshots show the older panel with licensed values masked.
