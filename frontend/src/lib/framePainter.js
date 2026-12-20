import { drawHand } from './drawHand.js'

// Returns a function that paints camera frames onto a canvas: the picture first,
// then the hand skeleton on top.
// If frames arrive faster than the browser can decode them, old ones are skipped,
// so the screen always shows the newest frame.
export function createFramePainter(canvas) {
  const ctx = canvas.getContext('2d')
  let busy = false // true while a picture is being decoded
  let next = null // the newest frame still waiting to be painted

  function paint() {
    if (!next) return
    const frame = next
    next = null
    busy = true

    const image = new Image()
    image.onload = () => {
      if (canvas.width !== frame.width || canvas.height !== frame.height) {
        canvas.width = frame.width // changing the size also clears the canvas
        canvas.height = frame.height
      }
      ctx.drawImage(image, 0, 0)
      for (const hand of frame.hands) {
        drawHand(ctx, hand, canvas.width, canvas.height)
      }
      busy = false
      paint()
    }
    image.onerror = () => {
      busy = false
      paint()
    }
    image.src = `data:image/jpeg;base64,${frame.image}`
  }

  return (frame) => {
    next = frame
    if (!busy) paint()
  }
}