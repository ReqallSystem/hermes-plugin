---
name: reqall-document
description: Document a meaningful work item with verified links.
---

# Document Work Item

## When to Use

Save a meaningful outcome or finding incrementally, without waiting until the
session ends. Skip read-only/no-op commands, routine chores, formatting-only work,
and tests with no durable findings. A failed command is not completed work; a
useful diagnosis of the failure may still merit a record.

## Project and tools

Prefer plugin `reqall` (`action` + `arguments`); host tools are `mcp__reqall__*`
/ `mcp__Reqall__*`. `reqall_skill` loads this skill when `skill_view` is off.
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

1. Classify: fixed bug → `issue/resolved`; discovered bug → `issue/open`;
   completed task → `todo/resolved`; follow-up → `todo/open`; agreed decision →
   `arch/resolved`; specification → `spec/open`; test evidence → `test/resolved`;
   convention or how-to → `info/resolved`. Use a short `BUG:`, `TASK:`, `ARCH:`,
   `FEAT:`, `TEST:`, or `INFO:` title. Keep plans distinct from results.
2. Search conceptually within the project (not a raw filesystem path), read likely
   matches, and update by `id` instead of duplicating existing knowledge.
   When supported by the tool schema, use `include_body: true`, `max_body_chars: 2000`
   and `status` only for a lifecycle filter. Reuse full hits; during recall call
   `get_record` only for missing bodies or `body_truncated: true`.
3. `reqall action=upsert_record` with the project, kind, explicit status, title,
   body, and known inline links. Body records what changed, why, actual evidence,
   acceptance coverage, and unfinished work. Link to the selected intent when valid.
   For `upsert_record` and `check_project`, use the bound `project_name` alone or
   with matching `project_id` when supported by the tool schema; otherwise use the
   verified ID. On update the name validates the existing project; only explicit
   `project_id` can move a record. Never bypass a name mismatch.
   **Duplicate check.** Creating a record (`upsert_record` without `id`) never
   overwrites another one. If the result is `action: deduplicated`, the identical
   record already exists: use the returned ID and verify the record and links;
   do not create another copy. If the call fails with
   `error.code: duplicate_candidate`, **nothing was saved and no links were applied**;
   `error.candidates` lists look-alike records in the same project and kind (`id`,
   `title`, `status`, `similarity`, `written_by_this_session`, `excerpt`). Fetch
   the full candidate with `get_record` before updating it. For the same item,
   use its `id`, preserving existing facts and adding only what is new; use `allow_duplicate: true` only for a
   different item that only shares the topic. Never stop at the error, and never
   use `allow_duplicate` just to get past it. Omit `allow_duplicate` when the tool
   schema does not list it (older server).
4. Verify record and required links using the contract below, then report its ID
   and any partial failure in one line.
5. Documenting one item does **not** reconcile all session work. Use `reqall-persist`
   for a full status snapshot and verified `reqall_session action=acknowledge`
   with `record_ids`, `work_revision`, and `session_id`. Never clear work manually.

## Delegated documentation

If asked to document a batch, cover every item in the supplied summary. Use
one record for a single outcome and separate records for distinct findings.
Return each verified ID with what it covers, and explicitly name anything
unsaved or unlinked. A parent can reuse those IDs instead of creating copies.
A delegate’s completion message does not acknowledge the parent’s revision.

## Inline links and verification

When creating or updating a record, prefer `links` in `upsert_record`. Each entry
explicitly sets `target_id`, `target_table` (`records` or `projects`), `relationship`,
and `direction`. `outgoing` is this record → target; `incoming` is target → this
record. Use `implements` for outcome → intent, `tests` for evidence → subject,
`blocks` for blocker → blocked item, and `parent` / `related` only when justified.
Use at most 20 inline links per upsert.

Check record success and every per-link result: `action: created` / `existing`
succeeds; `error`, a missing result, or a count mismatch is partial failure. The
record can be saved even when links fail. Read back the exact `get_record` (`id`)
and `list_links` targets, including endpoint tables and relationship, before success.

For an existing-pair relationship with no record change, or a legacy server that
explicitly rejects inline links, use `upsert_link` with `source_id`, `source_table`,
`target_id`, `target_table`, and `relationship`. Reverse endpoints for incoming
links. On an ambiguous response, inspect readbacks before retrying; retry only
missing links, never recreate a record that already saved. Report remaining
failures rather than treating transport success as persistence success.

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

Never persist secrets or unnecessary personal data. Prefer durable records; reserve
`work` for ephemeral logs handled by SLEEP `work_review` → `promote` / `discard`.
`pre_llm_call` runs once per user turn. `pre_verify` is only a file-edit finalization
gate, not an all-turn Stop hook. There is no guaranteed pre-edit injection or
pre-compaction persistence; act incrementally, and do not rely on hook timing.

## Verification

The exact record and every requested relationship must read back correctly.
A successful individual write is not proof that all session work was persisted.
