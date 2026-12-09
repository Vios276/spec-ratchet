#!/usr/bin/env python3
"""Aggregate spec-driven implementation metrics from Claude Code session logs.

Reads <project-dir>/<session>.jsonl and <project-dir>/<session>/subagents/*.jsonl.
Standard library only. The project directory is an argument; nothing project-specific lives here.

    measure.py <project-dir> [--session ID ...] [--spec FEATURE] [--from YYYY-MM-DD] [--to YYYY-MM-DD]
               [--full-test-script NAME] [--plugin-version V] [--json]
"""
import argparse
import collections
import glob
import json
import os
import re
import sys

# ======================================================================
# Classification rules. Both the original `kiro-*` skill format and the
# `spec` plugin format are recognized.
# ======================================================================

# Report blocks written by each role (see kiro-impl/templates and kiro-review).
# A role is decided by the report an agent wrote; prompt markers are the fallback.
_FIELD = r'^[ \t]*(?:[-*][ \t]+)?\**{}:?\**:?[ \t]*(.+)$'
VERDICT_RE = re.compile(_FIELD.format('VERDICT'), re.M)           # - VERDICT: APPROVED | REJECTED
STATUS_RE = re.compile(_FIELD.format('STATUS'), re.M)             # - STATUS: READY_FOR_REVIEW | BLOCKED | NEEDS_CONTEXT
NEXT_ACTION_RE = re.compile(_FIELD.format('NEXT_ACTION'), re.M)   # - NEXT_ACTION: RETRY_TASK | BLOCK_TASK | STOP_FOR_HUMAN
DECISION_RE = re.compile(_FIELD.format('DECISION'), re.M)         # validate-impl: - DECISION: GO | NO-GO | MANUAL_VERIFY_REQUIRED
TASK_LINE_RE = re.compile(_FIELD.format('TASK'), re.M)            # - TASK: <task-id> ...
STATUS_VALUES = ('READY_FOR_REVIEW', 'BLOCKED', 'NEEDS_CONTEXT')
NEXT_ACTION_VALUES = ('RETRY_TASK', 'BLOCK_TASK', 'STOP_FOR_HUMAN')
APPROVED_RE = re.compile(r'^\W*(APPROV|PASS\b)', re.I)               # 0.3 reviewer: pass | fail
REJECTED_RE = re.compile(r'^\W*(REJECT|REQUEST|CHANGES|NEEDS|FAIL\b)', re.I)   # REQUEST CHANGES / NEEDS_FIXES count as rejections

# Prompt / description markers (fallback when an agent wrote no report block).
PROMPT_MARKERS = (
    ('implementer', re.compile(r'implementer-prompt')),
    ('reviewer', re.compile(r'reviewer-prompt|REVIEW_PROTOCOL_PATH')),
    ('debugger', re.compile(r'debugger-prompt|DEBUG_PROTOCOL_PATH')),
)
DESCRIPTION_MARKERS = (
    ('reviewer', re.compile(r'kiro-review|spec:(?:re-)?review')),
    ('debugger', re.compile(r'kiro-debug|spec:debug')),
)
FINAL_VALIDATION_RE = re.compile(r'validate-impl')               # prompt, description, or Skill name

# Task identifiers: "<spec> <n.m>", lists joined by "·" or ",", ranges "a.b~a.c".
SPEC_DIR_RE = re.compile(r'(?:\.kiro/|(?<![\w./-]))specs/([A-Za-z0-9][\w-]*)/')   # spec folder inside prompts
TASK_REF_RE = re.compile(r'(?:(?<![\w.-])([a-z][a-z0-9]*(?:-[a-z0-9]+)*)[ \t]+)?(\d+\.\d+)(?![\d.]*\d)')
LIST_SEP_RE = re.compile(r'[ \t]*([·,~∼])[ \t]*(\d+\.\d+)')
COMMIT_LINE_RE = re.compile(r'^([0-9a-f]{7,12}) (\w+)\(([^)\s]+)\): (.+)$', re.M)   # `git log --format='%h %s'`
HASH_RE = re.compile(r'(?<![0-9a-zA-Z])([0-9a-f]{7,12})(?![0-9a-zA-Z])')

# Test runs. A command segment must START with a runner (echo / grep of a runner name is ignored).
_RUNNER_SRC = (
    r'(?:^|&|\|\||;|\n|\(|\bdo\b|\bthen\b)[ \t]*(?:[A-Za-z_][A-Za-z0-9_]*=\S*[ \t]+)*(?:(?:timeout|time|nice|nohup|env)[ \t]+(?:\d+[smh]?[ \t]+)?)*'
    r'(?:(?:pnpm|npm|yarn|npx|bunx?)[ \t]+(?:exec[ \t]+|run[ \t]+)?|(?:\./)?node_modules/\.bin/)?'
    r'(vitest[ \t]+run|playwright[ \t]+test|node[ \t]+--test|jest|test(?::[\w:.-]+)?|test:[\w:.-]+@EXTRA@)'
    r'(?=[ \t]|$|\n|;|&|\|)([^|;&\n]*)')
