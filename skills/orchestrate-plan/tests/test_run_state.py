import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "run_state.py"


def plan_text(steps=("1.1", "1.2", "2.1"), lines=None, log="", skip=()):
    """`lines` are Session Map rows as (closed, session_id, ids)."""
    out = ["# Tasks", ""]
    for s in steps:
        out += [f"### Step {s}: do {s}", ""]
        if s in skip:
            out += ["<!-- plan-meta:", "skip: true", "-->", ""]
    if lines is None:
        lines = [(False, "S1", ", ".join(s for s in steps if s not in skip))]
    out += ["## Session Map", "<!-- packed-for: bundle 600K -->", ""]
    for closed, session, ids in lines:
        out.append(f"- [{'x' if closed else ' '}] {session} (~70K) Steps {ids}" + (" — done 2026-11-02" if closed else ""))
    out.append("")
    if log:
        out += ["## Progress Log", "", log, ""]
    return "\n".join(out)


def entry(*ids):
    return f"### S1 — 2026-11-02\n**Completed steps:** {', '.join(ids)}\n**Commits:** abc1234"


class RepoCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(os.path.realpath(self._tmp.name)) / "repo"
        self.repo.mkdir()
        self.plan = self.repo / "tasks.md"
        self.state_path = self.repo.parent / "orchestrator.json"
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        self.plan.write_text(plan_text(), encoding="utf-8")
        self.git("add", "tasks.md")
        self.git("commit", "-q", "-m", "chore: base")
        self.base = self.head()
        self.counter = 0

    def git(self, *args):
        r = subprocess.run(["git", *args], cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def head(self):
        return self.git("rev-parse", "HEAD")

    def commit(self, subject, body=None):
        """A code commit: touches a file other than the plan."""
        self.counter += 1
        name = f"src-{self.counter}.txt"
        (self.repo / name).write_text("x", encoding="utf-8")
        self.git("add", name)
        args = ["commit", "-q", "-m", subject] + (["-m", body] if body else [])
        self.git(*args)
        return self.head()

    def step(self, step_id):
        return self.commit(f"feat(x): do {step_id} [plan: {step_id}]")

    def revert(self, sha):
        self.git("revert", "--no-edit", sha)
        return self.head()

    def set_plan(self, text, subject="docs(plan): edit the plan"):
        self.plan.write_text(text, encoding="utf-8")
        self.git("add", "tasks.md")
        self.git("commit", "-q", "-m", subject)
        return self.head()

    def run_status(self, **state):
        state.setdefault("base_sha", self.base)
        self.state_path.write_text(json.dumps(state), encoding="utf-8")
        return subprocess.run(
            [sys.executable, str(SCRIPT), "status", "--plan", str(self.plan), "--state", str(self.state_path)],
            cwd=self.repo, capture_output=True, text=True,
        )

    def status(self, **state):
        r = self.run_status(**state)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)


class PlanParsing(RepoCase):
    def test_all_canonical_heading_forms_are_steps(self):
        text = "\n".join([
            "### Step 1.1: a", "### Step 1.2. b", "### S2. c", "### 3.1. d", "## Step 4: e", "## S5: f",
            "### Steps", "### Open Risks", "", "## Session Map", "",
            "- [ ] S1 (~70K) Steps 1.1, 1.2, 2, 3.1, 4, 5", "",
        ])
        self.set_plan(text)
        self.assertEqual(self.status()["bundle"]["steps"], ["1.1", "1.2", "2", "3.1", "4", "5"])

    def test_headings_in_fences_and_log_sections_are_not_steps(self):
        text = "\n".join([
            "### Step 1: real", "```", "### Step 9: in a fence", "```", "",
            "## Session Map", "", "- [ ] S1 (~70K) Steps 1", "",
            "## Progress Log", "", "### Step 8: in the log", "",
        ])
        self.set_plan(text)
        result = self.status()
        self.assertEqual(result["bundle"]["steps"], ["1"])
        self.assertEqual(result["missing_from_map"], [])

    def test_skipped_step_takes_no_part(self):
        self.set_plan(plan_text(skip=("1.2",)))
        result = self.status()
        self.assertEqual(result["bundle"]["steps"], ["1.1", "2.1"])
        self.assertEqual(result["missing_from_map"], [])

    def test_map_accepts_s_prefix_and_a_range(self):
        self.set_plan(plan_text(lines=[(False, "S1", "S1.1, 1.2-2.1")]))
        self.assertEqual(self.status()["bundle"]["steps"], ["1.1", "1.2", "2.1"])

    def test_range_skips_a_skipped_step(self):
        self.set_plan(plan_text(lines=[(False, "S1", "1.1-2.1")], skip=("1.2",)))
        self.assertEqual(self.status()["bundle"]["steps"], ["1.1", "2.1"])

    def test_completed_steps_may_be_a_comma_list_with_s(self):
        self.set_plan(plan_text(log=entry("S1.1", "1.2")))
        self.assertEqual(self.status()["bundle"]["steps"], ["2.1"])


