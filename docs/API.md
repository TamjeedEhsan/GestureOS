# GestureOS agent API (version 1)

The agent is a small server that runs on your own computer, next to the webcam. The React app talks to it over HTTP (REST) and one WebSocket. Everything here was checked against a running agent.

- Address: `http://127.0.0.1:8000` (localhost only, nothing else on your network can reach it)
- Allowed pages: `http://localhost:5173` and `http://127.0.0.1:5173`
- Start it: `python server.py` (add `--allow-system-control` to let pages control mouse, volume, zoom and media)

## How the pieces fit

| Job | Where | Why |
|---|---|---|
| Hand landmarks, gestures, events | WebSocket `/api/v1/ws`, small JSON (about 540 bytes, 30 per second) | Needs low delay and in-order events |
| Camera picture | `GET /api/v1/preview`, Motion JPEG for an `<img>` tag | The browser decodes it itself, and it can be dropped without losing tracking |
| Starting, stopping, modes, settings | REST under `/api/v1` | Simple requests with a clear answer |

The picture is only made while a preview is open. The browser draws the hand and the strokes on a canvas on top of it, using the landmarks, which are shares (0 to 1) of the picture, so the preview size does not matter.

## Pairing and sessions

1. The agent prints a **pairing code** in its terminal when it starts, for example `JZEM-5MPP`.
2. The page asks the person for it once, and sends it to `POST /api/v1/session`.
3. The answer holds a `token`. Send it as `Authorization: Bearer <token>` on every request, and as the first WebSocket message.
4. The camera picture cannot send the token (an `<img>` tag has no headers), so the page asks `POST /api/v1/preview/ticket` for a **preview ticket** and puts that in the image URL (see Preview below).
5. `DELETE /api/v1/session` ends the session for good (this is what Disconnect does): its token and tickets stop working, its WebSockets close with 4401, and its open camera pictures stop at once. Pairing is needed again.

Sessions do not expire by themselves yet (they last until `DELETE /session`, eviction, or an agent restart).

Rules: 5 wrong codes lock pairing for 60 seconds (`429` with `Retry-After`). At most 8 sessions exist, the oldest is dropped. Restarting the agent ends every session.

**System control.** The modes mouse, volume, zoom and media act on the real computer. They need all three of: the agent started with `--allow-system-control`, a session paired with `"system_control": true`, and an explicit activate request. When the last system session ends, or tracking stops, the agent goes back to draw mode and gives the screen back at normal zoom.

**System control safety.** Three rules keep the system modes from acting by accident:

1. **Settle delay.** For 1.5 seconds after a system mode starts (or the controls are armed again) the hand is ignored. `state.settling` counts down the seconds left; it is 0 afterwards.
2. **Fresh gesture.** After the delay, a control acts only on a new gesture, never on one the hand was already making:
   - *mouse*: the hand must be seen not pinching before a pinch clicks.
   - *media*: a hand shape that is not a command must be seen before a held shape counts.
   - *volume* and *zoom*: the hand must "pick up" the value, that is come near the current volume or zoom (5 points of volume, half a zoom step) or sweep across it. `state.engaged` says whether it has. Losing the hand, raising the pinky (lock) and entering the mode again all start over. Entering volume mode never changes the volume by itself.
3. **Emergency stop.** A fist (all five fingers down) held for 2 seconds in any system mode switches the controls off at once and returns to draw mode. It also works during the settle delay. A fist that opens for less than 0.3 seconds keeps counting. `state.emergency_progress` goes from 0 to 1 while the fist is held, and the controls see no hand at all while it is counting, so closing the hand cannot click or move the volume. The agent sends `mode_changed` with `"reason": "emergency_stop"`. In draw mode a fist is still the undo gesture and never stops anything. The stop button in the page and Ctrl+C in the agent's terminal still work as backups.

**Volume speed.** The volume changes at most 35 points per second, up and down, and can reach 0% and 100%.

**Camera safety.** Tracking stops by itself 10 seconds after the last WebSocket closes (or if none ever connects), so the camera light never stays on by accident. Stopping the agent also releases the camera.

## Errors

