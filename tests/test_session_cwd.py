"""Exercise registered callbacks with separate session states in one process."""
import json
import os
import tempfile
import unittest
from contextvars import Context as Turn
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock, patch

from test_plugin import _load
from test_registration import Context


class SessionCwdTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        env = patch.dict(os.environ, {'HOME': tmp.name, 'HERMES_HOME': tmp.name,
                                      'XDG_CONFIG_HOME': tmp.name}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.dirs = {}
        for name in ('first', 'second', 'gateway'):
            directory = root / name
            directory.mkdir()
            (directory / '.reqall.yml').write_text(f'project: org/{name}\n')
            self.dirs[name] = str(directory)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.dirs['gateway'])
        self.pkg = _load()
        origin = patch.object(self.pkg.reqall.project, '_git_origin', return_value='')
        origin.start()
        self.addCleanup(origin.stop)
        self.ctx: Any = Context()

    def test_interleaved_sessions_with_real_host_context(self):
        try:
            from agent.runtime_cwd import set_session_cwd
            from hermes_cli.plugins_context import PluginContext
        except ImportError:
            self.skipTest('Hermes host not installed')
        self.ctx._manager = SimpleNamespace(_cli_ref=None)
        self.ctx.session_cwd = PluginContext.session_cwd.__get__(self.ctx)
        self.pkg.register(self.ctx)
        turns = {sid: Turn() for sid in ('first', 'second')}
        for sid, turn in turns.items():
            turn.run(set_session_cwd, self.dirs[sid])
            turn.run(self.ctx.hooks['on_session_start'], session_id=sid)
            self.assertEqual(self.pkg.state.load(sid)['project_name'], f'org/{sid}')
        for sid, turn in turns.items():
            turn.run(self.ctx.hooks['pre_llm_call'], session_id=sid, user_message='hi')
        for sid in turns:
            session = self.pkg.state.load(sid)
            self.assertEqual(session['last_user_prompt'], 'hi')
            self.assertEqual(session['project_name'], f'org/{sid}')

    def test_explicit_directories_win_without_querying_host(self):
        self.ctx.session_cwd = Mock(side_effect=RuntimeError('outside session'))
        self.pkg.register(self.ctx)
        start = self.ctx.hooks['on_session_start']
        start(session_id='s', cwd=self.dirs['first'], workdir=self.dirs['second'])
        self.assertEqual(self.pkg.state.load('s')['project_name'], 'org/first')
        start(session_id='s', workdir=self.dirs['second'])
        self.assertEqual(self.pkg.state.load('s')['project_name'], 'org/second')
        self.ctx.session_cwd.assert_not_called()

    def test_missing_empty_or_failing_host_never_binds_gateway(self):
        for accessor in (None, Mock(return_value=''), Mock(side_effect=RuntimeError()), Mock(return_value='.')):
            with self.subTest(accessor=accessor):
                self.ctx.session_cwd = accessor
                self.pkg.register(self.ctx)
                self.ctx.hooks['on_session_start'](session_id='s')
                self.assertEqual(self.pkg.state.load('s')['project_source'], 'machine')

    def test_unbound_status_uses_invoking_session(self):
        self.ctx.session_cwd = lambda: self.dirs['first']
        self.pkg.register(self.ctx)
        with patch.object(self.pkg, 'probe_mcp_host', return_value={}):
            status = self.ctx.tools['reqall_status']['handler']
            self.assertEqual(json.loads(status({}))['project_name'], 'org/first')
            self.assertEqual(json.loads(status({'cwd': self.dirs['second']}))['project_name'], 'org/second')

    def test_missing_context_preserves_explicit_selection_and_override(self):
        self.pkg.register(self.ctx)
        turn = self.ctx.hooks['pre_llm_call']
        turn(session_id='s', user_message='project=.user')
        self.assertEqual(self.pkg.state.load('s')['project_name'], '.user')
        with patch.dict(os.environ, {'REQALL_PROJECT_NAME': 'org/forced'}):
            turn(session_id='s', user_message='hi')
            self.assertEqual(self.pkg.state.load('s')['project_name'], 'org/forced')
        turn(session_id='s', user_message='hi')
        self.assertEqual(self.pkg.state.load('s')['project_name'], '.user')
