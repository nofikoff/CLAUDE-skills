#!/usr/bin/env python3
"""Terminology scan of Russian prose — rules/response-style.md §Terminology, §Before sending 1–2.

Registered as `python3 -I ~/.claude/hooks/terminology_scan.py` on three events; never blocks:
  Stop              scan last_assistant_message; hits → pending/<session_id>.json; every
                    Russian reply → one line in log.jsonl (the rate the rules audit measures).
  UserPromptSubmit  pending hits for this session → additionalContext for the next reply, then drop.
  PostToolUse       Edit|Write of a .md/.html file → scan only the text that write added (Edit
                    `new_string`, Write `content`) → additionalContext, so it is fixed before the
                    turn ends. Old text is left alone: a merged ADR must not be rewritten.
Stop cannot reach the model without forcing another turn (hooks.md #stop-decision-control), and the
reply is already on screen by then — hence the hand-off to the next prompt instead of a block.

State: ~/.claude/terminology-scan/. Any failure → exit 0 with no output (fail open).
"""
import json
import os
import re
import sys
import time

STATE_DIR = os.path.join(os.path.expanduser("~"), ".claude", "terminology-scan")
MAX_FILE_BYTES = 2_000_000
MAX_REPORTED = 10

# Raw audit data quotes transcripts verbatim. Rules and skills are scanned: their banned-form
# examples sit in «…» or backticks, which the scan masks.
QUOTING_PATHS = (os.path.join(os.path.expanduser("~"), ".claude", "docs", "_local", "rules-audit") + os.sep,)

# A hyphen counts only before a bare inflection ending (push-ит, iOS-а): latin + hyphen + a real
# Russian noun (QR-код, SSH-ключ, unit-тест) is ordinary Russian spelling, not a splice.
ENDINGS = (r"ится|ятся|ется|ются|ами|ями|ого|ому|ешь|ишь|ать|ять|ить|еть|ила|ило|или|ена|ено|ены|"
           r"ит|ят|ет|ут|ют|ил|ем|им|ом|ой|ей|ам|ям|ах|ях|ов|ев|ую|ая|ое|ые|ых|ым|ий|ен|а|я|у|ю|ы|и|е")
CHECKS = {
    "latin_inflected": re.compile(r"\b[A-Za-z][A-Za-z0-9]+(?:['’][а-яё]+|-(?:" + ENDINGS + r")(?![\w-]))"),
    "transliteration": re.compile(
        r"(?<![\w-])(деплой\w*|задеплои\w*|передеплои\w*|билд(?:а|у|ом|е|ы|ов)?|снапшот\w*|таймаут\w*|"
        r"бэк(?:а|у|ом|е)?|фронт(?:а|у|ом|е)?|фид(?:а|у|ом|е|ы|ов)?|роут(?:а|у|ом|е|ы|ов|инг\w*)?|"
        r"трекинг\w*|чанк\w*|дашборд\w*|канвас\w*|докблок\w*)(?![\w-])",
        re.I,
    ),
    "slang": re.compile(
        r"(?<![\w-])(ручк(?:а|е|ой|и|у)|морд(?:а|е|у)|витрин(?:а|ы|е|у)|приклеи(?:тся|лись|лась)|"
        r"доед(?:ет|ут)|доехал\w*|доезжает|мастерит|мастерят|прозвонено|прозвонил\w*)(?![\w-])",
        re.I,
    ),
}
LABELS = {"latin_inflected": "латиница с кириллическим окончанием",
          "transliteration": "транслитерация", "slang": "сленг вместо термина"}

FENCE_RE = re.compile(r"```.*?```|~~~.*?~~~", re.S)
INLINE_CODE_RE = re.compile(r"`[^`\n]*`")
QUOTE_RE = re.compile(r"«[^»\n]*»")
URL_RE = re.compile(r"https?://\S+")
HTML_DROP_RE = re.compile(r"<(script|style|code|pre)\b.*?</\1>", re.S | re.I)
HTML_TAG_RE = re.compile(r"<[^>]+>")
CYR_RE = re.compile(r"[а-яё]", re.I)


def blank(match):
    # Keep newlines so line numbers survive the masking.
    return re.sub(r"[^\n]", " ", match.group(0))


def prose_of(text, is_html=False):
    if is_html:
        text = HTML_DROP_RE.sub(blank, text)
        text = HTML_TAG_RE.sub(blank, text)
    for rx in (FENCE_RE, INLINE_CODE_RE, QUOTE_RE, URL_RE):
        text = rx.sub(blank, text)
    return text


