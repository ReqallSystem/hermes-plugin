# Changelog

## 2026.12.7

- Add Dream (Feature List v4, F19): new `reqall-dream` skill, `/reqall dream [seed prompt]`
  slash loader, `dream_sample` native action, and `dream_sample` in
  `OPTIONAL_MCP_OPS` so older servers remain healthy.
- `reqall action=dream_sample` uses tool discovery and returns
  `tool_discovery_failed` when `tools/list` cannot be read or
  `dream_sample_unavailable` when the server omits it, without simulating a
  sample via `list_records`.
- Update `reqall-sleep` with `DREAM review policy`, `dream_review`, and
  `keep_dream` (with explicit confirmation required before promoting a dream to
  `spec` or `arch`, and R10 fallback on older servers), leaving `WORK review policy`
  verbatim.
- Exclude speculative `dream` writes from session `outcome_records` and reject
  them in `reqall_session action=acknowledge` so dreaming never masks unsaved
  code work.

## 2026.12.6

- Use `recall`, `unfinished` and `implications` when the server's tool list
  offers them. Turn-start recall calls `recall` instead of `search` and
  `unfinished` instead of the open `list_records` listing. It does not call
  `implications`: `reqall-context` tells the agent to call it, instead of
  `impact`, before changing tracked work. An older server keeps the previous
  tools. An empty or failed `recall` is not retried with `search`, and a failed
  `unfinished` is reported as failed, not as nothing open. The three are
  `reqall` actions and optional in `reqall_status`: a server without them is
  still healthy.
- Read every page of `tools/list` and count a tool as offered when it is named,
  with or without declared properties. An explicit action returns
  `tool_discovery_failed` when the tool list could not be read and
  `<name>_unavailable` only when the list was read and omits the tool.
- Turn-start recall trims linked-record details before bodies and whole hits,
  and reports hits it cut to fit as `omitted_hits`.
- Describe `impact` `direction: "semantic"` as it now behaves: records only
  `related` are listed one hop out and not followed further.

- Use schema-aware inline search bodies, lifecycle filters and semantic impact.
  Preserve complete JSON rows in turn-start recall, expose `check_project` and
  support project names without weakening update validation on older servers.

- Track all files reported by Hermes edits, retain verified same-turn path
  coverage, and record terminal activity without storing commands or output.
- Resolve one exact `@reqall:ID` in a scoped user turn without search, project
  creation, autocomplete, or selecting intent.

## 2026.12.5

- Use Hermes's session directory for project routing when the event omits it.
- `/reqall review` can queue a read-only report in the invoking chat; missing
  routing or permission falls back to a manual request rather than another chat.

- Track delegated results at child completion rather than treating every delegate
  control call as work. Documenter receipts suggest IDs to verify, never proof
  that the parent session is reconciled.
- Associate identified record writes with the revision at dispatch, so edits made
  while the write runs still need coverage. Reminders name existing outcomes and
  partial saves; acknowledged paths do not reopen work at the same turn's gate.
- Explain server-side redaction, including high-entropy placeholders, in the
  writing skills. Keep readback and edge verification without resubmitting secrets.

## 2026.11.1

- Follow the server's new create-time duplicate check (reqall_net#128): a create
  that resembles an existing record is no longer merged into it. The persist,
  document, intend and triage skills and AGENTS.md explain `action: deduplicated`
  (identical record already exists) and `error.code: duplicate_candidate` (nothing
  saved; resend with the candidate `id` or `allow_duplicate: true`).
- Surface a failed tool call's structured error (code, message, candidates) as the
  normalized `error` instead of the generic `mcp_error`.
- A refused look-alike is never counted as a persisted outcome. Regression test
  added; all 210 offline tests pass.

## 2026.10.4

- Validate a Git origin's final org/repo against the shared automatic-name grammar
  without trimming: URL escapes, Unicode, spaces (including at the edges), and
  shell characters fall through to portable metadata instead of binding an
  unintended project.
- Read an unquoted `go.mod` module path up to an adjacent `//` comment, matching
  Go's modfile lexer.
- Add regression coverage for both. All 209 offline tests pass; the cross-repo
  PROJECT_NAMING checker passes 900/900.

## 2026.9.23

