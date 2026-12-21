"""The REST endpoints: pairing, status codes, response shapes, errors, origins."""
import pytest

from conftest import PAIRING_CODE, pair, wait_for
from server import ALLOWED_ORIGINS

API = "/api/v1"


def start(client, headers):
    reply = client.post(f"{API}/engine/start", headers=headers)
    assert reply.status_code in (200, 202)
    assert wait_for(lambda: client.get(f"{API}/engine", headers=headers).json()["engine"]["state"] == "running")


def error_code(reply):
    return reply.json()["error"]["code"]


# --- health ----------------------------------------------------------------------------------------
def test_health_needs_no_sign_in_and_says_nothing_private(client):
    reply = client.get("/health")
    assert reply.status_code == 200
    assert reply.json() == {"status": "ok", "service": "gestureos-agent", "api_version": 1}


# --- pairing ----------------------------------------------------------------------------------------
def test_pairing_gives_a_session(client):
    reply = client.post(f"{API}/session", json={"code": PAIRING_CODE})
    assert reply.status_code == 201
    session = reply.json()["session"]
    assert session["scopes"] == ["basic"] and session["token"]
    assert set(session) == {"token", "scopes"}                       # no long-lived picture key
    assert reply.headers["cache-control"] == "no-store"


def test_a_wrong_code_is_401_and_repeated_wrong_codes_are_locked_out_with_429(client):
    for _ in range(5):
        reply = client.post(f"{API}/session", json={"code": "WRONG-000"})
        assert reply.status_code == 401 and error_code(reply) == "invalid_pairing_code"
    locked = client.post(f"{API}/session", json={"code": PAIRING_CODE})
    assert locked.status_code == 429 and error_code(locked) == "pairing_locked"
    assert int(locked.headers["retry-after"]) > 0


@pytest.mark.parametrize("body", [{}, {"code": ""}, {"code": 5}, {"code": "X", "system_control": "maybe"},
                                  {"code": "X", "admin": True}])
def test_a_bad_pairing_body_is_422(client, body):
    reply = client.post(f"{API}/session", json=body)
    assert reply.status_code == 422 and error_code(reply) == "validation_error"
    assert reply.json()["error"]["details"]


def test_system_control_can_be_requested_when_the_agent_allows_it(client):
    session, headers = pair(client, system_control=True)
    assert session["scopes"] == ["basic", "system"]
    assert client.get(f"{API}/agent", headers=headers).json()["agent"]["scopes"] == ["basic", "system"]


def test_system_control_is_refused_with_403_when_the_agent_was_not_started_with_it(world):
    from fastapi.testclient import TestClient
    from security import SessionStore
    from server import create_app
    from tracking_service import TrackingService
    app = create_app(service=TrackingService(idle_grace=None),
                     sessions=SessionStore(code=PAIRING_CODE, allow_system_control=False))
    with TestClient(app, base_url="http://127.0.0.1:8000") as plain:
        reply = plain.post(f"{API}/session", json={"code": PAIRING_CODE, "system_control": True})
        assert reply.status_code == 403 and error_code(reply) == "system_control_disabled"
        assert plain.post(f"{API}/session", json={"code": PAIRING_CODE}).status_code == 201


def test_logging_out_ends_the_session(client):
    _, headers = pair(client)
    assert client.delete(f"{API}/session", headers=headers).status_code == 204
    assert client.get(f"{API}/engine", headers=headers).status_code == 401
    assert client.delete(f"{API}/session", headers=headers).status_code == 401


# --- authentication on every route ---------------------------------------------------------------------
PROTECTED = [("GET", "/agent"), ("GET", "/engine"), ("POST", "/engine/start"), ("POST", "/engine/stop"),
             ("GET", "/modes"), ("POST", "/modes/draw/activate"), ("POST", "/modes/draw/deactivate"),
             ("GET", "/settings"), ("PATCH", "/settings"), ("DELETE", "/session"), ("POST", "/preview/ticket"),
             ("GET", "/modes/settings"), ("PATCH", "/modes/mouse/settings")]


