"""Tests for contract_seam.py — run: python3 -m unittest discover -s ~/.claude/skills/review2/tests -v"""
import importlib.util
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parent / "scripts" / "contract_seam.py"

spec = importlib.util.spec_from_file_location("contract_seam", SCRIPT)
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)

FE_ORIGIN = "ssh://git@gitlab.example.org:2222/team/work-frontend.git"
BE_ORIGIN = "ssh://git@gitlab.example.org:2222/team/work-backend.git"


def git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()


def declaration(origin, surface, contract=None):
    line = f"- **Contract sibling:** {origin} · surface: {', '.join(surface)}"
    if contract:
        line += f" · contract: {', '.join(contract)}"
    return f"# Project\n\n{line}\n"


class Pair:
    """Two git repos under one temp parent, as the author's sibling checkouts sit on disk."""

    def __init__(self, own_dir="work-backend", sib_dir="work-frontend"):
        self.parent = Path(tempfile.mkdtemp()).resolve()
        self.own = self.repo(own_dir, BE_ORIGIN)
        self.sib = self.repo(sib_dir, FE_ORIGIN)

    def repo(self, rel, origin):
        path = self.parent / rel
        path.mkdir(parents=True)
        git(path, "init", "-q", "-b", "main")
        git(path, "config", "user.email", "t@t")
        git(path, "config", "user.name", "t")
        git(path, "remote", "add", "origin", origin)
        return path

    def commit(self, repo, files, subject="c"):
        for name, text in files.items():
            p = repo / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", subject)
        return git(repo, "rev-parse", "HEAD")

    def declare(self, own_surface=("routes/api.php", "app/Http/**"), sib_surface=("src/entities/**/api.ts",)):
        """Own declaration in the working tree, the sibling's committed on its main."""
        self.commit(self.own, {"CLAUDE.md": declaration(FE_ORIGIN, own_surface, ["scramble (api.json, internal-api.json)"])})
        self.commit(self.sib, {"CLAUDE.md": declaration(BE_ORIGIN, sib_surface, ["src/shared/api/generated/openapi.ts"]),
                               "src/entities/app/api.ts": "export const a = 1\nexport const b = 2\n"})

    def cleanup(self):
        shutil.rmtree(self.parent, ignore_errors=True)


class DeclarationTest(unittest.TestCase):
    def test_fields_and_parenthesised_item(self):
        decl, err = cs.parse_declaration(declaration(FE_ORIGIN, ["routes/api.php", "app/Http/**"],
                                                     ["scramble (api.json, internal-api.json)", "docs/specs/*.md"]))
        self.assertIsNone(err)
        self.assertEqual(decl["origin"], FE_ORIGIN)
        self.assertEqual(decl["surface"], ["routes/api.php", "app/Http/**"])
        self.assertEqual(decl["contract"], ["scramble (api.json, internal-api.json)", "docs/specs/*.md"])

    def test_contract_is_optional(self):
        decl, err = cs.parse_declaration(declaration(BE_ORIGIN, ["src/api/**"]))
        self.assertIsNone(err)
        self.assertEqual(decl["contract"], [])

    def test_no_line_is_no_declaration(self):
        self.assertEqual(cs.parse_declaration("# Project\n\nnothing here\n"), (None, None))

    def test_errors(self):
        cases = {
            "- **Contract sibling:** x://h/r.git · contract: a\n": "surface",
            "- **Contract sibling:** x://h/r.git · surface: a · owner: b\n": "owner",
            "- **Contract sibling:**  · surface: a\n": "origin",
            declaration(FE_ORIGIN, ["a"]) + declaration(BE_ORIGIN, ["b"]): "несколько строк Contract sibling",
        }
        for text, needle in cases.items():
            with self.subTest(needle=needle):
                decl, err = cs.parse_declaration(text)
                self.assertIsNone(decl)
                self.assertIn(needle, err)


