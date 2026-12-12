"""Standard-library integrity/ABI prerequisite tests; no OP imports or dlopen."""
import ast
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
from types import ModuleType, SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
VERIFY = ModuleType('q8b_readonly_verifier')
VERIFY.__file__ = str(ROOT / 'release_support/verify.py')
# Execute this standard-library-only script without import cache writes outside
# the test directory; __name__ prevents its command-line entrypoint from running.
exec(compile(Path(VERIFY.__file__).read_bytes(), VERIFY.__file__, 'exec'), VERIFY.__dict__)


class TestIntegrity(unittest.TestCase):
  def setUp(self):
    self.temp = tempfile.TemporaryDirectory()
    self.addCleanup(self.temp.cleanup)
    self.root = Path(self.temp.name)
    (self.root / 'release_support').mkdir()

  def item(self, name, data, **extra):
    path = self.root / name
    path.write_bytes(data)
    return {'path': name, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest(), 'mode': 0o644, **extra}

  def verify(self, items, *args):
    (self.root / 'release_support/files.json').write_text(json.dumps({'files': items}), encoding='utf-8')
    output = io.StringIO()
    with redirect_stdout(output):
      code = VERIFY.main(['--root', str(self.root), *args])
    return code, json.loads(output.getvalue())

  def test_source_only_needs_no_assets_or_private_params(self):
    source = self.item('source.py', b'value = 1\n')
    asset = {'path': 'missing-model.pkl', 'asset': True, 'mode': 0o644}
    code, result = self.verify([source, asset], '--source-only')
    self.assertEqual(code, 0)
    self.assertTrue(result['passed'])
    self.assertEqual(result['checked'], 1)
    self.assertNotIn('environment', result)
    code, result = self.verify([source, asset])
    self.assertEqual(code, 1)
    self.assertIn('missing-model.pkl: missing regular file', result['errors'][0])

  def test_corruption_fails_without_rewriting_asset(self):
    item = self.item('model.pkl', b'expected')
    (self.root / 'model.pkl').write_bytes(b'changed')
    code, result = self.verify([item])
    self.assertEqual(code, 1)
    self.assertEqual(result['errors'], ['model.pkl: SHA-256 or size mismatch'])
    self.assertEqual((self.root / 'model.pkl').read_bytes(), b'changed')

  def test_syntax_error_and_windows_link_placeholder_remain_failures(self):
    item = self.item('broken.py', b'if:\n')
    (self.root / 'openpilot').write_text('../', encoding='utf-8')
    code, result = self.verify([item, {'path': 'openpilot', 'type': 'symlink', 'target': '../'}], '--source-only')
    self.assertEqual(code, 1)
    self.assertTrue(any('Python syntax' in e for e in result['errors']))
    self.assertTrue(any('expected Linux symlink' in e for e in result['errors']))


