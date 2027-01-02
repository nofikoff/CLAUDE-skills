"""Tests for review_run.py — run: python3 -m unittest discover -s ~/.claude/skills/review2/tests -v"""
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "review_run.py"
V1 = HERE / "fixtures" / "v1-report.md"

spec = importlib.util.spec_from_file_location("review_run", SCRIPT)
rr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rr)

REPORT = "docs/_local/scratch/2026-09-26-review2-demo.md"
THREE = {"conditions": "c", "why_tests_miss": "w", "recheck": "php artisan tinker --execute=..."}


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


class Repo:
    def __init__(self, python=sys.executable, path=None):
        self.python = python
        self.path = Path(path) if path else Path(tempfile.mkdtemp())
        self.path.mkdir(parents=True, exist_ok=True)
        git(self.path, "init", "-q", "-b", "main")
        git(self.path, "config", "user.email", "t@t")
        git(self.path, "config", "user.name", "t")
        (self.path / ".gitignore").write_text("/docs/_local/\n")
        self.commit("init")

    def commit(self, subject, name=None):
        f = self.path / (name or f"f{len(list(self.path.iterdir()))}.txt")
        f.write_text(subject)
        git(self.path, "add", "-A")
        git(self.path, "commit", "-q", "-m", subject)
        return git(self.path, "rev-parse", "HEAD")

    def run(self, *args, stdin=None):
        if args and args[0] in ("check", "render") and "--report" not in args:
            args = (*args, "--report", REPORT)
        return subprocess.run([self.python, str(SCRIPT), *args], cwd=self.path, input=stdin, capture_output=True, text=True)

    def init_paths(self, paths, mode="quick", *extra, scope="branch"):
        p = self.run("init", "--mode", mode, "--scope", scope, "--report", REPORT, "--paths-from", "-", *extra,
                     stdin="".join(f"{x}\n" for x in paths))
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout)

    @property
    def run_dir(self):
        return self.path / Path(REPORT).parent / ".review2-run"

    def init(self, mode="quick", *extra):
        p = self.run("init", "--mode", mode, "--scope", "branch", "--report", REPORT, *extra)
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout)

    def envelope(self, stem, data, fenced=False):
        text = json.dumps(data, ensure_ascii=False)
        if fenced:
            text = f"Some prose.\n```json\n{text}\n```\n"
        (self.run_dir / "envelopes" / f"{stem}.json").write_text(text)

    def decisions(self, data):
        (self.run_dir / "decisions.json").write_text(json.dumps(data, ensure_ascii=False))

    def report(self):
        return (self.path / REPORT).read_text()

    def cleanup(self):
        shutil.rmtree(self.path, ignore_errors=True)


def dispatch(model="sonnet", profile="reviewer", **kw):
    d = {"shard": 1, "files": ["app/A.php"], "model": model, "profile": profile, "agent_id": "a", "returned": True}
    d.update(kw)
    return d


READER = {"role": "reader", "status": "dispatched", "dispatches": [dispatch()]}
CHECKER = {"role": "checker", "status": "dispatched", "dispatches": [dispatch("opus")]}
SKEPTIC = {"role": "skeptic", "status": "dispatched", "dispatches": [dispatch("opus")]}


def reader_env(candidates=(), hypotheses=(), **kw):
    env = {"status": "done", "implemented": ["строит X"], "good": ["хорошо Y"], "candidates": list(candidates),
           "hypotheses": list(hypotheses), "test_roots": ["tests"], "edge_cases": ["пустой ввод"],
           "coverage": "tier 6–20, 8 файлов"}
    env.update(kw)
    return env


def cand(cid="C1", severity="Medium", **kw):
    c = {"id": cid, "severity": severity, "file": "app/A.php", "line": 3, "issue": f"issue {cid}", "fix": "fix"}
    c.update(kw)
    return c


def hyp(hid="H1", source="spec:FR-009", agreed=True, security=False, **kw):
    h = {"id": hid, "statement": f"сценарий {hid}", "source": source, "agreed": agreed, "security": security,
         "start_files": ["routes/internal.php"]}
    h.update(kw)
    return h


def normalise(text):
    """A temp repo's sha and today's date differ per run; the golden compares everything else."""
    text = re.sub(r"\b[0-9a-f]{40}\b", "<sha>", text)
    text = re.sub(r"\b[0-9a-f]{7,12}\b", "<sha>", text)
    return re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "<date>", text)


CR_ROLE = {"role": "code-review", "status": "dispatched", "dispatches": [dispatch("builtin", "builtin")]}


def cr_item(n, file="app/B.php", line=7):
    return {"id": f"CR{n}", "file": file, "line": line, "summary": f"summary CR{n}", "failure_scenario": f"scenario CR{n}"}


def cr_env(items=(), hypotheses=(), **kw):
    env = {"status": "done", "level": "high", "target": "main...HEAD", "source_output": "/tmp/x.output",
           "items": list(items), "hypotheses": list(hypotheses)}
    env.update(kw)
    return env


def cr_hyp(hid, n, **kw):
    return hyp(hid, source=f"code-review:CR{n}", agreed=False, start_files=["app/B.php"], **kw)


class Base(unittest.TestCase):
    python = sys.executable

    def setUp(self):
        self.repo = Repo(self.python)

    def deep_one(self, finding, skeptic=None, **dec):
        r = self.repo
        r.init("deep")
        r.envelope("extractor-1", {"hypotheses": [], "test_roots": ["tests"]})
        r.envelope("bug-hunter-1", {"findings": [finding]})
        roles = deep_roles()
        if skeptic:
            r.envelope("skeptic-1", {"verdicts": skeptic})
            roles.append(SKEPTIC)
        r.decisions(dict({"roles": roles, "dispositions": {"bug-hunter-1:B1": "table"}}, **dec))
        return r.run("render")

    def tearDown(self):
        self.repo.cleanup()

    def quick(self, candidates=(), hypotheses=(), checker=None, skeptic=None, dispositions=None, roles=None, reader_kw=None, **dec):
        r = self.repo
        r.init()
        r.envelope("reader-1", reader_env(candidates, hypotheses, **(reader_kw or {})))
        if checker is not None:
            r.envelope("checker-1", {"verdicts": checker})
        if skeptic is not None:
            r.envelope("skeptic-1", {"verdicts": skeptic})
        if roles is None:
            roles = [READER] + ([CHECKER] if hypotheses else []) + ([SKEPTIC] if skeptic is not None else [])
        disp = dispositions if dispositions is not None else {f"reader-1:{c['id']}": "table" for c in candidates}
        r.decisions(dict({"roles": roles, "dispositions": disp}, **dec))
        return r.run("render")


# ------------------------------------------------------------------ core (T006)