- Sanitize Unicode session IDs into valid ASCII origin labels so native writes
  retain attribution; preserve existing ASCII labels and the length limit.
- Retry origin-capability discovery on the next write after a failed schema
  request instead of caching the failure. Successful legacy-server results remain
  cached; writes themselves are not retried.
- Add regression coverage for label sanitization, schema-discovery recovery, and
  unsupported-schema caching. All 209 offline tests pass.

## 2026.9.17

- Align SLEEP WORK review with existing intent and knowledge. Preserve new evidence
  even when work follows its spec; discard only redundant information, retaining
  useful relationships. Keep unresolved deviations as linked issues, not automatic
  specification changes; leave ambiguous cases untouched.
- Verify the registered SLEEP skill and tool/slash fallbacks load the same policy.

## 2026.9.13

- **Feat:** Originating session attribution on native `reqall` writes. Event-producing
  tools (`upsert_record`, `delete_record`, `upsert_link`, `delete_link`, `sleep_apply`,
  `delete_project`) send `session_id=hermes:<session>` when `tools/list` advertises the
  field; older servers omit it. The label is stored on session state and is not the
  subscription `subscriber`.
- Subscription echo suppression drops only `actor=self` with this session's origin
  label. Unattributed, other-session, and later edits of the same record still inject.
- **Feat:** Portable local project identity: nearest `.reqall.yml` / package metadata /
  workspace-relative path before `.machine/…`. Ignore async-delegation reports as
  project selections; keep an explicit prompt selection across turns.

## 2026.9.10

