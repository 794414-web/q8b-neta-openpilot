#!/usr/bin/env python3
"""Verify release integrity using only the standard library; never start OP."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import platform
import sys


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--source-only', action='store_true', help='Verify Git source without optional release assets')
    parser.add_argument('--environment', action='store_true', help='Also check Linux/aarch64/Python ABI prerequisites')
    args = parser.parse_args()
    root = args.root.resolve()
    manifest = json.loads((root / 'release_support/files.json').read_text(encoding='utf-8'))
    errors = []
    warnings = []
    checked = 0
    for item in manifest['files']:
        if args.source_only and item.get('asset'):
            continue
        path = root / item['path']
        if item.get('type') == 'symlink':
            if not path.is_symlink():
                errors.append(item['path'] + ': expected Linux symlink (extract the tar.gz on Linux)')
            elif os.readlink(path) != item['target'] or (not args.source_only and not path.exists()):
                errors.append(item['path'] + ': incorrect or broken symlink')
            checked += 1
            continue
        if not path.is_file() or path.is_symlink():
            errors.append(item['path'] + ': missing regular file; run fetch_assets.py if needed')
            continue
        if path.stat().st_size != item['size'] or digest(path) != item['sha256']:
            errors.append(item['path'] + ': SHA-256 or size mismatch')
            continue
        if os.name != 'nt' and item['mode'] & 0o111 and not os.access(path, os.X_OK):
            errors.append(item['path'] + ': executable permission missing')
        if path.suffix == '.py' and not item.get('asset'):
            try:
                raw = path.read_bytes()
                if b'future_fstrings' in raw[:200]:
                    # Parse legacy template files without importing their codec.
                    text = raw.decode('utf-8-sig')
                    text = text.replace('coding: future_fstrings', 'coding: utf-8', 1).replace('coding=future_fstrings', 'coding=utf-8', 1)
                    ast.parse(text, filename=item['path'])
                else:
                    # Let Python handle the original encoding and comment bytes.
                    ast.parse(raw, filename=item['path'])
            except (SyntaxError, ValueError, UnicodeError) as exc:
                if item.get('syntax_fragment'):
                    warnings.append(item['path'] + ': archived non-executable patch fragment')
                else:
                    errors.append(item['path'] + ': Python syntax: ' + str(exc))
        checked += 1
    if args.environment:
        if platform.system() != 'Linux' or platform.machine() not in ('aarch64', 'arm64'):
            errors.append('Runtime assets require Linux aarch64; source-only checks work on other platforms')
        if sys.version_info[:2] != (3, 12):
            errors.append('Snapshot native Python extensions require CPython 3.12')
        if not Path('/etc/OpenCL/vendors').is_dir():
            warnings.append('No OpenCL ICD directory; model runtime needs a matching GPU driver')
    result = {'scope': 'file/hash/symlink/Python syntax only; no runtime or vehicle acceptance', 'checked': checked, 'source_only': args.source_only, 'passed': not errors, 'errors': errors, 'warnings': warnings}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == '__main__':
    raise SystemExit(main())
