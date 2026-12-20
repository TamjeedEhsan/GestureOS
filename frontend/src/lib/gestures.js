// Turns the finger positions from the agent into drawing actions.
// fingers is [thumb, index, middle, ring, pinky], each 1 (up) or 0 (down).
//
//   index finger only        -> pen down (draw)
//   fist, held 0.7 seconds   -> undo
//   open hand, held 0.7 s    -> redo
//
// These are the same rules as the desktop app.

const HOLD_SECONDS = 0.7
const COOLDOWN_SECONDS = 1.0

const isFist = (f) => f.every((finger) => finger === 0)
const isOpenHand = (f) => f.every((finger) => finger === 1)

export function createGestureReader() {
  let candidate = null // the command pose we are timing
  let candidateSince = 0
  let lastFired = null // stops one long hold from firing again and again
  let cooldownUntil = 0

  // fingers: the five values, or null when no hand is visible. now: time in seconds.
  // Returns { pen: boolean, command: 'undo' | 'redo' | null }.
  return function read(fingers, now) {
    if (!fingers || fingers.length !== 5) {
      candidate = null
      lastFired = null
      return { pen: false, command: null }
    }

    let pose = null
    if (isFist(fingers)) pose = 'undo'
    else if (isOpenHand(fingers)) pose = 'redo'

    let command = null
    if (pose) {
      if (pose !== candidate) {
        candidate = pose
        candidateSince = now
      } else if (now - candidateSince >= HOLD_SECONDS && lastFired !== pose && now >= cooldownUntil) {
        command = pose
        lastFired = pose
        cooldownUntil = now + COOLDOWN_SECONDS
      }
    } else {
      candidate = null
      lastFired = null
    }

    const pen = !pose && fingers[1] === 1 && fingers[2] === 0
    return { pen, command }
  }
}