- **Feat:** Project subscriptions (reqall_net #110). Once a session's project is bound,
  `pre_llm_call` subscribes it once (`subscriber` = session id) and polls
  `poll_subscriptions` at every turn start, injecting "Reqall updates since last
  turn" for changes made by other sessions, teammates, or SLEEP. The session's own
  writes are filtered out; session end releases the cursor.
- **Feat:** `reqall` actions `subscribe_project`, `unsubscribe_project`,
  `list_subscriptions`, `poll_subscriptions`; `reqall_status` reports the session
  subscription.
- Polls are scoped to the bound project and a project switch releases the previous
  cursor before subscribing the new one, so another project's changes never reach a
  turn. Manual `subscribe_project` / `unsubscribe_project` / `poll_subscriptions`
  actions default `subscriber` to the session id. Cursors are forgotten locally only
  after the server confirms the unsubscribe.
- Older servers without the subscription tools are detected once per session and
  left alone; transient failures fail open and retry next turn.
- **Fix:** turn-start recall now reads the project id from the server's actual
  `upsert_project` shape (`data.project.id`), so the session binds its project on the
  first non-trivial turn instead of waiting for an explicit `upsert_project` call.

## 2026.9.9

- Resolve explicit `HERMES_HOME` file settings and cached settings from the same profile, never the active profile's cache.
- Require all current-revision outcomes in acknowledgement; reject subset batches without forgetting unverified records, while allowing newer outcomes to supersede older records.
- Allow standalone resolved architecture decisions as verified design-only outcomes. Selected/written commitments cannot self-acknowledge through status changes; pending intent still requires verified coverage links.
- Track executed, potentially mutating terminal and Python calls even after nonzero exits or partial failures; keep blocked/unexecuted calls and failed atomic file edits clean.
- Add offline regressions, clarify commitment versus design-outcome persistence, and label legacy interval settings as compatibility-only.

## 2026.9.7

- Use canonical Hermes MCP discovery imports; remove the compatibility-expiring alias.
- Stop cross-profile installation during registration. Authentication checks are read-only.
- Resolve profile-local state, settings caches, and host-scoped secrets; lock state transactions across threads/processes.
- Normalize structured MCP results and preserve partial inline-link failures without declaring persistence complete.
- Track actual host `args`, successful mutations, and typed Reqall results. Remove ineffective deferred pre-edit recall.
- Add explicit `reqall_session` intent selection and readback-verified acknowledgement, with work/ledger revision guards and project-isolated pending state.
- Add reserved machine-project routing, `reqall-intend`, and inline-link workflows; preserve SLEEP work review/promote/discard.
- Disable the unverified dirty-state clearing shortcut. Document actual turn-start/file-edit-gate limits and deferred OAuth support.
- Add offline regression tests and smoke checks using real Hermes hook/secret-scope helpers. Replace POSIX-only locking with standard-library SQLite while retaining atomic JSON state.

- Bind outcomes to their work revision; reject old records as acknowledgement of newer work.
- Support same-ID partial-save recovery, explicit existing spec/architecture selection, and verified project initialization recovery.
- Align AGENTS.md with verified persistence, reserved machine routing, and actual Hermes hook timing.

## 2026.8.10

- **Fix:** Streamable-HTTP SSE client reads every `data:` frame and selects
  the JSON-RPC result matching the request id (no longer the first event).
- **Feat:** Behavioral knobs via Hermes `plugins.entries.reqall.settings`
  (`project_name`, `doc_interval_min`, `persist_interval_min`,
  `skip_profile_sync`). Env vars still override.
- **Feat:** Plugin `reqall` actions include `share_project`, `revoke_share`,
  `delete_project`, `list_prompts`, `get_prompt`. `/reqall prompt [name]`
  loads server prompts. Deletes/share still require an explicit user ask.

## 2026.8.9

- **Fix:** Project binding no longer treats `$HOME` / `ubuntu` / `src` /
  `workspace` as a Reqall project. Hooks search unbound (cross-project) and
  **do not** `upsert_project` until there is an override, git `org/repo`, or
  an org/repo mention in the prompt. `/reqall check` pings via `list_projects`
  when unbound.
- **Fix:** `pre_llm_call` full recall requires work-like language, not merely
  a long message. `pre_tool_call` searches a conceptual query (basename +
  task), not the raw filesystem path.
- **Feat:** Hermes persist gate — `pre_verify` continues once when the session
  is dirty / has `changed_paths`. `on_session_finalize` logs leftover dirty
  work (Slack threads rarely end).
- **Feat:** Skills know `info` + `work` and SLEEP `work_review` /
  `promote` / `discard`. Persist prefers durable kinds.

## 2026.8.8

- **Fix:** Hermes profiles are separate `$HERMES_HOME`s. Enabling `reqall` in
  a profile config does not load `~/.hermes/plugins/reqall`. The plugin now
  diagnoses every home, can symlink itself into enabled-but-empty profiles
  (`python3 ensure-install.py`, `/reqall ensure-install`, or automatic
  fail-open sync on `register()`), and reports gaps from `reqall_status`.
- **Fix:** Host MCP probe matches `mcp__reqall__*` case-insensitively
  (`mcp_servers.Reqall` → `mcp__Reqall__search` is no longer “missing”).
- **Fix:** Auth accepts `REQALL_API_KEY`, `MCP_REQALL_API_KEY`, and
  `REQALL_MCP_API_KEY` so hook HTTP and host MCP can share one secret.
- **Fix:** Skills remain usable when the host `skills` toolset is disabled:
  new `reqall_skill` tool; `/reqall persist|context|sleep|…` dumps the
  skill body instead of telling the agent to call `skill_view`.
- **Docs:** README / after-install / AGENTS — per-profile install, key
  aliases, MCP name case.

## 2026.8.7

- **Fix:** `register_skill` now passes `pathlib.Path` (not `str`). Hermes calls
  `.exists()` on the path; strings caused all six skills to fail registration
  (`'str' object has no attribute 'exists'`).
- **Feat:** Plugin tool `reqall` — multi-action HTTP client for MCP ops
  (`search`, `upsert_record`, `upsert_link`, `sleep_*`, …) so agents can
  persist without host `mcp__reqall__*` tools in the session tool list.
- **Feat:** `reqall_status` reports host MCP probe (`mcp__reqall__*` registry
  presence), correct double-underscore names, and `/new` guidance when tools
  were enabled mid-session.
- **Docs:** AGENTS/README/after-install — MCP naming, session freeze, plugin API tool.

## 2026.8.6

Release tag for Hermes host install. Includes SLEEP memory-compression skill
aligned with Claude/Grok (decision table: consolidate / split / compact /
skip / crosslink), slash `/reqall sleep`, and prior 2026.8.5 work.

## 2026.8.5

- Port SLEEP skill rewrite from Claude/Grok plugins
- `/reqall sleep [org/repo]`
- Docs/AGENTS/README alignment

## 2026.8.4

- Initial Hermes Reqall plugin (hooks, skills, MCP client, status tool)
