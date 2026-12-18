#!/usr/bin/env python3
"""FE↔BE contract seam: the sibling repo, its ref and its surface (contract: ../references/common.md §Contract sibling).

review_run.py loads this module in init (the `contract` block of run.json) and in render (sibling
citations). Every failure of pairing becomes a reason, never an exception: a seam that cannot be
checked must not stop the review.
"""
import re
import subprocess
from pathlib import Path

MARKER = "**Contract sibling:**"
KEYS = ("surface", "contract")
# Case-sensitive on purpose: lower case would make `the-2` or `from-12` a key (ADR-063).
TICKET_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z][A-Z0-9]+-\d+(?!\d)")
CONTRACT_SOURCE = "contract:"
CONTRACT_HYPOTHESIS_CAP = {"quick": 4, "deep": 8}
SIDES = ("here", "sibling", "unknown")
SEARCH_DEPTH = 2
COMMON_SH = Path(__file__).resolve().parents[2] / "speckit-retire" / "scripts" / "common.sh"
SIBLING_SITE_RE = re.compile(r"(?P<name>[\w.-]+)@(?P<ref>[^\s:`'\"()]+):(?P<path>[^\s:`'\"()]+):(?P<line>[1-9]\d*)")
RULE_TICKET = "ticket"
RULE_BRANCH = "branch"
RULE_BASE = "base"


class SeamError(Exception):
    """A seam that cannot be checked; the message is the receipt's reason."""


# ---------------------------------------------------------------- declaration

def split_items(value):
    """`a, b (c, d)` → ['a', 'b (c, d)']: a comma inside parentheses belongs to its item."""
    items, depth, cur = [], 0, ""
    for ch in value:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            items.append(cur)
            cur = ""
            continue
        cur += ch
    items.append(cur)
    return [i.strip().strip("`").strip() for i in items if i.strip().strip("`").strip()]


def parse_declaration(text):
    """(declaration, None) · (None, error) · (None, None) when the file declares no sibling."""
    lines = [l for l in text.splitlines() if MARKER in l]
    if not lines:
        return None, None
    if len(lines) > 1:
        return None, "несколько строк Contract sibling"
    parts = [p.strip() for p in lines[0].split(MARKER, 1)[1].split(" · ")]
    origin = parts[0].strip("` ")
    if not origin:
        return None, "пустой origin"
    decl = {"origin": origin, "surface": [], "contract": []}
    for part in parts[1:]:
        key, sep, value = part.partition(":")
        key = key.strip()
        if not sep or key not in KEYS:
            return None, f"неизвестное поле `{key}`"
        decl[key] = split_items(value)
    if not decl["surface"]:
        return None, "нет поля surface"
    return decl, None


def normalize_origin(url):
    """host/path, lowercase: user, port, scheme and `.git` name the way of access, not the repository."""
    u = url.strip()
    m = re.match(r"^[a-z][a-z0-9+.-]*://(?:[^@/]+@)?(?P<host>[^/:]+)(?::\d+)?(?P<path>/.*)$", u, re.I) \
        or re.match(r"^(?:[^@/]+@)?(?P<host>[^/:]+):(?P<path>.+)$", u)
    if not m:
        return u.rstrip("/").lower()
    path = m.group("path").strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    return f"{m.group('host')}/{path}".lower()


def glob_regex(glob):
    """Full-path match: `**` spans zero or more directories (one or more at the end), `*` stays in a segment."""
    segs = glob.strip("/").split("/")
    out = ""
    for i, seg in enumerate(segs):
        last = i == len(segs) - 1
        if seg == "**":
            out += ".+" if last else "(?:[^/]+/)*"
            continue
        out += "[^/]*".join(map(re.escape, seg.split("*"))) + ("" if last else "/")
    return re.compile(out)


def touched(paths, globs):
    regs = [glob_regex(g) for g in globs]
    return [p for p in paths if any(r.fullmatch(p) for r in regs)]


# ---------------------------------------------------------------- git

def git(cwd, *args, check=True):
    proc = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True)
    if proc.returncode != 0:
        if check:
            msg = proc.stderr.decode("utf-8", errors="replace").strip().splitlines()
            raise SeamError(f"git {args[0]} в {cwd}: {msg[-1] if msg else proc.returncode}")
        return None
    return proc.stdout.decode("utf-8", errors="replace")


def common_dir(path):
    out = git(path, "rev-parse", "--git-common-dir", check=False)
    if out is None:
        return None
    p = Path(out.strip())
    return (p if p.is_absolute() else Path(path) / p).resolve()


# ---------------------------------------------------------------- pairing