@pytest.mark.parametrize("method,path", PROTECTED)
def test_every_route_refuses_requests_without_a_session(client, service, method, path):
    reply = client.request(method, API + path, json={} if method == "PATCH" else None)
    assert reply.status_code == 401 and error_code(reply) == "unauthorized"
    assert reply.headers["www-authenticate"] == "Bearer"
    assert service.status()["state"] == "stopped"                     # and nothing happened


@pytest.mark.parametrize("header", ["Bearer nope", "Basic abc", "Bearer", "nope", ""])
def test_bad_authorization_headers_are_refused(client, header):
    assert client.get(f"{API}/engine", headers={"Authorization": header}).status_code == 401


def test_a_preview_ticket_cannot_be_used_as_a_token(client):
    _, headers = pair(client)
    ticket = client.post(f"{API}/preview/ticket", headers=headers).json()["ticket"]
    assert client.get(f"{API}/engine", headers={"Authorization": f"Bearer {ticket}"}).status_code == 401


# --- agent and engine ------------------------------------------------------------------------------------
def test_agent_status(client):
    _, headers = pair(client)
    agent = client.get(f"{API}/agent", headers=headers).json()["agent"]
    assert agent["name"] == "gestureos-agent" and agent["api_version"] == 1 and agent["version"]
    assert agent["system_control"] == {"available": True}
    assert agent["sessions"] == 1 and agent["websockets"] == 0 and agent["uptime_seconds"] >= 0


def test_engine_status_when_stopped(client):
    _, headers = pair(client)
    reply = client.get(f"{API}/engine", headers=headers)
    assert reply.status_code == 200
    assert reply.json()["engine"] == {
        "state": "stopped", "mode": "draw", "armed": False, "max_hands": 1, "camera_index": 0, "frame": None, "fps": 0.0,
        "hand_present": False, "started_at": None, "error": None}


def test_start_is_202_then_200_when_repeated_and_never_starts_two_loops(client, world):
    _, headers = pair(client)
    first = client.post(f"{API}/engine/start", headers=headers)
    assert first.status_code == 202
    assert first.json()["changed"] is True and first.json()["engine"]["state"] == "starting"
    again = client.post(f"{API}/engine/start", headers=headers)
    assert again.status_code == 200 and again.json()["changed"] is False
    assert wait_for(lambda: client.get(f"{API}/engine", headers=headers).json()["engine"]["state"] == "running")
    third = client.post(f"{API}/engine/start", headers=headers)
    assert third.status_code == 200 and third.json()["engine"]["state"] == "running"
    assert world["max_open"] == 1


def test_stop_is_200_idempotent_and_releases_the_camera(client, world):
    _, headers = pair(client)
    start(client, headers)
    stopped = client.post(f"{API}/engine/stop", headers=headers)
    assert stopped.status_code == 200 and stopped.json() == {
        "changed": True, "engine": {**stopped.json()["engine"], "state": "stopped"}}
    assert world["released"] and world["tracker_closed"]
    again = client.post(f"{API}/engine/stop", headers=headers)
    assert again.status_code == 200 and again.json()["changed"] is False


def test_a_camera_failure_shows_up_in_the_engine_status_and_start_can_be_retried(client, world):
    _, headers = pair(client)
    world["can_open"] = False
    assert client.post(f"{API}/engine/start", headers=headers).status_code == 202
    assert wait_for(lambda: client.get(f"{API}/engine", headers=headers).json()["engine"]["state"] == "error")
    engine = client.get(f"{API}/engine", headers=headers).json()["engine"]
    assert engine["error"]["code"] == "camera_unavailable"
    world["can_open"] = True
    assert client.post(f"{API}/engine/start", headers=headers).status_code == 202
    assert wait_for(lambda: client.get(f"{API}/engine", headers=headers).json()["engine"]["state"] == "running")


