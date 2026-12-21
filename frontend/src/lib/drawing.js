// The drawing: every stroke you have made, plus undo, redo, clear, reset, save and open.
// Points are stored as numbers between 0 and 1 (a share of the picture's width and
// height), so the drawing stays in the right place whatever size the canvas is.
//
// The history is a list of actions. An action is either one finished stroke, or a
// "replace" that swaps the whole picture for a list of strokes (that is what Clear and
// Open file do). Undo takes the last action off, redo puts it back, and the picture is
// always what you get by playing the actions in order. That is why Clear can be undone.
//
// Things that happen many times a second (adding points) paint straight onto the canvas
// and never notify anyone. Listeners hear about changes that matter to the buttons
// (a stroke started or ended, undo, redo, clear, ...), which is a few times a second at most.

const DEFAULT_WIDTH = 1280
const DEFAULT_HEIGHT = 720

// Brush sizes are shares of the picture width. These are the same pixel sizes as the
// desktop app on a 1280 px wide picture.
export const BASE_WIDTH = 1280
export const BRUSH = {
  pen: { min: 2, max: 32, default: 6 },
  eraser: { min: 20, max: 160, default: 60 },
}

// How much a drawing may hold (stops a huge file from freezing the page).
export const LIMITS = { strokes: 5000, points: 400000 }

export function createDrawing() {
  let canvas = null
  let ctx = null
  let width = DEFAULT_WIDTH
  let height = DEFAULT_HEIGHT

  let actions = [] // the history, oldest first
  let redoStack = [] // actions taken back by undo
  let current = null // the stroke being drawn right now (not in `actions` yet)

  let visible = [] // the strokes you see, after playing the actions
  let revision = 0 // goes up whenever the finished picture or its history changes
  let snapshot = makeSnapshot()
  const listeners = new Set()

  // --- what the buttons and the empty state need to know -------------------------------------
  function makeSnapshot() {
    const strokeCount = visible.length + (current ? 1 : 0)
    return {
      strokes: strokeCount,
      empty: strokeCount === 0,
      canUndo: actions.length > 0 || current !== null,
      canRedo: redoStack.length > 0 && current === null,
      drawing: current !== null,
      revision,
    }
  }

  function changed() {
    const next = makeSnapshot()
    const same = Object.keys(next).every((key) => next[key] === snapshot[key])
    if (same) return
    snapshot = next // a new object only when something changed, as useSyncExternalStore needs
    listeners.forEach((listener) => listener())
  }

  // Plays the actions again: the strokes you see after the last Clear or Open.
  function replay() {
    visible = []
    for (const action of actions) {
      if (action.type === 'stroke') visible.push(action.stroke)
      else visible = action.strokes.slice()
    }
  }

  // --- painting ------------------------------------------------------------------------------
  // Paints part of one stroke: from point number `from` (joined to the one before it)
  // to its last point.
  function paint(stroke, from) {
    if (!ctx) return
    const { points } = stroke
    const start = Math.max(from - 1, 0)

    ctx.save()
    // The eraser removes what is already drawn instead of painting over it.
    ctx.globalCompositeOperation = stroke.erase ? 'destination-out' : 'source-over'
    ctx.strokeStyle = stroke.color
    ctx.lineWidth = stroke.size * width
    ctx.lineCap = 'round'
    ctx.lineJoin = 'round'
    ctx.beginPath()
    ctx.moveTo(points[start][0] * width, points[start][1] * height)
    if (points.length === 1) {
      ctx.lineTo(points[0][0] * width + 0.01, points[0][1] * height) // a single dot
    }
    for (let i = start + 1; i < points.length; i++) {
      ctx.lineTo(points[i][0] * width, points[i][1] * height)
    }
    ctx.stroke()
    ctx.restore()
  }

  // Clears the canvas and paints every stroke again.
  function render() {
    if (!ctx) return
    ctx.clearRect(0, 0, width, height)
    for (const stroke of visible) paint(stroke, 0)
    if (current) paint(current, 0)
  }

  // --- history -------------------------------------------------------------------------------
  function endStroke() {
    if (!current) return
    actions.push({ type: 'stroke', stroke: current })
    visible.push(current)
    redoStack = [] // drawing something new ends the redo history
    current = null
    revision++
    changed()
  }

  function commit(action) {
    endStroke()
    actions.push(action)
    redoStack = []
    replay()
    render()
    revision++
    changed()
  }

  return {
    // Connects the drawing to a canvas element (or disconnects it with null).
    attach(element) {
      canvas = element
      ctx = element ? element.getContext('2d') : null
      if (canvas) {
        canvas.width = width
        canvas.height = height
        render()
      }
    },

    // Called with the size of each camera frame; only does something when it changes.
    resize(newWidth, newHeight) {
      if (newWidth === width && newHeight === height) return
      width = newWidth
      height = newHeight
      if (canvas) {
        canvas.width = width // changing the size clears the canvas
        canvas.height = height
        render()
      }
    },

    // Adds a point to the stroke in progress, starting a new stroke if there is none.
    // tool is { color, erase, size } where size is a share of the picture width.
    // The tool is only read when a stroke starts, so changing color mid-stroke waits for the next one.
    addPoint(point, tool) {
      if (!current) {
        current = {
          color: tool.color ?? '#000000',
          erase: Boolean(tool.erase),
          size: tool.size,
          points: [point],
        }
        paint(current, 0)
        changed()
      } else {
        current.points.push(point)
        paint(current, current.points.length - 1)
      }
    },

    endStroke,

    undo() {
      endStroke()
      if (actions.length === 0) return false
      redoStack.push(actions.pop())
      replay()
      render()
      revision++
      changed()
      return true
    },

    redo() {
      endStroke()
      if (redoStack.length === 0) return false
      actions.push(redoStack.pop())
      replay()
      render()
      revision++
      changed()
      return true
    },

    // Wipes the picture. This is a step in the history, so undo brings it back.
    // Returns false when there was nothing to clear.
    clear() {
      endStroke()
      if (visible.length === 0) return false
      commit({ type: 'replace', strokes: [] })
      return true
    },

    // A blank page: the picture AND the history are gone, and undo cannot bring them back.
    reset() {
      current = null
      actions = []
      redoStack = []
      replay()
      render()
      revision++
      changed()
    },

    // Swaps the picture for strokes from a file or from the autosave (see lib/persistence.js).
    // The change can be undone. Returns false when there was nothing to load.
    load(strokes) {
      endStroke()
      if (strokes.length === 0) return false
      commit({ type: 'replace', strokes: strokes.slice() })
      return true
    },

    // Starts from a saved picture (the autosave) without a "replace" step: each stroke is its own
    // step in the history, so undo takes them back one at a time. Used once, on an empty drawing.
    restore(strokes) {
      current = null
      actions = strokes.map((stroke) => ({ type: 'stroke', stroke }))
      redoStack = []
      replay()
      render()
      revision++
      changed()
    },

    // The strokes you see now, as plain data (finished strokes plus the one in progress).
    getStrokes() {
      return current ? [...visible, current] : visible.slice()
    },

    // The shape of the picture the strokes were drawn on, for saving.
    getSize() {
      return { width, height }
    },

    // For useSyncExternalStore: a small object that only changes when something that matters does.
    subscribe(listener) {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    getSnapshot() {
      return snapshot
    },

    // Gives the picture as a transparent PNG. Resolves to null when there is nothing to save.
    toPng() {
      endStroke()
      if (!canvas || visible.length === 0) return Promise.resolve(null)
      return new Promise((resolve) => canvas.toBlob((blob) => resolve(blob), 'image/png'))
    },
  }
}
