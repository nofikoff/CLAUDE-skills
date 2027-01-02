#!/usr/bin/env python3
"""Deferred tasks of every project on this Mac. Commands: specs/024-deferred-task-journal/contracts/cli.md."""
import argparse
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import later_run  # noqa: E402
from later_store import Store, stamp  # noqa: E402
from later_task import Task, TaskError  # noqa: E402

HOME = os.environ.get("LATER_HOME") or os.path.expanduser("~/.claude/deferred")
LABEL = "local.claude.deferred"
PLIST = os.path.expanduser("~/Library/LaunchAgents/%s.plist" % LABEL)
STATUS = {"paused": "на паузе", "active": "ждёт", "done": "выполнена", "stopped": "ОСТАНОВЛЕНА", "cancelled": "отменена"}
OUTCOME = {None: "идёт", "ok": "норма", "attention": "нужен автор", "failed": "сбой", "interrupted": "оборвана", "transient": "ждёт доступа"}


def refuse(text):
    print(text, file=sys.stderr)
    return 1


def add(store, args):
    task_id = os.path.splitext(os.path.basename(args.file))[0]
    try:
        with open(args.file, encoding="utf-8") as fh:
            text = fh.read()
        task = Task(task_id, text)
        task.check_place()
    except (OSError, UnicodeDecodeError, TaskError) as exc:
        return refuse("%s: %s" % (task_id, exc))
    now = time.time()
    if not task.recurring and task.once < now - 7 * 86400:
        return refuse("%s: срок %s прошёл больше недели назад" % (task_id, stamp(task.once)))
    if task.recurring and task.window_over(now):
        return refuse("%s: окно уже закончилось" % task_id)
    with store.transaction():
        if store.state(task_id) and not args.replace:
            return refuse("%s: такая задача уже есть; `--replace` заменит её" % task_id)
        if any(r["ended"] is None for r in store.runs(task_id)):
            return refuse("%s: сейчас выполняется, заменить нельзя" % task_id)
        fd, temp = tempfile.mkstemp(dir=store.tasks_dir, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(temp, store.path(task_id))
        store.register(task_id, args.paused, now)
    first = task.next_due(now, now)
    when = "на паузе, включит `activate %s`" % task_id if args.paused else (
        "первый запуск %s" % stamp(first) if first else "запуск в ближайшие 15 минут")
    print("%s: поставлена, %s" % (task_id, when))
    if not args.paused and heartbeat_age() is None:
        print("ВНИМАНИЕ: запускатель не установлен, выполни `later.py install`")
    return 0


def describe(store, state, now):
    last = (store.runs(state["id"], limit=1) or [None])[0]
    result = "ещё не запускалась" if last is None else "%s %s" % (stamp(last["started"]), OUTCOME[last["outcome"]])
    try:
        task = store.load(state["id"])
    except TaskError as exc:
        return "?", "файл испорчен: %s" % exc, "-", result
    due, _ = store.pending(task, state, now)
    nearest = "ждёт запуска" if due else None
    if nearest is None and state["status"] in ("active", "stopped"):
        ahead = task.next_due(now, state["activated_at"])
        nearest = stamp(ahead) if ahead else None
    return os.path.basename(task.project.rstrip("/")), task.title, nearest or "-", result


def show_list(store, args):
    now, shown = time.time(), 0
    for state in store.states():
        if not args.all and state["status"] in ("done", "cancelled"):
            continue
        shown += 1
        project, title, due, result = describe(store, state, now)
        print("%s  [%s]  %s" % (state["id"], STATUS[state["status"]], title))
        print("    проект: %s · следующий срок: %s · последний запуск: %s" % (project, due, result))
        if state["reason"]:
            print("    причина: %s" % state["reason"][:200])
    if not shown:
        print("Задач нет.")
    return 0


def show(store, args):
    state = store.state(args.id)
    if not state:
        return refuse("нет задачи %s" % args.id)
    print("%s: %s" % (args.id, STATUS[state["status"]]))
    try:
        with open(store.path(args.id), encoding="utf-8") as fh:
            print(fh.read().rstrip())
    except OSError:
        print("(файла нет)")
    for run in store.runs(args.id, limit=10):
        cost = "" if run["cost"] is None else " · %.2f USD" % run["cost"]
        print("\n%s · %s%s" % (stamp(run["started"]), OUTCOME[run["outcome"]], cost))
        for value in (run["summary"], run["report"]):
            if value:
                print("  %s" % value)
    return 0


def move(store, args):
    target, allowed = {
        "activate": ("active", ("paused",)), "resume": ("active", ("stopped",)),
        "cancel": ("cancelled", ("paused", "active", "stopped")),
    }[args.command]
    with store.transaction():
        state, now = store.state(args.id), time.time()
        if not state:
            return refuse("нет задачи %s" % args.id)
        if state["status"] not in allowed:
            return refuse("%s: сейчас «%s», это действие не для неё" % (args.id, STATUS[state["status"]]))
        if args.command == "cancel":
            store.set(args.id, status=target, reason=None)
        elif args.command == "activate":
            store.activate(args.id, target, now)
        else:
            store.resume(args.id)
    print("%s: %s" % (args.id, STATUS[target]))
    return 0


def rehearse(store, args):
    try:
        task = store.load(args.id)
    except TaskError as exc:
        return refuse("%s: %s" % (args.id, exc))
    if task.kind == "command" and not task.sections.get("Rehearse"):
        return refuse("%s: у команды нет раздела `## Rehearse`, а сама она может что-то изменить" % args.id)
    now = time.time()
    folder = os.path.join(store.home, "runs", "rehearse-%s-%d" % (task.id, now))
    result, body = later_run.execute(task, now, folder, later_run.config(store.home), now, rehearse=True)
    cost = "" if result.cost is None else " · %.2f USD" % result.cost
    print("%s%s\n%s\n" % (OUTCOME[result.outcome], cost, result.summary))
    if body:
        print(body)
    print("Данные: %s" % folder)
    return 0 if result.outcome in ("ok", "attention") else 1


def heartbeat_age():
    try:
        return time.time() - os.path.getmtime(os.path.join(HOME, "heartbeat"))
    except OSError:
        return None


def status(store, args):
    loaded = subprocess.run(["/bin/launchctl", "print", "gui/%d/%s" % (os.getuid(), LABEL)], capture_output=True).returncode == 0
    age = heartbeat_age()
    print("запускатель: %s" % ("загружен" if loaded else "НЕ загружен"))
    print("последний проход: %s" % ("не было" if age is None else "%d мин назад" % (age // 60)))
    for run in store.db.execute("SELECT * FROM runs WHERE ended IS NULL"):
        print("идёт: %s с %s" % (run["task"], stamp(run["started"])))
    waiting = store.unsent()
    print("неотправленных сообщений: %d" % len(waiting))
    if not later_run.config(store.home).get("notify"):
        print("ВНИМАНИЕ: в config.json нет `notify`, сообщения не уходят")
    return 0 if loaded and age is not None and age < 3600 else 1


def install(store, args):
    conf = later_run.config(store.home)
    node = shutil.which("node")
    extra = [os.path.dirname(node)] if node else []
    path = ":".join(extra + [os.path.expanduser("~/.local/bin"), "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin"])
    if conf.get("path") != path:
        conf["path"] = path
        target = os.path.join(store.home, "config.json")
        fd, temp = tempfile.mkstemp(dir=store.home)  # 0600 from the start
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            later_run.json.dump(conf, fh, ensure_ascii=False, indent=1)
        os.replace(temp, target)
    log = os.path.join(store.home, "logs", "tick.log")
    plist = {
        "Label": LABEL, "ProgramArguments": ["/usr/bin/python3", os.path.abspath(__file__), "tick"],
        "StartCalendarInterval": [{"Minute": m} for m in (0, 15, 30, 45)], "RunAtLoad": True, "AbandonProcessGroup": True,
        "StandardOutPath": log, "StandardErrorPath": log,
    }
    target = "gui/%d" % os.getuid()
    subprocess.run(["/bin/launchctl", "bootout", "%s/%s" % (target, LABEL)], capture_output=True)
    with open(PLIST, "wb") as fh:
        plistlib.dump(plist, fh)
    for _ in range(10):  # bootout returns before the old job is gone
        done = subprocess.run(["/bin/launchctl", "bootstrap", target, PLIST], capture_output=True, text=True)
        if done.returncode == 0:
            print("установлен: %s" % PLIST)
            return 0
        time.sleep(0.5)
    return refuse("launchctl: %s" % done.stderr.strip())


def uninstall(store, args):
    subprocess.run(["/bin/launchctl", "bootout", "gui/%d/%s" % (os.getuid(), LABEL)], capture_output=True)
    # The heartbeat goes too: hooks/harness_selftest.py reads an old one as a runner that fell silent.
    for path in (PLIST, os.path.join(store.home, "heartbeat")):
        if os.path.exists(path):
            os.remove(path)
    print("снят; задачи и журнал остались в %s" % store.home)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="later.py")
    commands = parser.add_subparsers(dest="command", required=True)
    filing = commands.add_parser("add")
    filing.add_argument("file")
    filing.add_argument("--paused", action="store_true")
    filing.add_argument("--replace", action="store_true")
    commands.add_parser("list").add_argument("--all", action="store_true")
    for name in ("show", "rehearse", "activate", "cancel", "resume"):
        commands.add_parser(name).add_argument("id")
    for name in ("status", "install", "uninstall", "tick"):
        commands.add_parser(name)
    commands.add_parser("work").add_argument("lane", choices=later_run.LANES)
    args = parser.parse_args(argv)
    if args.command == "tick":
        later_run.tick(HOME)
        return 0
    if args.command == "work":
        later_run.work(HOME, args.lane)
        return 0
    handlers = {"add": add, "list": show_list, "show": show, "rehearse": rehearse, "activate": move, "cancel": move,
                "resume": move, "status": status, "install": install, "uninstall": uninstall}
    return handlers[args.command](Store(HOME), args)


if __name__ == "__main__":
    sys.exit(main())