# --- modes ----------------------------------------------------------------------------------------------------
def test_modes_listing(client):
    _, headers = pair(client)
    body = client.get(f"{API}/modes", headers=headers).json()
    assert body["active"] == "draw"
    assert [m["id"] for m in body["modes"]] == ["draw", "keyboard", "mouse", "volume", "zoom", "media"]
    assert set(body["modes"][0]) == {"id", "name", "description", "notes", "requires_system_control", "available",
                                     "unavailable_reason", "active", "gestures", "has_settings"}


def test_activate_and_deactivate_a_mode(client, world):
    _, headers = pair(client)
    start(client, headers)
    on = client.post(f"{API}/modes/keyboard/activate", headers=headers)
    assert on.status_code == 200 and on.json()["changed"] is True and on.json()["engine"]["mode"] == "keyboard"
    assert client.post(f"{API}/modes/keyboard/activate", headers=headers).json()["changed"] is False
    assert client.get(f"{API}/modes", headers=headers).json()["active"] == "keyboard"
    off = client.post(f"{API}/modes/keyboard/deactivate", headers=headers)
    assert off.status_code == 200 and off.json()["engine"]["mode"] == "draw"


def test_mode_errors_have_the_right_status_codes(client, world):
    _, headers = pair(client)
    not_running = client.post(f"{API}/modes/keyboard/activate", headers=headers)
    assert not_running.status_code == 409 and error_code(not_running) == "engine_not_running"
    start(client, headers)
    unknown = client.post(f"{API}/modes/fly/activate", headers=headers)
    assert unknown.status_code == 404 and error_code(unknown) == "unknown_mode"
    assert client.post(f"{API}/modes/fly/deactivate", headers=headers).status_code == 404
    default = client.post(f"{API}/modes/draw/deactivate", headers=headers)
    assert default.status_code == 409 and error_code(default) == "default_mode"
    inactive = client.post(f"{API}/modes/keyboard/deactivate", headers=headers)
    assert inactive.status_code == 409 and error_code(inactive) == "mode_not_active"


def test_system_modes_need_a_session_with_system_control(client, world, system):
    plain_session, plain = pair(client)
    _, privileged = pair(client, system_control=True)
    start(client, plain)

    refused = client.post(f"{API}/modes/mouse/activate", headers=plain)
    assert refused.status_code == 403 and error_code(refused) == "system_control_not_authorized"
    assert client.get(f"{API}/engine", headers=plain).json()["engine"]["armed"] is False
    assert not system.named("move")

    allowed = client.post(f"{API}/modes/mouse/activate", headers=privileged)
    assert allowed.status_code == 200
    assert allowed.json()["engine"]["mode"] == "mouse" and allowed.json()["engine"]["armed"] is True
    assert wait_for(lambda: system.named("move"))


def test_a_mode_that_cannot_start_is_503_not_a_crash(client, world, system, monkeypatch):
    monkeypatch.setattr(system, "get_volume", lambda: (_ for _ in ()).throw(RuntimeError("no audio device")))
    _, headers = pair(client, system_control=True)
    start(client, headers)
    reply = client.post(f"{API}/modes/volume/activate", headers=headers)
    assert reply.status_code == 503 and error_code(reply) == "mode_unavailable"
    assert client.get(f"{API}/engine", headers=headers).json()["engine"]["mode"] == "draw"


def test_ending_the_only_system_session_stops_controlling_the_computer(client, world, system):
    _, plain = pair(client)
    _, privileged = pair(client, system_control=True)
    start(client, plain)
    client.post(f"{API}/modes/zoom/activate", headers=privileged)
    assert client.get(f"{API}/engine", headers=plain).json()["engine"]["armed"] is True
    client.delete(f"{API}/session", headers=privileged)
    engine = client.get(f"{API}/engine", headers=plain).json()["engine"]
    assert engine["mode"] == "draw" and engine["armed"] is False


