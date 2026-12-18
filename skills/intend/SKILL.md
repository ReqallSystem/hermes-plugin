---
name: reqall-intend
description: Capture agreed substantial specifications and decisions.
version: 0.1.0
author: Reqall contributors, Hermes Agent
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [reqall, memory, intent]
    related_skills: [reqall-context, reqall-persist]
---

# Capture Intent

Persist the agreed scope of substantial work before implementation when possible.
Use durable `spec` or `arch` records, not a scratchpad or speculative commitment.

## When to Use

- The user has agreed a substantial feature, behavior contract, or architectural decision.
- A design discussion reaches concrete acceptance criteria worth retaining.
- Existing agreed intent needs to be selected for the current session.
- Skip pure questions, brainstorming without agreement, routine chores, formatting,
  and trivial fixes. Do not turn an implementation request into unnecessary questions.

## Prerequisites

Use plugin tool `reqall` with `action` and `arguments`; host equivalents are
`mcp__reqall__*` / `mcp__Reqall__*`. Use `reqall_session` for local session bookkeeping.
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

## Procedure

1. **Confirm agreement from the conversation.** Capture requirements already given;
   ask only when unresolved ambiguity changes scope. Do not record guesses as agreed.
2. **Deduplicate.** Search conceptually within the selected project. When supported
   by the tool schema, use `include_body: true`, `max_body_chars: 2000` and `status`
   only for a lifecycle filter. Reuse full hits; call `get_record` for relevant
   missing bodies or `body_truncated: true`. Prefer the existing agreed record.
   The server also checks at write time: a create that resembles an existing
   record fails with `error.code: duplicate_candidate` and saves nothing. Read
   `error.candidates`; resend with the candidate's `id` when it is the same
   intent, or with `allow_duplicate: true` when the scope is genuinely different.
   If the response is `action: deduplicated`, verify the returned ID and links
   rather than creating another spec. Similar wording alone does not prove equivalent scope.
3. **Persist only a meaningful change.** Use `upsert_project` with the exact binding
   if needed. For `upsert_record` and `check_project`, pass the bound `project_name`
   alone or with matching `project_id` when supported by the tool schema; otherwise
   use the verified ID. On update the name validates the existing project; moving
   requires explicit `project_id`. `upsert_record` creates `kind: spec`, `status: open` for intended
   behavior, or `kind: arch`, `status: resolved` for an agreed decision. Updates use
   `id` from the fetched record; preserve unrelated details. Body contains:
   - agreed goal, constraints, and rationale;
   - observable **acceptance criteria**, not unverified completion claims;
   - explicit **non-goals**, dependencies, and unresolved questions if any.
4. **Link in the upsert.** For known relationships, include `links` entries with
   `target_id`, `target_table: records` (or `projects`), `relationship`, and explicit
   `direction: outgoing` (this record → target) or `incoming` (target → this record).
   Check every returned link result: `created` / `existing` succeeds; `error`, a
   missing result, or an unexpected count is partial failure even if the record saved.
   For an existing-pair link without a record change, or legacy servers that reject
   inline links, use `upsert_link` with explicit source/target IDs and tables. Check
   readbacks first after an ambiguous write; retry only missing relationships.
   **Partial-save recovery:** link repair alone does not clear
   `pending_write_failures`. After repaired links and exact record/link readback
   (`get_record` and `list_links`), perform a successful same-ID `upsert_record`
   with the saved `id` and verified fields; omit inline links on a legacy server.
   Do not recreate the record or omit its `id`. Verify the recovery write and
   readback, then refresh `reqall_session action=status` before selecting intent
   and persisting outcomes. A failed recovery stays pending; selection alone
   does not clear it. Use the refreshed snapshot for subsequent reconciliation.
5. **Select the verified intent.** Read back the exact record with `get_record`.
   For either an existing unchanged record or the newly saved one, call
   `reqall_session action=select_intent record_id=<id> session_id=<session_id>`.
   Check success and read `reqall_session action=status` to confirm selection.
   Selection is not evidence that implementation is complete and does not clear work.
6. Report the selected record ID and any persistence/link failure briefly.

## Automatic redaction

Omit secrets and unnecessary personal data before calling Reqall. The server
silently replaces detected credentials and personal data (such as email, phone
and IP addresses) with typed placeholders such as `[redacted:github_token]`.
Other long random-looking strings, including generated IDs and base64 blobs,
can become `[redacted:high_entropy]`; file paths are left alone. The record is
still saved and searchable. Describe the finding without relying on the value.
On readback, verify the remaining evidence and links; never resend, reword or
encode the value to get it stored.

## Pitfalls

- Never persist secrets, credentials, private transcripts, or unrelated personal data.
- `pre_llm_call` runs once per user turn, not before every tool-loop edit.
  `pre_verify` is only a file-edit finalization gate, not an all-turn Stop hook.
  There is no guaranteed pre-edit injection or pre-compaction persistence hook;
  save agreed intent incrementally rather than relying on either guarantee.
- Prefer durable records. Ephemeral `work` logs are for later SLEEP
  `work_review` → `promote` / `discard`, not the source of agreed intent.

## Verification

Finish only after the exact intent readback and session selection succeed. Keep
partial failures visible; do not recreate an existing record simply to select it.
