# Runbook: operating the system

Who runs what: I run everything that touches Matriks data or takes long, on my own machine; code changes arrive as pull requests with CI (`ruff check .`, `pytest -q`, `python main.py verify-results`, and `python main.py layer-attribution`).
The launchd template targets a separate deploy clone on `main` (`deploy/com.feyza.kap-daily.plist`). The original deployment used version 1 under `scripts/`. The instructions below describe the current package. The installed deploy version and live behavior of Collection Health have not been verified.

## Nightly (automatic)

Before loading the version 2 job, copy `deploy/com.feyza.kap-daily.plist` to `~/Library/LaunchAgents/`. In that copy, replace every `/Users/YOUR_USERNAME` with your absolute home directory. Check the deploy clone and log paths, then run `plutil -lint ~/Library/LaunchAgents/com.feyza.kap-daily.plist`.

- At 23:43, launchd (`com.feyza.kap-daily`) runs `.venv/bin/python main.py nightly` in the deploy clone. For a deployment with Collection Health, only collector `OK` starts a new morning list.
- `OK` sends counts and permits the morning stage to report its result. `PARTIAL` signals confirmed progress in an incomplete run. `FAILED` signals a failure, a corrupt/unreadable marker (`MarkerCorrupt`, never treated as `SKIPPED`), or the absence of a recognized collector result. Both stop the morning stage and use fixed phone text. Read the local `data/daily.log` for details. `SKIPPED` means the daily pull guard already recorded a pull. `PRE_PULL_LOCK` (`4`) retries DuckDB lock contention; `PULL_BUSY` (`5`) stops without retry when another pull already holds `pull.lock`.
- A successful zero-result news search requires an error-free response with a valid query ID and an explicit `messageCount=0`. Pagination checks page sizes and distinct IDs before date filtering. A short final page is valid when its size matches the remaining count. Missing, malformed or duplicate results and the search cap prevent `OK`. Valid records already written are kept. These checks measure the advertised response, whose coverage of the vendor's full data universe is unverified.
- Structured rows must supply the fields the collector writes. The live Matriks response schema and the meaning of null in an FX-to-TRY correction are UNVERIFIED. For example, if a TRY replacement supplies a null exchange rate where a rate was stored, the collector keeps the prior row and reports incomplete collection. Only a later complete replacement can update that row automatically. A disclosure needs a usable parsed form. The collector rejects a replacement that drops populated fields and keeps the prior row.
- Needs: Mac awake or waking (launchd runs a missed job at wake), network, **Ollama running**, and an existing `data/kap.duckdb`.
- **The database is created once, explicitly:** `.venv/bin/python main.py init-db` builds the full four-table operational schema (`new_business`, `disclosures`, `daily_bars`, `symbol_sectors`) from `schema.sql` (refuses when `data/kap.duckdb` or `data/kap.duckdb.wal` exists; never overwrites; allowed during maintenance because it is publish-only). `main.py init-db --check` checks `CORE_TABLES` (`new_business`, `disclosures`) and reports `database ok`, `database empty` (initialized, no rows yet: valid), `database missing`, `database uninitialized` (a DuckDB file without the core KAP tables), `database unreadable`, `database replaced`, or `database locked`, with counts only, plus `maintenance=on|off`, any leftover `*.wal.guard-*` filenames, and the canonical path when it differs from the given path. Writers canonicalize the path, coordinate through `kap.duckdb.coord` / `kap.duckdb.maintenance`, guard any existing `.wal` with a hard link, and verify exact inode ownership before any pull is claimed.
- The Matriks base URLs (`MATRIKS_NB_API`, `MATRIKS_NEWS_API`, in `.env` or the environment) are read in one place (`kap_triage/collect/matriks.py`) after `.env` is loaded, so a collector run by hand and one started by the nightly job call the same hosts, and the nightly network check waits for those hosts. A value that is not an `https://` URL with a host stops the run before the database is opened.
- `main.py nightly` takes no options: `--help` prints the help and stops, and any other option (including `--sample`) is refused before any network or database access.
- Nothing else may touch the DB between 23:40 and 23:50; the panel answers 503 on the pages that read it.

### If an alert says PARTIAL or FAILED