def test_system_modes_are_403_when_the_agent_has_no_system_control(world):
    from fastapi.testclient import TestClient
    from security import SessionStore
    from server import create_app
    from tracking_service import TrackingService
    service = TrackingService(idle_grace=None)
    app = create_app(service=service, sessions=SessionStore(code=PAIRING_CODE))
    with TestClient(app, base_url="http://127.0.0.1:8000") as plain:
        headers = {"Authorization": "Bearer " + plain.post(f"{API}/session", json={"code": PAIRING_CODE}).json()["session"]["token"]}
        assert not {m["id"]: m for m in plain.get(f"{API}/modes", headers=headers).json()["modes"]}["mouse"]["available"]
        plain.post(f"{API}/engine/start", headers=headers)
        assert wait_for(lambda: service.status()["state"] == "running")
        reply = plain.post(f"{API}/modes/mouse/activate", headers=headers)
        assert reply.status_code == 403 and error_code(reply) == "system_control_disabled"


# --- settings ---------------------------------------------------------------------------------------------------
def test_settings_can_be_read_and_changed(client):
    _, headers = pair(client)
    body = client.get(f"{API}/settings", headers=headers).json()
    assert body["settings"] == {"camera_index": 0, "preview_quality": 75, "preview_width": 1280, "preview_fps": 30}
    assert body["limits"]["preview_quality"] == {"min": 30, "max": 95}
    changed = client.patch(f"{API}/settings", headers=headers, json={"preview_quality": 60, "preview_fps": 15})
    assert changed.status_code == 200
    assert changed.json()["settings"]["preview_quality"] == 60 and changed.json()["settings"]["preview_fps"] == 15
    assert client.get(f"{API}/settings", headers=headers).json()["settings"]["preview_fps"] == 15


@pytest.mark.parametrize("body", [{"preview_quality": 5}, {"preview_quality": "high"}, {"mirror": True},
                                  {"camera_index": 99}, {"preview_fps": 0}])
def test_bad_settings_are_422_and_change_nothing(client, body):
    _, headers = pair(client)
    reply = client.patch(f"{API}/settings", headers=headers, json=body)
    assert reply.status_code == 422 and error_code(reply) == "validation_error"
    assert client.get(f"{API}/settings", headers=headers).json()["settings"]["preview_quality"] == 75


def test_the_camera_cannot_be_changed_while_running(client, world):
    _, headers = pair(client)
    start(client, headers)
    reply = client.patch(f"{API}/settings", headers=headers, json={"camera_index": 1})
    assert reply.status_code == 409 and error_code(reply) == "engine_running"
    client.post(f"{API}/engine/stop", headers=headers)
    assert client.patch(f"{API}/settings", headers=headers, json={"camera_index": 1}).status_code == 200


# --- preview -----------------------------------------------------------------------------------------------------
def ticket_for(client, headers):
    reply = client.post(f"{API}/preview/ticket", headers=headers)
    assert reply.status_code == 200, reply.text
    return reply.json()["ticket"]


def test_a_preview_ticket_is_short_lived_and_not_cached(client):
    _, headers = pair(client)
    reply = client.post(f"{API}/preview/ticket", headers=headers)
    assert reply.status_code == 200 and reply.headers["cache-control"] == "no-store"
    body = reply.json()
    assert set(body) == {"ticket", "expires_in"} and body["expires_in"] <= 60
    assert ticket_for(client, headers) != body["ticket"]


def test_preview_needs_a_running_camera(client):
    _, headers = pair(client)
    reply = client.get(f"{API}/preview", params={"ticket": ticket_for(client, headers)})
    assert reply.status_code == 409 and error_code(reply) == "engine_not_running"


