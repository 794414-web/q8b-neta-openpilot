"""Static sentinels for the published privacy-disabled entrypoints.

Read AST only, never import their modules, inspect private Params or start a
network listener. This protects only the named public snapshot stubs, not a
claim that all network behavior in the original manager is disabled.
"""
import ast
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def function(relative, name):
  tree = ast.parse((ROOT / relative).read_bytes())
  return next(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name)


class TestPrivacySentinels(unittest.TestCase):
  def test_legacy_capture_upload_remote_shell_and_heartbeat_stay_constant_stubs(self):
    cases = [
      ('selfdrive/carrot/carrot_man.py', 'make_tmux_data', None),
      ('selfdrive/carrot/carrot_man.py', 'send_tmux', False),
      ('selfdrive/carrot/carrot_man.py', 'carrot_cmd_zmq', None),
      ('selfdrive/frogpilot/fleetmanager/fleet_manager.py', 'upload_folder_to_ftp', False),
      ('selfdrive/carrot/carrot_server.py', '_register_my_ip_sync', (False, 'External heartbeat disabled in public snapshot')),
    ]
    for relative, name, expected in cases:
      with self.subTest(entrypoint=name):
        node = function(relative, name)
        # The only allowed body is documentation then a literal return; adding a
        # socket, command, credential/Params read or upload before it must fail.
        body = node.body[1:] if ast.get_docstring(node) is not None else node.body
        self.assertEqual(len(body), 1)
        self.assertIsInstance(body[0], ast.Return)
        self.assertEqual(ast.literal_eval(body[0].value), expected)

  def test_disabled_heartbeat_coroutine_does_not_call_or_await_anything(self):
    node = function('selfdrive/carrot/carrot_server.py', 'heartbeat_loop')
    forbidden = (ast.Call, ast.Await, ast.Import, ast.ImportFrom, ast.While, ast.For)
    self.assertFalse(any(isinstance(n, forbidden) for n in ast.walk(node)))
    assignment = next(n for n in node.body if isinstance(n, ast.Assign))
    self.assertEqual(ast.literal_eval(assignment.value), {'ok': False, 'msg': 'External heartbeat disabled'})


if __name__ == '__main__':
  unittest.main()
