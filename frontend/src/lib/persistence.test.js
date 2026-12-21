import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createDrawing } from './drawing.js'
import {
  AUTOSAVE_KEY,
  DrawingFileError,
  createAutosaver,
  parseDrawing,
  pngFileName,
  projectFileName,
  readAutosave,
  serializeDrawing,
} from './persistence.js'

const stroke = (extra = {}) => ({
  color: '#ff4d4d',
  erase: false,
  size: 0.0046875,
  points: [[0.1, 0.2], [0.3, 0.4]],
  ...extra,
})
const size = { width: 1280, height: 720 }
const fileWith = (changes) => JSON.stringify({ format: 'gestureos-drawing', version: 1, size, strokes: [stroke()], ...changes })
const rejects = (text, pattern) => assert.throws(() => parseDrawing(text), (e) => e instanceof DrawingFileError && pattern.test(e.message))

test('a drawing survives being saved and opened', () => {
  const strokes = [stroke(), stroke({ erase: true, color: '#000000', size: 0.05, points: [[0.5, 0.5]] })]
  const back = parseDrawing(serializeDrawing(strokes, size))
  assert.deepEqual(back.strokes, strokes)
  assert.deepEqual(back.size, size)
})

test('points are rounded when saved, to keep files small', () => {
  const text = serializeDrawing([stroke({ points: [[0.123456789, 0.987654321]] })], size)
  assert.deepEqual(JSON.parse(text).strokes[0].points, [[0.1235, 0.9877]])
})

test('files that are not drawings get a clear message', () => {
  rejects('{not json', /not valid JSON/)
  rejects('[]', /not a GestureOS drawing/)
  rejects(JSON.stringify({ format: 'other', version: 1, strokes: [] }), /not a GestureOS drawing/)
  rejects(fileWith({ version: 2 }), /version 2/)
  rejects(fileWith({ strokes: 'x' }), /list of strokes/)
})

test('bad strokes are rejected, each for its own reason', () => {
  rejects(fileWith({ strokes: [stroke({ color: 'red' })] }), /color/)
  rejects(fileWith({ strokes: [stroke({ color: '#ff4d4' })] }), /color/)
  rejects(fileWith({ strokes: [stroke({ erase: 'yes' })] }), /erases/)
  rejects(fileWith({ strokes: [stroke({ size: 0 })] }), /size/)
  rejects(fileWith({ strokes: [stroke({ size: 5 })] }), /size/)
  rejects(fileWith({ strokes: [stroke({ points: [] })] }), /no points/)
  rejects(fileWith({ strokes: [stroke({ points: [[0.1]] })] }), /\[x, y\]/)
  rejects(fileWith({ strokes: [stroke({ points: [[0.1, 'a']] })] }), /\[x, y\]/)
  rejects(fileWith({ strokes: [null] }), /Stroke 1/)
})

test('points outside the picture are pulled back inside it', () => {
  const { strokes } = parseDrawing(fileWith({ strokes: [stroke({ points: [[-3, 2], [0.5, 0.5]] })] }))
  assert.deepEqual(strokes[0].points[0], [0, 1])
})

test('huge drawings are refused', () => {
  rejects(fileWith({ strokes: Array.from({ length: 5001 }, () => stroke()) }), /too many strokes/)
  rejects('x'.repeat(13 * 1024 * 1024), /too big/)
  const many = Array.from({ length: 400001 }, () => [0.1, 0.1])
  rejects(fileWith({ strokes: [stroke({ points: many })] }), /too many points/)
})

test('a missing or odd size is tolerated (it only matters for the shape)', () => {
  assert.equal(parseDrawing(fileWith({ size: undefined })).size, null)
  assert.equal(parseDrawing(fileWith({ size: { width: 0, height: 5 } })).size, null)
})

test('file names are safe and sortable', () => {
  const at = new Date(2026, 11, 20, 18, 5, 9)
  assert.equal(projectFileName(at), 'gestureos-drawing-20261220-180509.gestureos.json')
  assert.equal(pngFileName(at), 'gestureos-drawing-20261220-180509.png')
})