TEST_RUNNER_RE = re.compile(_RUNNER_SRC.replace('@EXTRA@', ''))
RUNNER_NEEDS_PM_RE = re.compile(r'^(?:jest|test.*)$')           # bare "test" only counts behind a package manager
PM_PREFIX_RE = re.compile(r'(?:pnpm|npm|yarn)[ \t]+(?:run[ \t]+)?$')
FULL_SCRIPT_RE = None                                           # --full-test-script: a project script that always runs the whole suite
NO_RUN_FLAGS = ('--list', '--help', '-h', '--version')
VALUE_FLAGS = {'--config', '-c', '--root', '--project', '--workers', '--timeout', '--retries', '--reporter',
               '--repeat-each', '--grep', '-g', '-t', '--testNamePattern', '--shard', '--output', '--outputFile',
               '--silent', '--pool', '--maxWorkers', '--max-workers'}
# scoped = at least one positional argument (file / directory / variable) after the runner; full = none.

# ======================================================================


def parse_ids(text):
    """Return [(spec_token | None, 'n.m')] for the FIRST id list in text (later numbers are references,
    e.g. requirement numbers). Lists and ranges are expanded. Version-like tokens (v2) are not specs."""
    m = TASK_REF_RE.search(text)
    if not m:
        # A major task without sub-tasks has a bare number id; accept it only when it is the whole text (a TASK: field).
        return [(None, text.strip())] if re.fullmatch(r'\d+', text.strip()) else []
    spec = m.group(1) if m.group(1) and not re.fullmatch(r'v\d+', m.group(1)) else None
    out = [(spec, m.group(2))]
    prev, pos = m.group(2), m.end()
    while True:
        s = LIST_SEP_RE.match(text, pos)
        if not s:
            return out
        sep, nxt = s.group(1), s.group(2)
        if sep in '~∼' and prev.split('.')[0] == nxt.split('.')[0]:
            a, b = int(prev.split('.')[1]), int(nxt.split('.')[1])
            out += [(spec, f"{prev.split('.')[0]}.{k}") for k in range(a + 1, b + 1)]
        else:
            out.append((spec, nxt))
        prev, pos = nxt, s.end()


def spec_alias(short, full):
    a, b = short.split('-'), full.split('-')
    return any(b[i:i + len(a)] == a for i in range(len(b) - len(a) + 1))


def text_of(content):
    if isinstance(content, str):
        return content
    return '\n'.join(b.get('text', '') for b in content if isinstance(b, dict) and b.get('type') == 'text')


def read_records(path):
    """Yield parsed assistant / user / compact records only (cheap pre-filter on the raw line)."""
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            if '"type":"assistant"' not in line and '"type":"user"' not in line and 'compact_boundary' not in line:
                continue
            try:
                yield json.loads(line)
            except ValueError:
                yield {'type': '_bad'}


def test_runs(cmd):
    """Return a list of 'full' / 'scoped' for each test run in a shell command."""
    runs = []
    for m in TEST_RUNNER_RE.finditer(cmd):
        runner, args = m.group(1), m.group(2)
        if RUNNER_NEEDS_PM_RE.match(runner) and not PM_PREFIX_RE.search(cmd[:m.start(1)]):
            continue
        if any(f in args.split() for f in NO_RUN_FLAGS):
            continue
        if FULL_SCRIPT_RE and FULL_SCRIPT_RE.search(runner):
            runs.append('full')
            continue
        toks = re.sub(r'\d*>>?&?\S*|<\S*', ' ', args).split()
        pos, skip = 0, False
        for t in toks:
            if skip:
                skip = False
            elif t == '--':
                continue
            elif t.startswith('-'):
                skip = t in VALUE_FLAGS
            else:
                pos += 1
        runs.append('scoped' if pos else 'full')
    return runs


def usage_add(acc, u):
    acc['input'] += u.get('input_tokens') or 0
    acc['output'] += u.get('output_tokens') or 0
    acc['cache_read'] += u.get('cache_read_input_tokens') or 0
    acc['cache_write'] += u.get('cache_creation_input_tokens') or 0


def new_usage():
    return {'input': 0, 'output': 0, 'cache_read': 0, 'cache_write': 0}


def in_range(ts, lo, hi):
    return bool(ts) and (not lo or ts[:10] >= lo) and (not hi or ts[:10] <= hi)


