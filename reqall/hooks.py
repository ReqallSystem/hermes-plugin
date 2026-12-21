"""Fail-open Hermes hooks: turn-start recall and edited-code verification.

pre_tool_call cannot inject context; end/finalize hooks only log. Persistence
reminders run next turn and at pre_verify, not as a generic Stop/PreCompact gate.
"""
from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any, Dict, Optional

from . import client, state
from .config import project_name_override
from .project import ProjectBinding, bind_project, conceptual_query, extract_project_hint, machine_project_name

logger = logging.getLogger(__name__)
CODING_HINT = re.compile(r'\b(implement|update|change|edit|fix|debug|bug|refactor|migrat|architect|design|create|add|remove|test|build|review|audit|inspect|assess|examine|research|analy[sz]e|investigate|diagnose|release|deploy|document|wire|hook|plugin|persist|sleep)\w*\b', re.I)


def _session_id(**kwargs: Any) -> Optional[str]:
    value = kwargs.get('session_id') or kwargs.get('task_id') or kwargs.get('conversation_id')
    return str(value) if value else None


def _invoking_cwd(*, cwd=None, workdir=None, host_context=None, **_):
    for directory in (cwd, workdir):
        if isinstance(directory, (str, os.PathLike)) and os.path.isabs(directory):
            return os.fspath(directory)
    try:
        accessor = getattr(host_context, 'session_cwd', None)
        value = accessor() if callable(accessor) else None
        return value if isinstance(value, str) and os.path.isabs(value) else None
    except Exception:
        logger.debug('Hermes session cwd unavailable', exc_info=True)
        return None


def bind_session_project(*, prompt='', selected=None, **kwargs):
    directory = _invoking_cwd(**kwargs)
    if directory:
        return bind_project(cwd=directory, prompt=prompt, selected=selected)
    # bind_project(None) would inspect the shared gateway process directory.
    override = project_name_override()
    if override:
        return ProjectBinding(override, 'override', True)
    hint = extract_project_hint(prompt) or selected
    if hint:
        return ProjectBinding(hint, 'prompt', True)
    return ProjectBinding(machine_project_name(), 'machine', True)


def _user_message(**kwargs: Any) -> str:
    value = kwargs.get('user_message') or kwargs.get('message') or ''
    return str(value.get('content') or '') if isinstance(value, dict) else str(value)


def is_trivial_prompt(prompt: str) -> bool:
    return not prompt.strip() or bool(re.fullmatch(r'(hi|hello|hey|thanks|thank you|ok|okay|yo|sup)[!?.\s]*', prompt.strip(), re.I))


def is_dream_request(prompt: str) -> bool:
    return bool(re.match(
        r'^\s*(?:(?:please|can you|could you)\s+)?(?:run\s+)?(?:(?:reqall\s+)?dream\b|/reqall\s+dream\b|reqall[-:]dream\b)',
        prompt or '',
        re.I,
    ))


def is_nontrivial_prompt(prompt: str) -> bool:
    return not is_trivial_prompt(prompt) and not is_dream_request(prompt) and bool(CODING_HINT.search(prompt))


def _paths(values, cwd):
    # Lexical normalization also works for deleted entries and remote filesystems.
    return list(dict.fromkeys(os.path.normpath(os.path.join(cwd or '', value))
                              for value in values if isinstance(value, str) and value.strip()))