// --- autosave ---------------------------------------------------------------------------------
function fakeStorage({ full = false } = {}) {
  const data = new Map()
  return {
    data,
    getItem: (k) => data.get(k) ?? null,
    setItem: (k, v) => {
      if (full) throw new Error('QuotaExceededError')
      data.set(k, v)
    },
    removeItem: (k) => data.delete(k),
  }
}

function fakeTimers() {
  let nextId = 1
  const pending = new Map()
  return {
    setTimeout: (fn) => (pending.set(nextId, fn), nextId++),
    clearTimeout: (id) => pending.delete(id),
    runAll() {
      const fns = [...pending.values()]
      pending.clear()
      fns.forEach((fn) => fn())
    },
    count: () => pending.size,
  }
}

const pen = { color: '#ff4d4d', erase: false, size: 0.005 }
function draw(d, x = 0.1) {
  d.addPoint([x, 0.1], pen)
  d.addPoint([x + 0.1, 0.2], pen)
  d.endStroke()
}

test('autosave waits for the stroke to finish and for a quiet moment, then saves once', () => {
  const d = createDrawing()
  const storage = fakeStorage()
  const timers = fakeTimers()
  createAutosaver({ drawing: d, storage, timers })

  d.addPoint([0.1, 0.1], pen) // pen down: nothing yet
  assert.equal(timers.count(), 0)
  d.addPoint([0.2, 0.2], pen)
  d.endStroke()
  draw(d, 0.5) // a second stroke before the timer fires: still one pending save
  assert.equal(timers.count(), 1)
  assert.equal(storage.data.size, 0)

  timers.runAll()
  assert.equal(parseDrawing(storage.getItem(AUTOSAVE_KEY)).strokes.length, 2)
})

test('autosave notices undo, clear and a swapped picture', () => {
  const d = createDrawing()
  const storage = fakeStorage()
  const timers = fakeTimers()
  createAutosaver({ drawing: d, storage, timers })
  draw(d)
  timers.runAll()
  d.undo()
  timers.runAll()
  assert.equal(storage.data.has(AUTOSAVE_KEY), false, 'an empty picture removes the autosave')
  d.redo()
  d.clear()
  timers.runAll()
  assert.equal(storage.data.has(AUTOSAVE_KEY), false)
  d.load([stroke()])
  timers.runAll()
  assert.equal(parseDrawing(storage.getItem(AUTOSAVE_KEY)).strokes.length, 1)
})

test('flush saves right away (the page is closing) and dispose stops everything', () => {
  const d = createDrawing()
  const storage = fakeStorage()
  const timers = fakeTimers()
  const saver = createAutosaver({ drawing: d, storage, timers })
  draw(d)
  saver.flush()
  assert.equal(storage.data.has(AUTOSAVE_KEY), true)
  assert.equal(timers.count(), 0)
  saver.dispose()
  draw(d, 0.6)
  assert.equal(timers.count(), 0)
})

test('a full browser store is reported, not thrown', () => {
  const d = createDrawing()
  const errors = []
  const timers = fakeTimers()
  createAutosaver({ drawing: d, storage: fakeStorage({ full: true }), onError: (m) => errors.push(m), timers })
  draw(d)
  timers.runAll()
  assert.equal(errors.length, 1)
  assert.match(errors[0], /Save project/)
})

test('a damaged autosave is ignored instead of crashing the page', () => {
  const storage = fakeStorage()
  storage.setItem(AUTOSAVE_KEY, '{"format":"gestureos-drawing","version":1,"strokes":[{"color":"nope"}]}')
  assert.equal(readAutosave(storage), null)
  assert.equal(readAutosave(fakeStorage()), null)
})

test('a restored autosave does not save again until something changes', () => {
  const d = createDrawing()
  d.restore([stroke()])
  const timers = fakeTimers()
  createAutosaver({ drawing: d, storage: fakeStorage(), timers })
  assert.equal(timers.count(), 0)
})