class CommitClassification(RepoCase):
    def test_orchestrator_records_are_not_drift(self):
        self.commit("chore(orchestrator): record S1 progress (1 steps) [plan: orchestrator]")
        self.commit("fix(review): address findings from /review2 [plan: review]")
        self.commit("chore(orchestrator): bootstrap session map [plan: tasks]")
        self.assertEqual(self.status()["drift"], [])

    def test_review_fix_with_a_self_contained_subject_is_not_drift(self):
        # The review-fix prompt dictates only the marker; the subject and body name the fixed findings.
        self.commit("fix(auth): scrub the token before the logging middleware [plan: review]",
                    "app/Http/Kernel.php:41 — scrub ran after logging\n\nSpec: 007-auth-scrub")
        result = self.status()
        self.assertEqual(result["drift"], [])
        self.assertEqual(result["bundle"]["steps"], ["1.1", "1.2", "2.1"])

    def test_step_commit_is_not_drift(self):
        self.step("1.1")
        self.assertEqual(self.status()["drift"], [])

    def test_plan_only_commit_is_not_drift(self):
        self.set_plan(plan_text() + "\nmore\n")
        self.assertEqual(self.status()["drift"], [])

    def test_session_marker_does_not_excuse_a_code_change(self):
        # /plan's git-log drift filter needs `[plan: session]`; here the plan-only rule already covers its commit.
        sha = self.commit("docs(plan): close session S1 [plan: session]")
        self.assertEqual([d["sha"] for d in self.status()["drift"]], [sha])

    def test_plan_in_a_cyrillic_path_with_a_space_is_recognised(self):
        folder = self.repo / "папка плана"
        folder.mkdir()
        self.plan = folder / "tasks.md"
        self.plan.write_text(plan_text(), encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "docs: add the plan")
        base = self.head()
        self.plan.write_text(plan_text() + "\nmore\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "docs: edit the plan")
        self.assertEqual(self.status(base_sha=base)["drift"], [])

    def test_code_commit_is_drift(self):
        sha = self.commit("fix: hand fix")
        drift = self.status()["drift"]
        self.assertEqual([d["sha"] for d in drift], [sha])
        self.assertEqual(drift[0]["subject"], "fix: hand fix")

    def test_unknown_step_marker_is_drift(self):
        sha = self.commit("feat: other plan [plan: 9.9]")
        self.assertEqual([d["sha"] for d in self.status()["drift"]], [sha])

    def test_marker_outside_the_end_of_the_subject_is_not_a_marker(self):
        sha = self.commit("feat: mentions [plan: 1.1] in passing")
        result = self.status()
        self.assertEqual([d["sha"] for d in result["drift"]], [sha])
        self.assertNotIn("1.1", result["done"])

    def test_revert_of_a_step_is_not_drift(self):
        self.revert(self.step("1.1"))
        self.assertEqual(self.status()["drift"], [])

    def test_revert_of_a_foreign_commit_is_drift(self):
        foreign = self.commit("fix: hand fix")
        floor = self.head()
        reverted = self.revert(foreign)
        self.assertEqual([d["sha"] for d in self.status(drift_floor_sha=floor)["drift"]], [reverted])

    def test_revert_keeps_the_marker_in_its_subject_and_is_no_step_commit(self):
        sha = self.step("1.1")
        self.assertIn("[plan: 1.1]", self.git("log", "-1", "--format=%s", self.revert(sha)))
        self.assertNotIn("1.1", self.status()["done"])


class DoneRule(RepoCase):
    def test_commit_with_a_marker_makes_a_step_done(self):
        sha = self.step("1.1")
        self.assertEqual(self.status()["done"]["1.1"], {"source": "git", "shas": [sha]})

    def test_log_entry_without_a_marker_makes_a_step_done(self):
        self.set_plan(plan_text(log=entry("1.1")))
        self.assertEqual(self.status()["done"]["1.1"], {"source": "log", "shas": []})

    def test_revert_overrides_the_log_entry(self):
        sha = self.step("1.1")
        self.set_plan(plan_text(log=entry("1.1")))
        self.revert(sha)
        result = self.status()
        self.assertNotIn("1.1", result["done"])
        self.assertEqual(result["reverted"], ["1.1"])

    def test_revert_of_a_revert_restores_the_step(self):
        sha = self.step("1.1")
        self.revert(self.revert(sha))
        result = self.status()
        self.assertEqual(result["done"]["1.1"]["shas"], [sha])
        self.assertEqual(result["reverted"], [])

    def test_partial_revert_leaves_the_step_done(self):
        first = self.step("1.1")
        second = self.step("1.1")
        self.revert(first)
        result = self.status()
        self.assertEqual(result["done"]["1.1"]["shas"], [second])

    def test_reimplemented_step_counts_only_its_live_commit(self):
        self.revert(self.step("1.1"))
        again = self.step("1.1")
        result = self.status()
        self.assertEqual(result["done"]["1.1"]["shas"], [again])
        self.assertEqual(result["reverted"], [])

    def test_marker_of_a_skipped_step_is_no_drift_and_no_done(self):
        self.set_plan(plan_text(skip=("1.2",)))
        self.step("1.2")
        result = self.status()
        self.assertEqual(result["drift"], [])
        self.assertNotIn("1.2", result["done"])

    def test_commit_before_the_base_does_not_count(self):
        self.step("1.1")
        self.assertNotIn("1.1", self.status(base_sha=self.head())["done"])


class StopScenarios(RepoCase):
    def test_truncated_completed_list_records_the_rest(self):
        first, second, third = self.step("1.1"), self.step("1.2"), self.step("2.1")
        self.set_plan(plan_text(log=entry("1.1")), "chore(orchestrator): record S1 progress [plan: orchestrator]")
        result = self.status(verified={first: "IMPLEMENTS"})
        self.assertEqual(result["next_action"], "record")
        self.assertEqual(result["unrecorded"], [
            {"step_id": "1.2", "shas": [second]}, {"step_id": "2.1", "shas": [third]},
        ])

    def test_missing_envelope_leaves_no_drift(self):
        self.step("1.1")
        self.step("1.2")
        result = self.status()
        self.assertEqual(result["drift"], [])
        self.assertEqual([u["step_id"] for u in result["unrecorded"]], ["1.1", "1.2"])

    def test_interrupt_between_commit_and_record_resumes(self):
        sha = self.step("1.1")
        self.assertEqual(self.status(last_commit_sha=self.base)["unrecorded"], [{"step_id": "1.1", "shas": [sha]}])

    def test_partial_then_resume_verifies_every_step(self):
        first, second = self.step("1.1"), self.step("1.2")
        self.set_plan(plan_text(log=entry("1.1", "1.2")), "chore(orchestrator): record [plan: orchestrator]")
        third = self.step("2.1")
        self.set_plan(plan_text(log=entry("1.1", "1.2") + "\n\n" + entry("2.1")),
                      "chore(orchestrator): record [plan: orchestrator]")
        self.assertEqual(self.status()["unverified"], [
            {"step_id": "1.1", "shas": [first]},
            {"step_id": "1.2", "shas": [second]},
            {"step_id": "2.1", "shas": [third]},
        ])

    def test_interrupted_verify_on_a_closed_line_is_still_owed(self):
        sha = self.step("1.1")
        self.set_plan(plan_text(lines=[(True, "S1", "1.1"), (False, "S2", "1.2, 2.1")], log=entry("1.1")),
                      "chore(orchestrator): close session S1 [plan: orchestrator]")
        result = self.status()
        self.assertEqual(result["next_action"], "verify")
        self.assertEqual(result["unverified"], [{"step_id": "1.1", "shas": [sha]}])

    def test_verdict_is_bound_to_the_commit(self):
        sha = self.step("1.1")
        self.assertEqual(self.status(verified={sha: "DEVIATES"})["unverified"], [])
        self.revert(sha)
        again = self.step("1.1")
        self.assertEqual(self.status(verified={sha: "DEVIATES"})["unverified"],
                         [{"step_id": "1.1", "shas": [again]}])

    def test_short_sha_verdict_matches(self):
        sha = self.step("1.1")
        self.assertEqual(self.status(verified={sha[:7]: "IMPLEMENTS"})["unverified"], [])

    def test_only_the_unjudged_commit_of_a_step_is_listed(self):
        first, second = self.step("1.1"), self.step("1.1")
        self.assertEqual(self.status(verified={first: "IMPLEMENTS"})["unverified"],
                         [{"step_id": "1.1", "shas": [second]}])

    def test_skipped_verify_is_not_a_verdict_but_leaves_the_queue(self):
        sha = self.step("1.1")
        self.assertEqual(self.status(verify_skipped=[sha])["unverified"], [])
        self.assertEqual(self.status()["unverified"], [{"step_id": "1.1", "shas": [sha]}])

    def test_log_only_step_owes_no_verify(self):
        self.set_plan(plan_text(log=entry("1.1")))
        self.assertEqual(self.status()["unverified"], [])

    def test_revert_reopens_its_closed_line(self):
        sha = self.step("1.1")
        self.set_plan(plan_text(lines=[(True, "S1", "1.1"), (False, "S2", "1.2, 2.1")], log=entry("1.1")),
                      "chore(orchestrator): close session S1 [plan: orchestrator]")
        self.revert(sha)
        result = self.status(verified={sha: "DEVIATES"})
        self.assertEqual(result["reopen_lines"], ["S1"])
        self.assertEqual(result["next_action"], "reopen_line")

    def test_closed_line_without_a_revert_stays_closed(self):
        self.set_plan(plan_text(lines=[(True, "S1", "1.1"), (False, "S2", "1.2, 2.1")]))
        self.assertEqual(self.status()["reopen_lines"], [])

    def test_accepted_drift_stops_blocking_and_keeps_the_steps(self):
        sha = self.step("1.1")
        self.commit("fix: hand fix")
        self.assertEqual(self.status(verified={sha: "IMPLEMENTS"})["next_action"], "stop_drift")
        result = self.status(drift_floor_sha=self.head(), verified={sha: "IMPLEMENTS"})
        self.assertEqual(result["drift"], [])
        self.assertEqual(result["done"]["1.1"]["shas"], [sha])

    def test_drift_after_the_accepted_point_still_blocks(self):
        self.commit("fix: accepted")
        floor = self.head()
        later = self.commit("fix: later")
        self.assertEqual([d["sha"] for d in self.status(drift_floor_sha=floor)["drift"]], [later])

    def test_merge_of_a_base_branch_is_drift_until_accepted(self):
        self.git("checkout", "-q", "-b", "other")
        self.commit("feat: elsewhere")
        self.git("checkout", "-q", "main")
        self.step("1.1")
        self.git("merge", "-q", "--no-edit", "other")
        result = self.status()
        self.assertEqual(result["next_action"], "stop_drift")
        self.assertEqual(self.status(drift_floor_sha=self.head())["drift"], [])

    def test_state_without_a_base_starts_at_head_and_warns(self):
        self.step("1.1")
        self.state_path.write_text("{}", encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(SCRIPT), "status", "--plan", str(self.plan), "--state", str(self.state_path)],
            cwd=self.repo, capture_output=True, text=True,
        )
        result = json.loads(r.stdout)
        self.assertEqual(result["done"], {})
        self.assertEqual(len(result["warnings"]), 1)

    def test_review_is_stale_after_a_foreign_commit(self):
        reviewed = self.head()
        self.commit("chore(orchestrator): record [plan: orchestrator]")
        self.assertFalse(self.status(last_review_sha=reviewed)["review_stale"])
        self.commit("docs(adr): reject the finding")
        self.assertTrue(self.status(last_review_sha=reviewed)["review_stale"])

    def test_no_review_sha_is_not_stale(self):
        self.commit("fix: anything")
        self.assertFalse(self.status()["review_stale"])

    def test_unknown_review_sha_is_stale(self):
        self.assertTrue(self.status(last_review_sha="0" * 40)["review_stale"])


