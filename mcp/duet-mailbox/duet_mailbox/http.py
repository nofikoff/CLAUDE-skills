"""HTTP entrance of the mailbox: bearer token, Host check, the MCP tools at /duet (FR-014, FR-015, research.md R5).

One app serves both doors: the tunnel forwards the public host to 127.0.0.1:<port>, so a request from Duet and a
local one differ only by their Host and the Cloudflare headers.
"""
from __future__ import annotations

import contextlib
import hmac
import ipaddress
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import PlainTextResponse
from starlette.routing import Mount
from starlette.types import ASGIApp, Receive, Scope, Send

log = logging.getLogger(__name__)

PATH = "/duet"
CLIENT_IP_HEADER = "cf-connecting-ip"
_CLIENT_IP = CLIENT_IP_HEADER.encode()
_AUTHORIZATION = b"authorization"
_HOST = b"host"

TokenSource = Callable[[], "str | None"]
Lifespan = Callable[[Starlette], AbstractAsyncContextManager]


def allowed_hosts(host: str | None, port: int) -> list[str]:
    """Exact Host values: the public host as the tunnel forwards it, and the two local spellings."""
    local = [f"127.0.0.1:{port}", f"localhost:{port}"]
    return ([host] if host else []) + local


def transport_security(host: str | None, port: int) -> TransportSecuritySettings:
    # Origin is checked too: a page doing DNS rebinding sends its own; Duet and local clients send none or ours.
    origins = ([f"https://{host}"] if host else []) + [f"http://{name}" for name in allowed_hosts(None, port)]
    return TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=allowed_hosts(host, port),
                                     allowed_origins=origins)


def _header(scope: Scope, name: bytes) -> bytes | None:
    return next((value for key, value in scope.get("headers", ()) if key == name), None)


def _presented(scope: Scope) -> bytes | None:
    value = _header(scope, _AUTHORIZATION)
    if value is None:
        return None
    scheme, _, credentials = value.partition(b" ")
    credentials = credentials.strip()
    return credentials if scheme.lower() == b"bearer" and credentials else None


def _address(value: str | bytes | None) -> str | None:
    if isinstance(value, bytes):
        value = value.decode("latin-1")
    if not value:
        return None
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


class BearerAuth:
    """ASGI middleware: an HTTP request without `Authorization: Bearer <current token>` gets 401.

    The token is asked for on every request, so a rotation in config.json applies to the next one (FR-016).
    `host` is the public host: Cloudflare sets the client-address header on its edge, so only a request that came
    in under that Host may carry one. On any other Host the header is the caller's own and is removed.
    """

    def __init__(self, app: ASGIApp, token: TokenSource, host: str | None = None):
        self.app = app
        self.token = token
        self.host = host.lower() if host else None

    def _authorised(self, scope: Scope) -> bool:
        expected = self.token()
        presented = _presented(scope)
        if not expected or presented is None:
            return False
        return hmac.compare_digest(presented, expected.encode("utf-8"))

    def _without_untrusted_address(self, scope: Scope) -> Scope:
        if _header(scope, _CLIENT_IP) is None:
            return scope
        asked = _header(scope, _HOST)
        if self.host is not None and asked is not None and asked.decode("latin-1").lower() == self.host:
            return scope
        return dict(scope, headers=[(name, value) for name, value in scope["headers"] if name != _CLIENT_IP])

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            # Before accept, a close is answered with 403: no route here speaks websocket anyway.
            await send({"type": "websocket.close", "code": 1008})
            return
        scope = self._without_untrusted_address(scope)
        if not self._authorised(scope):
            log.info("401 for %s %s from %s", scope.get("method"), scope.get("path"),
                     _address(_header(scope, _CLIENT_IP)) or "a local client")
            response = PlainTextResponse("unauthorized", status_code=401, headers={"WWW-Authenticate": "Bearer"})
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)


def client_ip(ctx: Context) -> str | None:
    """Address of the caller as Cloudflare reports it; None for a local call or outside a request (FR-029).

    BearerAuth leaves the header only on requests that came in under the public host, so a local caller cannot
    pass for an external one.
    """
    try:
        headers = ctx.headers
    except ValueError:
        return None
    return _address((headers or {}).get(CLIENT_IP_HEADER))


def create_app(mcp: MCPServer, *, token: TokenSource, host: str | None, port: int,
               lifespan: Lifespan | None = None) -> Starlette:
    """The app uvicorn serves: the MCP tools of `mcp` at /duet behind the token.

    `lifespan` is the host's own (store, socket, scheduler); the MCP session manager runs inside it, so it
    stops before what the tools use is closed.
    """
    inner = mcp.streamable_http_app(streamable_http_path=PATH, stateless_http=True, json_response=True,
                                    transport_security=transport_security(host, port))

    @contextlib.asynccontextmanager
    async def run(app: Starlette) -> AsyncIterator[None]:
        # A mounted app's lifespan never runs: the session manager has to be entered here (research.md R5).
        async with contextlib.AsyncExitStack() as stack:
            if lifespan is not None:
                await stack.enter_async_context(lifespan(app))
            await stack.enter_async_context(mcp.session_manager.run())
            yield

    return Starlette(routes=[Mount("/", app=inner)], middleware=[Middleware(BearerAuth, token=token, host=host)],
                     lifespan=run)
