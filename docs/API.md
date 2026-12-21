# GestureOS agent API (version 1)

The agent is a small server on your own computer, next to the webcam. The React page talks to it over REST and one WebSocket.

- Address: `http://127.0.0.1:8000` (localhost only)
- Allowed pages: `http://localhost:5173` and `http://127.0.0.1:5173`
- Start it: `python server.py` (add `--allow-system-control` to let pages control mouse, volume, zoom and media)

| Job | How |
|---|---|
| Hand landmarks, gestures, events | WebSocket `/api/v1/ws` (about 30 small messages per second) |
| Camera picture | `GET /api/v1/preview`, Motion JPEG for an `<img>` tag |
| Start, stop, modes, settings | REST under `/api/v1` |

## Pairing and sessions

1. The agent prints a **pairing code** in its terminal when it starts, for example `JZEM-5MPP`.
2. The page sends it to `POST /api/v1/session` and gets a `token`.
3. Send the token as `Authorization: Bearer <token>` on every request, and as the first WebSocket message.
4. An `<img>` tag cannot send headers, so the camera picture uses a one-use **preview ticket** from `POST /api/v1/preview/ticket`.
5. `DELETE /api/v1/session` ends the session: its token, tickets, WebSockets and open pictures stop at once.

5 wrong codes lock pairing for 60 seconds (`429`). At most 8 sessions exist. Restarting the agent ends every session.

**System control.** The modes mouse, volume, zoom and media act on the real computer. They need all three: the agent started with `--allow-system-control`, a session paired with `"system_control": true`, and an explicit activate request. The agent can only press play/pause, next, previous and mute, and never runs commands.

**Safety in the system modes.** The hand is ignored for 1.5 seconds after a mode starts (`state.settling`). After that a control acts only on a fresh gesture. Volume changes at most 35 points per second. **Holding a fist for 2 seconds** switches the controls off and returns to draw (`state.emergency_progress`, then a `mode_changed` message with `"reason": "emergency_stop"`). In keyboard mode a 1.5 second fist leaves the mode (`"reason": "exit_mode"`). In draw mode a fist is undo.

**Camera.** Tracking stops by itself 10 seconds after the last WebSocket closes, so the camera never stays on by accident.

## Errors

```json
{ "error": { "code": "engine_not_running", "message": "Start tracking first." } }
```

Validation errors (`422`) add `"details": [{"field": "...", "problem": "..."}]`. Use `code`, not the message, in programs.

| Status | Codes |
|---|---|
| 401 | `unauthorized`, `invalid_pairing_code` |
| 403 | `origin_not_allowed`, `system_control_disabled`, `system_control_not_authorized` |
| 404 | `not_found`, `unknown_mode` |
| 409 | `engine_not_running`, `engine_stopping`, `engine_running`, `default_mode`, `mode_not_active` |
| 422 | `validation_error` |
| 429 | `pairing_locked`, `too_many_previews` |
| 503 | `shutting_down`, `mode_unavailable` |

## REST endpoints

All need the Bearer token except `GET /health` and `POST /session`.

| Method and path | Purpose |
|---|---|
| `GET /health` | Is the agent running |
| `POST /api/v1/session` | Pair (201). `DELETE` logs out (204) |
| `GET /api/v1/agent` | Agent info |
| `GET /api/v1/engine` | Tracking status |
| `POST /api/v1/engine/start` | Start tracking (202; the camera opens in the background) |
| `POST /api/v1/engine/stop` | Stop tracking and release the camera |
| `GET /api/v1/modes` | The modes and which is active |
| `POST /api/v1/modes/{mode}/activate` | Switch to a mode (`draw`, `keyboard`, `mouse`, `volume`, `zoom`, `media`) |
| `POST /api/v1/modes/{mode}/deactivate` | Leave a mode, back to draw |
| `GET /api/v1/modes/settings` | Every mode's settings, limits and values |
| `PATCH /api/v1/modes/{mode}/settings` | Change a mode's settings |
| `GET /api/v1/settings`, `PATCH /api/v1/settings` | Camera and preview settings |
| `POST /api/v1/preview/ticket` | One-use ticket for the camera picture |
| `GET /api/v1/preview?ticket=...` | The camera picture |

Modes can only change while tracking runs. Draw is the default and cannot be deactivated. Stopping tracking resets to draw.

### Examples

```
POST /api/v1/session
{"code":"JZEM-5MPP","system_control":true}
201 {"session":{"token":"B7j2dpb3...","scopes":["basic","system"]}}
```

```
GET /api/v1/engine
200 {"engine":{"state":"running","mode":"draw","armed":false,"max_hands":1,"camera_index":0,
     "frame":{"width":1280,"height":720},"fps":28.4,"hand_present":true,"started_at":1797812084499,"error":null}}
```