def test_the_preview_refuses_everything_but_a_ticket_from_our_page(client, service):
    session, headers = pair(client)
    service.start()
    assert wait_for(lambda: service.status()["state"] == "running")
    good = ticket_for(client, headers)
    # no Origin header: this is what a plain <img> on another website sends
    from fastapi.testclient import TestClient
    bare = TestClient(client.app, base_url="http://127.0.0.1:8000")          # sends no Origin at all
    no_origin = bare.get(f"{API}/preview", params={"ticket": good})
    assert no_origin.status_code == 403 and error_code(no_origin) == "origin_required"
    evil = client.get(f"{API}/preview", params={"ticket": good}, headers={"origin": "https://evil.example"})
    assert evil.status_code == 403 and error_code(evil) == "origin_not_allowed"
    assert client.app.state.sessions.redeem_preview_ticket(good) is not None    # a refused page cannot burn it
    # the session token is not a way in, and neither is a made-up or missing ticket
    assert client.get(f"{API}/preview", headers=headers).status_code == 401
    assert client.get(f"{API}/preview", params={"ticket": session["token"]}).status_code == 401
    assert client.get(f"{API}/preview", params={"ticket": "wrong"}).status_code == 401
    assert client.get(f"{API}/preview").status_code == 401
    assert client.get(f"{API}/preview", params={"key": "anything"}).status_code == 401      # the old way is gone


def test_a_ticket_is_used_up_even_when_the_camera_was_not_running(client):
    _, headers = pair(client)
    ticket = ticket_for(client, headers)
    assert client.get(f"{API}/preview", params={"ticket": ticket}).status_code == 409
    assert client.get(f"{API}/preview", params={"ticket": ticket}).status_code == 401


def test_a_revoked_session_has_no_working_tickets(client, service):
    _, headers = pair(client)
    service.start()
    assert wait_for(lambda: service.status()["state"] == "running")
    ticket = ticket_for(client, headers)
    assert client.delete(f"{API}/session", headers=headers).status_code == 204
    assert client.get(f"{API}/preview", params={"ticket": ticket}).status_code == 401
    assert client.post(f"{API}/preview/ticket", headers=headers).status_code == 401


# --- developer docs -----------------------------------------------------------------------------------------------
def test_openapi_and_docs_are_off_by_default(client):
    for path in (f"{API}/openapi.json", f"{API}/docs", "/openapi.json", "/docs", "/redoc"):
        reply = client.get(path)
        assert reply.status_code == 404, path
        assert error_code(reply) == "not_found"


def test_the_dev_docs_flag_turns_openapi_on(service, sessions):
    from fastapi.testclient import TestClient
    from server import ALLOWED_ORIGINS, create_app
    app = create_app(service=service, sessions=sessions, dev_docs=True)
    with TestClient(app, base_url="http://127.0.0.1:8000", headers={"origin": ALLOWED_ORIGINS[0]}) as dev:
        assert dev.get(f"{API}/openapi.json").status_code == 200
        assert dev.get(f"{API}/docs").status_code == 200


def test_the_dev_docs_flag_is_announced_in_the_banner(service, sessions):
    from server import _banner
    assert "Developer docs" not in _banner(sessions, service, 8000)
    assert "Developer docs:  ON" in _banner(sessions, service, 8000, dev_docs=True)


def test_the_command_line_has_a_dev_docs_flag_that_is_off_unless_given(monkeypatch):
    import server
    seen = []
    monkeypatch.setattr(server, "create_app", lambda **kw: seen.append(kw) or object())
    monkeypatch.setattr(server.uvicorn, "run", lambda *a, **k: None)
    server.main([])
    server.main(["--dev-docs"])
    assert [kw["dev_docs"] for kw in seen] == [False, True]


# --- error shapes and unknown routes ----------------------------------------------------------------------------------
def test_unknown_routes_and_methods_use_the_same_error_shape(client):
    _, headers = pair(client)
    missing = client.get(f"{API}/launch-missiles", headers=headers)
    assert missing.status_code == 404 and error_code(missing) == "not_found"
    wrong_method = client.put(f"{API}/engine", headers=headers)
    assert wrong_method.status_code == 405 and error_code(wrong_method) == "method_not_allowed"
    assert set(missing.json()["error"]) == {"code", "message"}


