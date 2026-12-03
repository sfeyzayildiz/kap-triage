# Public synthetic demo: build, verification and limits

For readers who want to run, host or check the presentation demo. The demo is a separate, read-only app (`kap_triage.demo.app:app`). It never imports the local analyst panel (`kap_triage.web.app`), has no database, makes no network calls and runs no model.

## What it serves
- One versioned fixture, `kap_triage/demo/fixtures/v1.json`: 57 synthetic disclosures, 35 days, 12 fictional companies and 8 prepared scenarios. It is validated at startup; an invalid fixture stops the app.
- `python scripts/export_demo_fixture.py --out <file>` rebuilds the fixture from the sample-data builder in a fresh temporary directory (no `data/`, no network). The output is byte-identical to the tracked file (sha256 `2fc7ee2aecb892f657a9ca12e4801f1993689dbc4fa4b3e99b7e4f15397075d8`).
- Pages: `/genel`, `/days`, `/day/<day>`, `/arastirma`, `/kart`, `/guvenilirlik`, `/sistem`, the theme switch (`POST /tema`) and `/healthz`. The research page shows the prepared scenarios and a word search over the synthetic disclosures (at most 5 results). The text-analysis page answers only for the prepared scenarios: a pasted text that matches none gets a "not found" card.
- The reliability page (`/guvenilirlik`) is rendered from the same data module as the local panel's (`kap_triage/web/reliability_data.py`), so it quotes the same numbers as [`results.md`](results.md). The system page (`/sistem`) is built from the fixture.

## Run it locally
From the repository root, with Python 3.12, `fastapi==0.160.0` and `uvicorn==0.37.0`:

```sh
python -m uvicorn kap_triage.demo.app:app --host 127.0.0.1 --port 8765 --no-access-log
# open http://127.0.0.1:8765/genel
```

Without configuration the app answers only the Host names `127.0.0.1` and `localhost` (any port) and `testserver` (the name the test client uses), and form posts over HTTP are accepted only from the same loopback origin. On loopback HTTP the theme cookie is `kap_demo_theme_local`, without `Secure` and the `__Host-` prefix, because browsers drop those on a non-HTTPS origin; public mode never reads or sets it.

## Hosting settings
| Setting | Meaning |
|---|---|
| `KAP_DEMO_PUBLIC=1` | public mode; the container always sets it |
| `KAP_DEMO_ALLOWED_HOSTS` | comma-separated Host names to answer, for example `demo.example.org` |
| `KAP_DEMO_ALLOWED_ORIGINS` | comma-separated HTTPS origins allowed to post forms; each must be `https://` plus an allowed Host |
| `PORT` | listening port (the container refuses to start without it) |

In public mode the app refuses to start without both allowlists, or with an origin that is not HTTPS or does not match an allowed Host ("fail closed").

Request handling:

| Case | Answer |
|---|---|
| Host header not allowed | **403** |
| Form post without an allowed origin (checked before the body is read) | 403 |
| Query string over 2 KiB | 414 |
| Request body over 16 KiB | 413 |
| A body that is not a plain form (`application/x-www-form-urlencoded`), or is compressed | 415 |
| Malformed, duplicate or unknown input; more than 16 form fields; text over 1,200 characters | 400 |
| More than 16 concurrent page requests or 8 concurrent posts (per worker) | 503 |

