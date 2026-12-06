"""Detect drift between demo wheel inputs, deploy/demo/inputs.sha256 and Dockerfile.demo."""

import hashlib
import importlib.util
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
REBUILD_HELP = (
    'Rebuild the demo wheel (SOURCE_DATE_EPOCH=1795894003 python deploy/demo/build.py --out-dir <dir>), '
    're-pin the sha256 in Dockerfile.demo, update docs/demo_release.md, and regenerate deploy/demo/inputs.sha256.'
)
HEADER_RE = re.compile(r'^# wheel sha256 ([0-9a-f]{64})\Z')
ENTRY_RE = re.compile(r'^([0-9a-f]{64})  (.+)\Z')
PIN_RE = re.compile(r"printf '%s  %s\\n' '([0-9a-f]{64})' \"\$wheel\" \| sha256sum -c -")


def _load_expected_paths(repo_root: Path) -> set[str]:
    build_py = repo_root / 'deploy' / 'demo' / 'build.py'
    spec = importlib.util.spec_from_file_location('demo_build_manifest', build_py)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return set(mod.ALLOWED_PACKAGE_FILES) | {'LICENSE', 'deploy/demo/pyproject.toml', 'deploy/demo/build.py'}


def _sha256_file(path: Path) -> str:
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def verify_demo_inputs(repo_root: Path = ROOT) -> str:
    """Verify deploy/demo/inputs.sha256 against disk inputs and the Dockerfile.demo wheel pin."""
    manifest_path = repo_root / 'deploy' / 'demo' / 'inputs.sha256'
    dockerfile_path = repo_root / 'Dockerfile.demo'
    lines = manifest_path.read_text(encoding='utf-8').splitlines()
    if not lines:
        raise AssertionError(f'{manifest_path} is empty. {REBUILD_HELP}')

    header_match = HEADER_RE.fullmatch(lines[0])
    if not header_match:
        raise AssertionError(f'{manifest_path} line 1 must be "# wheel sha256 <sha256>". {REBUILD_HELP}')
    manifest_wheel_hash = header_match.group(1)

    recorded: dict[str, str] = {}
    paths_in_order: list[str] = []
    for lineno, line in enumerate(lines[1:], start=2):
        entry_match = ENTRY_RE.fullmatch(line)
        if not entry_match:
            raise AssertionError(f'Malformed line {lineno} in {manifest_path}: {line!r}. {REBUILD_HELP}')
        digest, rel = entry_match.group(1), entry_match.group(2)
        if rel in recorded:
            raise AssertionError(f'Duplicate path {rel!r} in {manifest_path}. {REBUILD_HELP}')
        recorded[rel] = digest
        paths_in_order.append(rel)

    if paths_in_order != sorted(paths_in_order, key=lambda p: p.encode('utf-8')):
        raise AssertionError(f'{manifest_path} paths are not sorted in LC_ALL=C byte order. {REBUILD_HELP}')

    expected_paths = _load_expected_paths(repo_root)
    if set(recorded) != expected_paths:
        missing = sorted(expected_paths - set(recorded))
        extra = sorted(set(recorded) - expected_paths)
        raise AssertionError(
            f'Demo input manifest path set mismatch (missing={missing}, extra={extra}). {REBUILD_HELP}'
        )

    mismatches = []
    for rel in paths_in_order:
        file_path = repo_root / rel
        if not file_path.is_file():
            mismatches.append(f'{rel} (missing)')
            continue
        actual = _sha256_file(file_path)
        if actual != recorded[rel]:
            mismatches.append(f'{rel} (expected {recorded[rel][:12]}..., got {actual[:12]}...)')
    if mismatches:
        raise AssertionError('Demo wheel input drift detected: ' + ', '.join(mismatches) + f'. {REBUILD_HELP}')

    pins = PIN_RE.findall(dockerfile_path.read_text(encoding='utf-8'))
    if len(pins) != 1:
        raise AssertionError(f'Expected 1 wheel sha256 pin in {dockerfile_path}, found {len(pins)}. {REBUILD_HELP}')
    if pins[0] != manifest_wheel_hash:
        raise AssertionError(
            f'Dockerfile.demo pin ({pins[0]}) != inputs.sha256 header ({manifest_wheel_hash}). {REBUILD_HELP}'
        )
    return manifest_wheel_hash


def test_demo_inputs_manifest_matches_source_tree():
    verify_demo_inputs(ROOT)


def test_demo_manifest_wheel_hash_matches_dockerfile_pin():
    wheel_hash = verify_demo_inputs(ROOT)
    dockerfile = (ROOT / 'Dockerfile.demo').read_text(encoding='utf-8')
    assert wheel_hash in dockerfile


def test_demo_inputs_drift_detected_on_single_byte_change(tmp_path):
    for rel in _load_expected_paths(ROOT) | {'deploy/demo/inputs.sha256', 'Dockerfile.demo'}:
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes((ROOT / rel).read_bytes())

    target = tmp_path / 'kap_triage' / 'web' / 'ui.py'
    target.write_bytes(target.read_bytes() + b' ')

    try:
        verify_demo_inputs(tmp_path)
    except AssertionError as exc:
        msg = str(exc)
        assert 'kap_triage/web/ui.py' in msg
        assert 'rebuild' in msg.lower()
        assert 'Dockerfile.demo' in msg
        assert 'docs/demo_release.md' in msg
        assert 'inputs.sha256' in msg
    else:
        raise AssertionError('Expected demo input drift failure when kap_triage/web/ui.py changed')
