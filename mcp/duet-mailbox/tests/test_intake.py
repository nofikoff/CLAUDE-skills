"""Hook socket of the Duet mailbox (tasks.md T007, contracts/hook-socket.md): framing, versions, errors.

The `observe`, `deliver` and `wait` scenarios join this file with their handlers (T012, T024, T025).
"""
import asyncio
import json
import os
import shutil
import socket
import stat
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from duet_mailbox import PROTOCOL_VERSION  # noqa: E402
from duet_mailbox.intake import Intake, IntakeError  # noqa: E402
from duet_mailbox.store import StoreWriteError  # noqa: E402


def short_tmp() -> Path:
    # A unix socket path is limited to 104 bytes on macOS; $TMPDIR alone can take half of that.
    return Path(tempfile.mkdtemp(prefix="duet-", dir="/tmp"))


class IntakeCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = short_tmp()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.sock = self.tmp / "hook.sock"
        self.seen = []
        self.intake = Intake(self.sock)

        async def observe(request):
            self.seen.append(request)
            return {"ok": True}

        self.intake.register("observe", observe)

    async def asyncTearDown(self):
        await self.intake.close()

    async def ask(self, payload, raw: bytes = None):
        reader, writer = await asyncio.open_unix_connection(str(self.sock))
        try:
            writer.write(raw if raw is not None else json.dumps(payload, ensure_ascii=False).encode() + b"\n")
            await writer.drain()
            line = await asyncio.wait_for(reader.readline(), 5)
            return json.loads(line) if line else None
        finally:
            writer.close()
            await writer.wait_closed()


class FramingTest(IntakeCase):
    async def test_a_registered_op_gets_its_handler_answer(self):
        await self.intake.start()
        answer = await self.ask({"op": "observe", "v": PROTOCOL_VERSION, "event": "Stop", "text": "ответ"})
        self.assertEqual(answer, {"ok": True})
        self.assertEqual(self.seen[0]["text"], "ответ")

    async def test_unsupported_versions(self):
        await self.intake.start()
        for version in (PROTOCOL_VERSION + 1, 0, None, "1", True):
            payload = {"op": "observe"}
            if version is not None:
                payload["v"] = version
            self.assertEqual(await self.ask(payload), {"error": "unsupported_version"}, version)
        self.assertEqual(self.seen, [])

    async def test_unknown_op(self):
        await self.intake.start()
        self.assertEqual(await self.ask({"op": "teleport", "v": PROTOCOL_VERSION}), {"error": "unknown_op"})

    async def test_malformed_requests(self):
        await self.intake.start()
        self.assertEqual(await self.ask(None, raw=b"{not json\n"), {"error": "bad_request"})
        self.assertEqual(await self.ask(None, raw=b"[1, 2]\n"), {"error": "bad_request"})
        self.assertEqual(await self.ask(None, raw=b'{"op": "observe", "v": 1, "t": "\xff\xfe"}\n'),
                         {"error": "bad_request"})

    async def test_a_large_request_line_is_read_whole(self):
        await self.intake.start()
        text = "ж" * 200_000
        self.assertEqual(await self.ask({"op": "observe", "v": PROTOCOL_VERSION, "text": text}), {"ok": True})
        self.assertEqual(self.seen[0]["text"], text)

    async def test_store_write_error_becomes_write_failed(self):
        async def failing(request):
            raise StoreWriteError("database or disk is full")

        self.intake.register("deliver", failing)
        await self.intake.start()
        self.assertEqual(await self.ask({"op": "deliver", "v": PROTOCOL_VERSION}), {"error": "write_failed"})

    async def test_a_crashing_handler_does_not_stop_the_server(self):
        async def broken(request):
            raise RuntimeError("bug")

        self.intake.register("deliver", broken)
        await self.intake.start()
        with self.assertLogs("duet_mailbox.intake", level="ERROR"):
            self.assertEqual(await self.ask({"op": "deliver", "v": PROTOCOL_VERSION}), {"error": "internal"})
        self.assertEqual(await self.ask({"op": "observe", "v": PROTOCOL_VERSION}), {"ok": True})

    async def test_a_slow_connection_does_not_hold_another(self):
        release = asyncio.Event()

        async def slow(request):
            await release.wait()
            return {"messages": []}

        self.intake.register("wait", slow)
        await self.intake.start()
        waiting = asyncio.create_task(self.ask({"op": "wait", "v": PROTOCOL_VERSION}))
        await asyncio.sleep(0.05)
        self.assertEqual(await asyncio.wait_for(self.ask({"op": "observe", "v": PROTOCOL_VERSION}), 5),
                         {"ok": True})  # the held `wait` would never answer: any bound short of forever works
        release.set()
        self.assertEqual(await waiting, {"messages": []})

    def test_an_op_registers_once(self):
        with self.assertRaises(ValueError):
            self.intake.register("observe", lambda request: None)


class SocketFileTest(IntakeCase):
    async def test_socket_is_owner_only_under_a_loose_umask(self):
        old = os.umask(0o022)
        try:
            await self.intake.start()
            self.assertEqual(os.umask(0o022), 0o022, "the bind umask leaked into the process")
        finally:
            os.umask(old)
        self.assertTrue(stat.S_ISSOCK(self.sock.stat().st_mode))
        self.assertEqual(stat.S_IMODE(self.sock.stat().st_mode), 0o600)

    async def test_a_stale_socket_file_is_replaced(self):
        stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        stale.bind(str(self.sock))
        stale.close()  # the file stays, nobody listens
        await self.intake.start()
        self.assertEqual(await self.ask({"op": "observe", "v": PROTOCOL_VERSION}), {"ok": True})

    async def test_a_regular_file_on_the_path_is_replaced(self):
        self.sock.write_text("left over")
        await self.intake.start()
        self.assertEqual(await self.ask({"op": "observe", "v": PROTOCOL_VERSION}), {"ok": True})

    async def test_a_live_mailbox_on_the_path_is_not_taken_over(self):
        await self.intake.start()
        second = Intake(self.sock)
        with self.assertRaises(IntakeError):
            await second.start()
        self.assertEqual(await self.ask({"op": "observe", "v": PROTOCOL_VERSION}), {"ok": True})

    async def test_close_ends_held_connections_and_removes_the_socket(self):
        async def forever(request):
            await asyncio.Event().wait()

        self.intake.register("wait", forever)
        await self.intake.start()
        reader, writer = await asyncio.open_unix_connection(str(self.sock))
        writer.write(json.dumps({"op": "wait", "v": PROTOCOL_VERSION}).encode() + b"\n")
        await writer.drain()
        await asyncio.sleep(0.05)
        await asyncio.wait_for(self.intake.close(), 2)
        self.assertEqual(await asyncio.wait_for(reader.read(), 2), b"")
        writer.close()
        self.assertFalse(os.path.lexists(self.sock))


if __name__ == "__main__":
    unittest.main()