def _file_edit(tool_name, args, result, status, cwd):
    """None means no edit; an empty list means a mutation with unknown paths."""
    success = _successful(result, status)
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except ValueError:
            result = {}
    result = result if isinstance(result, dict) else {}
    if result.get('no_change') is True or str(status).lower() in {'blocked', 'denied', 'cancelled', 'unexecuted', 'disabled'}:
        return None
    body = args.get('patch') if tool_name == 'patch' and args.get('mode') == 'patch' else None
    declared = []
    moves = {}
    if isinstance(body, str):
        for line in body.splitlines():
            header = re.fullmatch(r'\*\*\*\s*(Update|Add|Delete|Move)\s+File:\s*(.+)', line)
            if header:
                kind, path = header.groups()
                if kind == 'Move' and '->' in path:
                    pair = [s.strip() for s in path.split('->', 1)]
                    declared.extend(pair)
                    moves[' -> '.join(pair)] = pair
                    moves[' -> '.join(_paths(pair, cwd))] = pair
                else:
                    declared.append(path.strip())
    reported = []
    for key in ('files_modified', 'files_created', 'files_deleted'):
        for path in result[key] if isinstance(result.get(key), list) else ():
            if isinstance(path, str):
                reported.extend(moves.get(path, [path]) if key == 'files_modified' else [path])
    if not success:
        # Validation failures have no writes. A V4A apply failure, however,
        # returns the operations already landed; never use its requested paths.
        return (_paths(reported, cwd) or None) if tool_name == 'patch' else None
    return (_paths(reported + [result.get('resolved_path')], cwd)
            or _paths(declared or [args.get('path'), args.get('file_path')], cwd))


def _is_mutating(tool_name: str, args: Dict[str, Any]) -> bool:
    if tool_name in {'write_file', 'patch', 'skill_manage', 'execute_code'}:
        return True
    if tool_name != 'terminal':
        return False
    cmd = str(args.get('command') or '').strip()
    if not cmd:
        return False
    # Deliberately conservative: substitutions, redirects and compounds can write.
    if any(c in cmd for c in ';|&<>`$\n') or '--output' in cmd or '--ext-diff' in cmd or '--textconv' in cmd:
        return True
    return not bool(re.match(r'^(ls|pwd|cat|head|tail|echo|which|rg)\b|^git\s+(status|diff|log|show)\b', cmd))


def _successful(result: Any, status: Any = None) -> bool:
    failed = {'failed', 'failure', 'error', 'blocked', 'cancelled', 'denied', 'partial'}
    if str(status).lower() in failed:
        return False
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except ValueError:
            return bool(result) and not result.lower().startswith(('error', 'failed', 'blocked'))
    if not isinstance(result, dict):
        return result is not None and result is not False
    if result.get('ok') is False or result.get('success') is False or result.get('isError') or result.get('error'):
        return False
    if str(result.get('status')).lower() in failed or result.get('exit_code') not in (None, 0):
        return False
    return all(_successful(result[k]) for k in ('result', 'data', 'structuredContent') if isinstance(result.get(k), dict))


def _bookkeeping_only(command: str) -> bool:
    # Recognize common literal forms only. Unknown options, redirects, shell
    # substitutions, and mixed commands stay on the conservative tracking path.
    simple = r'(?:git add (?:\.|-A)|git commit -m "[\w .,/:#-]+"|git push(?: [\w./-]+){0,2}|gh pr (?:create|merge)(?: [0-9]+)?)'
    return all(re.fullmatch(simple, part.strip()) for part in command.split('&&')) and ' --' not in command


def _mutation_observed(tool_name: str, result: Any, status: Any = None) -> bool:
    if tool_name not in {'terminal', 'execute_code'}:
        # Atomic file edits still require success; a failed edit is not a write.
        return _successful(result, status)
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except ValueError:
            return False
    if not isinstance(result, dict):
        return False
    unexecuted = {'blocked', 'denied', 'cancelled', 'disabled', 'unexecuted'}
    if (str(status).lower() in unexecuted
        or str(result.get('status')).lower() in unexecuted
        or result.get('executed') is False):
        return False
    if _successful(result, status) or result.get('executed') is True:
        return True
    # Nonzero process exits can follow writes. -1 is also the host's generic
    # pre-execution error sentinel, so it alone is not execution evidence.
    exit_code = result.get('exit_code')
    if type(exit_code) is int and exit_code != -1:
        return True
    if tool_name == 'execute_code':
        kernel = result.get('kernel')
        count = kernel.get('execution_count') if isinstance(kernel, dict) else None
        calls = result.get('tool_calls_made')
        return (type(count) is int and count > 0) or (type(calls) is int and calls > 0)
    return False