Every error from `/api/v1` has the same shape:

```json
{ "error": { "code": "engine_not_running", "message": "Start tracking first." } }
```

Validation errors (`422`) add `"details": [{"field": "...", "problem": "..."}]`. Use `code`, not the message, in programs.

| Status | Codes |
|---|---|
| 401 | `unauthorized`, `invalid_pairing_code` |
| 403 | `origin_not_allowed`, `system_control_disabled`, `system_control_not_authorized` |
| 404 | `not_found`, `unknown_mode` |
| 405 | `method_not_allowed` |
| 409 | `engine_not_running`, `engine_stopping`, `engine_running`, `default_mode`, `mode_not_active` |
| 422 | `validation_error` |
| 429 | `pairing_locked`, `too_many_previews` |
| 503 | `shutting_down`, `mode_unavailable` |

## REST endpoints

All need `Authorization: Bearer <token>` except `/health` and `POST /session`.

| Method and path | Purpose | Success |
|---|---|---|
| `GET /health` | Is the agent running | 200 |
| `POST /api/v1/session` | Pair | 201 |
| `DELETE /api/v1/session` | Log out | 204 |
| `GET /api/v1/agent` | Agent info | 200 |
| `GET /api/v1/engine` | Engine status | 200 |
| `POST /api/v1/engine/start` | Start tracking | 202 (started), 200 (already starting or running) |
| `POST /api/v1/engine/stop` | Stop tracking, release the camera | 200 (also when already stopped) |
| `GET /api/v1/modes` | Modes and which is active | 200 |
| `GET /api/v1/modes/settings` | Settings of every mode: fields, limits, values | 200 |
| `PATCH /api/v1/modes/{mode}/settings` | Change a mode's settings | 200 |
| `POST /api/v1/modes/{mode}/activate` | Switch to a mode | 200 |
| `POST /api/v1/modes/{mode}/deactivate` | Leave a mode, back to draw | 200 |
| `GET /api/v1/settings` | Settings and their limits | 200 |
| `PATCH /api/v1/settings` | Change settings | 200 |
| `POST /api/v1/preview/ticket` | One-use ticket for the camera picture | 200 |
| `GET /api/v1/preview?ticket=...` | Camera picture (Motion JPEG) | 200 |

Modes can only change while tracking runs (otherwise `409 engine_not_running`). Draw is the default mode: it cannot be deactivated, activate another mode instead. Stopping tracking always resets to draw.

Start returns at once. The camera opens in the background, so watch `engine_status` on the WebSocket (or poll `GET /engine`) for `running` or `error`.

### Examples

```
GET /health
200 {"status":"ok","service":"gestureos-agent","api_version":1}
```

```
POST /api/v1/session
{"code":"JZEM-5MPP","system_control":true}
201 {"session":{"token":"B7j2dpb3IPvwbApuPZgz_yjNVHgRuH2njcVG4UPuYyQ","scopes":["basic","system"]}}

401 {"error":{"code":"invalid_pairing_code","message":"That pairing code is wrong. Look at the agent's terminal."}}
```

```
GET /api/v1/agent
200 {"agent":{"name":"gestureos-agent","version":"0.3.0","api_version":1,"uptime_seconds":14.4,
     "system_control":{"available":true},"websockets":0,"sessions":1,"scopes":["basic","system"]}}
```

```
POST /api/v1/engine/start
202 {"changed":true,"engine":{"state":"starting","mode":"draw","armed":false,"max_hands":1,"camera_index":0,
     "frame":null,"fps":0.0,"hand_present":false,"started_at":null,"error":null}}

GET /api/v1/engine    (a moment later)
200 {"engine":{"state":"running","mode":"draw","armed":false,"max_hands":1,"camera_index":0,
     "frame":{"width":1280,"height":720},"fps":28.4,"hand_present":true,
     "started_at":1797812084499,"error":null}}
```

`state` is one of `stopped`, `starting`, `running`, `stopping`, `error`. `max_hands` is how many hands the engine tracks (1 today; a page should only offer two-hand features when it is 2 or more). After a failure:
`"state":"error","error":{"code":"camera_unavailable","message":"Could not open the camera. Is another program using it?","at":1797812084499}`. Error codes: `camera_unavailable`, `camera_lost`, `camera_busy`, `engine_failed`. Call start again to retry.