def test_no_endpoint_can_run_commands_or_code(service, sessions):
    from fastapi.testclient import TestClient
    from server import create_app
    with TestClient(create_app(service=service, sessions=sessions, dev_docs=True), base_url="http://127.0.0.1:8000") as dev:
        paths = sorted(dev.get(f"{API}/openapi.json").json()["paths"])
    assert paths == [f"{API}/agent", f"{API}/engine", f"{API}/engine/start", f"{API}/engine/stop",
                     f"{API}/modes", f"{API}/modes/settings", f"{API}/modes/{{mode}}/activate",
                     f"{API}/modes/{{mode}}/deactivate", f"{API}/modes/{{mode}}/settings",
                     f"{API}/preview", f"{API}/preview/ticket", f"{API}/session", f"{API}/settings", "/health"]


# --- who may call ---------------------------------------------------------------------------------------------------------
def test_other_websites_are_refused_even_with_a_valid_token(client):
    _, headers = pair(client)
    evil = {**headers, "origin": "https://evil.example"}
    for reply in (client.get(f"{API}/engine", headers=evil),
                  client.post(f"{API}/engine/start", headers=evil),
                  client.post(f"{API}/session", json={"code": PAIRING_CODE}, headers={"origin": "https://evil.example"})):
        assert reply.status_code == 403 and error_code(reply) == "origin_not_allowed"
    assert client.get(f"{API}/engine", headers=headers).json()["engine"]["state"] == "stopped"


def test_the_other_allowed_origin_works_and_cors_headers_are_only_for_allowed_origins(client):
    good = client.get("/health", headers={"origin": ALLOWED_ORIGINS[1]})
    assert good.headers["access-control-allow-origin"] == ALLOWED_ORIGINS[1]
    bad = client.get("/health", headers={"origin": "https://evil.example"})
    assert "access-control-allow-origin" not in bad.headers


def test_the_cors_preflight_allows_the_authorization_header_for_our_page_only(client):
    ask = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization,content-type"}
    ok = client.options(f"{API}/engine/start", headers={"origin": ALLOWED_ORIGINS[0], **ask})
    assert ok.status_code == 200 and "authorization" in ok.headers["access-control-allow-headers"].lower()
    bad = client.options(f"{API}/engine/start", headers={"origin": "https://evil.example", **ask})
    assert bad.status_code == 400


def test_requests_for_other_host_names_are_refused_against_dns_rebinding(client):
    reply = client.get("/health", headers={"host": "evil.example:8000"})
    assert reply.status_code == 400
    assert client.get("/health", headers={"host": "localhost:8000"}).status_code == 200


def test_requests_with_no_origin_still_need_a_token(client):
    bare = client.get(f"{API}/engine", headers={"origin": ""})
    assert bare.status_code in (401, 403)


def test_a_picture_that_starts_after_its_session_ended_stops_at_once(service, sessions):
    import asyncio
    from server import mjpeg_stream
    session = sessions.pair(PAIRING_CODE)
    sessions.revoke(session)

    async def collect():
        registry, lock = {}, __import__("threading").Lock()
        return [part async for part in mjpeg_stream(service.preview, session.id, sessions, registry, lock)], registry

    parts, registry = asyncio.run(asyncio.wait_for(collect(), 2))
    assert parts == [] and registry == {}                   # no frames sent, and nothing left registered


# --- mode settings -------------------------------------------------------------------------------------------
def test_mode_settings_can_be_read_and_changed(client):
    _, headers = pair(client)
    body = client.get(f"{API}/modes/settings", headers=headers).json()["settings"]
    assert set(body) == {"mouse", "volume", "zoom", "media"}
    assert body["mouse"]["values"]["sensitivity"] == 1.0
    field = next(f for f in body["mouse"]["fields"] if f["name"] == "sensitivity")
    assert (field["min"], field["max"], field["step"]) == (0.5, 2.0, 0.1)

    changed = client.patch(f"{API}/modes/mouse/settings", headers=headers, json={"sensitivity": 1.5, "smoothing": 7})
    assert changed.status_code == 200 and changed.json()["mode"] == "mouse"
    assert changed.json()["values"]["sensitivity"] == 1.5 and changed.json()["values"]["smoothing"] == 7
    again = client.get(f"{API}/modes/settings", headers=headers).json()["settings"]
    assert again["mouse"]["values"]["sensitivity"] == 1.5 and again["volume"]["values"]["speed"] == 35


