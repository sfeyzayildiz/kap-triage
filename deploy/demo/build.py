"""Build and audit the isolated kap-triage-demo wheel.

Stages ONLY the strict allowlist of demo files into a temporary directory, builds the wheel
using setuptools.build_meta (offline), and audits both wheel contents and dependency metadata.

Usage:
    python deploy/demo/build.py --out-dir /tmp/demo-dist
"""

import argparse
from email.parser import Parser
import os
from pathlib import Path
import shutil
import tempfile
import zipfile

ALLOWED_PACKAGE_FILES = frozenset(
    {
        'kap_triage/__init__.py',
        'kap_triage/demo/__init__.py',
        'kap_triage/demo/app.py',
        'kap_triage/demo/fixture.py',
        'kap_triage/demo/render.py',
        'kap_triage/demo/fixtures/v1.json',
        'kap_triage/web/__init__.py',
        'kap_triage/web/demo_render.py',
        'kap_triage/web/reliability.py',
        'kap_triage/web/reliability_data.py',
    }
)

EXPECTED_REQUIRES_DIST = frozenset({'fastapi==0.160.0', 'uvicorn==0.37.0'})

ALLOWED_DIST_INFO_FILES = frozenset(
    {
        'METADATA',
        'WHEEL',
        'RECORD',
        'top_level.txt',
        'LICENSE',
        'licenses/LICENSE',
    }
)
REQUIRED_DIST_INFO_FILES = frozenset({'METADATA', 'WHEEL', 'RECORD'})
LICENSE_DIST_INFO_FILES = frozenset({'LICENSE', 'licenses/LICENSE'})


def audit_wheel(wheel_path: Path) -> None:
    """Verify wheel members, .dist-info files, and Requires-Dist metadata match the strict allowlist."""
    with zipfile.ZipFile(wheel_path, 'r') as zf:
        members = zf.namelist()
        names = set(members)
        if len(names) != len(members):
            raise RuntimeError('Duplicate wheel entry')
        dist_info_prefixes = {n.split('/', 1)[0] for n in names if '.dist-info/' in n}
        if len(dist_info_prefixes) != 1:
            raise RuntimeError(f'Expected single .dist-info directory, got {dist_info_prefixes}')
        dist_info = next(iter(dist_info_prefixes))
        pkg_files = {n for n in names if not n.startswith(f'{dist_info}/')}
        extra = pkg_files - ALLOWED_PACKAGE_FILES
        missing = ALLOWED_PACKAGE_FILES - pkg_files
        if extra or missing:
            raise RuntimeError(f'Wheel file allowlist mismatch: extra={sorted(extra)}, missing={sorted(missing)}')

        dist_info_rel = {n[len(dist_info) + 1 :] for n in names if n.startswith(f'{dist_info}/') and not n.endswith('/')}
        extra_meta = dist_info_rel - ALLOWED_DIST_INFO_FILES
        missing_meta = REQUIRED_DIST_INFO_FILES - dist_info_rel
        if extra_meta or missing_meta:
            raise RuntimeError(
                f'Wheel .dist-info allowlist mismatch: extra={sorted(extra_meta)}, missing={sorted(missing_meta)}'
            )
        if not (dist_info_rel & LICENSE_DIST_INFO_FILES):
            raise RuntimeError('Wheel .dist-info missing LICENSE file')

        meta_name = f'{dist_info}/METADATA'
        meta_text = zf.read(meta_name).decode('utf-8')
        msg = Parser().parsestr(meta_text)
        reqs = set(msg.get_all('Requires-Dist') or [])
        if reqs != EXPECTED_REQUIRES_DIST:
            raise RuntimeError(f'Wheel Requires-Dist mismatch: actual={sorted(reqs)}, expected={sorted(EXPECTED_REQUIRES_DIST)}')


def build_demo_wheel(repo_root: Path, out_dir: Path) -> Path:
    """Stage allowlisted files into a temporary directory, build the wheel, and audit it."""
    from setuptools import build_meta

    repo_root = repo_root.resolve()
    out_dir = out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix='kap_demo_wheel_') as stage_str:
        stage = Path(stage_str)
        shutil.copy2(repo_root / 'deploy' / 'demo' / 'pyproject.toml', stage / 'pyproject.toml')
        shutil.copy2(repo_root / 'LICENSE', stage / 'LICENSE')
        for rel in sorted(ALLOWED_PACKAGE_FILES):
            src = repo_root / rel
            if not src.is_file():
                raise FileNotFoundError(f'Missing required demo wheel file: {src}')
            dst = stage / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

        old_cwd = os.getcwd()
        try:
            os.chdir(stage)
            wheel_name = build_meta.build_wheel(str(out_dir))
        finally:
            os.chdir(old_cwd)

    wheel_path = out_dir / wheel_name
    audit_wheel(wheel_path)
    return wheel_path


def main() -> None:
    parser = argparse.ArgumentParser(description='Build and audit the isolated kap-triage-demo wheel.')
    parser.add_argument('--out-dir', required=True, help='Output directory for the built wheel')
    args = parser.parse_args()
    repo_root = Path(__file__).resolve().parents[2]
    wheel_path = build_demo_wheel(repo_root, Path(args.out_dir))
    print(f'Built and audited wheel: {wheel_path}')


if __name__ == '__main__':
    main()