```
GET /api/v1/modes
200 {"active":"draw","modes":[
  {"id":"draw","name":"Draw","description":"Draw in the air with your index finger. ...",
   "requires_system_control":false,"available":true,"active":true},
  {"id":"mouse","name":"Mouse","description":"...","requires_system_control":true,"available":true,"active":false}, ...]}
```
Modes: `draw`, `keyboard`, `mouse`, `volume`, `zoom`, `media` (see `MODES.md` for the gestures). Each mode also has `notes` (a limit worth knowing), `gestures` (a list of `[hand shape, what it does]`), `has_settings`, and for `keyboard` while tracking runs, `layout` (every key as `[label, left, top, right, bottom]`, shares of the picture). `available` is false when the mode cannot work, and `unavailable_reason` says why: the agent was started without `--allow-system-control`, or the computer does not support it (for example volume and zoom outside Windows, or a missing `pyautogui` or `pycaw`). Activating such a mode answers `503 mode_unavailable` with the same reason.

```
GET /api/v1/modes/settings
200 {"settings":{"mouse":{"fields":[{"name":"sensitivity","label":"Sensitivity","description":"...","unit":"",
     "min":0.5,"max":2.0,"step":0.1,"default":1.0}, ...],"values":{"sensitivity":1.0,"smoothing":5, ...}}, ...}}

PATCH /api/v1/modes/mouse/settings   {"sensitivity":1.5}
200 {"mode":"mouse","values":{"sensitivity":1.5,"smoothing":5, ...}}
422 {"error":{"code":"validation_error","message":"The settings are not valid.","details":[{"field":"sensitivity","problem":"..."}]}}
```
Only the listed fields are accepted, as numbers inside their limits; anything else is refused and nothing changes. Changes apply at once, also while the mode runs, and are kept until the agent restarts.

```
POST /api/v1/modes/keyboard/activate
200 {"changed":true,"engine":{"state":"running","mode":"keyboard","armed":false, ...}}

POST /api/v1/modes/mouse/activate        (session without system control)
403 {"error":{"code":"system_control_not_authorized","message":"This mode controls the computer and needs a session that was paired with system control."}}

POST /api/v1/modes/volume/activate       (no audio device)
503 {"error":{"code":"mode_unavailable","message":"The volume mode could not start: ..."}}
```

```
GET /api/v1/settings
200 {"settings":{"camera_index":0,"preview_quality":75,"preview_width":1280,"preview_fps":30},
     "limits":{"camera_index":{"min":0,"max":9},"preview_quality":{"min":30,"max":95},
               "preview_width":{"min":320,"max":1280},"preview_fps":{"min":1,"max":30}}}

PATCH /api/v1/settings
{"preview_quality":60,"preview_fps":15}
200 {"settings":{"camera_index":0,"preview_quality":60,"preview_width":1280,"preview_fps":15}}

422 {"error":{"code":"validation_error","message":"The request is not valid.","details":[{"field":"preview_quality","problem":"Input should be greater than or equal to 30"}]}}
409 {"error":{"code":"engine_running","message":"The camera can only be changed while tracking is stopped."}}
```
Unknown settings are refused. `camera_index` can only change while tracking is stopped; the others apply at once.

## WebSocket: `ws://127.0.0.1:8000/api/v1/ws`

The page's `Origin` must be allowed (browsers send it by themselves). A connection from anywhere else is refused before it opens.

### Message shape

Every message from the agent:

```json
{ "type": "hand_detected", "timestamp": 1797812121577, "data": { "hand_id": 0 } }
```
`timestamp` is milliseconds since 1970.

Messages from the page: `{"type": "...", "id": optional, "data": {...}}`. Only `auth` and `ping` exist. Anything else gets an `error` reply (`unsupported_message`, `invalid_json`, `invalid_message`, `message_too_large` over 4096 bytes). Ten bad messages in a row close the connection. Starting, stopping and modes are REST calls, not WebSocket commands.

### Handshake