class NextAction(RepoCase):
    def done_all(self):
        shas = {s: self.step(s) for s in ("1.1", "1.2", "2.1")}
        self.set_plan(plan_text(lines=[(True, "S1", "1.1, 1.2, 2.1")], log=entry("1.1", "1.2", "2.1")),
                      "chore(orchestrator): close session S1 [plan: orchestrator]")
        return {sha: "IMPLEMENTS" for sha in shas.values()}

    def test_dispatch(self):
        self.assertEqual(self.status()["next_action"], "dispatch")

    def test_close_line(self):
        shas = {s: self.step(s) for s in ("1.1", "1.2", "2.1")}
        self.set_plan(plan_text(log=entry("1.1", "1.2", "2.1")), "chore(orchestrator): record [plan: orchestrator]")
        result = self.status(verified={sha: "IMPLEMENTS" for sha in shas.values()})
        self.assertEqual(result["next_action"], "close_line")
        self.assertEqual(result["bundle"], {"session_id": "S1", "steps": [], "total_kb": 0, "all_done": True})

    def test_phase3(self):
        result = self.status(verified=self.done_all())
        self.assertEqual(result["next_action"], "phase3")
        self.assertIsNone(result["bundle"])

    def test_extend_map(self):
        verified = self.done_all()
        self.set_plan(plan_text(steps=("1.1", "1.2", "2.1", "3.1"), lines=[(True, "S1", "1.1, 1.2, 2.1")],
                                log=entry("1.1", "1.2", "2.1")))
        result = self.status(verified=verified)
        self.assertEqual(result["next_action"], "extend_map")
        self.assertEqual(result["missing_from_map"], ["3.1"])

    def test_record_comes_before_verify(self):
        self.step("1.1")
        self.assertEqual(self.status()["next_action"], "record")

    def test_verify_comes_before_dispatch(self):
        self.step("1.1")
        self.set_plan(plan_text(log=entry("1.1")), "chore(orchestrator): record [plan: orchestrator]")
        self.assertEqual(self.status()["next_action"], "verify")

    def test_drift_comes_before_record(self):
        self.step("1.1")
        self.commit("fix: hand fix")
        self.assertEqual(self.status()["next_action"], "stop_drift")

    def test_lost_base_stops_first(self):
        self.commit("fix: hand fix")
        result = self.status(base_sha="0" * 40)
        self.assertEqual(result["next_action"], "stop_base_missing")

    def test_rewritten_history_stops(self):
        sha = self.step("1.1")
        self.git("reset", "-q", "--hard", self.base)
        self.commit("feat: another line")
        self.assertEqual(self.status(base_sha=sha)["next_action"], "stop_base_missing")

    def test_two_lines_take_the_first_open_one(self):
        self.set_plan(plan_text(lines=[(False, "S1", "1.1"), (False, "S2", "1.2, 2.1")]))
        self.assertEqual(self.status()["bundle"],
                         {"session_id": "S1", "steps": ["1.1"], "total_kb": 30, "all_done": False})

    def test_bundle_weight_counts_only_the_undone_steps(self):
        self.set_plan(plan_text(log=entry("1.1")))
        self.assertEqual(self.status()["bundle"]["total_kb"], 60)


