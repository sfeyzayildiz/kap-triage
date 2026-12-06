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

  The `Dockerfile.demo` pin (`739623d350a223dbfc274f31f0bd8e3eb1b485031a7cf07ca888921ab2527fd0`) matches the current tree's wheel on both measured platforms (macOS Apple zlib 1.2.12 and Linux zlib 1.3.1, both with umask 022 and setuptools 84.2.1), guarded by `deploy/demo/inputs.sha256` (`tests/test_demo_pin.py`). Earlier pins: `bec4761f0d169c4873bd9201588966576c913106181c3bb3544cf0eac6f4e48c` at commit `e8305095` (29 Nov) and `c8dbc6e1c5889e7cfde46288a738fa676f393e97d0a8bab74e7401ae470f6883` at commit `c5d74bc` (first post-audit rebuild, 6 Dec). Other environments may still produce different wheel bytes (limit 3 below).
- `Dockerfile.demo` builds for `linux/amd64` only. It needs the wheel in the build context and the Linux dependency wheels as a named build context, `wheelhouse`. It installs both with the network switched off, checks the wheel hash first, and runs as user `10001:10001` with Uvicorn's access log and proxy headers off.
- No container image is published. Whoever hosts the demo builds the image.

## Rebuild (6 Dec 2026)
Current pin. The wheel was rebuilt a second time on 6 Dec, after the pre-release documentation audit, because one sentence on the reliability page was wrong: it said the two-reading rule runs only in the nightly list, but `/kart` also reads twice (only the assistant's detail card and the company brief read once). `kap_triage/web/reliability_data.py` is a wheel input, so the fix needed a rebuild, a re-pin and a new container check. No other wheel input changed.
- **Build source:** the wheel inputs listed in `deploy/demo/inputs.sha256` (`tests/test_demo_pin.py`), i.e. those of commit `c5d74bc` plus that one sentence.
- **Wheel sha256:** `739623d350a223dbfc274f31f0bd8e3eb1b485031a7cf07ca888921ab2527fd0` (`kap_triage_demo-0.1.0-py3-none-any.whl`).
- **Measured builds:** two isolated macOS arm64 builds (Apple zlib `1.2.12`, `setuptools==84.2.1`, `umask 022`, `SOURCE_DATE_EPOCH=1795894003`) and one `linux/amd64` `python:3.12` build (Python `3.12.16`, zlib `1.3.1`, `setuptools==84.2.1`, `umask 022`, non-root `uid=1000`) produced the identical sha256.
- **Container image (`linux/amd64`, installed offline with `--network=none`):**
  - Base image digest (`python:3.12-slim`): `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016` (unchanged).
  - Wheelhouse (`manylinux2014_x86_64`, Python 3.12, 14 wheels, downloaded again and identical to the first rebuild):
    - `6bc31bbbec6dfaaedc1676dbc11dbda96fe22a2b5c400e9ebad113fec44a9dc6`  `annotated_doc-0.0.7-py3-none-any.whl`
    - `f072f4d804ea359e4eaf198b1af7a8b0943881a87f31bb764f8bf219bb9419e0`  `annotated_types-0.8.0-py3-none-any.whl`
    - `c66ae634e0b8228396b801741beb3294326d4b6102f7bba4041c0dfb58c29026`  `anyio-4.16.0-py3-none-any.whl`
    - `8bb5376d2006950386f8c6427613334a2acadc5f559cb80e638d00b4df957e37`  `click-8.5.1-py3-none-any.whl`
    - `29855611987573e1fadc87ff3076cd6dac37ea81aa44cbf23918cab8b96b4716`  `fastapi-0.160.0-py3-none-any.whl`
    - `63cf8bbe7522de3bf65932fda1d9c2772064ffb3dae62d55932da54b31cb6c86`  `h11-0.16.0-py3-none-any.whl`
    - `387ab0bbea1ee7a196ea5b24eb007bad0242cc3127fe96713939942bc9e720d7`  `idna-3.21-py3-none-any.whl`
    - `d1250d198381c8e55dc42239e073a9c413cd4149281419971ab766f9e8e2e4b5`  `opentelemetry_api-1.46.1-py3-none-any.whl`
    - `653a2ad9f6d8858529c77c72717d0ea991d6c6837fe683246b2f4b2bbfc3fadc`  `pydantic-2.14.4-py3-none-any.whl`
    - `470bbc2495367f60d3ca849a8039e4c164701d10637e7743f4427d92651bdb6d`  `pydantic_core-2.50.5-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl`
    - `478c0ab3b4ced6e82719849c118fa406f0278a3499c1a898cd15cd31bdc38ce4`  `starlette-1.10.0-py3-none-any.whl`
    - `481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8`  `typing_extensions-4.16.0-py3-none-any.whl`
    - `bc210535442b39e1bf2805e0c7a17dfd6a4ace760c84c7f7d16245d23a6b1c39`  `typing_inspection-0.4.5-py3-none-any.whl`
    - `913b2b88672343739927ce381ff9e2ad62541f9f8289664fa1d1d3803fa2ce6c`  `uvicorn-0.37.0-py3-none-any.whl`
  - **Fail-closed start:** 4/4 incomplete or invalid configurations refused (`PORT` missing, Host allowlist missing, Origin allowlist missing, non-HTTPS `http://` Origin), each with its specific error.
  - **Hardened run & HTTP smoke (`--network none --read-only --cap-drop ALL --security-opt no-new-privileges`, no published ports, user `10001`):** 47/47 checks passed via loopback inside the container (`/genel`, `/days`, `/day/2026-11-13`, `/arastirma`, `/kart`, `/guvenilirlik`, `/sistem`, `/healthz` HTTP 200; refused Host `evil.example` HTTP 403; CSP with `default-src 'none'` and a style hash, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin` on every response; the corrected sentence served on `/guvenilirlik` and the old one absent); no traceback in the container log.
- **CI-equivalent Linux run:** non-root (`uid=1000`), `python:3.12` with Node `v22.23.5`: `ruff check .`, `pytest -q`, `main.py verify-results` (5 MATCH) and the `layer-attribution` assertion block; the test count is in the README.
- **Still open:** the GitHub Actions run on the pull request.

## First post-audit rebuild (6 Dec 2026, commit `c5d74bc`)
Historical record for wheel sha256 `c8dbc6e1c5889e7cfde46288a738fa676f393e97d0a8bab74e7401ae470f6883`, replaced by the rebuild above.
- **Build source:** wheel inputs identical to commit `6f06d30`.
- **Measured builds:** two isolated macOS arm64 builds and one `linux/amd64` `python:3.12` build (zlib `1.3.1`) produced the identical sha256.
- **Container:** the same base image digest and wheelhouse as above; 4/4 incomplete or invalid configurations refused; 53/53 HTTP smoke checks in the hardened run; no traceback.
- **CI-equivalent Linux run:** non-root, Node `v22.23.5`: ruff clean, `669 passed, 0 failed, 0 skipped`, 5 MATCH, layer-attribution block passed.

## Verification record (29 Nov 2026)
Historical record strictly for commit `e8305095` and wheel sha256 `bec4761f0d169c4873bd9201588966576c913106181c3bb3544cf0eac6f4e48c`: one GitHub Actions run on `ubuntu-24.04` with Python 3.12.6. Post-audit edits to `kap_triage/web/reliability.py` and `kap_triage/web/reliability_data.py` changed wheel inputs, so those 29 Nov container checks do **not** cover builds from the current tree.
- **Wheel:** rebuilt on Linux (zlib 1.3) with the same sha256 as the pin, and the same file list as the local macOS builds.
- **Image:** linux/amd64. On top of the base image it adds exactly one layer, and every file in that layer is under `/opt/demo`. The installed packages are exactly the wheelhouse plus the demo wheel.
- **Fail-closed start:** 4/4 incomplete or invalid configurations were refused (no `PORT`, no Host allowlist, no origins, an HTTP origin).
- **Hardened run:** no network (`--network none`), read-only root file system, all Linux capabilities dropped, `no-new-privileges`, no published ports.
- **HTTP smoke test:** 245/245 checks, sent from inside the container's network namespace (pages, response kinds, security headers, the CSP hash, the theme post, refused hosts). The container log had no traceback.
- **Tests:** the test workflow (`.github/workflows/tests.yml`) was green on every step at commit `b68ba6be`: ruff, 537 tests, `verify-results` 5 MATCH, layer-attribution.

## Accepted limits
1. The base image is pulled by tag (`python:3.12-slim`), not pinned. The digest is recorded per run (29 Nov and 6 Dec: `sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016`).
2. The dependency wheelhouse is not hash-locked. `click`, `annotated-doc` and `opentelemetry-api` are not in `requirements.txt` and resolve at build time; their names and hashes are logged.
3. The wheel bytes depend on the build environment (umask, deflate implementation). They were measured identical only on macOS (Apple zlib 1.2.12) and Linux (zlib 1.3 and 1.3.1), both with umask 022.
4. The demo build prints two setuptools warnings: the TOML table form of `project.license` is deprecated (deadline 2027-02-18), and `kap_triage.demo.fixtures` is not in the package list (`v1.json` is still shipped). The build stays valid because setuptools is pinned to 84.2.1.
5. `tests.yml` uses tag-pinned actions, installs from `pyproject.toml` (indirect dependency versions are not pinned) and runs on `ubuntu-latest`. A green run is a measurement at one point in time.
6. The HTTP smoke test covers the listed pages and the theme post. The `/arastirma` and `/kart` forms are covered by unit tests only.
7. The local analyst panel on licensed data, and the outputs that do not apply analyst decisions (nightly list, desk e-mails, MCP tools), are outside the automated verification. The panel can only be checked by hand on the author's computer, where the data stays.
8. Set A is a development set: it has no confidence bound, and `verify-results` does not check it ([`results.md`](results.md)).
9. There is no macOS CI, no published container image and no smoke test on a real public host.
