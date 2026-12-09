#!/usr/bin/env python3
"""Completion gate: decides GO / HOLD for a feature from recorded evidence.

Run from the project root (the directory that holds specs/):
    python3 gate.py <command> <feature> [args]

Commands: approve, start, changes, record, finding, check, status.
Exit codes: 0 GO / ok, 1 HOLD, 2 error.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time


class GateError(Exception):
    pass


ID_RE = re.compile(r"^- (?:\*\*)?(R\d+(?:\.\d+)?)(?:\*\*)?:")


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- paths / io

def feature_dir(feature):
    if not feature or "/" in feature or feature.startswith("."):
        raise GateError("invalid feature name: %r" % feature)
    d = os.path.join("specs", feature)
    if not os.path.isdir(d):
        raise GateError("no such feature directory: %s" % d)
    return d


def gate_path(feature, name):
    return os.path.join(feature_dir(feature), "_gate", name)


def read_json(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path) as f:
            return json.load(f)
    except ValueError as e:
        raise GateError("%s: invalid JSON (%s)" % (path, e))


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=2)
        f.write("\n")


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path) as f:
        for n, line in enumerate(f, 1):
            if line.strip():
                try:
                    out.append(json.loads(line))
                except ValueError:
                    raise GateError("%s:%d: invalid JSON" % (path, n))
    return out


def append_jsonl(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        f.write(json.dumps(obj) + "\n")


# ---------------------------------------------------------------- code state

def git(args, env=None):
    p = subprocess.run(["git"] + args, capture_output=True, text=True, env=env)
    if p.returncode != 0:
        raise GateError("git %s failed: %s" % (" ".join(args), p.stderr.strip()))
    return p.stdout.strip()


def code_state(feature):
    """Tree hash of the whole working tree, minus specs/<feature>/_gate.

    Built in a temporary index that starts as a copy of the real index (so
    staged and force-added files count, and a repo with no commit works).
    The real index is never touched.
    """
    feature_dir(feature)
    real = os.path.abspath(git(["rev-parse", "--git-path", "index"]))
    with tempfile.TemporaryDirectory() as tmp:
        idx = os.path.join(tmp, "index")
        if os.path.exists(real):
            shutil.copy2(real, idx)  # keep mtime: git's racy-index check needs it
        env = dict(os.environ, GIT_INDEX_FILE=idx)
        # assume-unchanged / skip-worktree entries would hide real edits
        # (one flag per call: git ignores the second flag with --stdin)
        entries = git(["ls-files", "-v", "-z"], env).split("\0")
        for flag, match in (("--no-assume-unchanged", str.islower),
                            ("--no-skip-worktree", lambda t: t in ("S", "s"))):
            paths = [e[2:] for e in entries if e and match(e[:1])]
            if not paths:
                continue
            p = subprocess.run(["git", "update-index", flag, "-z", "--stdin"],
                               input="\0".join(paths) + "\0",
                               capture_output=True, text=True, env=env)
            if p.returncode != 0:
                raise GateError("git update-index failed: %s" % p.stderr.strip())
        git(["add", "-A", "--", ":/"], env)
        git(["rm", "-r", "-q", "--cached", "--ignore-unmatch", "--",
             "specs/%s/_gate" % feature], env)
        return git(["write-tree"], env)


# ------------------------------------------------------- spec / contract

def spec_ids(spec_text):
    return [m.group(1) for line in spec_text.splitlines()
            for m in [ID_RE.match(line)] if m]


def read_inputs(feature):
    d = feature_dir(feature)
    try:
        with open(os.path.join(d, "spec.md"), "rb") as f:
            spec_b = f.read()
        with open(os.path.join(d, "contract.json"), "rb") as f:
            contract_b = f.read()
    except OSError as e:
        raise GateError("cannot read %s" % e.filename)
    h = hashlib.sha256()
    for b in (spec_b, contract_b):
        h.update(len(b).to_bytes(8, "big"))
        h.update(b)
    return spec_b, contract_b, h.hexdigest()


def load(feature):
    """Return (ids, contract, hash). Raises GateError on any invalid input."""
    spec_b, contract_b, h = read_inputs(feature)
    ids = spec_ids(spec_b.decode("utf-8", "replace"))
    if not ids:
        raise GateError("spec.md defines no requirement IDs")
    dups = sorted({i for i in ids if ids.count(i) > 1})
    if dups:
        raise GateError("spec.md: duplicate requirement ID(s): %s" % ", ".join(dups))
    try:
        contract = json.loads(contract_b)
    except ValueError as e:
        raise GateError("contract.json: invalid JSON (%s)" % e)
    validate_contract(contract, ids)
    return ids, contract, h


def validate_contract(c, ids):
    def bad(msg):
        raise GateError("contract.json: " + msg)

    if not isinstance(c, dict) or c.get("version") != 1:
        bad("must be an object with version 1")
    checks, reqs = c.get("checks"), c.get("requirements")
    if not isinstance(checks, dict) or not isinstance(reqs, dict):
        bad('"checks" and "requirements" must be objects')
    for name, chk in checks.items():
        cmd = chk.get("command") if isinstance(chk, dict) else None
        if (not isinstance(cmd, list) or not cmd
                or not all(isinstance(a, str) for a in cmd)):
            bad("check %r needs a non-empty string list \"command\"" % name)
    for rid, entries in reqs.items():
        if rid not in ids:
            bad("requirement %s is not defined in spec.md" % rid)
        if not isinstance(entries, list) or not entries:
            bad("requirement %s has no evidence" % rid)
        if sum(1 for e in entries if isinstance(e, dict) and "manual" in e) > 1:
            bad("requirement %s has more than one manual entry; "
                "split the requirement" % rid)
        for e in entries:
            if isinstance(e, dict) and list(e) == ["check"]:
                if e["check"] not in checks:
                    bad("requirement %s uses unknown check %r" % (rid, e["check"]))
            elif (isinstance(e, dict) and list(e) == ["manual"]
                  and isinstance(e["manual"], str) and e["manual"]):
                pass
            else:
                bad("requirement %s: entries must be {\"check\": name} "
                    "or {\"manual\": text}" % rid)


def approval_status(feature, current):
    """Return None if approved and fresh, else the reason string."""
    a = read_json(gate_path(feature, "approval.json"))
    if a is None:
        return "not approved"
    if a.get("hash") != current:
        return "approved spec changed; re-approval needed"
    return None


# ------------------------------------------------------------------ checks

def run_check(name, argv, timeout):
    t0 = time.monotonic()
    code, out = None, ""
    try:
        p = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           timeout=timeout)
        code, out = p.returncode, p.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode("utf-8", "replace") + "\n[timed out]"
    except OSError as e:
        out = "could not run: %s" % e
    return {"name": name, "argv": argv, "exit_code": code,
            "duration_ms": int((time.monotonic() - t0) * 1000),
            "output_tail": out[-2000:]}


def latest(records, pred):
    found = [r for r in records if pred(r)]
    return found[-1] if found else None


# --------------------------------------------------------------- evaluation

def evaluate(feature, run, timeout=None):
    """Return (lines, reasons). If run, execute checks and log the run."""
    ids, contract, h = load(feature)
    reasons, lines = [], []

    r = approval_status(feature, h)
    if r:
        reasons.append(r)
        lines.append("approval HOLD " + r)

    reqs = contract["requirements"]
    needed = []
    for rid in ids:
        for e in reqs.get(rid, []):
            if "check" in e and e["check"] not in needed:
                needed.append(e["check"])

    runs_path = gate_path(feature, "runs.jsonl")
    results = None
    ran = run and r is None  # an unapproved spec never gets its checks run
    if ran:
        state_before = code_state(feature)
        results = {n: run_check(n, contract["checks"][n]["command"], timeout)
                   for n in needed}
        state_after = code_state(feature)
    else:
        state_after = code_state(feature)
        state_before = state_after
        prev = read_jsonl(runs_path)[-1:]  # only the single latest run counts
        if (not run and prev and prev[0].get("approved")
                and prev[0].get("approval") == h
                and prev[0].get("state_after") == state_after):
            state_before = prev[0]["state_before"]
            results = {c["name"]: c for c in prev[0]["checks"]}
    if state_before != state_after:
        reasons.append("code changed during checks")
        lines.append("state HOLD code changed during checks")

    verdicts = read_jsonl(gate_path(feature, "verdicts.jsonl"))

    def judge(v):
        """None if the verdict passes and is fresh, else the reason."""
        if v is None:
            return "missing"
        if v["verdict"] != "pass":
            return "rejected"
        if v.get("approval") != h or v.get("state") != state_after:
            return "stale"
        return None

    for rid in ids:
        why = []
        if rid not in reqs:
            why.append("no evidence in contract")
        for e in reqs.get(rid, []):
            if "check" in e:
                c = (results or {}).get(e["check"])
                if c is None:
                    why.append("check %s not run" % e["check"])
                elif c["exit_code"] != 0:
                    why.append("check %s failed (%s)" % (
                        e["check"], "exit %s" % c["exit_code"]
                        if c["exit_code"] is not None else c["output_tail"].strip()))
            else:
                v = latest(verdicts, lambda x: x.get("kind") == "manual"
                           and rid in x.get("reqs", []))
                j = judge(v)
                if j:
                    why.append("manual confirmation %s: %s" % (j, e["manual"]))
        if why:
            lines.append("%s HOLD %s" % (rid, "; ".join(why)))
            reasons.append("%s: %s" % (rid, "; ".join(why)))
        else:
            lines.append("%s OK" % rid)

    v = latest(verdicts, lambda x: x.get("kind") == "review")
    j = judge(v)
    last_open = max([ev.get("seq", 0) for ev in
                     read_jsonl(gate_path(feature, "findings.jsonl"))
                     if ev.get("op") == "open"] or [0])
    if j is None and v.get("seq", 0) < last_open:
        j = "predates a finding; review again"
    if j:
        lines.append("review HOLD %s" % j)
        reasons.append("review %s" % j)
    else:
        lines.append("review OK")

    open_ids = open_findings(feature)
    if open_ids:
        lines.append("findings HOLD open: %s" % ", ".join(open_ids))
        reasons.append("open findings: %s" % ", ".join(open_ids))
    else:
        lines.append("findings OK none open")

    # a run is reusable by `status` only if nothing moved under it
    reusable = state_before == state_after
    if read_inputs(feature)[2] != h:
        reusable = False
        reasons.append("spec or contract changed while deciding")
        lines.append("approval HOLD spec or contract changed while deciding")
    if code_state(feature) != state_after:
        reusable = False
        reasons.append("code changed while deciding")
        lines.append("state HOLD code changed while deciding")

    if ran:
        append_jsonl(runs_path, {
            "at": now(), "approval": h, "approved": reusable,
            "state_before": state_before,
            "state_after": state_after, "checks": list(results.values()),
            "result": "HOLD" if reasons else "GO"})
    return lines, reasons


def next_seq(feature):
    return 1 + max([x.get("seq", 0) for n in ("verdicts.jsonl", "findings.jsonl")
                    for x in read_jsonl(gate_path(feature, n))] or [0])


def open_findings(feature):
    state = {}
    for ev in read_jsonl(gate_path(feature, "findings.jsonl")):
        if ev.get("op") == "open":
            state[ev["id"]] = True
        elif ev.get("op") == "close":
            state[ev["id"]] = False
    return [i for i, o in state.items() if o]


# ---------------------------------------------------------------- commands

def cmd_gate(a, run):
    lines, reasons = evaluate(a.feature, run, getattr(a, "timeout", None))
    for line in lines:
        print(line)
    if reasons:
        print("HOLD: %d reason(s)" % len(reasons))
        return 1
    print("GO")
    return 0


def cmd_approve(a):
    ids, contract, h = load(a.feature)
    missing = [i for i in ids if i not in contract["requirements"]]
    if missing:
        raise GateError("no evidence in contract for: %s" % ", ".join(missing))
    write_json(gate_path(a.feature, "approval.json"), {"hash": h, "approved_at": now()})
    print("approved %s" % h)
    return 0


def cmd_start(a):
    # the first start is the base of the review diff; don't move it silently
    if read_json(gate_path(a.feature, "start.json")) and not a.again:
        raise GateError("already started; the recorded start state stays "
                        "(use --again only to restart the work from scratch)")
    s = code_state(a.feature)
    write_json(gate_path(a.feature, "start.json"), {"state": s, "at": now()})
    print(s)
    return 0


def cmd_changes(a):
    st = read_json(gate_path(a.feature, "start.json"))
    if st is None:
        raise GateError("no start.json; run `start` first")
    print(git(["diff", "--name-only", st["state"], code_state(a.feature)]))
    return 0


def cmd_state(a):
    # what a reviewer examined: code state and the spec+contract hash
    print("%s:%s" % (code_state(a.feature), read_inputs(a.feature)[2]))
    return 0


def cmd_record(a):
    ids, contract, h = load(a.feature)
    r = approval_status(a.feature, h)
    if r:
        raise GateError("cannot record: " + r)
    if a.kind == "review":
        if a.reqs:
            raise GateError("review takes no --reqs")
        reqs = ["*"]
    else:
        reqs = [x for x in (a.reqs or "").split(",") if x]
        if not reqs:
            raise GateError("manual needs --reqs")
        unknown = [x for x in reqs if x not in ids]
        if unknown:
            raise GateError("unknown requirement(s): %s" % ", ".join(unknown))
    examined, _, examined_spec = a.state.partition(":")
    if examined != code_state(a.feature) or examined_spec != h:
        raise GateError("code or spec changed since the state you examined; "
                        "re-examine and use `state` again")
    append_jsonl(gate_path(a.feature, "verdicts.jsonl"), {
        "seq": next_seq(a.feature), "kind": a.kind, "reqs": reqs,
        "verdict": a.verdict, "approval": h, "state": examined,
        "at": now(), "note": a.note or ""})
    return 0


def cmd_finding(a):
    path = gate_path(a.feature, "findings.jsonl")
    if a.action == "open":
        if not a.text:
            raise GateError("finding open needs <id> <text>")
        if a.id in open_findings(a.feature):
            raise GateError("finding %s is already open" % a.id)
        append_jsonl(path, {"seq": next_seq(a.feature), "op": "open", "id": a.id, "text": " ".join(a.text), "at": now()})
    else:
        if not a.by:
            raise GateError("finding close needs --by fixed|user-excluded")
        if a.id not in open_findings(a.feature):
            raise GateError("finding %s is not open" % a.id)
        append_jsonl(path, {"seq": next_seq(a.feature), "op": "close", "id": a.id, "by": a.by, "at": now()})
    return 0


def parser():
    p = argparse.ArgumentParser(prog="gate.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("approve", "start", "changes", "check", "status", "state", "record", "finding"):
        s = sub.add_parser(name)
        s.add_argument("feature")
        if name == "check":
            s.add_argument("--timeout", type=float, default=None)
        if name == "start":
            s.add_argument("--again", action="store_true")
        if name == "record":
            s.add_argument("--kind", required=True, choices=["review", "manual"])
            s.add_argument("--verdict", required=True, choices=["pass", "fail"])
            s.add_argument("--state", required=True)
            s.add_argument("--reqs")
            s.add_argument("--note")
        if name == "finding":
            s.add_argument("action", choices=["open", "close"])
            s.add_argument("id")
            s.add_argument("text", nargs="*")
            s.add_argument("--by", choices=["fixed", "user-excluded"])
    return p


def main(argv):
    a = parser().parse_args(argv)
    try:
        if a.cmd == "check":
            return cmd_gate(a, True)
        if a.cmd == "status":
            return cmd_gate(a, False)
        return {"approve": cmd_approve, "start": cmd_start, "changes": cmd_changes, "state": cmd_state,
                "record": cmd_record, "finding": cmd_finding}[a.cmd](a)
    except GateError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