def scan_file(path, lo, hi):
    """One pass over a main or subagent log. Returns a dict of raw events."""
    r = {'texts': [], 'tests': [], 'usage': new_usage(), 'turns': [], 'commits': [], 'compacts': 0,
         'bad': 0, 'first_ts': None, 'last_ts': None, 'prompt': '', 'agent_calls': [], 'skills': []}
    seen_msg = set()
    last_tool_ts = {}
    for d in read_records(path):
        t = d.get('type')
        ts = d.get('timestamp')
        if t == '_bad':
            r['bad'] += 1
            continue
        if t == 'system':
            if d.get('subtype') == 'compact_boundary' and in_range(ts, lo, hi):
                r['compacts'] += 1
            continue
        if ts and not in_range(ts, lo, hi) and (lo or hi):
            continue
        if ts:
            r['first_ts'] = r['first_ts'] or ts
            r['last_ts'] = ts
        msg = d.get('message') or {}
        content = msg.get('content')
        if t == 'user':
            if isinstance(content, str) and not r['prompt'] and d.get('isSidechain'):
                r['prompt'] = content
            if isinstance(content, list):
                for b in content:
                    if isinstance(b, dict) and b.get('type') == 'tool_result':
                        out = text_of(b.get('content') or '')
                        for m in COMMIT_LINE_RE.finditer(out):
                            r['commits'].append((ts, m.group(1), m.group(3), m.group(4)))
                        res = d.get('toolUseResult')
                        if isinstance(res, dict) and res.get('agentId'):
                            r['agent_calls'].append((b.get('tool_use_id'), res['agentId']))
            continue
        if t != 'assistant' or not isinstance(content, list):
            continue
        mid = msg.get('id')
        if msg.get('usage') and mid not in seen_msg:      # one API response is logged once per content block
            seen_msg.add(mid)
            usage_add(r['usage'], msg['usage'])
            u = new_usage()
            usage_add(u, msg['usage'])
            r['turns'].append((ts, u))
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get('type') == 'text':
                r['texts'].append((ts, b.get('text', ''), 'text'))
            elif b.get('type') == 'tool_use':
                inp = b.get('input') or {}
                if b['name'] == 'SubagentHandback':
                    r['texts'].append((ts, inp.get('message', ''), 'handback'))
                elif b['name'] == 'Bash':
                    for kind in test_runs(inp.get('command', '')):
                        r['tests'].append((ts, kind))
                elif b['name'] == 'Skill':
                    r['skills'].append((ts, inp.get('skill', '')))
                elif b['name'] == 'Agent':
                    r['agent_calls'].append((b.get('id'), None))
    return r


def verdict_events(texts):
    """Each `## Review Verdict` block = one review event: (ts, 'APPROVED'|'REJECTED'|'UNKNOWN', task-line).
    A verdict written in plain text and repeated in the hand-back message right after it counts once."""
    def parse(ts, text):
        ev = []
        ms = list(VERDICT_RE.finditer(text))
        for i, m in enumerate(ms):
            raw = m.group(1).strip().strip('*').strip()
            v = 'APPROVED' if APPROVED_RE.match(raw) else 'REJECTED' if REJECTED_RE.match(raw) else 'UNKNOWN'
            end = ms[i + 1].start() if i + 1 < len(ms) else len(text)
            tl = TASK_LINE_RE.search(text, m.end(), end)
            ev.append((ts, v, tl.group(1) if tl else '', raw))
        return ev

    out, pending = [], []
    for ts, text, kind in texts:
        ev = parse(ts, text)
        if kind == 'handback':
            seen = {(e[3], e[2]) for e in ev}
            pending = [e for e in pending if (e[3], e[2]) not in seen]
            out += pending + ev
            pending = []
        else:
            pending += ev
    return [e[:3] for e in out + pending]


def classify(meta, prompt, texts):
    blob = '\n'.join(t for _, t, _k in texts)
    if VERDICT_RE.search(blob):
        return 'reviewer'
    if any(m.group(1).strip().strip('*').strip().upper().startswith(STATUS_VALUES) for m in STATUS_RE.finditer(blob)):
        return 'implementer'
    if any(m.group(1).strip().strip('*').strip().upper().startswith(NEXT_ACTION_VALUES) for m in NEXT_ACTION_RE.finditer(blob)):
        return 'debugger'
    for role, rx in PROMPT_MARKERS:
        if rx.search(prompt[:3000]):
            return role
    for role, rx in DESCRIPTION_MARKERS:
        if rx.search(meta.get('description', '')):
            return role
    return 'other'


class Resolver:
    """Maps spec tokens to one canonical spec name and commit hashes to commit subjects."""

    def __init__(self, known_specs, commits):
        self.known = sorted(known_specs)
        self.by_hash = {}
        for h, scope, subject in commits:
            self.by_hash[h[:7]] = (scope, subject)
            self.known.append(scope)
        self.known = sorted(set(self.known))
        self.cache = {}

    def canon(self, tok):
        if tok in self.cache:
            return self.cache[tok]
        c = [k for k in self.known if k == tok]
        if not c:
            c = [k for k in self.known if spec_alias(tok, k)]
        res = c[0] if len(c) == 1 else tok
        self.cache[tok] = res
        return res

    def commit_for(self, text):
        for m in HASH_RE.finditer(text):
            if m.group(1)[:7] in self.by_hash and re.search(r'\d', m.group(1)):
                return self.by_hash[m.group(1)[:7]]
        return None

    def nodes(self, text, default_spec):
        """Task nodes (spec, id) found in text; a missing spec token falls back to default_spec."""
        out = []
        for spec, tid in parse_ids(text):
            spec = self.canon(spec) if spec else default_spec
            if spec:
                out.append((spec, tid))
        return out