def find_clone(top, origin):
    """[(clone path, common dir)] of every clone of `origin` 1–2 levels under top's parent, worktrees folded."""
    own = common_dir(top)
    found = {}
    level = [top.parent]
    for _ in range(SEARCH_DEPTH):
        nxt = []
        for d in level:
            try:
                children = sorted(c for c in d.iterdir() if c.is_dir() and not c.name.startswith("."))
            except OSError:
                continue
            nxt += children
            for c in children:
                if not (c / ".git").exists():
                    continue
                url = git(c, "remote", "get-url", "origin", check=False)
                if url is None or normalize_origin(url) != origin:
                    continue
                cd = common_dir(c)
                if cd is None or cd == own or cd in found:
                    continue
                # A linked worktree stands for its clone: the main checkout is what the author knows by name.
                main = cd.parent if cd.name == ".git" and cd.parent.is_dir() else c
                found[cd] = main
        level = nxt
    return sorted(((p, cd) for cd, p in found.items()), key=lambda x: str(x[0]))


def branches(clone):
    """{name: ref}: a local branch wins over its origin/ copy, which is the same branch."""
    out = git(clone, "for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes/origin")
    local, remote = {}, {}
    for ref in out.split():
        if ref.startswith("refs/heads/"):
            name = ref[len("refs/heads/"):]
            local[name] = name
        elif ref.startswith("refs/remotes/origin/") and ref != "refs/remotes/origin/HEAD":
            name = ref[len("refs/remotes/origin/"):]
            remote[name] = "origin/" + name
    remote.update(local)
    return remote


def integration_branch(clone):
    """The canonical base order, called rather than copied; common.sh's top level only assigns variables."""
    proc = subprocess.run(["bash", "-c", '. "$1"; default_base', "_", str(COMMON_SH)], cwd=str(clone),
                          capture_output=True, text=True)
    ref = proc.stdout.strip()
    if proc.returncode != 0 or not ref:
        raise SeamError(f"ветка интеграции соседа {clone} не определена")
    return ref


def current_branch(top):
    """This repo's branch name; None on a detached HEAD."""
    branch = (git(top, "rev-parse", "--abbrev-ref", "HEAD", check=False) or "").strip()
    return branch if branch and branch != "HEAD" else None


def ticket_keys(branch):
    """Every ticket key of a branch name, whole (`TASK-2187`), in name order; none without a branch."""
    if not branch:
        return []
    return list(dict.fromkeys(m.group(0) for m in TICKET_RE.finditer(branch)))


def pick_ref(clone, branch=None, base=None):
    """(ref record, local branch name or None) per ../references/common.md §Contract sibling, step 2.

    The first key the sibling has a branch for is the key: an upper-case word with a number ahead of the
    real key (`fix/UTF-8-TASK-12`) must not hide it. No key has a branch → the first one names the reason.
    """
    names = branches(clone)
    keys = ticket_keys(branch)
    key = keys[0] if keys else None
    hits = []
    for candidate in keys:
        pat = re.compile(rf"(?<![A-Za-z0-9]){re.escape(candidate)}(?!\d)")
        hits = sorted(n for n in names if pat.search(n))
        if hits:
            key = candidate
            break
    base_name = base[len("origin/"):] if base and base.startswith("origin/") else base
    if branch and branch in names:
        ref, rule = names[branch], RULE_BRANCH
    elif len(hits) == 1:
        ref, rule = names[hits[0]], RULE_TICKET
    else:
        if not key:
            note = "в имени ветки нет ключа тикета"
        elif not hits:
            note = f"веток {key} нет"
        else:
            note = f"веток {key} несколько ({len(hits)})"
        # This diff's base, under the same name at the sibling: both sides of one change merge into one branch.
        if base_name and base_name in names:
            ref, rule = names[base_name], f"{RULE_BASE}: {note}"
        else:
            ref, rule = integration_branch(clone), f"integration: {note}"
            # Same rule as a ticket branch: without a fetch the local copy holds at least the author's own commits.
            if ref.startswith("origin/") and names.get(ref[len("origin/"):]) == ref[len("origin/"):]:
                ref = ref[len("origin/"):]
    sha, _, day = git(clone, "log", "-1", "--format=%H%x09%cs", ref).strip().partition("\t")
    local = ref if not ref.startswith("origin/") and ref in names else None
    return {"name": ref, "sha": sha, "date": day, "rule": rule}, local


