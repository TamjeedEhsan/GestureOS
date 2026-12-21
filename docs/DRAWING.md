# GestureOS drawing workspace

How the Studio turns hand gestures into drawing, what every control does, and how drawings are saved.
The agent protocol itself is in [API.md](API.md).

## One gesture engine

The Python agent recognises gestures (`backend/gestures.py`). The page never looks at finger positions to decide
what to do. It only reacts to what the agent reports, so there is no second, possibly different, engine in JavaScript.

React draws the strokes, keeps the history and shows the cursor. The mapping lives in one file,
`frontend/src/lib/gestureBindings.js`.

## Gestures to drawing

| What you do | What the agent sends | What the page does |
|---|---|---|
| Raise only your index finger | `drawing_event pen_down` (with the fingertip `point`) | Starts a stroke at that point |
| Move it | `hand_landmarks` every frame (about 30 a second) | While the pen is down, adds the index fingertip (landmark 8) to the stroke |
| Raise index and middle finger (or lower the index) | `drawing_event pen_up` | Adds the last point and ends the stroke. One stroke is one undo step |
| Make a fist and hold it (0.7 s) | `drawing_event undo`, once per hold | Undo |
| Show an open hand and hold it (0.7 s) | `drawing_event redo`, once per hold | Redo |
| Hand leaves the picture, tracking stops, or the connection drops | `hand_lost`, `engine_status`, or the socket closes | Ends the stroke, so the pen never stays "stuck down" |

Colors, brush size and the eraser are chosen with the mouse or keyboard. They are not gestures. Clear, Reset, Save and
Open are buttons and keys only, because they are too destructive for a gesture that could fire by accident.

The cursor on your fingertip appears only while the hand is in a drawing pose (`pen` or `lift`):

* a solid dot in the pen color: the pen is down
* an empty ring: the pen is up, here is where the line would start
* for the eraser, a dashed circle at the real size of the area it wipes

A badge in the corner of the picture says what the hand is doing: Drawing / Erasing, Pen up, Fist: hold to undo,
Open hand: hold to redo, Ready. These come from the `pose` the agent puts in every `hand_landmarks` message.

## Controls

| Action | Button | Key |
|---|---|---|
| Undo | Undo | `U`, `Ctrl+Z` (or a held fist) |
| Redo | Redo | `R`, `Ctrl+Y`, `Ctrl+Shift+Z` (or a held open hand) |
| Clear the canvas | Clear | `C` |
| Save a transparent PNG | Save PNG | `S` |
| Save a project file | Save project | |
| Open a project file | Open project | |
| Start a new blank drawing | Reset (click twice) | |
| Eraser on / off | the Eraser swatch | `E` |
| Brush size | the slider | `[` smaller, `]` bigger |

Shortcuts are ignored while you type in a box (the pairing code contains U, R, C and S), and while a key is held down
(except the size keys).

### Clear, Reset and Undo

* **Clear** wipes the picture. It is a step in the history, so **Undo brings it back**.
* **Reset** starts a blank page: the picture, the undo and redo history and the autosave are all gone. It cannot be undone,
  so the button asks for a second click.
* **Open project** replaces the picture and can be undone.

The pen and the eraser have separate sizes. The eraser really removes ink (it is drawn with `destination-out`), and it is
a stroke like any other, so it can be undone.

## Saving

Everything stays on your computer. Nothing is uploaded.

| What | Where | Used for |
|---|---|---|
| Autosave | This browser's `localStorage`, key `gestureos.drawing.v1` | Your last drawing comes back when you open the Studio again. Saved a moment after every change, and when the page closes. Reset deletes it |
| Project file | A download named `gestureos-drawing-YYYYMMDD-HHMMSS.gestureos.json` | Keeping a drawing, moving it, opening it again later. Strokes, not pixels |
| PNG | A download named `gestureos-drawing-YYYYMMDD-HHMMSS.png` | Sharing. Transparent background, the size of the camera picture (1280 x 720 by default). Does not include the camera picture |