def find_specs(prompt):
    return SPEC_DIR_RE.findall(prompt[:6000])


def runs_spec(path, spec):
    """True when the session invoked impl, validate-impl (0.2) or run, verify (0.3) for this spec."""
    name = r'(?:spec:|kiro-)(?:impl|validate-impl|run|verify)'
    feat = re.escape(spec) + r'(?![\w-])'
    rx = re.compile(r'<command-name>/' + name + r'</command-name>(?:\\n|\s)*<command-args>' + feat
                    + r'|"skill":\s*"' + name + r'",\s*"args":\s*"' + feat)
    with open(path, errors='replace') as f:
        return any(rx.search(line) for line in f)


def build(project_dir, sessions, lo, hi, spec=None):
    files = []
    for p in sorted(glob.glob(os.path.join(project_dir, '*.jsonl'))):
        sid = os.path.basename(p)[:-6]
        if sessions and sid not in sessions:
            continue
        if spec and not runs_spec(p, spec):
            continue
        files.append((sid, p))
    if not files:
        sys.exit('no session logs found')
    main = {'usage': new_usage(), 'turns': [], 'tests': [], 'compacts': 0, 'bad': 0, 'texts': [], 'skills': []}
    commits, agent_calls, agents = [], [], []
    for sid, p in files:
        r = scan_file(p, lo, hi)
        for k in ('turns', 'tests', 'texts', 'skills'):
            main[k] += r[k]
        main['compacts'] += r['compacts']
        main['bad'] += r['bad']
        usage_add(main['usage'], {'input_tokens': r['usage']['input'], 'output_tokens': r['usage']['output'],
                                  'cache_read_input_tokens': r['usage']['cache_read'],
                                  'cache_creation_input_tokens': r['usage']['cache_write']})
        commits += [(ts, h, s, subj) for ts, h, s, subj in r['commits']]
        agent_calls += r['agent_calls']
        for mp in sorted(glob.glob(os.path.join(project_dir, sid, 'subagents', 'agent-*.meta.json'))):
            try:
                meta = json.load(open(mp))
            except ValueError:
                meta = {}
            jp = mp[:-len('.meta.json')] + '.jsonl'
            if not os.path.exists(jp):
                agents.append({'id': os.path.basename(jp)[6:-6], 'meta': meta, 'missing': True})
                continue
            a = scan_file(jp, lo, hi)
            if lo or hi:
                if not a['first_ts']:
                    continue
            a.update({'id': os.path.basename(jp)[6:-6], 'meta': meta, 'session': sid, 'missing': False})
            agents.append(a)
            commits += [(ts, h, s, subj) for ts, h, s, subj in a['commits']]
    return main, agents, commits, agent_calls


class UnionFind:
    def __init__(self):
        self.p = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


