"""The WebSocket protocol, with the fake camera: handshake, sign-in, events, errors, lifecycle."""
import json
import time

import pytest
from starlette.websockets import WebSocketDisconnect

import server
from conftest import pair, wait_for
from server import ALLOWED_ORIGINS

API = "/api/v1"
WS = "ws://127.0.0.1:8000/api/v1/ws"
GOOD = {"origin": ALLOWED_ORIGINS[0]}


def open_ws(client, **kwargs):
    return client.websocket_connect(WS, headers=GOOD, **kwargs)


def signed_in(client, ws, headers=None):
    """Sign in on an open connection. Returns the connection_status message."""
    _, headers = headers or pair(client)
    ws.send_json({"type": "auth", "data": {"token": headers["Authorization"].split()[1]}})
    status = ws.receive_json()
    assert status["type"] == "connection_status", status
    return status


def until(ws, kind, limit=300, **data):
    """Read messages until one of this type (with this data) arrives."""
    for _ in range(limit):
        msg = ws.receive_json()
        if msg["type"] == kind and all(msg["data"].get(k) == v for k, v in data.items()):
            return msg
    raise AssertionError(f"no {kind} {data} message arrived")


def collect(ws, until_kind, limit=300):
    seen = []
    for _ in range(limit):
        msg = ws.receive_json()
        seen.append(msg)
        if msg["type"] == until_kind:
            return seen
    raise AssertionError(f"no {until_kind} message arrived")


def expect_close(ws, code):
    with pytest.raises(WebSocketDisconnect) as closed:
        for _ in range(50):
            ws.receive_json()
    assert closed.value.code == code


# --- handshake ----------------------------------------------------------------------------------------
def test_connection_established_then_signed_in_then_engine_status(client):
    session, headers = pair(client, system_control=True)
    with open_ws(client) as ws:
        hello = ws.receive_json()
        assert hello["type"] == "connection_established" and isinstance(hello["timestamp"], int)
        assert hello["data"]["protocol_version"] == 1 and hello["data"]["auth_timeout_seconds"] == 5
        assert len(hello["data"]["connection_id"]) == 8
        ws.send_json({"type": "auth", "data": {"token": session["token"]}})
        status = ws.receive_json()
        assert status["type"] == "connection_status"
        assert status["data"]["state"] == "authenticated" and status["data"]["scopes"] == ["basic", "system"]
        engine = ws.receive_json()
        assert engine["type"] == "engine_status" and engine["data"]["state"] == "stopped"


def test_every_message_has_the_same_envelope(client):
    _, headers = pair(client)
    with open_ws(client) as ws:
        ws.receive_json()
        signed_in(client, ws, (None, headers))
        client.post(f"{API}/engine/start", headers=headers)
        for _ in range(8):
            msg = ws.receive_json()
            assert set(msg) == {"type", "timestamp", "data"} and isinstance(msg["data"], dict)


@pytest.mark.parametrize("origin", ["https://evil.example", None])
def test_other_pages_and_missing_origins_cannot_connect(client, origin):
    headers = {"origin": origin} if origin else {"origin": ""}
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(WS, headers=headers):
            pass


# --- signing in ------------------------------------------------------------------------------------------
def test_a_wrong_token_is_refused_and_closed(client):
    with open_ws(client) as ws:
        ws.receive_json()
        ws.send_json({"type": "auth", "data": {"token": "not-a-token"}})
        assert ws.receive_json()["data"]["code"] == "invalid_token"
        expect_close(ws, 4401)


def test_a_preview_ticket_does_not_sign_in(client):
    _, headers = pair(client)
    ticket = client.post("/api/v1/preview/ticket", headers=headers).json()["ticket"]
    with open_ws(client) as ws:
        ws.receive_json()
        ws.send_json({"type": "auth", "data": {"token": ticket}})
        assert ws.receive_json()["data"]["code"] == "invalid_token"


@pytest.mark.parametrize("first,code", [
    ({"type": "ping"}, "auth_required"),
    ({"type": "auth"}, "invalid_message"),
    ({"type": "auth", "data": {"token": 5}}, "invalid_message"),
    ({"type": "start"}, "unsupported_message"),
])
def test_anything_but_a_good_auth_message_first_is_refused(client, first, code):
    with open_ws(client) as ws:
        ws.receive_json()
        ws.send_json(first)
        assert ws.receive_json()["data"]["code"] == code
        expect_close(ws, 4401)


def test_binary_messages_are_refused(client):
    with open_ws(client) as ws:
        ws.receive_json()
        ws.send_bytes(b"\x00\x01")
        assert ws.receive_json()["data"]["code"] == "invalid_message"
        expect_close(ws, 1003)


