---
name: reqall-sleep
description: Consolidate memory and review work logs and dreams.
---

# SLEEP — compress project memory

> **Hermes host:** Prefer plugin tool `reqall` (`action` + `arguments`). Host MCP: `mcp__reqall__*` / `mcp__Reqall__*`. `reqall_skill` / `/reqall sleep` if `skill_view` is off.

**Goal:** Preserve **knowledge** in a **minimal number of short, non-redundant records**.
User invoked sleep → rewrite and delete are expected. Compression is the point.
Knowledge = decisions, outcomes, constraints, IDs, contracts — not session prose.

Ops: `consolidate` · `split` · `compact` · `skip` · `crosslink` · `promote` · `discard` · `keep_dream`

Rate-limited ~once per 24h per project. **Modest progress is success**.

## Decision table

| Signal | Action |
|--------|--------|
| Server cluster of highly similar resolved/archived | **consolidate** → one terse durable record; **sources deleted** |
| Isolated resolved/archived; durable but verbose | **compact** |
| Isolated resolved/archived; pure noise | **skip** |
| Active/open; 2+ clearly separable topics | **split** (original deleted by apply) |
| Active/open; single topic, already clear | leave (no op) |
| Cross-project pair; same concept, discovery-useful | **crosslink** |
| Cross-project pair; superficial token overlap | omit |
| `work_review`: unique durable information after comparison | **promote** → durable kind(s), then work log deleted |
| `work_review`: no unique durable information after comparison | **discard** only after preserving useful relationships |
| `dream_review`: actionable idea worth tracking | **promote** → lasting kind (strip `DREAM:`/`WILD:`; confirm before `spec`/`arch`); dream deleted |
| `dream_review`: promising idea not ready for action yet | **keep_dream** → sets `status: active` in place (leaves review queue) |
| `dream_review`: stale, moot, or already covered | **discard** → deletes the dream |
| Candidate unclear / not obvious | **omit this pass** |

`promote` / `discard` apply to `kind: work` and `kind: dream`. `keep_dream`
applies only to `kind: dream`. Never emit `work` or `dream` from
consolidate/split/promote. Prefer `info` / `arch` / `todo` / `issue` when promoting.

## WORK review policy

Use host equivalents of the tool names below, and only advertised operations/kinds.
If the required reads or operations are unavailable, omit the candidate this pass.

1. Read each WORK log with `get_record`, paginate incoming/outgoing `list_links`,
   and read linked ARCH/SPEC and other durable records. Use project-scoped `search`
   to find existing intent and knowledge, especially when links are missing.
2. **Alignment is not redundancy.** Preserve unique implementation constraints,
   regression fixes, test evidence, outcomes, and remaining limitations even when
   the work followed its spec. Use `promote` into appropriate durable kinds.
3. **Discard only after comparison shows no unique durable information.** Identify
   the surviving records that cover useful content; a knowledge-free log needs none.
   Preserve useful relationships on durable records before discarding: `discard`
   deletes the log's links too. If coverage or relationship meaning is unclear, omit.
4. Preserve an evidence-backed unresolved deviation as a linked `issue`, separating
   expected behavior, observed behavior, and uncertainty about the cause. The
   implementation or the spec may be wrong. Do not automatically rewrite ARCH/SPEC.
5. **Missing links do not prove new requirements.** Reuse intent found by search.
   Promote a novel fact to `info` (or another fitting durable kind); use `spec` only
   for confirmed requirements, never to turn an unapproved proposal into a decision.
6. **Leave ambiguous cases unchanged.** Preserve historical qualifications: dated
   test results and past PR state are not current deployment/runtime guarantees.
7. Before apply, snapshot source records/links and re-read touched records for drift.
   After apply, inspect every result, read back outputs and surviving links, and
   verify deleted sources return structured not-found. Link a new issue to its
   relevant intent with `upsert_link` if needed, then verify. Repair only confirmed
   missing edges. Never replay a destructive batch after an ambiguous response.

## DREAM review policy

If `dream_review` is absent from `sleep_candidates` or `keep_dream` is not
offered by `sleep_apply`, the server predates dream review: skip this section
and continue with the rest of SLEEP.

1. Read each dream with `get_record`, inspect its `related` links with
   `list_links`, and read the linked records before deciding.
2. **Promote actionable ideas** into lasting kinds (`todo`, `issue`, `info`,
   `proc`, `test`, or — only with explicit user confirmation — `spec`/`arch`).
   Strip `DREAM:` / `WILD:` prefixes, use the target kind's standard prefix and
   not-yet-done status (`open`, or `active` for `info`/`proc`), and drop
   speculative scaffolding. **Never promote a dream to `spec` or `arch` without
   explicit user confirmation** — a dream is not an approved requirement or
   decision.
3. **Keep promising dreams** with `keep_dream` when an idea is worth revisiting
   but not ready for action; it marks the dream `active` in place so it leaves
   the `dream_review` queue.
4. **Discard stale, moot, or duplicate dreams** with `discard` when already
   covered or invalidated by current records.
5. Leave unclear dreams unchanged (omit this pass).

## Steps

1. **Project** — preserve the explicit requested SLEEP target; otherwise use the
   authoritative session binding. Follow Project routing below; never silently
   replace an explicit target with cwd discovery.
2. **Candidates** — `sleep_candidates` with `project_id`. If rate-limited,
   report next eligible time and stop.
3. **Summary** — counts: consolidate, compact/skip, split, crosslink,
   work_review, dream_review (when present). Empty → "No eligible candidates this pass."
4. **Select ops** — decision table, WORK review policy, and DREAM review policy above. Bodies: terse, non-redundant.
5. **Apply** — one `sleep_apply` with the batch. No per-op confirmation, except before promoting a dream to `spec` or `arch`.
6. **Verify** — inspect every apply result for partial failures. Read back exact
   surviving/new records and required links; verify deleted source IDs are absent.
   Do not retry the whole destructive batch after an ambiguous response.
7. **Report** — consolidated / compacted / split / crosslinked / skipped /
   promoted / kept_dreams / discarded / errors.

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

## Rules

- Knowledge ≠ wording. Prose is disposable; durable facts are not; dreams are not yet knowledge.
- **consolidate always deletes sources**. **promote** and **discard** delete
  the work log or dream; **keep_dream** marks a dream `active` in place.
- Do not ask whether rewrite/delete is OK — user ran sleep — except before
  promoting a dream to `spec` or `arch`, which requires confirmation.
- Unclear candidate → omit.
- Server validation does not replace result/readback verification.
- Never persist secrets. Prefer durable records, not raw transcripts.
