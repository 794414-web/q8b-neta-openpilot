#!/usr/bin/env python3
"""Verify release integrity using only the standard library; never start OP."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import struct
import sys


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def library_paths(root):
    """Static file search only: no ctypes, ldconfig/ldd, imports or dlopen."""
    paths = [root / 'third_party/acados/aarch64/lib']
    paths.extend(Path(p) for p in os.environ.get('LD_LIBRARY_PATH', '').split(':') if p and Path(p).is_absolute())
    paths.extend(Path(p) for p in ('/lib/aarch64-linux-gnu', '/usr/lib/aarch64-linux-gnu',
                                 '/lib', '/usr/lib', '/usr/local/lib'))
    return tuple(dict.fromkeys(paths))


def locate_library(name, search_paths):
    path = Path(name)
    if path.is_absolute():
        return str(path) if path.is_file() else None
    # Inventory entries must be SONAMEs, not relative paths escaping a search dir.
    if path.name != name:
        return None
    return next((str(base / name) for base in search_paths if (base / name).is_file()), None)


def environment_report(root, errors, warnings, *, search_paths=None, icd_dir=Path('/etc/OpenCL/vendors')):
    """Read ABI prerequisites, not driver usability; never load native code or open devices.

    native-dependencies.json records the source device's readelf inventory. A
    filename found here cannot certify its symbols, transitive libraries, loader
    search order or tinygrad/pickle backend. Unknowns must remain visible.
    """
    system, machine = platform.system(), platform.machine()
    python_ok = sys.implementation.name == 'cpython' and sys.version_info[:2] == (3, 12)
    host_ok = system == 'Linux' and machine in ('aarch64', 'arm64')
    if not host_ok:
        errors.append('Runtime assets require Linux aarch64; source-only checks work on other platforms')
    if not python_ok:
        errors.append('Snapshot native Python extensions require CPython 3.12')
    paths = library_paths(root) if search_paths is None else search_paths
    report = {
        'host': {'system': system, 'machine': machine, 'python': platform.python_version(),
                 'implementation': sys.implementation.name, 'compatible': host_ok and python_ok},
        'native_inventory': [], 'sonames': {}, 'opencl_icds': [],
        'unknown': ['Native imports/symbol resolution and transitive dependencies were not executed.',
                    'Model pickle/tinygrad GPU backend compatibility and inference quality were not tested.',
                    'Camera frames, CH347/USB, firmware identity, vehicle control and fresh installation were not tested.'],
        'side_effects': 'read files/stat only; no project/native imports, subprocess, socket, device open or Params access',
    }
    try:
        inventory = json.loads((root / 'release_support/native-dependencies.json').read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        warnings.append(f'Native SONAME inventory unavailable: {exc}; ABI diagnostics unknown')
        inventory = {'native': {}}
    needed = set()
    for relative, item in inventory.get('native', {}).items():
        if item.get('missing'):
            continue  # Historical source-device absence is not a new runtime requirement.
        path = root / relative
        entry = {'path': relative, 'elf': 'unknown'}
        try:
            if not path.is_file():
                raise OSError('missing regular native file (not opened)')
            with path.open('rb') as stream:
                header = stream.read(20)
            if len(header) == 20 and header[:4] == b'\x7fELF' and header[4:6] == b'\x02\x01':
                entry['machine'] = struct.unpack_from('<H', header, 18)[0]
                entry['elf'] = 'aarch64' if entry['machine'] == 183 else 'other'
            else:
                entry['elf'] = 'not ELF64 little-endian'
        except OSError as exc:
            entry['detail'] = str(exc)
        if entry['elf'] != 'aarch64':
            warnings.append(f'{relative}: static native ABI is {entry["elf"]}; expected ELF64 little-endian aarch64. No library was loaded.')
        report['native_inventory'].append(entry)
        for line in item.get('dynamic', []):
            match = re.search(r'\(NEEDED\).*\[([^\]]+)\]', line)
            if match:
                needed.add(match.group(1))
    for soname in sorted(needed):
        found = locate_library(soname, paths)
        report['sonames'][soname] = found
        if found is None:
            warnings.append(f'{soname}: not found in static library paths; linker availability unknown. Provide the matching OS/driver ABI separately; no system package was installed.')
    if not icd_dir.is_dir():
        warnings.append('No OpenCL ICD directory; model runtime needs a matching GPU driver')
    else:
        for path in sorted(icd_dir.glob('*.icd')):
            try:
                if not path.is_file():
                    raise OSError('not a regular ICD file (not opened)')
                with path.open('r', encoding='utf-8') as stream:
                    lines = stream.read(4096).splitlines()
                for line in lines:
                    name = line.strip()
                    if not name or name.startswith('#'):
                        continue
                    found = locate_library(name, paths)
                    report['opencl_icds'].append({'icd': path.name, 'library': name, 'found': found})
                    if found is None:
                        warnings.append(f'OpenCL ICD {path.name}: {name} not found in static library paths; driver/backend usability unknown')
            except (OSError, UnicodeError) as exc:
                warnings.append(f'OpenCL ICD {path.name} unreadable: {exc}; driver/backend usability unknown')
        if not report['opencl_icds']:
            warnings.append('No readable OpenCL ICD entries; model runtime needs a matching GPU driver')
    report['library_search_paths'] = [str(p) for p in paths]
    report['recorded_backend'] = inventory.get('opencl_icds', {})
    report['status'] = 'prerequisites only; runtime unknown'
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--source-only', action='store_true', help='Verify Git source without optional release assets')
    parser.add_argument('--environment', action='store_true', help='Also report read-only Linux/aarch64/Python ABI and SONAME/ICD prerequisites; never load native code')
    args = parser.parse_args(argv)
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
    environment = environment_report(root, errors, warnings) if args.environment else None
    result = {'scope': 'file/hash/symlink/Python syntax and optional static ABI prerequisites only; no runtime or vehicle acceptance',
              'checked': checked, 'source_only': args.source_only, 'passed': not errors, 'errors': errors, 'warnings': warnings}
    if environment is not None:
        result['environment'] = environment
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == '__main__':
    raise SystemExit(main())