def scan(text, is_html=False):
    """Return [(kind, word, line_no)] for prose outside code, quotes and markup."""
    prose = prose_of(text, is_html)
    if not CYR_RE.search(prose):
        return []
    hits = []
    for line_no, line in enumerate(prose.split("\n"), 1):
        for kind, rx in CHECKS.items():
            for m in rx.finditer(line):
                hits.append((kind, m.group(0), line_no))
    return hits


def summary(hits):
    seen, words = set(), []
    for kind, word, _ in hits:
        key = word.lower()
        if key not in seen:
            seen.add(key)
            words.append(f"{word} ({LABELS[kind]})")
    return ", ".join(words[:MAX_REPORTED])


def pending_path(session_id):
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", session_id)
    return os.path.join(STATE_DIR, "pending", f"{safe}.json")


def on_stop(payload):
    text = payload.get("last_assistant_message") or ""
    session_id = payload.get("session_id") or ""
    if not text or not session_id or not CYR_RE.search(text):
        return None
    hits = scan(text)
    os.makedirs(os.path.join(STATE_DIR, "pending"), exist_ok=True)
    counts = {k: sum(1 for h in hits if h[0] == k) for k in CHECKS}
    # cwd and permission_mode let a before/after comparison drop ~/.claude (it quotes the forms on
    # purpose) and non-interactive runs.
    with open(os.path.join(STATE_DIR, "log.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "session": session_id,
                             "cwd": payload.get("cwd"), "permission_mode": payload.get("permission_mode"),
                             "chars": len(text), **counts}) + "\n")
    if hits:
        # Several Stops can pass without a prompt (task notifications re-invoke the model): merge.
        path = pending_path(session_id)
        earlier = ""
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                earlier = json.load(fh).get("summary", "")
        found = summary(hits)
        merged = ", ".join(dict.fromkeys(p for p in (earlier + ", " + found).split(", ") if p))
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"summary": merged}, fh, ensure_ascii=False)
    return None


def on_prompt(payload):
    session_id = payload.get("session_id") or ""
    if not session_id:
        return None
    path = pending_path(session_id)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        found = json.load(fh).get("summary", "")
    os.remove(path)
    if not found:
        return None
    return {"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": (
        f"terminology_scan: в прошлом ответе нарушен §Terminology (rules/response-style.md): {found}. "
        "Латиница не склоняется, транслитерация заменяется латиницей или русским словом.")}}


def added_text(tool_input, path):
    """(text the write added, line offset of that text in the file or None)."""
    if isinstance(tool_input.get("new_string"), str):
        added = tool_input["new_string"]
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                whole = fh.read()
        except OSError:
            return added, None
        at = whole.find(added) if added else -1
        return added, (whole.count("\n", 0, at) if at >= 0 else None)
    if isinstance(tool_input.get("content"), str):
        return tool_input["content"], 0
    return None, None


def on_post_tool(payload):
    tool_input = payload.get("tool_input") or {}
    path = tool_input.get("file_path") or ""
    lower = path.lower()
    if not lower.endswith((".md", ".html", ".htm")) or path.startswith(QUOTING_PATHS):
        return None
    text, offset = added_text(tool_input, path)
    if not text or len(text.encode("utf-8", "replace")) > MAX_FILE_BYTES:
        return None
    hits = scan(text, is_html=not lower.endswith(".md"))
    if not hits:
        return None
    where = (lambda n: f"строка {n + offset}") if offset is not None else (lambda n: "в новом тексте")
    shown = "; ".join(f"{where(n)}: {w}" for _, w, n in hits[:MAX_REPORTED])
    more = f" (и ещё {len(hits) - MAX_REPORTED})" if len(hits) > MAX_REPORTED else ""
    return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": (
        f"terminology_scan: {os.path.basename(path)} нарушает §Terminology (rules/response-style.md) — "
        f"{shown}{more}. Исправь до конца хода.")}}


HANDLERS = {"Stop": on_stop, "UserPromptSubmit": on_prompt, "PostToolUse": on_post_tool}


def main():
    try:
        payload = json.load(sys.stdin)
        handler = HANDLERS.get(payload.get("hook_event_name"))
        out = handler(payload) if handler else None
        if out:
            sys.stdout.write(json.dumps(out, ensure_ascii=False))
    except Exception:  # noqa: BLE001 — a scan must never break a session
        pass
    sys.exit(0)


if __name__ == "__main__":
    main()