class OriginTest(unittest.TestCase):
    def test_forms_normalise_to_host_and_path(self):
        self.assertEqual(cs.normalize_origin("ssh://git@gitlab.example.org:2222/team/work-frontend.git"),
                         "gitlab.example.org/team/work-frontend")
        self.assertEqual(cs.normalize_origin("git@github.com:/nofikoff/backend-yousub.git"), "github.com/nofikoff/backend-yousub")
        same = {"git@github.com:nofikoff/X.git", "https://github.com/nofikoff/x", "https://user@github.com/nofikoff/x.git/",
                "ssh://git@github.com/nofikoff/x.git"}
        self.assertEqual({cs.normalize_origin(u) for u in same}, {"github.com/nofikoff/x"})


class GlobTest(unittest.TestCase):
    def test_semantics(self):
        yes = [("src/app/**/videoInfo.ts", "src/app/[tenant]/[lang]/video/[videoId]/videoInfo.ts"),
               ("src/app/**/videoInfo.ts", "src/app/videoInfo.ts"),
               ("app/Http/**", "app/Http/Resources/AppResource.php"),
               ("src/entities/**/api.ts", "src/entities/app/api.ts"),
               ("docs/specs/*.md", "docs/specs/dictionary.md"),
               ("routes/api.php", "routes/api.php")]
        no = [("app/Http/**", "app/Https/x.php"), ("docs/specs/*.md", "docs/specs/a/b.md"),
              ("routes/api.php", "routes/api.php.bak"), ("app/Http/**", "app/Http")]
        for glob, path in yes:
            with self.subTest(glob=glob, path=path):
                self.assertTrue(cs.glob_regex(glob).fullmatch(path))
        for glob, path in no:
            with self.subTest(glob=glob, path=path):
                self.assertIsNone(cs.glob_regex(glob).fullmatch(path))

    def test_touched_keeps_scope_order(self):
        got = cs.touched(["README.md", "app/Http/A.php", "routes/api.php"], ["routes/api.php", "app/Http/**"])
        self.assertEqual(got, ["app/Http/A.php", "routes/api.php"])