| Finding in `data/daily.log` | First check |
|---|---|
| collector PARTIAL or FAILED, incomplete vendor response | Check the local diagnostics. The guard stays claimed after a request. Wait for the next scheduled pull. |
| collector FAILED, DB lock | The lock retry entry identifies the holder when available. Close the panel or notebook holding `data/kap.duckdb`. The next night fills the gap. Only real lock contention is retried (collector exit code 4, `PRE_PULL_LOCK`). |
| collector FAILED, `another pull is running` (exit 5, `PULL_BUSY`) | Another process holds `data/pull.lock` for an in-flight vendor pull. Nightly does not retry because that pull has already claimed the day. Wait for the active pull to finish; never delete `pull.lock`. |
| FAILED, `MarkerCorrupt` / corrupt `last_pull.txt` | `last_pull.txt` is unreadable, empty, garbled, or has a malformed kind token (valid tokens match `^[a-z][a-z0-9_]*$`, including historical kinds like `capital` or `fdv`); the guard fails closed and nightly sends `FAILED` (never `SKIPPED`). Inspect `data/pull_log.txt` to see whether today's pull already ran; only if you are sure no pull ran today, delete `data/last_pull.txt` consciously before retrying. |
| FAILED, `database missing` / `uninitialized` / `unreadable` | No pull was claimed. Check `KAP_DATA_DIR` and that the deploy clone's `data/` link points to the real folder (`main.py init-db --check`). Create a database only for a genuinely new installation (`main.py init-db`); restore a damaged one from a copy under maintenance mode. A `kap.duckdb.wal` without its database may hold committed writes: restore the database file it belongs to, do not delete it. If `database uninitialized` appears for a database that worked before, it may have vanished while being opened and been recreated blank (Linux can report this as `uninitialized` rather than `replaced`): do not delete it or any `*.wal.guard-*` file; move it away only after following the guard recovery steps below. |
| FAILED, `database maintenance` | Maintenance mode is active (`kap.duckdb.maintenance`). No pull was claimed and no network check ran. Finish the database change, verify with `main.py init-db --check`, and run `main.py db-maintenance off`. |
| FAILED, `database replaced` | The database or `data/` link changed while being opened; no pull was claimed and nothing was written to the replaced target. Inspect the folder with `main.py init-db --check` before retrying. If a blank `kap.duckdb` appeared after a vanish race, do not delete any `*.wal.guard-*` file; follow the guard recovery steps below. |
| FAILED, `this process already has the database open` | A process tried to open a writer while it already held an open descriptor to the same `kap.duckdb` (forbidden so descriptor-based ABA checks stay exact and POSIX locks are never dropped). Close the prior connection or run the writer in a separate process. |
| FAILED, `MATRIKS_..._API must be an https:// URL` / `is not a valid URL` | Fix the base URL in `.env`; no request was sent. |
| FAILED, `KAP_DATA_DIR from .env ... differs` | Set `KAP_DATA_DIR` in the environment that starts the job (launchd plist), not in `.env`; no pull was claimed. |
| collector FAILED, network | the Mac woke without network; the next night fills the gap. |
| collector FAILED, `KAP_TOKEN is missing` | `.env` is missing in the deploy clone. |
| morning FAILED, `ModuleNotFoundError` | the deploy venv is missing a package: see "After every merge". Then rebuild the day by hand (below). |
| morning list with `run_errors>0` | Ollama was not running; start it and rebuild the day. |

Rebuild one day's morning list by hand (after 23:50; no alert is sent):
```
.venv/bin/python -m kap_triage.analysis.morning --date YYYY-MM-DD
```