def _bind(st: Dict[str, Any], prompt: str = '', **kwargs: Any):
    selected = (extract_project_hint(prompt) or st.get('prompt_project_name')
                or (st.get('project_name') if st.get('project_source') == 'prompt' else None))
    if selected:
        st['prompt_project_name'] = selected
    binding = bind_session_project(prompt=prompt, selected=selected, **kwargs)
    if st.get('project_name') != binding.name:
        st.pop('acknowledged_turn_paths', None)
        st['project_id'] = None
        # The subscription cursor belongs to the old project; release it at session end.
        stale = st.pop('subscribed_project_id', None)
        if type(stale) is int:
            st.setdefault('stale_subscriptions', []).append(stale)
        # IDs are scoped to their binding; never reconcile old-project intent here.
        defaults = dict(consulted_records=[], selected_intents=[], written_intents=[],
                        outcome_records=[], outcome_revisions={}, pending_write_failures=[], dirty=False,
                        touched_paths=[], activities=[], delegate_activity=False, documenter_record_ids=[])
        buckets = st.setdefault('project_workflows', {})
        old = st.get('project_name')
        if old:
            buckets[old] = {key: st.get(key, default) for key, default in defaults.items()}
            restored = buckets.pop(binding.name, {})
        else:
            # Preserve work observed before this session's first binding.
            restored = {key: st.get(key, default) for key, default in defaults.items()}
        for key, default in defaults.items():
            st[key] = restored.get(key, default)
        st['work_revision'] = int(st.get('work_revision', 0)) + 1
    st.update(project_name=binding.name, project_source=binding.source,
              project_safe_to_upsert=binding.safe_to_upsert)
    if not binding.safe_to_upsert:
        st['project_id'] = None
    return binding


def on_session_start(**kwargs: Any) -> None:
    try:
        sid = _session_id(**kwargs)
        if sid:
            def start(st):
                _bind(st, **kwargs)
                _ensure_origin(st, sid)
            state.update(sid, start)
    except Exception:
        logger.exception('reqall session start failed (fail-open)')


def subagent_start(parent_session_id=None, child_session_id=None, child_goal='', **kwargs):
    """Remember launch scope, not the raw goal or any cross-profile child state."""
    if not parent_session_id or not child_session_id:
        return
    try:
        def start(st):
            runs = st.setdefault('child_runs', {})
            runs.pop(child_session_id, None)
            runs[child_session_id] = dict(project=st.get('project_name'), at=time.time(),
                revision=st.get('work_revision', 0),
                documenter=isinstance(child_goal, str) and child_goal.startswith('reqall-documenter:'))
            if len(runs) > 64:
                runs.pop(next(iter(runs)))
        state.update(parent_session_id, start)
    except Exception:
        logger.exception('reqall child start failed (fail-open)')


def subagent_stop(parent_session_id=None, child_session_id=None, child_status=None,
                  child_summary=None, tool_call_history=None, **kwargs):
    if not parent_session_id or not child_session_id:
        return
    try:
        def finish(st):
            run = st.get('child_runs', {}).pop(child_session_id, None)
            if not run:
                return  # repeated or uncorrelated stop; no known project
            target = st
            if run['project'] and run['project'] != st.get('project_name'):
                target = st.get('project_workflows', {}).get(run['project'])
                if target is None:
                    return
            if run['documenter']:
                # A receipt is a lookup hint, not a verified save or coverage.
                ids = re.findall(r'^Documented: #([1-9][0-9]{0,17})\b', child_summary or '', re.M) if isinstance(child_summary, str) else []
                hints = target.get('documenter_record_ids', []) + list(map(int, ids[-20:]))
                target['documenter_record_ids'] = list(dict.fromkeys(hints))[-20:]
            elif child_status == 'completed' or tool_call_history:
                target.update(dirty=True, delegate_activity=True)
                if target is st:
                    st['work_revision'] = int(st.get('work_revision', 0)) + 1
        state.update(parent_session_id, finish)
    except Exception:
        logger.exception('reqall child completion failed (fail-open)')