class PairingTest(unittest.TestCase):
    def setUp(self):
        self.p = Pair()
        self.p.declare()

    def tearDown(self):
        self.p.cleanup()

    def resolve(self, paths=("app/Http/Resources/AppResource.php",), mode="quick", base=None):
        return cs.resolve(self.p.own, list(paths) if paths is not None else None, mode, base)

    def test_integration_branch_when_no_ticket(self):
        git(self.p.own, "switch", "-q", "-c", "feature-x")
        block = self.resolve()
        self.assertTrue(block["checked"], block)
        self.assertTrue(block["active"])
        self.assertEqual(block["ref"]["name"], "main")
        self.assertEqual(block["ref"]["rule"], "integration: в имени ветки нет ключа тикета")
        self.assertEqual(block["ref"]["sha"], git(self.p.sib, "rev-parse", "HEAD"))
        self.assertEqual(block["sibling"]["name"], "work-frontend")
        self.assertEqual(Path(block["sibling"]["clone"]), self.p.sib)
        self.assertEqual(block["sibling_surface"], ["src/entities/**/api.ts"])
        self.assertEqual(block["own_contract"], ["scramble (api.json, internal-api.json)"])
        self.assertEqual(block["touched"], ["app/Http/Resources/AppResource.php"])
        self.assertEqual(block["dirty_paths"], [])

    def test_ticket_branch_local_or_remote(self):
        git(self.p.own, "switch", "-q", "-c", "TASK-2187-Check-delete")
        git(self.p.sib, "branch", "TASK-2187-Hide-delete-app-stub")
        block = self.resolve()
        self.assertEqual((block["ref"]["name"], block["ref"]["rule"]), ("TASK-2187-Hide-delete-app-stub", "ticket"))
        git(self.p.sib, "branch", "-q", "-m", "TASK-2187-Hide-delete-app-stub", "x")
        git(self.p.sib, "update-ref", "refs/remotes/origin/TASK-2187-remote", "HEAD")
        block = self.resolve()
        self.assertEqual((block["ref"]["name"], block["ref"]["rule"]), ("origin/TASK-2187-remote", "ticket"))

    def test_local_and_remote_copy_are_one_branch(self):
        git(self.p.own, "switch", "-q", "-c", "TASK-2187-x")
        git(self.p.sib, "branch", "TASK-2187-y")
        git(self.p.sib, "update-ref", "refs/remotes/origin/TASK-2187-y", "HEAD")
        block = self.resolve()
        self.assertEqual((block["ref"]["name"], block["ref"]["rule"]), ("TASK-2187-y", "ticket"))

    def test_zero_or_two_ticket_branches_fall_back(self):
        git(self.p.own, "switch", "-q", "-c", "TASK-2184-x")
        self.assertEqual(self.resolve()["ref"]["rule"], "integration: веток TASK-2184 нет")
        git(self.p.sib, "branch", "TASK-2184-a")
        git(self.p.sib, "branch", "TASK-2184-b")
        block = self.resolve()
        self.assertEqual(block["ref"]["name"], "main")
        self.assertEqual(block["ref"]["rule"], "integration: веток TASK-2184 несколько (2)")

    def test_any_upper_case_prefix_is_a_key(self):
        git(self.p.own, "switch", "-q", "-c", "feature/PROJ2-41-export")
        git(self.p.sib, "branch", "PROJ2-41-client")
        self.assertEqual(self.resolve()["ref"]["name"], "PROJ2-41-client")

    def test_lower_case_words_with_a_number_are_not_keys(self):
        for branch in ("fix-the-2-bugs", "from-12-to-13", "task-7-lower"):
            with self.subTest(branch=branch):
                git(self.p.own, "switch", "-q", "-c", branch)
                git(self.p.sib, "branch", f"{branch}-client")
                block = self.resolve()
                self.assertEqual((block["ref"]["name"], block["ref"]["rule"]),
                                 ("main", "integration: в имени ветки нет ключа тикета"))

    def test_other_prefix_with_the_same_number_is_not_a_pair(self):
        git(self.p.own, "switch", "-q", "-c", "TASK-7-x")
        git(self.p.sib, "branch", "PROJ-7-y")
        git(self.p.sib, "branch", "XTASK-7-z")
        block = self.resolve()
        self.assertEqual((block["ref"]["name"], block["ref"]["rule"]), ("main", "integration: веток TASK-7 нет"))

    def test_integration_prefers_the_local_copy_of_the_base(self):
        git(self.p.own, "switch", "-q", "-c", "feature-x")
        old = git(self.p.sib, "rev-parse", "HEAD")
        self.p.commit(self.p.sib, {"later.txt": "x"})
        git(self.p.sib, "update-ref", "refs/remotes/origin/main", old)
        block = self.resolve()
        self.assertEqual(block["ref"]["name"], "main")
        self.assertEqual(block["ref"]["sha"], git(self.p.sib, "rev-parse", "main"))

    def test_first_ticket_key_only(self):
        git(self.p.own, "switch", "-q", "-c", "TASK-2185-TASK-2179-Cross-Link")
        git(self.p.sib, "branch", "TASK-2185-Hide")
        git(self.p.sib, "branch", "TASK-21850-other")
        git(self.p.sib, "branch", "TASK-2179-other")
        self.assertEqual(self.resolve()["ref"]["name"], "TASK-2185-Hide")

    def test_upper_case_word_with_a_number_does_not_hide_the_real_key(self):
        git(self.p.own, "switch", "-q", "-c", "fix/UTF-8-TASK-12")
        git(self.p.sib, "branch", "TASK-12-client")
        block = self.resolve()
        self.assertEqual((block["ref"]["name"], block["ref"]["rule"]), ("TASK-12-client", "ticket"))

    def test_first_key_wins_when_the_sibling_has_a_branch_for_it(self):
        git(self.p.own, "switch", "-q", "-c", "fix/UTF-8-TASK-12")
        git(self.p.sib, "branch", "UTF-8-codec")
        git(self.p.sib, "branch", "TASK-12-client")
        self.assertEqual(self.resolve()["ref"]["name"], "UTF-8-codec")

    def test_no_branch_for_any_key_names_the_first_one(self):
        git(self.p.own, "switch", "-q", "-c", "fix/UTF-8-TASK-12")
        block = self.resolve()
        self.assertEqual((block["ref"]["name"], block["ref"]["rule"]), ("main", "integration: веток UTF-8 нет"))

    def test_repeated_key_is_one_key(self):
        self.assertEqual(cs.ticket_keys(cs.current_branch(self.p.own)), [])
        git(self.p.own, "switch", "-q", "-c", "TASK-3-TASK-3-again")
        self.assertEqual(cs.ticket_keys(cs.current_branch(self.p.own)), ["TASK-3"])

    def test_same_name_branch_is_the_pair(self):
        git(self.p.own, "switch", "-q", "-c", "store-lookup-reason")
        git(self.p.sib, "update-ref", "refs/remotes/origin/store-lookup-reason", "HEAD")
        block = self.resolve(base="main")
        self.assertEqual((block["ref"]["name"], block["ref"]["rule"]), ("origin/store-lookup-reason", "branch"))
        git(self.p.sib, "branch", "store-lookup-reason")
        self.assertEqual(self.resolve()["ref"]["name"], "store-lookup-reason")

    def test_same_name_wins_over_the_ticket_key(self):
        git(self.p.own, "switch", "-q", "-c", "TASK-9-export")
        git(self.p.sib, "branch", "TASK-9-export")
        git(self.p.sib, "branch", "TASK-9-other")
        block = self.resolve()
        self.assertEqual((block["ref"]["name"], block["ref"]["rule"]), ("TASK-9-export", "branch"))

    def test_base_of_this_diff_before_the_integration_branch(self):
        git(self.p.own, "switch", "-q", "-c", "feature-x")
        # default_base takes staging first; the diff runs against main, and so does its pair.
        git(self.p.sib, "branch", "staging")
        for base in ("main", "origin/main"):
            with self.subTest(base=base):
                block = self.resolve(base=base)
                self.assertEqual((block["ref"]["name"], block["ref"]["rule"]),
                                 ("main", "base: в имени ветки нет ключа тикета"))
        block = self.resolve(base="release")
        self.assertEqual((block["ref"]["name"], block["ref"]["rule"]),
                         ("staging", "integration: в имени ветки нет ключа тикета"))

    def test_ticket_key_before_the_base(self):
        git(self.p.own, "switch", "-q", "-c", "TASK-5-x")
        git(self.p.sib, "branch", "TASK-5-y")
        self.assertEqual(self.resolve(base="main")["ref"]["rule"], "ticket")
        git(self.p.sib, "branch", "TASK-5-z")
        self.assertEqual(self.resolve(base="main")["ref"]["rule"], "base: веток TASK-5 несколько (2)")

    def test_detached_head_has_no_ticket(self):
        git(self.p.own, "switch", "-q", "--detach")
        self.assertEqual(self.resolve()["ref"]["rule"], "integration: в имени ветки нет ключа тикета")

    def test_clone_at_depth_two_and_worktrees_are_one_clone(self):
        nested = self.p.parent / "group" / "work-frontend-copy"
        git(self.p.sib, "worktree", "add", "-q", "-b", "wt", str(nested))
        block = self.resolve()
        self.assertTrue(block["checked"], block)
        self.assertEqual(Path(block["sibling"]["clone"]), self.p.sib)
        shutil.rmtree(self.p.sib)
        shutil.rmtree(nested)
        self.p.repo("group/work-frontend-deep", FE_ORIGIN)
        deep = self.p.parent / "group" / "work-frontend-deep"
        self.p.commit(deep, {"CLAUDE.md": declaration(BE_ORIGIN, ["src/**"])})
        block = self.resolve()
        self.assertTrue(block["checked"], block)
        self.assertEqual(Path(block["sibling"]["clone"]), deep)

    def test_two_clones_prefer_the_one_with_the_ticket(self):
        # Sorts before work-frontend, so it is the first clone by path.
        other = self.p.repo("frontend-other", FE_ORIGIN)
        self.p.commit(other, {"CLAUDE.md": declaration(BE_ORIGIN, ["src/**"])})
        git(self.p.own, "switch", "-q", "-c", "TASK-7-x")
        self.assertEqual(Path(self.resolve()["sibling"]["clone"]), other)
        git(self.p.sib, "branch", "TASK-7-y")
        self.assertEqual(Path(self.resolve()["sibling"]["clone"]), self.p.sib)

    def test_not_checked_reasons(self):
        shutil.rmtree(self.p.sib)
        block = self.resolve()
        self.assertEqual(block, {"checked": False, "reason": "клон gitlab.example.org/team/work-frontend рядом не найден"})

    def test_sibling_without_line_or_pointing_elsewhere(self):
        self.p.commit(self.p.sib, {"CLAUDE.md": "# none\n"})
        block = self.resolve()
        self.assertFalse(block["checked"])
        self.assertIn("нет строки Contract sibling", block["reason"])
        self.p.commit(self.p.sib, {"CLAUDE.md": declaration("git@other.test:x/y.git", ["src/**"])})
        block = self.resolve()
        self.assertFalse(block["checked"])
        self.assertIn("other.test/x/y", block["reason"])

    def test_dirty_sibling_surface(self):
        (self.p.sib / "src/entities/app/api.ts").write_text("changed\n", encoding="utf-8")
        (self.p.sib / "README.md").write_text("outside the surface\n", encoding="utf-8")
        self.assertEqual(self.resolve()["dirty_paths"], ["src/entities/app/api.ts"])

    def test_inactive_and_final_and_no_paths(self):
        block = self.resolve(paths=["README.md"])
        self.assertTrue(block["checked"])
        self.assertEqual((block["active"], block["touched"]), (False, []))
        self.assertIsNone(self.resolve(mode="final"))
        self.assertEqual(self.resolve(paths=None), {"checked": False, "reason": "нет списка путей scope"})

    def test_no_declaration_is_no_block(self):
        (self.p.own / "CLAUDE.md").write_text("# plain\n", encoding="utf-8")
        self.assertIsNone(self.resolve())

    def test_unexpected_failure_is_a_reason_not_a_crash(self):
        original = cs.find_clone
        cs.find_clone = lambda *a, **k: 1 / 0
        try:
            block = self.resolve()
        finally:
            cs.find_clone = original
        self.assertFalse(block["checked"])
        self.assertIn("ZeroDivisionError", block["reason"])