def analyze(project_dir, sessions, lo, hi, spec=None):
    main, agents, commits, agent_calls = build(project_dir, sessions, lo, hi, spec)
    known = set()
    for a in agents:
        if not a['missing']:
            a['role_prompt'] = a['prompt'] or ''
            known.update(find_specs(a['role_prompt']))
    res = Resolver(known, [(h, s, subj) for _, h, s, subj in commits])
    uf = UnionFind()

    def default_spec(a):
        desc = a['meta'].get('description', '')
        for spec, _ in parse_ids(desc):
            if spec:
                return res.canon(spec)
        for s in find_specs(a['role_prompt']):
            if s in res.known:
                return s
        c = res.commit_for(desc)
        return c[0] if c else None

    # ---- per-agent facts -------------------------------------------------
    present = [a for a in agents if not a['missing']]
    for a in present:
        meta = a['meta']
        a['role'] = classify(meta, a['role_prompt'], a['texts'])
        a['has_report'] = a['role'] != 'other' and any(
            rx.search('\n'.join(t for _, t, _k in a['texts'])) for rx in (VERDICT_RE, STATUS_RE, NEXT_ACTION_RE))
        a['spec'] = default_spec(a)
        desc = meta.get('description', '')
        nodes = res.nodes(desc, a['spec'])
        if not nodes:
            c = res.commit_for(desc)
            if c:
                nodes = res.nodes(c[1], res.canon(c[0]))
        a['events'] = []
        if a['role'] == 'reviewer':
            for ts, v, tl in verdict_events(a['texts']):
                en = res.nodes(tl, a['spec']) or nodes
                a['events'].append({'ts': ts, 'verdict': v, 'nodes': en})
        if not nodes:
            tl_nodes = []
            for _, t, _k in a['texts']:
                for m in TASK_LINE_RE.finditer(t):
                    tl_nodes += res.nodes(m.group(1), a['spec'])
            nodes = tl_nodes[:1] and tl_nodes
        if not nodes and a['events']:
            nodes = a['events'][0]['nodes']
        a['nodes'] = nodes
        for group in [nodes] + [e['nodes'] for e in a['events']]:
            for n in group[1:]:
                uf.union(group[0], n)
    main_events = []
    for ts, v, tl in verdict_events(main['texts']):
        main_events.append({'ts': ts, 'verdict': v, 'nodes': res.nodes(tl, None)})
        for n in main_events[-1]['nodes'][1:]:
            uf.union(main_events[-1]['nodes'][0], n)

    # ---- units (union-find components of task ids) ------------------------
    units = {}

    def unit_of(nodes):
        if not nodes:
            return None
        k = uf.find(nodes[0])
        return units.setdefault(k, {'key': k, 'nodes': set(), 'agents': [], 'events': [], 'commit_ts': None,
                                    'tests': collections.Counter(), 'usage': new_usage(),
                                    'main_tests': collections.Counter(), 'main_usage': new_usage()})

    for a in present:
        u = unit_of(a['nodes'])
        a['unit'] = u
        if u:
            u['agents'].append(a)
            u['nodes'].update(a['nodes'])
            for e in a['events']:
                u['nodes'].update(e['nodes'])
    for e in main_events:
        e['source'] = 'main'
    for a in present:
        for e in a['events']:
            e['source'] = 'agent'
            e['agent'] = a
    for e in [e for a in present for e in a['events']] + main_events:
        u = unit_of(e['nodes'])
        e['unit'] = u
        if u:
            u['events'].append(e)
            u['nodes'].update(e['nodes'])
    for ts, h, scope, subj in commits:
        cn = res.nodes(subj, res.canon(scope))
        u = unit_of(cn) if cn and cn[0] in uf.p else None
        if u and (not u['commit_ts'] or ts > u['commit_ts']):
            u['commit_ts'] = ts
    ulist = [u for u in units.values() if u['agents'] or u['events']]
    for u in ulist:
        u['events'].sort(key=lambda e: e['ts'] or '')
        last = u['events'][-1]['verdict'] if u['events'] else None
        u['completed'] = last == 'APPROVED' or (not u['events'] and bool(u['commit_ts']))
        starts = [a['first_ts'] for a in u['agents'] if a['first_ts']]
        u['start'] = min(starts) if starts else None
        ends = [a['last_ts'] for a in u['agents'] if a['last_ts']] + [e['ts'] for e in u['events'] if e['ts']]
        if u['completed'] and u['events']:
            u['end'] = u['events'][-1]['ts']
        else:
            u['end'] = max(ends) if ends else None
        for a in u['agents']:
            for k in u['usage']:
                u['usage'][k] += a['usage'][k]
            for _, kind in a['tests']:
                u['tests'][kind] += 1

    # ---- review kinds -----------------------------------------------------
    kinds = collections.defaultdict(lambda: collections.Counter())
    for u in ulist:
        for i, e in enumerate(u['events']):
            k = 'inline' if e['source'] == 'main' else 'independent' if i == 0 else 're-review'
            e['kind'] = k
    for e in [e for a in present for e in a['events']] + main_events:
        k = e.get('kind') or ('inline' if e['source'] == 'main' else 'unattributed')
        kinds[k]['total'] += 1
        kinds[k][e['verdict']] += 1

    # ---- main-session events: attribute only when exactly one task window is open ---
    def open_units(ts):
        return [u for u in ulist if u['start'] and u['end'] and u['start'] <= ts <= u['end']]

    unattr_main = {'tests': collections.Counter(), 'usage': new_usage(), 'turns': 0}
    main_attr = {'tests': 0, 'turns': 0}
    for ts, kind in main['tests']:
        o = open_units(ts)
        if len(o) == 1:
            o[0]['main_tests'][kind] += 1
            main_attr['tests'] += 1
        else:
            unattr_main['tests'][kind] += 1
    for ts, u_ in main['turns']:
        o = open_units(ts)
        if len(o) == 1:
            for k in u_:
                o[0]['main_usage'][k] += u_[k]
            main_attr['turns'] += 1
        else:
            for k in u_:
                unattr_main['usage'][k] += u_[k]
            unattr_main['turns'] += 1

    # ---- final validation ---------------------------------------------------
    validations = []
    for a in present:
        if FINAL_VALIDATION_RE.search(a['meta'].get('description', '') + a['role_prompt'][:3000]):
            decisions = [m.group(1).strip().strip('*').strip() for _, t, _k in a['texts'] for m in DECISION_RE.finditer(t)]
            validations.append({'agent': a['id'], 'decisions': decisions})
    skill_calls = [s for _, s in main['skills'] if FINAL_VALIDATION_RE.search(s)]

    return {'main': main, 'agents': agents, 'present': present, 'units': ulist, 'kinds': kinds,
            'unattr_main': unattr_main, 'main_attr': main_attr, 'validations': validations,
            'skill_calls': skill_calls, 'agent_calls': agent_calls, 'commits': commits, 'res': res}


