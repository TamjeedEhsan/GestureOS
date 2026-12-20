import { useCallback, useEffect, useRef, useState } from 'react'
import Button from '../Button.jsx'
import { useAgent } from '../../hooks/useAgent.js'
import { createFramePainter } from '../../lib/framePainter.js'
import './CameraScreen.css'

// The big screen in the middle of the Studio. It connects to the agent as soon as it
// appears, shows the webcam picture with the hand skeleton, and explains what is wrong
// when the camera cannot start.
function CameraScreen() {
  const canvasRef = useRef(null)
  const paintRef = useRef(null)
  const [handVisible, setHandVisible] = useState(false)

  useEffect(() => {
    paintRef.current = createFramePainter(canvasRef.current)
  }, [])

  const handleFrame = useCallback((frame) => {
    paintRef.current?.(frame)
    setHandVisible(frame.hands.length > 0)
  }, [])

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