def _persist_nudge(st: Dict[str, Any]) -> str:
    project, source = st.get('project_name'), st.get('project_source', 'unbound')
    paths = ', '.join(st.get('touched_paths', [])[:8])
    activities = ', '.join(st.get('activities', []))
    hints = f' Observed activity: {activities}.' if activities else ''
    if any(r.get('documenter') and r.get('project') == project and
           0 <= time.time() - r.get('at', 0) < 300 for r in st.get('child_runs', {}).values()):
        hints += ' A documenter is in progress for its launch snapshot; coordinate before writing the same work.'
    reported = st.get('documenter_record_ids', [])
    if reported:
        hints += ' Unverified documenter IDs (check project and content before reusing): ' + ', '.join(f'#{i}' for i in reported) + '.'
    existing = st.get('outcome_records', [])
    if existing:
        hints += ' Already written: ' + ', '.join(f'#{i}' for i in existing[-20:]) + '. Verify and acknowledge current outcomes without rewriting. For newer work on the same item, update by ID.'
    if st.get('pending_write_failures'):
        hints += ' Partial saves: repair and verify by existing ID, never recreate: ' + str(st['pending_write_failures'][-20:]) + '.'
    return (
        f'[reqall] Persist meaningful work (touched: {paths}; project={project or "RESOLVE FIRST"}; source={source}). '
        'Use reqall_skill name=reqall-persist. Read reqall_session action=status with this session_id; '
        'persist exact outcome records and implements links to selected/written intent, or gap todo blocks links. '
        'Then reqall_session action=acknowledge with session_id, record_ids and the observed work_revision. '
        'A write alone does not acknowledge reconciliation. If unavailable, continue and disclose the gap; dirty state remains.' + hints
    )


def _ensure_origin(st: Dict[str, Any], sid: str) -> str:
    existing = st.get('origin_session_id')
    if client.valid_origin_label(existing):
        return existing
    label = client.origin_label(sid)
    st['origin_session_id'] = label
    return label


def _own_origin(st: Dict[str, Any], sid: str) -> Optional[str]:
    return _ensure_origin(st, sid)


def _subscription_updates(sid: str, st: Dict[str, Any]) -> Optional[str]:
    """Subscribe the bound project once per session, then drain new events each turn.

    One poll per turn; fail-open and silent when the server predates
    subscriptions (unknown tool) or is unreachable.
    """
    pid = st.get('project_id')
    if type(pid) is not int or st.get('subscriptions_unavailable'):
        return None
    # A previous binding's cursor is released before the new one is created so
    # the two never share a (project, subscriber) row.
    _release_stale(sid, keep=pid)
    if st.get('subscribed_project_id') != pid:
        sub = client.subscribe_project(pid, sid)
        if not _successful(sub):
            if client.unsupported_tool(sub):
                state.update(sid, lambda cur: cur.update(subscriptions_unavailable=True))
            return None
        def remember(cur):
            if cur.get('project_id') == pid:
                cur['subscribed_project_id'] = pid
        state.update(sid, remember)
    poll = client.poll_subscriptions(sid, project_id=pid)
    if not _successful(poll):
        return None
    return client.format_updates(poll, _own_origin(st, sid))


