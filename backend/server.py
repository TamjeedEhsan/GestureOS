"""The local GestureOS agent: a FastAPI server that only your own computer can reach.

Start it from this folder with:  python server.py
To let pages control the mouse, volume, zoom and media:  python server.py --allow-system-control

This file only translates between the web and TrackingService. It has no gesture rules and does
not touch the mouse or keyboard. The contract is written down in docs/API.md.
"""
import argparse
import asyncio
import contextlib
import logging
import threading
import time
import uuid
from contextlib import asynccontextmanager

import anyio.to_thread
import uvicorn
from fastapi import APIRouter, Depends, FastAPI, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.websockets import WebSocketDisconnect

import mode_settings
from engine import MODES
from event_hub import AsyncSubscription
from protocol import (API_VERSION, SETTING_LIMITS, ProtocolError, SettingsUpdate, encode,
                      error_message, message, now_ms, parse_client_message, AuthData)
from security import (InvalidPairingCode, PairingError, PairingLocked, SessionStore, SystemControlNotAllowed)
from tracking_service import ServiceError, TrackingService, UnknownMode

logger = logging.getLogger(__name__)

AGENT_VERSION = "0.3.0"
HOST = "127.0.0.1"   # localhost only: other computers on your network cannot connect
PORT = 8000

# The only web pages allowed to talk to this agent (the React dev server).
ALLOWED_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")
ALLOWED_HOSTS = ("127.0.0.1", "localhost")      # stops DNS rebinding: other names for this computer

MAX_WEBSOCKETS = 8
MAX_PREVIEWS = 4
AUTH_TIMEOUT_SECONDS = 5
SEND_TIMEOUT_SECONDS = 5
MAX_BAD_MESSAGES = 10
PREVIEW_BOUNDARY = "gestureosframe"

# Which HTTP status each error code gets.
STATUS_BY_CODE = {
    "unknown_mode": 404,
    "system_control_disabled": 403,
    "system_control_not_authorized": 403,
    "shutting_down": 503,
    "mode_unavailable": 503,
    "invalid_request": 422,
}


class ApiError(Exception):
    def __init__(self, status, code, text, headers=None):
        super().__init__(text)
        self.status, self.code, self.text, self.headers = status, code, text, headers


def error_body(code, text, details=None):
    body = {"error": {"code": code, "message": text}}
    if details:
        body["error"]["details"] = details
    return body


class PairRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=64)
    system_control: bool = False


class Connection:
    """One open WebSocket and the session that opened it."""

    def __init__(self, ws, session_id):
        self.ws, self.session_id = ws, session_id
        self.id = uuid.uuid4().hex[:8]

    async def send(self, text):
        await asyncio.wait_for(self.ws.send_text(text), SEND_TIMEOUT_SECONDS)

    async def close(self, code=1000, reason=""):
        with contextlib.suppress(Exception):
            await self.ws.close(code=code, reason=reason)


