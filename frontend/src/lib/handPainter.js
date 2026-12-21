import { drawHand } from './drawHand.js'

const INDEX_TIP = 8

// Paints the hand skeleton, and the drawing cursor on the index fingertip, on a transparent
// canvas that sits on top of the camera picture. Hand messages arrive about 30 times a
// second; painting is tied to the screen refresh, so a burst of messages only paints the newest one.
//
// getCursor: called at paint time, returns null (no cursor) or
//            { color, erase, size, penDown } where size is a share of the picture width
export function createHandPainter(canvas, getCursor = () => null) {
  const ctx = canvas.getContext('2d')
  let latest = null
  let scheduled = 0

  function paintCursor(tip, width, height) {
    const cursor = getCursor()
    if (!cursor) return
    const unit = width / 640
    const x = tip[0] * width
    const y = tip[1] * height
    const real = (cursor.size * width) / 2 // the radius of the line that will be drawn

    ctx.save()
    if (cursor.erase) {
      // The eraser shows the real size of the area it wipes
      ctx.beginPath()
      ctx.arc(x, y, real, 0, Math.PI * 2)
      if (cursor.penDown) {
        ctx.fillStyle = 'rgba(255, 255, 255, 0.35)'
        ctx.fill()
      }
      ctx.setLineDash([6 * unit, 5 * unit])
      ctx.lineWidth = 3 * unit
      ctx.strokeStyle = 'rgba(23, 26, 22, 0.8)'
      ctx.stroke()
      ctx.lineWidth = 1.5 * unit
      ctx.strokeStyle = '#ffffff'
      ctx.stroke()
    } else {
      const radius = Math.max(real, 6 * unit)
      ctx.beginPath()
      if (cursor.penDown) {
        // Pen down: a solid dot in the color of the line
        ctx.arc(x, y, radius, 0, Math.PI * 2)
        ctx.fillStyle = cursor.color
        ctx.fill()
        ctx.lineWidth = 2 * unit
        ctx.strokeStyle = '#ffffff'
        ctx.stroke()
      } else {
        // Pen up: an empty ring, so you can see where the line would start
        ctx.arc(x, y, Math.max(radius, 8 * unit), 0, Math.PI * 2)
        ctx.lineWidth = 4 * unit
        ctx.strokeStyle = 'rgba(23, 26, 22, 0.8)'
        ctx.stroke()
        ctx.lineWidth = 2 * unit
        ctx.strokeStyle = cursor.color
        ctx.stroke()
      }
    }
    ctx.restore()
  }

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
    // The cursor only shows while the hand is in a drawing pose (pen, or two fingers to lift the pen),
    // so a fist or open hand, which are commands, do not look like they are about to draw.
    const pose = data.state?.pose
    const tip = data.hands[0]?.landmarks?.[INDEX_TIP]
    if (tip && (pose === 'pen' || pose === 'lift')) paintCursor(tip, width, height)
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