```
<- {"type":"connection_established","timestamp":...,"data":{"connection_id":"83725c85","protocol_version":1,"auth_timeout_seconds":5}}
-> {"type":"auth","data":{"token":"<session token>"}}
<- {"type":"connection_status","timestamp":...,"data":{"state":"authenticated","connection_id":"83725c85","scopes":["basic","system"]}}
<- {"type":"engine_status","timestamp":...,"data":{"state":"running","mode":"draw", ... same as GET /engine ...}}
```
`auth` must be the first message, within 5 seconds. A bad or missing token gets an `error` (`invalid_token`, `auth_required`, `auth_timeout`) and the connection closes with code **4401**. Nothing else is sent before sign-in.

### Messages from the agent

| `type` | When | `data` |
|---|---|---|
| `connection_established` | Socket opened | `connection_id`, `protocol_version`, `auth_timeout_seconds` |
| `connection_status` | After sign-in; and `state: "shutting_down"` when the agent stops | `state`, `connection_id`, `scopes` |
| `engine_status` | On sign-in and whenever the state changes (starting, running, stopped, error) | same as `GET /engine` |
| `mode_changed` | A mode was activated or deactivated | `mode`, `previous`, `armed`, and `reason` (`"emergency_stop"` for the fist in a computer mode, `"exit_mode"` for the fist in keyboard mode) |
| `hand_detected` | A hand appeared | `hand_id` |
| `hand_lost` | The hand disappeared (also when tracking stops) | `hand_id` |
| `hand_landmarks` | Every frame while a hand is visible | see below |
| `gesture_recognized` | The gesture changed (`pen`, `lift`, `fist`, `palm`, `idle`; other modes report their own) | `hand_id`, `gesture`, `previous` |
| `drawing_event` | Draw mode only | `event`: `pen_down`, `pen_up` (with `point`), `undo`, `redo` |
| `error` | Something went wrong | `code`, `message`, `recoverable` |
| `pong` | Reply to `ping` | `id`, `server_time` |

```json
{"type":"hand_landmarks","timestamp":1797812121577,"data":{
  "hands":[{"hand_id":0,"landmarks":[[0.5,0.85],[0.4297,0.7792], "... 21 points in all ..."],"fingers":[0,1,0,0,0]}],
  "mode":"draw","state":{"pose":"pen","pen":true},"frame":{"width":1280,"height":720}}}
```
- `landmarks`: 21 MediaPipe points as `[x, y]`, shares of the picture from 0 to 1 (already mirrored like the preview). The index fingertip is point 8.
- `fingers`: `[thumb, index, middle, ring, pinky]`, 1 = up.
- `state`: what the active mode reports (draw: `pose` and `pen`; volume: `level`, `locked`, `engaged`, `target`; zoom: `level`, `steps`, `locked`, `engaged`; media: `gesture`, `progress`, `message`; and so on). Mouse also reports `pinching`, `dragging`, `scrolling`, `action` (the last of `click`, `drag`, `drop`, `scroll`) and `box`; volume also `muted` (null when the computer cannot say) and `mute_progress`. Keyboard has `hover`, `text`, `pressed`, `flash` and `exit_progress` (0 to 1, the 1.5 second exit fist). In the system modes (mouse, volume, zoom, media) it also has `settling` (seconds left of the 1.5 second delay) and `emergency_progress` (0 to 1, the 2 second fist), see "System control safety".
- `hand_id` is the position in the list. One hand is tracked for now; the format already allows two.

```json
{"type":"drawing_event","timestamp":...,"data":{"event":"pen_down","point":[0.6375,0.2208]}}
{"type":"drawing_event","timestamp":...,"data":{"event":"undo"}}
{"type":"gesture_recognized","timestamp":...,"data":{"hand_id":0,"gesture":"fist","previous":"pen"}}
{"type":"mode_changed","timestamp":...,"data":{"mode":"keyboard","previous":"draw","armed":false}}
{"type":"mode_changed","timestamp":...,"data":{"mode":"draw","previous":"volume","armed":false,"reason":"emergency_stop"}}
{"type":"error","timestamp":...,"data":{"code":"camera_unavailable","message":"Could not open the camera. Is another program using it?","recoverable":true}}
{"type":"pong","timestamp":...,"data":{"id":"p1","server_time":1797812123590}}
```
Error codes on the socket: `camera_unavailable`, `camera_lost`, `camera_busy`, `engine_failed`, `mode_error` (a control failed but tracking goes on), plus the protocol errors above and `client_too_slow`.

