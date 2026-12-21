import assert from 'node:assert/strict'
import { test } from 'node:test'
import { canUseTwoHands } from './capabilities.js'
import { shortcutFor } from './shortcuts.js'

const key = (k, extra = {}) => ({ key: k, target: { tagName: 'BODY' }, ...extra })

test('plain keys map to commands', () => {
  const expected = { u: 'undo', r: 'redo', c: 'clear', s: 'savePng', e: 'toggleEraser', '[': 'sizeDown', ']': 'sizeUp' }
  for (const [k, command] of Object.entries(expected)) {
    assert.equal(shortcutFor(key(k))?.command, command, k)
    assert.equal(shortcutFor(key(k.toUpperCase()))?.command, command, k.toUpperCase())
  }
})

test('typing in a text box never runs a command (the pairing code has U, R, C and S in it)', () => {
  for (const tagName of ['INPUT', 'TEXTAREA', 'SELECT']) {
    for (const k of 'ABCD-EFGHurcse[]') {
      assert.equal(shortcutFor({ key: k, target: { tagName } }), null, `${tagName} ${k}`)
    }
  }
  assert.equal(shortcutFor({ key: 'c', target: { tagName: 'DIV', isContentEditable: true } }), null)
})

test('Ctrl+Z, Ctrl+Y and Ctrl+Shift+Z undo and redo and take over from the browser', () => {
  assert.deepEqual(shortcutFor(key('z', { ctrlKey: true })), { command: 'undo', preventDefault: true })
  assert.deepEqual(shortcutFor(key('z', { metaKey: true })), { command: 'undo', preventDefault: true })
  assert.deepEqual(shortcutFor(key('y', { ctrlKey: true })), { command: 'redo', preventDefault: true })
  assert.deepEqual(shortcutFor(key('Z', { ctrlKey: true, shiftKey: true })), { command: 'redo', preventDefault: true })
})

test('other Ctrl / Alt combinations stay the browser\'s', () => {
  for (const k of ['s', 'r', 'c', 'u']) {
    assert.equal(shortcutFor(key(k, { ctrlKey: true })), null, `Ctrl+${k}`)
    assert.equal(shortcutFor(key(k, { altKey: true })), null, `Alt+${k}`)
  }
})

test('holding a key does not repeat clear, save or undo, but the size keys can repeat', () => {
  for (const k of ['c', 's', 'u', 'r', 'e']) assert.equal(shortcutFor(key(k, { repeat: true })), null, k)
  assert.equal(shortcutFor(key(']', { repeat: true }))?.command, 'sizeUp')
})

test('unrelated keys do nothing', () => {
  for (const k of ['a', 'Enter', 'Tab', ' ', 'ArrowLeft', '1']) assert.equal(shortcutFor(key(k)), null, k)
})

test('two hands only switch on when the agent reports two or more', () => {
  assert.equal(canUseTwoHands(null), false)
  assert.equal(canUseTwoHands({}), false)
  assert.equal(canUseTwoHands({ max_hands: 1 }), false)
  assert.equal(canUseTwoHands({ max_hands: 2 }), true)
})
