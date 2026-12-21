import { useEffect, useRef, useState } from 'react'
import { createHandPainter } from '../../lib/handPainter.js'
import AgentOverlay from './AgentOverlay.jsx'
import './CameraScreen.css'

// The big screen in the middle of the Studio. Three layers sit on top of each other:
//   1. the camera picture, a plain <img> that the browser fills from the agent's preview stream
//   2. the hand skeleton, painted from the landmarks the agent sends
//   3. your drawing
// The picture and the landmarks arrive separately, and neither goes through React state.
// Messages that arrive 30 times a second go straight to the canvases.
//
// agent:     the state and actions from useAgent()
// drawing:   the drawing to draw on (see lib/drawing.js)
// tool:      { color, erase } - what the pen draws with right now
// onCommand: called with 'undo' or 'redo' when the agent reports a gesture
// notice:    a short message to show on the screen, or ''
function CameraScreen({ agent, drawing, tool, onCommand, notice }) {
  const handCanvasRef = useRef(null)
  const drawingCanvasRef = useRef(null)
  const { on, previewUrl, engine, handPresent } = agent
  const running = engine?.state === 'running'

  // The message handlers read the newest tool and callback from refs, so they do not
  // have to be rebuilt every time those change.
  const toolRef = useRef(tool)
  const onCommandRef = useRef(onCommand)
  useEffect(() => {
    toolRef.current = tool
    onCommandRef.current = onCommand
  }, [tool, onCommand])

  // Connect the drawing to the transparent canvas on top of the video.
  useEffect(() => {
    drawing.attach(drawingCanvasRef.current)
    return () => drawing.attach(null)
  }, [drawing])

  // The agent tells us when the pen goes down and up, and sends the fingertip every frame.
  useEffect(() => {
    const painter = createHandPainter(handCanvasRef.current)
    let penDown = false

    function liftPen() {
      penDown = false
      drawing.endStroke()
    }

    const removers = [
      on('hand_landmarks', (data) => {
        painter.draw(data)
        drawing.resize(data.frame.width, data.frame.height)
        if (penDown) drawing.addPoint(data.hands[0].landmarks[8], toolRef.current) // 8 = tip of the index finger
      }),
      on('drawing_event', ({ event, point }) => {
        if (event === 'pen_down') {
          penDown = true
          if (point) drawing.addPoint(point, toolRef.current)
        } else if (event === 'pen_up') {
          if (penDown && point) drawing.addPoint(point, toolRef.current)
          liftPen()
        } else {
          onCommandRef.current?.(event) // 'undo' or 'redo'
        }
      }),
      on('hand_lost', () => painter.clear()),
      // The camera stopped or the connection dropped: nothing more is coming.
      on('reset', () => {
        painter.clear()
        liftPen()
      }),
    ]
    return () => {
      removers.forEach((remove) => remove())
      painter.dispose()
      liftPen()
    }
  }, [on, drawing])

  // If the picture stops arriving while the camera is on, ask for it again after a moment.
  const [retries, setRetries] = useState(0)
  const [failedSrc, setFailedSrc] = useState('')
  const src = previewUrl ? `${previewUrl}&retry=${retries}` : ''
  const previewFailed = Boolean(src) && failedSrc === src
  useEffect(() => {
    if (!failedSrc) return undefined
    const timer = setTimeout(() => setRetries((n) => n + 1), 1500)
    return () => clearTimeout(timer)
  }, [failedSrc])

  return (
    <div className="camera-screen">
      {src && (
        <img
          key={src}
          src={src}
          className="camera-screen__video"
          alt="Live webcam view"
          draggable={false}
          onError={() => setFailedSrc(src)}
        />
      )}
      <canvas ref={handCanvasRef} className="camera-screen__layer" aria-hidden="true" />
      {/* Transparent layer on top of the video that holds the drawing */}
      <canvas ref={drawingCanvasRef} className="camera-screen__layer" aria-hidden="true" />

      {running && (
        <>
          <span className="camera-screen__badge">
            <span className="camera-screen__dot" /> Live
          </span>
          <span
            className={`camera-screen__badge camera-screen__badge--right ${
              handPresent ? 'camera-screen__badge--active' : ''
            }`}
          >
            {handPresent ? 'Hand detected' : 'Show your hand'}
          </span>
        </>
      )}

      {notice && (
        <span key={notice} className="camera-screen__notice" role="status">
          {notice}
        </span>
      )}

      <AgentOverlay agent={agent} previewFailed={previewFailed} />
    </div>
  )
}

export default CameraScreen