def pre_llm_call(**kwargs: Any) -> Optional[Dict[str, str]]:
    try:
        from .review import REVIEW_REQUEST
        # Don't bootstrap, search, poll, select intent or update the session on a lookup.
        # The permissive message helper is ONLY an intent-to-reference detector;
        # the resolver validates the original typed field without stripping/coercion.
        if '@reqall:' in _user_message(**kwargs):
            from .references import read_exact
            text = read_exact(kwargs.get('user_message'), ctx=kwargs.get('host_context'),
                              session_id=kwargs.get('session_id'), turn_id=kwargs.get('turn_id'))
            return {'context': text} if text else None
        sid = _session_id(**kwargs)
        if not sid:
            return None
        prompt = _user_message(**kwargs)
        bindings = []
        def begin(st):
            bindings.append(_bind(st, prompt=prompt, **kwargs))
            _ensure_origin(st, sid)
            st.update(last_user_prompt=prompt[:500], persist_nudge_sent=False)
            st['readonly_review_turn'] = prompt == REVIEW_REQUEST
            st.pop('acknowledged_turn_paths', None)
            st.pop('last_pre_edit_note', None)
            st.pop('pending_doc_nudge', None)
        st = state.update(sid, begin)
        binding = bindings[0]
        if st.get('readonly_review_turn'):
            # Review must not bootstrap a project, advance a subscription cursor,
            # or invite the agent to persist unrelated pending work.
            return {'context': f'[reqall] Read-only review. Bound project: {binding.name}; session_id={sid}.'}
        chunks = []
        if is_nontrivial_prompt(prompt):
            if binding.safe_to_upsert and binding.name:
                up = client.upsert_project(binding.name)
                pid = client.parse_project_id(up) if _successful(up) else None
                if pid is not None:
                    def save_project(current):
                        if current.get('project_name') == binding.name:
                            current['project_id'] = pid
                    st = state.update(sid, save_project)
            query = conceptual_query('', prompt) or prompt[:500]
            # recall and unfinished when the server's tool list offers them;
            # otherwise search and the open list_records listing.
            sr = client.recall(query, project_name=binding.name, limit=5)
            opened = client.unfinished(st['project_id']) if st.get('project_id') is not None else None
            chunks.append(client.format_recall(binding.name, sr, opened, binding=binding.as_dict()))
            chunks.append(
                'Before edits, search for relevant intent. When supported by the tool schema, use '
                'include_body: true, max_body_chars: 2000 and status only for lifecycle filters. '
                'Reuse full hits; get_record only for missing or truncated bodies during recall. '
                'Look up a file path with search, not recall. Before changing tracked work, call '
                'implications with the record ID when the server offers it, otherwise impact. '
                'Reading is consultation, not a commitment; select existing specs with '
                'reqall_session action=select_intent record_id=ID.')
        updates = _subscription_updates(sid, st)
        if updates:
            chunks.append(updates)
        if st.get('dirty') or st.get('selected_intents') or st.get('written_intents'):
            chunks.append(_persist_nudge(st))
        if chunks:
            chunks.append(f'[reqall] session_id={sid}; work_revision={st.get("work_revision", 0)}')
            return {'context': '\n\n'.join(chunks)}
        return None
    except Exception:
        logger.exception('reqall turn recall failed (fail-open)')
        return {'context': '[reqall] Recall unavailable; continue and disclose missing context. Use reqall_skill name=reqall-context.'}


def pre_tool_call(tool_name: str = '', args: Optional[Dict] = None,
                  params: Optional[Dict] = None, **kwargs: Any):
    """Snapshot identified writes before dispatch; never block or call the network."""
    try:
        sid, call_id = _session_id(**kwargs), kwargs.get('tool_call_id')
        native_write = tool_name == 'reqall' and (args or params or {}).get('action') == 'upsert_record'
        if sid and isinstance(call_id, str) and call_id and (native_write or tool_name.lower() == 'mcp__reqall__upsert_record'):
            def remember(st):
                starts = st.setdefault('write_starts', {})
                starts[call_id] = st.get('work_revision', 0)
                if len(starts) > 64:
                    starts.pop(next(iter(starts)))
            state.update(sid, remember)
    except Exception:
        logger.exception('reqall write snapshot failed (fail-open)')
    return None


