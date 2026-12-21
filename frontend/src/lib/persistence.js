// Saving drawings on this computer. Nothing is sent anywhere.
//
// Two things use the same file format (documented in docs/DRAWING.md):
//   - the autosave: the picture is kept in this browser's localStorage after every change,
//     and comes back when you open the Studio again
//   - project files: "Save project" downloads a .gestureos.json file, "Open project" reads one
// The format stores the strokes (not pixels), so a saved drawing can be opened, edited and
// undone again at any size. PNG export is separate (see drawing.toPng()).

import { LIMITS } from './drawing.js'

export const FORMAT = 'gestureos-drawing'
export const VERSION = 1
export const AUTOSAVE_KEY = 'gestureos.drawing.v1'
export const MAX_FILE_CHARS = 12 * 1024 * 1024
const AUTOSAVE_DELAY = 400 // ms to wait after the last change before saving

// A problem with a drawing file that is fine to show to the person as it is.
export class DrawingFileError extends Error {}

const round = (value, digits) => Number(value.toFixed(digits))

// The picture as text, ready to store or download.
export function serializeDrawing(strokes, size, now = new Date()) {
  return JSON.stringify({
    format: FORMAT,
    version: VERSION,
    savedAt: now.toISOString(),
    size: { width: size.width, height: size.height },
    strokes: strokes.map((stroke) => ({
      color: stroke.color,
      erase: stroke.erase,
      size: stroke.size,
      points: stroke.points.map(([x, y]) => [round(x, 4), round(y, 4)]),
    })),
  })
}

const isNumber = (value) => typeof value === 'number' && Number.isFinite(value)
const clamp01 = (value) => Math.min(1, Math.max(0, value))

// Reads text from a file or the autosave and checks every part of it before the page
// trusts it. Returns { strokes, size } or throws a DrawingFileError.
export function parseDrawing(text) {
  if (typeof text !== 'string' || text.length > MAX_FILE_CHARS) {
    throw new DrawingFileError('That file is too big to be a GestureOS drawing.')
  }
  let data
  try {
    data = JSON.parse(text)
  } catch {
    throw new DrawingFileError('That file is not a GestureOS drawing (it is not valid JSON).')
  }
  if (!data || data.format !== FORMAT) {
    throw new DrawingFileError('That file is not a GestureOS drawing.')
  }
  if (data.version !== VERSION) {
    throw new DrawingFileError(
      `That drawing uses file version ${String(data.version)}, but this page reads version ${VERSION}.`,
    )
  }
  if (!Array.isArray(data.strokes)) throw new DrawingFileError('The drawing has no list of strokes.')
  if (data.strokes.length > LIMITS.strokes) {
    throw new DrawingFileError(`The drawing has too many strokes (the limit is ${LIMITS.strokes}).`)
  }

  let totalPoints = 0
  const strokes = data.strokes.map((stroke, index) => {
    const where = `Stroke ${index + 1}`
    if (!stroke || typeof stroke !== 'object') throw new DrawingFileError(`${where} is not valid.`)
    if (typeof stroke.color !== 'string' || !/^#[0-9a-f]{6}$/i.test(stroke.color)) {
      throw new DrawingFileError(`${where} has a color that is not like #ff4d4d.`)
    }
    if (typeof stroke.erase !== 'boolean') throw new DrawingFileError(`${where} does not say if it erases.`)
    if (!isNumber(stroke.size) || stroke.size < 0.0005 || stroke.size > 0.2) {
      throw new DrawingFileError(`${where} has a brush size that is out of range.`)
    }
    if (!Array.isArray(stroke.points) || stroke.points.length === 0) {
      throw new DrawingFileError(`${where} has no points.`)
    }
    totalPoints += stroke.points.length
    if (totalPoints > LIMITS.points) {
      throw new DrawingFileError('The drawing has too many points to open safely.')
    }
    const points = stroke.points.map((point) => {
      if (!Array.isArray(point) || point.length !== 2 || !isNumber(point[0]) || !isNumber(point[1])) {
        throw new DrawingFileError(`${where} has a point that is not [x, y].`)
      }
      return [clamp01(point[0]), clamp01(point[1])]
    })
    return { color: stroke.color.toLowerCase(), erase: stroke.erase, size: stroke.size, points }
  })

  const width = data.size?.width
  const height = data.size?.height
  const size = isNumber(width) && isNumber(height) && width > 0 && height > 0 ? { width, height } : null
  return { strokes, size }
}

// Keeps the picture in `storage` (localStorage) after changes, a moment after the last one.
//   drawing: from createDrawing()
//   storage: localStorage, or anything with getItem / setItem / removeItem
//   onError: called with a message when the picture cannot be stored (for example, storage is full)
// Returns { flush, dispose }. flush() saves right now (used when the page is closing).
export function createAutosaver({ drawing, storage, onError = () => {}, timers = globalThis }) {
  let timer = null
  let lastRevision = drawing.getSnapshot().revision

  function save() {
    timer = null
    try {
      const strokes = drawing.getStrokes()
      if (strokes.length === 0) storage.removeItem(AUTOSAVE_KEY)
      else storage.setItem(AUTOSAVE_KEY, serializeDrawing(strokes, drawing.getSize()))
    } catch {
      onError('Autosave failed: the browser has no room left. Use "Save project" to keep this drawing.')
    }
  }

  const unsubscribe = drawing.subscribe(() => {
    const snapshot = drawing.getSnapshot()
    if (snapshot.drawing || snapshot.revision === lastRevision) return // wait until the stroke is finished
    lastRevision = snapshot.revision
    if (timer !== null) timers.clearTimeout(timer)
    timer = timers.setTimeout(save, AUTOSAVE_DELAY)
  })

  return {
    flush() {
      if (timer === null) return
      timers.clearTimeout(timer)
      save()
    },
    dispose() {
      unsubscribe()
      if (timer !== null) timers.clearTimeout(timer)
      timer = null
    },
  }
}

// localStorage, or null when the browser does not allow it (private mode, blocked cookies).
export function safeStorage() {
  try {
    return globalThis.localStorage ?? null
  } catch {
    return null
  }
}

// The autosaved picture, or null. A damaged autosave is ignored (and left alone).
export function readAutosave(storage) {
  try {
    const text = storage.getItem(AUTOSAVE_KEY)
    if (!text) return null
    return parseDrawing(text)
  } catch {
    return null
  }
}

export function clearAutosave(storage) {
  try {
    storage.removeItem(AUTOSAVE_KEY)
  } catch {
    // nothing to do: the browser would not let us touch storage
  }
}

// File names like gestureos-drawing-20261220-183900.gestureos.json
export function projectFileName(now = new Date()) {
  const pad = (n) => String(n).padStart(2, '0')
  const stamp = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}`
  return `gestureos-drawing-${stamp}.gestureos.json`
}

export function pngFileName(now = new Date()) {
  return projectFileName(now).replace('.gestureos.json', '.png')
}

// Hands a file to the browser as a download.
export function downloadBlob(blob, fileName) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
