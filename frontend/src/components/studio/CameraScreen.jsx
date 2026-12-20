import { useCallback, useEffect, useRef, useState } from 'react'
import Button from '../Button.jsx'
import { useAgent } from '../../hooks/useAgent.js'
import { createFramePainter } from '../../lib/framePainter.js'
import { createGestureReader } from '../../lib/gestures.js'
import './CameraScreen.css'

// The big screen in the middle of the Studio. It connects to the agent as soon as it
// appears, shows the webcam picture with the hand skeleton, and explains what is wrong
// when the camera cannot start.
//
// drawing:   the drawing to draw on (see lib/drawing.js)
// tool:      { color, erase } - what the pen draws with right now
// onCommand: called with 'undo' or 'redo' when a gesture asks for it
// notice:    a short message to show on the screen, or ''
function CameraScreen({ drawing, tool, onCommand, notice }) {
  const canvasRef = useRef(null)
  const drawingCanvasRef = useRef(null)
  const paintRef = useRef(null)
  const gestureRef = useRef(createGestureReader())
  const [handVisible, setHandVisible] = useState(false)

  // The frame handler runs about 30 times a second, so it reads the newest tool and
  // callback from refs instead of being rebuilt every time they change.
  const toolRef = useRef(tool)
  const onCommandRef = useRef(onCommand)
  useEffect(() => {
    toolRef.current = tool
    onCommandRef.current = onCommand
  }, [tool, onCommand])

  useEffect(() => {
    paintRef.current = createFramePainter(canvasRef.current)
  }, [])

  // Connect the drawing to the transparent canvas on top of the video.
  useEffect(() => {
    drawing.attach(drawingCanvasRef.current)
    return () => drawing.attach(null)
  }, [drawing])

  const handleFrame = useCallback(
    (frame) => {
      paintRef.current?.(frame)
      const hand = frame.hands[0]
      setHandVisible(Boolean(hand))

      drawing.resize(frame.width, frame.height)
      const fingers = hand ? frame.fingers[0] : null
      const { pen, command } = gestureRef.current(fingers, performance.now() / 1000)

      if (command) {
        onCommandRef.current?.(command)
      } else if (pen) {
        drawing.addPoint(hand[8], toolRef.current) // point 8 is the tip of the index finger
      } else {
        drawing.endStroke()
      }
    },
    [drawing],
  )

  const { status, message, retry } = useAgent(handleFrame)
  const live = status === 'live'

  return (
    <div className="camera-screen">
      <canvas
        ref={canvasRef}
        className={`camera-screen__canvas ${live ? 'camera-screen__canvas--live' : ''}`}
        role="img"
        aria-label="Live webcam view with hand tracking"
      />
      {/* Transparent layer on top of the video that holds the drawing */}
      <canvas ref={drawingCanvasRef} className="camera-screen__drawing" aria-hidden="true" />

      {live && (
        <>
          <span className="camera-screen__badge">
            <span className="camera-screen__dot" /> Live
          </span>
          <span
            className={`camera-screen__badge camera-screen__badge--right ${
              handVisible ? 'camera-screen__badge--active' : ''
            }`}
          >
            {handVisible ? 'Hand detected' : 'Show your hand'}
          </span>
        </>
      )}

      {notice && (
        <span key={notice} className="camera-screen__notice" role="status">
          {notice}
        </span>
      )}

      {!live && (
        <div className="camera-screen__overlay" role="status">
          {(status === 'connecting' || status === 'starting') && (
            <>
              <span className="camera-screen__spinner" aria-hidden="true" />
              <h2 className="camera-screen__title">
                {status === 'connecting' ? 'Connecting…' : 'Turning on the camera…'}
              </h2>
              <p>
                {status === 'connecting'
                  ? 'Looking for the GestureOS agent on this computer.'
                  : 'This takes a second or two.'}
              </p>
            </>
          )}

          {status === 'offline' && (
            <>
              <h2 className="camera-screen__title">Can’t reach the agent</h2>
              <p>The agent is the Python program that reads your webcam. Start it in a terminal:</p>
              <pre className="camera-screen__code">
                <code>{'cd backend\npython server.py'}</code>
              </pre>
              <Button onClick={retry}>Try again</Button>
            </>
          )}

          {status === 'error' && (
            <>
              <h2 className="camera-screen__title">Camera problem</h2>
              <p>{message}</p>
              <Button onClick={retry}>Try again</Button>
            </>
          )}
        </div>
      )}
    </div>
  )
}

export default CameraScreen