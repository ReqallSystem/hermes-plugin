import os
import tempfile
import unittest
from unittest.mock import patch

from reqall import client, hooks, state
from reqall.review import REVIEW_REQUEST


class ReadOnlyReviewTurn(unittest.TestCase):
    def test_exact_review_turn_leaves_pending_work_and_subscription_cursor_alone(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, {
            'HOME': home, 'HERMES_HOME': home, 'REQALL_PROJECT_NAME': 'org/test'
        }, clear=True), patch.object(client, 'mcp_call') as remote:
            hooks.on_session_start(session_id='one')
            state.update('one', lambda s: s.update(project_id=7, subscribed_project_id=7))
            revision = state.mark_dirty('one', 'important.py')['work_revision']
            reply = hooks.pre_llm_call(user_message=REVIEW_REQUEST, session_id='one')
            assert reply is not None
            context = reply['context']
            self.assertIn('org/test', context)
            self.assertIn('one', context)
            self.assertNotIn('Persist meaningful work', context)
            self.assertIsNone(hooks.pre_verify(session_id='one'))
            remote.assert_not_called()
            self.assertTrue(state.load('one')['dirty'])
            self.assertEqual(revision, state.load('one')['work_revision'])
            hooks.pre_llm_call(user_message='hello', session_id='one')
            self.assertIsNotNone(hooks.pre_verify(session_id='one'))
