import { drawHand } from './drawHand.js'

// Paints the hand skeleton on a transparent canvas that sits on top of the camera picture.
// Hand messages arrive about 30 times a second; painting is tied to the screen refresh, so
// a burst of messages only paints the newest one.
export function createHandPainter(canvas) {
  const ctx = canvas.getContext('2d')
  let latest = null
  let scheduled = 0

  function paint() {
    scheduled = 0
    const data = latest
    latest = null
    if (!data) return
    const { width, height } = data.frame
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width // changing the size also clears the canvas
      canvas.height = height
    }
    ctx.clearRect(0, 0, width, height)
    for (const hand of data.hands) drawHand(ctx, hand.landmarks, width, height)
  }

  return {
    // data is a hand_landmarks message's data
    draw(data) {
      latest = data
      if (!scheduled) scheduled = requestAnimationFrame(paint)
    },
    clear() {
      latest = null
      ctx.clearRect(0, 0, canvas.width, canvas.height)
    },
    dispose() {
      if (scheduled) cancelAnimationFrame(scheduled)
      scheduled = 0
      latest = null
    },
  }
}
