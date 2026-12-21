# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=2,<3"]
# ///
"""Duet mailbox daemon: journal of every interactive Claude Code session, MCP tools for Duet.

Design and contracts: specs/023-duet-mailbox/ (plan.md, contracts/). Runs under launchd via `uv run --script`.
"""
from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
import logging.handlers
import os
import sys
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))  # `uv run --script` puts only the script's interpreter on the path

import uvicorn  # noqa: E402
from mcp.server import MCPServer  # noqa: E402
from starlette.applications import Starlette  # noqa: E402

from duet_mailbox import VERSION, config, http, redact, sessions, tools  # noqa: E402
from duet_mailbox.intake import Delivery, Intake  # noqa: E402
from duet_mailbox.protocol import ProcessCheckError  # noqa: E402
from duet_mailbox.spool import SpoolIntake  # noqa: E402
from duet_mailbox.store import Store  # noqa: E402

log = logging.getLogger("duet_mailbox.server")

LIVENESS_SECONDS = 60
SCRUB_SECONDS = 60
SPOOL_SECONDS = 60
PURGE_SECONDS = 3600
LOG_BYTES = 1 << 20
LOG_BACKUPS = 3
# Requests still open after SIGTERM are cancelled after this long. launchd kills the `uv` wrapper about 5 s after
# SIGTERM; a server still draining then outlives it holding hook.sock, and every restart fails on it.
SHUTDOWN_SECONDS = 2

Job = Callable[[], Any]


class Scheduler:
    """Periodic jobs of the mailbox, registered as (interval, function).

    A job runs at start and then `interval` seconds after its previous run ended, so a slow run never overlaps
    the next. A synchronous job runs in a thread: store writes must not stall the socket loop. A failing run is
    logged and the schedule goes on.
    """

    def __init__(self) -> None:
        self.jobs: list[tuple[float, str, Job]] = []
        self._tasks: list[asyncio.Task] = []

    def every(self, interval: float, job: Job, *, name: str) -> None:
        if self._tasks:
            raise RuntimeError("jobs are registered before start")
        self.jobs.append((interval, name, job))

    async def _loop(self, interval: float, name: str, job: Job) -> None:
        while True:
            try:
                if inspect.iscoroutinefunction(job):
                    await job()
                else:
                    await asyncio.to_thread(job)
            except Exception:
                log.exception("periodic job %s failed", name)
            await asyncio.sleep(interval)

    async def start(self) -> None:
        self._tasks = [asyncio.create_task(self._loop(interval, name, job), name=f"job:{name}")
                       for interval, name, job in self.jobs]

    async def close(self) -> None:
        tasks, self._tasks = self._tasks, []
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


