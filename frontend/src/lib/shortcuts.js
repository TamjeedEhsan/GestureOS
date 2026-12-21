// Keyboard shortcuts for the Studio. Pure: give it a key event, get back the command (or null).
//
//   U or Ctrl+Z                   undo        R or Ctrl+Y or Ctrl+Shift+Z   redo
//   C                             clear       S                              save as PNG
//   E                             eraser on / off
//   [  and  ]                     smaller / bigger brush

const PLAIN_KEYS = {
  u: 'undo',
  r: 'redo',
  c: 'clear',
  s: 'savePng',
  e: 'toggleEraser',
  '[': 'sizeDown',
  ']': 'sizeUp',
}

// True when the person is typing somewhere (the pairing code box, a color picker, ...).
// Typing "ABCD-EFGH" must never clear or save the drawing.
function isTyping(target) {
  if (!target || !target.tagName) return false
  const tag = target.tagName
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || Boolean(target.isContentEditable)
}

// Returns { command, preventDefault } or null.
export function shortcutFor(event) {
  if (event.defaultPrevented || isTyping(event.target)) return null
  const key = event.key.length === 1 ? event.key.toLowerCase() : event.key

  if (event.ctrlKey || event.metaKey) {
    if (event.altKey) return null
    if (key === 'z') return { command: event.shiftKey ? 'redo' : 'undo', preventDefault: true }
    if (key === 'y') return { command: 'redo', preventDefault: true }
    return null // Ctrl+S, Ctrl+R and the rest stay the browser's
  }
  if (event.altKey) return null

  const command = PLAIN_KEYS[key]
  if (!command) return null
  // Holding a key down must not clear or save over and over. Size can repeat.
  if (event.repeat && command !== 'sizeDown' && command !== 'sizeUp') return null
  return { command, preventDefault: false }
}
