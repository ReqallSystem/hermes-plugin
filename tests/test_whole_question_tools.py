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

    def test_mixed_server_uses_each_tool_it_offers_and_falls_back_for_the_rest(self):
        self._server({**OLD, 'recall': NEW['recall']},
                     {'recall': {'results': [HIT]}, 'list_records': {'records': [_item(3, 'Ship it')]}})
        context = self._turn()
        self.assertEqual(self._names()[:3], ['upsert_project', 'recall', 'list_records'])
        self.assertIn('### Recall hits', context)
        self.assertIn('### Open records', context)
        self.assertEqual(client.mcp_call('implications', {'entity_id': 5})['error'], 'implications_unavailable')

        client.reset_session_id_schema_cache()
        self.calls.clear()
        self._server({**OLD, 'unfinished': {}, 'implications': {}},
                     {'search': {'results': []}, 'unfinished': _unfinished([('open_todos', 1, [_item(3)])]),
                      'implications': {'affected': [], 'governed_by': [], 'see_also': []}})
        self.assertEqual(client.recall('q')['tool'], 'search')
        self.assertEqual(client.unfinished(7)['tool'], 'unfinished')
        self.assertTrue(client.mcp_call('implications', {'entity_id': 5})['ok'])
        self.assertEqual(self._names(), ['search', 'unfinished', 'implications'])

    def _listing(self, pages):
        """tools/list answers from `pages` (cursor -> reply); tools/call records and succeeds."""
        listed = []
        def rpc(method, params=None, env=None, timeout=None):
            if method == 'tools/list':
                listed.append((params or {}).get('cursor'))
                reply = pages[(params or {}).get('cursor')]
                return reply() if callable(reply) else reply
            self.calls.append((params['name'], params['arguments']))
            return {'ok': True, 'data': {'results': []}}
        stub = patch.object(client, 'mcp_rpc', side_effect=rpc)
        stub.start()
        self.addCleanup(stub.stop)
        return listed

    def test_tool_advertised_without_properties_is_offered(self):
        self._listing({None: {'ok': True, 'data': {'tools': [
            {'name': 'recall', 'inputSchema': {'type': 'object'}}, {'name': 'unfinished'}]}}})
        self.assertTrue(client.tool_offered('recall'))
        self.assertTrue(client.tool_offered('unfinished'))
        self.assertFalse(client.tool_offered('implications'))
        self.assertEqual(client.recall('q')['tool'], 'recall')
        self.assertEqual(self._names(), ['recall'])

    def test_discovery_reads_every_page_once(self):
        page = lambda names, cursor=None: {'ok': True, 'data': {
            'tools': [{'name': n, 'inputSchema': {'properties': {}}} for n in names],
            **({'nextCursor': cursor} if cursor else {})}}
        listed = self._listing({None: page(['search'], 'p2'), 'p2': page(['recall'], 'p3'),
                                'p3': page(['unfinished'])})
        self.assertEqual(client.recall('q')['tool'], 'recall')
        self.assertTrue(client.tool_offered('unfinished'))
        self.assertTrue(client.tool_offered('search'))
        self.assertEqual(listed, [None, 'p2', 'p3'])

    def test_discovery_stops_at_the_page_cap(self):
        endless = lambda: {'ok': True, 'data': {'tools': [{'name': 'search'}], 'nextCursor': f'c{len(listed)}'}}
        pages = type('Pages', (dict,), {'__missing__': lambda self, key: endless})()
        listed = self._listing(pages)
        self.assertTrue(client.tool_offered('search'))
        self.assertEqual(len(listed), client.DISCOVERY_MAX_PAGES)

    def test_failed_page_fails_discovery_and_the_next_call_retries(self):
        page = {'ok': True, 'data': {'tools': [{'name': 'search'}], 'nextCursor': 'p2'}}
        second = [{'ok': False, 'error': 'network'},
                  {'ok': True, 'data': {'tools': [{'name': 'recall'}]}}]
        listed = self._listing({None: page, 'p2': lambda: second.pop(0)})
        # A partial list must not be cached as if recall were absent.
        self.assertFalse(client.tool_offered('recall'))
        self.assertTrue(client.tool_offered('recall'))
        self.assertEqual(listed, [None, 'p2', None, 'p2'])

    def test_explicit_action_tells_failed_discovery_from_confirmed_absence(self):
        for failure in ({'ok': False, 'error': 'http_401'}, {'ok': False, 'error': 'network'},
                        {'ok': True, 'data': {'tools': 'nope'}}):
            with self.subTest(failure=failure):
                client.reset_session_id_schema_cache()
                with patch.object(client, 'mcp_rpc', return_value=failure) as rpc:
                    for name, fallback in (('recall', 'search'), ('unfinished', 'list_records'),
                                           ('implications', 'impact')):
                        reply = client.mcp_call(name, {'query': 'q'})
                        self.assertEqual((reply['ok'], reply['error']), (False, 'tool_discovery_failed'))
                        self.assertIn(fallback, reply['detail'])
                        self.assertNotIn('does not offer', reply['detail'])
                    self.assertTrue(all(call.args[0] == 'tools/list' for call in rpc.call_args_list))
        client.reset_session_id_schema_cache()
        with patch.object(client, 'mcp_rpc', return_value={'ok': False, 'error': 'http_401'}):
            self.assertIn('http_401', client.mcp_call('recall', {'query': 'q'})['detail'])
        client.reset_session_id_schema_cache()
        self._server(OLD)
        absent = client.mcp_call('recall', {'query': 'q'})
        self.assertEqual(absent['error'], 'recall_unavailable')
        self.assertIn('does not offer', absent['detail'])
        self.assertEqual(self.calls, [])

    def test_failed_unfinished_is_reported_and_not_retried_with_the_open_listing(self):
        self._server({**OLD, **NEW}, {'recall': {'results': [HIT]}})  # unfinished: not_stubbed failure
        context = self._turn()
        self.assertIn('unfinished', self._names())
        self.assertNotIn('list_records', self._names())
        self.assertIn('### Unfinished work\n(unavailable: not_stubbed)', context)
        self.assertIn('does not mean nothing is open', context)
        hits = {'ok': True, 'data': {'results': []}, 'tool': 'recall'}
        failed = client.format_recall('org/repo', hits, {'ok': False, 'tool': 'unfinished',
                                      'error': {'code': 'internal', 'message': 'boom'}})
        empty = client.format_recall('org/repo', hits, {'ok': True, 'tool': 'unfinished',
                                                        'data': _unfinished([])})
        self.assertIn('(unavailable: boom)', failed)
        self.assertNotIn('### Unfinished work', empty)
        older = client.format_recall('org/repo', hits, {'ok': False, 'tool': 'list_records', 'error': 'network'})
        self.assertIn('### Open records\n(unavailable: network)', older)

    def _hit(self, rid, body, links):
        link = {'relation': 'implemented_by', 'id': 1, 'kind': 'work', 'title': 'L' * 150, 'status': 'resolved'}
        return {**HIT, 'id': rid, 'body': body, 'links': [dict(link, id=n) for n in range(links)],
                'links_total': links + 3}

    def _page(self, rows, **extra):
        result = {'ok': True, 'tool': 'recall', 'data': {'results': rows, 'total': len(rows), **extra}}
        text = client.format_recall('org/repo', result).split('### Recall hits\n')[1].split('\n')[0]
        self.assertLessEqual(len(text), 3500)
        return json.loads(text)

    def test_recall_trims_link_details_before_bodies_and_hits(self):
        rows = [self._hit(n, f'body {n}', 5) for n in range(5)]
        page = self._page(rows, has_more=False)
        self.assertEqual([r['id'] for r in page['results']], [0, 1, 2, 3, 4])
        self.assertEqual([r['body'] for r in page['results']], [f'body {n}' for n in range(5)])
        trimmed = [r for r in page['results'] if r.get('links_truncated')]
        self.assertTrue(trimmed)
        for row in trimmed:
            self.assertEqual((row['links'], row['links_total']), ([], 8))
        self.assertFalse(page['has_more'])
        self.assertNotIn('omitted_hits', page)
        self.assertEqual(len(rows[0]['links']), 5)  # the caller's result is untouched

    def test_recall_counts_hits_it_cut_and_does_not_claim_the_page_is_complete(self):
        rows = [dict(self._hit(n, 'b', 0), title='T' * 900) for n in range(6)]
        page = self._page(rows, has_more=False)
        shown = len(page['results'])
        self.assertLess(shown, 6)
        self.assertEqual(page['omitted_hits'], 6 - shown)
        self.assertEqual(page['total'], 6)
        self.assertTrue(page['has_more'])
        self.assertTrue(page['recall_truncated'])
        # search rows without has_more gain the count but no invented pagination field
        plain = client.format_recall('org/repo', {'ok': True, 'data': {'results': rows}})
        plain = json.loads(plain.split('### Search hits\n')[1].split('\n')[0])
        self.assertEqual(plain['omitted_hits'], 6 - len(plain['results']))
        self.assertNotIn('has_more', plain)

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