class BlockedExits(RepoCase):
    """After the exit procedure of SKILL.md §BLOCKED escalation the same stop must not come back."""

    def test_drift_detected(self):
        self.commit("fix: hand fix")
        self.assertEqual(self.status()["next_action"], "stop_drift")
        self.assertNotEqual(self.status(drift_floor_sha=self.head())["next_action"], "stop_drift")

    def test_base_missing(self):
        self.assertEqual(self.status(base_sha="0" * 40)["next_action"], "stop_base_missing")
        self.assertEqual(self.status(base_sha=self.head())["next_action"], "dispatch")

    def test_spec_mismatch_accepted(self):
        sha = self.step("1.1")
        self.set_plan(plan_text(log=entry("1.1")), "chore(orchestrator): record [plan: orchestrator]")
        self.assertEqual(self.status(verified={sha: "DEVIATES"})["next_action"], "dispatch")

    def test_spec_mismatch_reverted(self):
        sha = self.step("1.1")
        self.set_plan(plan_text(log=entry("1.1")), "chore(orchestrator): record [plan: orchestrator]")
        self.revert(sha)
        result = self.status(verified={sha: "DEVIATES"})
        self.assertEqual(result["next_action"], "dispatch")
        self.assertIn("1.1", result["bundle"]["steps"])

    def test_envelope_violation_and_agent_died_and_log_write_failed(self):
        # All three leave the same state: commits without a record.
        self.step("1.1")
        self.assertEqual(self.status()["next_action"], "record")

    def test_convergence_gap_new_steps_get_a_line(self):
        self.set_plan(plan_text(steps=("1.1", "1.2", "2.1", "9.1"), lines=[(False, "S1", "1.1, 1.2, 2.1")]))
        self.assertEqual(self.status()["missing_from_map"], ["9.1"])

    def test_needs_manual_verification_goes_on(self):
        sha = self.step("1.1")
        self.set_plan(plan_text(log=entry("1.1")), "chore(orchestrator): record [plan: orchestrator]")
        result = self.status(verified={sha: "IMPLEMENTS"})
        self.assertEqual(result["next_action"], "dispatch")
        self.assertEqual(result["bundle"]["steps"], ["1.2", "2.1"])

    def test_session_map_not_fully_closed_returns_to_the_line(self):
        self.assertEqual(self.status()["next_action"], "dispatch")


