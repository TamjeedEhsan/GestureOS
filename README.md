# GestureOS

Control your computer with your hands. GestureOS reads your webcam, recognises hand gestures, and uses them to draw in a
browser studio, type on an on-screen keyboard, and (if you allow it) move the mouse, change the volume, zoom the screen
and control media playback.

Everything runs on your own computer. Nothing is uploaded and nothing is hosted online. The camera picture never leaves
the machine.

## What it does

| Mode | Gestures (short version) | Needs computer control |
|---|---|---|
| **Draw** | Index finger draws. Two fingers lift the pen. Hold a fist to undo, an open palm to redo. | no |
| **Keyboard** | Index over a key, pinch to press. Types into GestureOS only. | no |
| **Mouse** | Index moves, pinch clicks, pinch and hold drags, two fingers up and down scroll. | yes |
| **Volume** | Thumb and index apart or together. Pinky locks. Three fingers held mute. | yes (Windows) |
| **Zoom** | Thumb and index apart or together. Pinky locks. Uses Windows Magnifier. | yes (Windows) |
| **Media** | Open hand held: play/pause. Index up: next. Index and middle up: previous. | yes |

**Emergency stop:** in any computer mode, hold a **fist for 2 seconds**. Controls switch off and you are back in Draw.
`Esc` on the page, the **Stop** button, and `Ctrl+C` in the agent's terminal also stop everything.

## Application

### Home

Choose how many hands to use. One hand is ready today.

![Home page](docs/media/landing.png)

### Pairing

Pair the browser with the local agent using a one-time code. Computer control is opt-in.

![Pairing screen](docs/media/pairing.png)

### Modes

Six modes, each with its gestures listed on its card. Computer modes ask for permission first.

![Modes panel](docs/media/modes.png)

### Drawing

Draw in the air with your index finger.

![Drawing demo](docs/media/drawing.gif)

### Keyboard

Point at a key and pinch to press it.

![Keyboard demo](docs/media/keyboard.gif)

### Mouse

Move the cursor with your index finger and pinch to click.

![Mouse demo](docs/media/mouse.gif)

## Quick start (Windows, PowerShell)

You need **Python 3.11** (MediaPipe 0.10.21 supports Python 3.9 to 3.12, not 3.13), **Node.js 20.19 or newer**, and a webcam.

Open two terminals in the project folder.

**Terminal 1: the agent (Python)**

```powershell
cd backend
py -3.11 -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python server.py --allow-system-control
```

Leave out `--allow-system-control` to run the Draw and Keyboard modes only. The agent prints a **pairing code**.

**Terminal 2: the page (React)**

```powershell
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173**, choose one hand, press **Start tracking**, and type the pairing code.
To use the mouse, volume, zoom or media modes, tick **Allow GestureOS to control this computer** before you connect.

The next time, you only need the two commands that start the servers: activate the venv and run `python server.py ...`,
then `npm run dev`. The agent prints a new pairing code every time it starts.

## How it works

```mermaid
flowchart LR
    Cam[Webcam] --> Agent
    subgraph Agent["Python agent (127.0.0.1:8000)"]
        direction TB
        TS[TrackingService<br/>camera thread] --> Eng[Engine<br/>one active mode]
        Eng --> HT[hand_tracking<br/>MediaPipe]
        Eng --> Modes[Modes: draw, keyboard,<br/>mouse, volume, zoom, media]
        Modes --> Sys[SystemControl<br/>pyautogui, pycaw]
        API[FastAPI: REST, WebSocket,<br/>MJPEG preview] --- TS
    end
    Sys --> OS[(Your computer)]
    API <-->|REST + WebSocket<br/>pairing code, token, Origin check| Page
    subgraph Page["React page (localhost:5173)"]
        direction TB
        AC[agentConnection<br/>state machine] --> UI[Studio: camera view,<br/>drawing canvas, mode panel]
    end