Every response, including errors, carries a strict Content-Security-Policy (no scripts; only the demo stylesheet, by hash), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff` and `Referrer-Policy: strict-origin`. Over HTTPS the theme cookie is `__Host-kap_demo_theme`: `Secure`, `HttpOnly` and `SameSite=Strict`. The app logs and stores no user input. Run Uvicorn with `--no-access-log`, and keep query strings out of any reverse-proxy logs.

## Reproducible wheel and container
- `deploy/demo/build.py` stages an allowlist of 11 package files plus `LICENSE`, builds the wheel offline and audits its contents and metadata (dependencies exactly `fastapi==0.160.0` and `uvicorn==0.37.0`). It checks that setuptools is version 84.2.1.
- Build it with a fixed timestamp:

  ```sh
  SOURCE_DATE_EPOCH=1795894003 python deploy/demo/build.py --out-dir <dir>
  ```

  At commit `e8305095`, on macOS (Apple zlib 1.2.12) and Linux (zlib 1.3), both with umask 022 and setuptools 84.2.1, the result had sha256 `bec4761f0d169c4873bd9201588966576c913106181c3bb3544cf0eac6f4e48c`, which remains pinned in `Dockerfile.demo` until the final post-audit wheel rebuild (Phase 5). Because post-audit edits modify `kap_triage/web/reliability.py` and `kap_triage/web/reliability_data.py` (both in the wheel allowlist), a wheel rebuilt from the current source tree produces a different hash and is rejected by `Dockerfile.demo`, whereas `Dockerfile.demo` would still accept the historical `e8305095` wheel artifact (`bec4761f...`) if supplied; the existing pin therefore does not imply source-to-wheel parity with the current tree. Other environments can also give other bytes (limit 3 below).
- `Dockerfile.demo` builds for `linux/amd64` only. It needs the wheel in the build context and the Linux dependency wheels as a named build context, `wheelhouse`. It installs both with the network switched off, checks the wheel hash first, and runs as user `10001:10001` with Uvicorn's access log and proxy headers off.
- No container image is published. Whoever hosts the demo builds the image.

## Verification record (29 Nov 2026)
Historical record strictly for commit `e8305095` and wheel sha256 `bec4761f0d169c4873bd9201588966576c913106181c3bb3544cf0eac6f4e48c`: one GitHub Actions run on `ubuntu-24.04` with Python 3.12.6. Post-audit edits to `kap_triage/web/reliability.py` and `kap_triage/web/reliability_data.py` change wheel inputs, so the wheel and container checks below do **not** cover builds from the current tree. Wheel rebuild, new `Dockerfile.demo` pin and container re-verification are deferred to Phase 5 (final regression).
- **Wheel:** rebuilt on Linux (zlib 1.3) with the same sha256 as the pin, and the same file list as the local macOS builds.
- **Image:** linux/amd64. On top of the base image it adds exactly one layer, and every file in that layer is under `/opt/demo`. The installed packages are exactly the wheelhouse plus the demo wheel.
- **Fail-closed start:** 4/4 incomplete configurations were refused (no `PORT`, no Host allowlist, no origins, an HTTP origin).
- **Hardened run:** no network (`--network none`), read-only root file system, all Linux capabilities dropped, `no-new-privileges`, no published ports.
- **HTTP smoke test:** 245/245 checks, sent from inside the container's network namespace (pages, response kinds, security headers, the CSP hash, the theme post, refused hosts). The container log had no traceback.
- **Tests:** the test workflow (`.github/workflows/tests.yml`) was green on every step at commit `b68ba6be`: ruff, 537 tests, `verify-results` 5 MATCH, layer-attribution.

## Accepted limits
1. The base image is pulled by tag (`python:3.12-slim`), not pinned. The digest is recorded per run (29 Nov: `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`).
2. The dependency wheelhouse is not hash-locked. `click`, `annotated-doc` and `opentelemetry-api` are not in `requirements.txt` and resolve at build time; their names and hashes are logged.
3. The wheel bytes depend on the build environment (umask, deflate implementation). They were measured identical only on macOS (Apple zlib 1.2.12) and Linux (zlib 1.3), both with umask 022.
4. The demo build prints two setuptools warnings: the TOML table form of `project.license` is deprecated (deadline 2027-02-18), and `kap_triage.demo.fixtures` is not in the package list (`v1.json` is still shipped). The build stays valid because setuptools is pinned to 84.2.1.
5. `tests.yml` uses tag-pinned actions, installs from `pyproject.toml` (indirect dependency versions are not pinned) and runs on `ubuntu-latest`. A green run is a measurement at one point in time.
6. The HTTP smoke test covers the listed pages and the theme post. The `/arastirma` and `/kart` forms are covered by unit tests only.
7. The local analyst panel on licensed data, and the outputs that do not apply analyst decisions (nightly list, desk e-mails, MCP tools), are outside the automated verification. The panel can only be checked by hand on the author's computer, where the data stays.
8. Set A is a development set: it has no confidence bound, and `verify-results` does not check it ([`results.md`](results.md)).
9. There is no macOS CI, no published container image and no smoke test on a real public host.