### Delivery guarantees

- Events (everything except `hand_landmarks`) arrive in order and are never dropped. `pen_up` always comes before `hand_lost`, and an `undo` or `redo` is delivered exactly once to each connected page.
- `hand_landmarks` is "newest wins": a slow page skips frames but always gets the latest one.
- A page that falls 500 events behind gets `client_too_slow` and is disconnected (close code 1013).
- A new page gets the current `engine_status`, not old events. Re-read `GET /modes` to learn the active mode.
- Close codes: 4401 not signed in or session ended, 1008 policy (bad origin, too many bad messages), 1009 message too big, 1013 busy or too slow (at most 8 connections), 1001 agent shutting down.

## Preview: `POST /api/v1/preview/ticket`, then `GET /api/v1/preview?ticket=<ticket>`

`POST /preview/ticket` (with the Bearer token) answers `{"ticket":"...","expires_in":30}`. The ticket is random, **works once**, lasts 30 seconds, belongs to that session, and dies with it (at most 8 unused tickets per session). Ask for a new one every time the picture is (re)started.

`GET /preview?ticket=...` answers `Content-Type: multipart/x-mixed-replace; boundary=gestureosframe`, one JPEG per part. Use it as `<img crossorigin="anonymous" referrerpolicy="no-referrer" src=...>`.

- It needs the `Origin` header of an allowed page. A browser sends that for a `crossorigin` image; a plain `<img>` on another website does not, so it gets `403 origin_required`. Another origin gets `403 origin_not_allowed`.
- A copied URL is useless: the ticket was used up when the picture opened (`401 unauthorized` the second time), and it expires after 30 seconds if never used. The session token is not accepted here.
- It stays tied to the session that asked for it. When that session is revoked (`DELETE /session`) or dropped, the stream ends at once, even though tracking keeps running. Other sessions' pictures are not touched.
- `409 engine_not_running` unless tracking runs (the ticket is still used up), `429 too_many_previews` above 4 open streams. It ends by itself when tracking stops. Responses carry `Cache-Control: no-store` and `Referrer-Policy: no-referrer`.

Quality, width and frame rate come from `PATCH /settings`.

Tradeoffs behind this choice:

| Option | Good | Bad |
|---|---|---|
| **Motion JPEG over HTTP (used)** | The browser decodes it, no JavaScript, separate from tracking, dropped frames cost nothing | Larger than video (about 0.5 MB/s at 1280 px, fine on localhost); needs a ticket in the URL |
| JPEG inside the WebSocket (the old way) | One connection | 33% bigger (base64), blocks events behind pictures, the page must decode it |
| WebRTC or H.264 | Smallest | Needs signaling and a codec library: far too much for a local app |
| Polling one picture at a time | Simplest | Uneven, slow, many requests |

If the preview is too heavy, lower `preview_width` or `preview_fps`.

## Checklist for the page

1. `GET /health`. If it fails, show "agent not running".
2. Ask for the pairing code, `POST /session` (and store the token for the tab).
3. `POST /engine/start`, open the WebSocket and sign in. Wait for `engine_status` `running`.
4. `POST /preview/ticket`, show `<img crossorigin="anonymous" src=".../preview?ticket=...">` (ask for a new ticket whenever it reloads), draw the strokes on a canvas on top using `hand_landmarks` and `drawing_event`.
5. On leaving, `POST /engine/stop` (or just close the page: tracking stops after 10 seconds). For Disconnect, also `DELETE /session`.

## Developer docs

The OpenAPI description (`/api/v1/openapi.json`) and an interactive page (`/api/v1/docs`) are **off by default**, because they need no sign-in. Start the agent with `python server.py --dev-docs` to turn them on while developing. The banner says so when they are on.