class TestEnvironment(unittest.TestCase):
  def setUp(self):
    self.temp = tempfile.TemporaryDirectory()
    self.addCleanup(self.temp.cleanup)
    self.root = Path(self.temp.name)
    (self.root / 'release_support').mkdir()
    self.lib = self.root / 'lib'
    self.lib.mkdir()
    self.icd = self.root / 'vendors'
    self.native = self.root / 'fixture.so'
    header = bytearray(20)
    header[:6] = b'\x7fELF\x02\x01'
    header[18:20] = (183).to_bytes(2, 'little')
    self.native.write_bytes(header)
    self.inventory = {'native': {'fixture.so': {'dynamic': ['0x1 (NEEDED) shared library: [libfixture.so.1]']}},
                      'opencl_icds': {'recorded.icd': 'librecorded_gpu.so.1\n'}}

  def report(self, *, system='Linux', machine='aarch64', python=(3, 12), impl='cpython'):
    (self.root / 'release_support/native-dependencies.json').write_text(json.dumps(self.inventory), encoding='utf-8')
    errors, warnings = [], []
    with patch.object(VERIFY.platform, 'system', return_value=system), patch.object(VERIFY.platform, 'machine', return_value=machine), \
         patch.object(VERIFY.sys, 'version_info', python), patch.object(VERIFY.sys, 'implementation', SimpleNamespace(name=impl)):
      report = VERIFY.environment_report(self.root, errors, warnings, search_paths=[self.lib], icd_dir=self.icd)
    return report, errors, warnings

  def test_wrong_os_arch_and_python_are_existing_hard_errors(self):
    report, errors, _ = self.report(system='Windows', machine='AMD64', python=(3, 14))
    self.assertEqual(len(errors), 2)
    self.assertFalse(report['host']['compatible'])
    self.assertIn('Linux aarch64', errors[0])
    self.assertIn('CPython 3.12', errors[1])
    _, errors, _ = self.report(impl='pypy')
    self.assertEqual(errors, ['Snapshot native Python extensions require CPython 3.12'])

  def test_missing_soname_icd_and_native_are_readable_unknowns(self):
    self.native.unlink()
    report, errors, warnings = self.report()
    self.assertEqual(errors, [])  # Diagnostics never create new model/backend rejection rules.
    self.assertIsNone(report['sonames']['libfixture.so.1'])
    self.assertTrue(any('libfixture.so.1: not found' in w for w in warnings))
    self.assertTrue(any('No OpenCL ICD directory' in w for w in warnings))
    self.assertTrue(any('fixture.so: static native ABI is unknown' in w for w in warnings))
    self.assertIn('runtime unknown', report['status'])

  def test_found_library_and_icd_never_imply_runtime_acceptance(self):
    (self.lib / 'libfixture.so.1').write_bytes(b'not loaded or validated')
    (self.lib / 'libadreno.so.1').write_bytes(b'not loaded or validated')
    self.icd.mkdir()
    (self.icd / 'adreno.icd').write_text('# fixture\nlibadreno.so.1\n', encoding='utf-8')
    report, errors, warnings = self.report()
    self.assertEqual(errors, [])
    self.assertEqual(warnings, [])
    self.assertEqual(report['native_inventory'][0]['elf'], 'aarch64')
    self.assertEqual(report['sonames']['libfixture.so.1'], str(self.lib / 'libfixture.so.1'))
    self.assertEqual(report['opencl_icds'][0]['found'], str(self.lib / 'libadreno.so.1'))
    self.assertEqual(report['recorded_backend'], self.inventory['opencl_icds'])
    self.assertTrue(any('pickle/tinygrad' in text for text in report['unknown']))
    self.assertIn('no project/native imports', report['side_effects'])

  def test_wrong_elf_machine_empty_and_missing_icd_library(self):
    header = bytearray(self.native.read_bytes())
    header[18:20] = (62).to_bytes(2, 'little')
    self.native.write_bytes(header)
    self.icd.mkdir()
    _, _, warnings = self.report()
    self.assertTrue(any('static native ABI is other' in w for w in warnings))
    self.assertTrue(any('No readable OpenCL ICD entries' in w for w in warnings))
    (self.icd / 'missing.icd').write_text('libmissing_gpu.so.1\n', encoding='utf-8')
    _, _, warnings = self.report()
    self.assertTrue(any('OpenCL ICD missing.icd: libmissing_gpu.so.1 not found' in w for w in warnings))

  def test_missing_inventory_is_not_reported_as_runtime_success(self):
    errors, warnings = [], []
    report = VERIFY.environment_report(self.root, errors, warnings, search_paths=[self.lib], icd_dir=self.icd)
    self.assertTrue(any('inventory unavailable' in w for w in warnings))
    self.assertEqual(report['status'], 'prerequisites only; runtime unknown')

  def test_verifier_has_only_standard_library_imports_and_no_execution_probes(self):
    tree = ast.parse((ROOT / 'release_support/verify.py').read_bytes())
    allowed = {'argparse', 'ast', 'hashlib', 'json', 'os', 'pathlib', 'platform', 're', 'struct', 'sys'}
    imports = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imports.update(a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names)
    self.assertEqual(imports - allowed, set())
    forbidden = {'exec', 'eval', '__import__'}
    self.assertFalse(any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in forbidden for n in ast.walk(tree)))


if __name__ == '__main__':
  unittest.main()