def test_no_auth_in_time_closes_the_connection(client, monkeypatch):
    monkeypatch.setattr(server, "AUTH_TIMEOUT_SECONDS", 0.2)
    with open_ws(client) as ws:
        ws.receive_json()
        assert ws.receive_json()["data"]["code"] == "auth_timeout"
        expect_close(ws, 4401)


def test_no_events_flow_before_signing_in(client, world):
    _, headers = pair(client)
    client.post(f"{API}/engine/start", headers=headers)
    wait_for(lambda: client.get(f"{API}/engine", headers=headers).json()["engine"]["state"] == "running")
    with open_ws(client) as ws:
        ws.receive_json()
        time.sleep(0.2)
        ws.send_json({"type": "auth", "data": {"token": "x"}})
        assert ws.receive_json()["type"] == "error"     # the first thing after hello is the refusal


# --- commands after sign-in -----------------------------------------------------------------------------------------
def test_ping_gets_a_pong_with_the_same_id(client):
    with open_ws(client) as ws:
        ws.receive_json()
        signed_in(client, ws)
        ws.receive_json()                      # engine_status
        ws.send_json({"type": "ping", "id": "abc"})
        pong = until(ws, "pong")
        assert pong["data"]["id"] == "abc" and isinstance(pong["data"]["server_time"], int)


@pytest.mark.parametrize("text,code", [
    ("not json", "invalid_json"),
    ('{"type":"start"}', "unsupported_message"),
    ('{"type":"shell","data":{"cmd":"dir"}}', "unsupported_message"),
    ('{"type":"ping","x":1}', "invalid_message"),
    ('{"type":"auth","data":{"token":"x"}}', "already_authenticated"),
    ("[]", "invalid_message"),
])
def test_bad_messages_get_an_error_and_the_connection_stays_open(client, text, code):
    with open_ws(client) as ws:
        ws.receive_json()
        signed_in(client, ws)
        ws.receive_json()
        ws.send_text(text)
        assert until(ws, "error")["data"]["code"] == code
        ws.send_json({"type": "ping"})
        assert until(ws, "pong")


def test_a_huge_message_closes_the_connection(client):
    with open_ws(client) as ws:
        ws.receive_json()
        signed_in(client, ws)
        ws.receive_json()
        ws.send_text(json.dumps({"type": "ping", "pad": "x" * 5000}))
        assert until(ws, "error")["data"]["code"] == "message_too_large"
        expect_close(ws, 1009)


def test_a_page_that_keeps_sending_nonsense_is_disconnected(client):
    with open_ws(client) as ws:
        ws.receive_json()
        signed_in(client, ws)
        ws.receive_json()
        for _ in range(server.MAX_BAD_MESSAGES):
            ws.send_text("nonsense")
        expect_close(ws, 1008)


# --- events ---------------------------------------------------------------------------------------------------------------
def test_starting_tracking_streams_status_hand_gesture_drawing_and_landmarks(client, world):
    world["fingers"] = [0, 1, 0, 0, 0]
    _, headers = pair(client)
    with open_ws(client) as ws:
        ws.receive_json()
        signed_in(client, ws, (None, headers))
        assert ws.receive_json()["data"]["state"] == "stopped"
        client.post(f"{API}/engine/start", headers=headers)
        seen = collect(ws, "hand_landmarks")
        kinds = [m["type"] for m in seen]
        assert [m["data"]["state"] for m in seen if m["type"] == "engine_status"] == ["starting", "running"]
        assert kinds.index("hand_detected") < kinds.index("gesture_recognized") < kinds.index("hand_landmarks")
        assert [m["data"] for m in seen if m["type"] == "drawing_event"][0]["event"] == "pen_down"
        landmarks = seen[-1]["data"]
        assert landmarks["mode"] == "draw" and landmarks["state"] == {"pose": "pen", "pen": True}
        assert len(landmarks["hands"][0]["landmarks"]) == 21


def test_losing_the_hand_and_stopping_are_announced(client, world):
    _, headers = pair(client)
    with open_ws(client) as ws:
        ws.receive_json()
        signed_in(client, ws, (None, headers))
        client.post(f"{API}/engine/start", headers=headers)
        until(ws, "hand_landmarks")
        world["hand"] = False
        until(ws, "hand_lost", hand_id=0)
        client.post(f"{API}/engine/stop", headers=headers)
        until(ws, "engine_status", state="stopped")


def test_mode_changes_are_announced_to_every_connected_page(client, world):
    _, headers = pair(client)
    client.post(f"{API}/engine/start", headers=headers)
    wait_for(lambda: client.get(f"{API}/engine", headers=headers).json()["engine"]["state"] == "running")
    with open_ws(client) as first, open_ws(client) as second:
        for ws in (first, second):
            ws.receive_json()
            signed_in(client, ws, (None, headers))
        client.post(f"{API}/modes/keyboard/activate", headers=headers)
        for ws in (first, second):
            changed = until(ws, "mode_changed")
            assert changed["data"] == {"mode": "keyboard", "previous": "draw", "armed": False}


