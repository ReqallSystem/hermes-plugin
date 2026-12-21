---
name: reqall-dream
description: Sample a diverse cross-section of project memory and save practical improvements, counterfactuals, and speculative leaps as dream records.
---

# Dream — Generative Memory Review

> **Hermes host:** Prefer plugin tool `reqall` (`action` + `arguments`). Host MCP: `mcp__reqall__*` / `mcp__Reqall__*`. `reqall_skill` / `/reqall dream` if `skill_view` is off.

Run only when the user explicitly asks to dream on a project. Review a diverse
cross-section of project memory and generate 3–6 proposals spanning practical
improvements, counterfactual end-states, and wild, almost-hallucinatory leaps.
Dreams are saved as `dream` records (excluded from normal search, recall,
listing, and dependency views) and later reviewed in SLEEP.

## Steps

1. **Resolve project and sample** — Preserve an explicit requested Dream
   target; otherwise read `reqall_session action=status` and use its
   authoritative bound `project_name` (never recompute a different identity
   mid-turn). Call `reqall action=dream_sample` with `project_name`, plus
   `prompt` if the user supplied a seed topic or question, and
   `include_other_projects: true` **only** if the user explicitly asked for
   cross-project wildcards (default is `false`, and the server skips it on
   shared or public targets). Do **not** call `upsert_project` first —
   `dream_sample` resolves without creating a project.
   - If `dream_sample` returns `dream_sample_unavailable` (or is not offered by
     the host MCP tools), the server is older: say so and stop. Do not rebuild
     a sample from `list_records`.
   - If `dream_sample` returns `tool_discovery_failed`, report that the server's
     tool list could not be read and stop or retry when reachable.

2. **Check minimum memory** — If `stats.project_record_count < 3`, say there
   isn't enough project memory to dream on yet and stop.

3. **Inspect the sample and verify truncated sources** — Read every sampled
   record, its `sample_reason`, its 1-hop `links`, and `existing_dreams`. Avoid
   repeating anything already in `existing_dreams` or tracked as a linked
   `todo` or `issue`. **Before claiming a contradiction, proposing an edit, or
   citing details from a shortened excerpt on any record with
   `body_truncated: true`, call `get_record` on it first.**

4. **Generate 3–6 dreams across two tiers**:
   - **Practical (`DREAM:` prefix, 2–4 records):**
     - Stale or contradicting memory: a live `arch` or `spec` conflicting with
       an open `issue` or newer `proc`, with a concrete proposed update.
     - Counterfactual end-state: simulate *"what does the system look or behave
       like once this `todo` or `issue` is resolved?"* and name the follow-on
       simplification or capability.
     - Missing synthesis: an `orphan` + `hub`, or `proc` + `spec`, that imply a
       cleaner abstraction or missing invariant.
   - **Speculative / liminal (`WILD:` prefix, 1–2 records):**
     - Assumption inversion: invert a core assumption in a sampled `arch`/`spec`.
     - Unexpected collision: fuse two unrelated sampled records (or a
       `cross_project` wildcard) into a novel feature or architecture jump.
     - Constraint removal: imagine the biggest recurring bottleneck in the
       sample vanished — what would you build instead?
     - Even wild dreams must cite the exact sampled record IDs that sparked
       them and state *what would have to be true* for the idea to work.