HEAVY = "Names `a.php`, `b.php`, `c.php` and `d.php`."
MEDIUM = "Names `a.php`."
LIGHT = "Nothing to weigh."


class PackCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.plan = Path(self._tmp.name) / "tasks.md"

    def write(self, steps, tail="", skip=()):
        """`steps` are (step_id, body); no git here, since pack never reads it."""
        out = ["# Tasks", ""]
        for step_id, body in steps:
            out += [f"### Step {step_id}: do it", ""]
            if step_id in skip:
                out += ["<!-- plan-meta:", "skip: true", "-->", ""]
            out += [body, ""]
        self.plan.write_text("\n".join(out) + tail, encoding="utf-8")

    def run_pack(self, *args, window="bundle", target="600"):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "pack", "--plan", str(self.plan), "--for", window, "--target", target, *args],
            capture_output=True, text=True,
        )

    def pack(self, *args, **kw):
        r = self.run_pack(*args, **kw)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def lines(self, *args, **kw):
        return [line for line in self.pack(*args, **kw).splitlines() if line.startswith("- [")]

    def refused(self, *args, **kw):
        r = self.run_pack(*args, **kw)
        self.assertEqual((r.returncode, r.stdout), (2, ""))
        return r.stderr


class Weighing(PackCase):
    def weight(self, body):
        self.write([("1", body)])
        summary = next(line for line in self.pack().splitlines() if line.startswith("steps: "))
        return summary[len("steps: 1="):]

    def test_length(self):
        self.assertEqual(self.weight("\n".join(["x"] * 29)), "30K")
        self.assertEqual(self.weight("\n".join(["x"] * 30)), "70K")
        self.assertEqual(self.weight("\n".join(["x"] * 120)), "70K")
        self.assertEqual(self.weight("\n".join(["x"] * 121)), "120K")

    def test_files(self):
        self.assertEqual(self.weight(LIGHT), "30K")
        self.assertEqual(self.weight("`a.php`, `b.php`, `c.php`"), "70K")
        self.assertEqual(self.weight(HEAVY), "120K")

    def test_files_without_an_extension(self):
        self.assertEqual(self.weight("`x/Dockerfile`, `Makefile`, `.gitignore`, `.env.example`"), "120K")
        self.assertEqual(self.weight("reads process.env.TOKEN and import.meta.env"), "30K")

    def test_one_file_named_twice_is_one(self):
        self.assertEqual(self.weight("[a.md](./a.md), src/x/b.ts, then b.ts, **b.ts**, `src/x/b.ts:12`, c.ts"), "70K")

    def test_braces_name_several_files(self):
        self.assertEqual(self.weight("`src/{A,B,C,D}.vue`"), "120K")
        self.assertEqual(self.weight("`users/{id}/a.php`"), "70K")

    def test_links_calls_and_product_names_are_not_files(self):
        self.assertEqual(self.weight("https://x.io/a.html, response.json(), Next.js"), "30K")

    def test_code_block(self):
        self.assertEqual(self.weight("```\nrun\n```"), "70K")
        self.assertEqual(self.weight("- item\n  ```\n  run\n  ```"), "70K")

    def test_heavy_words(self):
        self.assertEqual(self.weight("Two Migrations and nothing else"), "120K")
        self.assertEqual(self.weight("see `src/audit/index` and `audit-log.ts`"), "70K")
        self.assertEqual(self.weight("```\nmake audit\n```"), "70K")

    def test_plan_meta_weighs_nothing(self):
        meta = "<!-- plan-meta:\ngate_commands:\n  test_quick: \"pytest a.py b.py c.py d.py migration\"\n-->"
        self.assertEqual(self.weight(meta + "\n\n" + LIGHT), "30K")


