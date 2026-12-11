#!/usr/bin/env python3
"""Fetch the exact public release assets; validates paths and every payload hash."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sys
import tarfile
import tempfile
import urllib.request


def file_hash(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--archive', type=Path, help='Use a previously downloaded asset archive')
    parser.add_argument('--replace', action='store_true', help='Replace existing files that differ from this exact release')
    args = parser.parse_args()
    if os.name == 'nt':
        parser.error('Extract/install the runtime assets on Linux, not a Windows filesystem')
    root = args.root.resolve()
    config = json.loads((root / 'release_support/assets.json').read_text(encoding='utf-8'))
    manifest = json.loads((root / 'release_support/files.json').read_text(encoding='utf-8'))
    expected = {f['path']: f for f in manifest['files'] if f.get('asset')}
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='q8b-assets-', dir=root.parent) as tmp:
        tmp = Path(tmp)
        archive = args.archive
        if archive is None:
            archive = tmp / config['name']
            req = urllib.request.Request(config['url'], headers={'User-Agent': 'q8b-openpilot-installer'})
            print('Downloading ' + config['url'], flush=True)
            with urllib.request.urlopen(req, timeout=60) as response, archive.open('wb') as out:
                shutil.copyfileobj(response, out, length=1024 * 1024)
        if archive.stat().st_size != config['size'] or file_hash(archive) != config['sha256']:
            raise SystemExit('Asset archive integrity check failed')
        staged = tmp / 'stage'
        staged.mkdir()
        seen = set()
        with tarfile.open(archive, 'r:gz') as tar:
            for member in tar:
                rel = PurePosixPath(member.name)
                if rel.is_absolute() or '..' in rel.parts or member.name not in expected or not member.isfile() or member.name in seen:
                    raise SystemExit('Unexpected/unsafe asset member: ' + member.name)
                item = expected[member.name]
                if member.size != item['size']:
                    raise SystemExit('Asset length mismatch: ' + member.name)
                target = staged / member.name
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(member) as stream, target.open('wb') as out:
                    shutil.copyfileobj(stream, out)
                if file_hash(target) != item['sha256']:
                    raise SystemExit('Asset file hash mismatch: ' + member.name)
                seen.add(member.name)
        if seen != set(expected):
            raise SystemExit('Asset archive is incomplete')
        for rel, item in expected.items():
            target = root / rel
            parent = target.parent
            while parent != root:
                if parent.is_symlink():
                    raise SystemExit('Refusing symlink parent: ' + str(parent))
                parent = parent.parent
            if target.is_symlink():
                raise SystemExit('Refusing symlink destination: ' + rel)
            if target.exists() and (not target.is_file() or file_hash(target) != item['sha256']) and not args.replace:
                raise SystemExit('Existing file differs: ' + rel + ' (use a fresh checkout or explicit --replace)')
        for rel, item in expected.items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(staged / rel, target)
            target.chmod(item['mode'])
    print('Installed and verified ' + str(len(expected)) + ' release asset files. No service was started.')


if __name__ == '__main__':
    main()