def create_app(service=None, sessions=None, allowed_origins=ALLOWED_ORIGINS,
               allow_system_control=False, announce=None, port=PORT, dev_docs=False):
    """Builds the agent. Everything it needs is passed in, so tests can use their own pieces.

    announce(text) is called at startup with the pairing instructions (the agent prints them).
    dev_docs=True serves the OpenAPI description and a docs page (for developers; off by default,
    because they need no sign-in and the agent has no reason to describe itself to strangers)."""
    if service is None:
        system = None
        if allow_system_control:
            from system_control import SystemControl
            system = SystemControl()
        service = TrackingService(system=system)
    if sessions is None:
        sessions = SessionStore(allow_system_control=service.system_control_available)
    allowed_origins = tuple(allowed_origins)
    connections = set()
    previews = {}                       # session id -> the preview streams that session opened
    previews_lock = threading.Lock()    # revoking runs in a worker thread, streams run in the event loop

    @asynccontextmanager
    async def lifespan(app):
        app.state.loop = asyncio.get_running_loop()
        if announce is not None:
            announce(_banner(sessions, service, port, dev_docs))
        yield
        for connection in list(connections):
            with contextlib.suppress(Exception):
                await connection.send(encode(message("connection_status", {"state": "shutting_down"})))
            await connection.close(1001, "the agent is shutting down")
        await anyio.to_thread.run_sync(service.shutdown)

    app = FastAPI(title="GestureOS agent", version=AGENT_VERSION, lifespan=lifespan, redoc_url=None,
                  docs_url="/api/v1/docs" if dev_docs else None,
                  openapi_url="/api/v1/openapi.json" if dev_docs else None)
    app.state.service, app.state.sessions, app.state.connections = service, sessions, connections
    app.state.previews = previews
    started = time.monotonic()

    # CORS lets the allowed pages read answers. It does not cover WebSockets, so /ws checks
    # the origin itself, and every /api route refuses a request from another origin.
    app.add_middleware(
        CORSMiddleware, allow_origins=list(allowed_origins),
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
        max_age=600,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(ALLOWED_HOSTS))

    # --- errors, all in one shape ----------------------------------------------------------------
    @app.exception_handler(ApiError)
    async def on_api_error(request, exc):
        return JSONResponse(error_body(exc.code, exc.text), exc.status, headers=exc.headers)

    @app.exception_handler(ServiceError)
    async def on_service_error(request, exc):
        return JSONResponse(error_body(exc.code, exc.text), STATUS_BY_CODE.get(exc.code, 409))

    @app.exception_handler(RequestValidationError)
    async def on_invalid(request, exc):
        details = [{"field": ".".join(str(p) for p in e["loc"][1:]) or str(e["loc"][0]), "problem": e["msg"]}
                   for e in exc.errors()]
        return JSONResponse(error_body("validation_error", "The request is not valid.", details), 422)

    @app.exception_handler(StarletteHTTPException)
    async def on_http_error(request, exc):
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return JSONResponse(error_body(code, str(exc.detail)), exc.status_code, headers=exc.headers)

    # --- who is asking ------------------------------------------------------------------------------
    def check_origin(request: Request):
        origin = request.headers.get("origin")
        if origin is not None and origin not in allowed_origins:
            raise ApiError(403, "origin_not_allowed", "This page is not allowed to use the agent.")

    def bearer_session(request: Request):
        header = request.headers.get("authorization", "")
        scheme, _, token = header.partition(" ")
        session = sessions.authenticate(token.strip()) if scheme.lower() == "bearer" else None
        if session is None:
            raise ApiError(401, "unauthorized", "Missing or invalid session token. Pair with POST /api/v1/session.",
                           {"WWW-Authenticate": "Bearer"})
        return session

    router = APIRouter(prefix="/api/v1", dependencies=[Depends(check_origin)])

    # --- session ----------------------------------------------------------------------------------
    @router.post("/session")
    def create_session(body: PairRequest):
        try:
            session = sessions.pair(body.code, body.system_control)
        except PairingLocked as exc:
            raise ApiError(429, exc.code, "Too many wrong codes. Wait before trying again.",
                           {"Retry-After": str(int(exc.retry_after) + 1)})
        except InvalidPairingCode:
            raise ApiError(401, "invalid_pairing_code", "That pairing code is wrong. Look at the agent's terminal.")
        except SystemControlNotAllowed:
            raise ApiError(403, "system_control_disabled",
                           "This agent was started without system control. Restart it with --allow-system-control.")
        return JSONResponse({"session": {"token": session.token, "scopes": sorted(session.scopes)}},
                            status_code=201, headers={"Cache-Control": "no-store"})

    @router.delete("/session", status_code=204)
    def delete_session(session=Depends(bearer_session)):
        sessions.revoke(session)
        return Response(status_code=204)

    def on_revoke(session):
        """A session ended: close its WebSockets and camera pictures, and stop controlling the
        computer if nobody may."""
        loop = getattr(app.state, "loop", None)
        if loop is not None:
            for connection in [c for c in connections if c.session_id == session.id]:
                asyncio.run_coroutine_threadsafe(connection.close(4401, "session ended"), loop)
        with previews_lock:
            streams = list(previews.get(session.id, ()))
        for stream in streams:
            stream.send(["end"])        # the picture stops now, not when the camera does
        if not sessions.has_system_session():
            service.revoke_system_control()

    sessions.on_revoke = on_revoke

    # --- agent and engine ---------------------------------------------------------------------------
    @router.get("/agent")
    def get_agent(session=Depends(bearer_session)):
        return {"agent": {
            "name": "gestureos-agent", "version": AGENT_VERSION, "api_version": API_VERSION,
            "uptime_seconds": round(time.monotonic() - started, 1),
            "system_control": {"available": service.system_control_available},
            "websockets": len(connections), "sessions": sessions.count,
            "scopes": sorted(session.scopes),
        }}

    @router.get("/engine")
    def get_engine(session=Depends(bearer_session)):
        return {"engine": service.status()}

    @router.post("/engine/start")
    def start_engine(response: Response, session=Depends(bearer_session)):
        changed = service.start()
        response.status_code = 202 if changed else 200
        return {"changed": changed, "engine": service.status()}

    @router.post("/engine/stop")
    def stop_engine(session=Depends(bearer_session)):
        changed = service.stop()
        return {"changed": changed, "engine": service.status()}

    # --- modes --------------------------------------------------------------------------------------
    @router.get("/modes")
    def get_modes(session=Depends(bearer_session)):
        return service.modes()

    @router.post("/modes/{mode}/activate")
    def activate_mode(mode: str, session=Depends(bearer_session)):
        changed = service.activate_mode(mode, allow_system=session.can_control_system)
        return {"changed": changed, "engine": service.status()}

    @router.post("/modes/{mode}/deactivate")
    def deactivate_mode(mode: str, session=Depends(bearer_session)):
        changed = service.deactivate_mode(mode)
        return {"changed": changed, "engine": service.status()}

    @router.get("/modes/settings")
    def get_mode_settings(session=Depends(bearer_session)):
        return {"settings": service.mode_settings()}

    @router.patch("/modes/{mode}/settings")
    async def patch_mode_settings(mode: str, request: Request, session=Depends(bearer_session)):
        """Change the settings of one mode. Only the fields listed in GET /modes/settings, and only
        inside their limits, are accepted."""
        if mode not in MODES:
            raise UnknownMode(f"unknown mode: {mode!r}")
        try:
            body = await request.json()
        except ValueError:
            raise ApiError(422, "validation_error", "The body must be a JSON object.")
        if not isinstance(body, dict):
            raise ApiError(422, "validation_error", "The body must be a JSON object.")
        try:
            changes = mode_settings.request_model(mode)(**body).model_dump(exclude_none=True)
        except ValidationError as exc:
            details = [{"field": ".".join(str(p) for p in e["loc"]) or mode, "problem": e["msg"]}
                       for e in exc.errors()]
            return JSONResponse(error_body("validation_error", "The settings are not valid.", details), 422)
        return {"mode": mode, "values": service.update_mode_settings(mode, changes)}

    # --- settings -----------------------------------------------------------------------------------
    @router.get("/settings")
    def get_settings(session=Depends(bearer_session)):
        return {"settings": service.settings(),
                "limits": {name: {"min": low, "max": high} for name, (low, high) in SETTING_LIMITS.items()}}

    @router.patch("/settings")
    def patch_settings(body: SettingsUpdate, session=Depends(bearer_session)):
        return {"settings": service.update_settings(body.changes())}

    # --- the camera picture ------------------------------------------------------------------------
    @router.post("/preview/ticket")
    def create_preview_ticket(session=Depends(bearer_session)):
        """A ticket for ONE camera picture: it can go into an <img> URL because it works once, for
        a few seconds, and only while this session lasts. Ask again for every (re)start of the picture."""
        try:
            ticket, seconds = sessions.issue_preview_ticket(session)
        except PairingError:
            raise ApiError(401, "unauthorized", "The session has ended. Pair again.", {"WWW-Authenticate": "Bearer"})
        return JSONResponse({"ticket": ticket, "expires_in": seconds}, headers={"Cache-Control": "no-store"})

    @router.get("/preview")
    async def preview(request: Request, ticket: str = ""):
        """Motion JPEG: an endless multipart response that an <img crossorigin="anonymous"> tag can show.

        It needs a ticket from POST /preview/ticket AND the Origin of our page, which a browser only
        sends for a crossorigin image. A copied URL therefore opens nothing: the ticket is used up, and
        another website cannot send our Origin."""
        if request.headers.get("origin") is None:
            raise ApiError(403, "origin_required", "The camera picture can only be opened by the GestureOS page.")
        session = sessions.redeem_preview_ticket(ticket)
        if session is None:
            raise ApiError(401, "unauthorized", "That preview ticket is not valid. Ask for a new one.")
        if service.status()["state"] != "running":
            raise ApiError(409, "engine_not_running", "Start tracking first.")
        if service.preview.count >= MAX_PREVIEWS:
            raise ApiError(429, "too_many_previews", "Too many preview streams are open.")
        return StreamingResponse(
            mjpeg_stream(service.preview, session.id, sessions, previews, previews_lock),
            media_type=f"multipart/x-mixed-replace; boundary={PREVIEW_BOUNDARY}",
            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})

    app.include_router(router)

    @app.get("/health")
    def health():
        """Lets the website check that the agent is running. No sign-in needed, nothing private in it."""
        return {"status": "ok", "service": "gestureos-agent", "api_version": API_VERSION}

    # --- WebSocket ------------------------------------------------------------------------------------
    @app.websocket("/api/v1/ws")
    async def websocket_endpoint(ws: WebSocket):
        # Browsers always send an Origin header. Refuse any page that is not ours, so a random
        # website you visit cannot even try to talk to this agent.
        if ws.headers.get("origin") not in allowed_origins:
            await ws.close(code=1008)    # 1008 = policy violation
            return
        if len(connections) >= MAX_WEBSOCKETS:
            await ws.close(code=1013)    # 1013 = try again later
            return
        await ws.accept()
        connection = Connection(ws, None)
        connections.add(connection)
        subscription = None
        counted = False
        try:
            await connection.send(encode(message("connection_established", {
                "connection_id": connection.id, "protocol_version": API_VERSION,
                "auth_timeout_seconds": AUTH_TIMEOUT_SECONDS})))
            session = await _authenticate(connection, sessions)
            if session is None:
                return
            connection.session_id = session.id
            subscription = AsyncSubscription(service.events)
            service.client_connected()
            counted = True
            await connection.send(encode(message("connection_status", {
                "state": "authenticated", "connection_id": connection.id, "scopes": sorted(session.scopes)})))
            await connection.send(encode(message("engine_status", service.status())))

            sender = asyncio.create_task(_send_events(connection, subscription))
            receiver = asyncio.create_task(_receive_commands(connection))
            done, pending = await asyncio.wait({sender, receiver}, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            for task in done:
                if not task.cancelled() and not isinstance(task.exception(), (WebSocketDisconnect, type(None))):
                    logger.warning("websocket ended: %r", task.exception())
        except WebSocketDisconnect:
            pass                        # the page closed the connection
        except Exception:
            logger.exception("websocket failed")
        finally:
            connections.discard(connection)
            if subscription is not None:
                subscription.close()
            if counted:
                service.client_disconnected()    # the camera is switched off if nobody is left
            await connection.close()

    return app


async def _read_text(ws):
    """The next text message from the page. Returns None for a binary one."""
    incoming = await ws.receive()
    if incoming["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(incoming.get("code", 1000))
    return incoming.get("text")


async def _authenticate(connection, sessions):
    """The first message must be {"type":"auth","data":{"token":...}}. Returns the Session or None."""
    async def refuse(code, text, close_code=4401):
        with contextlib.suppress(Exception):
            await connection.send(encode(error_message(code, text, recoverable=False)))
        await connection.close(close_code, code)
        return None

    try:
        text = await asyncio.wait_for(_read_text(connection.ws), AUTH_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        return await refuse("auth_timeout", "No auth message arrived in time.")
    if text is None:
        return await refuse("invalid_message", "Messages must be text.", 1003)
    try:
        parsed = parse_client_message(text)
    except ProtocolError as exc:
        return await refuse(exc.code, exc.text)
    if parsed.type != "auth":
        return await refuse("auth_required", "Send an auth message first.")
    session = sessions.authenticate(AuthData.model_validate(parsed.data).token)
    if session is None:
        return await refuse("invalid_token", "That session token is not valid.")
    return session


async def _send_events(connection, subscription):
    while True:
        events, latest = await subscription.get()
        if subscription.overflowed:
            await connection.send(encode(error_message("client_too_slow", "The page is not keeping up.", False)))
            await connection.close(1013, "too slow")
            return
        for text in events:
            await connection.send(text)
        if latest is not None:
            await connection.send(latest)


async def _receive_commands(connection):
    bad = 0
    while True:
        text = await _read_text(connection.ws)
        try:
            if text is None:
                raise ProtocolError("invalid_message", "Messages must be text.")
            parsed = parse_client_message(text)
            if parsed.type == "ping":
                await connection.send(encode(message("pong", {"id": parsed.id, "server_time": now_ms()})))
            else:
                raise ProtocolError("already_authenticated", "This connection is already signed in.")
        except ProtocolError as exc:
            bad += 1
            await connection.send(encode(error_message(exc.code, exc.text)))
            if exc.code == "message_too_large" or bad >= MAX_BAD_MESSAGES:
                await connection.close(1008 if bad >= MAX_BAD_MESSAGES else 1009, exc.code)
                return


async def mjpeg_stream(hub, session_id, sessions, registry, registry_lock):
    """Yields the camera picture as a multipart stream until the camera stops, the viewer leaves,
    or the session that opened it ends."""
    subscription = AsyncSubscription(hub, max_events=10)
    with registry_lock:
        registry.setdefault(session_id, set()).add(subscription)
    try:
        if not sessions.is_active(session_id):      # revoked while the response was starting
            return
        while True:
            events, jpeg = await subscription.get()
            if jpeg is not None:
                yield (f"--{PREVIEW_BOUNDARY}\r\nContent-Type: image/jpeg\r\n"
                       f"Content-Length: {len(jpeg)}\r\n\r\n").encode() + jpeg + b"\r\n"
            if "end" in events or subscription.overflowed:
                return
    finally:
        with registry_lock:
            streams = registry.get(session_id)
            if streams is not None:
                streams.discard(subscription)
                if not streams:
                    del registry[session_id]
        subscription.close()


def _banner(sessions, service, port, dev_docs=False):
    system = ("ON: pages that pair with system_control can control mouse, volume, zoom and media"
              if service.system_control_available else "off (start with --allow-system-control to enable)")
    docs = (f"  Developer docs:  ON at http://{HOST}:{port}/api/v1/docs (no sign-in needed; for development only)\n"
            if dev_docs else "")
    return (f"\nGestureOS agent  http://{HOST}:{port}\n"
            f"  Pairing code:    {sessions.pairing_code}\n"
            f"  System control:  {system}\n{docs}")


def main(argv=None):
    parser = argparse.ArgumentParser(description="The local GestureOS agent.")
    parser.add_argument("--allow-system-control", action="store_true",
                        help="let paired pages control the mouse, volume, zoom and media")
    parser.add_argument("--dev-docs", action="store_true",
                        help="for developers: serve the OpenAPI description and docs page (off by default)")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = create_app(allow_system_control=args.allow_system_control, announce=print, port=args.port,
                     dev_docs=args.dev_docs)
    # timeout_graceful_shutdown: Ctrl+C must not wait for a preview stream that never ends.
    uvicorn.run(app, host=HOST, port=args.port, timeout_graceful_shutdown=3, log_level="warning")


if __name__ == "__main__":
    main()
