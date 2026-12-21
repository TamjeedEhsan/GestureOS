# GestureOS modes

Six modes. Exactly one is active at a time: starting a mode first stops the one before it, which
lets go of everything it held (a mouse button, the zoom). The modes that act on the real computer
(mouse, volume, zoom, media) only work when all of this is true:

1. the agent was started with `--allow-system-control`,
2. the page was paired with "Allow GestureOS to control this computer" ticked,
3. the mode works on this computer (the page shows why not, for example "only works on Windows").

Every hand shape is a **fresh gesture**: after a mode starts, the hand is ignored for 1.5 seconds,
and a shape that was already being held does nothing until the hand has shown a different shape.

## Safety, in every computer mode

| What | How |
|---|---|
| Emergency stop | Make a **fist and hold it for 2 seconds**. Controls switch off, the screen zoom resets, a held mouse button is released, and GestureOS returns to Draw. Also: the Stop button, `Esc` on the page, and Ctrl+C in the agent's terminal. |
| Only one mode | Starting one mode ends the other. Two computer modes can never run together. |
| No commands | The page can only pick a mode from a fixed list and change numbers inside fixed limits. The agent presses only four keys (play/pause, next, previous, mute) and never runs a command or types text into other programs. |
| Failures | If the computer refuses an action (a missing package, say), tracking keeps running and the page shows **Problem: ...** over the camera. The agent logs the problem once, not on every frame. |
| Resources | Leaving a mode, losing the hand, the emergency stop, stopping the camera and closing the agent all release a held mouse button and reset the zoom. |

## Gestures

| Mode | Gesture | Does |
|---|---|---|
| **Draw** | Index finger up | Draws |
| | Fist held 0.7 s | Undo |
| | Open palm held 0.7 s | Redo |
| **Keyboard** | Index finger over a key | Chooses the key |
| | Pinch | Presses it |
| | Fist held 1.5 s | Leaves keyboard mode (back to Draw) |
| **Mouse** | Index finger | Moves the cursor |
| | Pinch and let go | Click |
| | Pinch and keep it closed (0.5 s) | Drag. The button goes down, follows the finger, and comes up when you open the pinch |
| | Index and middle finger up, move the hand up or down | Scroll (the cursor stays still) |
| **Volume** | Thumb and index apart or together | Volume up or down (at most 35 points per second) |
| | Pinky up | Locks the volume |
| | Index, middle and ring finger up, held 0.8 s | Mute or unmute |
| **Zoom** | Thumb and index apart or together | Zoom in or out |
| | Pinky up | Locks the zoom |
| **Media** | Open hand held 0.7 s | Play or pause |
| | Index finger up held | Next track |
| | Index and middle finger up held | Previous track |

Volume and zoom do not jump to where your hand is. Move your hand until it reaches the current
volume (or zoom), and it takes hold from there.

### Mouse details

* pyautogui's "mouse in a corner aborts" rule is switched off, because a real mouse resting in a corner would make every hand move fail. The cursor itself never goes closer than 5 pixels to an edge.
* A pinch that is already closed when the mode starts does nothing until you open it.
* Two clicks closer together than the **time between clicks** setting (0.4 s) count as one.
* A dragged item is dropped when the hand disappears, the mode ends, or you make the emergency fist.

### Keyboard

The keyboard types into **GestureOS only** (its own text box), never into other programs. The fist exit
means you can always leave the mode with your hand alone.

## Settings

Shown in the Studio next to each mode, and changed with `PATCH /api/v1/modes/{mode}/settings`.

| Mode | Setting | Range | Default |
|---|---|---|---|
| Mouse | Sensitivity | 0.5 to 2 | 1 |
| | Smoothing | 2 to 12 | 5 |
| | Scroll speed | 1 to 10 | 5 |
| | Time between clicks | 0.2 to 1.5 s | 0.4 s |
| | Hold to drag | 0.3 to 1 s | 0.5 s |
| Volume | Speed | 10 to 100 points/s | 35 |
| Zoom | Strongest zoom | 2 to 5 | 5 |
| Media | Hold time | 0.4 to 1.5 s | 0.7 s |

Settings last until the agent is restarted.

## What was tested

* Every mode by itself, with a fake hand and a fake computer (`pytest`, see `tests/test_controls.py`).
* Every mode through the agent's API and WebSocket.
* On your own Windows computer: run `python check_system_control.py`. It tries each real action in
  small, harmless steps, asks you to confirm each one, and puts everything back.
