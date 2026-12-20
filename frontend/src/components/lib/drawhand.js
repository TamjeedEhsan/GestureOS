const CONNECTIONS = [
  [0, 1], [1, 2], [2, 3], [3, 4],          // thumb
  [0, 5], [5, 6], [6, 7], [7, 8],          // index finger
  [5, 9], [9, 10], [10, 11], [11, 12],     // middle finger
  [9, 13], [13, 14], [14, 15], [15, 16],   // ring finger
  [13, 17], [17, 18], [18, 19], [19, 20],  // little finger
  [0, 17],                                 // edge of the palm
]


export function drawHand(ctx, points, width, height) {
  const toPixels = ([x, y]) => [x * width, y * height]
  const unit = width / 640 

  ctx.lineWidth = 3 * unit
  ctx.lineCap = 'round'
  ctx.strokeStyle = '#c8f169'
  ctx.beginPath()
  for (const [a, b] of CONNECTIONS) {
    const [x1, y1] = toPixels(points[a])
    const [x2, y2] = toPixels(points[b])
    ctx.moveTo(x1, y1)
    ctx.lineTo(x2, y2)
  }
  ctx.stroke()

  ctx.fillStyle = '#ffffff'
  for (const point of points) {
    const [x, y] = toPixels(point)
    ctx.beginPath()
    ctx.arc(x, y, 3.5 * unit, 0, Math.PI * 2)
    ctx.fill()
  }
}