class Packing(PackCase):
    FIVE = [(f"1.{i}", HEAVY) for i in range(1, 6)]

    def test_new_map(self):
        self.write(self.FIVE + [("2.1", MEDIUM), ("2.2", LIGHT)])
        self.assertEqual(self.pack(), "\n".join([
            "## Session Map",
            "<!-- packed-for: bundle 600K -->",
            "",
            "- [ ] S1 (~600K) Steps 1.1, 1.2, 1.3, 1.4, 1.5 — **current**",
            "- [ ] S2 (~100K) Steps 2.1, 2.2",
            "",
            "steps: 1.1=120K, 1.2=120K, 1.3=120K, 1.4=120K, 1.5=120K, 2.1=70K, 2.2=30K",
            "bundling: Σ=700K, target=600K, expected≈2, actual=2",
            "",
        ]))

    def test_session_target(self):
        self.write(self.FIVE)
        out = self.pack(window="session", target="320K")
        self.assertIn("<!-- packed-for: session 320K -->", out)
        self.assertEqual([line.split("Steps ")[1] for line in self.lines(window="session", target="320K")],
                         ["1.1, 1.2 — **current**", "1.3, 1.4", "1.5"])

    def test_skipped_steps_are_named_and_not_packed(self):
        self.write([("1", LIGHT), ("2", HEAVY), ("3", LIGHT)], skip=("2",))
        self.assertEqual(self.lines(), ["- [ ] S1 (~60K) Steps 1, 3 — **current**"])
        self.assertIn("steps: 1=30K, 3=30K | skip: 2\n", self.pack())

    def test_a_step_that_runs_alone(self):
        self.write([(str(i), LIGHT) for i in range(1, 6)])
        self.assertEqual([line.split("Steps ")[1] for line in self.lines("--alone", "3")],
                         ["1, 2 — **current**", "3", "4, 5"])

    def test_a_split_before_a_step(self):
        self.write([(str(i), LIGHT) for i in range(1, 6)])
        self.assertEqual([line.split("Steps ")[1] for line in self.lines("--split-before", "S3, 5")],
                         ["1, 2 — **current**", "3, 4", "5"])

    def test_override_for_an_unknown_step_is_refused(self):
        self.write([("1", LIGHT), ("2", LIGHT)], skip=("2",))
        self.assertIn("--alone", self.refused("--alone", "9"))
        self.assertIn("--split-before", self.refused("--split-before", "2"))

    def test_repack_for_another_window(self):
        closed = "- [x] S1 (~120K) Steps 1.1 — done 2026-05-09 14:05–15:40 (1h35m)"
        self.write(self.FIVE, "\n".join([
            "", "## Session Map", "<!-- packed-for: session 320K -->", "", closed,
            "- [ ] S2 (~240K) Steps 1.2, 1.3 — **current**", "- [ ] S3 (~240K) Steps 1.4, 1.5", "",
        ]))
        self.assertIn("<!-- packed-for: bundle 600K -->", self.pack())
        self.assertEqual(self.lines(), [closed, "- [ ] S2 (~480K) Steps 1.2, 1.3, 1.4, 1.5 — **current**"])

    def test_repack_leaves_out_completed_steps(self):
        self.write(self.FIVE, "\n".join([
            "", "## Session Map", "<!-- packed-for: bundle 600K -->", "",
            "- [ ] S1 (~600K) Steps 1.1-1.5 — **current**", "",
            "## Progress Log", "", "### S1.step-1.1 — 2026-05-09", "**Completed steps:** 1.1", "",
        ]))
        self.assertEqual(self.lines(window="session", target="320"), [
            "- [ ] S1 (~240K) Steps 1.2, 1.3 — **current**", "- [ ] S2 (~240K) Steps 1.4, 1.5",
        ])

    def test_repack_keeps_the_order_of_the_map(self):
        self.write([("1", LIGHT), ("2", LIGHT), ("3", LIGHT)], "\n".join([
            "", "## Session Map", "<!-- packed-for: session 320K -->", "",
            "- [ ] S1 (~60K) Steps 3, 1", "- [ ] S2 (~30K) Steps 2", "",
        ]))
        self.assertEqual(self.lines(), ["- [ ] S1 (~90K) Steps 3, 1, 2 — **current**"])

    def test_repack_names_what_the_map_and_the_plan_disagree_on(self):
        self.write([("1", LIGHT), ("2", LIGHT)], "\n".join([
            "", "## Session Map", "<!-- packed-for: session 320K -->", "", "A note.", "",
            "- [ ] S1 (~60K) Steps 1, 7", "",
        ]))
        out = self.pack()
        self.assertIn("warning: шагов из карты нет в плане: 7\n", out)
        self.assertIn("warning: шагов нет в карте: 2\n", out)
        self.assertIn("warning: в секции карты есть другой текст, сохрани его: A note.\n", out)

    def test_map_line_nobody_can_read_stops_the_repack(self):
        self.write([("1", LIGHT)], "\n## Session Map\n<!-- packed-for: session 320K -->\n\n- [ ] S1: steps one\n"
                                   "- [ ] S2 (~30K) Steps 1\n")
        self.assertIn("S1: steps one", self.refused())

    def test_map_that_fits_is_left_alone(self):
        for marker in ("", "<!-- packed-for: bundle 600K -->\n"):
            self.write([("1", LIGHT), ("2", LIGHT)], f"\n## Session Map\n{marker}\n- [ ] S1 (~30K) Steps 1\n")
            out = self.pack()
            self.assertTrue(out.startswith("map: as-is — "), out)
            self.assertNotIn("## Session Map", out)
            self.assertIn("warning: шагов нет в карте: 2\n", out)

    def test_lines_for_new_steps_continue_the_numbering(self):
        self.write([("1", LIGHT), ("2", LIGHT), ("3", LIGHT)],
                   "\n## Session Map\n<!-- packed-for: bundle 600K -->\n\n- [x] S4 (~30K) Steps 1 — done 2026-05-09\n")
        out = self.pack("--only", "2,3")
        self.assertTrue(out.startswith("- [ ] S5 (~60K) Steps 2, 3 — **current**\n"), out)
        self.assertNotIn("## Session Map", out)

    def test_new_line_after_an_open_one_is_not_current(self):
        self.write([("1", LIGHT), ("2", LIGHT)],
                   "\n## Session Map\n<!-- packed-for: bundle 600K -->\n\n- [ ] S1 (~30K) Steps 1 — **current**\n")
        self.assertEqual(self.lines("--only", "2"), ["- [ ] S2 (~30K) Steps 2"])

    def test_printed_map_is_read_back(self):
        self.write(self.FIVE)
        section = self.pack().split("\nsteps: ")[0]
        self.write(self.FIVE, "\n" + section + "\n")
        self.assertTrue(self.pack().startswith("map: as-is — "))

    def test_no_steps_is_exit_2(self):
        self.plan.write_text("# Notes\n\n## Шаг 1 — foo\n", encoding="utf-8")
        self.assertIn("нет ни одного шага", self.refused())

    def test_bad_target_is_exit_2(self):
        self.write([("1", LIGHT)])
        for target in ("0", "big"):
            self.refused(target=target)

    def test_plan_is_not_written(self):
        self.write(self.FIVE)
        before = self.plan.read_bytes()
        self.pack()
        self.assertEqual(self.plan.read_bytes(), before)


