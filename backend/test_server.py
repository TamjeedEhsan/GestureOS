import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from server import ALLOWED_ORIGINS, app

client = TestClient(app)
GOOD = {"origin": ALLOWED_ORIGINS[0]}


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_websocket_says_hello_and_answers_ping():
    with client.websocket_connect("/ws", headers=GOOD) as ws:
        assert ws.receive_json()["type"] == "hello"
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"


def test_unknown_message_and_bad_json_get_an_error_reply():
    with client.websocket_connect("/ws", headers=GOOD) as ws:
        ws.receive_json()                       # hello
        ws.send_json({"type": "dance"})
        assert ws.receive_json()["type"] == "error"
        ws.send_text("not json")
        assert ws.receive_json()["type"] == "error"


def test_websocket_rejects_other_websites():
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws", headers={"origin": "https://evil.example"}):
            pass


def test_websocket_rejects_missing_origin():
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws"):
            pass


# --- camera streaming (with a fake camera) ---
class FakeCamera:
    def __init__(self):
        self.error = None
        self.frame = {"type": "frame", "id": 1, "width": 4, "height": 3,
                      "image": "AAAA", "hands": [], "fingers": []}
        self.acquired = 0
        self.released = 0

    def acquire(self):
        self.acquired += 1

    def release(self):
        self.released += 1

    def latest(self):
        return self.frame


def next_of_type(ws, kind, limit=20):
    for _ in range(limit):
        message = ws.receive_json()
        if message["type"] == kind:
            return message
    raise AssertionError(f"no {kind} message arrived")


def test_start_streams_frames_and_stop_releases_camera(monkeypatch):
    fake = FakeCamera()
    monkeypatch.setattr("server.camera", fake)
    with client.websocket_connect("/ws", headers=GOOD) as ws:
        ws.receive_json()                                   # hello
        ws.send_json({"type": "start"})
        assert next_of_type(ws, "started")
        assert next_of_type(ws, "frame")["id"] == 1
        ws.send_json({"type": "start"})                     # starting twice must not open a second hold
        ws.send_json({"type": "stop"})
        assert next_of_type(ws, "stopped")
    assert fake.acquired == 1 and fake.released == 1


def test_closing_the_page_while_streaming_releases_camera(monkeypatch):
    fake = FakeCamera()
    monkeypatch.setattr("server.camera", fake)
    with client.websocket_connect("/ws", headers=GOOD) as ws:
        ws.receive_json()
        ws.send_json({"type": "start"})
        next_of_type(ws, "frame")
    assert fake.released == 1


def test_camera_error_is_reported_to_the_page(monkeypatch):
    fake = FakeCamera()
    fake.frame, fake.error = None, "Could not open the camera."
    monkeypatch.setattr("server.camera", fake)
    with client.websocket_connect("/ws", headers=GOOD) as ws:
        ws.receive_json()
        ws.send_json({"type": "start"})
        assert next_of_type(ws, "error")["message"] == "Could not open the camera."