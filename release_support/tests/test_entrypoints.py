"""Exercise only inert launcher fixtures and extracted checks, never --start.

A fake release-local interpreter records verifier argv and exits. No manager,
Params, camera, service, network socket, native import or real installer runs.
"""
import ast
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which('bash')


class TestDefaultLauncher(unittest.TestCase):
  def setUp(self):
    self.temp = tempfile.TemporaryDirectory(prefix='q8b-launcher-fixture-')
    self.addCleanup(self.temp.cleanup)
    self.area = Path(self.temp.name)
    self.root = self.area / 'release with spaces'
    self.other = self.area / 'unrelated cwd'
    self.other.mkdir()
    (self.root / '.venv/bin').mkdir(parents=True)
    (self.root / 'release_support').mkdir()
    shutil.copyfile(ROOT / 'run_q8b.sh', self.root / 'run_q8b.sh')
    (self.root / 'release_support/verify.py').write_text('raise AssertionError("fake interpreter must intercept this file")\n', encoding='utf-8')
    self.capture = self.area / 'argv.bin'
    fake_python = self.root / '.venv/bin/python'
    fake_python.write_text('#!/usr/bin/env bash\nprintf \'%s\\0\' "$@" > "$Q8B_TEST_CAPTURE"\nexit "$Q8B_TEST_EXIT"\n', encoding='utf-8')
    fake_python.chmod(0o755)
    self.env = {**os.environ, 'Q8B_TEST_CAPTURE': str(self.capture), 'Q8B_TEST_EXIT': '23'}

  def run_launcher(self, *args, cwd=None, root=None):
    if BASH is None:
      self.fail('Bash is required for launcher behavior verification')
    return subprocess.run([BASH, str((root or self.root) / 'run_q8b.sh'), *args], cwd=cwd or self.other,
                          env=self.env, capture_output=True, text=True, timeout=10)

  def test_default_from_another_cwd_only_execs_verifier_and_preserves_exit(self):
    for code in (0, 1, 23):
      with self.subTest(code=code):
        self.env['Q8B_TEST_EXIT'] = str(code)
        result = self.run_launcher()
        self.assertEqual(result.returncode, code, result.stderr)
        words = self.capture.read_bytes().split(b'\0')[:-1]
        args = [w.decode() for w in words]
        self.assertEqual(args[:2], ['-I', '-B'])
        self.assertTrue(args[2].replace('\\', '/').endswith('/release_support/verify.py'))
        self.assertEqual(args[3], '--root')
        self.assertTrue(args[4].replace('\\', '/').endswith('/release with spaces'))
        self.assertEqual(args[5:], ['--environment'])
        self.assertEqual(result.stdout, '')

  def test_explicit_root_with_spaces_and_unrelated_cwd(self):
    other_root = self.area / 'other release'
    shutil.copytree(self.root, other_root)
    result = self.run_launcher('--root', str(other_root))
    self.assertEqual(result.returncode, 23, result.stderr)
    self.assertIn(b'/other release/release_support/verify.py', self.capture.read_bytes().replace(b'\\', b'/'))

  def test_camera_arguments_without_start_fail_before_verifier(self):
    for argument in ('--road-cam', '--wide-cam'):
      with self.subTest(argument=argument):
        result = self.run_launcher(argument, '4')
        self.assertEqual(result.returncode, 1)
        self.assertIn('camera options require --start', result.stderr)
        self.assertFalse(self.capture.exists())

  def test_help_and_bad_option_never_run_verifier(self):
    result = self.run_launcher('--help')
    self.assertEqual(result.returncode, 0)
    self.assertIn('automatically flash', result.stdout)
    result = self.run_launcher('--not-an-option')
    self.assertEqual(result.returncode, 1)
    self.assertIn('unknown argument', result.stderr)
    self.assertFalse(self.capture.exists())