def post_tool_call(tool_name: str = '', args: Optional[Dict] = None,
                   result: Any = None, params: Optional[Dict] = None, **kwargs: Any) -> None:
    try:
        sid = _session_id(**kwargs)
        if not sid:
            return
        args = args if args is not None else (params or {})
        if tool_name == 'reqall' or tool_name.lower().startswith('mcp__reqall__'):
            from .workflow import track_result
            status = str(kwargs.get('status') or '').lower()
            # The host correctly labels a partial link failure as an error, but
            # that must not erase the successful record write inside the result.
            partial_save = (status in {'error', 'failed', 'partial'}
                            and client.normalize_result(result).get('record_saved'))
            if _successful({}, status) or partial_save:
                track_result(sid, tool_name, args, result, call_id=kwargs.get('tool_call_id'))
        elif tool_name in {'patch', 'write_file'}:
            paths = _file_edit(tool_name, args, result, kwargs.get('status'), _invoking_cwd(**kwargs))
            if paths is not None:
                state.mark_dirty(sid, paths=paths, activity=None if paths else tool_name)
        elif _is_mutating(tool_name, args) and _mutation_observed(tool_name, result, kwargs.get('status')):
            if (tool_name == 'terminal' and _successful(result, kwargs.get('status'))
                    and _bookkeeping_only(str(args.get('command') or ''))):
                return
            state.mark_dirty(sid, activity=tool_name)
    except Exception:
        logger.exception('reqall tool tracking failed (fail-open)')


def pre_verify(**kwargs: Any) -> Optional[Dict[str, str]]:
    try:
        sid = _session_id(**kwargs)
        if not sid:
            return None
        sent = []
        def gate(st):
            if st.get('readonly_review_turn'):
                return
            known = set(st.get('acknowledged_turn_paths', [])) | set(st.get('touched_paths', []))
            changed = [p for p in _paths(kwargs.get('changed_paths') or [], _invoking_cwd(**kwargs))
                       if p not in known]
            if changed:
                st['dirty'] = True
                st['work_revision'] = int(st.get('work_revision', 0)) + 1
                st.setdefault('touched_paths', []).extend(changed)
            if kwargs.get('attempt', 0) != 0 or st.get('persist_nudge_sent'):
                return
            if not (st.get('dirty') or st.get('selected_intents') or st.get('written_intents')):
                return
            st['persist_nudge_sent'] = True
            sent.append(_persist_nudge(st) + f' session_id={sid}; work_revision={st.get("work_revision", 0)}')
        state.update(sid, gate)
        return {'action': 'continue', 'message': sent[0]} if sent else None
    except Exception:
        logger.exception('reqall verification reminder failed (fail-open)')
        return None


def _unsubscribed(pid: int, sid: str) -> bool:
    """True once the server no longer holds this cursor (or never could)."""
    try:
        result = client.unsubscribe_project(pid, sid, timeout=4.0)
    except Exception:
        logger.debug('reqall unsubscribe failed (fail-open)', exc_info=True)
        return False
    return _successful(result) or client.unsupported_tool(result)


def _release_stale(sid: str, keep: Optional[int] = None) -> None:
    """Release cursors left by earlier project bindings; keep what fails for a later attempt."""
    stale = [v for v in dict.fromkeys(state.load(sid).get('stale_subscriptions', [])) if type(v) is int]
    if not stale:
        return
    remaining = [pid for pid in stale if pid != keep and not _unsubscribed(pid, sid)]
    def save(cur):
        if remaining:
            cur['stale_subscriptions'] = remaining
        else:
            cur.pop('stale_subscriptions', None)
    state.update(sid, save)


def _release_subscription(sid: str) -> None:
    """Drop this session's server-side cursors, forgetting each only after the server confirms."""
    _release_stale(sid)
    pid = state.load(sid).get('subscribed_project_id')
    if type(pid) is int and _unsubscribed(pid, sid):
        state.update(sid, lambda cur: cur.pop('subscribed_project_id', None))


def on_session_end(**kwargs: Any) -> None:
    try:
        sid = _session_id(**kwargs)
        if not sid:
            return
        if state.load(sid).get('dirty'):
            logger.info('reqall session ends with unacknowledged work session=%s', sid)
        _release_subscription(sid)
    except Exception:
        logger.exception('reqall session end failed (fail-open)')


def on_session_finalize(**kwargs: Any) -> None:
    """Logging only; this notification cannot force persistence."""
    on_session_end(**kwargs)