def summarize(R):
    present, units, main = R['present'], R['units'], R['main']
    S = {}
    roles = collections.Counter(a['role'] for a in present)
    S['subagents'] = {'total': len(R['agents']), **{r: roles.get(r, 0) for r in ('implementer', 'reviewer', 'debugger', 'other')}}
    S['compactions'] = main['compacts']
    S['skill_version'] = '알 수 없음'
    completed = [u for u in units if u['completed']]
    reviewed = [u for u in units if u['events']]
    S['tasks'] = {'groups': len(units), 'completed': len(completed), 'with_review': len(reviewed),
                  'task_ids_in_groups': len({n for u in units for n in u['nodes']}),
                  'completed_task_ids': len({n for u in completed for n in u['nodes']})}
    all_events = [e for a in present for e in a['events']] + [e for u in units for e in u['events'] if e['source'] == 'main']
    rej = sum(1 for e in all_events if e['verdict'] == 'REJECTED')
    S['verdicts'] = {'total': len(all_events), 'rejected': rej, 'approved': sum(1 for e in all_events if e['verdict'] == 'APPROVED'),
                     'unknown': sum(1 for e in all_events if e['verdict'] == 'UNKNOWN'),
                     'reject_rate': rej / len(all_events) if all_events else None}
    S['verdicts_by_kind'] = {k: dict(v) for k, v in R['kinds'].items()}
    rounds = [len(u['events']) for u in reviewed]
    S['rounds'] = {'tasks': len(rounds), 'mean': sum(rounds) / len(rounds) if rounds else None,
                   'two_or_more': sum(1 for x in rounds if x >= 2), 'max': max(rounds) if rounds else 0,
                   'distribution': dict(sorted(collections.Counter(rounds).items()))}
    runs = collections.Counter(k for a in present for _, k in a['tests'])
    mruns = collections.Counter(k for _, k in main['tests'])
    S['tests'] = {'subagents': dict(runs), 'main': dict(mruns),
                  'total': {k: runs.get(k, 0) + mruns.get(k, 0) for k in ('full', 'scoped')}}
    sub = new_usage()
    by_role = collections.defaultdict(new_usage)
    for a in present:
        for k in sub:
            sub[k] += a['usage'][k]
            by_role[a['role']][k] += a['usage'][k]
    tot = {k: sub[k] + main['usage'][k] for k in sub}
    n = len(completed)
    S['tokens'] = {'main': main['usage'], 'subagents': sub, 'subagents_by_role': dict(by_role), 'total': tot,
                   'per_completed_task': {k: tot[k] / n for k in tot} if n else None,
                   'main_per_completed_task': {k: main['usage'][k] / n for k in sub} if n else None,
                   'subagents_per_completed_task': {k: sub[k] / n for k in sub} if n else None}
    S['per_completed_task'] = ({
        'subagents': len(present) / n, 'reviews': len(all_events) / n,
        'tests_full': S['tests']['total']['full'] / n, 'tests_scoped': S['tests']['total']['scoped'] / n} if n else None)
    # final validation
    S['final_validation'] = {'runs': len(R['validations']), 'skill_calls_in_main': len(R['skill_calls']),
                             'decisions': [d for v in R['validations'] for d in v['decisions']],
                             'runs_without_decision_field': sum(1 for v in R['validations'] if not v['decisions']),
                             'no_go': sum(1 for v in R['validations'] for d in v['decisions'] if d.upper().startswith('NO-GO')),
                             'full_test_runs': S['tests']['total']['full']}
    # unattributable
    un_agents = [a for a in present if not a['unit']]
    un_ev = [e for a in present for e in a['events'] if not e['unit']]
    un_use = new_usage()
    un_tests = collections.Counter()
    for a in un_agents:
        for k in un_use:
            un_use[k] += a['usage'][k]
        for _, kind in a['tests']:
            un_tests[kind] += 1
    S['unattributable'] = {
        'subagents': {'total': len(un_agents), **dict(collections.Counter(a['role'] for a in un_agents))},
        'verdicts': len(un_ev), 'subagent_tokens': un_use, 'subagent_tests': dict(un_tests),
        'main_events': {'tests': dict(R['unattr_main']['tests']), 'turns': R['unattr_main']['turns'],
                        'tokens': R['unattr_main']['usage']},
        'main_attributed': R['main_attr']}
    called = {t for t, _ in R['agent_calls']}
    metas = {a['meta'].get('toolUseId') for a in R['agents']}
    S['record_gaps'] = {
        'subagent_meta_without_log': sum(1 for a in R['agents'] if a['missing']),
        'subagents_not_finished': sum(1 for a in present if a['meta'].get('finished') is False),
        'bad_json_lines': main['bad'] + sum(a['bad'] for a in present),
        'agent_calls_without_log': len([t for t in called if t and t not in metas]),
        'logs_without_agent_call': len([m for m in metas if m and m not in called]),
        'role_without_report_block': {r: sum(1 for a in present if a['role'] == r and not a['has_report'])
                                      for r in ('implementer', 'reviewer', 'debugger')},
        'reviewers_without_verdict': sum(1 for a in present if a['role'] == 'reviewer' and not a['events']),
        'reviewer_logs_without_task_line_or_id': len(un_ev),
    }
    return S