5. **Save or display** — Check `project.can_write`:
   - If `project.can_write` is `true`: auto-save each dream via
     `reqall action=upsert_record` with `project_id: project.id`,
     `kind: "dream"`, `status: "open"`, `title` (`DREAM: ...` or `WILD: ...`),
     a concise structured `body` (`Sparked by`, `Proposal`, `Why it matters`,
     and for `WILD:` `What would have to be true`), and inline `links` using
     `relationship: "related"`, `target_table: "records"`, and
     `direction: "outgoing"` to each inspiring record with `linkable: true`
     (cite any non-linkable inspirations in the body text instead). Native
     `reqall` attaches the `hermes:<session>` attribution label automatically
     when supported.
   - **Duplicate handling for dreams:** for `action: "deduplicated"`, treat it
     as already saved. For `error.code: "duplicate_candidate"`, **skip saving
     that dream** (do **not** pass `allow_duplicate: true` and do not overwrite
     the existing dream) and note which existing record it matched.
   - **Check inline link results:** every inline link reports `created`,
     `existing`, or `error`. Repair an `error` with `upsert_link` without
     recreating the saved record, and report any unresolved error.
   - **Redaction:** omit secrets and unnecessary personal data; placeholders
     such as `[redacted:github_token]` or `[redacted:high_entropy]` on readback
     are expected — never resend to bypass redaction.
   - Speculative `dream` writes do not cover pending code work and are not
     acknowledged via `reqall_session action=acknowledge`.
   - If `project.can_write` is `false`: present the dreams directly in your
     reply without calling `upsert_record` and note that the project is
     read-only (or writes are disabled).

6. **Report** — Summarize sampled counts (by `sample_reason`, seed prompt if
   used, and whether cross-project wildcards were skipped), list every saved
   (or displayed) dream with its ID, tier, title, and inspiring source IDs, and
   note any skipped duplicates or link errors.

## Guardrails

- **Never mutate non-`dream` records during Dream.** Propose updates as `dream`
  records linked `related` to the target.
- **Only use `related` links** from a `dream` (`implements`, `tests`, `blocks`,
  and `parent` are rejected on dreams).
- **Never request `include_dreams: true` outside Dream and SLEEP.** Unvetted
  dreams stay out of normal context, review, triage, and check.
- **Never pull private material into a shared or public project.** Cross-project
  wildcards are off by default and never used on shared or public targets.
- **No fabricated record IDs.** Cite only IDs returned by `dream_sample` or
  verified via `get_record`.

## Project routing

Read `reqall_session action=status`: its bound session identity is authoritative
for recall, work, persistence, and verification. Do not recompute a different name
between steps. Preserve deliberate operation targets (including Dream and SLEEP)
and `.user`. Automatic precedence: trimmed `REQALL_PROJECT_NAME` / scoped
`settings.project_name` → network git origin → explicit labelled `project_name` /
`project` prompt or retained session selection → nearest valid `.reqall.yml` /
`.reqall.yaml` → nearest valid package (`package.json` > `go.mod` > `Cargo.toml`
per directory) → exact path relative to `REQALL_WORKSPACE_ROOT` or nearest
`.reqall-workspace` marker → reserved `.machine/<short-lower-host>/<os-user>`.
`REQALL_MACHINE_NAME` / scoped `settings.machine_name` overrides the whole host
(dots retained); use actual OS user. Never use an unconstrained cwd basename,
incidental prose path, or synthetic report example. Git accepts HTTP(S)/SSH/git
URLs or SCP, not local/file origins; retain final two path segments, trimming
trailing slashes and `.git`, without migrations. Use only regular UTF-8 metadata
files of at most 64 KiB. YAML supports simple top-level `project` / `name`
strings (project preferred, .yml before .yaml), matching quotes and comments;
reject null/boolean/numeric values, malformed quoting and contradictory
duplicates. JSON `name` must be a string; only valid npm `@scope/name` removes
one `@`. Go preserves the complete module path after comments; Cargo reads only
a simple quoted `[package]` name, never bin/dependency names. Validate ASCII
alphanumeric `._-` slash segments before normalization; reject absolute/drive/UNC,
backslash/tilde and empty/dot/dotdot segments. Metadata named `src` is valid.
Scan nearest valid ancestors, stopping at a containing workspace root inclusively.
Workspace settings default to process environment; relative roots resolve from
cwd, `~/` from home. Resolve real paths before containment; reject symlink
escapes and invalid/nonancestor configured roots without marker fallback. Root
equality gives no relative identity. Keep every relative segment. Explicit names
are preserved, not subjected to new metadata validation. Never migrate records
or touch profiles. Do not call `upsert_project` before `dream_sample`.
