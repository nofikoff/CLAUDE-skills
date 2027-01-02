"""Task file of the deferred journal: parsing, validation, due times.

Format: specs/024-deferred-task-journal/contracts/task-file.md. Times are local, due times are epoch seconds:
naive datetime.timestamp() takes the first of two repeated hours and moves a skipped one forward.
"""
import os
import re
import subprocess
from datetime import date, datetime, timedelta

ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,58}[a-z0-9]$")
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
HEADER = {
    "title", "project", "kind", "when", "origin", "from", "until", "timeout", "attempts", "budget", "model",
    "lane", "attention_exit", "self_reporting", "fresh", "report",
}
REQUIRED = ("title", "project", "kind", "when", "origin")
CHECK_ONLY = ("budget", "model")
COMMAND_ONLY = ("attention_exit", "self_reporting")
SECTIONS = {"check": ({"Collect", "Norm"}, {"Instructions"}), "command": ({"Command"}, {"Rehearse"})}
DEFAULT_REPORT = "docs/_local/deferred"


class TaskError(ValueError):
    """The file is no valid task; the text is for a person."""


def _time(text):
    try:
        return datetime.strptime(text, "%H:%M").time()
    except ValueError:
        raise TaskError("время `%s` не в форме HH:MM" % text)


def _date(field, text):
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise TaskError("%s: дата `%s` не в форме YYYY-MM-DD" % (field, text))


def _number(field, text, cast, low, high):
    try:
        value = cast(text)
    except ValueError:
        raise TaskError("%s: `%s` не число" % (field, text))
    if not low <= value <= high:
        raise TaskError("%s: %s вне границ %s…%s" % (field, text, low, high))
    return value


def _split(text):
    lines = text.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        raise TaskError("файл не начинается с `---`")
    try:
        end = next(i for i, line in enumerate(lines[1:], 1) if line.strip() == "---")
    except StopIteration:
        raise TaskError("заголовок не закрыт строкой `---`")
    header = {}
    for line in lines[1:end]:
        if not line.strip():
            continue
        key, colon, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if not colon or key not in HEADER:
            raise TaskError("неизвестная строка заголовка: `%s`" % line.strip())
        if key in header:
            raise TaskError("поле `%s` указано дважды" % key)
        if not value:
            raise TaskError("поле `%s` пустое" % key)
        header[key] = value
    sections, name = {}, None
    known = {s for need, may in SECTIONS.values() for s in need | may}
    for line in lines[end + 1:]:
        # Only our own headings split the body: a `## …` line inside a prompt or a heredoc stays where it is.
        heading = line[3:].strip() if line.startswith("## ") else None
        if heading in known:
            if heading in sections:
                raise TaskError("раздел `## %s` указан дважды" % heading)
            name = heading
            sections[name] = []
        elif name is not None:
            sections[name].append(line)
        elif line.strip():
            raise TaskError("текст вне разделов: `%s`" % line.strip()[:60])
    return header, {k: "\n".join(v).strip() for k, v in sections.items()}


