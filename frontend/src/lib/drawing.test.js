import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createDrawing } from './drawing.js'

const pen = { color: '#ff4d4d', erase: false, size: 0.005 }
const eraser = { color: null, erase: true, size: 0.05 }

// Draws one stroke of three points
function stroke(drawing, tool = pen, x = 0.1) {
  drawing.addPoint([x, 0.1], tool)
  drawing.addPoint([x + 0.1, 0.2], tool)
  drawing.addPoint([x + 0.2, 0.3], tool)
  drawing.endStroke()
}

test('a new drawing is empty and has nothing to undo', () => {
  const d = createDrawing()
  assert.deepEqual(
    { ...d.getSnapshot(), revision: 0 },
    { strokes: 0, empty: true, canUndo: false, canRedo: false, drawing: false, revision: 0 },
  )
  assert.equal(d.undo(), false)
  assert.equal(d.redo(), false)
  assert.equal(d.clear(), false)
})

test('a stroke is one history step, and undo / redo move through them', () => {
  const d = createDrawing()
  stroke(d, pen, 0.1)
  stroke(d, pen, 0.4)
  assert.equal(d.getSnapshot().strokes, 2)
  assert.equal(d.undo(), true)
  assert.equal(d.getSnapshot().strokes, 1)
  assert.equal(d.getSnapshot().canRedo, true)
  assert.equal(d.redo(), true)
  assert.equal(d.getSnapshot().strokes, 2)
  assert.equal(d.getSnapshot().canRedo, false)
})

test('drawing after an undo ends the redo history', () => {
  const d = createDrawing()
  stroke(d)
  d.undo()
  stroke(d, pen, 0.5)
  assert.equal(d.getSnapshot().canRedo, false)
  assert.equal(d.redo(), false)
})

test('clear can be undone and redone', () => {
  const d = createDrawing()
  stroke(d, pen, 0.1)
  stroke(d, pen, 0.4)
  assert.equal(d.clear(), true)
  assert.equal(d.getSnapshot().empty, true)
  assert.equal(d.undo(), true)
  assert.equal(d.getSnapshot().strokes, 2)
  assert.equal(d.redo(), true)
  assert.equal(d.getSnapshot().empty, true)
})

test('reset wipes the picture and the history for good', () => {
  const d = createDrawing()
  stroke(d)
  stroke(d, pen, 0.4)
  d.undo()
  d.reset()
  const snap = d.getSnapshot()
  assert.equal(snap.empty, true)
  assert.equal(snap.canUndo, false)
  assert.equal(snap.canRedo, false)
  assert.equal(d.undo(), false)
})

test('undo while a stroke is in progress finishes it first, then takes it back', () => {
  const d = createDrawing()
  stroke(d)
  d.addPoint([0.5, 0.5], pen) // pen is down, not finished
  assert.equal(d.getSnapshot().drawing, true)
  d.undo()
  assert.equal(d.getSnapshot().strokes, 1)
  assert.equal(d.getSnapshot().drawing, false)
})

test('the eraser is a stroke too, so it can be undone', () => {
  const d = createDrawing()
  stroke(d)
  stroke(d, eraser, 0.1)
  assert.equal(d.getStrokes()[1].erase, true)
  d.undo()
  assert.equal(d.getStrokes().length, 1)
})

test('brush size and color are fixed when the stroke starts', () => {
  const d = createDrawing()
  d.addPoint([0.1, 0.1], { color: '#111111', erase: false, size: 0.01 })
  d.addPoint([0.2, 0.2], { color: '#222222', erase: false, size: 0.04 })
  d.endStroke()
  const [first] = d.getStrokes()
  assert.equal(first.color, '#111111')
  assert.equal(first.size, 0.01)
  assert.equal(first.points.length, 2)
})

test('load replaces the picture as one undoable step', () => {
  const d = createDrawing()
  stroke(d)
  const saved = [{ color: '#00ff00', erase: false, size: 0.01, points: [[0.2, 0.2], [0.3, 0.3]] }]
  assert.equal(d.load(saved), true)
  assert.deepEqual(d.getStrokes(), saved)
  d.undo()
  assert.equal(d.getStrokes().length, 1)
  assert.equal(d.load([]), false)
})

test('restore starts from a saved picture, one undo step per stroke', () => {
  const d = createDrawing()
  const saved = [
    { color: '#00ff00', erase: false, size: 0.01, points: [[0.2, 0.2]] },
    { color: '#0000ff', erase: false, size: 0.01, points: [[0.4, 0.4]] },
  ]
  d.restore(saved)
  assert.equal(d.getSnapshot().strokes, 2)
  d.undo()
  assert.equal(d.getSnapshot().strokes, 1)
})

test('listeners hear about a stroke starting and ending, not about every point', () => {
  const d = createDrawing()
  let calls = 0
  d.subscribe(() => calls++)
  for (let i = 0; i < 10000; i++) d.addPoint([(i % 100) / 100, 0.5], pen)
  d.endStroke()
  assert.ok(calls <= 2, `expected at most 2 notifications, got ${calls}`)
  assert.equal(d.getStrokes()[0].points.length, 10000)
})

test('the snapshot object only changes when something changed', () => {
  const d = createDrawing()
  const before = d.getSnapshot()
  d.addPoint([0.1, 0.1], pen) // stroke starts: changes
  const started = d.getSnapshot()
  assert.notEqual(before, started)
  d.addPoint([0.2, 0.2], pen) // more points: same object
  assert.equal(d.getSnapshot(), started)
})

test('revision goes up with every finished change, so autosave notices a swapped picture', () => {
  const d = createDrawing()
  stroke(d)
  const a = d.getSnapshot().revision
  d.load([{ color: '#00ff00', erase: false, size: 0.01, points: [[0.2, 0.2]] }])
  assert.ok(d.getSnapshot().revision > a)
})

test('toPng gives null when there is nothing to save', async () => {
  const d = createDrawing()
  assert.equal(await d.toPng(), null)
})