def sibling_declaration(clone, ref, own_origin):
    text = git(clone, "show", f"{ref['sha']}:CLAUDE.md", check=False)
    if text is None:
        raise SeamError(f"у соседа на {ref['name']} нет CLAUDE.md")
    decl, err = parse_declaration(text)
    if err:
        raise SeamError(f"строка Contract sibling соседа на {ref['name']}: {err}")
    if decl is None:
        raise SeamError(f"у соседа на {ref['name']} нет строки Contract sibling")
    theirs = normalize_origin(decl["origin"])
    if theirs != own_origin:
        raise SeamError(f"строка Contract sibling соседа указывает на {theirs}, а не на этот repo")
    return decl


def dirty_paths(clone, branch, surface):
    """Uncommitted sibling files under its surface, in the worktree where the chosen branch is checked out."""
    if branch is None:
        return []
    tree, here = None, None
    for line in git(clone, "worktree", "list", "--porcelain").splitlines():
        if line.startswith("worktree "):
            here = line[len("worktree "):]
        elif line == f"branch refs/heads/{branch}":
            tree = here
    if tree is None:
        return []
    out = git(tree, "status", "--porcelain", "--", *[f":(glob){g}" for g in surface], check=False) or ""
    return sorted(l[3:] for l in out.splitlines() if len(l) > 3)


def choose(clones, branch, base):
    """The clone whose refs hold this branch's pair (same name or one ticket branch), else the first by path."""
    picked = []
    for path, cd in clones:
        ref, local = pick_ref(path, branch, base)
        if ref["rule"] in (RULE_BRANCH, RULE_TICKET):
            return path, cd, ref, local
        picked.append((path, cd, ref, local))
    return picked[0]


def resolve(top, scope_paths, mode, base=None):
    """The run.json `contract` block (../references/common.md §Contract sibling), or None when there is nothing to pair."""
    top = Path(top)
    if mode == "final":
        return None
    try:
        text = (top / "CLAUDE.md").read_text(encoding="utf-8")
    except OSError:
        return None
    decl, err = parse_declaration(text)
    if decl is None and err is None:
        return None
    try:
        if err:
            raise SeamError(f"строка Contract sibling: {err}")
        if scope_paths is None:
            raise SeamError("нет списка путей scope")
        own_url = git(top, "remote", "get-url", "origin", check=False)
        if own_url is None:
            raise SeamError("у этого repo нет origin")
        own_origin = normalize_origin(own_url)
        target = normalize_origin(decl["origin"])
        clones = find_clone(top, target)
        if not clones:
            raise SeamError(f"клон {target} рядом не найден")
        clone, cd, ref, local = choose(clones, current_branch(top), base)
        sib = sibling_declaration(clone, ref, own_origin)
        hit = touched(scope_paths, decl["surface"])
        return {
            "checked": True, "active": bool(hit),
            "sibling": {"name": target.rsplit("/", 1)[-1], "origin": target, "clone": str(clone), "common_dir": str(cd)},
            "ref": ref,
            "own_surface": decl["surface"], "sibling_surface": sib["surface"],
            "own_contract": decl["contract"], "sibling_contract": sib["contract"],
            "dirty_paths": dirty_paths(clone, local, sib["surface"]),
            "touched": hit,
        }
    except SeamError as e:
        return {"checked": False, "reason": str(e)}
    except Exception as e:  # noqa: BLE001 — pairing never fails init (the module docstring)
        return {"checked": False, "reason": f"сбой связки: {type(e).__name__}: {e}"}


# ---------------------------------------------------------------- citations

def sibling_sites(text, block):
    """[{site, ok, note}] for every `<name>@<ref>:<path>:<line>` in text, checked at the sha init recorded."""
    out = []
    for m in SIBLING_SITE_RE.finditer(text or ""):
        site = m.group(0)
        if not block or not block.get("checked"):
            out.append({"site": site, "ok": False, "note": f"`{site}`: шов не проверен в этом прогоне"})
            continue
        if m.group("name") != block["sibling"]["name"]:
            out.append({"site": site, "ok": False, "note": f"`{site}`: не сосед ({block['sibling']['name']})"})
            continue
        sha = block["ref"]["sha"]
        blob = git(block["sibling"]["clone"], "cat-file", "-p", f"{sha}:{m.group('path')}", check=False)
        if blob is None:
            out.append({"site": site, "ok": False, "note": f"`{site}`: пути нет на {sha[:7]}"})
            continue
        lines = blob.count("\n") + (1 if blob and not blob.endswith("\n") else 0)
        if int(m.group("line")) > lines:
            out.append({"site": site, "ok": False, "note": f"`{site}`: строка за концом файла ({lines} строк на {sha[:7]})"})
            continue
        out.append({"site": site, "ok": True, "note": None})
    return out


def strip_sibling_sites(text):
    """The text with sibling citations removed, so the generic site pattern never counts their inner path as ours."""
    return SIBLING_SITE_RE.sub("", text or "")
