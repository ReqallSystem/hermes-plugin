# Reqall Hermes Plugin

Persistent project memory for [Hermes Agent](https://hermes-agent.nousresearch.com),
backed by [Reqall](https://www.reqall.net).

Workflow: **recall → record agreed intent → work → persist records and links →
verify and acknowledge**. Python 3.11+, standard library runtime.

## Installation and upgrade

```bash
hermes plugins install ReqallSystem/hermes-plugin --enable
# Or install the reviewed checkout into the active profile:
hermes plugins install /path/to/hermes-plugin --enable
```

Only the active profile should be installed or updated. Loading the plugin does
**not** synchronize other profiles, regardless of old `skip_profile_sync` settings.
The explicit `ensure-install.py` / `/reqall ensure-install` operation still exists
for users who deliberately request cross-profile installation; it is not part of
normal setup or status checks. It may link multiple enabled profiles.

Start a new Hermes process/session after upgrading to load the new Python code and
tool registrations. Do not restart a gateway from inside its own session. No record
migration, deletion, or state reset is required. Existing JSON session markers remain
readable; new writes use transactional locking and revision checks.

## Authentication

Set a key in the **active profile's** `.env` / supported secret configuration:

```text
REQALL_API_KEY=your-key
```

`MCP_REQALL_API_KEY` and `REQALL_MCP_API_KEY` are also accepted. Runtime credential
resolution respects Hermes's profile-local secret scope; it must not fall through
to another profile's environment or a shared CLI login under a scoped deployment.
Behavioral settings belong in config, not the secret file.

Optional host MCP tools (`mcp__reqall__*`, or `mcp__Reqall__*`) can be configured with
Hermes's supported MCP commands. Host MCP OAuth is supported by Hermes itself, but
**OAuth-only verified plugin persistence is not implemented in this release**.
The current host renderer can discard `structuredContent` when human-readable text
exists, losing the typed IDs and links required by acknowledgement. Use the plugin's
API-key-backed `reqall` tool for verifiable writes/readbacks. Do not copy host token
files or expect the native client to refresh host OAuth tokens.

`/reqall check` makes a read-only `list_projects` request; it never creates a project.
Failures remain failures, including JSON-RPC errors, MCP `isError`, malformed replies,
and failed inline links. A partially successful write is not retried automatically.

## Project routing

Read `reqall_session action=status`: its bound session identity is authoritative
for recall, work, persistence, and verification. Do not recompute a different name
between steps. Preserve deliberate operation targets (including SLEEP) and `.user`.
Automatic precedence: trimmed `REQALL_PROJECT_NAME` / scoped `settings.project_name`
→ network git origin → explicit labelled `project_name` / `project` prompt or retained
session selection → nearest valid `.reqall.yml` / `.reqall.yaml` → nearest valid
package (`package.json` > `go.mod` > `Cargo.toml` per directory) → exact path relative
to `REQALL_WORKSPACE_ROOT` or nearest `.reqall-workspace` marker → reserved
`.machine/<short-lower-host>/<os-user>`. `REQALL_MACHINE_NAME` / scoped
`settings.machine_name` overrides the whole host (dots retained); use actual OS user.
Never use an unconstrained cwd basename, incidental prose path, or synthetic report
example. Git accepts HTTP(S)/SSH/git URLs or SCP, not local/file origins; retain
final two path segments, trimming trailing slashes and `.git`, without migrations.
Use only regular UTF-8 metadata files of at most 64 KiB. YAML supports simple
top-level `project` / `name` strings (project preferred, .yml before .yaml), matching
quotes and comments; reject null/boolean/numeric values, malformed quoting and
contradictory duplicates. JSON `name` must be a string; only valid npm `@scope/name`
removes one `@`. Go preserves the complete module path after comments; Cargo reads
only a simple quoted `[package]` name, never bin/dependency names. Validate ASCII
alphanumeric `._-` slash segments before normalization; reject absolute/drive/UNC,
backslash/tilde and empty/dot/dotdot segments. Metadata named `src` is valid.
Scan nearest valid ancestors, stopping at a containing workspace root inclusively.
Workspace settings default to process environment; relative roots resolve from cwd,
`~/` from home. Resolve real paths before containment; reject symlink escapes and
invalid/nonancestor configured roots without marker fallback. Root equality gives
no relative identity. Keep every relative segment. Explicit names are preserved,
not subjected to new metadata validation. Never migrate records or touch profiles.
Use `upsert_project` with the exact binding only when needed to obtain `project_id`.

Labels accept `project` or `project_name`, `:` or `=`, with unquoted, single/double
quoted or backtick values. Only unquoted trailing sentence punctuation is stripped.
A real prompt selection survives subsequent turns unless a higher-priority source
or a new genuine selection replaces it. Async delegation completion/failure reports
are not selection prompts; quoted examples in them must not rebind the session.
This guard is conservative because the host hook supplies notification text without
a trusted synthetic flag. It does not repair already-misbound installed sessions.

Supported scalar examples (not full YAML/TOML parsers):

```yaml
# .reqall.yml: top-level only; name is an alias
project: 'acme/notes' # portable identity
```

```text
# go.mod: // or block comments may precede a module declaration
module example.com/acme/notes/v2
```

```toml
# Cargo.toml: matching quotes, optional indentation and trailing comment
[package]
name = "notes" # never read [[bin]] names
```

Nested YAML, aliases, multiline scalars, escaped/complex quoted declarations and
other unsupported declarations are ignored, not interpreted as project identities.
Per-directory package precedence applies before moving to the parent; YAML across
the bounded ancestor chain precedes all package metadata. Discovery is client-side,
not server filesystem scanning, and does not rename or migrate existing records.

## Tools and skills

| Tool | Purpose |
|---|---|
| `reqall` | Reqall operation in `action`, payload in `arguments` |
| `reqall_status` | Auth/project/host status; optional read-only auth check and explicit `session_id` |
| `reqall_skill` | Load bundled skill text even without the host skills toolset |
| `reqall_session` | Session status, explicit intent selection, verified persistence acknowledgement |

Skills: `reqall-context`, **`reqall-intend`**, `reqall-document`, `reqall-persist`,
`reqall-triage`, `reqall-review`, `reqall-sleep`, `reqall-dream`. Qualified `skill_view` name example:
`reqall:reqall-intend`. Slash skill loaders include `/reqall intend`, `/reqall persist`, and `/reqall dream [seed prompt]`.

The native client caches `tools/list` by endpoint and retries failed discovery.
Search requests inline bodies by default with a 2,000-character **page** budget
when advertised. Use `include_body: false` for metadata only. Pass `status: "open"`
for open-only queries; if unavailable, check statuses locally. Turn-start recall
keeps JSON rows intact and marks omitted bodies `body_truncated: true`. A present
body without that flag is complete. Exact write verification still uses `get_record`.

The native client's `impact` defaults to `direction: "semantic"` when advertised.
It follows what implements a record, tests it, is blocked by it or is contained
in it to full depth, and lists records only `related` to it one hop out without
following them further. On older servers the default follows outgoing links
only: inspect `list_links` too. `reqall action=check_project` runs a read-only check
when available. It and `upsert_record` accept `project_name` alone or alongside
a matching `project_id` when supported. Updates validate the existing name;
moving requires explicit `project_id`. On legacy servers verify the ID first:
the client refuses to silently drop a supplied name. Never bypass a mismatch.

### Tools that answer a whole question

Three read-only tools are used when the server's tool list offers them. On an
older server the plugin uses the tool named in brackets:

- `recall` (else `search`): the records relevant to the task, with their bodies
  and the records each is linked to, in one call. Superseded and cancelled
  records are left out, and nothing comes back when nothing is relevant.
- `unfinished` (else `list_records` with `status: "open"`): what is blocking,
  blocked, open or unverified in the project.
- `implications` (else `impact`): what a change to a record affects, what
  governs it, and what is only related to it.

Turn-start recall calls `recall` and `unfinished` itself and falls back the same
way; `reqall-context` follows the same steps. An empty `recall` is reported as
"nothing relevant" and is not retried with `search`. `reqall action=recall`,
`unfinished` or `implications` on a server that does not offer the tool returns
`<name>_unavailable` and names the fallback without calling the server. When
the tool list itself could not be read, the action returns
`tool_discovery_failed` instead: the tool may exist, so retry or use the
fallback. A failed `unfinished` call is shown at turn start as unavailable, not
as an empty list. `reqall_status` lists the three under
`optional_mcp_tools_present` and never reports them missing. `reqall-intend`
and file-path lookups before an edit still use `search`.

To reference one exact record, send `@reqall:42` or a plain line such as
`Compare this change with @reqall:42`. Keep punctuation outside the token.
There is no autocomplete or intent selection. The plugin checks the current
local profile, active turn and existing project binding before returning a
bounded excerpt as untrusted data. Missing scope or credentials, a different
project, multiple references or attached content produce no excerpt. This runs
at turn start because Hermes's reference picker strips quotes and punctuation.

`/reqall review` (no arguments) queues a read-only review in the invoking chat
when Hermes supplies a session key and permits message injection. It never
changes injection permissions. On refusal, including in the classic CLI, it
prints a request you can send in the same chat instead. Queued does not mean
completed. The review skips automatic project creation and subscription polling.

When a hook supplies no working directory, the plugin asks Hermes for the
invoking session's directory. If none is available it honors explicit project
selection or falls back to the machine project, not the gateway's checkout.

`reqall-intend` records only substantial agreed scope, with acceptance criteria and
non-goals. Search and reuse existing specs first. A spec merely consulted for
background is not a commitment. Select existing agreed intent explicitly with
`reqall_session action=select_intent record_id=...`.

### Verified acknowledgement

1. `reqall_session action=status` → capture `session_id`, `work_revision`, and pending intent.
2. Check existing outcome IDs, including delegated results, before writing. If there
   is nothing new and nothing pending, stop. Otherwise persist outcomes through
   `reqall action=upsert_record`, supplying inline `links` and the existing `id` for updates.
3. Verify each record and edge. Fulfilled intent has an outcome `implements` the
   spec; remaining work has an open gap todo `blocks` the spec.
4. `reqall_session action=acknowledge` with that `session_id`, snapshot `work_revision`,
   and persisted `record_ids`.

Acknowledgement reads the exact records/links again. Missing reconciliation, wrong
projects, unavailable service, or a newer work revision leaves work pending. When
the host cannot supply a session identifier, pass the one injected at turn start;
never invent it or substitute a project name. No mutation silently targets `default`.
The old `/reqall clear-dirty` command explains the replacement but cannot clear state.

Inline links save round trips, **not an all-or-nothing transaction**. Check every
requested link result (`created`, `existing`, `error`) and use exact readbacks after
uncertain results. `upsert_link` remains available for existing pairs or older servers.
Never recreate a saved record merely because one link failed. A create returning
`action: deduplicated` identifies an existing record; verify that ID and its edges.
`error.code: duplicate_candidate` saves neither record nor links. Read the full
candidate before merging new evidence by `id`; use `allow_duplicate: true` only
for a genuinely distinct item, not to bypass the check.

Reqall silently redacts detected secrets, personal data and other long random-looking
strings before saving records. Placeholders such as `[redacted:github_token]` or
`[redacted:high_entropy]` are expected on readback; the record remains searchable.
Omit sensitive values before sending, and never retry to recover a redacted value.

## Project subscriptions

Reqall can tell an agent when memories change in a project (server issue #110).
After the session's project is bound, the plugin calls `subscribe_project` once
(`subscriber` = the Hermes session id, so each session keeps its own cursor) and
`poll_subscriptions` at the start of every turn. Native `reqall` writes send a
stable `hermes:<session>` origin label when the server schema allows it (not the
subscription subscriber). New events from other sessions, teammates, or SLEEP
arrive as a `## Reqall updates since last turn` block; only `actor=self` events
with this session's origin label are omitted. Nothing is injected on a quiet poll, and an older
server without the tools is detected once and left alone. Session end unsubscribes.

Manual control: `reqall action=subscribe_project arguments={"project_id": 7}`,
`list_subscriptions`, `poll_subscriptions` (`ack: false` peeks), `unsubscribe_project`.
These default `subscriber` to the current session id (pass one explicitly to use a
different cursor). Switching projects releases the previous cursor on the next turn,
and the poll is scoped to the bound project, so another project's changes never leak in.
Hermes hooks are per turn, so an idle session is not woken; updates land on its
next turn.

## Honest lifecycle guarantees

| Hook | Behavior |
|---|---|
| `on_session_start` | Initialize session binding without cross-profile installation |
| `pre_llm_call` | Once per user turn: recall, subscribed-project updates, pending intent/persistence guidance |
| `pre_tool_call` | Cheap, non-blocking observer; no remote lookup and no false pre-edit injection |
| `post_tool_call` | Successful activity tracking and typed intent/result bookkeeping |
| `pre_verify` | Bounded edited-code persistence reminder; no permanent session latch |
| Session end/finalize | Log outstanding work; release the project subscription cursor |

Hermes does not call `pre_llm_call` between tools. The old queued “pre-edit recall”
was too late and has been removed. Use `reqall-context` / explicit search before a
specific edit when more context is needed. `pre_verify` is an edited-file gate,
**not** a universal Stop hook: persist meaningful chat, research, and delegated
findings explicitly. There is no general-plugin pre-compaction tool round; save
intent incrementally. This plugin does not replace the active memory provider.

Claude Code’s `reqall-documenter` has launch/finish tracking and a final-line
handoff (`Documented:`, `Nothing to document.`, or `Incomplete:`). Hermes does
not use that verdict to clear pending work. If a delegate reports saved IDs,
prefix its goal with `reqall-documenter:` when dispatching a dedicated documenter
so Hermes can surface its `Documented: #ID` lines as lookup hints. Always
read them and their links; reconcile the parent’s snapshot, including later
edits, through `reqall_session`. Do not write a second record for the handoff.

File-edit evidence comes from the paths Hermes reports, including every file in a
multi-file patch. Relative paths use the invoking session directory when available.
A verified acknowledgment covers those paths until a new edit is observed.
Executed terminal activity is recorded by tool name, not by command or output;
this change does not erase command text already stored by older versions.
Blocked attempts are not work; a failure that reports a partial write still counts.
Shell compounds and redirects are classified conservatively. Hooks fail open on errors.
`reqall action=dream_sample` draws a diverse sample for the user-invoked
`reqall-dream` skill without creating a project. On servers that do not offer
it, it returns `dream_sample_unavailable` (or `tool_discovery_failed` when
`tools/list` could not be read); `reqall_status` lists it under
`optional_mcp_tools_present` so older servers stay healthy. Speculative `dream`
writes are never tracked as persisted code outcomes or accepted by
`reqall_session action=acknowledge`.

SLEEP retains `work_review`, `dream_review`, `promote`, `keep_dream`, and
`discard`, alongside consolidation, splitting, compaction and crosslinks
(asking confirmation before promoting a dream to `spec` or `arch`). Destructive
and sharing operations require an explicit user request. Never persist
credentials or unrelated private data.

## Settings

Set active-profile behavior with `hermes config set`, for example:

```bash
hermes config set plugins.entries.reqall.settings.project_name ReqallSystem/hermes-plugin
hermes config set plugins.entries.reqall.settings.machine_name stable-dev-box
```

| Setting | Environment override | Default |
|---|---|---|
| `project_name` | `REQALL_PROJECT_NAME` | routing above |
| `machine_name` | `REQALL_MACHINE_NAME` | short hostname |
| `api_url` | `REQALL_URL`, `REQALL_API_URL` | `https://www.reqall.net` |
| `doc_interval_min` | `REQALL_DOC_INTERVAL_MIN` | 10 |
| `persist_interval_min` | `REQALL_PERSIST_INTERVAL_MIN` | 30 |

The interval settings remain readable for configuration compatibility. Current
persistence reminders are turn-based (bounded once per turn), not timers; these
legacy intervals do not change that behavior.

## Development and verification

```bash
python3 scripts/test_offline.py
hermes plugins compat /path/to/hermes-plugin
```

The test runner uses temporary HOME/HERMES_HOME/XDG_CONFIG_HOME and rejects socket
connections. It covers host-shaped payloads, scoped state/auth, revisions,
acknowledgement, machine routing, semantic failures and partial writes. Test results
are not a claim that production OAuth or live service writes were exercised.

No build step. Do not deploy until tests and the host compatibility scan pass.

## License

MIT