The autosave belongs to one browser profile and one address. `localhost` and `127.0.0.1` are different sites, so a
drawing saved on one does not show up on the other.

### Project file format, version 1

```json
{
  "format": "gestureos-drawing",
  "version": 1,
  "savedAt": "2026-12-20T18:52:58.000Z",
  "size": { "width": 1280, "height": 720 },
  "strokes": [
    {
      "color": "#ff4d4d",
      "erase": false,
      "size": 0.0046875,
      "points": [[0.4102, 0.3187], [0.4133, 0.3201]]
    }
  ]
}
```

* `strokes` are in drawing order. The eraser is a stroke with `"erase": true` (its `color` is ignored).
* `points` are `[x, y]` as shares of the picture, from 0 to 1, rounded to 4 decimals. The drawing stays in the right
  place at any size.
* `size` is the brush width as a share of the picture width (0.0046875 is 6 px on a 1280 px wide picture).
* The top-level `size` is the shape of the picture the drawing was made on. If you open a drawing made on a different camera
  shape (say 4:3), it is stretched to the current picture.
* The undo history is not saved, only the picture. After opening a file, one Undo goes back to what was there before.

A file is checked before it is used. These are refused with a message that says why: not JSON, wrong `format`, another
`version`, a color that is not `#rrggbb`, a size out of range, a point that is not `[x, y]`, more than 5000 strokes or
400000 points, or a file over 12 MB. Points outside 0 to 1 are pulled back inside. A new version of the format would raise
`version`; this page refuses versions it does not know instead of guessing.

## Smooth drawing

* A new point goes straight onto the canvas as one line segment. It does not go through React state.
* `hand_landmarks` handlers (`agentConnection.on`) and the hand painter work outside React. The painter paints at most once
  per screen refresh.
* The drawing tells React only when something the buttons care about changes (a stroke starts or ends, undo, redo, clear,
  ...), about a few times a second at most. Ten thousand points make two notifications.
* Undo, redo and clear repaint from the stroke list. The history is plain data, so this takes a moment even for long drawings.
* Measured in a browser while drawing at 30 messages a second: 0 page updates in 4 seconds and no long main-thread tasks.

## Tested, and not tested

Automated (run `npm test` in `frontend/`, and `python -m pytest -q` in `backend/`): history, the clear / reset / open rules, the
file format and every refusal, autosave timing and a full browser store, the gesture mapping, shortcuts including typing
safety.

Browser run against the real agent (`server.py`) with a **fake camera and a fake MediaPipe**: drawing, cursor, size, eraser,
undo / redo / clear / reset, gestures, PNG and project downloads, opening good and bad files, autosave across a reload, hands
switch, the layout from 390 px to 1500 px.

**Not tested: a real webcam and real MediaPipe on your computer.** Please run through this once:

1. Start the agent (`python server.py` in `backend/`), open `http://localhost:5173`, choose one hand, pair, Start tracking.
2. Raise only your index finger and draw a line. Check the line comes out **under your fingertip**, not offset or mirrored.
3. Two fingers up: the line stops and a ring follows the finger. Index only again: a new line starts.
4. Fist for about a second: one undo. Open hand for about a second: one redo.
5. Change color and brush size while drawing. Use the eraser.
6. Clear, then Undo. Save PNG and Save project. Reset, then Open project.
7. Close the tab and open it again: the drawing should come back.
8. Stop tracking: the camera light goes off.

## Known limits

* One hand only. The two-hand option is shown but disabled until the agent reports `max_hands` of 2 or more.
* Only Draw mode exists. The other modes are listed as "Soon".
* The gesture hold time (0.7 s) and the cooldown are fixed in `backend/gestures.py`.
* A drawing made on one camera shape is stretched on another.
* Very long drawings (thousands of strokes) repaint more slowly on undo.