**Desk e-mails (07:30, weekdays, Phase 8F.1 synthetic draft):** the n8n workflow "KAP masa yönlendirme" requests each explicit calendar date (`GET /api/v1/desks/<day>`, never `latest`, reporting `missing` on 404 rather than resending an earlier day) and delivers to each sector desk in Mailpit (`http://127.0.0.1:8025`). Export `n8n/desk_routing.json` (`active: false`) stays inactive for live use until collection verification (8F.2) and duplicate protection (8F.3) are added (`docs/n8n_guide.md`). The e-mails are built from the saved list before any analyst review: they carry the "KONTROL ET" flags, and a confirm or reject in the panel does not change them ([architecture](architecture.md#6-analyst-review-what-a-decision-changes)). Needs Docker running with the three services (`docker compose up -d`). If no e-mails came, n8n → Executions shows the failed node. To test one day manually, call the workflow's webhook with `curl 'http://127.0.0.1:5678/webhook/desk-routing?day=YYYY-MM-DD'`. Setup: `docs/n8n_guide.md`.

**On-demand desk e-mail with approval** — Install the pinned SMTP MCP package with `cd mcp/smtp && npm ci --ignore-scripts` (Node ≥ 22), then return to the repository root. With Mailpit running, use `python main.py mail --send --day YYYY-MM-DD` to list the desks. Add `--desk NAME` to queue a preview. Open `http://127.0.0.1:8765/onay` to approve or reject it. Approval starts delivery to the configured local mailbox. Use `python main.py mail --check` to check the SMTP setup without reading disclosure data.

## Changing the database (mandatory procedure)

Any move, deletion, restore, or `data/` symlink retarget MUST follow this sequence so cooperating writers cannot overlap with the change:

1. Pause the launchd job:
   ```
   launchctl bootout gui/$(id -u)/com.feyza.kap-daily
   ```
2. Stop the panel, notebooks, and any other database tools holding `data/kap.duckdb`.
3. Enable maintenance mode (waits up to 120 s for cooperating writers, writes `kap.duckdb.maintenance`, and probes for non-cooperating writers):
   ```
   .venv/bin/python main.py db-maintenance on
   ```
   Every call probes again, including a retry while the marker already exists. If it exits non-zero reporting an external PID, stop that process and run `on` again; no option overrides an identified writer. If it reports that the probe was **inconclusive** (DuckDB could not open the file for another reason, for example a damaged database, or gave an error this code does not recognise), check that nothing has the file open (`lsof data/kap.duckdb`); only when the database itself is damaged and no process holds it, run `.venv/bin/python main.py db-maintenance on --allow-unprobed`, which proceeds with a warning.
4. Move, restore, or retarget `kap.duckdb` or the `data/` symlink. If retargeting to a new folder, fully prepare the new folder (database present and verified) before switching the link.
5. Check the database state:
   ```
   .venv/bin/python main.py init-db --check
   ```
6. Disable maintenance mode (verifies the database is `ok` or `empty` with no orphan WAL before removing the marker):
   ```
   .venv/bin/python main.py db-maintenance off
   ```
   After retargeting a symlink to a new folder, also clear the old folder's marker with `--previous OLD_DIR` (or remove `OLD_DIR/kap.duckdb.maintenance` directly).
7. Resume the launchd job (next morning, alone):
   ```
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.feyza.kap-daily.plist
   ```

### Recovering from a kept `*.wal.guard-*` file

If a vanish race occurs while a live WAL is present, `open_writer` rejects the open and leaves the committed WAL hard-linked at `kap.duckdb.wal.guard-<pid>-<hex>` (never auto-deleted) alongside any blank `kap.duckdb` created by DuckDB. Always verify recovery on a scratch copy before touching `data/`:

1. Pause the job and enable maintenance:
   ```
   .venv/bin/python main.py db-maintenance on
   ```
2. Copy the moved original database and the guard file into an empty scratch folder as `kap.duckdb` and `kap.duckdb.wal`:
   ```
   mkdir -p /tmp/kap-wal-recovery
   cp /path/to/original/kap.duckdb /tmp/kap-wal-recovery/kap.duckdb
   cp data/kap.duckdb.wal.guard-<pid>-<hex> /tmp/kap-wal-recovery/kap.duckdb.wal
   ```
3. Verify the scratch copy read-only (row counts only, never contents):
   ```
   .venv/bin/python -c "import duckdb; con=duckdb.connect('/tmp/kap-wal-recovery/kap.duckdb', read_only=True); print({t: con.execute(f'SELECT count(*) FROM {t}').fetchone()[0] for t in ('new_business', 'disclosures')}); con.close()"
   ```
   Alternatively, run:
   ```
   KAP_DATA_DIR=/tmp/kap-wal-recovery .venv/bin/python main.py init-db --check
   ```
4. Only if the copy opens cleanly and the counts are plausible, install into `data/` (remove the blank file, move the original back, and hard-link the guard to `kap.duckdb.wal`):
   ```
   rm data/kap.duckdb
   mv /path/to/original/kap.duckdb data/kap.duckdb
   ln data/kap.duckdb.wal.guard-<pid>-<hex> data/kap.duckdb.wal
   ```
5. Verify the live database, then remove the guard file (and scratch copy) and disable maintenance:
   ```
   .venv/bin/python main.py init-db --check
   rm data/kap.duckdb.wal.guard-<pid>-<hex>
   .venv/bin/python main.py db-maintenance off
   ```

Evidence (architect's probe, 6 Dec 2026, DuckDB 2.0.0): a guard kept while another writer later checkpointed is truncated in place along with the WAL, and restoring it replayed nothing twice.

## After every merge to main (update the deploy clone)
```
git pull -q && .venv/bin/pip install -q -r requirements.txt && .venv/bin/pip install -q --no-deps -e .
.venv/bin/pytest -q
.venv/bin/python main.py verify-results
```
All tests must pass before the next night. Dry runs of the nightly path always use the deploy clone's Python.

## One-off pulls (each is that day's only pull; job paused; 18:00-23:30)
**Code guard (`kap_triage/collect/pull_guard.py`):** every pull takes an exclusive non-blocking `fcntl.flock` on `data/pull.lock` (separate from DuckDB, held until process exit) and atomically writes `data/last_pull.txt` (temp file + `fsync` + `os.replace` + dir `fsync`, followed by `fsync`ed `data/pull_log.txt`) before its first request. A second concurrent puller is refused immediately (`PULL_BUSY = 5` in collector; `"another pull is running"` in `prices`/`sectors`) with zero vendor requests. A corrupt or unreadable `data/last_pull.txt` fails closed (`MarkerCorrupt`), while well-formed historical kind tokens (`^[a-z][a-z0-9_]*$`, e.g., `capital`, `fdv`) remain valid (`SKIPPED` if dated today): inspect `data/pull_log.txt` and delete `data/last_pull.txt` consciously before retrying. `python -m kap_triage.collect.pull_guard` shows the last pull (and prints `corrupt` with non-zero exit if the marker is damaged).

- **Price resume guarantee (no exactly-once):** the collector is non-resumable; `prices --pull` remains resumable in one session, and `sectors --pull` may follow `prices` only after the price pull exits and releases `pull.lock`. Each price manifest line (`data/raw_bars/_manifest.jsonl`) is flushed and `fsync`ed before the next symbol is requested, so a crash between an HTTP request and its manifest line can cause **at most one repeated request** for that in-flight symbol on resume.
- **Rollback rule:** stop all pullers (`launchd` job and any manual `prices`/`sectors`/`collector` runs) before reverting code. Never reopen the daily pull quota by deleting `last_pull.txt`, `pull_log.txt`, or `_manifest.jsonl`, and never run old-protocol and new-protocol pullers side by side.
- Pause the nightly job for a planned one-off pull, and retain the marker after a partial or failed request until the next scheduled pull.

Pause / resume the nightly job:
```
launchctl bootout gui/$(id -u)/com.feyza.kap-daily                                   # pause
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.feyza.kap-daily.plist    # resume (next morning, ALONE: never inside a block of other commands)
launchctl list com.feyza.kap-daily                                                    # paused = "Could not find service"
```

### Price refresh and sector labels (same session)
```
.venv/bin/python -m kap_triage.collect.prices --pull --yes && .venv/bin/python -m kap_triage.collect.prices --load
.venv/bin/python -m kap_triage.collect.sectors --pull --yes && .venv/bin/python -m kap_triage.collect.sectors --load
```
`prices --plan` and `--pull` open DuckDB through `database.open_reader` and stop cleanly before `pull.lock`, `claim()`, or any HTTP request when `disclosures` is empty or the database is unavailable or in maintenance.
Then rebuild the clusters with k = number of sectors (`python -m kap_triage.assistant.clusters --build --k N`), run `--evaluate` once, and fill the desk map (`DESKS` in `kap_triage/web/panel.py`).

Finished one-off procedures (prod archive refresh, 10 Nov; capital-increase and stake pilots, 18-19 Nov; the forward-test scoring on 24 Nov) are recorded in `docs/PROJECT_NOTES.md` and the rule files; their scripts are in the development repository, not here ([`v1_to_v2_map.md`](v1_to_v2_map.md)).

## Search index
The nightly morning stage updates `data/rag_index.npz` (only new or changed texts are embedded). After a night that built no list (PARTIAL, FAILED, SKIPPED) or after a restore, search lags until the next good night; to catch up at once (job paused, panel stopped):
```
.venv/bin/python main.py index --build
```
The index does not record the embedding model, and it is written in place: never change the model without deleting the index first, and do not run a build while the panel serves searches (known_issues, pre-release audit findings).

## Daily use
```
.venv/bin/python main.py panel               # http://127.0.0.1:8765 = chat, /genel = overview, /days = morning lists; Ctrl+C to stop
.venv/bin/python main.py panel --sample      # the same panel on made-up data (sample/data/)
.venv/bin/python main.py panel --stats       # review decisions per flag type
.venv/bin/python main.py agent "Bugün neye bakmalıyım?"
```
Stop the panel before 23:40.

## Measurements
- Rule first (`docs/*_rule.md`, committed), then the run in my terminal, then the score. No scoring while a run is in progress; `INCOMPLETE` means wait.
- Paste only score lines (counts, ids, metrics). Files with amounts go to `/tmp` and are not pasted.
- Held-out sets that were not used: Set C questions + `data/rag_questions_neg.jsonl` (meant for cited answers with a stronger model).

## Backups
`~/kap-backups/`: gold sets, RAG questions. Refresh after every label or question change:
```
cp data/gold_set_c.jsonl data/rag_questions*.jsonl ~/kap-backups/
```

## Post-audit deployment checklist

Run these steps in order when landing `fix/post-audit-corrections` onto the production deploy clone. Passing them shows that the updated collection and database code works on the real installation; it does **not** make version 2 ready for live analyst use. The items marked *before live use* in [`known_issues.md`](known_issues.md#pre-release-audit-findings-6-dec-2026) (currency consistency, binding saved readings to their source text) are still open.

1. **Confirm Linux CI green before merging:** check `.github/workflows/tests.yml` on the PR and verify `ruff check .`, `pytest -q`, `python main.py verify-results` (`5 MATCH`), and the `layer-attribution` schema/count assertion (`set_c=100, set_d all=50 (R=38, U=12)`) all exit `0`.
2. **Update the deploy clone after merging to `main` and re-verify offline checks there:**
   ```
   git pull -q && .venv/bin/pip install -q -r requirements.txt && .venv/bin/pip install -q --no-deps -e .
   .venv/bin/pytest -q && .venv/bin/python main.py verify-results
   ```
   Expect full pytest green (`0` failures) and `5 MATCH`.
3. **Pause nightly, verify real DB state, and run a maintenance round-trip:**
   ```
   launchctl bootout gui/$(id -u)/com.feyza.kap-daily
   .venv/bin/python main.py init-db --check
   .venv/bin/python main.py db-maintenance on && .venv/bin/python main.py db-maintenance status && .venv/bin/python main.py db-maintenance off
   ```
   Expect `database ok`, `maintenance=off`, no leftover `*.wal.guard-*` files, and clean maintenance state transitions.
4. **Inspect the daily pull marker read-only:**
   ```
   .venv/bin/python -m kap_triage.collect.pull_guard
   ```
   Must not print `corrupt` or exit non-zero (well-formed historical kinds such as `capital` or `fdv` are valid and accepted).
5. **Run one supervised nightly (consumes that day's pull quota):**
   ```
   .venv/bin/python main.py nightly
   ```
   Check the alert status, `data/daily.log`, and `data/pull_log.txt` for expected single-pull recording.
6. **Resume the nightly launchd job alone on the next morning, only with the owner's explicit approval** (the morning list it builds is not yet cleared for live analyst use; see above):
   ```
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.feyza.kap-daily.plist
   ```

**Standing operational rules:**
- The maintenance procedure (`db-maintenance on` / `status` / `off` while paused) is mandatory before moving, restoring, or retargeting `kap.duckdb` or the `data/` link.
- Never delete `last_pull.txt`, `pull_log.txt`, or `raw_bars/_manifest.jsonl` to reopen a daily vendor quota.
- Never run old-protocol and new-protocol pullers side by side.
