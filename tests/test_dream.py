"""Offline contracts for Dream (F19), dream_sample discovery, and Sleep dream review."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from reqall import client, mcp_status, state, workflow
from test_plugin import _load


class Context:
    def __init__(self):
        self.tools = {}
        self.hooks = {}
        self.skills = {}
        self.commands = {}

    def register_hook(self, name, handler):
        self.hooks[name] = handler

    def register_tool(self, **kwargs):
        self.tools[kwargs['name']] = kwargs

    def register_command(self, **kwargs):
        self.commands[kwargs['name']] = kwargs

    def register_skill(self, name, path, description=''):
        self.skills[name] = path

    def get_config(self, name):
        return None


class DreamTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {
            'HOME': self.tmp.name,
            'HERMES_HOME': self.tmp.name,
            'XDG_CONFIG_HOME': self.tmp.name,
            'REQALL_SKIP_PROFILE_SYNC': '1',
            'REQALL_PROJECT_NAME': 'org/repo',
            'REQALL_API_KEY': 'k',
        }, clear=True)
        env.start()
        self.addCleanup(env.stop)
        client.reset_session_id_schema_cache()
        self.addCleanup(client.reset_session_id_schema_cache)
        self.pkg = _load()

    def test_dream_skill_and_action_are_registered(self):
        ctx = Context()
        self.pkg.register(ctx)
        self.assertIn('reqall-dream', ctx.skills)
        self.assertIn('dream_sample', self.pkg.REQALL_ACTIONS)
        self.assertIsNotNone(self.pkg.resolve_skill('dream'))
        self.assertIsNotNone(self.pkg.resolve_skill('reqall-dream'))

        skill_res = json.loads(self.pkg._handle_reqall_skill({'name': 'dream'}))
        self.assertTrue(skill_res['ok'])
        self.assertIn('dream_sample', skill_res['body'])
        self.assertIn('body_truncated: true', skill_res['body'])
        self.assertIn('duplicate_candidate', skill_res['body'])
        self.assertIn('project.can_write', skill_res['body'])

        slash = self.pkg._slash_reqall('dream simplify caching')
        self.assertIn('Seed prompt: `simplify caching`', slash)
        self.assertIn('# Dream — Generative Memory Review', slash)

    def test_sleep_skill_covers_dream_review_policy(self):
        ctx = Context()
        self.pkg.register(ctx)
        body = ctx.skills['reqall-sleep'].read_text(encoding='utf-8')
        self.assertIn('## WORK review policy', body)
        self.assertIn('## DREAM review policy', body)
        self.assertIn('keep_dream', body)
        self.assertIn('dream_review', body)
        self.assertIn('Never promote a dream to `spec` or `arch` without', body)

    def test_dream_sample_is_optional_in_mcp_status(self):
        self.assertIn('dream_sample', mcp_status.OPTIONAL_MCP_OPS)
        matched = mcp_status.match_expected([
            *(f'mcp__reqall__{op}' for op in mcp_status.EXPECTED_MCP_OPS),
            'mcp__reqall__dream_sample',
        ])
        self.assertEqual(matched['expected_mcp_tools_missing'], [])
        self.assertIn('mcp__reqall__dream_sample', matched['optional_mcp_tools_present'])

        older = mcp_status.match_expected([f'mcp__reqall__{op}' for op in mcp_status.EXPECTED_MCP_OPS])
        self.assertEqual(older['expected_mcp_tools_missing'], [])
        self.assertEqual(older['optional_mcp_tools_present'], [])

    def test_dream_sample_discovery_and_older_server_fallback(self):
        calls = []

        def rpc_new(method, params=None, env=None, timeout=None):
            if method == 'tools/list':
                return {'ok': True, 'data': {'tools': [
                    {'name': 'dream_sample', 'inputSchema': {'properties': {
                        'project_name': {}, 'prompt': {}, 'include_other_projects': {},
                    }}},
                ]}}
            calls.append((params['name'], params['arguments']))
            return {'ok': True, 'data': {
                'project': {'id': 7, 'name': 'org/repo', 'can_write': True},
                'records': [],
                'existing_dreams': [],
                'stats': {'project_record_count': 5},
            }}

        with patch.object(client, 'mcp_rpc', side_effect=rpc_new):
            res = client.mcp_call('dream_sample', {
                'project_name': 'org/repo',
                'prompt': 'simplify auth',
                'include_other_projects': True,
            })
        self.assertTrue(res['ok'])
        self.assertEqual(calls, [('dream_sample', {
            'project_name': 'org/repo',
            'prompt': 'simplify auth',
            'include_other_projects': True,
        })])

        client.reset_session_id_schema_cache()
        calls.clear()

        def rpc_old(method, params=None, env=None, timeout=None):
            if method == 'tools/list':
                return {'ok': True, 'data': {'tools': [{'name': 'search', 'inputSchema': {'properties': {}}}]}}
            calls.append((params['name'], params['arguments']))
            return {'ok': False, 'error': 'should_not_call'}

        with patch.object(client, 'mcp_rpc', side_effect=rpc_old):
            res_old = client.mcp_call('dream_sample', {'project_name': 'org/repo'})
        self.assertFalse(res_old['ok'])
        self.assertEqual(res_old['error'], 'dream_sample_unavailable')
        self.assertEqual(calls, [])

        client.reset_session_id_schema_cache()
        with patch.object(client, 'mcp_rpc', return_value={'ok': False, 'error': 'network'}):
            res_fail = client.mcp_call('dream_sample', {'project_name': 'org/repo'})
        self.assertFalse(res_fail['ok'])
        self.assertEqual(res_fail['error'], 'tool_discovery_failed')

    def test_dream_writes_do_not_enter_outcome_records_or_satisfy_acknowledge(self):
        sid = 'dream-session'
        state.save(sid, {
            'project_name': 'org/repo',
            'project_id': 7,
            'dirty': True,
            'work_revision': 1,
            'outcome_records': [],
            'outcome_revisions': {},
            'selected_intents': [],
            'written_intents': [],
        })
        dream_result = {
            'ok': True,
            'data': {
                'action': 'created',
                'record': {'id': 501, 'project_id': 7, 'kind': 'dream', 'status': 'open', 'title': 'DREAM: idea'},
            },
        }
        workflow.track_result(sid, 'reqall', {'action': 'upsert_record', 'arguments': {'kind': 'dream'}}, dream_result)
        st = state.load(sid)
        self.assertEqual(st.get('outcome_records', []), [])
        self.assertTrue(st.get('dirty'))

        # Even if a dream ID were manually forced into outcome_records, acknowledge rejects it.
        st['outcome_records'] = [501]
        st['outcome_revisions'] = {'501': 1}
        state.save(sid, st)
        with patch.object(client, 'mcp_call', return_value=dream_result):
            ack = workflow.handle_session(
                {'action': 'acknowledge', 'session_id': sid, 'work_revision': 1, 'record_ids': [501]}
            )
        self.assertFalse(ack['ok'])
        self.assertEqual(ack['error'], 'unverified_outcome')

    def test_partial_dream_link_failure_does_not_block_code_work_acknowledgement(self):
        sid = 'dream-partial-session'
        state.save(sid, {
            'project_name': 'org/repo',
            'project_id': 7,
            'dirty': False,
            'work_revision': 0,
            'outcome_records': [],
            'outcome_revisions': {},
            'selected_intents': [],
            'written_intents': [],
            'pending_write_failures': [],
        })
        partial_dream = {
            'ok': True,
            'data': {
                'action': 'created',
                'record': {'id': 502, 'project_id': 7, 'kind': 'dream', 'status': 'open', 'title': 'DREAM: partial'},
                'links': [{'target_id': 10, 'relationship': 'related', 'action': 'error', 'error': 'not_found'}],
            },
        }
        workflow.track_result(sid, 'reqall', {'action': 'upsert_record', 'arguments': {'kind': 'dream'}}, partial_dream)
        st = state.load(sid)
        self.assertFalse(st.get('dirty'))
        self.assertEqual(st.get('work_revision'), 0)
        self.assertEqual(st.get('pending_write_failures', []), [])

    def test_seeded_dream_prompt_does_not_bootstrap_project_before_dream_sample(self):
        from reqall import hooks
        with patch.object(client, 'upsert_project') as upsert, \
             patch.object(client, 'recall') as recall, \
             patch.object(client, 'unfinished') as unfinished:
            hooks.pre_llm_call(
                session_id='dream-turn-1',
                cwd=self.tmp.name,
                user_message='/reqall dream refactoring the auth layer',
            )
            hooks.pre_llm_call(
                session_id='dream-turn-2',
                cwd=self.tmp.name,
                user_message='dream about refactoring and testing the cache',
            )
            hooks.pre_llm_call(
                session_id='dream-turn-3',
                cwd=self.tmp.name,
                user_message='Please dream about refactoring auth',
            )
        upsert.assert_not_called()
        recall.assert_not_called()
        unfinished.assert_not_called()


if __name__ == '__main__':
    unittest.main()