class TestManualPrecheckContract(unittest.TestCase):
  def test_camera_and_local_cfif_checks_are_before_manager_and_unchanged(self):
    text = (ROOT / 'run_q8b.sh').read_text(encoding='utf-8')
    for marker in ('[[ -c "$value" ]]', '[[ -r "$value" && -w "$value" ]]',
                   '[[ ! "$road_path" -ef "$wide_path" ]]', 'flock -n 9',
                   'probe.bind(("0.0.0.0", 8889))', '"openpilot.selfdrive.carrot.cfif"'):
      self.assertIn(marker, text)
      self.assertLess(text.index(marker), text.index('exec "$python_bin" -u -B -m openpilot.system.manager.manager'))
    self.assertLess(text.index('if (( !start )); then'), text.index('resolve_camera ROAD_CAM'))
    self.assertIn('no service was stopped', text)

  def test_camera_parser_acceptance_and_failures_use_fake_nodes_only(self):
    # Execute the exact production parser, replacing character-device tests with
    # argument-dependent Bash functions. The production launcher itself never
    # receives --start in this suite.
    text = (ROOT / 'run_q8b.sh').read_text(encoding='utf-8')
    function = text[text.index('resolve_camera() {'):text.index('\nresolve_camera ROAD_CAM')]
    function = function.replace('[[ -c "$value" ]]', 'fake_character "$value"')
    function = function.replace('[[ -r "$value" && -w "$value" ]]', 'fake_access "$value"')
    harness = '\n'.join([
      'fail() { printf "%s\\n" "$*" >&2; exit 1; }',
      'fake_character() { [[ "${Q8B_FAKE_EXISTS}" == 1 ]]; }',
      'fake_access() { [[ "${Q8B_FAKE_ACCESS}" == 1 ]]; }',
      function, 'resolve_camera ROAD_CAM "$1"', 'printf "%s\\n" "$camera_path"',
    ])
    cases = [('0004', '1', '1', 0, '/dev/video4'), ('/dev/v4l/by-id/camera', '1', '1', 0, '/dev/v4l/by-id/camera'),
             ('4', '0', '1', 1, 'not an existing character device'), ('4', '1', '0', 1, 'read/write permissions'),
             ('$(touch anything)', '1', '1', 1, 'must be a video index'), ('10000', '1', '1', 1, 'must be a video index')]
    with tempfile.TemporaryDirectory(prefix='q8b-camera-parser-') as area:
      path = Path(area) / 'parser.sh'
      path.write_text(harness, encoding='utf-8')
      for value, exists, access, code, expected in cases:
        with self.subTest(value=value, exists=exists, access=access):
          env = {**os.environ, 'Q8B_FAKE_EXISTS': exists, 'Q8B_FAKE_ACCESS': access}
          result = subprocess.run([BASH, str(path), value], env=env, cwd=area, capture_output=True, text=True, timeout=10)
          self.assertEqual(result.returncode, code, result.stderr)
          self.assertIn(expected, result.stdout + result.stderr)
      self.assertFalse((Path(area) / 'anything').exists())


class TestInstallerContract(unittest.TestCase):
  def test_filtered_pins_and_pip_check_use_fake_installer_in_temp_env(self):
    # Run the original embedded Python filter, but its subprocess leaf records
    # argv only. This is a filtering/consistency-check behavior test, NOT fresh
    # installation evidence. It downloads/installs nothing.
    text = (ROOT / 'setup_python.sh').read_text(encoding='utf-8')
    code = text.split("<<'PY'\n", 1)[1].split('\nPY\n', 1)[0]
    calls = []
    pins = []
    def fake_run(args, check):
      calls.append(args)
      self.assertTrue(check)
      if 'install' in args:
        filtered = Path(args[args.index('--requirement') + 1])
        pins.extend(filtered.read_text(encoding='utf-8').splitlines())
    with tempfile.TemporaryDirectory(prefix='q8b-filter-only-') as area:
      venv = Path(area)
      (venv / '.tmp').mkdir()
      with patch('sys.argv', ['filter-fixture', str(ROOT / 'release_support/requirements-device.txt'), str(venv)]), \
           patch('subprocess.run', side_effect=fake_run), redirect_stdout(io.StringIO()):
        exec(compile(code, str(ROOT / 'setup_python.sh'), 'exec'), {})
    self.assertEqual(len(pins), 141)
    self.assertTrue(all('==' in pin for pin in pins))
    self.assertFalse(any(pin.lower().startswith('openpilot==') for pin in pins))
    self.assertIn('--no-deps', calls[0])
    self.assertEqual(calls[1][-2:], ['pip', 'check'])

  def test_installer_does_not_delete_reuse_or_change_pins(self):
    text = (ROOT / 'setup_python.sh').read_text(encoding='utf-8')
    for marker in ('aarch64|arm64)', 'include-system-site-packages = true',
                   '[[ ! -L "$venv" ]]', 'if [[ ! -e "$venv" ]]; then', '--no-deps', 'pip", "check"'):
      self.assertIn(marker, text)
    self.assertNotIn('rm -rf', text)
    self.assertNotIn('uv sync\n', text)
    self.assertIn('unset PYTHONHOME PYTHONPATH PIP_TARGET PIP_PREFIX PIP_USER', text)


if __name__ == '__main__':
  unittest.main()
