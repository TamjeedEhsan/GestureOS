import { useEffect, useRef, useState } from 'react'
import { createDrawingController } from '../../lib/gestureBindings.js'
import { createHandPainter } from '../../lib/handPainter.js'
import AgentOverlay from './AgentOverlay.jsx'
import { EmptyHint, GestureBadge } from './CameraHints.jsx'
import KeyboardOverlay from './KeyboardOverlay.jsx'
import ModeHud from './ModeHud.jsx'
import './CameraScreen.css'

// The big screen in the middle of the Studio. Three layers sit on top of each other:
//   1. the camera picture, a plain <img> that the browser fills from the agent's preview stream
//      (crossOrigin makes the browser send our Origin, which the agent requires; the address holds a one-use ticket)
//   2. the hand skeleton, painted from the landmarks the agent sends
//   3. your drawing
// The picture and the landmarks arrive separately, and neither goes through React state.
// Messages that arrive 30 times a second go straight to the canvases.
//
// agent:     the state and actions from useAgent()
// drawing:   the drawing to draw on (see lib/drawing.js)
// tool:      { color, erase, size } - what the pen draws with right now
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
  // lib/gestureBindings.js turns those messages into drawing, and the painter shows the cursor.
  useEffect(() => {
    const controller = createDrawingController({
      drawing,
      getTool: () => toolRef.current,
      onCommand: (name, source) => onCommandRef.current?.(name, source),
    })
    const painter = createHandPainter(handCanvasRef.current, () => ({
      ...toolRef.current,
      penDown: controller.isPenDown(),
    }))

    const removers = [
      on('hand_landmarks', (data) => {
        painter.draw(data)
        controller.landmarks(data)
      }),
      on('drawing_event', (data) => controller.event(data)),
      on('hand_lost', () => painter.clear()),
      // The camera stopped or the connection dropped: nothing more is coming.
      on('reset', () => {
        painter.clear()
        controller.reset()
      }),
    ]
    return () => {
      removers.forEach((remove) => remove())
      painter.dispose()
      controller.reset()
    }
  }, [on, drawing])

  // If the picture stops arriving while the camera is on, ask for a new ticket after a moment (a ticket
  // works once, so the old address cannot be tried again). A new ticket gives a new address.
  const { refreshPreview, previewError } = agent
  const src = previewUrl
  const [failedSrc, setFailedSrc] = useState('')
  const previewFailed = previewError || (Boolean(src) && failedSrc === src)
  const [attempt, setAttempt] = useState(0) // makes the effect run again if the new ticket fails too
  useEffect(() => {
    if (!previewFailed || !running) return undefined
    const timer = setTimeout(() => {
      refreshPreview()
      setAttempt((n) => n + 1)
    }, 1500)
    return () => clearTimeout(timer)
  }, [previewFailed, running, refreshPreview, src, attempt])

  return (
    <div className={`camera-screen ${running ? '' : 'camera-screen--idle'}`}>
      {src && (
        <img
          key={src}
          src={src}
          className="camera-screen__video"
          alt="Live webcam view"
          crossOrigin="anonymous"
          referrerPolicy="no-referrer"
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

      {running && agent.activeMode === 'draw' && <GestureBadge on={on} erase={tool.erase} />}
      {running && agent.activeMode === 'draw' && handPresent && <EmptyHint drawing={drawing} />}
      {running && <ModeHud on={on} mode={agent.activeMode} />}
      {running && agent.activeMode === 'keyboard' && (
        <KeyboardOverlay on={on} layout={agent.modes?.find((m) => m.id === 'keyboard')?.layout} />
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
