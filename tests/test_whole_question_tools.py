"""Offline contracts for recall, unfinished and implications, and their fallbacks."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from reqall import client, hooks, mcp_status

NEW = {'recall': {'query': {}}, 'unfinished': {'project_id': {}}, 'implications': {'entity_id': {}}}
OLD = {'search': {'include_body': {}, 'max_body_chars': {}}, 'list_records': {}, 'impact': {},
       'upsert_project': {}}
HIT = {'id': 5, 'project_id': 7, 'project_name': 'org/repo', 'kind': 'spec', 'title': 'Auth',
       'status': 'open', 'similarity': 0.8, 'body': 'Use tokens.', 'body_chars': 11,
       'links': [{'relation': 'implemented_by', 'id': 6, 'kind': 'work', 'title': 'W', 'status': 'resolved'}],
       'links_total': 1}


def _item(rid, title='T'):
    return {'id': rid, 'kind': 'todo', 'title': title, 'status': 'open', 'updated_at': 'now'}


def _unfinished(sections, gaps=()):
    return {'project': {'id': 7, 'name': 'org/repo'}, 'limit': 5, 'gaps': list(gaps),
            'sections': [{'section': name, 'total': total, 'items': items}
                         for name, total, items in sections]}


class WholeQuestionToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {'HOME': self.tmp.name, 'HERMES_HOME': self.tmp.name,
                                      'XDG_CONFIG_HOME': self.tmp.name, 'REQALL_SKIP_PROFILE_SYNC': '1',
                                      'REQALL_PROJECT_NAME': 'org/repo', 'REQALL_API_KEY': 'k'})
        env.start()
        self.addCleanup(env.stop)
        client.reset_session_id_schema_cache()
        self.addCleanup(client.reset_session_id_schema_cache)
        self.calls = []

    def _server(self, tools, replies=None, listing=True):
        """Fake MCP endpoint: tools/list offers `tools`; tools/call answers from `replies`."""
        replies = replies or {}
        def rpc(method, params=None, env=None, timeout=None):
            if method == 'tools/list':
                if not listing:
                    return {'ok': False, 'error': 'network'}
                return {'ok': True, 'data': {'tools': [
                    {'name': name, 'inputSchema': {'properties': props}} for name, props in tools.items()]}}
            name = params['name']
            self.calls.append((name, params['arguments']))
            if name not in tools:
                return {'ok': False, 'error': {'code': -32602, 'message': f'Unknown tool: {name}'}}
            if name == 'upsert_project':
                return {'ok': True, 'data': {'action': 'created_or_found',
                                             'project': {'id': 7, 'name': params['arguments']['name']}}}
            if name in replies:
                return {'ok': True, 'data': replies[name]}
            return {'ok': False, 'error': 'not_stubbed'}
        stub = patch.object(client, 'mcp_rpc', side_effect=rpc)
        stub.start()
        self.addCleanup(stub.stop)

    def _names(self):
        return [name for name, _ in self.calls]

    def test_recall_is_used_when_offered(self):
        self._server({**OLD, **NEW}, {'recall': {'results': [HIT], 'total': 1}})
        result = client.recall('auth tokens', project_name='org/repo')
        self.assertEqual(self.calls, [('recall', {'query': 'auth tokens', 'limit': 5,
                                                  'project_name': 'org/repo'})])
        self.assertEqual((result['ok'], result['tool']), (True, 'recall'))
        self.assertEqual(result['data']['results'], [HIT])

    def test_recall_falls_back_to_search_on_an_older_server(self):
        self._server(OLD, {'search': {'results': [{'id': 5}]}})
        result = client.recall('auth tokens', project_name='org/repo')
        self.assertEqual(self.calls, [('search', {'query': 'auth tokens', 'limit': 5,
                                                  'project_name': 'org/repo', 'include_body': True,
                                                  'max_body_chars': 2000})])
        self.assertEqual((result['ok'], result['tool']), (True, 'search'))

    def test_failed_discovery_uses_the_older_tools(self):
        self._server({**OLD, **NEW}, {'search': {'results': []}, 'list_records': {'records': []}},
                     listing=False)
        self.assertEqual(client.recall('q')['tool'], 'search')
        self.assertEqual(client.unfinished(7)['tool'], 'list_records')
        self.assertEqual(self._names(), ['search', 'list_records'])

    def test_empty_or_failed_recall_is_not_retried_with_search(self):
        self._server({**OLD, **NEW}, {'recall': {'results': [], 'total': 0}})
        empty = client.recall('nothing relevant', project_name='org/repo')
        self.assertTrue(empty['ok'])
        text = client.format_recall('org/repo', empty)
        self.assertIn('### Recall hits\n(none)', text)
        self.assertIn('do not retry with `search`', text)
        client.reset_session_id_schema_cache()
        self.calls.clear()
        self._server({**OLD, **NEW})
        failed = client.recall('q')
        self.assertFalse(failed['ok'])
        self.assertIn('### Recall\n(unavailable', client.format_recall('org/repo', failed))
        self.assertEqual(self._names(), ['recall'])

    def test_unfinished_is_used_when_offered_else_the_open_listing(self):
        self._server({**OLD, **NEW}, {'unfinished': _unfinished([('open_todos', 1, [_item(3)])])})
        result = client.unfinished(7)
        self.assertEqual(self.calls, [('unfinished', {'project_id': 7, 'limit': client.UNFINISHED_LIMIT})])
        self.assertEqual(result['tool'], 'unfinished')

        client.reset_session_id_schema_cache()
        self.calls.clear()
        self._server(OLD, {'list_records': {'records': [_item(3)]}})
        result = client.unfinished(7)
        self.assertEqual(self.calls, [('list_records', {'project_id': 7, 'status': 'open', 'limit': 10})])
        self.assertEqual(result['tool'], 'list_records')
        self.assertEqual(client.unfinished(None), {'ok': False, 'error': 'no_project_id'})
        self.assertEqual(len(self.calls), 1)

    def test_recall_context_reports_an_unmatched_project(self):
        self._server({**OLD, **NEW}, {'recall': {'results': [HIT], 'total': 1,
                                                 'project': {'name': 'org/typo', 'found': False}}})
        text = client.format_recall('org/typo', client.recall('auth', project_name='org/typo'))
        page = json.loads(text.split('### Recall hits\n')[1].split('\n')[0])
        self.assertEqual(page['results'], [HIT])
        self.assertIn('no readable project named `org/typo`', text)

    def test_unfinished_context_keeps_json_and_trims_the_least_pressing_items(self):
        long = [_item(i, 'x' * 300) for i in range(5)]
        gap = {'rule': 'spec_no_test', 'level': 'should', 'checked': 4, 'flagged_total': 1,
               'flagged': [{'id': 9, 'title': 'Untested'}]}
        quiet = {'rule': 'spec_no_impl', 'level': 'should', 'checked': 4, 'flagged_total': 0, 'flagged': []}
        data = _unfinished([('blocking', 1, [_item(1, 'Blocker')]), ('blocked', 0, []),
                            ('open_issues', 9, long), ('open_todos', 8, list(long))], [gap, quiet])
        text = client.format_recall('org/repo', {'ok': True, 'data': {'results': []}, 'tool': 'recall'},
                                    {'ok': True, 'data': data, 'tool': 'unfinished'})
        page_text = text.split('### Unfinished work\n')[1].split('\n')[0]
        self.assertLessEqual(len(page_text), 2500)
        page = json.loads(page_text)
        sections = {s['section']: s for s in page['sections']}
        self.assertNotIn('blocked', sections)
        self.assertEqual(sections['blocking']['items'], [_item(1, 'Blocker')])
        self.assertEqual((sections['open_issues']['total'], sections['open_todos']['total']), (9, 8))
        self.assertGreater(len(sections['open_issues']['items']), len(sections['open_todos']['items']))
        self.assertEqual([g['rule'] for g in page['gaps']], ['spec_no_test'])
        self.assertTrue(page['recall_truncated'])
        self.assertNotIn('### Open records', text)
        nothing = client.format_recall('org/repo', {'ok': True, 'data': []},
                                       {'ok': True, 'data': _unfinished([('blocked', 0, [])], [quiet]),
                                        'tool': 'unfinished'})
        self.assertNotIn('### Unfinished work', nothing)

    def _turn(self):
        out = hooks.pre_llm_call(session_id='whole-question', cwd=self.tmp.name,
                                 user_message='please implement the auth fix')
        return out['context']

    def test_turn_start_uses_recall_and_unfinished_when_offered(self):
        self._server({**OLD, **NEW}, {'recall': {'results': [HIT], 'total': 1},
                                      'unfinished': _unfinished([('open_todos', 1, [_item(3, 'Ship it')])])})
        context = self._turn()
        self.assertEqual(self._names()[:3], ['upsert_project', 'recall', 'unfinished'])
        self.assertNotIn('search', self._names())
        self.assertNotIn('list_records', self._names())
        self.assertEqual(self.calls[1][1]['project_name'], 'org/repo')
        self.assertEqual(self.calls[2][1]['project_id'], 7)
        self.assertIn('### Recall hits', context)
        self.assertIn('Use tokens.', context)
        self.assertIn('### Unfinished work', context)
        self.assertIn('Ship it', context)

    def test_turn_start_falls_back_on_an_older_server(self):
        self._server(OLD, {'search': {'results': [{'id': 5, 'title': 'Auth', 'body': 'Use tokens.'}]},
                           'list_records': {'records': [_item(3, 'Ship it')]}})
        context = self._turn()
        self.assertEqual(self._names()[:3], ['upsert_project', 'search', 'list_records'])
        for name in NEW:
            self.assertNotIn(name, self._names())
        self.assertIn('### Search hits', context)
        self.assertIn('### Open records', context)
        self.assertIn('Ship it', context)

    def test_host_status_never_requires_the_new_tools(self):
        expected = list(mcp_status.EXPECTED_MCP_TOOLS)
        older = mcp_status.match_expected(expected)
        self.assertEqual(older['expected_mcp_tools_missing'], [])
        self.assertEqual(older['optional_mcp_tools_present'], [])
        newer = mcp_status.match_expected(expected + ['mcp__Reqall__recall', 'mcp__reqall__unfinished',
                                                      'mcp__reqall__implications', 'mcp__reqall__other'])
        self.assertEqual(newer['expected_mcp_tools_missing'], [])
        self.assertEqual(newer['optional_mcp_tools_present'],
                         ['mcp__reqall__implications', 'mcp__reqall__recall', 'mcp__reqall__unfinished'])
        self.assertEqual(newer['extra_reqall_mcp_tools'], ['mcp__reqall__other'])


if __name__ == '__main__':
    unittest.main()