def test_system_mode_changes_say_armed(client, world, system):
    _, headers = pair(client, system_control=True)
    client.post(f"{API}/engine/start", headers=headers)
    wait_for(lambda: client.get(f"{API}/engine", headers=headers).json()["engine"]["state"] == "running")
    with open_ws(client) as ws:
        ws.receive_json()
        signed_in(client, ws, (None, headers))
        client.post(f"{API}/modes/volume/activate", headers=headers)
        assert until(ws, "mode_changed")["data"]["armed"] is True


def test_a_camera_failure_is_an_error_message_then_an_error_status(client, world):
    world["can_open"] = False
    _, headers = pair(client)
    with open_ws(client) as ws:
        ws.receive_json()
        signed_in(client, ws, (None, headers))
        client.post(f"{API}/engine/start", headers=headers)
        error = until(ws, "error")
        assert error["data"]["code"] == "camera_unavailable" and error["data"]["recoverable"] is True
        status = until(ws, "engine_status", state="error")
        assert status["data"]["error"]["code"] == "camera_unavailable"


def test_a_crash_inside_the_engine_is_an_error_message(client, world):
    world["read_error"] = RuntimeError("driver exploded")
    _, headers = pair(client)
    with open_ws(client) as ws:
        ws.receive_json()
        signed_in(client, ws, (None, headers))
        client.post(f"{API}/engine/start", headers=headers)
        error = until(ws, "error")
        assert error["data"]["code"] == "engine_failed" and "driver exploded" in error["data"]["message"]


def test_a_page_that_connects_later_gets_the_current_status_not_old_events(client, world):
    _, headers = pair(client)
    client.post(f"{API}/engine/start", headers=headers)
    wait_for(lambda: client.get(f"{API}/engine", headers=headers).json()["engine"]["state"] == "running")
    with open_ws(client) as ws:
        ws.receive_json()
        signed_in(client, ws, (None, headers))
        status = ws.receive_json()
        assert status["type"] == "engine_status" and status["data"]["state"] == "running"


# --- connections coming and going --------------------------------------------------------------------------------------------------
def test_closing_the_page_switches_the_camera_off_after_the_grace_time(world, system):
    from fastapi.testclient import TestClient
    from conftest import PAIRING_CODE
    from security import SessionStore
    from server import create_app
    from tracking_service import TrackingService
    service = TrackingService(system=system, idle_grace=0.3)
    app = create_app(service=service, sessions=SessionStore(code=PAIRING_CODE))
    with TestClient(app, base_url="http://127.0.0.1:8000", headers=GOOD) as client:
        _, headers = pair(client)
        with open_ws(client) as ws:
            ws.receive_json()
            signed_in(client, ws, (None, headers))
            client.post(f"{API}/engine/start", headers=headers)
            until(ws, "hand_landmarks")
            time.sleep(0.6)
            assert service.status()["state"] == "running"        # still connected: the camera stays on
        assert wait_for(lambda: service.status()["state"] == "stopped", 3)
        assert world["released"]
    service.shutdown()


def test_many_pages_share_one_camera_loop(client, world):
    _, headers = pair(client)
    client.post(f"{API}/engine/start", headers=headers)
    sockets = [open_ws(client) for _ in range(4)]
    opened = [s.__enter__() for s in sockets]
    try:
        for ws in opened:
            ws.receive_json()
            signed_in(client, ws, (None, headers))
        assert client.get(f"{API}/agent", headers=headers).json()["agent"]["websockets"] == 4
        for ws in opened:
            until(ws, "hand_landmarks")
        assert world["max_open"] == 1
    finally:
        for ws in opened:
            ws.__exit__(None, None, None)
    assert wait_for(lambda: client.get(f"{API}/agent", headers=headers).json()["agent"]["websockets"] == 0)


def test_the_connection_limit_is_enforced(client, monkeypatch):
    monkeypatch.setattr(server, "MAX_WEBSOCKETS", 1)
    with open_ws(client) as first:
        first.receive_json()
        with pytest.raises(WebSocketDisconnect) as refused:
            with open_ws(client):
                pass
        assert refused.value.code == 1013


def test_logging_out_closes_that_sessions_websockets(client):
    _, headers = pair(client)
    with open_ws(client) as ws:
        ws.receive_json()
        signed_in(client, ws, (None, headers))
        ws.receive_json()
        client.delete(f"{API}/session", headers=headers)
        expect_close(ws, 4401)