def fmt_ids(u, limit=5):
    by = collections.defaultdict(list)
    for s, i in sorted(u['nodes'], key=lambda n: (n[0], [int(x) for x in n[1].split('.')])):
        by[s].append(i)
    parts = []
    for s, ids in by.items():
        parts.append(f"{s}:{','.join(ids[:limit])}{'+' + str(len(ids) - limit) if len(ids) > limit else ''}")
    return ' '.join(parts)


def task_rows(R):
    rows = []
    for u in sorted(R['units'], key=lambda u: u['start'] or ''):
        use = {k: u['usage'][k] + u['main_usage'][k] for k in u['usage']}
        rows.append({'task': fmt_ids(u), 'completed': u['completed'],
                     'reviews': len(u['events']), 'rejected': sum(1 for e in u['events'] if e['verdict'] == 'REJECTED'),
                     'subagents': len(u['agents']),
                     'tests_full': u['tests']['full'] + u['main_tests']['full'],
                     'tests_scoped': u['tests']['scoped'] + u['main_tests']['scoped'],
                     'tokens_subagents': dict(u['usage']), 'tokens_main_attributed': dict(u['main_usage']),
                     'start': u['start'], 'end': u['end']})
    return rows


def pct(x):
    return '-' if x is None else f'{x * 100:.1f}%'


def num(x):
    return '-' if x is None else f'{x:,.2f}' if isinstance(x, float) else f'{x:,}'


