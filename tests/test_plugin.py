"""Unit tests — offline, no network."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
PKG = "hermes_reqall_plugin_test"


def _load():
    if PKG in sys.modules and hasattr(sys.modules[PKG], "reqall"):
        return sys.modules[PKG]
    init = ROOT / "__init__.py"
    spec = importlib.util.spec_from_file_location(
        PKG, init, submodule_search_locations=[str(ROOT)]
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = PKG
    mod.__path__ = [str(ROOT)]  # type: ignore[attr-defined]
    sys.modules[PKG] = mod
    spec.loader.exec_module(mod)
    return mod


class ReqallPluginTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pkg = _load()
        cls.project = importlib.import_module(f"{PKG}.reqall.project")
        cls.client = importlib.import_module(f"{PKG}.reqall.client")
        cls.hooks = importlib.import_module(f"{PKG}.reqall.hooks")
        cls.state = importlib.import_module(f"{PKG}.reqall.state")
        cls.config = importlib.import_module(f"{PKG}.reqall.config")
        cls.mcp_status = importlib.import_module(f"{PKG}.reqall.mcp_status")

    def test_resolve_project_override(self):
        name = self.project.resolve_project_name(
            "/tmp", env={"REQALL_PROJECT_NAME": "Acme/Widget"}
        )
        self.assertEqual(name, "Acme/Widget")

    def test_normalize_git_remote_shapes(self):
        self.assertEqual(
            self.project._normalize_remote("git@github.com:Org/Repo.git"),
            "Org/Repo",
        )
        self.assertEqual(
            self.project._normalize_remote("https://github.com/Org/Repo.git"),
            "Org/Repo",
        )

    def test_trivial_prompts(self):
        self.assertTrue(self.hooks.is_trivial_prompt("hi"))
        self.assertTrue(self.hooks.is_nontrivial_prompt("please implement the auth fix"))
        self.assertFalse(self.hooks.is_nontrivial_prompt("ok"))

    def test_recall_schema_is_per_endpoint_and_retries_discovery(self):
        self.client.reset_session_id_schema_cache()
        self.addCleanup(self.client.reset_session_id_schema_cache)
        schemas = iter([None, {'include_body': {}, 'max_body_chars': {}, 'status': {}}, {}])
        def rpc(method, params, **kwargs):
            if method == 'tools/call':
                return {'ok': True, 'data': params['arguments']}
            props = next(schemas)
            if props is None:
                return {'ok': False, 'error': 'network'}
            return {'ok': True, 'data': {'tools': [
                {'name': 'search', 'inputSchema': {'properties': props}}]}}

        with mock.patch.object(self.client, 'mcp_rpc', side_effect=rpc):
            env = {'REQALL_URL': 'https://new.example'}
            basic = {'query': 'q', 'limit': 5}
            self.assertEqual(self.client.search('q', env=env)['data'], basic)
            self.assertEqual(self.client.search('q', env=env)['data'],
                             dict(basic, include_body=True, max_body_chars=2000))
            args = dict(basic, status='open', include_body=False)
            self.assertEqual(self.client.mcp_call('search', args, env=env)['data'], args)
            old = self.client.mcp_call('search', args, env={'REQALL_URL': 'https://old.example'})
            self.assertEqual(old['data'], basic)
            self.assertIn('status', old['warning'])

    def _schema_calls(self, properties):
        self.client.reset_session_id_schema_cache()
        self.addCleanup(self.client.reset_session_id_schema_cache)
        calls = []
        def rpc(method, params, **kwargs):
            if method == 'tools/list':
                return {'ok': True, 'data': {'tools': [
                    {'name': name, 'inputSchema': {'properties': fields}}
                    for name, fields in properties.items()]}}
            calls.append((params['name'], params['arguments']))
            return {'ok': True, 'data': []}
        stub = mock.patch.object(self.client, 'mcp_rpc', side_effect=rpc)
        stub.start()
        self.addCleanup(stub.stop)
        return calls

    def test_modern_actions(self):
        calls = self._schema_calls({
            'impact': {'direction': {'enum': ['semantic', 'incoming']}},
            'upsert_record': {'project_name': {}}, 'check_project': {'project_name': {}}})
        project = {'project_name': 'org/repo'}
        update = dict(project, id=42, project_id=2)
        for action, arguments in [('impact', {'entity_id': 1}),
                                  ('impact', {'entity_id': 1, 'direction': 'incoming'}),
                                  ('upsert_record', update), ('check_project', project)]:
            reply = self.pkg._handle_reqall_action({'action': action, 'arguments': arguments})
            self.assertTrue(json.loads(reply)['ok'], reply)
        self.assertEqual(calls, [('impact', {'entity_id': 1, 'direction': 'semantic'}),
                                 ('impact', {'entity_id': 1, 'direction': 'incoming'}),
                                 ('upsert_record', update), ('check_project', project)])

    def test_whole_question_actions_reach_a_server_that_offers_them(self):
        calls = self._schema_calls({'recall': {'query': {}}, 'unfinished': {'project_id': {}},
                                    'implications': {'entity_id': {}}})
        sent = [('recall', {'query': 'auth', 'project_name': 'org/repo'}),
                ('unfinished', {'project_id': 2}), ('implications', {'entity_id': 9})]
        for action, arguments in sent:
            reply = self.pkg._handle_reqall_action({'action': action, 'arguments': arguments,
                                                    'session_id': 'whole-question'})
            self.assertTrue(json.loads(reply)['ok'], reply)
        # Read-only: sent as given, with no session_id attached.
        self.assertEqual(calls, sent)

    def test_whole_question_actions_name_the_fallback_on_an_older_server(self):
        calls = self._schema_calls({'search': {}, 'impact': {}, 'list_records': {}})
        for action, fallback in [('recall', 'search'), ('unfinished', 'list_records'),
                                 ('implications', 'impact')]:
            reply = json.loads(self.pkg._handle_reqall_action({'action': action, 'arguments': {}}))
            self.assertFalse(reply['ok'])
            self.assertEqual(reply['error'], f'{action}_unavailable')
            self.assertIn(fallback, reply['detail'])
        self.assertEqual(calls, [])

    def test_partial_schema_preserves_project_guards(self):
        calls = self._schema_calls({'search': {'include_body': {}},
                                    'impact': {'direction': {'enum': ['outgoing']}},
                                    'check_project': {'project_id': {}}})
        self.client.mcp_call('search', {'query': 'q', 'max_body_chars': 50})
        self.client.mcp_call('impact', {'entity_id': 1, 'direction': 'semantic'})
        for tool in ('check_project', 'upsert_record'):
            denied = self.client.mcp_call(tool, {'project_name': 'wrong', 'project_id': 1})
            self.assertFalse(denied['ok'])
            self.client.mcp_call(tool, {'project_id': 1})
        self.assertEqual(calls, [('search', {'query': 'q', 'include_body': True}),
                                 ('impact', {'entity_id': 1}), ('check_project', {'project_id': 1}),
                                 ('upsert_record', {'project_id': 1})])

    def test_recall_keeps_complete_rows(self):
        rows = [{'id': 1, 'body': 'no results ' * 500}, {'id': 2, 'body': 'intact'}]
        text = self.client.format_recall('org/repo', self.client.normalize_result({'results': rows}))
        page = text.split('### Search hits\n')[1].split('\n')[0]
        self.assertLessEqual(len(page), 3500)
        self.assertEqual(json.loads(page)['results'], [{'id': 1, 'body_truncated': True}, rows[1]])
        self.assertIn('body', rows[0])

    def test_format_recall(self):
        text = self.client.format_recall(
            "demo/proj",
            {"ok": True, "text": '[{"title":"BUG: x"}]'},
            {"ok": True, "text": "[]"},
        )
        self.assertIn("demo/proj", text)
        self.assertIn("Search hits", text)

    def test_state_dirty_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict("os.environ", {"HERMES_HOME": tmp}):
                sid = "test-sess"
                self.state.mark_dirty(sid, "/tmp/a.py")
                st = self.state.load(sid)
                self.assertTrue(st["dirty"])
                self.assertIn("/tmp/a.py", st["touched_paths"])
                self.state.clear_dirty(sid)
                st2 = self.state.load(sid)
                self.assertFalse(st2["dirty"])

    def test_mcp_call_auth_missing(self):
        with mock.patch(f"{PKG}.reqall.client.api_key", return_value=""):
            res = self.client.mcp_call("search", {"query": "x"})
        self.assertFalse(res["ok"])
        self.assertEqual(res["error"], "auth_missing")

    def test_register_passes_path_not_str(self):
        skill_calls = []

        class Ctx:
            def register_hook(self, name, fn):
                pass

            def register_tool(self, **kwargs):
                pass

            def register_command(self, **kwargs):
                pass

            def register_skill(self, name, path, description=""):
                skill_calls.append((name, path, description))
                # Mimic Hermes: Path required
                if not hasattr(path, "exists"):
                    raise AttributeError("'str' object has no attribute 'exists'")
                if not path.exists():
                    raise FileNotFoundError(path)

        with mock.patch.dict("os.environ", {"REQALL_SKIP_PROFILE_SYNC": "1", "HOME": "/tmp"}):
            self.pkg.register(Ctx())
        self.assertGreaterEqual(len(skill_calls), 6)
        for name, path, desc in skill_calls:
            self.assertIsInstance(path, Path, msg=f"{name} got {type(path)}")
            self.assertTrue(path.exists())
            self.assertTrue(str(path).endswith("SKILL.md"))

    def test_register_smoke(self):
        calls = []

        class Ctx:
            def register_hook(self, name, fn):
                calls.append(("hook", name))

            def register_tool(self, **kwargs):
                calls.append(("tool", kwargs["name"]))

            def register_command(self, **kwargs):
                calls.append(("cmd", kwargs["name"]))

            def register_skill(self, name, path, description=""):
                calls.append(("skill", name, type(path).__name__))

        with mock.patch.dict("os.environ", {"REQALL_SKIP_PROFILE_SYNC": "1", "HOME": "/tmp"}):
            self.pkg.register(Ctx())
        kinds = {c[0] for c in calls}
        self.assertIn("hook", kinds)
        self.assertIn("tool", kinds)
        self.assertIn("cmd", kinds)
        self.assertIn("skill", kinds)
        self.assertIn(("tool", "reqall_status"), calls)
        self.assertIn(("tool", "reqall"), calls)
        self.assertIn(("tool", "reqall_skill"), calls)
        skill_types = {c[2] for c in calls if c[0] == "skill"}
        self.assertEqual(skill_types, {"PosixPath"} | skill_types)  # Path
        self.assertTrue(all(c[2] == "PosixPath" or c[2] == "WindowsPath" or c[2] == "Path" or "Path" in c[2] for c in calls if c[0] == "skill"))

    def test_reqall_action_unknown(self):
        out = json.loads(self.pkg._handle_reqall_action({"action": "nope"}))
        self.assertFalse(out["ok"])
        self.assertEqual(out["error"], "unknown_action")

    def test_reqall_action_calls_client(self):
        with mock.patch(
            f"{PKG}.reqall.client.mcp_call",
            return_value={"ok": True, "text": "Created [test] #1"},
        ) as m:
            out = json.loads(
                self.pkg._handle_reqall_action(
                    {
                        "action": "upsert_record",
                        "arguments": {
                            "project_id": 1,
                            "kind": "test",
                            "title": "t",
                            "status": "resolved",
                        },
                    }
                )
            )
        self.assertTrue(out["ok"])
        m.assert_called_once()
        self.assertEqual(m.call_args[0][0], "upsert_record")

    def test_status_includes_mcp_host(self):
        with mock.patch(
            f"{PKG}.probe_mcp_host",
            return_value={
                "host_mcp_registered": False,
                "registered_mcp_servers": [],
                "registered_reqall_related_tools": ["reqall_status", "reqall"],
                "expected_mcp_tools_present": [],
                "expected_mcp_tools_missing": list(self.mcp_status.EXPECTED_MCP_TOOLS),
                "name_note": self.mcp_status.NAME_ALIASES_NOTE,
                "session_guidance": self.mcp_status.SESSION_GUIDANCE,
                "probe_errors": [],
            },
        ):
            with mock.patch(f"{PKG}.api_key", return_value=""):
                with mock.patch(f"{PKG}.missing_enabled_homes", return_value=[]):
                    payload = json.loads(self.pkg._handle_status({}))
        self.assertIn("mcp_host", payload)
        self.assertIn("warning", payload)
        self.assertEqual(payload["mcp_tool_name_example"], "mcp__reqall__upsert_record")
        self.assertEqual(payload["plugin_api_tool"], "reqall")
        self.assertTrue(payload["plugin_loaded"])

    def test_probe_mcp_host_offline(self):
        snap = self.mcp_status.probe_mcp_host()
        self.assertIn("host_mcp_registered", snap)
        self.assertIn("session_guidance", snap)
        self.assertIn("mcp__reqall__", self.mcp_status.NAME_ALIASES_NOTE)

    def test_api_key_accepts_mcp_alias(self):
        self.assertEqual(
            self.config.api_key({"MCP_REQALL_API_KEY": "mcp-secret-key"}),
            "mcp-secret-key",
        )
        self.assertEqual(
            self.config.api_key_source({"MCP_REQALL_API_KEY": "mcp-secret-key"}),
            "MCP_REQALL_API_KEY",
        )
        self.assertEqual(
            self.config.api_key(
                {"REQALL_API_KEY": "preferred", "MCP_REQALL_API_KEY": "other"}
            ),
            "preferred",
        )

    def test_mcp_name_case_insensitive(self):
        matched = self.mcp_status.match_expected(
            ["mcp__Reqall__search", "mcp__Reqall__upsert_record", "reqall"]
        )
        self.assertIn("mcp__reqall__search", matched["expected_mcp_tools_present"])
        self.assertIn("mcp__Reqall__search", matched["actual_mcp_tool_names"])
        self.assertNotIn("mcp__reqall__search", matched["expected_mcp_tools_missing"])
        self.assertIn("mcp__reqall__list_records", matched["expected_mcp_tools_missing"])

    def test_skills_host_probe_missing_skill_view(self):
        hit = self.mcp_status.skills_host_probe(["reqall", "reqall_status"])
        self.assertFalse(hit["skill_view_available"])
        self.assertIn("reqall_skill", hit["hint"])

    def test_reqall_skill_dumps_body(self):
        out = json.loads(self.pkg._handle_reqall_skill({"name": "persist"}))
        self.assertTrue(out["ok"])
        self.assertEqual(out["name"], "reqall-persist")
        self.assertIn("# Persist Work", out["body"])

    def test_slash_persist_dumps_skill(self):
        text = self.pkg._slash_reqall("persist")
        self.assertIn("reqall-persist", text)
        self.assertIn("# Persist Work", text)
        self.assertIn("acknowledge", text)
        self.assertNotIn("call /reqall clear-dirty", text)

    def test_profile_install_symlink(self):
        homes_mod = importlib.import_module(f"{PKG}.reqall.homes")
        install_mod = importlib.import_module(f"{PKG}.reqall.install")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / ".hermes"
            profile = root / "profiles" / "steward"
            profile.mkdir(parents=True)
            (profile / "config.yaml").write_text(
                "plugins:\n  enabled:\n    - reqall\n",
                encoding="utf-8",
            )
            env = {"HOME": tmp, "HERMES_HOME": str(profile)}
            missing = homes_mod.missing_enabled_homes(env=env)
            self.assertEqual(len(missing), 1)
            self.assertEqual(missing[0]["name"], "steward")
            result = install_mod.ensure_installs(ROOT, apply=True, env=env)
            self.assertGreaterEqual(result["linked"], 1)
            dest = profile / "plugins" / "reqall"
            self.assertTrue(dest.is_symlink() or (dest / "plugin.yaml").is_file())
            self.assertTrue((dest / "plugin.yaml").is_file())
            again = install_mod.ensure_installs(ROOT, apply=True, env=env)
            self.assertEqual(again["linked"], 0)
            self.assertFalse(homes_mod.missing_enabled_homes(env=env))

    def test_profile_install_skips_existing(self):
        install_mod = importlib.import_module(f"{PKG}.reqall.install")
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            dest = home / "plugins" / "reqall"
            dest.mkdir(parents=True)
            (dest / "plugin.yaml").write_text("name: other\n", encoding="utf-8")
            out = install_mod.link_into(home, ROOT)
            self.assertEqual(out["action"], "skipped_existing")
            self.assertEqual((dest / "plugin.yaml").read_text(encoding="utf-8"), "name: other\n")

    def test_generic_cwd_uses_machine_project(self):
        binding = self.project.bind_project(cwd="/tmp", env={})
        self.assertTrue(binding.safe_to_upsert)
        self.assertTrue(binding.name.startswith(".machine/"))
        self.assertEqual(self.project.resolve_project_name("/tmp", env={}), binding.name)

    def test_reqall_yml_binds_before_package_and_machine(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "workspace" / "widget"
            nested = root / "src"
            nested.mkdir(parents=True)
            (root / ".reqall.yml").write_text("project: acme/widget\n", encoding="utf-8")
            (root / "package.json").write_text('{"name":"ignored"}\n', encoding="utf-8")
            binding = self.project.bind_project(cwd=str(nested), env={})
            self.assertEqual(binding.source, "reqall_yml")
            self.assertEqual(binding.name, "acme/widget")

    def test_package_json_scoped_name_without_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "pkg"
            root.mkdir()
            (root / "package.json").write_text('{"name":"@acme/widget"}\n', encoding="utf-8")
            binding = self.project.bind_project(cwd=str(root), env={})
            self.assertEqual(binding.source, "package")
            self.assertEqual(binding.name, "acme/widget")

    def test_workspace_relative_path_without_git(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "Work"
            leaf = ws / "personal" / "notes"
            leaf.mkdir(parents=True)
            (ws / ".reqall-workspace").write_text("", encoding="utf-8")
            binding = self.project.bind_project(cwd=str(leaf), env={})
            self.assertEqual(binding.source, "workspace_relative")
            self.assertEqual(binding.name, "personal/notes")
            self.assertNotIn(str(tmp), binding.name)

    def test_absolute_path_names_are_never_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            leaf = Path(tmp) / "lonely"
            leaf.mkdir()
            binding = self.project.bind_project(cwd=str(leaf), env={})
            self.assertEqual(binding.source, "machine")
            self.assertTrue(binding.name.startswith(".machine/"))

    def test_prompt_org_repo_binds(self):
        binding = self.project.bind_project(
            cwd="/home/ubuntu",
            prompt="project_name=fingerskier/zeus\ninspect Dexie Cloud leftovers",
            env={},
        )
        self.assertTrue(binding.safe_to_upsert)
        self.assertEqual(binding.name, "fingerskier/zeus")
        self.assertEqual(binding.source, "prompt")

    def test_extract_skips_mime(self):
        self.assertIsNone(self.project.extract_project_hint("see text/plain output"))

    def test_conceptual_query_drops_raw_path(self):
        q = self.project.conceptual_query(
            "/home/ubuntu/project/Reqall/hermes-plugin/reqall/hooks.py",
            "persist gate",
        )
        self.assertNotIn("/home/ubuntu", q)
        self.assertIn("hooks", q)
        self.assertIn("persist gate", q)

    def test_long_chat_is_not_nontrivial(self):
        self.assertFalse(
            self.hooks.is_nontrivial_prompt(
                "what do you think about the weather this week and also lunch"
            )
        )

    def test_pre_verify_continues_when_dirty(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict("os.environ", {"HERMES_HOME": tmp}):
                sid = "verify-sess"
                self.state.mark_dirty(sid, "src/app.py")
                out = self.hooks.pre_verify(session_id=sid, changed_paths=["src/app.py"])
                self.assertIsInstance(out, dict)
                self.assertEqual(out.get("action"), "continue")
                again = self.hooks.pre_verify(session_id=sid, changed_paths=["src/app.py"])
                self.assertIsNone(again)

    def test_pre_llm_upserts_reserved_machine_not_cwd(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict("os.environ", {"HERMES_HOME": tmp}):
                with mock.patch(
                    f"{PKG}.reqall.client.upsert_project",
                    return_value={"ok": True, "data": {"id": 1}},
                ) as up:
                    with mock.patch(
                        f"{PKG}.reqall.client.search",
                        return_value={"ok": True, "text": "[]"},
                    ), mock.patch(
                        f"{PKG}.reqall.client.mcp_rpc",
                        return_value={"ok": False, "error": "network"},
                    ):
                        self.hooks.pre_llm_call(
                            session_id="unbound-sess",
                            user_message="please implement the auth fix",
                            cwd="/tmp",
                        )
                up.assert_called_once()
                self.assertTrue(up.call_args.args[0].startswith(".machine/"))

    def test_sse_skips_leading_frames(self):
        raw = (
            "event: endpoint\n"
            "data: /mcp\n"
            "\n"
            "data: {\"jsonrpc\":\"2.0\",\"id\":\"abc\",\"result\":{\"content\":"
            "[{\"type\":\"text\",\"text\":\"ok\"}]}}\n"
            "\n"
        )
        payload = self.client.parse_sse_jsonrpc(raw, "abc")
        self.assertEqual(payload["id"], "abc")
        self.assertIn("result", payload)

    def test_settings_env_overrides_cache(self):
        self.config.load_plugin_settings({"project_name": "from/config", "doc_interval_min": 99})
        try:
            self.assertEqual(
                self.project.resolve_project_name("/tmp", env={}),
                "from/config",
            )
            self.assertEqual(self.config.doc_interval_min({}), 99)
            self.assertEqual(
                self.config.doc_interval_min({"REQALL_DOC_INTERVAL_MIN": "3"}),
                3.0,
            )
        finally:
            self.config.load_plugin_settings({})

    def test_share_and_prompt_actions_allowed(self):
        for action in ("share_project", "get_prompt", "delete_project"):
            self.assertIn(action, self.pkg.REQALL_ACTIONS)


if __name__ == "__main__":
    unittest.main()
