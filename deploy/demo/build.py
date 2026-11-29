"""Build and audit the isolated kap-triage-demo wheel.

Stages ONLY the strict allowlist of demo files into a temporary directory, builds the wheel
using setuptools.build_meta (offline), and audits both wheel contents and dependency metadata.

Usage:
    python deploy/demo/build.py --out-dir /tmp/demo-dist
"""

import argparse
import base64
from contextlib import ExitStack
import csv
from email.parser import Parser
import hashlib
import io
import os
from pathlib import Path
import shutil
import stat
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
        'kap_triage/web/ui.py',
    }
)

# The build imports setuptools from the running environment (it does not read build-system.requires),
# so the exact version is checked here. Keep it equal to deploy/demo/pyproject.toml.
EXPECTED_SETUPTOOLS = '84.2.1'

EXPECTED_REQUIRES_DIST = frozenset({'fastapi==0.160.0', 'uvicorn==0.37.0'})
EXPECTED_NAME = 'kap-triage-demo'
EXPECTED_VERSION = '0.1.0'
EXPECTED_TAG = 'py3-none-any'
DIST_STEM = f'{EXPECTED_NAME.replace("-", "_")}-{EXPECTED_VERSION}'
DIST_INFO = f'{DIST_STEM}.dist-info'
WHEEL_NAME = f'{DIST_STEM}-{EXPECTED_TAG}.whl'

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


def _audit_record(zf: zipfile.ZipFile, members: dict[str, zipfile.ZipInfo]) -> None:
    record_name = f'{DIST_INFO}/RECORD'
    remaining = set(members)
    with zf.open(record_name) as raw, io.TextIOWrapper(raw, encoding='utf-8', newline='') as record:
        try:
            for row in csv.reader(record, strict=True):
                if len(row) != 3:
                    raise RuntimeError('Invalid wheel RECORD row')
                name, digest, size = row
                if name not in remaining:
                    raise RuntimeError(f'Unexpected or duplicate wheel RECORD path: {name!r}')
                remaining.remove(name)
                if name == record_name:
                    if digest or size:
                        raise RuntimeError('Wheel RECORD must have empty hash and size for itself')
                    continue
                member = members[name]
                if size != str(member.file_size):
                    raise RuntimeError(f'Wheel RECORD size mismatch: {name!r}')
                with zf.open(member) as content:
                    actual = hashlib.file_digest(content, 'sha256').digest()
                expected = base64.urlsafe_b64encode(actual).decode('ascii').rstrip('=')
                if digest != f'sha256={expected}':
                    raise RuntimeError(f'Wheel RECORD hash mismatch: {name!r}')
        except (csv.Error, UnicodeDecodeError) as exc:
            raise RuntimeError('Invalid wheel RECORD encoding or CSV') from exc
    if remaining:
        raise RuntimeError(f'Wheel RECORD missing paths: {sorted(remaining)}')


def audit_wheel(wheel_path: Path) -> None:
    """Verify the archive allowlist, metadata identity, dependency pins, and RECORD integrity."""
    with zipfile.ZipFile(wheel_path, 'r') as zf:
        members = {}
        for member in zf.infolist():
            name = member.filename
            parts = name.split('/')
            mode = stat.S_IFMT(member.external_attr >> 16)
            # Some ZIP writers supply only permissions, with no Unix file type.
            if member.is_dir() or member.external_attr & 0x10 or mode not in (0, stat.S_IFREG):
                raise RuntimeError(f'Wheel entry is not a regular file: {name!r}')
            if member.orig_filename != name or '\\' in name or ':' in name or any(
                part in ('', '.', '..') for part in parts
            ):
                raise RuntimeError(f'Unsafe wheel entry path: {name!r}')
            if name in members:
                raise RuntimeError('Duplicate wheel entry')
            members[name] = member

        dist_infos = {name.split('/', 1)[0] for name in members if name.split('/', 1)[0].endswith('.dist-info')}
        if dist_infos != {DIST_INFO}:
            raise RuntimeError(f'Expected only {DIST_INFO}, got {sorted(dist_infos)}')
        pkg_files = {name for name in members if not name.startswith(f'{DIST_INFO}/')}
        extra = pkg_files - ALLOWED_PACKAGE_FILES
        missing = ALLOWED_PACKAGE_FILES - pkg_files
        if extra or missing:
            raise RuntimeError(f'Wheel file allowlist mismatch: extra={sorted(extra)}, missing={sorted(missing)}')

        dist_info_rel = {name.removeprefix(f'{DIST_INFO}/') for name in members if name.startswith(f'{DIST_INFO}/')}
        extra_meta = dist_info_rel - ALLOWED_DIST_INFO_FILES
        missing_meta = REQUIRED_DIST_INFO_FILES - dist_info_rel
        if extra_meta or missing_meta:
            raise RuntimeError(
                f'Wheel .dist-info allowlist mismatch: extra={sorted(extra_meta)}, missing={sorted(missing_meta)}'
            )
        if not (dist_info_rel & LICENSE_DIST_INFO_FILES):
            raise RuntimeError('Wheel .dist-info missing LICENSE file')

        parser = Parser()
        metadata = parser.parsestr(zf.read(f'{DIST_INFO}/METADATA').decode('utf-8'))
        for field, expected in (('Name', EXPECTED_NAME), ('Version', EXPECTED_VERSION)):
            if metadata.get_all(field) != [expected]:
                raise RuntimeError(f'Wheel METADATA {field} mismatch')
        requirements = metadata.get_all('Requires-Dist', [])
        if len(requirements) != len(set(requirements)):
            raise RuntimeError('Duplicate wheel Requires-Dist')
        if set(requirements) != EXPECTED_REQUIRES_DIST:
            raise RuntimeError('Wheel Requires-Dist mismatch')

        wheel = parser.parsestr(zf.read(f'{DIST_INFO}/WHEEL').decode('utf-8'))
        for field, expected in (('Wheel-Version', '1.0'), ('Root-Is-Purelib', 'true'), ('Tag', EXPECTED_TAG)):
            if wheel.get_all(field) != [expected]:
                raise RuntimeError(f'Wheel WHEEL {field} mismatch')
        _audit_record(zf, members)


