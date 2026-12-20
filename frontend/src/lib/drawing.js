// The drawing: every stroke you have made, plus undo, redo, clear and save.
// Points are stored as numbers between 0 and 1 (a share of the picture's width and
// height), so the drawing stays in the right place whatever size the canvas is.

const DEFAULT_WIDTH = 1280
const DEFAULT_HEIGHT = 720

// Thickness as a share of the picture width (6 px and 60 px on a 1280 px wide picture,
// the same as the desktop app).
const PEN_SIZE = 6 / 1280
const ERASER_SIZE = 60 / 1280

export function createDrawing() {
  let canvas = null
  let ctx = null
  let width = DEFAULT_WIDTH
  let height = DEFAULT_HEIGHT

  const strokes = [] // finished strokes
  let redoStack = [] // strokes taken back by undo
  let current = null // the stroke being drawn right now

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
    for (const stroke of strokes) paint(stroke, 0)
    if (current) paint(current, 0)
  }

  function endStroke() {
    if (!current) return
    strokes.push(current)
    redoStack = [] // drawing something new ends the redo history
    current = null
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
    // tool is { color, erase }.
    addPoint(point, tool) {
      if (!current) {
        current = {
          color: tool.color ?? '#000000',
          erase: tool.erase,
          size: tool.erase ? ERASER_SIZE : PEN_SIZE,
          points: [point],
        }
        paint(current, 0)
      } else {
        current.points.push(point)
        paint(current, current.points.length - 1)
      }
    },

    endStroke,

    undo() {
      endStroke()
      if (strokes.length === 0) return false
      redoStack.push(strokes.pop())
      render()
      return true
    },

    redo() {
      endStroke()
      if (redoStack.length === 0) return false
      strokes.push(redoStack.pop())
      render()
      return true
    },

    clear() {
      strokes.length = 0
      redoStack = []
      current = null
      render()
    },

    // Downloads the drawing as a PNG with a transparent background.
    // Returns false when there is nothing to save.
    save() {
      endStroke()
      if (!canvas || strokes.length === 0) return false
      canvas.toBlob((blob) => {
        const link = document.createElement('a')
        link.href = URL.createObjectURL(blob)
        link.download = `gestureos-drawing-${Date.now()}.png`
        link.click()
        URL.revokeObjectURL(link.href)
      }, 'image/png')
      return true
    },
  }
}