def render(S, rows, R, project_dir, sessions, lo, hi):
    o = []
    p = o.append
    p(f'기록 폴더: {project_dir}')
    p(f'세션: {", ".join(sessions) if sessions else "(폴더의 전체)"}  기간: {lo or "-"} ~ {hi or "-"}')
    p(f'스킬/플러그인 버전: {S["skill_version"]}')
    p('')
    sa = S['subagents']
    p('== 전체 ==')
    p(f'서브에이전트 {sa["total"]}: 구현 {sa["implementer"]} · 검토 {sa["reviewer"]} · 디버그 {sa["debugger"]} · 기타 {sa["other"]}')
    p(f'압축 {S["compactions"]}회')
    t = S['tasks']
    p(f'태스크 묶음 {t["groups"]} (번호 {t["task_ids_in_groups"]}개) · 완료 {t["completed"]} (번호 {t["completed_task_ids"]}개) · 검토를 받은 묶음 {t["with_review"]}')
    v = S['verdicts']
    p(f'검토 판정 {v["total"]}: 승인 {v["approved"]} · 반려 {v["rejected"]} · 판별 불가 {v["unknown"]} → 반려율 {pct(v["reject_rate"])}')
    for k in ('independent', 're-review', 'inline', 'unattributed'):
        d = S['verdicts_by_kind'].get(k, {})
        name = {'independent': '독립 검토', 're-review': '재검토', 'inline': 'inline(메인)', 'unattributed': '귀속 불가'}[k]
        tot = d.get('total', 0)
        p(f'  {name}: {tot}건, 반려 {d.get("REJECTED", 0)} ({pct(d.get("REJECTED", 0) / tot if tot else None)})')
    r = S['rounds']
    p(f'검토 왕복(검토를 받은 묶음당): 평균 {num(r["mean"])} · 2회 이상 {r["two_or_more"]}개 · 최대 {r["max"]} · 분포 {r["distribution"]}')
    ts = S['tests']
    p(f'테스트 실행: 전체 {ts["total"]["full"]} · 범위 {ts["total"]["scoped"]} (서브에이전트 {ts["subagents"]}, 메인 {ts["main"]})')
    tk = S['tokens']
    p('토큰 (input / output / cache 읽기 / cache 쓰기):')
    for name, u in (('메인', tk['main']), ('서브에이전트', tk['subagents']), ('합계', tk['total'])):
        p(f'  {name}: {u["input"]:,} / {u["output"]:,} / {u["cache_read"]:,} / {u["cache_write"]:,}')
    for role, u in tk['subagents_by_role'].items():
        p(f'    서브 {role}: {u["input"]:,} / {u["output"]:,} / {u["cache_read"]:,} / {u["cache_write"]:,}')
    p('')
    p('== 완료 태스크 묶음당 ==')
    if S['per_completed_task']:
        pc = S['per_completed_task']
        p(f'서브에이전트 {num(pc["subagents"])} · 검토 판정 {num(pc["reviews"])} · 테스트 전체 {num(pc["tests_full"])} / 범위 {num(pc["tests_scoped"])}')
        for name, key in (('합계', 'per_completed_task'), ('메인', 'main_per_completed_task'), ('서브에이전트', 'subagents_per_completed_task')):
            u = tk[key]
            p(f'  토큰 {name}: {u["input"]:,.0f} / {u["output"]:,.0f} / {u["cache_read"]:,.0f} / {u["cache_write"]:,.0f}')
    p('')
    fv = S['final_validation']
    p('== 최종 검증(validate-impl)과 전체 테스트 ==')
    p(f'validate-impl 에이전트 {fv["runs"]}개(그중 DECISION 필드 없음 {fv["runs_without_decision_field"]}) · 메인의 Skill 호출 {fv["skill_calls_in_main"]} · '
      f'판정 {fv["decisions"]} · NO-GO {fv["no_go"]} · 전체 테스트 실행 {fv["full_test_runs"]}회')
    p('  (결함 건수를 세는 구조화된 필드가 없다: DECISION 이 NO-GO 인 횟수만 센다)')
    p('')
    ua = S['unattributable']
    p('== 귀속 불가 ==')
    p(f'서브에이전트 {ua["subagents"]} · 판정 {ua["verdicts"]}건 · 서브 토큰 {ua["subagent_tokens"]} · 서브 테스트 {ua["subagent_tests"]}')
    me = ua['main_events']
    p(f'메인 이벤트(열린 태스크 창이 하나가 아닐 때): 테스트 {me["tests"]} · 턴 {me["turns"]} · 토큰 {me["tokens"]} (귀속한 것: {ua["main_attributed"]})')
    p('')
    p('== 기록 누락 ==')
    for k, val in S['record_gaps'].items():
        p(f'  {k}: {val}')
    p('')
    p('== 태스크별 (검토 왕복 · 서브에이전트 · 테스트 전체/범위 · 토큰: 서브에이전트 + 귀속한 메인 의 input+output+cache쓰기 / cache읽기) ==')
    p(f'{"태스크":<44} {"완료":<3} {"검토":>4} {"반려":>4} {"서브":>4} {"전체":>4} {"범위":>4} {"토큰(I+O+CW)":>14} {"cache읽기":>12}')
    for x in rows:
        a, m = x['tokens_subagents'], x['tokens_main_attributed']
        io = a['input'] + a['output'] + a['cache_write'] + m['input'] + m['output'] + m['cache_write']
        cr = a['cache_read'] + m['cache_read']
        p(f'{x["task"][:44]:<44} {"O" if x["completed"] else "-":<3} {x["reviews"]:>4} {x["rejected"]:>4} {x["subagents"]:>4} '
          f'{x["tests_full"]:>4} {x["tests_scoped"]:>4} {io:>14,} {cr:>12,}')
    return '\n'.join(o)


def main_cli():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('project_dir', help='~/.claude/projects/<project>/')
    ap.add_argument('--session', action='append', default=[], help='session id (repeatable); default: all in the folder')
    ap.add_argument('--from', dest='lo', help='first date, YYYY-MM-DD (UTC, by record timestamp)')
    ap.add_argument('--to', dest='hi', help='last date, YYYY-MM-DD')
    ap.add_argument('--json', action='store_true', help='print JSON instead of tables')
    ap.add_argument('--full-test-script', help='file name of a project script that always runs the whole suite')
    ap.add_argument('--spec', help='feature name: only sessions that ran impl, validate-impl, run or verify for this spec')
    ap.add_argument('--plugin-version', help='version of the skills or plugin used in these sessions, printed with the numbers')
    a = ap.parse_args()
    if a.full_test_script:
        global TEST_RUNNER_RE, FULL_SCRIPT_RE
        name = re.escape(a.full_test_script)
        FULL_SCRIPT_RE = re.compile(name + '$')
        TEST_RUNNER_RE = re.compile(_RUNNER_SRC.replace('@EXTRA@', r'|[\w./-]*' + name))
    project_dir = os.path.expanduser(a.project_dir)
    R = analyze(project_dir, set(a.session), a.lo, a.hi, a.spec)
    S = summarize(R)
    if a.plugin_version:
        S['skill_version'] = a.plugin_version
    rows = task_rows(R)
    if a.json:
        json.dump({'summary': S, 'tasks': rows}, sys.stdout, ensure_ascii=False, indent=2, default=str)
        print()
    else:
        print(render(S, rows, R, project_dir, a.session, a.lo, a.hi))


if __name__ == '__main__':
    main_cli()