@pytest.mark.parametrize("body", [{"sensitivity": 5}, {"sensitivity": "high"}, {"bogus": 1}, {"smoothing": 0},
                                  {"scroll_speed": 99}, {"sensitivity": None, "smoothing": 99}])
def test_bad_mode_settings_are_refused_with_the_usual_error_shape(client, body):
    _, headers = pair(client)
    reply = client.patch(f"{API}/modes/mouse/settings", headers=headers, json=body)
    assert reply.status_code == 422 and error_code(reply) == "validation_error"
    assert reply.json()["error"]["details"]
    assert client.get(f"{API}/modes/settings", headers=headers).json()["settings"]["mouse"]["values"]["sensitivity"] == 1.0


@pytest.mark.parametrize("raw", ["[1,2]", "5", "not json", "", "null"])
def test_mode_settings_need_a_json_object(client, raw):
    _, headers = pair(client)
    reply = client.patch(f"{API}/modes/mouse/settings", headers={**headers, "Content-Type": "application/json"},
                         content=raw)
    assert reply.status_code == 422 and error_code(reply) == "validation_error"


def test_mode_settings_for_unknown_modes_and_modes_without_settings(client):
    _, headers = pair(client)
    unknown = client.patch(f"{API}/modes/dance/settings", headers=headers, json={})
    assert unknown.status_code == 404 and error_code(unknown) == "unknown_mode"
    assert client.patch(f"{API}/modes/draw/settings", headers=headers, json={"x": 1}).status_code == 422
    assert client.patch(f"{API}/modes/draw/settings", headers=headers, json={}).status_code == 200


def test_other_websites_cannot_change_mode_settings(client):
    _, headers = pair(client)
    evil = client.patch(f"{API}/modes/mouse/settings", headers={**headers, "origin": "https://evil.example"},
                        json={"sensitivity": 2.0})
    assert evil.status_code == 403
    assert client.get(f"{API}/modes/settings", headers=headers).json()["settings"]["mouse"]["values"]["sensitivity"] == 1.0


def test_a_mode_that_cannot_work_here_is_refused_with_its_reason(world, system):
    from fastapi.testclient import TestClient
    from security import SessionStore
    from server import ALLOWED_ORIGINS, create_app
    from tracking_service import TrackingService
    caps = {"mouse": (True, ""), "media": (True, ""), "volume": (False, "This mode only works on Windows."), "zoom": (False, "x")}
    limited = type("Limited", (), {"capabilities": lambda self: caps, "__getattr__": lambda self, n: getattr(system, n)})()
    service = TrackingService(system=limited, idle_grace=None)
    sessions = SessionStore(allow_system_control=True, code=PAIRING_CODE)
    with TestClient(create_app(service=service, sessions=sessions), base_url="http://127.0.0.1:8000",
                    headers={"origin": ALLOWED_ORIGINS[0]}) as c:
        _, headers = pair(c, system_control=True)
        start(c, headers)
        reply = c.post(f"{API}/modes/volume/activate", headers=headers)
        assert reply.status_code == 503 and error_code(reply) == "mode_unavailable"
        assert "Windows" in reply.json()["error"]["message"]
        listing = {m["id"]: m for m in c.get(f"{API}/modes", headers=headers).json()["modes"]}
        assert listing["volume"]["available"] is False and "Windows" in listing["volume"]["unavailable_reason"]
        assert c.post(f"{API}/modes/mouse/activate", headers=headers).status_code == 200
    service.shutdown()
