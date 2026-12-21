import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createDrawingController } from './gestureBindings.js'

function setup(tool = { color: '#ff4d4d', erase: false, size: 0.005 }) {
  const calls = []
  const drawing = {
    resize: (w, h) => calls.push(['resize', w, h]),
    addPoint: (point, t) => calls.push(['addPoint', point, t]),
    endStroke: () => calls.push(['endStroke']),
  }
  const commands = []
  const controller = createDrawingController({
    drawing,
    getTool: () => tool,
    onCommand: (name, source) => commands.push([name, source]),
  })
  return { controller, calls, commands }
}

// 21 landmarks, with the index fingertip (number 8) somewhere recognisable
function frame(tip, extra = {}) {
  const landmarks = Array.from({ length: 21 }, () => [0.5, 0.5])
  landmarks[8] = tip
  return { hands: [{ hand_id: 0, landmarks, ...extra }], frame: { width: 1280, height: 720 }, mode: 'draw', state: {} }
}

const added = (calls) => calls.filter(([name]) => name === 'addPoint')

test('nothing is drawn until the agent says pen_down', () => {
  const { controller, calls } = setup()
  controller.landmarks(frame([0.3, 0.3]))
  controller.landmarks(frame([0.4, 0.4]))
  assert.equal(added(calls).length, 0)
})

test('pen_down starts a stroke, landmarks extend it with the index fingertip, pen_up ends it', () => {
  const { controller, calls } = setup()
  controller.event({ event: 'pen_down', point: [0.3, 0.3] })
  controller.landmarks(frame([0.35, 0.31]))
  controller.landmarks(frame([0.4, 0.32]))
  controller.event({ event: 'pen_up', point: [0.45, 0.33] })
  controller.landmarks(frame([0.9, 0.9])) // pen is up again: ignored
  assert.deepEqual(added(calls).map(([, point]) => point), [[0.3, 0.3], [0.35, 0.31], [0.4, 0.32], [0.45, 0.33]])
  assert.equal(calls.filter(([name]) => name === 'endStroke').length, 1)
  assert.equal(controller.isPenDown(), false)
})

test('the page does not read the finger list: fingers that look like drawing do nothing alone', () => {
  const { controller, calls } = setup()
  controller.landmarks(frame([0.3, 0.3], { fingers: [0, 1, 0, 0, 0] }))
  assert.equal(added(calls).length, 0)
})

test('points use the tool that is active when the point arrives', () => {
  let tool = { color: '#111111', erase: false, size: 0.01 }
  const calls = []
  const controller = createDrawingController({
    drawing: { resize() {}, addPoint: (p, t) => calls.push(t), endStroke() {} },
    getTool: () => tool,
    onCommand() {},
  })
  controller.event({ event: 'pen_down', point: [0.1, 0.1] })
  tool = { color: null, erase: true, size: 0.05 }
  controller.landmarks(frame([0.2, 0.2]))
  assert.equal(calls[0].color, '#111111')
  assert.equal(calls[1].erase, true)
})

test('undo and redo events become commands marked as coming from a gesture', () => {
  const { controller, commands } = setup()
  controller.event({ event: 'undo' })
  controller.event({ event: 'redo' })
  assert.deepEqual(commands, [['undo', 'gesture'], ['redo', 'gesture']])
})

test('reset (hand lost, camera stopped, connection dropped) lifts the pen', () => {
  const { controller, calls } = setup()
  controller.event({ event: 'pen_down', point: [0.3, 0.3] })
  controller.reset()
  assert.equal(controller.isPenDown(), false)
  assert.equal(calls.filter(([name]) => name === 'endStroke').length, 1)
  controller.landmarks(frame([0.5, 0.5]))
  assert.equal(added(calls).length, 1) // only the pen_down point
})

test('the frame size is passed on so the drawing follows the camera', () => {
  const { controller, calls } = setup()
  controller.landmarks({ ...frame([0.3, 0.3]), frame: { width: 640, height: 480 } })
  assert.deepEqual(calls[0], ['resize', 640, 480])
})

test('unknown drawing events are ignored', () => {
  const { controller, commands, calls } = setup()
  controller.event({ event: 'something_new' })
  assert.deepEqual(commands, [])
  assert.deepEqual(calls, [])
})