class SiblingSiteTest(unittest.TestCase):
    def setUp(self):
        self.p = Pair()
        self.p.declare()
        self.block = cs.resolve(self.p.own, ["routes/api.php"], "quick")

    def tearDown(self):
        self.p.cleanup()

    def test_counted_only_when_path_and_line_exist_at_sha(self):
        text = ("work-frontend@main:src/entities/app/api.ts:2 читает поле; "
                "work-frontend@origin/staging:src/entities/app/api.ts:3 за концом; "
                "work-frontend@main:src/missing.ts:1; other@main:src/entities/app/api.ts:1")
        got = cs.sibling_sites(text, self.block)
        self.assertEqual([s["site"] for s in got if s["ok"]], ["work-frontend@main:src/entities/app/api.ts:2"])
        notes = {s["site"]: s["note"] for s in got if not s["ok"]}
        self.assertIn("за концом", notes["work-frontend@origin/staging:src/entities/app/api.ts:3"])
        self.assertIn("нет на", notes["work-frontend@main:src/missing.ts:1"])
        self.assertIn("не сосед", notes["other@main:src/entities/app/api.ts:1"])

    def test_strip_leaves_own_sites(self):
        text = "work-frontend@main:src/entities/app/api.ts:2 и app/Http/A.php:7"
        self.assertEqual(cs.strip_sibling_sites(text).strip(), "и app/Http/A.php:7")


if __name__ == "__main__":
    unittest.main()