```

**The agent owns the camera, the tracking, the gestures and every action on the computer.** It decides what your hand
means and sends the page small messages: where the fingertip is, when the pen goes down, which mode is active.

**The page owns the interface.** It draws the strokes, keeps undo and redo, saves PNG and project files, and shows the
modes and settings. It contains no gesture logic. The page cannot run commands: it can only pick one mode from a fixed
list and change numbers inside fixed limits.

## Project structure

```
GestureOS/
├── backend/                     Python agent
│   ├── server.py                FastAPI app: REST, WebSocket, preview stream, pairing. No gesture rules.
│   ├── tracking_service.py      Camera thread, start/stop, modes, settings, events
│   ├── engine.py                One active mode at a time, safety (settle delay, emergency fist)
│   ├── hand_tracking.py         MediaPipe hands -> Hand objects
│   ├── gestures.py              Draw-mode gesture rules (pen, undo, redo)
│   ├── mouse_control.py  volume_control.py  zoom_control.py  media_control.py  virtual_keyboard.py
│   ├── mode_settings.py         The single table of per-mode settings and their limits
│   ├── system_control.py        The only file that touches the mouse, volume and keys (allowlist)
│   ├── security.py              Pairing code, sessions, one-use preview tickets
│   ├── protocol.py  event_hub.py   Message formats and fan-out to listeners
│   ├── camera.py                The webcam, nothing else
│   ├── check_system_control.py  Interactive checker for the real computer actions (run on Windows)
│   ├── benchmark.py             Times each step of the tracking loop on your machine
│   ├── main.py  desktop_overlay.py  color_picker.py  instructions.py   The original desktop window app
│   └── tests/                   pytest suite
├── frontend/                    React 19 + Vite + React Router
│   └── src/
│       ├── lib/                 agentConnection (agent client), drawing, persistence, modeView, tests
│       ├── hooks/useAgent.js    Connects React to agentConnection
│       ├── components/studio/   Camera screen, mode panel, keyboard overlay, toolbar, colors
│       ├── components/landing/  Landing page sections
│       └── pages/               Landing and Studio
└── docs/
    └── API.md                   The agent's REST and WebSocket contract
```

## Development

**Backend tests** (from `backend/`, venv active):

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

The tests use a fake webcam, a fake MediaPipe and a fake computer, so they run anywhere and never touch your real
mouse or volume.

**Frontend** (from `frontend/`):

```powershell
npm test         # unit tests (Node's built-in test runner)
npm run lint
npm run build
```

`npm run dev` and `npm run preview` both use port 5173 and stop with an error if it is taken, because the agent refuses
pages from any other address.

**Check the real computer actions** (Windows, from `backend/`): `python check_system_control.py` tries the mouse, scroll,
volume, mute, zoom and media keys in small steps. It asks before each one and puts everything back.

**Measure performance on your machine** (stop the agent first, only one program can use the webcam): `python benchmark.py`
prints the average and the slowest 1% of frames for the camera read, hand tracking and the preview picture.

**Agent options:** `python server.py --help`. `--port`, `--allow-system-control`, and `--dev-docs` (serves the
OpenAPI page at `/api/v1/docs`, for development only). The page expects port 8000.

## Dependencies

| Part | Package | Used for |
|---|---|---|
| Python | `mediapipe==0.10.21`, `numpy<2` | Hand tracking (also installs OpenCV) |
| | `fastapi`, `uvicorn[standard]` | The local server and WebSocket |
| | `pyautogui` | Mouse, scroll and media keys |
| | `pycaw` (Windows only) | Volume and mute |
| | `pytest`, `httpx`, `websockets` (dev) | Tests |
| Frontend | `react`, `react-dom`, `react-router` | The interface |
| | `vite`, `eslint` (dev) | Build, dev server, lint |

Developed and tested with Python 3.11, FastAPI 0.168, Starlette 1.11, uvicorn 0.58, pydantic 2.14, pyautogui 0.9.54.

## More documentation

* [docs/API.md](docs/API.md): REST endpoints, WebSocket messages, errors, security rules
