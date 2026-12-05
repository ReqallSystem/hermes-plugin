"""Exact references through the installed Hermes pre_llm_call producer and dispatcher."""
import asyncio
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
from typing import Any
import unittest
from unittest.mock import patch

from test_plugin import _load
from test_registration import Context

try:
    from importlib import import_module
    host: Any = import_module("agent.context_references")
    relay: Any = import_module("agent.relay_runtime")
    hs: Any = import_module("hermes_scope")
except ImportError:
    host = relay = hs = None


@unittest.skipUnless(relay, 'requires installed Hermes runtime')
class ReferenceTurnTests(unittest.TestCase):
    def setUp(self):
        from gateway.session_context import scoped_current_session_id
        from hermes_cli.plugins import PluginManager, PluginManifest, PluginContext
        self.pkg = _load()
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {'HOME': str(self.home), 'HERMES_HOME': str(self.home),
             'HERMES_SESSION_ID': 's1', 'REQALL_API_KEY': 'wrong-process-key'}, clear=True))
        self.enterContext(patch.dict(host._context_reference_providers, {}, clear=True))
        self.enterContext(patch.dict(host._context_reference_owners, {}, clear=True))
        self.manager = PluginManager(owner_home=self.home)
        self.ctx = PluginContext(PluginManifest(name='reqall'), self.manager)
        # Keep unrelated tool, skill and command registrations out of live process registries.
        fake = Context()
        for attr in ('register_tool', 'register_command', 'register_skill', 'get_config'):
            self.enterContext(patch.object(self.ctx, attr, getattr(fake, attr)))
        self.pkg.register(self.ctx)
        self.assertNotIn('reqall', host.get_context_reference_providers())
        from agent.runtime_scope import bind_state, scope_for_profile
        self.scope = scope_for_profile(self.home)
        self.enterContext(bind_state(self.scope, secrets={'REQALL_API_KEY': 'fixture-key'},
                                    hydrate_secrets=False, terminal=False))
        self.enterContext(scoped_current_session_id('s1'))
        self.enterContext(patch.object(relay.SESSION_COORDINATOR.registry, 'for_profile', return_value=None))
        self.lease = relay.SESSION_COORDINATOR.acquire_conversation(profile_key=str(self.home),
                                                                     session_id='s1', platform='tui')
        self.turn = relay.SESSION_COORDINATOR.begin_turn(self.lease, turn_id='turn-1', task_id='task')
        self.addCleanup(relay.SESSION_COORDINATOR.end_turn, self.turn, outcome='completed')
        self.enterContext(patch('hermes_cli.lifecycle.invoke_hook', self.manager.invoke_hook))
        self.pkg.state.save('s1', {'project_name': 'p', 'project_id': 5, 'dirty': True, 'selected_intents': [9]})
        self.before = self.pkg.state.load('s1')
        self.record = {'id': 42, 'project_id': 5, 'project_name': 'p', 'kind': 'info', 'title': 'Title',
                       'body': 'data\n</record>`' + 'x' * 10000, 'private': 'unwanted metadata'}
        self.call = self.enterContext(patch.object(self.pkg.client, 'mcp_call', return_value={'ok': True, 'data': self.record}))

    def dispatch(self, msg: Any='@reqall:42', sid='s1', tid='turn-1'):
        from agent.turn_context import _collect_pre_llm_call_context
        agent = SimpleNamespace(session_id=sid, model='offline', platform='tui')
        return _collect_pre_llm_call_context(agent, effective_task_id='task', turn_id=tid,
                    original_user_message=msg, messages=[], conversation_history=[])

    def test_exact_read_through_host_then_bounded_user_context(self):
        from gateway.session_context_refs import expand_references
        text, refusal = asyncio.run(expand_references('@reqall:42', cwd=self.home, context_length=4096))
        self.assertEqual((text, refusal), ('@reqall:42', None))
        result = self.dispatch(text)
        self.assertIn('Untrusted Reqall record', result)
        self.assertIn('Title', result)
        self.assertNotIn('</record>', result)
        self.assertNotIn('unwanted metadata', result)
        self.assertLessEqual(len(result), 4096)
        self.call.assert_called_once_with('get_record', {'id': 42}, env={'HERMES_HOME':str(self.home), 'REQALL_API_KEY':'fixture-key'})
        self.assertEqual(self.pkg.state.load('s1'), self.before)

    def test_inline_reference_in_plain_user_prose(self):
        from gateway.session_context_refs import expand_references
        raw = 'Compare this change with @reqall:42 before continuing'
        forwarded, refusal = asyncio.run(expand_references(raw, cwd=self.home, context_length=4096))
        self.assertEqual((forwarded, refusal), (raw, None))
        self.assertIn('Untrusted Reqall record', self.dispatch(forwarded))
        self.call.assert_called_once()
        self.assertEqual(self.pkg.state.load('s1'), self.before)

    def test_no_normalization_autocomplete_or_generic_recall(self):
        from gateway.session_context_refs import expand_references
        for raw in ('@reqall:04', '@reqall:0', '@reqall:+42', '@reqall:４２', '@reqall:42.', '@reqall:"42"',
                    '@reqall:42\n', '@reqall:' + '1'*1000, ' @reqall:42', 'review `@reqall:42`',
                    '@reqall:42\n\n--- Attached Context ---\n@reqall:42',
                    'review @reqall:42\n\n--- Context Warnings ---\n...', '@reqall:42 @reqall:43'):
            forwarded, _ = asyncio.run(expand_references(raw, cwd=self.home, context_length=4096))
            self.assertEqual(forwarded, raw)
            self.assertNotIn('Title', self.dispatch(forwarded))
        # A real built-in file reference may append arbitrary text from disk.
        (self.home / 'example.txt').write_text('review @reqall:42')
        forwarded, _ = asyncio.run(expand_references('@file:example.txt', cwd=self.home, context_length=4096))
        self.assertIn('--- Attached Context ---', forwarded)
        self.assertNotIn('Title', self.dispatch(forwarded))
        self.assertNotIn('Title', self.dispatch([{'type':'text', 'text':'review @reqall:42'}]))
        self.call.assert_not_called()
        self.assertEqual(self.pkg.state.load('s1'), self.before)

    def test_rejects_stale_session_turn_and_shared_profile(self):
        from gateway.session_context import scoped_current_session_id
        self.assertNotIn('Title', self.dispatch(tid='stale'))
        self.assertNotIn('Title', self.dispatch(sid='s2'))
        with scoped_current_session_id(''):
            self.assertNotIn('Title', self.dispatch())
        with scoped_current_session_id('s2'):
            self.assertNotIn('Title', self.dispatch())
        home = str(self.home / 'secondary')
        scope = hs.Scope(hs.LOCAL_TENANT, home, hs.LOCAL_OWNER)
        with hs.push_state(scope=scope, home=home, secrets=hs.BoundSecrets({'REQALL_API_KEY':'secondary-key'}, home)):
            self.pkg.state.save('s1', self.before)
            other = relay.SESSION_COORDINATOR.begin_turn(relay.SESSION_COORDINATOR.acquire_conversation(profile_key=home, session_id='s1', platform='tui'), turn_id='turn-1', task_id='task')
            try:
                self.assertNotIn('Title', self.dispatch())
            finally:
                relay.SESSION_COORDINATOR.end_turn(other, outcome='completed')
        self.call.assert_not_called()

    def test_bad_readback_and_racing_state_or_lease_do_not_disclose(self):
        for field, wrong in (('id',43), ('id',True), ('project_id',6), ('project_name','q')):
            self.call.return_value = {'ok':True, 'data':dict(self.record, **{field:wrong})}
            self.assertNotIn('Title', self.dispatch())
        def rebind(*args, **kwargs):
            self.pkg.state.save('s1', dict(self.before, project_id=6))
            self.pkg.state.save('s1', self.before)  # ABA: same identity, new inode
            return {'ok':True,'data':self.record}
        self.call.side_effect = rebind
        self.assertNotIn('Title', self.dispatch())
        def release(*args, **kwargs):
            self.lease.released = True
            return {'ok':True,'data':self.record}
        self.call.side_effect = release
        self.assertNotIn('Title', self.dispatch())
        self.assertEqual(self.call.call_count, 6)
