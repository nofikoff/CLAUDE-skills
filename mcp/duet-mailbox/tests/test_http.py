"""HTTP entrance of the mailbox (tasks.md T009, FR-014, FR-015, FR-029, research.md R5).

Starlette TestClient against the assembled app: the token check, the Host check of the MCP SDK and the client
address that reaches a tool call.
"""
import contextlib
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mcp.server import MCPServer  # noqa: E402
from mcp.server.mcpserver import Context  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

from duet_mailbox import config, http  # noqa: E402

HOST = "duet-mailbox.example.com"
PORT = 8932
LOCAL = f"http://127.0.0.1:{PORT}"
ACCEPT = "application/json, text/event-stream"


def probe_server() -> MCPServer:
    mcp = MCPServer("duet-mailbox-test")

    @mcp.tool()
    async def probe(ctx: Context) -> dict[str, Any]:
        return {"client_ip": http.client_ip(ctx)}

    return mcp


class HttpCase(unittest.TestCase):
    host = HOST

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="duet-http-"))
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.config = self.tmp / "config.json"
        config.save(config.Config(token="tok-1", host=self.host), self.config)
        self.started = []
        app = http.create_app(probe_server(), token=config.token_reader(self.config), host=self.host, port=PORT,
                              lifespan=self.lifespan)
        self.client = TestClient(app, base_url=LOCAL)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    @contextlib.asynccontextmanager
    async def lifespan(self, app):
        self.started.append("up")
        yield
        self.started.append("down")

    def call(self, token="tok-1", scheme="Bearer", **headers):
        sent = {"Accept": ACCEPT}
        if token is not None:
            sent["Authorization"] = f"{scheme} {token}"
        sent.update({key.replace("_", "-"): value for key, value in headers.items()})
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "probe", "arguments": {}}}
        return self.client.post("/duet", json=body, headers=sent)

    def assert_answered(self, response):
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()["result"]["isError"], response.text)


class TokenTest(HttpCase):
    def test_no_token_is_401(self):
        response = self.call(token=None)
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers["www-authenticate"], "Bearer")

    def test_wrong_token_is_401(self):
        self.assertEqual(self.call(token="tok-2").status_code, 401)

    def test_another_scheme_is_401(self):
        self.assertEqual(self.call(scheme="Basic").status_code, 401)
        self.assertEqual(self.call(scheme="").status_code, 401)

    def test_right_token_is_answered(self):
        self.assert_answered(self.call())

    def test_scheme_is_case_insensitive(self):
        self.assert_answered(self.call(scheme="bearer"))

    def test_rotation_retires_the_old_token_without_restart(self):
        self.assert_answered(self.call())
        config.save(config.Config(token="tok-2", host=HOST), self.config)
        self.assertEqual(self.call(token="tok-1").status_code, 401)
        self.assert_answered(self.call(token="tok-2"))

    def test_a_config_wider_than_0600_authorises_nothing(self):
        os.chmod(self.config, 0o644)
        self.assertEqual(self.call().status_code, 401)

    def test_a_missing_config_authorises_nothing(self):
        self.config.unlink()
        self.assertEqual(self.call().status_code, 401)

    def test_an_empty_token_in_the_config_authorises_nothing(self):
        config.save(config.Config(token="", host=HOST), self.config)
        self.assertEqual(self.call(token="").status_code, 401)

    def test_a_non_ascii_header_is_401_not_a_crash(self):
        response = self.client.post("/duet", json={}, headers=[("Authorization", "Bearer ток".encode("utf-8"))])
        self.assertEqual(response.status_code, 401)

    def test_a_path_outside_duet_is_401_before_anything_else(self):
        self.assertEqual(self.client.get("/other").status_code, 401)

    def test_a_websocket_is_refused_even_with_the_token(self):
        with self.assertRaises(WebSocketDisconnect):
            with self.client.websocket_connect("/duet", headers={"Authorization": "Bearer tok-1"}):
                pass

    def test_the_host_lifespan_runs_around_the_app(self):
        self.assertEqual(self.started, ["up"])


class HostTest(HttpCase):
    def test_foreign_host_is_421(self):
        self.assertEqual(self.call(Host="evil.example").status_code, 421)

    def test_public_and_local_hosts_are_answered(self):
        for host in (HOST, f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            self.assert_answered(self.call(Host=host))

    def test_another_local_port_is_421(self):
        self.assertEqual(self.call(Host="127.0.0.1:9999").status_code, 421)

    def test_a_foreign_origin_is_refused(self):
        # A browser page doing DNS rebinding sends its own Origin.
        self.assertEqual(self.call(Origin="http://evil.example").status_code, 403)
        self.assert_answered(self.call(Origin=f"https://{HOST}"))


class NoTunnelTest(HttpCase):
    host = None

    def test_without_a_public_host_only_local_hosts_pass(self):
        self.assertEqual(self.call(Host=HOST).status_code, 421)
        self.assert_answered(self.call(Host=f"localhost:{PORT}"))


class ClientAddressTest(HttpCase):
    def result(self, response) -> dict:
        self.assert_answered(response)
        return response.json()["result"]["structuredContent"]

    def test_cloudflare_address_reaches_the_call(self):
        self.assertEqual(self.result(self.call(CF_Connecting_IP="160.79.104.10")), {"client_ip": "160.79.104.10"})

    def test_a_local_call_has_no_address(self):
        self.assertEqual(self.result(self.call()), {"client_ip": None})

    def test_a_malformed_address_is_dropped(self):
        self.assertEqual(self.result(self.call(CF_Connecting_IP="x" * 300)), {"client_ip": None})


if __name__ == "__main__":
    unittest.main()
