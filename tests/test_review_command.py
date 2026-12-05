"""Offline dispatch tests for the explicit, read-only review turn."""
import importlib
import unittest
from types import SimpleNamespace
from typing import Any
from unittest import mock

from test_plugin import _load
from test_registration import Context


class ReviewContext(Context):
    def __init__(self):
        super().__init__()
        self.commands = {}
        self.session_surface = mock.Mock(return_value='telegram')
        self.inject_message = mock.Mock(return_value=True)

    def register_command(self, **kwargs):
        self.commands[kwargs['name']] = kwargs['handler']


class ReviewCommandTests(unittest.TestCase):
    def setUp(self):
        self.ctx = ReviewContext()
        self.pkg = _load()
        self.pkg.register(self.ctx)
        self.command = self.ctx.commands['reqall']
        self.prompt = importlib.import_module(self.pkg.__name__ + '.reqall.review').REVIEW_REQUEST

    def test_only_the_dispatch_key_addresses_the_review(self):
        reply = self.command('review', session_key='route:chat:topic')
        self.ctx.inject_message.assert_called_once_with(self.prompt, role='user', session_key='route:chat:topic')
        self.assertIn('queued in this session', reply)

    def test_unaddressed_review_and_unkeyed_classic_repl_are_refused(self):
        for key in (None, '', '   '):
            self.assertIn('No read-only review was queued', self.command('review', session_key=key))
        self.ctx.session_surface.return_value = 'cli'
        self.assertIn('No read-only review was queued', self.command('review', session_key='foreign'))
        self.ctx.inject_message.assert_not_called()

    def test_host_refusal_or_failure_is_not_retried(self):
        for side_effect in ([False], TypeError('old signature'), RuntimeError('routing unavailable')):
            self.ctx.inject_message.reset_mock()
            self.ctx.inject_message.side_effect = side_effect
            reply = self.command('review', session_key='existing')
            self.assertIn('No read-only review was queued', reply)
            self.ctx.inject_message.assert_called_once_with(self.prompt, role='user', session_key='existing')

    def test_other_verbs_and_extra_review_arguments_remain_display_only(self):
        with mock.patch.object(self.pkg, '_handle_status', return_value='status'), \
             mock.patch.object(self.pkg.client, 'mcp_call', return_value={}):
            for args in ('', 'status', 'check', 'context', 'intend', 'persist', 'document', 'triage',
                         'sleep', 'sleep org/project', 'prompt', 'ensure-install', 'clear-dirty',
                         'review other/project', 'unknown'):
                self.assertTrue(self.command(args, session_key='existing'))
        self.ctx.inject_message.assert_not_called()

    def test_installed_hermes_dispatch_and_injector_route_offline(self):
        try:
            from hermes_cli.plugin_command_dispatch import invoke_plugin_command
            from hermes_cli.plugins_context import PluginContext
        except ImportError:
            self.skipTest('Hermes host not installed')
        # Use the production dispatcher and routing implementation. Only the live
        # gateway delivery endpoint and its permission lookup are replaced.
        delivery = mock.Mock(return_value=True)
        manager = SimpleNamespace(_cli_ref=None, has_tui_message_injector=False,
                                  has_gateway_message_injector=True, home_path='/fixture',
                                  inject_gateway_message=delivery)
        fixture: Any = SimpleNamespace(_manager=manager, plugin_id='reqall', _gateway_injection_allowed=lambda: True)
        self.ctx.inject_message.side_effect = lambda *a, **kw: PluginContext.inject_message(fixture, *a, **kw)
        reply = invoke_plugin_command(self.command, 'review', source=None, platform='telegram',
                                      session_id='not-a-route', session_key='chat:original:topic')
        self.assertIn('queued in this session', reply)
        delivery.assert_called_once_with(session_key='chat:original:topic', plugin_home='/fixture',
                                         content=self.prompt, plugin_id='reqall')

        # The same injector would ignore this key if a classic REPL were attached.
        local_queue = mock.Mock()
        manager._cli_ref = SimpleNamespace(session_id='different-session', _pending_input=local_queue)
        self.ctx.session_surface.side_effect = lambda: PluginContext.session_surface(fixture)
        reply = invoke_plugin_command(self.command, 'review', platform='telegram', session_key='chat:original:topic')
        self.assertIn('No read-only review was queued', reply)
        local_queue.put.assert_not_called()
        self.assertEqual(delivery.call_count, 1)