class Task:
    def __init__(self, task_id, text):
        if not ID.match(task_id):
            raise TaskError("имя `%s`: нужны строчные латинские буквы, цифры и дефис, 3–60 символов" % task_id)
        self.id = task_id
        header, self.sections = _split(text)
        missing = [k for k in REQUIRED if k not in header]
        if missing:
            raise TaskError("нет полей: %s" % ", ".join(missing))
        self.title, self.origin = header["title"], header["origin"]
        self.project = header["project"]
        if not os.path.isabs(self.project):
            raise TaskError("project: нужен абсолютный путь")
        self.kind = header["kind"]
        if self.kind not in SECTIONS:
            raise TaskError("kind: `check` или `command`")
        foreign = [k for k in (COMMAND_ONLY if self.kind == "check" else CHECK_ONLY) if k in header]
        if foreign:
            raise TaskError("поля не для kind: %s: %s" % (self.kind, ", ".join(foreign)))
        need, may = SECTIONS[self.kind]
        absent = [s for s in sorted(need) if not self.sections.get(s)]
        if absent:
            raise TaskError("нет разделов: %s" % ", ".join("## " + s for s in absent))
        extra = set(self.sections) - need - may
        if extra:
            raise TaskError("разделы не для kind: %s: %s" % (self.kind, ", ".join(sorted(extra))))

        self._when(header["when"])
        self.start = _date("from", header["from"]) if "from" in header else None
        self.until = _date("until", header["until"]) if "until" in header else None
        if self.once and (self.start or self.until):
            raise TaskError("from и until не для `once`")
        if self.start and self.until and self.start > self.until:
            raise TaskError("from позже until")

        self.timeout = _number("timeout", header.get("timeout", "10"), int, 1, 1440) * 60
        self.attempts = _number("attempts", header.get("attempts", "2" if self.kind == "check" else "1"), int, 1, 5)
        self.budget = _number("budget", header.get("budget", "1"), float, 0.05, 20)
        self.model = header.get("model", "sonnet")
        self.lane = header.get("lane", "short")
        if self.lane not in ("short", "long"):
            raise TaskError("lane: `short` или `long`")
        codes = [c for c in re.split(r"[,\s]+", header.get("attention_exit", "")) if c]
        self.attention_exit = {_number("attention_exit", c, int, 1, 254) for c in codes}
        reporting = header.get("self_reporting", "no")
        if reporting not in ("yes", "no"):
            raise TaskError("self_reporting: `yes` или `no`")
        self.self_reporting = reporting == "yes"
        self.fresh = None
        if "fresh" in header:
            match = re.match(r"^(/.+)\s+(\d+)h$", header["fresh"])
            if not match:
                raise TaskError("fresh: нужны абсолютный путь и возраст, например `/path/app.log 26h`")
            self.fresh = (match.group(1), int(match.group(2)) * 3600)
        self.report = os.path.normpath(os.path.join(self.project, os.path.expanduser(header.get("report", DEFAULT_REPORT))))

    def _when(self, text):
        self.when, self.once, self.every = text, None, None
        self.times, self.weekday = [], None
        kind, _, rest = text.partition(" ")
        rest = rest.strip()
        if kind == "once":
            try:
                self.once = datetime.strptime(rest, "%Y-%m-%d %H:%M").timestamp()
            except ValueError:
                raise TaskError("when: `once YYYY-MM-DD HH:MM`")
        elif kind == "daily":
            self.times = sorted({_time(t.strip()) for t in rest.split(",")})
        elif kind == "weekly":
            day, _, at = rest.partition(" ")
            if day not in DAYS:
                raise TaskError("when: день недели один из %s" % ", ".join(DAYS))
            self.weekday, self.times = DAYS.index(day), [_time(at.strip())]
        elif kind == "every":
            match = re.match(r"^(\d+)h$", rest)
            if not match:
                raise TaskError("when: `every Nh`")
            self.every = _number("when", match.group(1), int, 1, 24 * 90) * 3600
        else:
            raise TaskError("when: once, daily, weekly или every")

    def check_place(self):
        """What is checked when the task is filed, not on every pass: the disk may change later."""
        if not os.path.isdir(self.project):
            raise TaskError("нет директории проекта: %s" % self.project)
        # git check-ignore refuses a path outside the repository, which cannot be committed from it either.
        top = subprocess.run(["git", "-C", self.project, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
        if top.returncode == 0:
            root = os.path.realpath(top.stdout.strip())
            target = os.path.join(os.path.realpath(self.report), "x")
            if target.startswith(root + os.sep):
                ignored = subprocess.run(["git", "-C", root, "check-ignore", "-q", target], capture_output=True)
                if ignored.returncode != 0:
                    raise TaskError("папка отчётов отслеживается git: %s" % self.report)

    @property
    def recurring(self):
        return self.once is None

    def due_key(self, due):
        """One due time, one key: by the wall clock, so 10:00 stays the same 10:00 after a flight to another zone."""
        return "@%d" % due if self.every else datetime.fromtimestamp(due).strftime("%Y-%m-%d %H:%M")

    def _in_window(self, day):
        return (not self.start or day >= self.start) and (not self.until or day <= self.until)

    def window_over(self, now):
        return bool(self.until) and now >= datetime.combine(self.until + timedelta(days=1), datetime.min.time()).timestamp()

    def _dues_of(self, day):
        if not self._in_window(day) or (self.weekday is not None and day.weekday() != self.weekday):
            return []
        return [datetime.combine(day, at).timestamp() for at in self.times]

    def latest_due(self, now, activated):
        """The last due time up to now. A recurring task owes nothing from before its activation (FR-021)."""
        if self.once is not None:
            return self.once if self.once <= now else None
        if self.every:
            steps = int((now - activated) // self.every)
            while steps > 0:
                due = activated + steps * self.every
                if self._in_window(date.fromtimestamp(due)):
                    return due
                if self.start and date.fromtimestamp(due) < self.start:
                    return None
                steps -= 1
            return None
        day = date.fromtimestamp(now)
        if self.until and day > self.until:
            day = self.until
        for back in range(8):
            dues = [d for d in self._dues_of(day - timedelta(days=back)) if activated < d <= now]
            if dues:
                return max(dues)
        return None

    def next_due(self, now, activated):
        if self.once is not None:
            return self.once if self.once > now else None
        if self.every:
            due = activated + (int((now - activated) // self.every) + 1) * self.every
            while self.start and date.fromtimestamp(due) < self.start:
                due += self.every
            return due if self._in_window(date.fromtimestamp(due)) else None
        day = date.fromtimestamp(now)
        if self.start and day < self.start:
            day = self.start
        for ahead in range(8):
            dues = [d for d in self._dues_of(day + timedelta(days=ahead)) if d > max(now, activated)]
            if dues:
                return min(dues)
        return None