class CoreTest(Base):
    def test_unknown_subcommand_is_input_error(self):
        self.assertEqual(self.repo.run("frobnicate").returncode, 2)

    def test_render_without_init_is_input_error(self):
        p = self.repo.run("render")
        self.assertEqual(p.returncode, 2)
        self.assertIn(rr.RENDER_REFUSED, p.stderr)

    def test_run_dir_lives_next_to_the_report(self):
        p = self.quick([cand()])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue((self.repo.run_dir / "run.json").is_file())
        self.assertFalse((self.repo.path / ".review2-run").exists())
        self.assertEqual(git(self.repo.path, "status", "--porcelain"), "")

    def test_envelope_bare_and_fenced_read_the_same(self):
        data = {"candidates": [{"id": "C1"}]}
        fenced = f"prose\n```json\n{json.dumps({'x': 1})}\n```\nmore\n```json\n{json.dumps(data)}\n```"
        self.assertEqual(rr.parse_envelope(json.dumps(data)), data)
        self.assertEqual(rr.parse_envelope(fenced), data)

    def transcript(self, *texts):
        path = self.repo.path / "agent.output"
        lines = [json.dumps({"type": "user", "message": {"role": "user", "content": "go"}})]
        lines += [json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": t}]}})
                  for t in texts]
        path.write_text("\n".join(lines) + "\n")
        return str(path)

    def test_envelope_copies_the_final_json_block_of_the_transcript(self):
        self.repo.init()
        env = reader_env([cand("C1", "High"), cand("C2")], [hyp()])
        block = json.dumps(env, ensure_ascii=False, indent=1)
        src = self.transcript("working…", f"Done.\n```json\n{json.dumps({'old': 1})}\n```\n```json\n{block}\n```")
        p = self.repo.run("envelope", "--report", REPORT, "--name", "reader-1", "--from", src)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual((self.repo.run_dir / "envelopes" / "reader-1.json").read_text(), block + "\n")
        self.assertIn("candidates 2", p.stdout)
        self.assertIn("severity High:1 Medium:1", p.stdout)

    def agent_transcript(self, *turns):
        """Each turn is a list of ("text" | "handback", value) the agent emits after one user message."""
        def rec(role, content):
            return json.dumps({"type": role, "message": {"role": role, "content": content}}, ensure_ascii=False)
        lines = []
        for turn in turns:
            lines.append(rec("user", "go"))
            for kind, value in turn:
                if kind == "text":
                    lines.append(rec("assistant", [{"type": "text", "text": value}]))
                else:
                    lines.append(rec("assistant", [{"type": "tool_use", "id": "t1", "name": "SubagentHandback",
                                                    "input": {"message": value}}]))
                    lines.append(rec("user", [{"type": "tool_result", "tool_use_id": "t1", "content": "delivered"}]))
        path = self.repo.path / "agent.output"
        path.write_text("\n".join(lines) + "\n")
        return str(path)

    def saved_envelope(self, source, name="reader-1"):
        p = self.repo.run("envelope", "--report", REPORT, "--name", name, "--from", source)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads((self.repo.run_dir / "envelopes" / f"{name}.json").read_text())

    def test_envelope_reads_a_subagent_handback(self):
        self.repo.init()
        env = reader_env([cand()])
        bare = json.dumps(env, ensure_ascii=False)
        for message in (bare, f"Done.\n```json\n{bare}\n```"):
            self.assertEqual(self.saved_envelope(self.agent_transcript([("handback", message)])), env)

    def test_envelope_handback_beats_the_text_around_it(self):
        self.repo.init()
        env = reader_env([cand()])
        for after in ("Report delivered.", "Итог:\n```json\n{\"status\": \"done\"}\n```"):
            src = self.agent_transcript([("text", "reading…"), ("handback", json.dumps(env)), ("text", after)])
            self.assertEqual(self.saved_envelope(src), env, after)

    def test_envelope_takes_the_answer_to_the_last_message(self):
        self.repo.init()
        env = reader_env([cand()])
        for kind in ("text", "handback"):
            src = self.agent_transcript([("handback", "{broken"), ("text", "Report delivered.")], [(kind, json.dumps(env))])
            self.assertEqual(self.saved_envelope(src), env, kind)

    def test_envelope_file_that_is_the_answer_itself(self):
        self.repo.init()
        env = {"verdicts": [{"id": "H1", "verdict": "CLEAN", "evidence": "e", "message": "m"}]}
        path = self.repo.path / "answer.json"
        # an object alone on its line parses as a record although the file is no transcript
        for text in (json.dumps(env), '{"verdicts": [\n' + json.dumps(env["verdicts"][0]) + "\n]}"):
            path.write_text(text + "\n")
            self.assertEqual(self.saved_envelope(str(path), "checker-1"), env)

    def test_envelope_refuses_what_render_would_choke_on(self):
        self.repo.init()
        src = self.transcript("```json\n{not json}\n```")
        for name, source in (("reader-1", src), ("reader", src), ("nobody-1", src), ("code-review-1", src),
                             ("reader-1", str(self.repo.path / "missing.output"))):
            p = self.repo.run("envelope", "--report", REPORT, "--name", name, "--from", source)
            self.assertEqual(p.returncode, 2, (name, p.stdout))
        self.assertFalse((self.repo.run_dir / "envelopes" / "reader-1.json").exists())

    def test_quick_report_keeps_the_contract(self):
        p = self.quick([cand("C1", "Medium")])
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        for s in (rr.SEC_IMPLEMENTED, rr.SEC_SUMMARY, rr.SEC_SANITY, rr.SEC_COVERAGE, rr.TABLE_QUICK, "Состояние на коммите `"):
            self.assertIn(s, md)
        self.assertTrue(p.stdout.startswith(f"{rr.RECEIPT_PREFIX} {REPORT} (в .gitignore)"))
        self.assertIn("Critical 0 · High 0 · Medium 1 · Low 0", p.stdout)
        self.assertIn(rr.TOOLING_LITERAL, md)
        self.assertTrue((self.repo.path / REPORT).with_suffix(".json").is_file())

    def test_critical_section_carries_three_fields_and_depth(self):
        p = self.quick([cand("C1", "High", **THREE)], skeptic=[{"target": "reader-1:C1", "verdict": "CONFIRMED", "evidence": "x"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        self.assertIn(f"## {rr.SEC_CRITICAL}", md)
        for s in ("**Условия.**", "**Почему не ловят тесты.**", "**Как перепроверить.**", "глубина: прочитано + скептик", "[verified]"):
            self.assertIn(s, md)


# ------------------------------------------------------------------ US1 hypotheses (T011)

class HypothesisTest(Base):
    def row_issue(self, md):
        table = md.split(f"## {rr.SEC_SUMMARY}")[1].split("##")[0]
        return table

    def test_clean_without_citation_becomes_inconclusive(self):
        p = self.quick(hypotheses=[hyp()], checker=[{"id": "H1", "verdict": "CLEAN", "evidence": "всё хорошо"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("| 🟡 INCONCLUSIVE |", self.repo.report())

    def test_clean_with_citation_stays_clean(self):
        p = self.quick(hypotheses=[hyp()], checker=[{"id": "H1", "verdict": "CLEAN", "evidence": "app/A.php:10 guard"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("| 🟢 CLEAN |", self.repo.report())

    def broken(self, security, skeptic_verdict):
        finding = dict(issue="очистка после auth", fix="сортировать", severity="High", sites=["bootstrap/app.php:174"], **THREE)
        return self.quick(hypotheses=[hyp(security=security)],
                          checker=[{"id": "H1", "verdict": "BROKEN", "evidence": "vendor/x/SortedMiddleware.php:40", "finding": finding}],
                          skeptic=[{"target": "H1", "verdict": skeptic_verdict, "evidence": "vendor/y.php:1"}])

    def test_broken_confirmed_is_a_table_row(self):
        p = self.broken(True, "CONFIRMED")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("[security] [verified] очистка после auth", self.row_issue(self.repo.report()))
        self.assertIn("High 1", p.stdout)

    def test_broken_severity_is_normalised(self):
        v = [{"id": "H1", "verdict": "BROKEN", "evidence": "a.php:1", "finding": dict(cand("F", "medium"), **THREE)}]
        p = self.quick(hypotheses=[hyp()], checker=v, skeptic=[{"target": "H1", "verdict": "CONFIRMED", "evidence": "x"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("| Medium |", self.repo.report())

    def test_broken_with_unknown_severity_is_refused(self):
        v = [{"id": "H1", "verdict": "BROKEN", "evidence": "a.php:1", "finding": dict(cand("F", "severe"), **THREE)}]
        p = self.quick(hypotheses=[hyp()], checker=v, skeptic=[{"target": "H1", "verdict": "CONFIRMED", "evidence": "x"}])
        self.assertEqual(p.returncode, 3)
        self.assertIn("неизвестная severity", p.stderr)

    def test_hypotheses_of_every_reader_shard_are_judged(self):
        r = self.repo
        r.init()
        r.envelope("reader-1", reader_env(hypotheses=[hyp("H1")]))
        r.envelope("reader-2", reader_env(hypotheses=[hyp("H2", security=True)]))
        finding = dict(issue="вторая половина диффа", fix="fix", severity="High", **THREE)
        r.envelope("checker-1", {"verdicts": [
            {"id": "H1", "verdict": "CLEAN", "evidence": "app/A.php:10 guard"},
            {"id": "H2", "verdict": "BROKEN", "evidence": "app/B.php:4", "finding": finding}]})
        r.envelope("skeptic-1", {"verdicts": [{"target": "H2", "verdict": "CONFIRMED", "evidence": "x"}]})
        r.decisions({"roles": [READER, CHECKER, SKEPTIC], "dispositions": {}})
        p = r.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("[security] [verified] вторая половина диффа", self.row_issue(r.report()))

    def test_refuted_security_broken_stays_disputed(self):
        p = self.broken(True, "REFUTED")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("[security] [disputed]", self.row_issue(self.repo.report()))

    def test_refuted_plain_broken_leaves_the_table(self):
        p = self.broken(False, "REFUTED")
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        self.assertNotIn("очистка после auth", self.row_issue(md))
        self.assertIn("Спорные", md)
        self.assertIn("| 🟡 INCONCLUSIVE |", md)

    def test_unverifiable_broken_keeps_the_row(self):
        p = self.broken(False, "UNVERIFIABLE")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("[unverified]", self.row_issue(self.repo.report()))

    def test_broken_without_skeptic_is_refused(self):
        p = self.quick(hypotheses=[hyp()], checker=[{"id": "H1", "verdict": "BROKEN", "evidence": "a.php:1", "finding": dict(issue="x", fix="y", **THREE)}])
        self.assertEqual(p.returncode, 3)
        self.assertIn("не прошёл скептика", p.stderr)

    def test_derived_hypothesis_is_marked(self):
        p = self.quick(hypotheses=[hyp(source="diff", agreed=False)], checker=[{"id": "H1", "verdict": "CLEAN", "evidence": "a.php:1"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("выведена, не согласована", self.repo.report())

    def test_cap_counts_only_non_fix(self):
        hs = [hyp(f"H{i}") for i in range(1, 8)]
        p = self.quick(hypotheses=hs, checker=[{"id": h["id"], "verdict": "CLEAN", "evidence": "a.php:1"} for h in hs])
        self.assertEqual(p.returncode, 3)
        self.assertIn("лимите 6", p.stderr)

    def test_unchecked_hypothesis_listed_in_coverage(self):
        p = self.quick(hypotheses=[hyp("H1"), hyp("H2")], checker=[{"id": "H1", "verdict": "CLEAN", "evidence": "a.php:1"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("**Непроверенные гипотезы:** H2", self.repo.report())

    def test_hypotheses_without_checker_record_are_refused(self):
        p = self.quick(hypotheses=[hyp()], roles=[READER])
        self.assertEqual(p.returncode, 3)
        self.assertIn("checker", p.stderr)


# ------------------------------------------------------------------ US2 fix hypotheses (T016, T017)

class PrevReportTest(Base):
    def test_v1_prev_gives_ch_rows_and_unknown_ancestry(self):
        run = self.repo.init("quick", "--prev", str(V1))
        self.assertEqual(run["prev"]["format"], "v1")
        self.assertEqual(run["prev"]["ancestor"], "unknown")
        rows = [s for s in run["fix_seeds"] if s["kind"] == "prev-finding"]
        self.assertEqual(len(rows), 1)
        self.assertIn("High", rows[0]["row"])
        self.assertTrue((self.repo.run_dir / "prev-report.md").is_file())

    def test_v2_prev_on_non_ancestor_is_not_used(self):
        r = self.repo
        git(r.path, "checkout", "-q", "-b", "side")
        side = r.commit("side work")
        git(r.path, "checkout", "-q", "main")
        r.commit("main work")
        d = r.path / "docs/_local/scratch"
        d.mkdir(parents=True)
        (d / "2026-09-25-review2-demo.md").write_text("# old")
        (d / "2026-09-25-review2-demo.json").write_text(json.dumps({"head_sha": side, "findings": [
            {"id": "x", "severity": "High", "disposition": "table", "issue": "old"}]}))
        run = r.init()
        self.assertFalse(run["prev"]["ancestor"])
        self.assertEqual([s for s in run["fix_seeds"] if s["kind"] == "prev-finding"], [])

    def test_fix_review_commits_after_prev_sha_are_seeds(self):
        r = self.repo
        base = git(r.path, "rev-parse", "HEAD")
        d = r.path / "docs/_local/scratch"
        d.mkdir(parents=True)
        (d / "2026-09-25-review2-demo.md").write_text("# old")
        (d / "2026-09-25-review2-demo.json").write_text(json.dumps({"head_sha": base, "findings": [
            {"id": "reader-1:C1", "severity": "High", "disposition": "table", "issue": "old"},
            {"id": "reader-1:C2", "severity": "Low", "disposition": "table", "issue": "minor"}]}))
        old = r.commit("fix(review): address findings from /review2 [plan: review]")
        fix = r.commit("fix(auth): scrub the token before the logging middleware [plan: review]")
        r.commit("fix(auth): unrelated manual fix")
        r.commit("feat(auth): step work [plan: 1.2]")
        r.commit("feat: unrelated")
        run = r.init()
        self.assertTrue(run["prev"]["ancestor"])
        kinds = [(s["kind"], s.get("sha") or s.get("id")) for s in run["fix_seeds"]]
        self.assertIn(("prev-finding", "reader-1:C1"), kinds)
        self.assertIn(("fix-commit", fix), kinds)
        self.assertIn(("fix-commit", old), kinds)
        self.assertEqual(len(kinds), 3)

    def test_prev_on_the_same_path_is_read_before_overwrite(self):
        r = self.repo
        target = r.path / REPORT
        target.parent.mkdir(parents=True)
        shutil.copy(V1, target)
        run = r.init()
        self.assertEqual(run["prev"]["path"], REPORT)
        self.assertIn("подтверждённо исправлены", (r.run_dir / "prev-report.md").read_text())

    def test_discovery_takes_the_newest_same_slug(self):
        d = self.repo.path / "docs/_local/scratch"
        d.mkdir(parents=True)
        for name in ("2026-09-20-review2-demo.md", "2026-09-24-review2-demo.md", "2026-09-25-review2-other.md"):
            (d / name).write_text("# r")
        self.assertTrue(self.repo.init()["prev"]["path"].endswith("2026-09-24-review2-demo.md"))

    def test_missing_explicit_prev_is_input_error(self):
        p = self.repo.run("init", "--mode", "quick", "--scope", "branch", "--report", REPORT, "--prev", "nope.md")
        self.assertEqual(p.returncode, 2)


class FixHypothesisTest(Base):
    def table(self):
        return self.repo.report().split(f"## {rr.SEC_SUMMARY}")[1].split("##")[0]

    def test_fix_clean_without_test_citation_is_unconfirmed(self):
        p = self.quick(hypotheses=[hyp(source="prev-claim", recheck="gatherRouteMiddleware")],
                       checker=[{"id": "H1", "verdict": "CLEAN", "evidence": "routes/internal.php:49 группа первая"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn(f"[fix-unconfirmed] {rr.FIX_UNCONFIRMED_ISSUE} gatherRouteMiddleware", self.table())
        self.assertIn("High 1", p.stdout)

    def test_fix_clean_with_test_citation_is_accepted(self):
        p = self.quick(hypotheses=[hyp(source="fix-commit:abc")],
                       checker=[{"id": "H1", "verdict": "CLEAN", "evidence": "tests/Feature/RouteTest.php:209 gatherRouteMiddleware"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("fix-unconfirmed", self.table())

    def test_fix_hypotheses_are_not_capped(self):
        hs = [hyp(f"H{i}", source="prev-finding:1") for i in range(1, 9)]
        p = self.quick(hypotheses=hs, checker=[{"id": h["id"], "verdict": "CLEAN", "evidence": "tests/T.php:1"} for h in hs])
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_semantics_finding_is_tagged(self):
        p = self.quick([cand("C1", "Medium", semantics=True)])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("[semantics] issue C1", self.table())


# ------------------------------------------------------------------ fix-hypothesis verdicts

def fix_hyp(hid="H1", **kw):
    return hyp(hid, source="prev-finding:1", agreed=False, **kw)


def table_of(md):
    return md.split(f"## {rr.SEC_SUMMARY}")[1].split("\n## ")[0]


def hyp_line(md, hid):
    section = md.split(f"## {rr.SEC_HYPOTHESES}")[1].split("\n## ")[0]
    return next(l for l in section.splitlines() if l.startswith(f"| {hid}:"))


def touch(repo, *names):
    for name in names:
        f = repo.path / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("")
    git(repo.path, "add", "-A")
    git(repo.path, "commit", "-q", "-m", "tests")


class TestCitationTest(Base):
    """A test citation counts in any form the checker writes it, and nothing outside the roots does."""

    def clean(self, evidence, roots=("tests",)):
        return self.quick(hypotheses=[fix_hyp(recheck="pest --filter=X")],
                          checker=[{"id": "H1", "verdict": "CLEAN", "evidence": evidence}],
                          reader_kw={"test_roots": list(roots)})

    def assert_accepted(self, p):
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("fix-unconfirmed", table_of(self.repo.report()))
        self.assertIn("🟢 CLEAN", hyp_line(self.repo.report(), "H1"))

    def assert_refused(self, p):
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("[fix-unconfirmed]", table_of(self.repo.report()))
        self.assertIn("High 1", p.stdout)

    def test_glob_root_accepts_a_nested_test(self):
        self.assert_accepted(self.clean("src/resources/js/views/__tests__/WidgetDetailView.test.ts:160 walks it",
                                        ["src/resources/js/**/__tests__"]))

    def test_glob_root_rejects_a_source_file(self):
        self.assert_refused(self.clean("src/resources/js/views/WidgetDetailView.vue:60 guard",
                                       ["src/resources/js/**/__tests__"]))

    def test_plain_root_still_works(self):
        self.assert_accepted(self.clean("tests/Feature/RouteTest.php:209 walks it"))

    def test_bare_name_with_one_match_is_restored(self):
        touch(self.repo, "src/tests/Feature/Reports/WidgetInputTest.php")
        self.assert_accepted(self.clean("WidgetInputTest.php:1033-1047 Failed", ["src/tests/Feature"]))
        self.assertIn("путь восстановлен: `WidgetInputTest.php` → `src/tests/Feature/Reports/WidgetInputTest.php`",
                      hyp_line(self.repo.report(), "H1"))

    def test_untracked_test_is_found(self):
        f = self.repo.path / "tests/Unit/NewTest.php"
        f.parent.mkdir(parents=True)
        f.write_text("")
        self.assert_accepted(self.clean("NewTest.php:3 walks it"))

    def test_bare_name_with_two_matches_is_not_guessed(self):
        touch(self.repo, "tests/A/SameTest.php", "tests/B/SameTest.php")
        self.assert_refused(self.clean("SameTest.php:4 walks it"))
        self.assertIn("совпадений под test roots — 2", hyp_line(self.repo.report(), "H1"))

    def test_missing_file_is_refused(self):
        self.assert_refused(self.clean("NopeTest.php:1 walks it"))
        self.assertIn("совпадений под test roots — 0", hyp_line(self.repo.report(), "H1"))

    def test_star_root_spans_exactly_one_segment(self):
        self.assert_accepted(self.clean("src/a/tests/x.php:1 walks it", ["src/*/tests"]))

    def test_star_root_rejects_two_segments(self):
        self.assert_refused(self.clean("src/a/b/tests/x.php:1 walks it", ["src/*/tests"]))

    def test_double_star_root_matches_zero_directories(self):
        self.assert_accepted(self.clean("src/js/__tests__/X.test.ts:1 walks it", ["src/js/**/__tests__"]))

    def test_brackets_in_a_root_are_a_directory_name(self):
        touch(self.repo, "src/app/[id]/__tests__/page.test.ts")
        self.assert_accepted(self.clean("page.test.ts:12 walks it", ["src/app/[id]/__tests__"]))

    def test_bracketed_segments_in_a_cited_path_count(self):
        self.assert_accepted(self.clean("src/app/[tenant]/[lang]/account/Gate.test.tsx:111-119 walks it",
                                        ["src/**/*.test.tsx"]))

    def test_route_group_and_catch_all_segments_count(self):
        self.assert_accepted(self.clean("src/app/(shop)/[[...slug]]/(..)photo/page.test.tsx:3 walks it",
                                        ["src/**/*.test.tsx"]))

    def test_wrapping_brackets_are_not_part_of_the_path(self):
        self.assert_accepted(self.clean("[tests/Feature/RouteTest.php:3] and (tests/Feature/RouteTest.php:4) walk it"))

    def test_file_glob_root_accepts_a_colocated_test(self):
        self.assert_accepted(self.clean("src/features/edits/useEditsPreview.test.ts:267-365 walks it",
                                        ["src/**/*.test.ts"]))

    def test_file_glob_root_accepts_a_test_at_its_base(self):
        self.assert_accepted(self.clean("src/EditsTable.test.ts:107 walks it", ["src/**/*.test.ts"]))

    def test_file_glob_root_rejects_the_source_beside_it(self):
        self.assert_refused(self.clean("src/features/edits/useEditsPreview.ts:40 guard", ["src/**/*.test.ts"]))

    def test_file_glob_root_restores_a_bare_name(self):
        touch(self.repo, "src/features/edits/EditsTable.test.ts", "src/features/edits/EditsTable.ts")
        self.assert_accepted(self.clean("EditsTable.test.ts:107-137 walks it", ["src/**/*.test.ts"]))

    def test_trailing_slash_root_works(self):
        self.assert_accepted(self.clean("tests/Feature/RouteTest.php:3 walks it", ["tests/"]))

    def test_degenerate_roots_count_nothing(self):
        for roots in (["/"], [""], []):
            with self.subTest(roots=roots):
                self.assert_refused(self.clean("app/A.php:3 walks it", roots))
                self.repo.cleanup()
                self.repo = Repo(self.python)

    def test_dot_dot_does_not_climb_back_into_a_root(self):
        self.assert_refused(self.clean("tests/../src/x.py:1 walks it"))

    def test_leading_double_star_root_rejects_a_path_outside_the_repo(self):
        self.assert_refused(self.clean("/elsewhere/__tests__/a.ts:1 walks it", ["**/__tests__"]))

    def test_unmerged_test_is_one_match(self):
        touch(self.repo, "tests/A/SameTest.php")
        git(self.repo.path, "switch", "-q", "-c", "side")
        (self.repo.path / "tests/A/SameTest.php").write_text("side")
        git(self.repo.path, "commit", "-q", "-am", "side")
        git(self.repo.path, "switch", "-q", "main")
        (self.repo.path / "tests/A/SameTest.php").write_text("main")
        git(self.repo.path, "commit", "-q", "-am", "main")
        subprocess.run(["git", "merge", "-q", "side"], cwd=self.repo.path, capture_output=True)
        self.assertIn("tests/A/SameTest.php", git(self.repo.path, "diff", "--name-only", "--diff-filter=U"))
        self.assert_accepted(self.clean("SameTest.php:4 walks it"))

    def test_non_ascii_name_is_restored(self):
        touch(self.repo, "tests/Unit/ВиджетTest.php")
        self.assert_accepted(self.clean("ВиджетTest.php:3 walks it"))

    def test_suffix_matches_on_a_segment_boundary_only(self):
        touch(self.repo, "tests/Feature/WidgetInputTest.php")
        self.assert_refused(self.clean("InputTest.php:1 walks it"))

    def test_partial_path_is_restored(self):
        touch(self.repo, "tests/Feature/Reports/WidgetInputTest.php")
        self.assert_accepted(self.clean("Reports/WidgetInputTest.php:7 walks it"))

    def test_absolute_path_inside_the_repo_counts(self):
        self.assert_accepted(self.clean(f"{self.repo.path}/tests/Feature/RouteTest.php:3 walks it"))

    def test_absolute_path_outside_the_repo_is_refused(self):
        self.assert_refused(self.clean("/elsewhere/tests/Feature/RouteTest.php:3 walks it"))

    def test_absolute_sites_become_repo_relative(self):
        p = self.quick([cand("C1", sites=[f"{self.repo.path}/app/A.php:3"])])
        self.assertEqual(p.returncode, 0, p.stderr)
        table = table_of(self.repo.report())
        self.assertIn("`app/A.php:3`", table)
        self.assertNotIn(str(self.repo.path), table)
        record = json.loads((self.repo.path / REPORT).with_suffix(".json").read_text())
        self.assertEqual(record["findings"][0]["sites"], ["app/A.php:3"])


class NoRuntimeTest(Base):
    """A fix to text that never runs closes on its own citation — with both keys only."""

    KEYS = {"runtime": False, "artifact": "докблок widgetPriceLabel()"}

    def run_with(self, hyp_kw, verdict="CLEAN", checker_runtime=False, evidence="app/A.php:285 докблок называет 012"):
        v = {"id": "H1", "verdict": verdict, "evidence": evidence}
        if checker_runtime is not None:
            v["runtime"] = checker_runtime
        return self.quick(hypotheses=[fix_hyp(**hyp_kw)], checker=[v])

    def test_both_keys_close_on_the_artifact(self):
        p = self.run_with(self.KEYS)
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        self.assertNotIn("fix-unconfirmed", table_of(md))
        self.assertIn("без пути исполнения: докблок widgetPriceLabel() (reader + checker)", hyp_line(md, "H1"))
        self.assertIn("High 0", p.stdout)

    def test_reader_key_alone_is_not_enough(self):
        self.assertIn("High 1", self.run_with(self.KEYS, checker_runtime=None).stdout)

    def test_checker_key_alone_is_not_enough(self):
        self.assertIn("High 1", self.run_with({}).stdout)

    def test_reader_key_without_artifact_is_not_a_key(self):
        self.assertIn("High 1", self.run_with({"runtime": False}).stdout)

    def test_security_never_goes_without_a_runtime_path(self):
        p = self.run_with(dict(self.KEYS, security=True))
        self.assertIn("High 1", p.stdout)
        self.assertIn("[security]", table_of(self.repo.report()))

    def test_inconclusive_without_runtime_path_is_coverage_not_a_row(self):
        p = self.run_with(self.KEYS, verdict="INCONCLUSIVE", evidence="не нашёл докблок")
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        self.assertNotIn("fix-unconfirmed", table_of(md))
        self.assertIn("**Непроверенные гипотезы:** H1 (без пути исполнения)", md)

    def test_unchecked_keeps_the_row(self):
        p = self.quick(hypotheses=[fix_hyp(**self.KEYS)], checker=[])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("High 1", p.stdout)


class RefutedFixTest(Base):
    """A refuted BROKEN on a fix meets the same bar as a CLEAN."""

    def refuted(self, sk_evidence, hyp_kw=None, checker_kw=None, security=False):
        finding = dict(issue="остаток исправления", fix="f", severity="High", sites=["app/A.php:1"], **THREE)
        v = dict({"id": "H1", "verdict": "BROKEN", "evidence": "app/A.php:1 остаток", "finding": finding}, **(checker_kw or {}))
        return self.quick(hypotheses=[fix_hyp(security=security, **(hyp_kw or {}))], checker=[v],
                          skeptic=[{"target": "H1", "verdict": "REFUTED", "evidence": sk_evidence}])

    def test_refutation_with_a_test_citation_closes_it(self):
        p = self.refuted("tests/Feature/PathTest.php:12 проходит путь")
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        self.assertNotIn("остаток исправления", table_of(md))
        line = hyp_line(md, "H1")
        self.assertIn("🟢 CLEAN", line)
        self.assertIn("CLEAN по опровержению скептика", line)
        self.assertIn("tests/Feature/PathTest.php:12", line)
        self.assertIn("Спорные", md)
        self.assertIn("High 0", p.stdout)

    def test_runtime_refutation_without_a_test_still_asks_for_one(self):
        p = self.refuted("app/A.php:3 guard уже есть")
        self.assertIn("[fix-unconfirmed]", table_of(self.repo.report()))
        self.assertIn("High 1", p.stdout)

    def test_refutation_without_runtime_path_closes_on_file_line(self):
        p = self.refuted("app/A.php:3 ссылка ведёт в спеку", hyp_kw=NoRuntimeTest.KEYS, checker_kw={"runtime": False})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("🟢 CLEAN", hyp_line(self.repo.report(), "H1"))
        self.assertIn("High 0 · Medium 0 · Low 0", p.stdout)

    def test_refutation_without_any_citation_is_inconclusive(self):
        p = self.refuted("проблемы нет", hyp_kw=NoRuntimeTest.KEYS, checker_kw={"runtime": False})
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        self.assertIn("🟡 INCONCLUSIVE", hyp_line(md, "H1"))
        self.assertNotIn("остаток исправления", table_of(md))
        self.assertIn("High 0", p.stdout)

    def test_security_refutation_stays_disputed(self):
        p = self.refuted("tests/Feature/PathTest.php:12", security=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("[security] [semantics] [disputed] [fix-broken]", table_of(self.repo.report()))


class BrokenFixTest(Base):
    """An incomplete fix carries the grade of what is left of it."""

    def broken(self, severity, sk_verdict="CONFIRMED", sk_severity=None, security=False, three=True, hyp_kw=None, checker_kw=None):
        finding = dict(issue="остаток исправления", fix="f", severity=severity, sites=["app/A.php:1"], **(THREE if three else {}))
        sk = {"target": "H1", "verdict": sk_verdict, "evidence": "app/A.php:1 воспроизводится"}
        if sk_severity:
            sk["severity"] = sk_severity
        v = dict({"id": "H1", "verdict": "BROKEN", "evidence": "app/A.php:1", "finding": finding}, **(checker_kw or {}))
        return self.quick(hypotheses=[fix_hyp(security=security, **(hyp_kw or {}))], checker=[v], skeptic=[sk])

    def test_raised_security_residue_still_needs_the_three_fields(self):
        p = self.broken("Low", security=True, three=False)
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("нет полей conditions, why_tests_miss, recheck", p.stderr)

    def test_security_critical_is_not_lowered(self):
        self.assertIn("Critical 1", self.broken("Critical", security=True).stdout)

    def test_ungraded_residue_defaults_to_high(self):
        p = self.broken(None)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("High 1", p.stdout)

    def test_residue_without_runtime_path_is_still_a_row(self):
        p = self.broken("Medium", hyp_kw=NoRuntimeTest.KEYS, checker_kw={"runtime": False})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("[fix-broken] [verified] остаток исправления", table_of(self.repo.report()))
        self.assertIn("Medium 1", p.stdout)

    def test_low_residue_stays_low(self):
        p = self.broken("low")
        self.assertEqual(p.returncode, 0, p.stderr)
        table = table_of(self.repo.report())
        self.assertIn("[fix-broken] [verified] остаток исправления", table)
        self.assertNotIn("fix-unconfirmed", table)
        self.assertIn("High 0 · Medium 0 · Low 1", p.stdout)

    def test_skeptic_grade_wins(self):
        self.assertIn("Medium 1", self.broken("Low", sk_severity="Medium").stdout)

    def test_critical_stays_critical(self):
        self.assertIn("Critical 1", self.broken("Critical").stdout)

    def test_security_residue_is_at_least_high(self):
        p = self.broken("Low", security=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("[security] [semantics] [fix-broken] [verified]", table_of(self.repo.report()))
        self.assertIn("High 1", p.stdout)

    def test_unverifiable_is_marked(self):
        p = self.broken("Medium", sk_verdict="UNVERIFIABLE")
        self.assertIn("[fix-broken] [unverified]", table_of(self.repo.report()))


class SeverityAliasTest(Base):
    """`nit` is Low; anything else outside the four levels is refused, whoever wrote it."""

    def test_candidate_nit_is_low(self):
        p = self.quick([cand("C1", "nit")])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Low 1", p.stdout)

    def test_broken_finding_nit_is_low(self):
        v = [{"id": "H1", "verdict": "BROKEN", "evidence": "a.php:1", "finding": dict(cand("F", "nit"), **THREE)}]
        p = self.quick(hypotheses=[hyp()], checker=v, skeptic=[{"target": "H1", "verdict": "CONFIRMED", "evidence": "x"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Low 1", p.stdout)

    def test_skeptic_nit_regrades_to_low(self):
        p = self.quick([cand("C1", "High", **THREE)], skeptic=[{"target": "reader-1:C1", "verdict": "CONFIRMED", "evidence": "x", "severity": "nit"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("High 0 · Medium 0 · Low 1", p.stdout)

    def test_unknown_word_is_refused(self):
        p = self.quick([cand("C1", "bogus")])
        self.assertEqual(p.returncode, 3)
        self.assertIn("'bogus'", p.stderr)

    def test_skeptic_unknown_word_is_refused(self):
        p = self.quick([cand("C1", "High", **THREE)], skeptic=[{"target": "reader-1:C1", "verdict": "CONFIRMED", "evidence": "x", "severity": "trivial"}])
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn(rr.RENDER_REFUSED, p.stderr)
        self.assertIn("'trivial'", p.stderr)

    def test_unknown_word_is_a_refusal_in_deep_not_a_traceback(self):
        p = self.deep_one(dict(cand("B1", "bogus"), confidence=90))
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn(rr.RENDER_REFUSED, p.stderr)
        self.assertIn("'bogus'", p.stderr)

    def test_skeptic_unknown_word_is_a_refusal_in_deep(self):
        p = self.deep_one(dict(cand("B1", "High", **THREE), confidence=90),
                      skeptic=[{"target": "bug-hunter-1:B1", "verdict": "CONFIRMED", "evidence": "x", "severity": "trivial"}])
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("'trivial'", p.stderr)


class VerdictIconTest(Base):
    """The verdict cell of «Гипотезы» starts with its icon; nothing else carries one."""

    ICONS = ("🟢", "🔴", "🟡", "⚪")

    def test_each_verdict_has_its_icon(self):
        finding = dict(issue="дефект", fix="f", severity="Medium", sites=["app/A.php:1"])
        p = self.quick(hypotheses=[hyp("H1"), hyp("H2"), hyp("H3"), hyp("H4")],
                       checker=[{"id": "H1", "verdict": "CLEAN", "evidence": "app/A.php:1"},
                                {"id": "H2", "verdict": "BROKEN", "evidence": "app/A.php:1", "finding": finding},
                                {"id": "H3", "verdict": "INCONCLUSIVE", "evidence": "не ясно"}],
                       skeptic=[{"target": "H2", "verdict": "CONFIRMED", "evidence": "x"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        for hid, cell in (("H1", "| 🟢 CLEAN |"), ("H2", "| 🔴 BROKEN |"), ("H3", "| 🟡 INCONCLUSIVE |"), ("H4", "| ⚪ UNCHECKED |")):
            self.assertIn(cell, hyp_line(md, hid))
        table = table_of(md)
        for icon in self.ICONS:
            self.assertNotIn(icon, table)
        record = json.loads((self.repo.path / REPORT).with_suffix(".json").read_text())
        self.assertEqual([h["verdict"] for h in record["hypotheses"]], ["CLEAN", "BROKEN", "INCONCLUSIVE", "UNCHECKED"])


def broken_hyp_run(base, severity, sk_verdict="CONFIRMED", sk_severity=None, security=True, three=True):
    finding = dict(issue="нарушение требования", fix="f", severity=severity, sites=["app/A.php:1"], **(THREE if three else {}))
    sk = {"target": "H1", "verdict": sk_verdict, "evidence": "app/A.php:1"}
    if sk_severity:
        sk["severity"] = sk_severity
    return base.quick(hypotheses=[hyp(security=security)],
                      checker=[{"id": "H1", "verdict": "BROKEN", "evidence": "app/A.php:1", "finding": finding}],
                      skeptic=[sk])


class SecurityFloorTest(Base):
    """A security row the human stop must see never drops below High; an author's own low grade stays."""

    def skeptic(self, severity, verdict="CONFIRMED"):
        return [{"target": "reader-1:C1", "verdict": verdict, "evidence": "x", "severity": severity}]

    def test_skeptic_regrade_of_a_security_finding_stops_at_high(self):
        p = self.quick([cand("C1", "High", security=True, **THREE)], skeptic=self.skeptic("Low"))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("High 1 · Medium 0 · Low 0", p.stdout)
        self.assertIn("[security]", table_of(self.repo.report()))

    def test_non_fix_security_hypothesis_is_at_least_high(self):
        p = broken_hyp_run(self, "Medium")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("High 1 · Medium 0", p.stdout)

    def test_refuted_security_hypothesis_regraded_low_stays_high(self):
        p = broken_hyp_run(self, "High", sk_verdict="REFUTED", sk_severity="Low")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("[security] [disputed]", table_of(self.repo.report()))
        self.assertIn("High 1 · Medium 0 · Low 0", p.stdout)

    def test_raised_row_still_needs_the_three_fields(self):
        p = broken_hyp_run(self, "Low", three=False)
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("нет полей conditions, why_tests_miss, recheck", p.stderr)

    def test_authors_own_medium_stays_medium(self):
        p = self.quick([cand("C1", "Medium", security=True)])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("High 0 · Medium 1", p.stdout)
        self.assertIn("[security]", table_of(self.repo.report()))

    def test_authors_own_nit_stays_low(self):
        p = self.quick([cand("C1", "nit", security=True)])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("High 0 · Medium 0 · Low 1", p.stdout)

    def test_critical_is_not_lowered(self):
        p = self.quick([cand("C1", "Critical", security=True, **THREE)], skeptic=self.skeptic(None))
        self.assertIn("Critical 1", p.stdout)

    def test_author_lowered_without_skeptic_is_refused(self):
        p = self.quick([cand("C1", "High", security=True, **THREE)], severity={"reader-1:C1": "Low"})
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("в таблице без скептика", p.stderr)

    def test_floor_comes_before_the_deep_threshold(self):
        p = self.deep_one(dict(cand("B1", "High", security=True, **THREE), confidence=70),
                          skeptic=[{"target": "bug-hunter-1:B1", "verdict": "CONFIRMED", "evidence": "x", "severity": "Low"}])
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("High 1 · Medium 0 · Low 0", p.stdout)


class VerdictWordTest(Base):
    """A verdict in another case counts; a word outside the role's set refuses the render."""

    def test_checker_verdict_case_and_spaces_do_not_matter(self):
        p = self.quick(hypotheses=[fix_hyp()],
                       checker=[{"id": "H1", "verdict": " clean ", "evidence": "tests/Feature/RouteTest.php:3 walks it"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("🟢 CLEAN", hyp_line(self.repo.report(), "H1"))
        self.assertIn("High 0", p.stdout)

    def test_unknown_checker_verdict_is_refused(self):
        p = self.quick(hypotheses=[fix_hyp()], checker=[{"id": "H1", "verdict": "PASS", "evidence": "app/A.php:1"}])
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn(rr.RENDER_REFUSED, p.stderr)
        self.assertIn("'PASS'", p.stderr)
        self.assertIn("H1", p.stderr)

    def test_checker_record_without_a_verdict_is_refused(self):
        p = self.quick(hypotheses=[fix_hyp()], checker=[{"id": "H1", "evidence": "app/A.php:1"}])
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)

    def test_skeptic_verdict_case_does_not_matter(self):
        p = self.quick([cand("C1", "High", **THREE)], skeptic=[{"target": "reader-1:C1", "verdict": "confirmed", "evidence": "x"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("[verified]", table_of(self.repo.report()))

    def test_unknown_skeptic_verdict_is_refused(self):
        p = self.quick([cand("C1", "High", **THREE)], skeptic=[{"target": "reader-1:C1", "verdict": "AGREE", "evidence": "x"}])
        self.assertEqual(p.returncode, 3, p.stdout + p.stderr)
        self.assertIn("'AGREE'", p.stderr)


class BrokenFixPathTest(Base):
    """A broken fix with an execution path is repaired with a test that walks it."""

    def broken(self, hyp_kw=None, checker_kw=None, semantics=False):
        finding = dict(issue="остаток исправления", fix="f", severity="Low", sites=["app/A.php:1"], semantics=semantics)
        v = dict({"id": "H1", "verdict": "BROKEN", "evidence": "app/A.php:1", "finding": finding}, **(checker_kw or {}))
        return self.quick(hypotheses=[fix_hyp(**(hyp_kw or {}))], checker=[v],
                          skeptic=[{"target": "H1", "verdict": "CONFIRMED", "evidence": "app/A.php:1"}])

    def test_runtime_residue_carries_semantics(self):
        p = self.broken()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("[semantics] [fix-broken] [verified] остаток исправления", table_of(self.repo.report()))
        self.assertIn("Low 1", p.stdout)

    def test_residue_without_runtime_path_does_not(self):
        p = self.broken(hyp_kw=NoRuntimeTest.KEYS, checker_kw={"runtime": False})
        self.assertEqual(p.returncode, 0, p.stderr)
        table = table_of(self.repo.report())
        self.assertIn("[fix-broken] [verified] остаток исправления", table)
        self.assertNotIn("[semantics]", table)

    def test_checker_semantics_is_not_doubled(self):
        self.broken(semantics=True)
        self.assertEqual(table_of(self.repo.report()).count("[semantics]"), 1)

    def test_low_residue_shows_the_path_its_test_must_walk(self):
        p = self.broken(hyp_kw={"recheck": "pest --filter=PathTest"})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Тест проходит путь: `pest --filter=PathTest`", table_of(self.repo.report()))

    def test_medium_semantics_finding_shows_its_path_too(self):
        p = self.quick([cand("C1", "Medium", semantics=True, recheck="curl -s /internal/x")])
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        self.assertIn("Тест проходит путь: `curl -s /internal/x`", table_of(md))
        self.assertIn("Тест проходит путь: `curl -s /internal/x`", md.split(f"## {rr.SEC_IMPROVEMENTS}")[1])


OLD_PYTHON = "/usr/bin/python3"


def old_python_available():
    try:
        p = subprocess.run([OLD_PYTHON, "-c", "import sys; print(sys.version_info < (3, 13))"], capture_output=True, text=True)
    except OSError:
        return False
    return p.stdout.strip() == "True"


@unittest.skipUnless(old_python_available(), f"{OLD_PYTHON} ниже 3.13 не найден")
class OldPythonTest(TestCitationTest):
    """Every test-citation case gives the same verdict when render runs on an interpreter below 3.13."""

    python = OLD_PYTHON


def residue(severity, site):
    return dict(issue=f"остаток исправления в {site}", fix="f", severity=severity, sites=[site], **THREE)


def shard_role(role, *shards):
    return {"role": role, "status": "dispatched",
            "dispatches": [dispatch("opus", shard=n, files=files, agent_id=f"{role}-{n}") for n, files in shards]}


class ShardedFixRunTest(Base):
    """Shape of a real run: five fix hypotheses whose verdicts come from checker shards 1, 2, 4, 5 and skeptic
    shards 1, 2 merge into one render, and each closes or stays by a different rule."""

    def test_only_real_defects_remain_and_none_is_high(self):
        r = self.repo
        touch(r, "src/tests/Feature/Reports/WidgetInputTest.php")
        r.init()
        text_only = {"runtime": False}
        r.envelope("reader-1", reader_env(hypotheses=[
            hyp("H1", source="prev-finding:6", agreed=False),
            hyp("H2", source="prev-finding:1", agreed=False, artifact="формулировка правила в docs/domains/widgets.md",
                **text_only),
            hyp("H4", source="prev-finding:3", agreed=False, artifact="комментарии продуктового кода", **text_only),
            hyp("H5", source="prev-finding:4", agreed=False, artifact="докблок widgetPriceLabel()", **text_only),
            hyp("H9", source="prev-claim", agreed=False),
        ], test_roots=["src/tests/Unit", "src/tests/Feature"]))
        r.envelope("checker-1", {"verdicts": [
            {"id": "H1", "verdict": "BROKEN", "evidence": "src/app/Widgets/WidgetMarkdown.php:3288 та же причина",
             "confidence": 85, "finding": residue("low", "src/app/Widgets/WidgetMarkdown.php:3288")}]})
        r.envelope("checker-2", {"verdicts": [
            {"id": "H2", "verdict": "BROKEN", "evidence": "docs/domains/widgets.md:96 безусловное обещание",
             "confidence": 85, "finding": residue("low", "docs/domains/widgets.md:96"), **text_only},
            {"id": "H4", "verdict": "BROKEN", "evidence": "src/app/Widgets/WidgetSection.vue:232 ссылка на спеку",
             "confidence": 65, "finding": residue("nit", "src/app/Widgets/WidgetSection.vue:232"), **text_only}]})
        r.envelope("checker-4", {"verdicts": [
            {"id": "H5", "verdict": "CLEAN", "evidence": "src/app/Widgets/WidgetCatalogue.php:285 докблок называет 012",
             "confidence": 90, **text_only}]})
        r.envelope("checker-5", {"verdicts": [
            {"id": "H9", "verdict": "CLEAN", "confidence": 82,
             "evidence": "src/app/Widgets/WidgetFloor.php:104-107 день ниже нуля; WidgetInputTest.php:1033-1047 Failed"}]})
        r.envelope("skeptic-1", {"verdicts": [{"target": "H1", "verdict": "CONFIRMED", "evidence": "воспроизводится"}]})
        r.envelope("skeptic-2", {"verdicts": [
            {"target": "H2", "verdict": "CONFIRMED", "evidence": "docs/domains/widgets.md:96 воспроизводится"},
            {"target": "H4", "verdict": "REFUTED", "evidence": "specs/042-widgets/spec.md:197 довод записан"}]})
        r.decisions({"roles": [READER,
                               shard_role("checker", (1, ["H1"]), (2, ["H2", "H4"]), (4, ["H5"]), (5, ["H9"])),
                               shard_role("skeptic", (1, ["H1"]), (2, ["H2", "H4"]))],
                     "dispositions": {}})
        p = r.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Critical 0 · High 0 · Medium 0 · Low 2", p.stdout)
        md = r.report()
        table = table_of(md)
        self.assertNotIn("fix-unconfirmed", table)
        self.assertEqual(table.count("[fix-broken] [verified]"), 2)
        for hid, note in (("H4", "CLEAN по опровержению скептика"), ("H5", "без пути исполнения"), ("H9", "путь восстановлен")):
            line = hyp_line(md, hid)
            self.assertIn("🟢 CLEAN", line)
            self.assertIn(note, line)
        for hid in ("H1", "H2"):
            self.assertIn("🔴 BROKEN", hyp_line(md, hid))


class AuthorDecisionTest(Base):
    """A security fix with no runtime path closes on a recorded author decision, and on nothing less (ADR-057)."""

    DECISION = "specs/043-x/checklists/security.md"
    TEXT = "# Notes\n\n- 2026-11-10: сверка CHK017 без пути исполнения. Решил автор (Ruslan Novikov).\n- конец\n"
    NOTE = f"закрыто решением автора: `{DECISION}:3` (reader + checker, есть в HEAD)"

    def decision(self, path=DECISION, text=TEXT, subject="docs(spec): record the author's decision"):
        # Committed before quick(): init pins HEAD, and render refuses a run whose HEAD moved.
        f = self.repo.path / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
        git(self.repo.path, "add", "-A")
        git(self.repo.path, "commit", "-q", "-m", subject)

    def run_with(self, hyp_kw=None, verdict_kw=None, checker=None, skeptic=None):
        h = dict({"source": "prev-finding:1", "agreed": False, "security": True, "runtime": False,
                  "artifact": "Notes в security.md", "decided": f"{self.DECISION}:3",
                  "recheck": "grep -n CHK017 security.md"}, **(hyp_kw or {}))
        v = dict({"id": "H1", "verdict": "CLEAN", "evidence": f"{self.DECISION}:3 решение автора", "runtime": False,
                  "decision_confirmed": True}, **(verdict_kw or {}))
        h = {k: x for k, x in h.items() if x is not None}
        v = {k: x for k, x in v.items() if x is not None}
        return self.quick(hypotheses=[hyp("H1", **h)], checker=[v] if checker is None else checker, skeptic=skeptic)

    def finding(self, severity="High"):
        return dict({"severity": severity, "issue": "остаток исправления", "fix": "f",
                     "sites": [f"{self.DECISION}:3"]}, **THREE)

    def assert_closed(self, p):
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("High 0", p.stdout)
        md = self.repo.report()
        self.assertNotIn("fix-unconfirmed", table_of(md))
        line = hyp_line(md, "H1")
        self.assertIn("🟢 CLEAN", line)
        self.assertIn(self.NOTE, line)

    def assert_kept(self, p, note):
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("High 1", p.stdout)
        md = self.repo.report()
        self.assertIn("[security] [semantics] [fix-unconfirmed]", table_of(md))
        line = hyp_line(md, "H1")
        self.assertNotIn("закрыто решением автора", line)
        if note is not None:
            self.assertIn(note, line)

    # ---- US1

    def test_decision_in_head_closes_the_hypothesis(self):
        self.decision()
        self.assert_closed(self.run_with())

    def test_closed_hypothesis_gives_no_seed(self):
        self.decision()
        self.assert_closed(self.run_with())
        run = self.repo.init()
        self.assertEqual([s for s in run["fix_seeds"] if s["kind"] == "prev-finding"], [])

    def test_json_record_keeps_the_hypothesis_out_of_findings(self):
        self.decision()
        self.assert_closed(self.run_with())
        record = json.loads((self.repo.path / REPORT).with_suffix(".json").read_text())
        self.assertEqual([h["verdict"] for h in record["hypotheses"] if h["id"] == "H1"], ["CLEAN"])
        self.assertEqual([f for f in record["findings"] if f.get("id") == "H1"], [])
        self.assertNotIn("из гипотез", sanity_line(self.repo.report(), "Счёт:"))

    # ---- US2: every refusal keeps the row and names its condition

    def cases(self, items):
        """Each subTest gets its own repository, also after a failed one: a decision commits a file once per repo."""
        for i, item in enumerate(items):
            if i:
                self.repo.cleanup()
                self.repo = Repo(self.python)
            yield item

    def test_format_is_path_and_one_line(self):
        for decided in self.cases((f"{self.DECISION}:2-3", self.DECISION, f"{self.DECISION}:0")):
            with self.subTest(decided=decided):
                self.decision()
                self.assert_kept(self.run_with({"decided": decided}), f"решение `{decided}` не в формате path:line")

    def test_carrier_is_docs_adr_or_specs(self):
        for path, decided, note in self.cases((
                ("docs/x.md", "docs/x.md:3", "решение `docs/x.md:3` вне docs/adr/ и specs/"),
                ("Specs/043-x/checklists/security.md", "Specs/043-x/checklists/security.md:3", "вне docs/adr/ и specs/"),
                ("docs/x.md", "specs/../docs/x.md:3", "решение `docs/x.md:3` вне docs/adr/ и specs/"))):
            with self.subTest(decided=decided):
                self.decision(path)
                self.assert_kept(self.run_with({"decided": decided}), note)

    def test_symlink_is_not_a_carrier(self):
        self.decision("docs/real.md")
        (self.repo.path / "specs").mkdir()
        os.symlink("../docs/real.md", self.repo.path / "specs/link.md")
        git(self.repo.path, "add", "-A")
        git(self.repo.path, "commit", "-q", "-m", "docs: link")
        self.assert_kept(self.run_with({"decided": "specs/link.md:3"}), "(не обычный файл)")

    def test_decision_absent_from_head(self):
        self.decision()
        self.assert_kept(self.run_with({"decided": "specs/043-x/nope.md:3"}), "решение `specs/043-x/nope.md:3` не в HEAD")

    def test_dirty_decision_does_not_count(self):
        for staged in self.cases((False, True)):
            with self.subTest(staged=staged):
                self.decision()
                (self.repo.path / self.DECISION).write_text(self.TEXT + "- правка\n")
                if staged:
                    git(self.repo.path, "add", self.DECISION)
                self.assert_kept(self.run_with(), "не закоммичено: файл изменён в рабочем дереве")

    def test_line_past_the_end(self):
        self.decision()
        self.assert_kept(self.run_with({"decided": f"{self.DECISION}:9"}), "за концом файла: в HEAD 4 строк")

    def test_fix_loop_cannot_write_the_decision(self):
        for subject in self.cases(("fix(x): waive the CHK017 test [plan: review]", "fix(review): address findings",
                                   "feat(x): step work [plan: S2]")):
            with self.subTest(subject=subject):
                self.decision(subject=subject)
                self.assert_kept(self.run_with(), "записал цикл исправлений: commit ")
                self.assertIn(f"«{subject}»", hyp_line(self.repo.report(), "H1"))

    def test_unconfirmed_decision_keeps_the_row(self):
        for value in self.cases((None, False, "true")):
            with self.subTest(decision_confirmed=value):
                self.decision()
                self.assert_kept(self.run_with(verdict_kw={"decision_confirmed": value}),
                                 f"checker не подтвердил решение `{self.DECISION}:3`")

    def test_test_citation_closes_without_decision_note(self):
        self.decision()
        p = self.run_with({"decided": "docs/x.md:3"}, {"evidence": "tests/Feature/PathTest.php:12 проходит путь"})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("High 0", p.stdout)
        line = hyp_line(self.repo.report(), "H1")
        self.assertIn("🟢 CLEAN", line)
        self.assertNotIn("решение `", line)

    # ---- US3: a decision changes no other transition

    def outcome(self, hyp_kw=None, verdict_kw=None, checker=None, skeptic=None, decided=True):
        """(stdout counts, table, «Гипотезы» line) of one render, with the valid decision named or not."""
        self.decision()
        kw = dict(hyp_kw or {}, **({} if decided else {"decided": None}))
        p = self.run_with(kw, verdict_kw, checker, skeptic)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        md = self.repo.report()
        return p.stdout.splitlines()[2], table_of(md), hyp_line(md, "H1")

    def assert_unchanged(self, **kw):
        with_decision = self.outcome(**kw)
        self.repo.cleanup()
        self.repo = Repo(self.python)
        self.assertEqual(with_decision, self.outcome(decided=False, **kw))
        self.assertNotIn("решение `", with_decision[2])
        return with_decision

    def test_broken_is_untouched(self):
        broken = {"verdict": "BROKEN", "evidence": f"{self.DECISION}:3 остаток", "finding": self.finding()}
        for sk in self.cases(("CONFIRMED", "REFUTED")):
            with self.subTest(skeptic=sk):
                counts, table, _ = self.assert_unchanged(
                    verdict_kw=broken, skeptic=[{"target": "H1", "verdict": sk, "evidence": f"{self.DECISION}:3"}])
                self.assertIn("High 1", counts)
                self.assertIn("[disputed]" if sk == "REFUTED" else "[fix-broken]", table)

    def test_inconclusive_unchecked_and_uncited_keep_the_row(self):
        for case in self.cases(({"verdict_kw": {"verdict": "INCONCLUSIVE", "evidence": "не ясно"}},
                                {"checker": []},
                                {"verdict_kw": {"evidence": "решение автора есть"}})):
            with self.subTest(case=case):
                counts, table, _ = self.assert_unchanged(**case)
                self.assertIn("High 1", counts)
                self.assertIn("[fix-unconfirmed]", table)

    def test_non_security_fix_closes_on_the_two_keys(self):
        counts, _, line = self.assert_unchanged(hyp_kw={"security": False})
        self.assertIn("High 0", counts)
        self.assertIn("без пути исполнения: Notes в security.md (reader + checker)", line)

    def test_security_hypothesis_that_is_not_a_fix_ignores_the_field(self):
        for source in self.cases(("spec:FR-1", "diff", "code-review:CR1")):
            with self.subTest(source=source):
                counts, _, line = self.assert_unchanged(hyp_kw={"source": source, "agreed": source.startswith("spec:")})
                self.assertIn("High 0", counts)
                self.assertIn("🟢 CLEAN", line)

    def test_git_failure_does_not_refuse(self):
        paths = types.SimpleNamespace(top=self.repo.path, rel=lambda p: p)
        h = {"fix": True, "security": True, "runtime": False, "artifact": "a", "decided": f"{self.DECISION}:3"}
        with unittest.mock.patch.object(rr.subprocess, "run", side_effect=OSError("no git")):
            closed, note = rr.author_decision(h, {"runtime": False, "decision_confirmed": True}, paths)
        self.assertFalse(closed)
        self.assertIn("не в HEAD", note)


@unittest.skipUnless(old_python_available(), f"{OLD_PYTHON} ниже 3.13 не найден")
class AuthorDecisionOldPythonTest(AuthorDecisionTest):
    """The decision path gives the same verdicts when render runs on the system Python 3.9 (ADR-012)."""

    python = OLD_PYTHON


# ------------------------------------------------------------------ US3 honest report (T022, T023)

class RefusalTest(Base):
    def assert_refused(self, p, code, needle):
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        self.assertIn(rr.RENDER_REFUSED, p.stderr)
        self.assertIn(".review2-run", p.stderr)
        self.assertIn(needle, p.stderr)
        self.assertFalse((self.repo.path / REPORT).exists())

    def test_candidate_without_disposition(self):
        self.assert_refused(self.quick([cand()], dispositions={}), 3, "нет судьбы")

    def test_candidate_with_two_dispositions(self):
        self.assert_refused(self.quick([cand()], dispositions={"reader-1:C1": ["table", "not_a_problem"]}), 3, "больше одной")

    def test_high_without_three_fields(self):
        p = self.quick([cand("C1", "High")], skeptic=[{"target": "reader-1:C1", "verdict": "CONFIRMED", "evidence": "x"}])
        self.assert_refused(p, 3, "conditions")

    def test_high_in_table_without_skeptic(self):
        self.assert_refused(self.quick([cand("C1", "High", **THREE)]), 3, "без скептика")

    def test_refuted_must_leave_the_table(self):
        p = self.quick([cand("C1", "High", **THREE)], skeptic=[{"target": "reader-1:C1", "verdict": "REFUTED", "evidence": "x"}])
        self.assert_refused(p, 3, "not_a_problem")

    def test_head_moved(self):
        r = self.repo
        r.init()
        before = git(r.path, "rev-parse", "HEAD")
        r.envelope("reader-1", reader_env([cand()]))
        r.decisions({"roles": [READER], "dispositions": {"reader-1:C1": "table"}})
        after = r.commit("moved")
        p = r.run("render")
        self.assert_refused(p, 4, before)
        self.assertIn(after, p.stderr)


class HonestReportTest(Base):
    def test_refuted_goes_to_not_a_problem(self):
        p = self.quick([cand("C1", "High", **THREE)], skeptic=[{"target": "reader-1:C1", "verdict": "REFUTED", "evidence": "guard at app/A.php:2"}],
                       dispositions={"reader-1:C1": "not_a_problem"},
                       decisions=[{"what": "нет аудита", "why": "решено", "ref": "ADR-172"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        np_ = md.split(f"## {rr.SEC_NOT_A_PROBLEM}")[1].split("##")[0]
        self.assertIn("Скептик: guard at app/A.php:2", np_)
        self.assertIn("ADR-172", np_)
        self.assertNotIn("issue C1", md.split(f"## {rr.SEC_SUMMARY}")[1].split("##")[0])
        self.assertIn(f"1 refuted (1 — в «{rr.SEC_NOT_A_PROBLEM}»)", md)

    def test_not_a_problem_without_skeptic_has_no_empty_skeptic_line(self):
        p = self.quick([cand("C1")], dispositions={"reader-1:C1": "not_a_problem"})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("Скептик: \n", self.repo.report())

    def test_coverage_blocks_and_convergence_line(self):
        p = self.quick([cand()])
        self.assertEqual(p.returncode, 0, p.stderr)
        cov = self.repo.report().split(f"## {rr.SEC_COVERAGE}")[1].split("##")[0]
        for s in ("Прозвонено и пусто", "Нашли и опровергли", "Не запускались", "Не покрыто", "Непроверенные гипотезы", rr.NOT_CONVERGED):
            self.assertIn(s, cov)

    def test_dirty_scope_header(self):
        r = self.repo
        p = r.run("init", "--mode", "quick", "--scope", "uncommitted", "--report", REPORT)
        self.assertEqual(p.returncode, 0, p.stderr)
        r.envelope("reader-1", reader_env([cand()]), fenced=True)
        r.decisions({"roles": [READER], "dispositions": {"reader-1:C1": "table"}})
        self.assertEqual(r.run("render").returncode, 0)
        self.assertIn("+ незакоммиченные изменения", r.report())

    def test_skeptic_replacement_finding_reaches_the_table(self):
        r = self.repo
        r.init()
        r.envelope("reader-1", reader_env([cand("C1", "High", **THREE)]))
        r.envelope("skeptic-1", {"verdicts": [{"target": "reader-1:C1", "verdict": "REFUTED", "evidence": "guard at app/A.php:2"}],
                                 "findings": [cand("S1", "High", issue="настоящий дефект рядом", **THREE)]})
        r.decisions({"roles": [READER, SKEPTIC], "dispositions": {"reader-1:C1": "not_a_problem", "skeptic-1:S1": "table"}})
        p = r.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        md = r.report()
        self.assertIn("настоящий дефект рядом", md.split(f"## {rr.SEC_SUMMARY}")[1].split("##")[0])
        self.assertIn("Из опровержения скептика: 1.", md)

    def test_skeptic_replacement_needs_a_disposition(self):
        r = self.repo
        r.init()
        r.envelope("reader-1", reader_env([cand("C1", "High", **THREE)]))
        r.envelope("skeptic-1", {"verdicts": [{"target": "reader-1:C1", "verdict": "REFUTED", "evidence": "x"}],
                                 "findings": [cand("S1", "High", **THREE)]})
        r.decisions({"roles": [READER, SKEPTIC], "dispositions": {"reader-1:C1": "not_a_problem"}})
        p = r.run("render")
        self.assertEqual(p.returncode, 3)
        self.assertIn("skeptic-1:S1 нет судьбы", p.stderr)

    def test_counts_reconcile_in_sanity(self):
        p = self.quick([cand("C1"), cand("C2")], dispositions={"reader-1:C1": "table", "reader-1:C2": "eliminated_by_author"})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Счёт: 2 кандидатов = 1 table + 1 eliminated_by_author.", self.repo.report())

    def test_unanswered_question_does_not_eliminate_a_finding(self):
        flags = {"reader-1:C1": ["unconfirmed-by-author"]}
        p = self.quick([cand("C1")], dispositions={"reader-1:C1": "eliminated_by_author"}, flags=flags)
        self.assertEqual(p.returncode, 3)
        self.assertIn("reader-1:C1: автор не ответил", p.stderr)

    def test_medium_with_an_unanswered_question_stays_in_the_table(self):
        p = self.quick([cand("C1")], flags={"reader-1:C1": ["unconfirmed-by-author"]})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("issue C1 unconfirmed by author", table_of(self.repo.report()))


def sanity_line(md, prefix):
    return next(l for l in md.splitlines() if l.startswith(prefix))


class ReportConsistencyTest(Base):
    """The Sanity Check and «Покрытие» count the same records the table and the sections print."""

    EVIDENCE = "app/Gate.php:12 канал проверяется в момент резолва"

    def mixed(self):
        """Shape of the 2026-10-02 TASK-1745 report: reader rows, a [fix-unconfirmed] row, a refuted security BROKEN."""
        broken = dict(issue="агент отдаёт L2 в обход словаря", fix="закрыть", severity="Low", sites=["app/Tool.php:5"], **THREE)
        return self.quick([cand("C1"), cand("C2", "Low")],
                          hypotheses=[hyp("H1", source="prev-claim", recheck="php artisan test --filter=GateTest"),
                                      hyp("H2", source="spec:FR-024", security=True)],
                          checker=[{"id": "H1", "verdict": "CLEAN", "evidence": self.EVIDENCE},
                                   {"id": "H2", "verdict": "BROKEN", "evidence": "app/Tool.php:5", "finding": broken}],
                          skeptic=[{"target": "H2", "verdict": "REFUTED", "evidence": "app/Vocab.php:9 закрыто выше"}])

    def test_count_line_adds_hypothesis_rows_up_to_the_table(self):
        p = self.mixed()
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        rows = [l for l in table_of(md).splitlines() if l.startswith("| ") and l.split("|")[1].strip().isdigit()]
        self.assertEqual(len(rows), 4)
        self.assertEqual(sanity_line(md, "Счёт:"),
                         f"Счёт: 2 кандидатов = 2 table; строк «{rr.SEC_SUMMARY}»: 4 = 2 table + 2 из гипотез.")

    def test_count_line_without_candidates_has_no_dangling_sum(self):
        p = self.quick()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(sanity_line(self.repo.report(), "Счёт:"), "Счёт: 0 кандидатов.")

    def test_refuted_hypothesis_never_points_at_a_missing_section(self):
        p = self.mixed()
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        self.assertNotIn(f"## {rr.SEC_NOT_A_PROBLEM}", md)
        self.assertNotIn(f"«{rr.SEC_NOT_A_PROBLEM}»", md)
        self.assertEqual(sanity_line(md, "Верификация:"),
                         f"Верификация: 0 confirmed, 1 refuted (гипотезы: 1 — в «{rr.SEC_HYPOTHESES}»), 0 unverifiable.")

    def test_refuted_hypothesis_is_listed_as_found_and_refuted(self):
        p = self.mixed()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("- **Нашли и опровергли:** гипотезы H2\n", self.repo.report())

    def test_refuted_finding_and_hypothesis_name_each_destination(self):
        broken = dict(issue="x", fix="y", severity="Medium", sites=["app/A.php:1"], **THREE)
        p = self.quick([cand("C1", "High", **THREE)], hypotheses=[hyp("H1")],
                       checker=[{"id": "H1", "verdict": "BROKEN", "evidence": "app/A.php:1", "finding": broken}],
                       skeptic=[{"target": "reader-1:C1", "verdict": "REFUTED", "evidence": "app/A.php:2"},
                                {"target": "H1", "verdict": "REFUTED", "evidence": "app/A.php:3"}],
                       dispositions={"reader-1:C1": "not_a_problem"})
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        self.assertIn(f"## {rr.SEC_NOT_A_PROBLEM}", md)
        self.assertEqual(sanity_line(md, "Верификация:"),
                         f"Верификация: 0 confirmed, 2 refuted (1 — в «{rr.SEC_NOT_A_PROBLEM}», "
                         f"гипотезы: 1 — в «{rr.SEC_HYPOTHESES}»), 0 unverifiable.")
        self.assertIn("- **Нашли и опровергли:** `reader` (1); гипотезы H1\n", md)

    def test_lone_refuted_plain_hypothesis_is_still_a_verification(self):
        broken = dict(issue="x", fix="y", severity="High", sites=["app/A.php:1"], **THREE)
        p = self.quick(hypotheses=[hyp("H1")],
                       checker=[{"id": "H1", "verdict": "BROKEN", "evidence": "app/A.php:1", "finding": broken}],
                       skeptic=[{"target": "H1", "verdict": "REFUTED", "evidence": "app/A.php:3"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(sanity_line(self.repo.report(), "Верификация:"),
                         f"Верификация: 0 confirmed, 1 refuted (гипотезы: 1 — в «{rr.SEC_HYPOTHESES}»), 0 unverifiable.")

    def test_fix_unconfirmed_row_does_not_repeat_the_checker_evidence(self):
        p = self.mixed()
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        self.assertEqual(md.count(self.EVIDENCE), 1)
        self.assertIn(self.EVIDENCE, hyp_line(md, "H1"))
        self.assertIn(f"**Почему не ловят тесты.** Нет теста, который проходит путь исполнения; "
                      f"проверка — в «{rr.SEC_HYPOTHESES}», H1", md)

    def test_critical_fields_open_with_a_capital(self):
        p = self.mixed()
        self.assertEqual(p.returncode, 0, p.stderr)
        crit = self.repo.report().split(f"## {rr.SEC_CRITICAL}")[1].split("\n## ")[0]
        for s in ("**Условия.** Дефект из источника", "**Почему не ловят тесты.** Нет теста",
                  "**Исправление.** Regression-тест", ". Исправление не подтверждено исполнением"):
            self.assertIn(s, crit)
        self.assertIn(f"[fix-unconfirmed] {rr.FIX_UNCONFIRMED_ISSUE}", table_of(self.repo.report()))


# ------------------------------------------------------------------ US4 routing (T027)

ROLE_SPEC = json.loads(rr.ROLES_PATH.read_text())["roles"]
DEEP_ROLES = [n for n, s in ROLE_SPEC.items() if "deep" in s["modes"] and not s.get("optional")]


def deep_roles(**override):
    spec = ROLE_SPEC
    out = []
    for name in DEEP_ROLES:
        if name in override:
            out.append(override[name])
            continue
        s = spec[name]
        out.append({"role": name, "status": "dispatched", "dispatches": [dispatch(s["floor"], s["profile"])]})
    return out


class RoutingTest(Base):
    def deep(self, roles, findings=None, dispositions=None):
        r = self.repo
        r.init("deep")
        r.envelope("extractor-1", {"hypotheses": [], "test_roots": ["tests"]})
        if findings:
            r.envelope("bug-hunter-1", {"findings": findings})
        r.decisions({"roles": roles, "dispositions": dispositions or {}, "coverage_line": "deep"})
        return r.run("render")

    def test_shard_groups_by_module_and_respects_size(self):
        files = [f"app/Http/C{i}.php" for i in range(10)] + ["routes/api.php", "bootstrap/app.php"]
        shards = rr.shard_files(files, 8)
        self.assertEqual([len(s) for s in shards], [8, 4])
        self.assertEqual(shards[0][0], "app/Http/C0.php")
        self.assertEqual(rr.shard_files(files, None), [sorted(files, key=lambda f: (rr.module_of(f), f))])

    def test_groups_grow_past_max_groups(self):
        files = [f"app/M{i % 7}/F{i}.php" for i in range(120)]
        self.assertEqual([len(s) for s in rr.shard_files(files, 20, 5)], [24] * 5)
        self.assertEqual(len(rr.shard_files(files[:90], 20, 5)), 5)

    def test_deep_has_the_twelve_finders(self):
        finders = [n for n in DEEP_ROLES if n != "extractor"]
        self.assertEqual(len(finders), 12)
        # code-review is a Claude Code built-in skill, not an agent of ours (ADR-031).
        self.assertTrue(all(ROLE_SPEC[n]["profile"] == "reviewer" for n in ROLE_SPEC if n != "code-review"))
        self.assertEqual(ROLE_SPEC["code-review"]["profile"], "builtin")

    def test_shard_cli_uses_role_size(self):
        lst = self.repo.path / "files.txt"
        lst.write_text("\n".join(f"app/X/F{i}.php" for i in range(25)))
        out = json.loads(self.repo.run("shard", "--role", "blast-radius", "--files-from", str(lst)).stdout)
        self.assertEqual([len(s["files"]) for s in out], [20, 5])

    def test_full_deep_passes(self):
        p = self.deep(deep_roles())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn(rr.TABLE_FULL, self.repo.report())

    def test_missing_role_record(self):
        roles = [r for r in deep_roles() if r["role"] != "test-coverage"]
        p = self.deep(roles)
        self.assertEqual(p.returncode, 3)
        self.assertIn("без записи: test-coverage", p.stderr)

    def test_floor_rule_skips_are_valid(self):
        reduced = {"bug-hunter", "security", "blast-radius", "knowledge", "extractor"}
        roles = [r if r["role"] in reduced else {"role": r["role"], "status": "skipped", "reason": "floor rule: 2 файла / 30 строк"}
                 for r in deep_roles()]
        p = self.deep(roles)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("`architecture` — floor rule", self.repo.report())

    def test_skip_without_reason(self):
        p = self.deep(deep_roles(**{"test-coverage": {"role": "test-coverage", "status": "skipped", "reason": " "}}))
        self.assertEqual(p.returncode, 3)
        self.assertIn("без причины", p.stderr)

    def test_checker_below_floor(self):
        r = self.repo
        r.init("deep")
        r.envelope("extractor-1", {"hypotheses": [hyp()], "test_roots": ["tests"]})
        r.envelope("checker-1", {"verdicts": [{"id": "H1", "verdict": "CLEAN", "evidence": "a.php:1"}]})
        r.decisions({"roles": deep_roles() + [{"role": "checker", "status": "dispatched", "dispatches": [dispatch("sonnet")]}]})
        p = r.run("render")
        self.assertEqual(p.returncode, 3)
        self.assertIn("ниже пола opus", p.stderr)

    def test_wrong_profile(self):
        p = self.deep(deep_roles(security={"role": "security", "status": "dispatched", "dispatches": [dispatch("sonnet", "general-purpose")]}))
        self.assertEqual(p.returncode, 3)
        self.assertIn("профиль", p.stderr)

    def test_skipped_role_and_dead_agent_in_coverage(self):
        roles = deep_roles(**{
            "test-coverage": {"role": "test-coverage", "status": "skipped", "reason": "в diff нет исполняемого кода", "files": ["docs/a.md"]},
            "bug-hunter": {"role": "bug-hunter", "status": "dispatched", "dispatches": [dispatch("sonnet", "reviewer", returned=False, files=["app/B.php"])]},
        })
        p = self.deep(roles)
        self.assertEqual(p.returncode, 0, p.stderr)
        cov = self.repo.report().split(f"## {rr.SEC_COVERAGE}")[1].split("##")[0]
        self.assertIn("`test-coverage` — в diff нет исполняемого кода (файлы: docs/a.md)", cov)
        self.assertIn("агент не ответил — app/B.php", cov)

    def coverage_with(self, uncovered):
        r = self.repo
        r.init("deep")
        r.envelope("extractor-1", {"hypotheses": [], "test_roots": ["tests"]})
        r.envelope("bug-hunter-1", {"findings": [], "uncovered": []})
        r.envelope("bug-hunter-2", {"findings": [], "uncovered": uncovered})
        r.envelope("performance-1", {"findings": [], "uncovered": []})
        r.decisions({"roles": deep_roles(**{"bug-hunter": {"role": "bug-hunter", "status": "dispatched", "dispatches": [
            dispatch(), dispatch(shard=2, files=["app/B.php", "app/C.php"])]}}), "dispositions": {}, "coverage_line": "deep"})
        p = r.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        cov = r.report().split(f"## {rr.SEC_COVERAGE}")[1].split("##")[0]
        return {l.split(":**")[0][4:]: l for l in cov.splitlines() if l.startswith("- **")}

    def test_incomplete_group_is_named_under_not_covered(self):
        cov = self.coverage_with(["app/C.php — не дочитан", "регрессии по git blame"])
        self.assertIn("`bug-hunter` шард 2: прочитано не всё — app/C.php — не дочитан, регрессии по git blame", cov["Не покрыто"])
        self.assertNotIn("`bug-hunter` шард 1", cov["Не покрыто"])
        self.assertNotIn("`bug-hunter`", cov["Прозвонено и пусто"])
        self.assertIn("`performance`", cov["Прозвонено и пусто"])

    def test_uncovered_as_a_bare_string_is_not_split_into_letters(self):
        self.assertIn("прочитано не всё — app/C.php", self.coverage_with("app/C.php")["Не покрыто"])

    def test_empty_uncovered_leaves_the_coverage_as_before(self):
        cov = self.coverage_with([])
        self.assertEqual(cov["Не покрыто"], "- **Не покрыто:** нет")
        self.assertIn("`bug-hunter`", cov["Прозвонено и пусто"])

    def test_deep_threshold_and_confidence(self):
        f = dict(cand("B1", "Medium"), confidence=70)
        p = self.deep(deep_roles(), [f], {"bug-hunter-1:B1": "table"})
        self.assertEqual(p.returncode, 3)
        self.assertIn("ниже порога Medium", p.stderr)

    def test_final_debate_findings_leave_the_table(self):
        r = self.repo
        r.init("final")
        r.envelope("F3-1", {"findings": [dict(cand("A1"), confidence=90)]})
        r.envelope("F4-1", {"findings": [dict(cand("B1"), confidence=90)]})
        roles = [{"role": n, "status": "dispatched", "dispatches": [dispatch()]} for n in ("F1", "F2", "F3", "F4", "F5", "F6", "F7")]
        r.decisions({"roles": roles, "dispositions": {"F3-1:A1": "debate", "F4-1:B1": "debate"},
                     "debate": [{"area": "app/A.php", "f3": "нужен seam", "f4": "лишний слой", "question": "есть ли второй вызов?"}]})
        p = r.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        md = r.report()
        self.assertNotIn("issue A1", md.split(f"## {rr.SEC_SUMMARY}")[1].split("##")[0])
        self.assertIn("есть ли второй вызов?", md.split(f"## {rr.SEC_DEBATE}")[1])
        self.assertIn("2 debate", md)

    def test_role_sections(self):
        r = self.repo
        r.init("deep")
        r.envelope("extractor-1", {"hypotheses": [], "test_roots": ["tests"]})
        r.envelope("bug-hunter-1", {"findings": [dict(cand("B1"), confidence=90)]})
        r.envelope("blast-radius-1", {"findings": [dict(cand("R1", "Low"), confidence=90)]})
        r.envelope("silent-failure-1", {"findings": [dict(cand("S1"), confidence=90)]})
        r.envelope("security-1", {"findings": [dict(cand("X1", "Low"), confidence=90)]})
        r.decisions({"roles": deep_roles(), "dispositions": {
            "bug-hunter-1:B1": "table", "blast-radius-1:R1": "table", "silent-failure-1:S1": "table", "security-1:X1": "table"}})
        p = r.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        md = r.report()
        self.assertIn("issue B1", md.split(f"## {rr.SEC_IMPROVEMENTS}")[1].split("##")[0])
        self.assertIn("issue R1", md.split("## Волновой эффект (вне diff)")[1].split("##")[0])
        self.assertIn("issue S1", md.split("## Тихие ошибки")[1].split("##")[0])
        self.assertIn("[security] issue X1", md.split(f"## {rr.SEC_SUMMARY}")[1].split("##")[0])


# ------------------------------------------------------------------ the confidence table

class ConfidenceTableTest(Base):
    """render applies the bars itself; the session gives fates only to what clears them."""

    ROLE = {"deep": "bug-hunter", "final": "F1"}

    def run_mode(self, findings, dispositions=None, mode="deep", skeptic=None, role=None, **dec):
        r, role = self.repo, role or self.ROLE[mode]
        r.init(mode)
        r.envelope(f"{role}-1", {"findings": findings})
        if mode == "deep":
            r.envelope("extractor-1", {"hypotheses": [], "test_roots": ["tests"]})
            roles = deep_roles()
        else:
            roles = [{"role": n, "status": "dispatched", "dispatches": [dispatch()]} for n in ("F1", "F2", "F3", "F4", "F5", "F6", "F7")]
        if skeptic:
            r.envelope("skeptic-1", {"verdicts": [dict({"target": f"{role}-1:B1", "evidence": "x"}, **skeptic)]})
            roles.append(SKEPTIC)
        r.decisions(dict({"roles": roles, "dispositions": {f"{role}-1:{k}": v for k, v in (dispositions or {}).items()}}, **dec))
        return r.run("render")

    def cut_block(self):
        cov = self.repo.report().split(f"## {rr.SEC_COVERAGE}")[1].split("\n## ")[0].splitlines()
        i = next(n for n, l in enumerate(cov) if l.startswith("- **Срезано порогом confidence:**"))
        return [cov[i]] + [l for l in cov[i + 1:] if l.startswith("  - ")]

    def test_each_bar_of_both_modes(self):
        bars = {"deep": (("Critical", 50), ("High", 65), ("Medium", 75), ("Low", 75)),
                "final": (("Critical", 60), ("High", 70), ("Medium", 80), ("Low", 85))}
        for mode, rows in bars.items():
            for sev, bar in rows:
                self.assertTrue(rr.under_bar(mode, sev, bar - 1), (mode, sev))
                self.assertFalse(rr.under_bar(mode, sev, bar), (mode, sev))
        self.assertFalse(rr.under_bar("quick", "Low", 1))

    def test_render_cuts_a_finding_without_a_fate(self):
        for mode, below in (("deep", 74), ("final", 79)):
            with self.subTest(mode=mode):
                p = self.run_mode([dict(cand("B1"), confidence=below), dict(cand("B2"), confidence=90)], {"B2": "table"}, mode)
                self.assertEqual(p.returncode, 0, p.stderr)
                md = self.repo.report()
                self.assertNotIn("issue B1", table_of(md))
                self.assertIn("issue B2", table_of(md))
                self.assertIn("1 table + 1 below_threshold", md)
                self.assertEqual(self.cut_block(), ["- **Срезано порогом confidence:** 1", f"  - `app/A.php`: **Medium {below}** :3 — issue B1"])

    def test_finding_above_the_bar_still_needs_a_fate(self):
        p = self.run_mode([dict(cand("B1"), confidence=75)])
        self.assertEqual(p.returncode, 3)
        self.assertIn("у кандидата bug-hunter-1:B1 нет судьбы", p.stderr)

    def test_below_threshold_by_hand_above_the_bar_is_refused(self):
        p = self.run_mode([dict(cand("B1"), confidence=75)], {"B1": "below_threshold"})
        self.assertEqual(p.returncode, 3)
        self.assertIn("confidence 75 не ниже порога Medium", p.stderr)

    def test_below_threshold_by_hand_without_a_number_is_refused(self):
        p = self.run_mode([cand("B1")], {"B1": "below_threshold"})
        self.assertEqual(p.returncode, 3)
        self.assertIn("без confidence порог не применяется", p.stderr)

    def test_confidence_that_is_not_a_number_is_a_refusal_not_a_traceback(self):
        p = self.run_mode([dict(cand("B1"), confidence="высокая")], {"B1": "table"})
        self.assertEqual(p.returncode, 3)
        self.assertIn("confidence 'высокая' не число", p.stderr)

    def test_unverifiable_high_is_cut_and_says_why(self):
        for mode in ("deep", "final"):
            with self.subTest(mode=mode):
                p = self.run_mode([dict(cand("B1", "High", **THREE), confidence=95)], mode=mode, skeptic={"verdict": "UNVERIFIABLE"})
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertIn("**High 60** :3 (скептик: UNVERIFIABLE) — issue B1", self.cut_block()[1])

    def test_unverifiable_critical_stays_in_both_modes(self):
        for mode in ("deep", "final"):
            with self.subTest(mode=mode):
                p = self.run_mode([dict(cand("B1", "Critical", **THREE), confidence=95)], {"B1": "table"}, mode, {"verdict": "UNVERIFIABLE"})
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertIn("[unverified] issue B1", table_of(self.repo.report()))
                self.assertEqual(self.cut_block(), ["- **Срезано порогом confidence:** нет"])

    def test_refuted_finding_under_the_bar_keeps_the_skeptics_evidence(self):
        p = self.run_mode([dict(cand("B1", "High", **THREE), confidence=40)], skeptic={"verdict": "REFUTED"})
        self.assertEqual(p.returncode, 3)
        self.assertIn("не not_a_problem", p.stderr)

    UNANSWERED = {"flags": {"F1-1:B1": ["unconfirmed-by-author"]}}

    def test_unanswered_question_does_not_drop_a_finding_at_its_bar(self):
        for conf in (70, 95):
            with self.subTest(confidence=conf):
                p = self.run_mode([dict(cand("B1", "High", **THREE), confidence=conf)], {"B1": "table"}, "final",
                                  {"verdict": "CONFIRMED"}, **self.UNANSWERED)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertIn("unconfirmed by author | F1 | 69 | High", table_of(self.repo.report()))

    def test_unanswered_question_does_not_rescue_a_finding_under_its_bar(self):
        p = self.run_mode([dict(cand("B1", "High", **THREE), confidence=66)], mode="final", **self.UNANSWERED)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("**High 66** :3 — issue B1", self.cut_block()[1])

    def test_unverifiable_cuts_an_unanswered_high_like_any_other(self):
        p = self.run_mode([dict(cand("B1", "High", **THREE), confidence=95)], mode="final", skeptic={"verdict": "UNVERIFIABLE"}, **self.UNANSWERED)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("**High 60** :3 (скептик: UNVERIFIABLE)", self.cut_block()[1])

    def test_bar_and_row_take_the_highest_confidence_of_a_merge(self):
        for mode in ("deep", "final"):
            with self.subTest(mode=mode):
                role = self.ROLE[mode]
                p = self.run_mode([dict(cand("B1"), confidence=50), dict(cand("B2", "Low"), confidence=88), dict(cand("B3"), confidence=60)],
                                  {"B1": "table"}, mode, dedupe=[{"keep": f"{role}-1:B1", "merged": [f"{role}-1:B2", f"{role}-1:B3"]}])
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertIn(f"| {role} | 88 | Medium", table_of(self.repo.report()))

    def test_merge_whose_highest_number_is_under_the_bar_is_cut(self):
        p = self.run_mode([dict(cand("B1"), confidence=50), dict(cand("B2"), confidence=74)],
                          dedupe=[{"keep": "bug-hunter-1:B1", "merged": ["bug-hunter-1:B2"]}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.cut_block(), ["- **Срезано порогом confidence:** 1", "  - `app/A.php`: **Medium 74** :3 — issue B1"])

    def test_hypothesis_row_is_exempt(self):
        r = self.repo
        r.init("deep")
        r.envelope("extractor-1", {"hypotheses": [hyp()], "test_roots": ["tests"]})
        r.envelope("checker-1", {"verdicts": [{"id": "H1", "verdict": "BROKEN", "evidence": "app/A.php:3", "confidence": 10,
                                               "finding": dict(cand("x"), sites=["app/A.php:3"])}]})
        r.envelope("skeptic-1", {"verdicts": [{"target": "H1", "verdict": "CONFIRMED", "evidence": "x"}]})
        r.decisions({"roles": deep_roles() + [CHECKER, SKEPTIC], "dispositions": {}})
        p = r.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("issue x", table_of(r.report()))

    def test_twenty_cut_findings_stay_one_line_per_file_security_first(self):
        long = "Проверка прав выполняется после записи, поэтому `Guard::check()` видит уже изменённую строку и пропускает чужой заказ. Второе предложение."
        found = [dict(cand(f"B{i}", "Low"), file=f"app/F{i % 5}.php", confidence=30 + i, issue=f"{long} {i}") for i in range(19)]
        found.append(dict(cand("X1", "Low"), file="app/Z.php", confidence=10, security=True))
        p = self.run_mode(found)
        self.assertEqual(p.returncode, 0, p.stderr)
        head, *lines = self.cut_block()
        self.assertEqual((head, len(lines)), ("- **Срезано порогом confidence:** 20", 6))
        self.assertIn("`app/Z.php`: [security] **Low 10**", lines[0])
        for line in lines:
            self.assertEqual(line.count("`") % 2, 0, line)
            self.assertLessEqual(max(len(x) for x in line.split(" · ")), 130, line)

    def test_one_file_names_five_and_counts_the_rest(self):
        found = [dict(cand(f"B{i}"), confidence=60 + i) for i in range(5)] + [dict(cand(f"L{i}", "Low"), confidence=50) for i in range(2)]
        found.append(dict(cand("X1", "Low"), confidence=10, security=True))
        p = self.run_mode(found)
        self.assertEqual(p.returncode, 0, p.stderr)
        head, line = self.cut_block()
        self.assertTrue(head.startswith("- **Срезано порогом confidence:** 8"), head)
        self.assertTrue(line.startswith("  - `app/A.php`: [security] **Low 10** :3 — issue X1 · **Medium 64**"), line)
        self.assertTrue(line.endswith("issue B1 · ещё 3: Medium 1, Low 2"), line)
        record = json.loads((self.repo.path / REPORT).with_suffix(".json").read_text())
        self.assertEqual(sum(f["disposition"] == "below_threshold" for f in record["findings"]), 8)

    def test_exactly_five_in_a_file_are_all_named(self):
        self.assertEqual(self.run_mode([dict(cand(f"B{i}"), confidence=60) for i in range(5)]).returncode, 0)
        self.assertNotIn("ещё", self.cut_block()[1])

    def test_short_claim_ends_at_a_sentence_or_a_word(self):
        self.assertEqual(rr.short_claim("Кратко. Второе предложение уже длиннее сорока знаков. Третье."), "Кратко. Второе предложение уже длиннее сорока знаков")
        self.assertEqual(rr.short_claim("слово " * 14 + "`Очень::длинный` хвост"), " ".join(["слово"] * 13) + "…")

    def test_envelope_names_what_the_table_will_cut(self):
        self.repo.init("deep")
        src = self.repo.path / "a.output"
        src.write_text(json.dumps({"findings": [dict(cand("B1", "high"), confidence=64), dict(cand("B2", "High"), confidence=65)]}))
        p = self.repo.run("envelope", "--report", REPORT, "--name", "bug-hunter-1", "--from", str(src))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(p.stdout.strip().endswith("; ниже порога confidence: B1"), p.stdout)

    def test_quick_has_no_bar_and_no_line(self):
        p = self.quick([dict(cand("C1"), confidence=5)])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("Срезано порогом", self.repo.report())


@unittest.skipUnless(old_python_available(), f"{OLD_PYTHON} ниже 3.13 не найден")
class ConfidenceTableOldPythonTest(ConfidenceTableTest):
    python = OLD_PYTHON


# ------------------------------------------------------------------ final's self-check

class FinalSelfCheckTest(Base):
    def test_finding_dropped_before_the_skeptics_needs_none_and_is_counted(self):
        r = self.repo
        r.init("final")
        r.envelope("F3-1", {"findings": [dict(cand("A1", "High", **THREE), confidence=90), dict(cand("A2", "High", **THREE), confidence=90)]})
        r.envelope("skeptic-1", {"verdicts": [{"target": "F3-1:A2", "verdict": "CONFIRMED", "evidence": "x"}]})
        roles = [{"role": n, "status": "dispatched", "dispatches": [dispatch()]} for n in ("F1", "F2", "F3", "F4", "F5", "F6", "F7")]
        r.decisions({"roles": roles + [SKEPTIC], "dispositions": {"F3-1:A1": "hypothetical_future", "F3-1:A2": "table"}})
        p = r.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        md = r.report()
        self.assertNotIn("issue A1", table_of(md))
        self.assertIn("issue A2", table_of(md))
        self.assertIn("Отброшено как hypothetical-future: 1 findings.", md)
        self.assertIn("1 table + 1 hypothetical_future", md)


# ------------------------------------------------------------------ defects older than the diff

def old_bug(site="app/Old.php:42", issue="Пароль пишется в лог", why="утечка учётных данных"):
    return {"site": site, "issue": issue, "why": why}


class PreExistingTest(Base):
    def block(self):
        return self.repo.report().split(f"## {rr.SEC_PRE_EXISTING}\n")[1].split("\n## ")[0]

    def test_block_stands_after_coverage_and_outside_every_count(self):
        p = self.quick([cand("C1")], reader_kw={"pre_existing": [old_bug()]})
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        heads = re.findall(r"^## (.+)$", md, flags=re.M)
        self.assertEqual(heads[heads.index(rr.SEC_COVERAGE) + 1], rr.SEC_PRE_EXISTING)
        self.assertIn("скептик их не проверял", self.block())
        self.assertIn("- `app/Old.php:42` — Пароль пишется в лог. Почему серьёзно: утечка учётных данных.", self.block())
        self.assertNotIn("Old.php", table_of(md))
        self.assertIn("Счёт: 1 кандидатов = 1 table.", md)
        self.assertIn("Critical 0 · High 0 · Medium 1 · Low 0", p.stdout)
        self.assertIn(f"{rr.SEC_PRE_EXISTING}: 1 — ", p.stdout)

    def test_no_entries_no_block(self):
        for value in ({}, {"pre_existing": []}, {"pre_existing": None}):
            with self.subTest(value=value):
                p = self.quick([cand("C1")], reader_kw=value)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertNotIn(rr.SEC_PRE_EXISTING, self.repo.report() + p.stdout)
                self.assertNotIn("pre_existing", json.loads((self.repo.path / REPORT).with_suffix(".json").read_text()))

    def test_finders_and_checkers_are_merged_by_file_and_line(self):
        r = self.repo
        r.init("deep")
        r.envelope("extractor-1", {"hypotheses": [hyp()], "test_roots": ["tests"]})
        r.envelope("bug-hunter-1", {"findings": [], "pre_existing": [old_bug(), old_bug("app/Old.php:43", "Другая строка")]})
        r.envelope("security-1", {"findings": [], "pre_existing": [old_bug("./app/Old.php:42-44", "Тот же дефект")]})
        r.envelope("checker-1", {"verdicts": [{"id": "H1", "verdict": "CLEAN", "evidence": "app/A.php:3"}],
                                 "pre_existing": [old_bug("vendor/x/Y.php:7", "Из пути исполнения")]})
        r.decisions({"roles": deep_roles() + [CHECKER], "dispositions": {}})
        p = r.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(len(re.findall("^- ", self.block(), flags=re.M)), 3)
        self.assertNotIn("Тот же дефект", self.block())
        self.assertIn("Из пути исполнения", self.block())

    def test_three_per_agent_and_the_rest_is_counted(self):
        p = self.quick([cand("C1")], reader_kw={"pre_existing": [old_bug(f"app/Old.php:{n}", f"дефект {n}") for n in range(1, 6)]})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Дефект 3", self.block())
        self.assertNotIn("Дефект 4", self.block())
        self.assertIn("Ещё 2 сверх 3 на агента не показаны.", self.block())

    def test_entry_without_the_agreed_shape_is_not_lost(self):
        for value, shown in (("app/Old.php:42 — ключ в коде", "- `app/Old.php:42` — Ключ в коде."),
                             ([{"issue": "ключ в коде"}], "- место не названо — Ключ в коде.")):
            with self.subTest(value=value):
                p = self.quick([cand("C1")], reader_kw={"pre_existing": value})
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertIn(shown, self.block())

    def test_next_run_takes_no_fix_seed_from_it(self):
        self.assertEqual(self.quick([cand("C1")], reader_kw={"pre_existing": [old_bug()]}).returncode, 0)
        record = json.loads((self.repo.path / REPORT).with_suffix(".json").read_text())
        self.assertEqual([e["site"] for e in record["pre_existing"]], ["app/Old.php:42"])
        self.repo.init()
        run = json.loads((self.repo.run_dir / "run.json").read_text())
        self.assertIsNotNone(run["prev"])
        self.assertEqual(run["fix_seeds"], [])


@unittest.skipUnless(old_python_available(), f"{OLD_PYTHON} ниже 3.13 не найден")
class PreExistingOldPythonTest(PreExistingTest):
    python = OLD_PYTHON


# ------------------------------------------------------------------ ADR seeds by Affects

ADR_TEXT = ("# ADR-{n}: {title}\n\n- **Affects:** {globs}\n\n## Context\n\nWhy.\n\n"
            "## Decision\n\n{decision}\n\n## Consequences\n\n- **Rejected: other.** Because.\n")
# Below 3.13 init records adr_unavailable instead of selecting (test_old_python_skips_selection pins that path).
NEEDS_GLOB = unittest.skipUnless(sys.version_info >= (3, 13), "отбору ADR нужен glob Python 3.13+ (PurePosixPath.full_match)")


class AdrSeedTest(Base):
    def write(self, rel, text="x\n"):
        p = self.repo.path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def adr(self, n, globs, title="T", decision="Scrub before auth."):
        self.write(f"docs/adr/adr-{n}-x.md", ADR_TEXT.format(n=n, title=title, globs=globs, decision=decision))

    def init_with(self, paths, mode="quick", scope="branch"):
        p = subprocess.run([sys.executable, str(SCRIPT), "init", "--mode", mode, "--scope", scope,
                            "--report", REPORT, "--paths-from", "-"],
                           cwd=self.repo.path, input="\n".join(paths) + "\n", capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout), json.loads((self.repo.run_dir / "run.json").read_text())

    @NEEDS_GLOB
    def test_paths_from_writes_full_seeds_and_prints_ids(self):
        self.adr("001", "src/auth/**", title="Auth order")
        self.write("src/auth/guard.py")
        # A branch diff names files of HEAD; an uncommitted one here would read as deleted.
        git(self.repo.path, "add", "-A")
        git(self.repo.path, "commit", "-q", "-m", "guard")
        out, run = self.init_with(["src/auth/guard.py", "README.md"])
        self.assertEqual(out["adr_seeds"], [{"id": "ADR-001", "rank": 1}])
        seed = run["adr_seeds"][0]
        self.assertEqual((seed["id"], seed["globs"], seed["paths"], seed["decision"]),
                         ("ADR-001", ["src/auth/**"], ["src/auth/guard.py"], "Scrub before auth."))
        self.assertEqual(run["adr_unmarked"], 0)
        self.assertEqual(run["affects_drift"], [])
        self.assertNotIn("adr_unavailable", run)

    @NEEDS_GLOB
    def test_two_inits_give_the_same_seeds(self):
        self.adr("001", "src/**")
        self.adr("002", "src/auth/**")
        self.write("src/auth/guard.py")
        _, one = self.init_with(["src/auth/guard.py", "src/x.py"])
        _, two = self.init_with(["src/x.py", "src/auth/guard.py"])
        self.assertEqual(one["adr_seeds"], two["adr_seeds"])
        self.assertEqual([s["id"] for s in one["adr_seeds"]], ["ADR-002", "ADR-001"])

    def test_without_paths_from_nothing_is_selected(self):
        self.adr("001", "src/**")
        out = self.repo.init()
        run = json.loads((self.repo.run_dir / "run.json").read_text())
        self.assertEqual((run["adr_seeds"], run["affects_drift"], run["adr_unmarked"]), ([], [], None))
        self.assertEqual(out["adr_seeds"], [])
        self.repo.envelope("reader-1", reader_env())
        self.repo.decisions({"roles": [READER], "dispositions": {}})
        self.assertEqual(self.repo.run("render").returncode, 0)
        self.assertNotIn("ADR по путям", self.repo.report())

    @NEEDS_GLOB
    def test_unavailable_selection_does_not_stop_the_run(self):
        self.adr("001", "src/**")
        paths = self.repo.path / "paths.txt"
        paths.write_text("src/x.py\n")
        cwd = os.getcwd()
        os.chdir(self.repo.path)
        try:
            with unittest.mock.patch.object(rr, "ADR_AFFECTS", Path("/nonexistent/adr_affects.py")), \
                    unittest.mock.patch("sys.stdout", new_callable=io.StringIO):
                code = rr.main(["init", "--mode", "quick", "--scope", "branch", "--report", REPORT,
                                "--paths-from", str(paths)])
        finally:
            os.chdir(cwd)
        self.assertEqual(code, 0)
        run = json.loads((self.repo.run_dir / "run.json").read_text())
        self.assertEqual(run["adr_seeds"], [])
        self.assertIn("adr_affects.py", run["adr_unavailable"])
        self.repo.envelope("reader-1", reader_env())
        self.repo.decisions({"roles": [READER], "dispositions": {}})
        self.assertEqual(self.repo.run("render").returncode, 0)
        self.assertIn("**ADR по путям:** не выполнен —", self.repo.report())

    def init_in_process(self, *extra):
        cwd = os.getcwd()
        os.chdir(self.repo.path)
        try:
            with unittest.mock.patch("sys.stdout", new_callable=io.StringIO), \
                    unittest.mock.patch("sys.stderr", new_callable=io.StringIO):
                return rr.main(["init", "--mode", "quick", "--scope", "branch", "--report", REPORT, *extra])
        except SystemExit as e:
            return e.code
        finally:
            os.chdir(cwd)

    def test_any_failure_inside_selection_does_not_stop_the_run(self):
        self.adr("001", "src/**")
        paths = self.repo.path / "paths.txt"
        paths.write_text("src/x.py\n")
        broken = types.SimpleNamespace(path_list=str.split, load_corpus=lambda _: [], match=lambda *_: {}["matched"])
        with unittest.mock.patch.object(rr, "load_adr_affects", return_value=broken):
            self.assertEqual(self.init_in_process("--paths-from", str(paths)), 0)
        run = json.loads((self.repo.run_dir / "run.json").read_text())
        self.assertEqual(run["adr_seeds"], [])
        self.assertTrue(run["adr_unavailable"].startswith("KeyError"))

    def test_old_python_skips_selection(self):
        self.adr("001", "src/**")
        paths = self.repo.path / "paths.txt"
        paths.write_text("src/x.py\n")
        with unittest.mock.patch.object(rr.sys, "version_info", (3, 12, 0, "final", 0)):
            self.assertEqual(self.init_in_process("--paths-from", str(paths)), 0)
        run = json.loads((self.repo.run_dir / "run.json").read_text())
        self.assertIn("3.13+", run["adr_unavailable"])

    def test_unreadable_path_list_keeps_the_previous_run(self):
        self.repo.init()
        before = (self.repo.run_dir / "run.json").read_text()
        code = self.init_in_process("--paths-from", str(self.repo.path / "missing.txt"))
        self.assertEqual(code, rr.EXIT_INPUT)
        self.assertEqual((self.repo.run_dir / "run.json").read_text(), before)

    @NEEDS_GLOB
    def test_coverage_line_names_adrs_with_a_broken_affects_line(self):
        self.adr("001", "src/**")
        self.adr("002", "/abs/**")
        self.init_with(["src/x.py"])
        self.repo.envelope("reader-1", reader_env())
        self.repo.decisions({"roles": [READER], "dispositions": {}})
        p = self.repo.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("**ADR по путям:** 1 совпало, 0 проверено, 0 без Affects, 1 с ошибкой Affects: "
                      "`docs/adr/adr-002-x.md:3`", self.repo.report())

    @NEEDS_GLOB
    def test_coverage_line_counts_matched_checked_unmarked(self):
        self.adr("001", "src/**")
        self.adr("002", "lib/**")
        self.write("docs/adr/adr-003-x.md", "# ADR-003: Unmarked\n\n## Decision\n\nX.\n")
        self.init_with(["src/x.py", "lib/y.py"])
        hs = [hyp("H1", source="adr:ADR-001"), hyp("H2", source="adr:ADR-002")]
        self.repo.envelope("reader-1", reader_env(hypotheses=hs))
        self.repo.envelope("checker-1", {"verdicts": [{"id": "H1", "verdict": "CLEAN", "evidence": "a.php:1"}]})
        self.repo.decisions({"roles": [READER, CHECKER], "dispositions": {}})
        p = self.repo.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("**ADR по путям:** 2 совпало, 1 проверено, 1 без Affects", self.repo.report())

    @NEEDS_GLOB
    def test_final_mode_has_no_adr_coverage_line(self):
        self.adr("001", "src/**")
        _, run = self.init_with(["src/x.py"], mode="final")
        self.assertEqual([s["id"] for s in run["adr_seeds"]], ["ADR-001"])
        roles = [{"role": n, "status": "dispatched", "dispatches": [dispatch()]} for n in ("F1", "F2", "F3", "F4", "F5", "F6", "F7")]
        self.repo.decisions({"roles": roles, "dispositions": {}})
        p = self.repo.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("ADR по путям", self.repo.report())

    @NEEDS_GLOB
    def test_c_quoted_name_selects_its_adr(self):
        self.adr("001", "src/**")
        self.write('src/a"b.py')
        _, run = self.init_with(['"src/a\\"b.py"'])
        self.assertEqual(run["adr_seeds"][0]["paths"], ['src/a"b.py'])

    def init_bytes(self, data):
        return subprocess.run([sys.executable, str(SCRIPT), "init", "--mode", "quick", "--scope", "branch",
                               "--report", REPORT, "--paths-from", "-"], cwd=self.repo.path, input=data, capture_output=True)

    @NEEDS_GLOB
    def test_non_utf8_path_does_not_stop_init(self):
        self.adr("001", "src/**")
        p = self.init_bytes(b"src/\xff.py\n")
        self.assertEqual(p.returncode, 0, p.stderr.decode(errors="replace"))
        run = json.loads((self.repo.run_dir / "run.json").read_text())
        self.assertEqual(run["adr_seeds"], [])
        self.assertIn("UnicodeEncodeError", run["adr_unavailable"])

    @NEEDS_GLOB
    def test_non_utf8_path_file_does_not_stop_init(self):
        self.adr("001", "src/**")
        paths = self.repo.path / "paths.txt"
        paths.write_bytes(b"src/\xff.py\n")
        self.assertEqual(self.init_in_process("--paths-from", str(paths)), 0)
        self.assertIn("UnicodeEncodeError", json.loads((self.repo.run_dir / "run.json").read_text())["adr_unavailable"])

    def test_adr_share_of_the_cap_is_enforced(self):
        hs = [hyp(f"H{i}", source=f"adr:ADR-00{i}") for i in range(1, 5)]
        p = self.quick(hypotheses=hs, checker=[{"id": h["id"], "verdict": "CLEAN", "evidence": "a.php:1"} for h in hs])
        self.assertEqual(p.returncode, 3)
        self.assertIn("ADR-гипотез при доле 3", p.stderr)

    @NEEDS_GLOB
    def test_glob_killed_by_the_diff_lands_in_drift(self):
        self.adr("001", "old/** · src/**")
        self.adr("002", "gone/**")
        self.write("old/x.py")
        self.write("src/a.py")
        git(self.repo.path, "add", "-A")
        git(self.repo.path, "commit", "-q", "-m", "files")
        git(self.repo.path, "rm", "-q", "old/x.py")
        git(self.repo.path, "commit", "-q", "-m", "drop old")
        out, run = self.init_with(["old/x.py", "src/a.py"])
        self.assertEqual(run["affects_drift"], [{"id": "ADR-001", "file": "docs/adr/adr-001-x.md", "line": 3,
                                                 "glob": "old/**", "was": ["old/x.py"]}])
        self.assertEqual(out["affects_drift"], [{"id": "ADR-001", "glob": "old/**"}])
        self.repo.envelope("reader-1", reader_env())
        self.repo.decisions({"roles": [READER], "dispositions": {}})
        self.assertEqual(self.repo.run("render").returncode, 0)
        drift = self.repo.report().split(f"## {rr.SEC_DRIFT}")[1].split("\n## ")[0]
        self.assertIn("`docs/adr/adr-001-x.md:3` — glob `old/**` больше ни с чем не совпадает", drift)
        self.assertNotIn("gone/**", drift)

    def commit_old_and_src(self):
        self.adr("001", "old/** · src/**")
        self.write("old/x.py")
        self.write("src/a.py")
        git(self.repo.path, "add", "-A")
        git(self.repo.path, "commit", "-q", "-m", "files")

    @NEEDS_GLOB
    def test_uncommitted_drift_sees_a_plain_rm(self):
        self.commit_old_and_src()
        (self.repo.path / "old/x.py").unlink()
        _, run = self.init_with(["old/x.py"], scope="uncommitted")
        self.assertEqual([d["glob"] for d in run["affects_drift"]], ["old/**"])

    def test_branch_drift_compares_against_head_not_the_working_tree(self):
        self.commit_old_and_src()
        git(self.repo.path, "rm", "-q", "old/x.py")
        _, run = self.init_with(["src/a.py", "old/x.py"])
        self.assertEqual(run["affects_drift"], [], "old/x.py is still in HEAD; only the index lost it")


# ------------------------------------------------------------------ 014: built-in /code-review as a second finder

ESCALATION = "Одного прохода мало для этого diff — рекомендую /review2-full deep branch. Причина: тест."


class CodeReviewTest(Base):
    def cr_run(self, candidates=(), hypotheses=(), items=(), cr_hyps=(), checker=None, skeptic=None,
               cr_role=CR_ROLE, contract=True, init_extra=(), envelope=True, **dec):
        r = self.repo
        r.init("quick", *((("--code-review-contract",) if contract else ()) + tuple(init_extra)))
        r.envelope("reader-1", reader_env(candidates, hypotheses))
        if envelope:
            r.envelope("code-review-1", cr_env(items, cr_hyps))
        if checker is not None:
            r.envelope("checker-1", {"verdicts": checker})
        if skeptic is not None:
            r.envelope("skeptic-1", {"verdicts": skeptic})
        roles = [READER] + ([CHECKER] if hypotheses or cr_hyps else []) + ([SKEPTIC] if skeptic is not None else [])
        if cr_role is not None:
            roles.append(cr_role)
        dec.setdefault("escalation", ESCALATION)
        disp = {f"reader-1:{c['id']}": "table" for c in candidates}
        r.decisions(dict({"roles": roles, "dispositions": disp}, **dec))
        return r.run("render")

    def merged_and_hypothesis(self, **kw):
        return self.cr_run([cand("C1")], items=[cr_item(1, "app/A.php", 3), cr_item(2)], cr_hyps=[cr_hyp("H9", 2)],
                           checker=[{"id": "H9", "verdict": "CLEAN", "evidence": "app/B.php:7 guarded"}],
                           dedupe=[{"keep": "reader-1:C1", "merged": ["code-review-1:CR1"]}], **kw)

    # T004
    def test_init_records_explicit_prev_and_the_contract_flag(self):
        self.repo.init()
        run = json.loads((self.repo.run_dir / "run.json").read_text())
        self.assertNotIn("code_review_contract", run)
        self.repo.init("quick", "--code-review-contract", "--prev", str(V1))
        run = json.loads((self.repo.run_dir / "run.json").read_text())
        self.assertIs(run["code_review_contract"], True)
        self.assertIs(run["prev"]["explicit"], True)

    def test_discovered_prev_is_not_explicit(self):
        (self.repo.path / Path(REPORT).parent).mkdir(parents=True, exist_ok=True)
        shutil.copy(V1, self.repo.path / "docs/_local/scratch/2026-09-01-review2-demo.md")
        run = self.repo.init()
        self.assertIs(run["prev"]["explicit"], False)

    # T005
    def test_failed_optional_role_with_reason_renders(self):
        p = self.cr_run(envelope=False, cr_role={"role": "code-review", "status": "failed", "reason": "результат не разбирается"})
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_failed_without_reason_is_refused(self):
        p = self.cr_run(envelope=False, cr_role={"role": "code-review", "status": "failed"})
        self.assertEqual(p.returncode, 3)
        self.assertIn("code-review", p.stderr)

    def test_failed_is_only_for_optional_roles(self):
        r = self.repo
        r.init()
        r.envelope("reader-1", reader_env([cand()]))
        r.decisions({"roles": [{"role": "reader", "status": "failed", "reason": "x"}], "dispositions": {"reader-1:C1": "table"}})
        p = r.run("render")
        self.assertEqual(p.returncode, 3)
        self.assertIn("reader", p.stderr)

    def test_builtin_role_skips_the_floor_check(self):
        p = self.cr_run(items=[cr_item(1)], cr_hyps=[cr_hyp("H9", 1)],
                        checker=[{"id": "H9", "verdict": "CLEAN", "evidence": "app/B.php:7 ok"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("пол не применяется: встроенный скилл", self.repo.report())

    # T006
    def test_items_never_become_candidates(self):
        p = self.cr_run(items=[cr_item(1)], cr_hyps=[cr_hyp("H9", 1)],
                        checker=[{"id": "H9", "verdict": "CLEAN", "evidence": "app/B.php:7 ok"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("summary CR1", self.repo.report().split(f"## {rr.SEC_SUMMARY}")[1])

    def test_duplicate_hypothesis_id_is_refused(self):
        p = self.cr_run(hypotheses=[hyp("H1")], items=[cr_item(1)], cr_hyps=[cr_hyp("H1", 1)],
                        checker=[{"id": "H1", "verdict": "CLEAN", "evidence": "a.php:1"}])
        self.assertEqual(p.returncode, 3)
        self.assertIn("H1", p.stderr)

    # T007
    def test_merged_item_marks_the_reader_row_and_unique_item_is_a_hypothesis(self):
        p = self.merged_and_hypothesis()
        self.assertEqual(p.returncode, 0, p.stderr)
        md = self.repo.report()
        table = md.split(f"## {rr.SEC_SUMMARY}")[1].split("##")[0]
        self.assertIn("issue C1 (также: code-review CR1) |", table)
        self.assertIn("| H9: сценарий H9 | code-review:CR2", md)

    # T008
    def test_item_without_a_fate_is_refused(self):
        p = self.cr_run(items=[cr_item(1)])
        self.assertEqual(p.returncode, 3)
        self.assertIn("code-review-1:CR1", p.stderr)

    def test_item_with_two_fates_is_refused(self):
        p = self.cr_run([cand("C1")], items=[cr_item(1)], cr_hyps=[cr_hyp("H9", 1)],
                        checker=[{"id": "H9", "verdict": "CLEAN", "evidence": "app/B.php:7 ok"}],
                        dedupe=[{"keep": "reader-1:C1", "merged": ["code-review-1:CR1"]}])
        self.assertEqual(p.returncode, 3)
        self.assertIn("code-review-1:CR1", p.stderr)

    # T009
    def test_code_review_hypotheses_sit_outside_the_cap(self):
        reader_h = [hyp(f"H{i}") for i in range(1, 7)]
        items = [cr_item(n) for n in range(1, 11)]
        cr_h = [cr_hyp(f"H{6 + n}", n) for n in range(1, 11)]
        checker = [{"id": h["id"], "verdict": "CLEAN", "evidence": "a.php:1"} for h in reader_h + cr_h]
        p = self.cr_run(hypotheses=reader_h, items=items, cr_hyps=cr_h, checker=checker)
        self.assertEqual(p.returncode, 0, p.stderr)

    def eleven(self, checked):
        items = [cr_item(n) for n in range(1, 12)]
        cr_h = [cr_hyp(f"H{n}", n) for n in range(1, 12)]
        checker = [{"id": h["id"], "verdict": "CLEAN", "evidence": "app/B.php:7 ok"} for h in cr_h[:checked]]
        return self.cr_run(items=items, cr_hyps=cr_h, checker=checker)

    def test_code_review_hypotheses_have_their_own_ceiling(self):
        # A sticky --max-findings from a manual run can return more than 10; render holds the bound.
        p = self.eleven(checked=11)
        self.assertEqual(p.returncode, 3)
        self.assertIn(f"проверено 11 гипотез code-review при лимите {rr.CR_HYPOTHESIS_CAP}", p.stderr)

    def test_surplus_code_review_hypotheses_are_named_unchecked(self):
        p = self.eleven(checked=10)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Второй finder: /code-review high — 11 находок: 0 слито с reader, 10 проверено, "
                      "1 не проверено (лимит 10)", p.stdout)
        md = self.repo.report()
        self.assertIn("- **Непроверенные гипотезы:** H11", md)
        self.assertIn("| H11: сценарий H11 | code-review:CR11 · выведена, не согласована | ⚪ UNCHECKED |", md)

    def cr_hypotheses(self, total, checked_ids):
        items = [cr_item(n) for n in range(1, total + 1)]
        cr_h = [cr_hyp(f"H{n}", n) for n in range(1, total + 1)]
        checker = [{"id": f"H{n}", "verdict": "CLEAN", "evidence": "app/B.php:7 ok"} for n in checked_ids]
        return self.cr_run(items=items, cr_hyps=cr_h, checker=checker)

    def test_missing_verdict_below_the_ceiling_is_not_blamed_on_it(self):
        p = self.cr_hypotheses(3, checked_ids=(1, 3))
        self.assertEqual(p.returncode, 0, p.stderr)
        line = next(l for l in p.stdout.splitlines() if l.startswith(rr.CR_LINE))
        self.assertEqual(line, "Второй finder: /code-review high — 3 находок: 0 слито с reader, 2 проверено, "
                               "1 не проверено (нет вердикта checker)")
        self.assertIn("- **Непроверенные гипотезы:** H2", self.repo.report())

    def test_surplus_and_missing_verdict_are_counted_apart(self):
        p = self.cr_hypotheses(12, checked_ids=range(1, 10))
        self.assertEqual(p.returncode, 0, p.stderr)
        line = next(l for l in p.stdout.splitlines() if l.startswith(rr.CR_LINE))
        self.assertEqual(line, "Второй finder: /code-review high — 12 находок: 0 слито с reader, 9 проверено, "
                               "2 не проверено (лимит 10), 1 не проверено (нет вердикта checker)")

    # T010
    def test_security_code_review_hypothesis_keeps_the_floor(self):
        finding = dict(issue="токен в логе", fix="маскировать", severity="Medium", sites=["app/B.php:7"], **THREE)
        p = self.cr_run(items=[cr_item(1)], cr_hyps=[cr_hyp("H9", 1, security=True)],
                        checker=[{"id": "H9", "verdict": "BROKEN", "evidence": "app/B.php:7", "finding": finding}],
                        skeptic=[{"target": "H9", "verdict": "CONFIRMED", "evidence": "app/B.php:7", "severity": "Medium"}])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("High 1", p.stdout)

    # T011
    def test_receipt_names_the_second_finder_after_severity_and_escalation(self):
        p = self.merged_and_hypothesis()
        self.assertEqual(p.returncode, 0, p.stderr)
        lines = p.stdout.splitlines()
        self.assertTrue(lines[2].startswith("Critical "))
        self.assertTrue(lines[3].startswith(ESCALATION))
        self.assertTrue(lines[3].endswith(rr.CR_ESCALATION_SUFFIX))
        self.assertEqual(lines[4], "Второй finder: /code-review high — 2 находок: 1 слито с reader, 1 проверено")
        self.assertIn("- **Второй finder:** /code-review high — 2 находок", self.repo.report())

    # T012
    def test_items_do_not_enter_the_candidate_count(self):
        p = self.merged_and_hypothesis()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Счёт: 1 кандидатов = 1 table.", self.repo.report())

    # T021
    def test_dispatched_without_escalation_is_refused(self):
        p = self.merged_and_hypothesis(escalation=None)
        self.assertEqual(p.returncode, 3)
        self.assertIn("эскалац", p.stderr)

    def test_dispatched_with_explicit_prev_is_refused(self):
        p = self.merged_and_hypothesis(init_extra=("--prev", str(V1)))
        self.assertEqual(p.returncode, 3)
        self.assertIn("prev", p.stderr)

    def test_dispatched_with_discovered_prev_renders(self):
        (self.repo.path / Path(REPORT).parent).mkdir(parents=True, exist_ok=True)
        shutil.copy(V1, self.repo.path / "docs/_local/scratch/2026-09-01-review2-demo.md")
        p = self.merged_and_hypothesis()
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_escalation_without_a_role_record_is_refused_under_the_contract(self):
        p = self.cr_run([cand("C1")], cr_role=None, envelope=False)
        self.assertEqual(p.returncode, 3)
        self.assertIn("code-review", p.stderr)

    def test_old_skill_text_renders_without_the_guards(self):
        p = self.cr_run([cand("C1")], cr_role=None, envelope=False, contract=False)
        self.assertEqual(p.returncode, 0, p.stderr)

    # T022
    def test_skipped_role_prints_its_reason(self):
        p = self.cr_run([cand("C1")], envelope=False, escalation=None,
                        cr_role={"role": "code-review", "status": "skipped", "reason": "нет триггера эскалации"})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Второй finder: /code-review — пропущен (нет триггера эскалации)", p.stdout)

    def test_run_without_the_role_matches_the_golden(self):
        golden = HERE / "fixtures" / "golden-quick"
        r = self.repo
        r.init()
        r.envelope("reader-1", reader_env([cand("C1", "Medium")], [hyp("H1")]))
        r.envelope("checker-1", {"verdicts": [{"id": "H1", "verdict": "CLEAN", "evidence": "app/A.php:10 guard"}]})
        r.decisions({"roles": [READER, CHECKER], "dispositions": {"reader-1:C1": "table"}, "escalation": ESCALATION})
        p = r.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(normalise(r.report()), (golden / "report.md").read_text())
        self.assertEqual(normalise(p.stdout), (golden / "receipt.txt").read_text())

    # T024
    def test_failed_role_is_named_in_receipt_and_coverage(self):
        p = self.cr_run([cand("C1")], envelope=False,
                        cr_role={"role": "code-review", "status": "failed", "reason": "результат не разбирается"})
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("Второй finder: /code-review — не отработал (результат не разбирается)", p.stdout)
        self.assertIn("`code-review` — не отработал: результат не разбирается", self.repo.report())


@unittest.skipUnless(old_python_available(), f"{OLD_PYTHON} ниже 3.13 не найден")
class CodeReviewOldPythonTest(CodeReviewTest):
    """ADR-012: the second finder's checks give the same verdicts on an interpreter below 3.13."""

    python = OLD_PYTHON


MIG = "src/database/migrations/2026_11_05_x.php"
ESC_HEAD = "Одного прохода мало для этого diff — рекомендую /review2-full deep"


class PathClassifierTest(unittest.TestCase):
    """Spec 015 FR-001, FR-002: the mechanical half of the escalation trigger, decided by the path alone."""

    def test_every_listed_extension_is_source_in_any_case(self):
        for ext in sorted(rr.SOURCE_EXT):
            with self.subTest(ext=ext):
                self.assertTrue(rr.is_source(f"app/x.{ext}"))
        self.assertTrue(rr.is_source("app/A.PHP"))
        for path in ("README.md", "Makefile", "app/.sh", "composer.lock", "app/x.json"):
            with self.subTest(path=path):
                self.assertFalse(rr.is_source(path))

    def test_excluded_directories_count_at_any_depth(self):
        for d in ("vendor", "node_modules", "dist", "build", ".next", "coverage", "tests", "test", "__tests__", "spec"):
            with self.subTest(dir=d):
                self.assertFalse(rr.is_source(f"src/{d}/x.php"))
                self.assertFalse(rr.is_source(f"{d}/x.php"))
        self.assertFalse(rr.is_source("src/public/build/app.js"))
        self.assertTrue(rr.is_source("public/app.js"))
        self.assertTrue(rr.is_source("specs/x.py"))

    def test_excluded_names(self):
        for name in ("foo_test.go", "foo.test.ts", "foo.spec.ts", "test_foo.py", "FooTest.php", "a.min.js",
                     "a.min.css", "a.generated.ts", "a.pb.go", "a_pb2.py"):
            with self.subTest(name=name):
                self.assertFalse(rr.is_source(f"app/{name}"))
        self.assertTrue(rr.is_source("app/Footest.php"))
        self.assertTrue(rr.is_source("app/Test_foo.py"))

    def test_migrations_at_any_depth_with_any_extension(self):
        for path in (MIG, "app/migrations/0001.py", "backend/db/migrate/1_x.rb", "db/migration/V1__x.sql",
                     "alembic/versions/abc.py", "prisma/migrations/20260101/migration.sql", "x/migrations/notes.json"):
            with self.subTest(path=path):
                self.assertTrue(rr.is_migration(path))

    def test_a_file_name_is_not_a_directory_segment_and_exclusions_apply(self):
        for path in ("app/migrations.py", "db/migrations.rb", "db/migrate.rb", "vendor/pkg/migrations/x.php",
                     "tests/fixtures/migrations/x.sql", "node_modules/p/migrations/1.js"):
            with self.subTest(path=path):
                self.assertFalse(rr.is_migration(path))

    def test_git_quoted_name_is_unquoted_before_classification(self):
        self.assertEqual(rr.scope_paths('"app/a\\tb.php"\nsrc/x.py\r\n\n'), ["app/a\tb.php", "src/x.py"])

    def test_count_threshold_is_more_than_twenty(self):
        twenty = [f"app/f{i}.php" for i in range(20)]
        self.assertEqual(rr.trigger_counts(twenty), (20, []))
        self.assertEqual(rr.trigger_counts(twenty + ["app/z.php"]), (21, ["больше 20 исходных файлов (21)"]))
        tests = [f"tests/T{i}Test.php" for i in range(25)]
        self.assertEqual(rr.trigger_counts(tests + ["app/a.php"]), (1, []))

    def test_migrations_give_one_reason_after_the_count(self):
        migs = [MIG, "src/database/migrations/b.php", "src/database/migrations/c.php"]
        many = [f"app/f{i}.php" for i in range(21)]
        self.assertEqual(rr.trigger_counts(migs)[1], [f"миграция: {MIG} (+2)"])
        self.assertEqual(rr.trigger_counts([MIG])[1], [f"миграция: {MIG}"])
        self.assertEqual(rr.trigger_counts(migs[:1] + many)[1], ["больше 20 исходных файлов (22)", f"миграция: {MIG}"])

    def test_empty_and_repeated_paths(self):
        self.assertEqual(rr.trigger_counts([]), (0, []))
        self.assertEqual(rr.trigger_counts(["app/a.php", "app/a.php"]), (1, []))


class InitEscalationFieldsTest(Base):
    """Spec 015 FR-003, FR-004: init writes the counts into run.json and its summary."""

    def run_json(self):
        return json.loads((self.repo.run_dir / "run.json").read_text())

    def test_quick_writes_both_fields(self):
        out = self.repo.init_paths([MIG, "app/a.php", "tests/ATest.php"])
        for got in (out, self.run_json()):
            self.assertEqual(got["source_files"], 2)
            self.assertEqual(got["escalation_auto"], [f"миграция: {MIG}"])

    def test_deep_and_final_write_only_the_count(self):
        for mode in ("deep", "final"):
            with self.subTest(mode=mode):
                out = self.repo.init_paths([MIG, "app/a.php"], mode)
                self.assertEqual((out["source_files"], self.run_json()["source_files"]), (2, 2))
                self.assertNotIn("escalation_auto", out)
                self.assertNotIn("escalation_auto", self.run_json())

    def test_without_paths_from_nothing_is_counted(self):
        out = self.repo.init()
        self.assertEqual((out["source_files"], out["escalation_auto"]), (None, None))
        out = self.repo.init("deep")
        self.assertIsNone(out["source_files"])
        self.assertNotIn("escalation_auto", out)

    def test_empty_list_is_counted_as_zero(self):
        out = self.repo.init_paths([])
        self.assertEqual((out["source_files"], out["escalation_auto"]), (0, []))

    def test_one_stdin_feeds_adr_selection_and_the_count(self):
        p = self.repo.path / "docs/adr/adr-001-x.md"
        p.parent.mkdir(parents=True)
        p.write_text(ADR_TEXT.format(n="001", title="T", globs="src/**", decision="D."), encoding="utf-8")
        out = self.repo.init_paths([MIG])
        self.assertEqual(out["source_files"], 1)
        if sys.version_info >= (3, 13) and self.python == sys.executable:
            self.assertEqual(out["adr_seeds"], [{"id": "ADR-001", "rank": 1}])

    def test_since_counts_the_same_list_as_branch(self):
        ref = git(self.repo.path, "rev-parse", "HEAD")
        branch = self.repo.init_paths([MIG, "app/a.php"])
        since = self.repo.init_paths([MIG, "app/a.php"], "quick", "--ref", ref, scope="since")
        self.assertEqual((since["source_files"], since["escalation_auto"]),
                         (branch["source_files"], branch["escalation_auto"]))


@unittest.skipUnless(old_python_available(), f"{OLD_PYTHON} ниже 3.13 не найден")
class InitEscalationFieldsOldPythonTest(InitEscalationFieldsTest):
    """ADR-012: the classifier runs on the system Python, where ADR selection degrades."""

    python = OLD_PYTHON


SEAM_FE = "ssh://git@gitlab.example.org:2222/team/work-frontend.git"
SEAM_BE = "ssh://git@gitlab.example.org:2222/team/work-backend.git"
SEAM_API = "export const a = 1\nexport const b = 2\nexport const c = 3\n"


def seam_line(origin, surface):
    return f"# Project\n\n- **Contract sibling:** {origin} · surface: {surface}\n"


class SeamRunMixin:
    """The reviewed repo and its sibling under one temp parent (common.md §Contract sibling): pairing scans that parent only."""

    def setUp(self):
        self.parent = Path(tempfile.mkdtemp()).resolve()
        self.repo = Repo(self.python, self.parent / "work-backend")
        git(self.repo.path, "remote", "add", "origin", SEAM_BE)
        self.sib = self.parent / "work-frontend"
        self.sib.mkdir()
        for args in (("init", "-q", "-b", "main"), ("config", "user.email", "t@t"), ("config", "user.name", "t"),
                     ("remote", "add", "origin", SEAM_FE)):
            git(self.sib, *args)
        (self.sib / "CLAUDE.md").write_text(seam_line(SEAM_BE, "src/entities/**/api.ts"), encoding="utf-8")
        (self.sib / "src/entities/app").mkdir(parents=True)
        (self.sib / "src/entities/app/api.ts").write_text(SEAM_API, encoding="utf-8")
        git(self.sib, "add", "-A")
        git(self.sib, "commit", "-q", "-m", "sib")
        self.declare(seam_line(SEAM_FE, "routes/api.php, app/Http/**"))

    def declare(self, text):
        (self.repo.path / "CLAUDE.md").write_text(text, encoding="utf-8")
        git(self.repo.path, "add", "CLAUDE.md")
        git(self.repo.path, "commit", "-q", "-m", "declare")

    def tearDown(self):
        shutil.rmtree(self.parent, ignore_errors=True)

    def run_json(self):
        return json.loads((self.repo.run_dir / "run.json").read_text())


class InitContractTest(SeamRunMixin, Base):
    """Agreed in 019 (FR-002, FR-008, FR-025): init writes the `contract` block of run.json."""

    def test_touched_surface_is_active(self):
        out = self.repo.init_paths(["app/Http/Resources/AppResource.php", "README.md"])
        block = self.run_json()["contract"]
        self.assertEqual((block["checked"], block["active"]), (True, True), block)
        self.assertEqual(block["touched"], ["app/Http/Resources/AppResource.php"])
        self.assertEqual(block["sibling_surface"], ["src/entities/**/api.ts"])
        self.assertEqual(block["ref"]["name"], "main")
        self.assertNotIn("sibling_surface", out["contract"])
        self.assertNotIn("sibling_contract", out["contract"])
        self.assertEqual(out["contract"]["ref"], block["ref"])

    def test_untouched_surface_is_inactive(self):
        self.repo.init_paths(["README.md"])
        block = self.run_json()["contract"]
        self.assertEqual((block["checked"], block["active"], block["touched"]), (True, False, []))

    def test_final_and_no_declaration_write_no_block(self):
        self.repo.init_paths(["app/Http/A.php"], "final")
        self.assertNotIn("contract", self.run_json())
        self.declare("# plain\n")
        out = self.repo.init_paths(["app/Http/A.php"])
        self.assertNotIn("contract", self.run_json())
        self.assertNotIn("contract", out)

    def test_without_paths_from_the_seam_is_not_checked(self):
        self.repo.init()
        self.assertEqual(self.run_json()["contract"], {"checked": False, "reason": "нет списка путей scope"})

    def test_missing_clone_is_a_reason_and_exit_zero(self):
        shutil.rmtree(self.sib)
        self.repo.init_paths(["app/Http/A.php"])
        self.assertEqual(self.run_json()["contract"],
                         {"checked": False, "reason": "клон gitlab.example.org/team/work-frontend рядом не найден"})


@unittest.skipUnless(old_python_available(), f"{OLD_PYTHON} ниже 3.13 не найден")
class InitContractOldPythonTest(InitContractTest):
    """ADR-012: pairing runs on the system Python."""

    python = OLD_PYTHON


SIB_SITE = "work-frontend@main:src/entities/app/api.ts:2"


def seam_hyp(hid="H1", **kw):
    return hyp(hid, source="contract:GET /api/v2/apps/{id}", agreed=False, start_files=["app/Http/Resources/AppResource.php"],
               sibling_files=["src/entities/app/api.ts"], **kw)


def seam_broken(hid="H1", side="sibling", severity="High", sites=(SIB_SITE,), **finding):
    f = dict({"severity": severity, "fix_side": side, "issue": f"FE читает убранное поле {hid}",
              "fix": "убрать чтение поля", "sites": list(sites), **THREE}, **finding)
    return {"id": hid, "verdict": "BROKEN", "evidence": f"{SIB_SITE} читает; app/Http/Resources/AppResource.php:22", "finding": f}


def confirmed(*ids):
    return [{"target": i, "verdict": "CONFIRMED", "evidence": "x"} for i in ids]


class SeamRenderMixin(SeamRunMixin):
    def seam_run(self, hyps, checker, skeptic=None, mode="quick", paths=("app/Http/Resources/AppResource.php",), extra=()):
        r = self.repo
        r.init_paths(list(paths), mode, *extra)
        if mode == "quick":
            r.envelope("reader-1", reader_env(hypotheses=hyps))
            roles = [READER, CHECKER]
        else:
            r.envelope("extractor-1", {"hypotheses": hyps, "test_roots": ["tests"]})
            roles = deep_roles() + [CHECKER]
        r.envelope("checker-1", {"verdicts": checker})
        if skeptic is not None:
            r.envelope("skeptic-1", {"verdicts": skeptic})
            roles.append(SKEPTIC)
        r.decisions({"roles": roles, "dispositions": {}})
        return r.run("render")

    def section(self, name):
        m = re.search(rf"^## {re.escape(name)}\n(.*?)(?=^## |\Z)", self.repo.report(), re.S | re.M)
        return m.group(1) if m else None


class ContractSeamRoutingTest(SeamRenderMixin, Base):
    """Agreed in 019 (FR-012, FR-015, FR-019, FR-028): BROKEN by fix_side, sibling citations at the recorded sha."""

    def test_sibling_side_goes_to_its_section_not_the_table(self):
        p = self.seam_run([seam_hyp()], [seam_broken()], confirmed("H1"))
        self.assertEqual(p.returncode, 0, p.stderr)
        sec = self.section("Для соседнего репо")
        self.assertIsNotNone(sec)
        self.assertIn("Сосед: `work-frontend` @ `main`", sec)
        self.assertIn("### Правка у соседа", sec)
        self.assertIn(f"`{SIB_SITE}`", sec)
        self.assertIn("Что ломается: C", sec)
        self.assertIn("Правка: Убрать чтение поля", sec)
        self.assertNotIn("Сторона не определена", sec)
        self.assertNotIn("FE читает убранное поле", self.section("Сводная таблица") or "")
        self.assertLess(self.repo.report().index("## Для соседнего репо"), self.repo.report().index("## Гипотезы"))
        rec = json.loads((self.repo.path / REPORT).with_suffix(".json").read_text())
        self.assertEqual([s["id"] for s in rec["sibling"]], ["H1"])
        self.assertNotIn("H1", [f["id"] for f in rec["findings"]])

    def test_unknown_side_has_its_own_group(self):
        self.seam_run([seam_hyp()], [seam_broken(side=" Unknown ")], confirmed("H1"))
        sec = self.section("Для соседнего репо")
        self.assertIn("### Сторона не определена — решает автор", sec)
        self.assertNotIn("### Правка у соседа", sec)

    def test_ceiling_and_the_general_limit(self):
        hyps = [seam_hyp(f"H{i}") for i in range(1, 6)] + [hyp(f"H{i}") for i in range(6, 12)]
        clean = [{"id": f"H{i}", "verdict": "CLEAN", "evidence": "app/A.php:1"} for i in range(1, 5)]
        clean += [{"id": f"H{i}", "verdict": "CLEAN", "evidence": "app/A.php:1"} for i in range(6, 12)]
        p = self.seam_run(hyps, clean)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertRegex(self.repo.report(), r"\*\*Непроверенные гипотезы:\*\* H5\b")

    def test_clean_needs_a_counted_citation(self):
        bad = "work-frontend@main:src/missing.ts:1"
        self.seam_run([seam_hyp()], [{"id": "H1", "verdict": "CLEAN", "evidence": bad}])
        rec = json.loads((self.repo.path / REPORT).with_suffix(".json").read_text())
        h = rec["hypotheses"][0]
        self.assertEqual(h["verdict"], "INCONCLUSIVE")
        self.assertTrue(any("пути нет на" in n for n in h["notes"]), h["notes"])
        self.seam_run([seam_hyp()], [{"id": "H1", "verdict": "CLEAN", "evidence": f"{SIB_SITE} уже не читает"}])
        rec = json.loads((self.repo.path / REPORT).with_suffix(".json").read_text())
        self.assertEqual(rec["hypotheses"][0]["verdict"], "CLEAN")

    def test_prev_seeds_skip_sibling_blocks_keep_contract_rows(self):
        self.seam_run([seam_hyp("H1"), seam_hyp("H2")], [seam_broken("H1"), seam_broken("H2", side="here")],
                      confirmed("H1", "H2"))
        prev = self.repo.path / "docs/_local/scratch/prev.md"
        shutil.copy(self.repo.path / REPORT, prev)
        shutil.copy((self.repo.path / REPORT).with_suffix(".json"), prev.with_suffix(".json"))
        out = self.repo.init_paths(["app/Http/A.php"], "quick", "--prev", str(prev))
        seeds = [s.get("id") for s in out["fix_seeds"] if s.get("kind") == "prev-finding"]
        self.assertEqual(seeds, ["H2"])


class ContractSeamRefusalTest(SeamRenderMixin, Base):
    """Agreed in 019 (FR-018): each refusal names the hypothesis and the field."""

    def refused(self, p, *needles):
        self.assertNotEqual(p.returncode, 0)
        for n in needles:
            self.assertIn(n, p.stderr)

    def test_fix_side_missing_or_foreign(self):
        for side in (None, "left"):
            with self.subTest(side=side):
                v = seam_broken()
                v["finding"].pop("fix_side")
                if side:
                    v["finding"]["fix_side"] = side
                self.refused(self.seam_run([seam_hyp()], [v], confirmed("H1")), "H1", "fix_side")

    def test_sibling_block_needs_a_counted_site_and_its_fields(self):
        v = seam_broken(sites=["work-frontend@main:src/missing.ts:1"])
        v["evidence"] = "только своё app/Http/A.php:1"
        self.refused(self.seam_run([seam_hyp()], [v], confirmed("H1")), "H1", "цитаты соседа")
        v = seam_broken(conditions="")
        self.refused(self.seam_run([seam_hyp()], [v], confirmed("H1")), "H1", "conditions")

    def test_contract_hypothesis_without_an_active_seam(self):
        p = self.seam_run([seam_hyp()], [{"id": "H1", "verdict": "CLEAN", "evidence": SIB_SITE}], paths=("README.md",))
        self.refused(p, "H1", "неактивном шве")

    def test_checked_over_the_ceiling(self):
        for mode, n in (("quick", 5), ("deep", 9)):
            with self.subTest(mode=mode):
                hyps = [seam_hyp(f"H{i}") for i in range(1, n + 1)]
                clean = [{"id": f"H{i}", "verdict": "CLEAN", "evidence": SIB_SITE} for i in range(1, n + 1)]
                self.refused(self.seam_run(hyps, clean, mode=mode), f"гипотез шва при лимите {n - 1}")


class ContractSeamSecurityTest(SeamRenderMixin, Base):
    """Agreed in 019 (FR-015, FR-017), ADR-009: a security block stays visible to the human stop."""

    def test_security_sibling_block(self):
        self.seam_run([seam_hyp(security=True)], [seam_broken(severity="Medium")], confirmed("H1"))
        sec = self.section("Для соседнего репо")
        self.assertIn("[security] · High · H1", sec)
        self.assertNotIn("[security]", self.section("Сводная таблица") or "")

    def test_refuted_security_stays_disputed_plain_goes_inconclusive(self):
        refuted = [{"target": "H1", "verdict": "REFUTED", "evidence": "x"}]
        self.seam_run([seam_hyp(security=True)], [seam_broken()], refuted)
        self.assertIn("[security] [disputed]", self.section("Для соседнего репо"))
        self.seam_run([seam_hyp()], [seam_broken()], refuted)
        self.assertIsNone(self.section("Для соседнего репо"))
        rec = json.loads((self.repo.path / REPORT).with_suffix(".json").read_text())
        self.assertEqual(rec["hypotheses"][0]["verdict"], "INCONCLUSIVE")


class ContractSeamHereRowTest(SeamRenderMixin, Base):
    """Agreed in 019 (FR-014): a fix on our side is a table row tagged [contract], after [security]."""

    def row(self):
        return next(l for l in (self.section("Сводная таблица") or "").splitlines() if "FE читает" in l)

    def test_here_side_is_a_tagged_row(self):
        p = self.seam_run([seam_hyp()], [seam_broken(side="here")], confirmed("H1"))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("| [contract] [verified] FE читает убранное поле H1 |", self.row())
        self.assertIsNone(self.section("Для соседнего репо"))

    def test_security_floor_and_tag_order(self):
        self.seam_run([seam_hyp(security=True)], [seam_broken(side="here", severity="Medium")], confirmed("H1"))
        row = self.row()
        self.assertIn("[security] [contract] [verified]", row)
        self.assertIn("| High |", row)

    def test_high_row_needs_its_three_fields(self):
        p = self.seam_run([seam_hyp()], [seam_broken(side="here", why_tests_miss="")], confirmed("H1"))
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("why_tests_miss", p.stderr)


class ContractSeamReceiptTest(SeamRenderMixin, Base):
    """Agreed in 019 (FR-020): the `Шов:` line names the sibling, its ref and how it was chosen, or why the seam is unchecked."""

    def receipt(self, p):
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout.splitlines()

    def sib_head(self):
        return git(self.sib, "rev-parse", "--short=7", "HEAD"), git(self.sib, "log", "-1", "--format=%cs")

    def test_ticket_ref_and_counts(self):
        git(self.repo.path, "switch", "-q", "-c", "TASK-2187-Check-delete")
        git(self.sib, "branch", "TASK-2187-Hide-delete")
        sha, day = self.sib_head()
        p = self.seam_run([seam_hyp("H1"), seam_hyp("H2", security=True), seam_hyp("H3")],
                          [seam_broken("H1", side="here"), seam_broken("H2")], confirmed("H1", "H2"))
        want = (f"Шов: work-frontend @ TASK-2187-Hide-delete ({sha}, {day}) — по ключу тикета; "
                "гипотез 3, BROKEN здесь 1, у соседа 1 [security]")
        self.assertIn(want, self.receipt(p))
        self.assertIn(f"- **Шов:** {want[len('Шов: '):]}", self.repo.report())

    def test_integration_ref_and_zero_hypotheses_with_dirty_tail(self):
        git(self.repo.path, "switch", "-q", "-c", "feature-x")
        (self.sib / "src/entities/app/api.ts").write_text("changed\n", encoding="utf-8")
        sha, day = self.sib_head()
        lines = self.receipt(self.seam_run([], []))
        self.assertIn(f"Шов: work-frontend @ main ({sha}, {day}) — ветка интеграции: в имени ветки нет ключа тикета; "
                      "гипотез 0; у соседа незакоммиченные правки: 1 файлов", lines)

    def test_same_name_and_base_refs(self):
        git(self.repo.path, "switch", "-q", "-c", "store-lookup-reason")
        git(self.sib, "branch", "store-lookup-reason")
        sha, day = self.sib_head()
        self.assertIn(f"Шов: work-frontend @ store-lookup-reason ({sha}, {day}) — одноимённая ветка; гипотез 0",
                      self.receipt(self.seam_run([], [])))
        git(self.sib, "branch", "-q", "-m", "store-lookup-reason", "staging")
        lines = self.receipt(self.seam_run([], [], extra=("--base", "main")))
        self.assertIn(f"Шов: work-frontend @ main ({sha}, {day}) — база этого diff: в имени ветки нет ключа тикета; "
                      "гипотез 0", lines)

    def test_unchecked_and_inactive(self):
        lines = self.receipt(self.seam_run([], [], paths=("README.md",)))
        self.assertFalse(any(l.startswith("Шов:") for l in lines), lines)
        shutil.rmtree(self.sib)
        lines = self.receipt(self.seam_run([], []))
        self.assertIn("Шов: не проверен — клон gitlab.example.org/team/work-frontend рядом не найден", lines)

    def test_position_after_escalation_before_inline_reader(self):
        r = self.repo
        r.init_paths(["app/Http/A.php"])
        r.envelope("reader-1", reader_env())
        r.decisions({"roles": [READER], "dispositions": {}, "inline_reader": "partial",
                     "escalation": "Одного прохода мало для этого diff — рекомендую /review2-full deep branch. Причина: auth."})
        lines = self.receipt(r.run("render"))
        seam = next(i for i, l in enumerate(lines) if l.startswith("Шов:"))
        esc = next(i for i, l in enumerate(lines) if l.startswith("Одного прохода мало"))
        inline = next(i for i, l in enumerate(lines) if l.startswith("Чтение: inline"))
        self.assertLess(esc, seam)
        self.assertLess(seam, inline)
        self.assertTrue(lines[seam - 1].startswith(("Одного прохода мало", "Второй finder:")))

    def test_right_after_severity_counts_without_escalation(self):
        lines = self.receipt(self.seam_run([], []))
        seam = next(i for i, l in enumerate(lines) if l.startswith("Шов:"))
        self.assertTrue(lines[seam - 1].startswith("Critical "), lines)


class ContractSeamBackwardCompatTest(Base):
    """Agreed in 019 (FR-002, SC-003): without a declaration the report, receipt and record carry nothing of the seam."""

    def test_no_declaration_no_trace(self):
        p = self.quick([cand("C1")])
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("Шов", p.stdout)
        self.assertNotIn("Шов", self.repo.report())
        self.assertNotIn("Для соседнего репо", self.repo.report())
        rec = json.loads((self.repo.path / REPORT).with_suffix(".json").read_text())
        self.assertNotIn("contract", rec)
        self.assertNotIn("sibling", rec)


@unittest.skipUnless(old_python_available(), f"{OLD_PYTHON} ниже 3.13 не найден")
class ContractSeamReceiptOldPythonTest(ContractSeamReceiptTest):
    python = OLD_PYTHON


@unittest.skipUnless(old_python_available(), f"{OLD_PYTHON} ниже 3.13 не найден")
class ContractSeamRoutingOldPythonTest(ContractSeamRoutingTest):
    python = OLD_PYTHON


SKIP_NO_TRIGGER = {"role": "code-review", "status": "skipped", "reason": "нет триггера эскалации"}
SKIP_PREV = {"role": "code-review", "status": "skipped", "reason": "повторный прогон с prev"}


def skipped(reason):
    return {"role": "code-review", "status": "skipped", "reason": reason}


class EscalationRunMixin:
    def esc_run(self, paths=(MIG,), cr_role=CR_ROLE, escalation=None, scope="branch", extra=(), contract=True,
                with_paths=True):
        r = self.repo
        flags = (("--code-review-contract",) if contract else ()) + tuple(extra)
        if with_paths:
            r.init_paths(list(paths), "quick", *flags, scope=scope)
        else:
            r.init("quick", *flags)
        r.envelope("reader-1", reader_env([cand("C1")]))
        if cr_role is not None and cr_role.get("status") == "dispatched":
            r.envelope("code-review-1", cr_env())
        dec = {"roles": [READER] + ([cr_role] if cr_role is not None else []), "dispositions": {"reader-1:C1": "table"}}
        if escalation is not None:
            dec["escalation"] = escalation
        r.decisions(dec)
        return r.run("render")

    def receipt_escalation(self, p):
        return [l for l in p.stdout.splitlines() if l.startswith(ESC_HEAD)]


class EffectiveEscalationTest(EscalationRunMixin, Base):
    """Spec 015 US1, US4: render takes escalation from the session's line or from init."""

    def test_line_is_built_from_init_when_the_session_wrote_none(self):
        p = self.esc_run()
        self.assertEqual(p.returncode, 0, p.stderr)
        line = f"{ESC_HEAD} branch. Причина: миграция: {MIG}.{rr.CR_ESCALATION_SUFFIX}"
        lines = p.stdout.splitlines()
        self.assertTrue(lines[2].startswith("Critical "))
        self.assertEqual(lines[3], line)
        self.assertIn(line, self.repo.report())

    def test_scope_token_repeats_the_scope(self):
        ref = git(self.repo.path, "rev-parse", "HEAD")
        for scope, extra, token in (("staged", (), " staged"), ("uncommitted", (), ""),
                                    ("since", ("--ref", ref), f" since {ref}")):
            with self.subTest(scope=scope):
                p = self.esc_run(scope=scope, extra=extra)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(self.receipt_escalation(p),
                                 [f"{ESC_HEAD}{token}. Причина: миграция: {MIG}.{rr.CR_ESCALATION_SUFFIX}"])

    def test_skipping_on_a_computed_trigger_is_refused_then_recovered(self):
        # Session 89fcd60f without prev: one migration, no escalation written, the second finder skipped.
        ref = git(self.repo.path, "rev-parse", "HEAD")
        p = self.esc_run(cr_role=SKIP_NO_TRIGGER, scope="since", extra=("--ref", ref))
        self.assertEqual(p.returncode, 3)
        self.assertIn(f"Сборка отчёта отклонена: роль code-review пропущена («нет триггера эскалации»), "
                      f"а эскалация сработала (миграция: {MIG}) — запусти /code-review high <target> и запиши dispatched",
                      p.stderr)
        self.repo.envelope("code-review-1", cr_env())
        self.repo.decisions({"roles": [READER, CR_ROLE], "dispositions": {"reader-1:C1": "table"}})
        p = self.repo.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.receipt_escalation(p),
                         [f"{ESC_HEAD} since {ref}. Причина: миграция: {MIG}.{rr.CR_ESCALATION_SUFFIX}"])

    def test_explicit_prev_skips_the_role_and_keeps_the_line(self):
        p = self.esc_run(cr_role=SKIP_PREV, extra=("--prev", str(V1)))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.receipt_escalation(p), [f"{ESC_HEAD} branch. Причина: миграция: {MIG}."])

    def test_missing_reason_is_appended_to_the_sessions_line(self):
        p = self.esc_run(escalation=f"{ESC_HEAD} branch. Причина: auth.")
        self.assertEqual(p.returncode, 0, p.stderr)
        line = f"{ESC_HEAD} branch. Причина: auth; миграция: {MIG}.{rr.CR_ESCALATION_SUFFIX}"
        self.assertEqual(self.receipt_escalation(p), [line])
        self.assertIn(line, self.repo.report())

    def test_line_holding_every_reason_is_printed_as_written(self):
        own = f"{ESC_HEAD} branch. Причина: миграция: {MIG} и auth"
        p = self.esc_run(escalation=own)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.receipt_escalation(p), [own + rr.CR_ESCALATION_SUFFIX])

    def test_reason_differing_in_case_counts_as_missing(self):
        p = self.esc_run(escalation=f"{ESC_HEAD} branch. Причина: Миграция: {MIG}.")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.receipt_escalation(p),
                         [f"{ESC_HEAD} branch. Причина: Миграция: {MIG}; миграция: {MIG}.{rr.CR_ESCALATION_SUFFIX}"])


@unittest.skipUnless(old_python_available(), f"{OLD_PYTHON} ниже 3.13 не найден")
class EffectiveEscalationOldPythonTest(EffectiveEscalationTest):
    python = OLD_PYTHON


NO_TRIGGER = ("app/a.php",)


class SkipReasonGuardTest(EscalationRunMixin, Base):
    """Spec 015 US3: contracts/review-run.md §Guard, one test per cell that changed."""

    def refused_on_trigger(self, p, reason, why):
        self.assertEqual(p.returncode, 3)
        self.assertIn(f"роль code-review пропущена («{reason}»), а эскалация сработала ({why})", p.stderr)

    def test_any_other_reason_on_a_trigger_is_refused(self):
        for reason in ("scope не передаётся в /code-review", "лень"):
            with self.subTest(reason=reason):
                self.refused_on_trigger(self.esc_run(cr_role=skipped(reason)), reason, f"миграция: {MIG}")

    def test_prev_reason_without_an_explicit_prev_is_refused_with_or_without_a_trigger(self):
        for paths in ((MIG,), NO_TRIGGER):
            with self.subTest(paths=paths):
                p = self.esc_run(paths, cr_role=SKIP_PREV)
                self.assertEqual(p.returncode, 3)
                self.assertIn("роль code-review пропущена как «повторный прогон с prev», а prev не передан явно — "
                              "запиши причину по фактам прогона", p.stderr)

    def test_without_a_trigger_any_other_reason_renders(self):
        for reason in ("нет триггера эскалации", "лень"):
            with self.subTest(reason=reason):
                p = self.esc_run(NO_TRIGGER, cr_role=skipped(reason))
                self.assertEqual(p.returncode, 0, p.stderr)

    def test_failed_with_any_reason_renders_on_a_trigger(self):
        p = self.esc_run(cr_role={"role": "code-review", "status": "failed", "reason": "неведомая причина"})
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_a_trigger_from_the_sessions_line_alone_is_named_as_such(self):
        p = self.esc_run(NO_TRIGGER, cr_role=SKIP_NO_TRIGGER, escalation=ESCALATION)
        self.refused_on_trigger(p, "нет триггера эскалации", "строка эскалации в decisions.json")

    def test_dispatched_on_a_computed_trigger_alone_renders(self):
        self.assertEqual(self.esc_run().returncode, 0)

    def test_no_record_on_a_computed_trigger_is_refused(self):
        p = self.esc_run(cr_role=None)
        self.assertEqual(p.returncode, 3)
        self.assertIn("эскалация сработала, а записи роли code-review нет", p.stderr)

    def test_dispatched_with_explicit_prev_on_a_computed_trigger_is_refused(self):
        p = self.esc_run(extra=("--prev", str(V1)))
        self.assertEqual(p.returncode, 3)
        self.assertIn("повторном прогоне с явным prev", p.stderr)

    def test_a_run_without_the_counted_field_keeps_the_old_guard(self):
        for role in (SKIP_NO_TRIGGER, SKIP_PREV):
            with self.subTest(reason=role["reason"]):
                p = self.esc_run(cr_role=role, escalation=ESCALATION, with_paths=False)
                self.assertEqual(p.returncode, 0, p.stderr)

    def test_a_run_without_the_contract_ignores_the_count(self):
        p = self.esc_run(cr_role=SKIP_NO_TRIGGER, contract=False)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.receipt_escalation(p), [])


@unittest.skipUnless(old_python_available(), f"{OLD_PYTHON} ниже 3.13 не найден")
class SkipReasonGuardOldPythonTest(SkipReasonGuardTest):
    python = OLD_PYTHON


# ------------------------------------------------------------------ ADR-070: widened hypotheses, and a floor under the ceiling

PKG = "070-hire"
LOST_CHECKER = {"role": "checker", "status": "dispatched", "dispatches": [dispatch("opus"), dispatch("opus", returned=False)]}
EXTRACTOR = {"role": "extractor", "status": "dispatched", "dispatches": [dispatch()]}
CR_FAILED = {"role": "code-review", "status": "failed", "reason": "скилл недоступен"}


def spec_hyps(n, start=1):
    return [hyp(f"H{i}", source=f"spec:FR-{i:03}") for i in range(start, start + n)]


def clean(hyps):
    return [{"id": h["id"], "verdict": "CLEAN", "evidence": "app/A.php:10"} for h in hyps]


class WideningMixin:
    def package(self, name=PKG, message=None):
        d = self.repo.path / "specs" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "spec.md").write_text("# Spec\n")
        git(self.repo.path, "add", "-A")
        git(self.repo.path, "commit", "-q", "--allow-empty", "-m", message or f"docs: add {name}")
        return f"specs/{name}/spec.md"

    def wide_run(self, hyps, checked=None, paths=(MIG,), spec=True, extractor=True, extra=(), checker=CHECKER,
                 cr_role=CR_FAILED, reader_hyps=(), flags=("--hypothesis-contract",), **dec):
        r = self.repo
        paths = list(paths) + ([self.package()] if spec else [])
        r.init_paths(paths, "quick", "--code-review-contract", *flags, *extra)
        r.envelope("reader-1", reader_env([], reader_hyps if extractor else hyps))
        roles = [READER, cr_role]
        if extractor:
            hyps = [dict(h, id="E" + h["id"][1:]) for h in hyps]
            r.envelope("extractor-1", {"hypotheses": hyps, "test_roots": ["tests"]})
            roles.append(EXTRACTOR)
        if hyps:
            r.envelope("checker-1", {"verdicts": clean(hyps if checked is None else hyps[:checked])})
            roles.append(checker)
        r.decisions(dict({"roles": roles, "dispositions": {}}, **dec))
        return r.run("render")

    def refused(self, p, text):
        self.assertEqual(p.returncode, 3, p.stdout)
        self.assertIn(text, p.stderr)


class SpecPackagesTest(WideningMixin, Base):
    def found(self, paths, mode="quick", *extra, **kw):
        return self.repo.init_paths(paths, mode, "--hypothesis-contract", *extra, **kw).get("spec_packages", "absent")

    def branch(self, name):
        git(self.repo.path, "switch", "-q", "-c", name)

    def merge(self, name):
        git(self.repo.path, "merge", "-q", "--no-ff", "-m", f"Merge {name}", name)

    def test_a_package_the_diff_touches(self):
        self.package()
        self.assertEqual(self.found(["src/a.php", f"specs/{PKG}/tasks.md"]), [PKG])
        self.assertEqual(self.found([f"specs/{PKG}/tasks.md"], "deep"), [PKG])

    def test_no_package(self):
        self.package()
        self.assertEqual(self.found(["src/a.php", "specs/RETIRED.md", "src/specs/070-hire/x.md"]), [])

    def test_a_package_removed_by_the_diff_is_not_one(self):
        self.assertEqual(self.found(["specs/069-gone/spec.md"]), [])

    def test_a_trailer_names_the_package_of_a_branch_that_leaves_specs_alone(self):
        base = git(self.repo.path, "rev-parse", "HEAD")
        self.package()
        self.package("071-other")
        for trailer in ("Spec: 070", f"Spec: {PKG}"):
            with self.subTest(trailer=trailer):
                ref = git(self.repo.path, "rev-parse", "HEAD")
                self.repo.commit(f"feat: x\n\n{trailer}", name="a.txt")
                self.assertEqual(self.found(["a.txt"], "quick", "--ref", ref, scope="since"), [PKG])
        # The trailer outranks a path of somebody else's package in the same range.
        self.assertEqual(self.found(["specs/071-other/spec.md"], "quick", "--base", base), [PKG])

    def test_a_trailer_of_a_retired_package_falls_back_to_the_paths(self):
        base = git(self.repo.path, "rev-parse", "HEAD")
        self.package(message="feat: x\n\nSpec: 069")
        self.assertEqual(self.found([f"specs/{PKG}/spec.md"], "quick", "--base", base), [PKG])

    def test_a_merged_base_lends_neither_its_trailers_nor_its_paths(self):
        self.package()
        self.branch("feature")
        ref = self.repo.commit("feat: own", name="own.txt")
        git(self.repo.path, "switch", "-q", "main")
        self.package("099-foreign", message="docs: foreign")
        self.repo.commit("feat: foreign\n\nSpec: 099", name="foreign.txt")
        git(self.repo.path, "switch", "-q", "feature")
        self.merge("main")
        paths = ["specs/099-foreign/spec.md", "foreign.txt"]
        since = ("quick", "--ref", ref, "--base", "main")
        self.assertEqual(self.found(paths, *since, scope="since"), [])
        self.repo.commit("feat: own again\n\nSpec: 070", name="own2.txt")
        self.assertEqual(self.found(paths, *since, scope="since"), [PKG])
        self.assertEqual(self.found(["own2.txt"], "quick", "--base", "main"), [PKG])

    def test_a_trailer_of_a_merged_subbranch_is_the_branchs_own(self):
        self.package()
        self.branch("feature")
        self.repo.commit("feat: own", name="own.txt")
        self.branch("sub")
        self.repo.commit("feat: sub\n\nSpec: 070", name="sub.txt")
        git(self.repo.path, "switch", "-q", "feature")
        self.merge("sub")
        self.assertEqual(self.found(["sub.txt", "own.txt"], "quick", "--base", "main"), [PKG])

    def test_since_on_a_branch_already_in_its_base_keeps_its_own_commits(self):
        ref = git(self.repo.path, "rev-parse", "HEAD")
        self.package()
        self.repo.commit("feat: x\n\nSpec: 070", name="a.txt")
        self.assertEqual(self.found(["a.txt"], "quick", "--ref", ref, "--base", "main", scope="since"), [PKG])

    def test_a_commit_of_documents_alone_does_not_name_the_package_under_review(self):
        base = git(self.repo.path, "rev-parse", "HEAD")
        self.package("071-term", message="docs: term\n\nSpec: 071")
        self.package()
        self.repo.commit("feat: x\n\nSpec: 070", name="a.txt")
        self.assertEqual(self.found(["a.txt", "specs/071-term/spec.md"], "quick", "--base", base), [PKG])

    def test_a_number_two_packages_share_names_neither(self):
        base = git(self.repo.path, "rev-parse", "HEAD")
        self.package("002-a")
        self.package("002-b")
        self.repo.commit("feat: x\n\nSpec: 002", name="a.txt")
        self.assertEqual(self.found(["a.txt"], "quick", "--base", base), [])
        self.repo.commit("feat: y\n\nSpec: 002-b", name="b.txt")
        self.assertEqual(self.found(["a.txt", "b.txt"], "quick", "--base", base), ["002-b"])

    def test_absent_for_older_skill_text_and_in_final(self):
        path = self.package()
        self.assertEqual(self.found([path], "final"), "absent")
        self.assertNotIn("spec_packages", self.repo.init_paths([path], "quick", "--code-review-contract"))
        self.assertIsNone(self.repo.init("quick", "--hypothesis-contract")["spec_packages"])


class WidenedHypothesesTest(WideningMixin, Base):
    def test_spec_and_trigger_raise_the_ceiling_to_twelve(self):
        p = self.wide_run(spec_hyps(14), checked=12)
        self.assertEqual(p.returncode, 0, p.stderr)
        line = f"Гипотезы: лимит расширен до 12 (spec {PKG}; миграция: {MIG}) — проверено 12 из 14"
        self.assertIn(line, p.stdout.splitlines())
        self.assertIn(f"- **Гипотезы:** {line[len('Гипотезы: '):]}", self.repo.report())
        self.refused(self.wide_run(spec_hyps(14), checked=13), "проверено 13 гипотез при лимите 12")

    def test_a_trigger_only_the_session_judged_widens_too(self):
        p = self.wide_run(spec_hyps(8), paths=NO_TRIGGER, escalation=f"{ESC_HEAD} branch. Причина: права доступа.")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn(f"(spec {PKG}; права доступа) — проверено 8 из 8", p.stdout)

    def test_without_one_of_the_three_conditions_the_ceiling_stays_six(self):
        cases = {"no spec": dict(spec=False), "no trigger": dict(paths=NO_TRIGGER, cr_role=SKIP_NO_TRIGGER),
                 "explicit prev": dict(extra=("--prev", str(V1)), cr_role=SKIP_PREV)}
        for name, kw in cases.items():
            with self.subTest(name):
                p = self.wide_run(spec_hyps(7), extractor=False, **kw)
                self.refused(p, "проверено 7 гипотез при лимите 6")
                p = self.wide_run(spec_hyps(7), checked=6, extractor=False, **kw)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertNotIn("лимит расширен", p.stdout)

    def test_adr_share_follows_the_widened_ceiling(self):
        adrs = [hyp(f"H{i}", source=f"adr:ADR-{i:03}") for i in range(1, 8)]
        self.assertEqual(self.wide_run(adrs, checked=6).returncode, 0)
        self.refused(self.wide_run(adrs), "проверено 7 ADR-гипотез при доле 6")

    def test_a_widened_run_needs_its_extractor(self):
        self.refused(self.wide_run(spec_hyps(6), extractor=False), "запусти extractor")
        p = self.wide_run(spec_hyps(2))
        self.assertEqual(p.returncode, 0, p.stderr)
        (self.repo.run_dir / "envelopes" / "extractor-1.json").unlink()
        self.refused(self.repo.run("render"), "запусти extractor")

    def test_a_late_extractor_inherits_no_verdict_of_the_readers_hypotheses(self):
        old = spec_hyps(6)
        self.refused(self.wide_run(old, extractor=False), "запусти extractor")
        r = self.repo
        roles = {"roles": [READER, CR_FAILED, EXTRACTOR, CHECKER], "dispositions": {}}
        r.decisions(roles)
        # Numbered like the reader's, they would take over verdicts nobody gave them.
        r.envelope("extractor-1", {"hypotheses": [hyp("H1", source="fix-commit:abc", security=True)] + spec_hyps(5, 2)})
        self.refused(r.run("render"), "id extractor начинаются с E")
        new = [dict(h, id=f"E{i}") for i, h in enumerate(spec_hyps(7), 1)]
        r.envelope("extractor-1", {"hypotheses": new})
        self.refused(r.run("render"), "проверено 0 гипотез требований из 7")
        r.envelope("checker-2", {"verdicts": clean(new)})
        p = r.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("проверено 7 из 7", p.stdout)
        self.assertNotIn("| H1:", r.report())

    def test_a_test_root_only_the_extractor_named_counts(self):
        h = hyp("E1", source="fix-commit:abc", recheck="x")
        r = self.repo
        self.wide_run([h])
        r.envelope("reader-1", reader_env(test_roots=[]))
        r.envelope("checker-1", {"verdicts": [{"id": "E1", "verdict": "CLEAN", "evidence": "tests/ATest.php:3"}]})
        p = r.run("render")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("| 🟢 CLEAN |", r.report())

    def test_older_skill_text_meets_neither_the_extractor_nor_the_floor(self):
        p = self.wide_run(spec_hyps(8), checked=2, extractor=False, flags=())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("лимит расширен", p.stdout)


class RequirementFloorTest(WideningMixin, Base):
    """Closes the debt of 2026-11-09: a ceiling alone let a run send no requirement hypothesis at all."""

    def test_requirement_hypotheses_below_the_limit_are_checked(self):
        fixes = [hyp(f"H{i}", source=f"prev-finding:{i}", recheck="x") for i in range(1, 8)]
        adrs = [hyp(f"H{i}", source=f"adr:ADR-{i:03}") for i in range(8, 11)]
        p = self.wide_run(fixes + adrs, checked=7, spec=False, paths=NO_TRIGGER, extractor=False, cr_role=SKIP_NO_TRIGGER)
        self.refused(p, "проверено 0 гипотез требований из 3, которые помещаются в лимит 6")

    def test_the_widened_ceiling_is_a_floor_too(self):
        self.refused(self.wide_run(spec_hyps(14), checked=6), "проверено 6 гипотез требований из 12")

    def test_adrs_over_their_share_are_not_owed(self):
        adrs = [hyp(f"H{i}", source=f"adr:ADR-{i:03}") for i in range(1, 12)]
        hyps = adrs[:3] + [hyp("H20")] + adrs[3:]
        p = self.wide_run(hyps, checked=4, spec=False, paths=NO_TRIGGER, extractor=False, cr_role=SKIP_NO_TRIGGER)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_a_checker_that_never_answered_does_not_refuse_the_report(self):
        p = self.wide_run(spec_hyps(4), checked=2, checker=LOST_CHECKER)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("**Непроверенные гипотезы:** E3, E4", self.repo.report())

    def test_one_lost_checker_excuses_two_hypotheses_not_the_rest(self):
        self.assertEqual(self.wide_run(spec_hyps(12), checked=10, checker=LOST_CHECKER).returncode, 0)
        self.refused(self.wide_run(spec_hyps(12), checked=9, checker=LOST_CHECKER), "проверено 9 гипотез требований из 12")

    def test_a_full_limit_without_adrs_renders_and_names_them(self):
        # A refusal here could not be repaired: three more verdicts would break the ceiling.
        adrs = [hyp(f"H{i}", source=f"adr:ADR-{i:03}") for i in range(11, 22)]
        p = self.wide_run(spec_hyps(6) + adrs, checked=6, spec=False, paths=NO_TRIGGER, extractor=False,
                          cr_role=SKIP_NO_TRIGGER)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("**Непроверенные гипотезы:** H11, H12", self.repo.report())

    def test_deep_has_the_same_floor(self):
        r = self.repo
        r.init_paths(list(NO_TRIGGER), "deep", "--hypothesis-contract")
        r.envelope("extractor-1", {"hypotheses": spec_hyps(3), "test_roots": ["tests"]})
        r.envelope("checker-1", {"verdicts": clean(spec_hyps(1))})
        r.decisions({"roles": deep_roles() + [CHECKER], "dispositions": {}})
        self.refused(r.run("render"), "проверено 1 гипотез требований из 3")

    def test_a_run_started_without_the_field_keeps_the_old_rule(self):
        p = self.quick(hypotheses=spec_hyps(3), checker=clean(spec_hyps(1)))
        self.assertEqual(p.returncode, 0, p.stderr)


@unittest.skipUnless(old_python_available(), f"{OLD_PYTHON} ниже 3.13 не найден")
class WidenedHypothesesOldPythonTest(WidenedHypothesesTest):
    python = OLD_PYTHON


@unittest.skipUnless(old_python_available(), f"{OLD_PYTHON} ниже 3.13 не найден")
class SpecPackagesOldPythonTest(SpecPackagesTest):
    python = OLD_PYTHON


if __name__ == "__main__":
    unittest.main()