`state` is `stopped`, `starting`, `running`, `stopping` or `error`. After a failure, `error` holds `code` (`camera_unavailable`, `camera_lost`, `camera_busy` or `engine_failed`) and a message. Call start again to retry.

```
GET /api/v1/modes
200 {"active":"draw","modes":[{"id":"mouse","name":"Mouse","description":"...","notes":"...",
     "gestures":[["Index finger","Moves the cursor"], ...],"requires_system_control":true,
     "available":true,"unavailable_reason":"","active":false,"has_settings":true}, ...]}
```

`available` is false when the mode cannot work, and `unavailable_reason` says why. The keyboard mode also has `layout` (each key as `[label, left, top, right, bottom]`) while tracking runs.

```
PATCH /api/v1/modes/mouse/settings   {"sensitivity":1.5}
200 {"mode":"mouse","values":{"sensitivity":1.5,"smoothing":5, ...}}
```

Only the listed fields are accepted, as numbers inside their limits. Changes apply at once and last until the agent restarts.

## WebSocket: `ws://127.0.0.1:8000/api/v1/ws`

The page's `Origin` must be allowed. Handshake:

```
<- {"type":"connection_established","timestamp":...,"data":{"connection_id":"83725c85","protocol_version":1,"auth_timeout_seconds":5}}
-> {"type":"auth","data":{"token":"<session token>"}}
<- {"type":"connection_status","timestamp":...,"data":{"state":"authenticated","scopes":["basic","system"]}}
<- {"type":"engine_status","timestamp":...,"data":{ ...same as GET /engine... }}
```

`auth` must come first, within 5 seconds. A bad token closes the connection with code **4401**. The page can only send `auth` and `ping`; starting, stopping and modes are REST calls. Messages over 4096 bytes or invalid JSON get an `error` reply, and ten bad messages in a row close the connection.

### Messages from the agent

Every message is `{"type": ..., "timestamp": <ms since 1970>, "data": {...}}`.

| `type` | When | `data` |
|---|---|---|
| `engine_status` | Sign-in, and whenever the state changes | same as `GET /engine` |
| `mode_changed` | A mode started or ended | `mode`, `previous`, `armed`, and `reason` (`emergency_stop` or `exit_mode`) |
| `hand_detected`, `hand_lost` | A hand appeared or disappeared | `hand_id` |
| `hand_landmarks` | Every frame while a hand is visible | see below |
| `gesture_recognized` | The gesture changed | `hand_id`, `gesture`, `previous` |
| `drawing_event` | Draw mode only | `event`: `pen_down`, `pen_up` (with `point`), `undo`, `redo` |
| `error` | Something went wrong | `code`, `message`, `recoverable` |
| `pong` | Reply to `ping` | `id`, `server_time` |

```json
{"type":"hand_landmarks","timestamp":1797812121577,"data":{
  "hands":[{"hand_id":0,"landmarks":[[0.5,0.85],[0.4297,0.7792], "... 21 points in all ..."],"fingers":[0,1,0,0,0]}],
  "mode":"draw","state":{"pose":"pen","pen":true},"frame":{"width":1280,"height":720}}}
```

- `landmarks`: 21 MediaPipe points as `[x, y]`, shares of the picture from 0 to 1, already mirrored like the preview. The index fingertip is point 8.
- `fingers`: `[thumb, index, middle, ring, pinky]`, 1 = up.
- `state`: what the active mode reports, for example `pose` and `pen` in draw, `level`, `locked` and `muted` in volume, `pinching`, `dragging` and `scrolling` in mouse, `hover` and `text` in keyboard. System modes also report `settling` and `emergency_progress`, and keyboard reports `exit_progress`. A control that fails reports `error` and tracking goes on.

### Delivery

- Events (everything except `hand_landmarks`) arrive in order and are never dropped.
- `hand_landmarks` is "newest wins": a slow page skips frames but always gets the latest.
- A page that falls 500 events behind gets `client_too_slow` and is disconnected. Close codes: 4401 not signed in or session ended, 1008 bad origin or too many bad messages, 1013 too slow or too many connections, 1001 agent shutting down.

## Preview

`POST /preview/ticket` answers `{"ticket":"...","expires_in":30}`. The ticket works once, lasts 30 seconds and belongs to that session. Use it as:

```html
<img crossorigin="anonymous" referrerpolicy="no-referrer" src="http://127.0.0.1:8000/api/v1/preview?ticket=...">
```

The stream is Motion JPEG (`multipart/x-mixed-replace`). It needs the `Origin` of an allowed page (`403` otherwise), `409 engine_not_running` unless tracking runs, and ends when its session ends or tracking stops. Ask for a new ticket whenever the picture reloads. Quality, width and frame rate come from `PATCH /settings`.

## Developer docs

The OpenAPI page (`/api/v1/docs`) is **off by default**. Start the agent with `python server.py --dev-docs` to turn it on.
