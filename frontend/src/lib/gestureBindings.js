// How what the agent reports turns into drawing. This file is the whole mapping; the table
// is in docs/DRAWING.md.
//
//   drawing_event pen_down   -> start a stroke at the given point
//   hand_landmarks           -> while the pen is down, add the index fingertip (point 8) to the stroke
//   drawing_event pen_up     -> add the last point and finish the stroke
//   drawing_event undo/redo  -> run the command (the agent sends these after a fist or open hand was held)
//   hand_lost / reset        -> finish the stroke, so a lost hand never leaves the pen stuck down
//
// The page never works out gestures itself. It does not read the finger list at all: if the
// agent does not say "pen_down", nothing is drawn. So there is one gesture engine, in Python.

const INDEX_TIP = 8

export function createDrawingController({ drawing, getTool, onCommand }) {
  let penDown = false

  function liftPen() {
    penDown = false
    drawing.endStroke()
  }

  return {
    // data of a hand_landmarks message
    landmarks(data) {
      drawing.resize(data.frame.width, data.frame.height)
      if (!penDown) return
      const tip = data.hands[0]?.landmarks?.[INDEX_TIP]
      if (tip) drawing.addPoint(tip, getTool())
    },

    // data of a drawing_event message
    event({ event, point }) {
      if (event === 'pen_down') {
        penDown = true
        if (point) drawing.addPoint(point, getTool())
      } else if (event === 'pen_up') {
        if (penDown && point) drawing.addPoint(point, getTool())
        liftPen()
      } else if (event === 'undo' || event === 'redo') {
        onCommand(event, 'gesture')
      }
    },

    // The hand disappeared, tracking stopped or the connection dropped.
    reset: liftPen,

    isPenDown() {
      return penDown
    },
  }
}
