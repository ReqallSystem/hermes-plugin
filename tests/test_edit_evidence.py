"""File evidence through post-tool, verified reconciliation, and the host gate."""
import json
import os
import tempfile
import unittest
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from reqall import client, hooks, state, workflow


class EditEvidence(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {'HERMES_HOME': root, 'HOME': root}, clear=True))
        state.update('s', lambda st: st.update(project_name='org/repo', project_id=7))
        self.event: dict[str, Any] = dict(session_id='s', host_context=SimpleNamespace(session_cwd=lambda: '/session'))

    def test_two_file_ack_quiet_until_reedit(self):
        result = {'success': True, 'files_modified': ['/session/a', 'sub/../b', './a']}
        hooks.post_tool_call('patch', {'mode': 'patch'}, json.dumps(result), **self.event)
        current = state.load('s')
        self.assertEqual(current['touched_paths'], ['/session/a', '/session/b'])
        self.assertEqual(current['work_revision'], 1)
        changed = dict(changed_paths=['./a', '/session/b'], **self.event)
        self.assertIsNotNone(hooks.pre_verify(**changed))
        rec = {'id': 12, 'kind': 'test', 'project_id': 7}
        hooks.post_tool_call('reqall', {'action': 'upsert_record'}, {'ok': True, 'data': rec}, **self.event)
        with patch.object(client, 'mcp_call', side_effect=[{'ok': True, 'data': rec}, {'ok': True, 'data': {'links': []}}]):
            self.assertTrue(workflow.handle_session(dict(action='acknowledge', record_ids=[12], session_id='s', work_revision=1))['ok'])
        self.assertIsNone(hooks.pre_verify(**changed))
        hooks.post_tool_call('write_file', {'path': 'not-the-landed-path'}, {'resolved_path': '/session/b'}, **self.event)
        self.assertEqual(state.load('s')['touched_paths'], ['/session/b'])
        self.assertEqual(state.load('s')['work_revision'], 2)
        self.assertTrue(state.load('s')['dirty'])
        self.assertIsNotNone(hooks.pre_verify(**changed))

    def test_terminal_activity_records_only_its_kind(self):
        for code in (0, 1):
            sid = str(code)
            hooks.post_tool_call('terminal', {'command': 'write --secret private-value && finish'},
                                 {'exit_code': code, 'output': 'private-output'}, session_id=sid,
                                 status='success' if code == 0 else 'error')
            st = state.load(sid)
            self.assertEqual(st['work_revision'], 1)
            self.assertTrue(st['dirty'])
            self.assertEqual(st['touched_paths'], [])
            response = hooks.pre_verify(session_id=sid)
            assert response is not None
            nudge = response['message']
            self.assertIn('terminal', nudge)
            for text in (nudge, json.dumps(st)):
                self.assertNotIn('private-', text)
                self.assertNotIn('--secret', text)

    def test_patch_headers_only_as_fallback(self):
        body = '*** Begin Patch\n***Move File: old -> new\n*** Delete File: gone\n*** Add File: added\n+*** Delete File: fake\n*** End Patch'
        args = {'mode': 'patch', 'patch': body}
        hooks.post_tool_call('patch', args, 'OK', **self.event)
        self.assertEqual(set(state.load('s')['touched_paths']), {'/session/' + p for p in ('old', 'new', 'gone', 'added')})
        hooks.post_tool_call('patch', args, {'success': False, 'error': 'Apply phase failed',
                             'files_modified': ['old -> new'], 'files_deleted': ['gone']}, status='error', session_id='partial')
        self.assertEqual(set(state.load('partial')['touched_paths']), {'old', 'new', 'gone'})
        self.assertEqual(state.load('partial')['work_revision'], 1)

    def test_reported_no_change_is_not_an_edit(self):
        hooks.post_tool_call('patch', {'path': 'untouched'}, json.dumps({'success': True, 'no_change': True,
                             'files_modified': ['/session/untouched']}), **self.event)
        self.assertFalse(state.load('s')['dirty'])

    def test_explicit_workdir_and_missing_cwd_never_use_process_directory(self):
        def unavailable():
            raise RuntimeError('no invoking session')
        ctx = SimpleNamespace(session_cwd=unavailable)
        args = {'path': 'requested'}
        for sid, directory, expected in [('one', '/invoking', '/invoking/landed'),
                                          ('two', None, 'landed')]:
            hooks.post_tool_call('write_file', args, {'bytes_written': 2, 'resolved_path': './landed'},
                                 session_id=sid, workdir=directory, host_context=ctx)
            self.assertEqual(state.load(sid)['touched_paths'], [expected])

    def test_unknown_changes_merge_even_after_a_nudge(self):
        hooks.post_tool_call('patch', {}, {'success': True}, **self.event)
        self.assertTrue(state.load('s')['dirty'])
        self.assertIsNotNone(hooks.pre_verify(**self.event))
        self.assertIsNone(hooks.pre_verify(changed_paths=['missed'], attempt=1, **self.event))
        self.assertEqual(state.load('s')['touched_paths'], ['/session/missed'])
