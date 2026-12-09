import json
import os
import subprocess
import sys
import tempfile
import unittest

GATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "gate.py")
PY = sys.executable
OK = [PY, "-c", "pass"]
FAIL = [PY, "-c", "import sys; sys.exit(3)"]
SPEC = "# Spec\n\n- R1: first\n- **R2**: second\n"


def contract(**over):
    c = {"version": 1,
         "checks": {"ok": {"command": OK}},
         "requirements": {"R1": [{"check": "ok"}], "R2": [{"check": "ok"}]}}
    c.update(over)
    return c


class GateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self.git("init", "-q")
        self.write("src.txt", "one\n")
        self.write("specs/f/spec.md", SPEC)
        self.write_contract(contract())
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")

    # helpers
    def git(self, *args):
        return subprocess.run(
            ["git", "-c", "commit.gpgsign=false", "-c", "user.name=t",
             "-c", "user.email=t@t"] + list(args),
            cwd=self.root, check=True, capture_output=True, text=True).stdout

    def write(self, rel, text):
        p = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write(text)

    def write_contract(self, c):
        self.write("specs/f/contract.json", json.dumps(c))

    def gate(self, *args):
        return subprocess.run([PY, GATE] + list(args), cwd=self.root,
                              capture_output=True, text=True)

    def approve(self):
        self.assertEqual(self.gate("approve", "f").returncode, 0)

    def state(self):
        r = self.gate("state", "f")
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def review(self, verdict="pass"):
        r = self.gate("record", "f", "--kind", "review", "--verdict", verdict,
                      "--state", self.state())
        self.assertEqual(r.returncode, 0, r.stderr)

    def manual(self, reqs, verdict="pass"):
        r = self.gate("record", "f", "--kind", "manual", "--verdict", verdict,
                      "--reqs", reqs, "--state", self.state())
        self.assertEqual(r.returncode, 0, r.stderr)

    def ready(self):
        self.approve()
        self.review()

    def assert_hold(self, r, text=None):
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertRegex(r.stdout.strip().splitlines()[-1], r"^HOLD: \d+ reason")
        if text:
            self.assertIn(text, r.stdout)

    def assert_go(self, r):
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(r.stdout.strip().splitlines()[-1], "GO")

    # tests
    def test_happy_path_go(self):
        self.ready()
        self.assert_go(self.gate("check", "f"))
        self.assert_go(self.gate("status", "f"))

    def test_failing_check_hold(self):
        self.write_contract(contract(checks={"ok": {"command": FAIL}}))
        self.ready()
        self.assert_hold(self.gate("check", "f"), "failed (exit 3)")

    def test_check_never_run_hold(self):
        self.ready()
        self.assert_hold(self.gate("status", "f"), "not run")

    def test_spec_edited_after_approval(self):
        self.ready()
        self.write("specs/f/spec.md", SPEC + "\nnote\n")
        self.assert_hold(self.gate("check", "f"), "re-approval needed")

    def test_contract_edited_after_approval(self):
        self.ready()
        self.write_contract(contract(checks={"ok": {"command": OK}, "x": {"command": OK}}))
        self.assert_hold(self.gate("check", "f"), "re-approval needed")

    def test_spec_id_missing_from_contract(self):
        self.ready()  # approve refuses an unmapped ID, so drop R2's evidence after it
        self.write_contract(contract(requirements={"R1": [{"check": "ok"}]}))
        self.assert_hold(self.gate("check", "f"), "R2 HOLD no evidence")

    def test_contract_id_not_in_spec_is_error(self):
        self.write_contract(contract(requirements={
            "R1": [{"check": "ok"}], "R2": [{"check": "ok"}], "R9": [{"check": "ok"}]}))
        r = self.gate("check", "f")
        self.assertEqual(r.returncode, 2)
        self.assertIn("R9", r.stderr)

    def test_empty_evidence_and_unknown_check_are_errors(self):
        self.write_contract(contract(requirements={"R1": [], "R2": [{"check": "ok"}]}))
        self.assertEqual(self.gate("approve", "f").returncode, 2)
        self.write_contract(contract(requirements={"R1": [{"check": "nope"}],
                                                   "R2": [{"check": "ok"}]}))
        self.assertEqual(self.gate("approve", "f").returncode, 2)

    def test_review_stale_after_code_change(self):
        self.ready()
        self.write("src.txt", "two\n")
        self.assert_hold(self.gate("check", "f"), "review HOLD stale")

    def test_rejected_review_beats_older_pass(self):
        self.approve()
        self.review("pass")
        self.review("fail")
        self.assert_hold(self.gate("check", "f"), "review HOLD rejected")

    def manual_contract(self):
        self.write_contract(contract(requirements={
            "R1": [{"check": "ok"}, {"manual": "look at it"}], "R2": [{"check": "ok"}]}))

    def test_manual_confirmed_go(self):
        self.manual_contract()
        self.approve()
        self.review()
        self.manual("R1")
        self.assert_go(self.gate("check", "f"))

    def test_manual_missing(self):
        self.manual_contract()
        self.ready()
        self.assert_hold(self.gate("check", "f"), "manual confirmation missing")

    def test_manual_stale(self):
        self.manual_contract()
        self.approve()
        self.manual("R1")
        self.write("src.txt", "two\n")
        self.review()
        self.assert_hold(self.gate("check", "f"), "manual confirmation stale")

    def test_manual_for_wrong_id(self):
        self.manual_contract()
        self.ready()
        self.manual("R2")
        self.assert_hold(self.gate("check", "f"), "R1 HOLD")

    def test_manual_record_unknown_id_is_error(self):
        self.approve()
        r = self.gate("record", "f", "--kind", "manual", "--verdict", "pass",
                      "--reqs", "R9", "--state", self.state())
        self.assertEqual(r.returncode, 2)

    def test_record_refused_when_not_approved(self):
        r = self.gate("record", "f", "--kind", "review", "--verdict", "pass",
                      "--state", self.state())
        self.assertEqual(r.returncode, 2)

    def test_open_finding_hold_closed_go(self):
        self.ready()
        self.assertEqual(self.gate("finding", "f", "open", "F1", "something", "wrong").returncode, 0)
        self.assert_hold(self.gate("check", "f"), "open: F1")
        self.assertEqual(self.gate("finding", "f", "close", "F1", "--by", "fixed").returncode, 0)
        self.review()
        self.assert_go(self.gate("check", "f"))
        self.gate("finding", "f", "open", "F2", "other")
        self.assert_hold(self.gate("check", "f"), "open: F2")
        self.gate("finding", "f", "close", "F2", "--by", "user-excluded")
        self.review()
        self.assert_go(self.gate("check", "f"))

    def mutate_check(self, restore):
        code = ("p='src.txt'; s=open(p).read(); open(p,'w').write('x\\n')"
                + ("; open(p,'w').write(s)" if restore else ""))
        self.write_contract(contract(checks={"ok": {"command": [PY, "-c", code]}}))

    def test_check_that_restores_file_is_fine(self):
        self.mutate_check(True)
        self.ready()
        self.assert_go(self.gate("check", "f"))
        self.assertEqual(open(os.path.join(self.root, "src.txt")).read(), "one\n")

    def test_check_that_leaves_modification_holds(self):
        self.mutate_check(False)
        self.ready()
        self.assert_hold(self.gate("check", "f"), "code changed during checks")

    def test_gate_dir_does_not_change_code_state(self):
        self.ready()
        self.assert_go(self.gate("check", "f"))
        self.write("specs/f/_gate/extra.txt", "noise")
        self.assert_go(self.gate("check", "f"))
        with open(os.path.join(self.root, "specs/f/_gate/runs.jsonl")) as f:
            runs = [json.loads(line) for line in f]
        self.assertEqual(len(runs), 2)
        self.assertEqual(runs[0]["state_after"], runs[1]["state_before"])

    def test_real_index_untouched(self):
        self.write("src.txt", "staged\n")
        self.git("add", "src.txt")
        self.write("new.txt", "untracked\n")
        cached = self.git("diff", "--cached")
        index_bytes = open(os.path.join(self.root, ".git", "index"), "rb").read()
        self.ready()
        self.assert_go(self.gate("check", "f"))
        self.gate("start", "f")
        self.assertEqual(cached, self.git("diff", "--cached"))
        self.assertEqual(index_bytes, open(os.path.join(self.root, ".git", "index"), "rb").read())
        self.assertEqual(open(os.path.join(self.root, "new.txt")).read(), "untracked\n")
        self.assertEqual(open(os.path.join(self.root, "src.txt")).read(), "staged\n")
        status = self.git("status", "--porcelain")
        self.assertIn("M  src.txt", status)
        self.assertIn("?? new.txt", status)

    def test_changes_lists_file_changed_after_start(self):
        self.assertEqual(self.gate("changes", "f").returncode, 2)
        self.assertEqual(self.gate("start", "f").returncode, 0)
        self.write("src.txt", "changed\n")
        self.write("brand_new.txt", "n\n")
        r = self.gate("changes", "f")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("src.txt", r.stdout)
        self.assertIn("brand_new.txt", r.stdout)

    def test_missing_executable_is_fail_not_crash(self):
        self.write_contract(contract(checks={"ok": {"command": ["no-such-binary-xyz"]}}))
        self.ready()
        r = self.gate("check", "f")
        self.assert_hold(r, "failed")
        self.assertNotIn("Traceback", r.stderr)

    # --- review fixes

    def crlf_spec(self):
        """Change spec.md bytes without changing the git tree (eol normalized)."""
        p = os.path.join(self.root, "specs/f/spec.md")
        with open(p, "rb") as f:
            data = f.read()
        with open(p, "wb") as f:
            f.write(data.replace(b"\n", b"\r\n"))

    def use_text_auto(self):
        self.write(".gitattributes", "* text=auto\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "attrs")

    def test_unapproved_check_runs_nothing_and_logs_nothing(self):
        marker = os.path.join(self.root, "..", "marker-%d" % os.getpid())
        code = "open(%r,'w').write('x')" % marker
        self.write_contract(contract(checks={"ok": {"command": [PY, "-c", code]}}))
        self.assert_hold(self.gate("check", "f"), "not approved")
        self.assertFalse(os.path.exists(marker))
        self.assertFalse(os.path.exists(os.path.join(self.root, "specs/f/_gate/runs.jsonl")))
        self.approve()
        self.write("specs/f/spec.md", SPEC + "\nedit\n")
        self.assert_hold(self.gate("check", "f"), "re-approval needed")
        self.assertFalse(os.path.exists(marker))
        self.assertFalse(os.path.exists(os.path.join(self.root, "specs/f/_gate/runs.jsonl")))

    def test_status_uses_only_latest_run(self):
        self.ready()
        self.assert_go(self.gate("check", "f"))
        self.write("src.txt", "two\n")
        self.gate("check", "f")  # second run, at the changed state
        self.write("src.txt", "one\n")  # back to the state of the first run
        self.assert_hold(self.gate("status", "f"), "not run")

    def test_spec_bytes_changed_while_deciding(self):
        self.use_text_auto()
        code = ("p='specs/f/spec.md'; d=open(p,'rb').read(); "
                "open(p,'wb').write(d.replace(b'\\n', b'\\r\\n'))")
        self.write_contract(contract(checks={"ok": {"command": [PY, "-c", code]}}))
        self.ready()
        self.assert_hold(self.gate("check", "f"), "changed while deciding")

    def test_force_added_ignored_file_counts(self):
        self.write(".gitignore", "ignored.txt\n")
        self.write("ignored.txt", "a\n")
        self.git("add", "-f", "ignored.txt")  # staged only, never committed
        self.ready()
        self.assert_go(self.gate("check", "f"))
        self.write("ignored.txt", "b\n")
        self.assert_hold(self.gate("status", "f"))

    def test_repo_without_commit(self):
        self._tmp2 = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp2.cleanup)
        self.root = self._tmp2.name
        self.git("init", "-q")
        self.write("src.txt", "one\n")
        self.write("specs/f/spec.md", SPEC)
        self.write_contract(contract())
        self.assertEqual(self.gate("start", "f").returncode, 0)
        self.ready()
        self.assert_go(self.gate("check", "f"))

    def test_record_requires_matching_state(self):
        self.approve()
        old = self.state()
        self.write("src.txt", "two\n")
        r = self.gate("record", "f", "--kind", "review", "--verdict", "pass", "--state", old)
        self.assertEqual(r.returncode, 2)
        r = self.gate("record", "f", "--kind", "review", "--verdict", "pass")
        self.assertEqual(r.returncode, 2)

    def test_later_fail_not_overridden_after_revert(self):
        self.approve()
        self.review("pass")
        self.write("src.txt", "two\n")
        self.review("fail")
        self.write("src.txt", "one\n")
        self.assert_hold(self.gate("check", "f"), "review HOLD")

    def test_later_manual_fail_not_overridden_after_revert(self):
        self.manual_contract()
        self.approve()
        self.review()
        self.manual("R1", "pass")
        self.write("src.txt", "two\n")
        self.manual("R1", "fail")
        self.write("src.txt", "one\n")
        self.assert_hold(self.gate("check", "f"), "R1 HOLD")

    def test_close_without_new_review_holds(self):
        self.ready()
        self.gate("finding", "f", "open", "F1", "bad")
        self.gate("finding", "f", "close", "F1", "--by", "fixed")
        self.assert_hold(self.gate("check", "f"), "predates a finding")
        self.review()
        self.assert_go(self.gate("check", "f"))

    def test_duplicate_spec_id_is_error(self):
        self.write("specs/f/spec.md", SPEC + "- R1: again\n")
        r = self.gate("approve", "f")
        self.assertEqual(r.returncode, 2)
        self.assertIn("duplicate", r.stderr)

    def test_two_manual_entries_is_error(self):
        self.write_contract(contract(requirements={
            "R1": [{"manual": "a"}, {"manual": "b"}], "R2": [{"check": "ok"}]}))
        r = self.gate("approve", "f")
        self.assertEqual(r.returncode, 2)
        self.assertIn("split the requirement", r.stderr)

    def test_verdict_under_old_approval_is_stale(self):
        self.use_text_auto()
        self.ready()
        self.crlf_spec()  # same git state, different approval hash
        self.approve()
        self.assert_hold(self.gate("check", "f"), "review HOLD stale")

    def test_status_holds_after_code_change(self):
        self.ready()
        self.assert_go(self.gate("check", "f"))
        self.write("src.txt", "two\n")
        self.review()  # fresh review at the new state; checks were not rerun
        self.assert_hold(self.gate("status", "f"), "not run")


    def test_flagged_index_entries_do_not_hide_edits(self):
        for flag in ("--assume-unchanged", "--skip-worktree"):
            self.write("src.txt", "one\n")
            self.git("update-index", flag, "src.txt")
            before = self.state()
            self.write("src.txt", "changed by " + flag + "\n")
            self.assertNotEqual(before, self.state(), flag)
            self.git("update-index", "--no" + flag[1:], "src.txt")

    def test_run_invalidated_during_check_is_not_reused(self):
        self.use_text_auto()
        spec = os.path.join(self.root, "specs/f/spec.md")
        code = ("p=%r; d=open(p,'rb').read(); "
                "open(p,'wb').write(d.replace(b'\\r\\n',b'\\n').replace(b'\\n',b'\\r\\n'))"
                % spec)
        self.write_contract(contract(checks={"ok": {"command": [PY, "-c", code]}}))
        self.ready()
        self.assert_hold(self.gate("check", "f"), "changed while deciding")
        self.write("specs/f/spec.md", SPEC)  # back to the approved bytes
        self.assert_hold(self.gate("status", "f"), "not run")

    def test_record_requires_matching_spec(self):
        self.use_text_auto()
        self.approve()
        old = self.state()
        self.crlf_spec()  # same git tree, different approved bytes
        self.approve()
        r = self.gate("record", "f", "--kind", "review", "--verdict", "pass", "--state", old)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)

    def test_approve_refuses_unmapped_requirement(self):
        self.write_contract(contract(requirements={"R1": [{"check": "ok"}]}))
        r = self.gate("approve", "f")
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.root, "specs/f/_gate/approval.json")))

    def test_start_is_not_overwritten(self):
        first = self.gate("start", "f").stdout.strip()
        self.write("src.txt", "two\n")
        r = self.gate("start", "f")
        self.assertEqual(r.returncode, 2)
        with open(os.path.join(self.root, "specs/f/_gate/start.json")) as f:
            self.assertEqual(json.load(f)["state"], first)
        self.assertEqual(self.gate("start", "f", "--again").returncode, 0)

if __name__ == "__main__":
    unittest.main()
