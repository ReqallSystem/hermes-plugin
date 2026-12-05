"""Exercise the Hermes event payloads without a real profile or service."""
import os
import tempfile
import unittest
from unittest.mock import patch

from reqall import client, hooks, state, workflow


class HookParity(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, {'HOME': temp.name, 'HERMES_HOME': temp.name,
                                     'REQALL_PROJECT_NAME': 'org/repo'}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        hooks.on_session_start(session_id='p')
        state.update('p', lambda st: st.update(project_id=7))
        network = patch.object(client, 'mcp_call', side_effect=AssertionError('unexpected network'))
        network.start()
        self.addCleanup(network.stop)

    def test_parallel_edit_is_not_covered_by_an_earlier_submission(self):
        for tool, args in [('reqall', {'action': 'upsert_record'}), ('mcp__Reqall__upsert_record', {})]:
            with self.subTest(tool=tool):
                event = dict(session_id='p', tool_call_id='tc')
                before = state.mark_dirty('p', 'before.py')['work_revision']
                hooks.pre_tool_call(tool, args, **event)
                after = state.mark_dirty('p', 'after.py')['work_revision']
                hooks.post_tool_call(tool, args, **event, result={'ok': True, 'data': {'record': {
                    'id': 10, 'project_id': 7, 'kind': 'info', 'title': 'Existing'}}})
                self.assertEqual(state.load('p')['outcome_revisions']['10'], before)
                result = workflow.handle_session(dict(action='acknowledge', work_revision=after,
                                                      record_ids=[10], session_id='p'))
                self.assertEqual(result.get('error'), 'stale_outcome')

    def test_delegate_transport_is_not_completed_work(self):
        for action in ('spawn', 'list', 'steer', 'stop', 'continue'):
            hooks.post_tool_call('delegate_task', args={'action': action}, result={'ok': True}, session_id='p')
        self.assertFalse(state.load('p')['dirty'])

    def test_subagent_completion_is_one_parent_activity_not_a_child_write(self):
        rev = state.load('p')['work_revision']
        event = dict(parent_session_id='p', child_session_id='child')
        hooks.subagent_start(child_goal='Investigate a bug', **event)
        hooks.subagent_stop(child_status='completed', child_summary='A finding', **event)
        hooks.subagent_stop(child_status='completed', child_summary='A finding', **event)
        self.assertEqual(state.load('p')['work_revision'], rev + 1)
        self.assertTrue(state.load('p')['delegate_activity'])
        self.assertFalse(state.load('child')['dirty'])

    def test_documenter_is_advisory_and_never_acknowledges(self):
        rev = state.mark_dirty('p', 'before.py')['work_revision']
        event = dict(parent_session_id='p', child_session_id='child')
        hooks.subagent_start(child_goal='reqall-documenter: save findings', **event)
        self.assertIn('in progress', hooks.pre_verify(session_id='p')['message'])
        hooks.subagent_stop(child_status='completed', child_summary='Documented: #34 info "Note" (updated)', **event)
        st = state.load('p')
        self.assertTrue(st['dirty'])
        self.assertEqual(st['work_revision'], rev)
        self.assertNotIn(34, st.get('outcome_records', []))
        state.update('p', lambda st: st.update(persist_nudge_sent=False))
        self.assertIn('#34', hooks.pre_verify(session_id='p')['message'])

    def test_acknowledged_edit_is_not_reopened_by_same_turn_changed_paths(self):
        state.mark_dirty('p', 'before.py')
        rec = {'id': 12, 'kind': 'test', 'project_id': 7}
        hooks.post_tool_call('reqall', args={'action': 'upsert_record'}, session_id='p',
                             result={'ok': True, 'data': rec})
        self.assertIn('#12', hooks.pre_verify(session_id='p')['message'])
        state.update('p', lambda st: st.update(persist_nudge_sent=False))
        with patch.object(client, 'mcp_call', side_effect=[{'ok': True, 'data': rec},
                                                          {'ok': True, 'data': {'links': []}}]):
            result = workflow.handle_session(dict(action='acknowledge', record_ids=[12], session_id='p',
                                                  work_revision=state.load('p')['work_revision']))
        self.assertTrue(result['ok'])
        self.assertIsNone(hooks.pre_verify(session_id='p', changed_paths=['before.py']))
        self.assertIsNotNone(hooks.pre_verify(session_id='p', changed_paths=['before.py', 'missed.py']))

    def test_successful_bookkeeping_only_is_quiet(self):
        for cmd in ('git add . && git commit -m "saved" && git push', 'gh pr merge 5'):
            hooks.post_tool_call('terminal', args={'command': cmd}, result={'exit_code': 0}, session_id='p')
        self.assertFalse(state.load('p')['dirty'])
        for cmd, code in [('git push', 1), ('git add . && python build.py', 0),
                          ('git push --receive-pack=custom', 0), ('git add . > log', 0)]:
            before = state.load('p')['work_revision']
            hooks.post_tool_call('terminal', args={'command': cmd}, result={'exit_code': code}, session_id='p')
            self.assertGreater(state.load('p')['work_revision'], before)

    def test_orphaned_identified_write_has_no_coverage(self):
        hooks.post_tool_call(tool_name='reqall', args={'action': 'upsert_record'}, session_id='p',
                             tool_call_id='lost', result={'ok': True, 'data': {'id': 10, 'project_id': 7, 'kind': 'info'}})
        st = state.load('p')
        self.assertIn(10, st['outcome_records'])
        self.assertNotEqual(st['outcome_revisions']['10'], st['work_revision'])