class Cli(RepoCase):
    def test_missing_state_is_exit_2(self):
        r = subprocess.run(
            [sys.executable, str(SCRIPT), "status", "--plan", str(self.plan), "--state", "/nonexistent/state.json"],
            cwd=self.repo, capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")

    def test_broken_state_is_exit_2(self):
        self.state_path.write_text("{not json", encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(SCRIPT), "status", "--plan", str(self.plan), "--state", str(self.state_path)],
            cwd=self.repo, capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 2)

    def test_missing_plan_is_exit_2(self):
        self.state_path.write_text("{}", encoding="utf-8")
        r = subprocess.run(
            [sys.executable, str(SCRIPT), "status", "--plan", "/nonexistent/plan.md", "--state", str(self.state_path)],
            cwd=self.repo, capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 2)

    def test_read_only(self):
        self.step("1.1")
        before = self.plan.read_text(encoding="utf-8"), self.git("status", "--porcelain")
        self.status()
        self.assertEqual((self.plan.read_text(encoding="utf-8"), self.git("status", "--porcelain")), before)

    def test_thirty_steps_take_under_a_second(self):
        steps = tuple(f"1.{i}" for i in range(1, 31))
        self.set_plan(plan_text(steps=steps))
        for s in steps:
            self.step(s)
        started = time.monotonic()
        result = self.status()
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertEqual(len(result["done"]), 30)


if __name__ == "__main__":
    unittest.main()
