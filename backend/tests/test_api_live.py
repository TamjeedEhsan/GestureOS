"""The agent on a real socket (uvicorn), for what a test client cannot show:
the endless preview stream, real WebSocket clients, and shutting down while pages are connected."""
import json
import socket
import threading
import time

import cv2
import httpx
import numpy as np
import pytest
import uvicorn
from websockets.sync.client import connect

from conftest import PAIRING_CODE, wait_for
from security import SessionStore
from server import ALLOWED_ORIGINS, create_app
from tracking_service import TrackingService

ORIGIN = {"Origin": ALLOWED_ORIGINS[0]}


class LiveAgent:
    def __init__(self, service):
        self.service = service
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        app = create_app(service=service, sessions=SessionStore(code=PAIRING_CODE, allow_system_control=True))
        self.server = uvicorn.Server(uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=2))
        self.thread = threading.Thread(target=lambda: self.server.run(sockets=[self.sock]), daemon=True)
        self.thread.start()
        assert wait_for(lambda: self.server.started, 5)
        self.base = f"http://127.0.0.1:{self.port}"
        self.http = httpx.Client(base_url=self.base, headers=ORIGIN, timeout=5)
        session = self.http.post("/api/v1/session", json={"code": PAIRING_CODE}).json()["session"]
        self.session = session
        self.headers = {"Authorization": f"Bearer {session['token']}"}

    def websocket(self):
        ws = connect(f"ws://127.0.0.1:{self.port}/api/v1/ws", additional_headers=ORIGIN, open_timeout=5).__enter__()
        assert json.loads(ws.recv())["type"] == "connection_established"
        ws.send(json.dumps({"type": "auth", "data": {"token": self.session["token"]}}))
        assert json.loads(ws.recv())["type"] == "connection_status"
        return ws

    def stop(self):
        self.server.should_exit = True
        self.thread.join(10)
        return not self.thread.is_alive()


@pytest.fixture
def live(world, system):
    service = TrackingService(system=system, idle_grace=None)
    agent = LiveAgent(service)
    yield agent
    agent.http.close()
    agent.stop()
    service.shutdown()


def read_until(ws, kind, limit=300):
    for _ in range(limit):
        msg = json.loads(ws.recv(timeout=5))
        if msg["type"] == kind:
            return msg
    raise AssertionError(kind)


def test_the_preview_is_an_endless_stream_of_jpegs_and_costs_nothing_when_closed(live, world):
    live.http.post("/api/v1/engine/start", headers=live.headers)
    assert wait_for(lambda: live.service.status()["state"] == "running")
    assert live.service.preview.count == 0
    with httpx.stream("GET", f"{live.base}/api/v1/preview", params={"key": live.session["preview_key"]}, timeout=5) as reply:
        assert reply.status_code == 200
        assert reply.headers["content-type"].startswith("multipart/x-mixed-replace; boundary=")
        assert reply.headers["cache-control"] == "no-store"
        pictures, buffer = [], b""
        for chunk in reply.iter_bytes():
            buffer += chunk
            while b"\xff\xd8" in buffer and b"\xff\xd9\r\n--" in buffer:
                start = buffer.index(b"\xff\xd8")
                end = buffer.index(b"\xff\xd9\r\n--") + 2
                pictures.append(buffer[start:end])
                buffer = buffer[end:]
            if len(pictures) >= 3:
                watching = live.service.preview.count       # read while the stream is still open
                break
        assert watching == 1
    assert cv2.imdecode(np.frombuffer(pictures[0], np.uint8), 1).shape == (360, 640, 3)
    assert wait_for(lambda: live.service.preview.count == 0)          # closing the picture stops the work


def test_the_preview_ends_when_tracking_stops(live, world):
    live.http.post("/api/v1/engine/start", headers=live.headers)
    assert wait_for(lambda: live.service.status()["state"] == "running")
    with httpx.stream("GET", f"{live.base}/api/v1/preview", headers=live.headers, timeout=5) as reply:
        iterator = reply.iter_bytes()
        next(iterator)
        threading.Timer(0.2, lambda: live.http.post("/api/v1/engine/stop", headers=live.headers)).start()
        start = time.time()
        for _ in iterator:
            pass
        assert time.time() - start < 4


def test_real_websocket_clients_each_get_the_events(live, world):
    live.http.post("/api/v1/engine/start", headers=live.headers)
    sockets = [live.websocket() for _ in range(3)]
    try:
        for ws in sockets:
            assert read_until(ws, "hand_landmarks")["data"]["hands"][0]["hand_id"] == 0
        sockets[0].send(json.dumps({"type": "ping", "id": 1}))
        assert read_until(sockets[0], "pong")["data"]["id"] == 1
    finally:
        for ws in sockets:
            ws.close()
    assert wait_for(lambda: live.http.get("/api/v1/agent", headers=live.headers).json()["agent"]["websockets"] == 0)
    assert world["max_open"] == 1


def test_a_client_that_vanishes_does_not_break_the_others(live, world):
    live.http.post("/api/v1/engine/start", headers=live.headers)
    gone, stays = live.websocket(), live.websocket()
    gone.socket.close()                                  # no goodbye, like a crashed tab
    for _ in range(3):
        read_until(stays, "hand_landmarks")
    assert live.service.status()["state"] == "running"
    stays.close()


def test_shutting_down_with_pages_and_a_preview_open_gives_the_camera_back_quickly(live, world):
    live.http.post("/api/v1/engine/start", headers=live.headers)
    ws = live.websocket()
    read_until(ws, "hand_landmarks")
    stream = httpx.stream("GET", f"{live.base}/api/v1/preview", headers=live.headers, timeout=5)
    reply = stream.__enter__()
    next(reply.iter_bytes())
    start = time.time()
    assert live.stop(), "the agent did not shut down"
    assert time.time() - start < 6
    assert world["released"] and world["tracker_closed"] and world["open_now"] == 0
    stream.__exit__(None, None, None)
    ws.close()


def test_it_only_listens_on_localhost():
    import server
    assert server.HOST == "127.0.0.1"