class Mailbox:
    """Everything one mailbox process holds; `app()` is what uvicorn serves, its lifespan opens the rest."""

    def __init__(self, layout: config.Paths, settings: config.Config, *, repo: Path = REPO,
                 scan: Callable[[], list[sessions.Running]] | None = None):
        self.layout = layout
        self.settings = settings
        self.scan = scan or (lambda: sessions.scan_processes(config.claude_sessions_dir()))
        self.store: Store | None = None
        self.delivery: Delivery | None = None  # needs the running loop: made in lifespan
        self.intake = Intake(layout.sock)
        if not settings.gitleaks or not os.access(settings.gitleaks, os.X_OK):
            log.warning("gitleaks not found (%s): event texts will not be recorded until it is installed and "
                        "duetctl.py install is run again", settings.gitleaks or "not in config.json")
        self.redactor = redact.Redactor(settings.gitleaks, config=repo / ".gitleaks.toml", secrets_top=repo)
        self.scheduler = Scheduler()
        self.scheduler.every(LIVENESS_SECONDS, self.check_liveness, name="liveness")
        self.scheduler.every(LIVENESS_SECONDS, self.discover, name="discover")
        # At start it cuts what a stopped mailbox left in the queue table; later it retries a pass that failed.
        self.scheduler.every(SCRUB_SECONDS, self.scrub, name="scrub")
        self.scheduler.every(SPOOL_SECONDS, self.take_spool, name="spool")
        self.scheduler.every(PURGE_SECONDS, self.purge, name="purge")
        self.mcp = MCPServer("duet-mailbox", version=VERSION, instructions=tools.INSTRUCTIONS)
        self.tools = tools.Tools(lambda: self.store, spool=layout.spool, wake=self.wake, waiting=self.waiting)
        tools.register(self.mcp, self.tools)

    def wake(self, session: int) -> None:
        if self.delivery is not None:
            self.delivery.wake(session)

    def waiting(self) -> frozenset[int]:
        return self.delivery.waiting if self.delivery is not None else frozenset()

    def check_liveness(self) -> None:
        lost = sessions.check_liveness(self.store)
        if lost:
            log.info("sessions lost: %s", lost)
            if self.delivery is not None:  # what was queued for them is now undelivered, as sent
                self.delivery.scrub_soon()

    def discover(self) -> None:
        try:
            running = self.scan()
        except ProcessCheckError as exc:  # ps itself failed: nothing is known, nothing is created
            log.warning("live sessions not scanned: %s", exc)
            return
        created = sessions.discover(self.store, running)
        if created:
            log.info("sessions found among processes: %s", created)

    async def scrub(self) -> None:
        await self.delivery.scrub()

    async def take_spool(self) -> None:
        # Through the socket's own observe handler, so a spooled event and a delivered one land alike.
        taken = await SpoolIntake(self.layout.spool, self.delivery.observer, self.store).take()
        if taken:
            log.info("spool: %d events taken", taken)

    def purge(self) -> None:
        removed = self.store.purge()
        if any(removed.values()):
            log.info("retention removed %s", removed)

    @contextlib.asynccontextmanager
    async def lifespan(self, app: Starlette) -> AsyncIterator[None]:
        self.store = await asyncio.to_thread(Store.open, self.layout.db)
        if self.store.replaced is not None:
            log.error("journal did not open and was set aside as %s", self.store.replaced.name)
        try:
            self.delivery = Delivery(self.store, self.redactor)
            self.intake.register("observe", self.delivery.observer)
            self.intake.register("deliver", self.delivery.deliver)
            self.intake.register("wait", self.delivery.wait, held=True)
            await self.intake.start()
            try:
                await self.scheduler.start()
                try:
                    log.info("mailbox %s up on %s and 127.0.0.1:%d", VERSION, self.layout.sock, self.settings.port)
                    yield
                finally:
                    await self.scheduler.close()
            finally:
                await self.intake.close()
                await self.delivery.close()  # results and batches already answered are still written
        finally:
            self.store.close()
            log.info("mailbox stopped")

    def app(self) -> Starlette:
        return http.create_app(self.mcp, token=config.token_reader(self.layout.config), host=self.settings.host,
                               port=self.settings.port, lifespan=self.lifespan)


def configure_logging(layout: config.Paths) -> logging.Handler:
    handler = logging.handlers.RotatingFileHandler(layout.logs / "mailbox.log", maxBytes=LOG_BYTES,
                                                   backupCount=LOG_BACKUPS, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)  # before MCPServer exists: its basicConfig is then a no-op
    root.setLevel(logging.INFO)
    # The SDK logs two lines per stateless request at INFO; the access_log table is the record of calls.
    logging.getLogger("mcp").setLevel(logging.WARNING)
    return handler


def main() -> int:
    os.umask(0o077)  # the database, logs and spool hold the author's conversations
    layout = config.ensure_state_dir()
    configure_logging(layout)
    try:
        settings = config.load(layout.config)
    except config.ConfigError as exc:
        log.error("not started: %s", exc)
        return 1
    mailbox = Mailbox(layout, settings)
    server = uvicorn.Server(uvicorn.Config(mailbox.app(), host="127.0.0.1", port=settings.port, log_config=None,
                                           access_log=False, lifespan="on",
                                           timeout_graceful_shutdown=SHUTDOWN_SECONDS))
    server.run()
    return 0 if server.started else 1


if __name__ == "__main__":
    sys.exit(main())
