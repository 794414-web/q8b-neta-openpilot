"""Independent boundary probes for t5; run only in run_isolated.py's Linux chroot.

Source extraction retains exact function AST. Fake leaves cover messages/pickle
only. Linux file permission, symlink, descriptor and threading checks are real,
but use private temporary files and never claim transactional/vehicle safety.
"""
from __future__ import annotations
import ast
from contextlib import redirect_stdout
import errno
import io
import json
import os
from pathlib import Path
import random
import runpy
import secrets
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'tools/optimization'))
from runtime_harness import BASELINE, Source, cfif, outcome, radar


def observe(name, value):
  target = Path('/work/output/independent-observations.jsonl')
  with target.open('a', encoding='utf-8') as stream:
    stream.write(json.dumps({'name': name, 'value': value}, ensure_ascii=False, sort_keys=True) + '\n')


class IndependentBoundaries(unittest.TestCase):
  @classmethod
  def setUpClass(cls):
    if sys.platform != 'linux' or os.getuid() != 65534 or Path('/data').exists() or Path('/mnt').exists():
      raise RuntimeError('run only in dedicated no-device namespace/chroot as nobody')
    cls.sources = [Source(ROOT, BASELINE), Source(ROOT)]

  def test_rows_seed339_wider_legal_parameter_domain(self):
    pair = [radar(source)[0] for source in self.sources]
    rng = random.Random(339)
    count = 0
    for _ in range(3000):
      ds = [rng.choice((rng.uniform(-30, 30), 0.0, -0.0, 2.0, -2.0)) for _ in range(rng.randrange(0, 40))]
      override = {'min_points': rng.randrange(0, 10), 'use_continuous_bins': rng.choice((False, True)),
                  'bin_size': rng.choice((0.25, 0.5, 1.0, 2.0, 4.0)),
                  'min_span': rng.choice((0.0, 1.0, 4.0, 8.0)), 'long_min': rng.choice((-20.0, -10.0, -8.0))}
      for obj in pair:
        obj.detect_params.update(override)
      self.assertEqual(outcome(pair[0]._is_row, ds), outcome(pair[1]._is_row, ds))
      count += 1
    observe('independent_row_randomized', {'seed': 339, 'cases_equal': count})

  def test_cfif_linux_symlink_permission_and_fd_lifetime(self):
    observed = []
    for source in self.sources:
      with tempfile.TemporaryDirectory(prefix='t5-cfif-fs-') as directory:
        param = Path(directory) / 'params'
        param.mkdir()
        outside = Path(directory) / 'outside'
        outside.write_text('private-sentinel')
        ns = cfif(source, param)
        key = 'CruiseButtonMode'
        link = param / key
        link.symlink_to(outside)
        with self.assertRaises(OSError) as cm:
          ns['write_param'](key, '1')
        self.assertIn(cm.exception.errno, (errno.ELOOP, errno.EACCES))
        self.assertEqual(outside.read_text(), 'private-sentinel')
        # Existing read helper follows a same-directory symlink. Preserve this
        # observation; do not turn a write guard into an all-read confinement claim.
        symlink_read = ns['read_param'](key)
        self.assertEqual(symlink_read, 'private-sentinel')
        link.unlink()
        param.chmod(0o500)
        try:
          with self.assertRaises(PermissionError):
            ns['write_param'](key, '1')
        finally:
          param.chmod(0o700)
        before = len(list(Path('/proc/self/fd').iterdir()))
        for _ in range(200):
          ns['write_param'](key, '2')
          self.assertEqual(ns['read_param'](key), '2')
        after = len(list(Path('/proc/self/fd').iterdir()))
        self.assertEqual(before, after)
        observed.append({'symlink_write_errno': cm.exception.errno, 'private_target_unchanged': True,
                         'read_follows_symlink': symlink_read == 'private-sentinel',
                         'permission_error_visible': True, 'fd_before': before, 'fd_after': after})
    self.assertEqual(observed[0], observed[1])
    observe('cfif_linux_files', observed)

  def test_cfif_concurrent_private_read_write_and_error_visibility(self):
    observed = []
    for source in self.sources:
      with tempfile.TemporaryDirectory(prefix='t5-cfif-race-') as directory:
        ns = cfif(source, directory)
        errors, readings = [], []
        start = threading.Barrier(8)
        def writer(value):
          try:
            start.wait(timeout=5)
            for _ in range(100):
              ns['write_param']('CruiseButtonMode', value)
          except Exception as exc:
            errors.append(repr(exc))
        def reader():
          try:
            start.wait(timeout=5)
            for _ in range(300):
              readings.append(ns['read_param']('CruiseButtonMode'))
          except Exception as exc:
            errors.append(repr(exc))
        workers = [threading.Thread(target=writer, args=(str(index % 2 + 1),)) for index in range(4)]
        workers += [threading.Thread(target=reader) for _ in range(4)]
        for worker in workers:
          worker.start()
        for worker in workers:
          worker.join(10)
        self.assertFalse(any(w.is_alive() for w in workers), 'private file threads must exit')
        self.assertEqual(errors, [])
        self.assertTrue(set(readings) <= {'', '1', '2'})
        self.assertIn(ns['read_param']('CruiseButtonMode'), ('1', '2'))
        short = SimpleNamespace(**{name: getattr(os, name) for name in ('O_WRONLY', 'O_CREAT', 'O_TRUNC', 'O_NOFOLLOW', 'path', 'makedirs', 'open', 'fsync', 'close')})
        def short_write(fd, data):
          return os.write(fd, data[:1])
        short.write = short_write
        ns['os'] = short
        ns['write_param']('CruiseButtonMode', '12')
        short_value = (Path(directory) / 'CruiseButtonMode').read_text()
        self.assertEqual(short_value, '1')
        short.write = os.write
        short.fsync = lambda *_: (_ for _ in ()).throw(OSError(errno.ENOSPC, 'private injected fsync'))
        with self.assertRaises(OSError):
          ns['write_param']('CruiseButtonMode', '2')
        observed.append({'writes': 400, 'reads': len(readings), 'empty_read_count': readings.count(''),
                         'workers_remaining': sum(w.is_alive() for w in workers),
                         'atomic_consistency_guarantee': False, 'short_write_return_unchecked_value': short_value,
                         'fsync_error_visible_after_write': (Path(directory) / 'CruiseButtonMode').read_text() == '2'})
    observe('cfif_concurrency_and_write_residual', observed)

  def test_full_cfif_page_dynamic_html_and_response_csp(self):
    outputs = []
    for source in self.sources:
      with tempfile.TemporaryDirectory(prefix='t5-page-') as directory:
        ns = cfif(source, directory)
        tree = ast.parse(source.read('selfdrive/carrot/cfif.py'))
        wanted = {'CATEGORY_ORDER', 'HIDDEN_ON_PAGE', 'INFO_KEYS', 'CSS', 'JS', 'WARN_BANNER', 'API_DOC'}
        nodes = [n for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in wanted for t in n.targets)]
        exec(compile(ast.Module(body=nodes, type_ignores=[]), 'selfdrive/carrot/cfif.py', 'exec'), ns)
        ns['secrets'] = SimpleNamespace(token_urlsafe=lambda size: f't5-fixed-{size}', compare_digest=secrets.compare_digest)
        source.selected('selfdrive/carrot/cfif.py', {'esc', 'render_control', 'fmt_display', 'render_row', 'grouped_defs', 'render_page'}, ns)
        (Path(directory) / 'HardwareSerial').write_text('<img src=x onerror="x">')
        page, nonce, csrf = ns['render_page']()
        self.assertNotIn('<img src=x', page)
        self.assertIn('&lt;img src=x onerror=&quot;x&quot;&gt;', page)
        self.assertIn(f'<script nonce="{nonce}">', page)
        self.assertIn(f'<meta name="csrf" content="{csrf}">', page)
        handler = source.methods('selfdrive/carrot/cfif.py', 'Handler', {'_send_page'}, ns)()
        sent = []
        handler._send_bytes = lambda *args: sent.append(args)
        handler._send_page()
        headers = dict(sent[0][3])
        self.assertIn("default-src 'none'", headers['Content-Security-Policy'])
        self.assertIn("script-src 'nonce-t5-fixed-16'", headers['Content-Security-Policy'])
        self.assertIn('SameSite=Strict', headers['Set-Cookie'])
        self.assertIn('HttpOnly', headers['Set-Cookie'])
        outputs.append((page, headers))
    self.assertEqual(outputs[0], outputs[1])
    observe('cfif_full_page', {'baseline_candidate_equal': True, 'html_bytes': len(outputs[0][0].encode()),
                              'csp_and_cookie': outputs[0][1], 'browser_execution': 'unknown; not run'})

  def test_model_handoff_baseline_negative_control_and_candidate_consumer(self):
    helper = runpy.run_path(str(ROOT / 'selfdrive/modeld/tests/test_model_selection.py'), run_name='t5_model_helper')
    offline = helper['offline_namespace']
    names, dirs = helper['NAMES'], helper['EXPECTED_DIRS']
    opened_by_side = []
    with tempfile.TemporaryDirectory(prefix='t5-model-negative-') as directory:
      models = Path(directory) / 'models'
      for base in (models, *(models / name for name in dirs)):
        base.mkdir(parents=True)
        for name in names:
          (base / name).write_bytes(b'private fake bytes')
      for source in self.sources:
        text = Path(directory) / ('base.py' if source.ref else 'candidate.py')
        text.write_bytes(source.read('selfdrive/modeld/modeld.py'))
        with patch.dict(offline.__globals__, SOURCE=text):
          ns = offline(models, 1)
        opened = []
        def fake_load(stream):
          p = Path(stream.name)
          opened.append(p)
          if p.name == names[2]:
            return helper['metadata'](p.parent.name)
          if p.name == names[3]:
            return helper['metadata'](p.parent.name, policy=True)
          return 'private-runner:' + str(p)
        ns['pickle'] = SimpleNamespace(load=fake_load)
        with redirect_stdout(io.StringIO()):
          model = ns['main']()
        expected_dir = models if source.ref else models / '1-dtr'
        self.assertEqual(opened, [expected_dir / names[k] for k in (2, 3, 0, 1)])
        self.assertEqual(model.vision_input_names, [expected_dir.name])
        self.assertEqual(model.vision_run, 'private-runner:' + str(expected_dir / names[0]))
        opened_by_side.append([p.relative_to(models).as_posix() for p in opened])
    self.assertNotEqual(opened_by_side[0], opened_by_side[1])
    observe('model_main_real_consumer_negative_control', {'modelid': 1, 'baseline_opened': opened_by_side[0],
           'candidate_opened': opened_by_side[1], 'real_pickle_loaded': False})


if __name__ == '__main__':
  unittest.main()