def _copy_build_input(repo_root: Path, relative: Path, target: Path) -> None:
    """Open each component relative to its parent without following symlinks."""
    directory_flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
    with ExitStack() as stack:
        try:
            parent = os.open(repo_root, directory_flags)
            stack.callback(os.close, parent)
            for part in relative.parts[:-1]:
                parent = os.open(part, directory_flags, dir_fd=parent)
                stack.callback(os.close, parent)
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            leaf = os.open(relative.name, flags, dir_fd=parent)
            stack.callback(os.close, leaf)
            if not stat.S_ISREG(os.fstat(leaf).st_mode):
                raise RuntimeError(f'Build input is not a regular file: {relative}')
            source = stack.enter_context(os.fdopen(leaf, 'rb', closefd=False))
        except OSError as exc:
            raise RuntimeError(f'Cannot open build input without following symlinks: {relative}') from exc
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as output:
            shutil.copyfileobj(source, output)


def build_demo_wheel(repo_root: Path, out_dir: Path) -> Path:
    """Stage allowlisted files into a temporary directory, build the wheel, and audit it."""
    import setuptools
    from setuptools import build_meta

    if setuptools.__version__ != EXPECTED_SETUPTOOLS:
        raise RuntimeError(
            f'setuptools {setuptools.__version__} found; the pinned demo build needs {EXPECTED_SETUPTOOLS}'
        )
    repo_root = repo_root.resolve()
    out_dir = out_dir.resolve()

    with tempfile.TemporaryDirectory(prefix='kap_demo_wheel_') as stage_str:
        scratch = Path(stage_str)
        stage = scratch / 'source'
        temporary_output = scratch / 'wheel'
        temporary_output.mkdir()
        _copy_build_input(repo_root, Path('deploy/demo/pyproject.toml'), stage / 'pyproject.toml')
        for rel in sorted(ALLOWED_PACKAGE_FILES | {'LICENSE'}):
            _copy_build_input(repo_root, Path(rel), stage / rel)

        old_cwd = os.getcwd()
        try:
            os.chdir(stage)
            wheel_name = build_meta.build_wheel(str(temporary_output))
        finally:
            os.chdir(old_cwd)

        if wheel_name != WHEEL_NAME:
            raise RuntimeError('Unexpected demo wheel filename from build backend')
        wheel = temporary_output / wheel_name
        if not stat.S_ISREG(wheel.lstat().st_mode):
            raise RuntimeError('Build backend did not produce a regular wheel file')
        audit_wheel(wheel)

        # Copy only an approved wheel and publish it atomically on the destination filesystem.
        out_dir.mkdir(parents=True, exist_ok=True)
        wheel_path = out_dir / wheel_name
        with tempfile.TemporaryDirectory(prefix='.kap_demo_publish_', dir=out_dir) as publish_str:
            candidate = Path(publish_str) / wheel_name
            shutil.copyfile(wheel, candidate)
            candidate.replace(wheel_path)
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
