import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import AgentStatusBar from '../components/studio/AgentStatusBar.jsx'
import CameraScreen from '../components/studio/CameraScreen.jsx'
import ColorPalette from '../components/studio/ColorPalette.jsx'
import DrawingToolbar from '../components/studio/DrawingToolbar.jsx'
import HandModeSwitch from '../components/studio/HandModeSwitch.jsx'
import ModePanel from '../components/studio/ModePanel.jsx'
import Instructions from '../components/studio/Instructions.jsx'
import { useAgent } from '../hooks/useAgent.js'
import { canUseTwoHands } from '../lib/capabilities.js'
import { BASE_WIDTH, BRUSH, createDrawing } from '../lib/drawing.js'
import {
  DrawingFileError,
  MAX_FILE_CHARS,
  clearAutosave,
  createAutosaver,
  downloadBlob,
  parseDrawing,
  pngFileName,
  projectFileName,
  readAutosave,
  safeStorage,
  serializeDrawing,
} from '../lib/persistence.js'
import { CUSTOM_ID, DEFAULT_CUSTOM_COLOR, PALETTE } from '../lib/palette.js'
import { shortcutFor } from '../lib/shortcuts.js'
import './StudioPage.css'

const VALID_HANDS = ['1', '2']
const SIZE_STEP = { pen: 2, eraser: 10 } // pixels, for the [ and ] keys

// Opens the drawing, bringing back the autosaved picture if there is one.
function startDrawing() {
  const drawing = createDrawing()
  const storage = safeStorage()
  const saved = storage ? readAutosave(storage) : null
  if (saved) drawing.restore(saved.strokes)
  return { drawing, restored: Boolean(saved) }
}

function StudioPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const requestedHands = searchParams.get('hands')
  const chosen = VALID_HANDS.includes(requestedHands)

  const [colorId, setColorId] = useState(PALETTE[0].id)
  const [customColor, setCustomColor] = useState(DEFAULT_CUSTOM_COLOR)
  const [sizes, setSizes] = useState({ pen: BRUSH.pen.default, eraser: BRUSH.eraser.default })
  const [{ drawing, restored }] = useState(startDrawing)
  const [notice, setNotice] = useState(restored ? 'Restored your last drawing' : '') // quick message on the camera
  const [problem, setProblem] = useState('') // something went wrong: stays under the toolbar until the next action

  // The connection to the Python agent. It only connects once a mode has been chosen.
  const agent = useAgent({ enabled: chosen })
  const twoHands = canUseTwoHands(agent.engine)
  const hands = requestedHands === '2' && twoHands ? 2 : 1

  // What the pen draws with: a color, or the eraser
  const tool = useMemo(() => {
    const erase = colorId === 'eraser'
    const choice = PALETTE.find((color) => color.id === colorId)
    const color = colorId === CUSTOM_ID ? customColor : (choice?.value ?? null)
    const sizePx = erase ? sizes.eraser : sizes.pen
    return {
      color,
      erase,
      size: sizePx / BASE_WIDTH, // a share of the picture width, as the drawing wants it
      sizePx,
      label: erase ? 'Eraser' : colorId === CUSTOM_ID ? 'Custom pen' : `${choice.label} pen`,
    }
  }, [colorId, customColor, sizes])

  // The newest tool, for commands that depend on it (the E and [ ] keys)
  const toolRef = useRef(tool)
  const colorIdRef = useRef(colorId)
  const colorBeforeEraser = useRef(PALETTE[0].id)
  useEffect(() => {
    toolRef.current = tool
    colorIdRef.current = colorId
    if (colorId !== 'eraser') colorBeforeEraser.current = colorId
  }, [tool, colorId])

  const changeSize = useCallback((sizePx) => {
    const kind = toolRef.current.erase ? 'eraser' : 'pen'
    const { min, max } = BRUSH[kind]
    setSizes((current) => ({ ...current, [kind]: Math.min(max, Math.max(min, sizePx)) }))
  }, [])

  // Everything you can do to the drawing. The keyboard, the buttons and the hand gestures
  // (undo and redo only) all end up here.
  const runCommand = useCallback(
    async (name) => {
      setProblem('')
      try {
        if (name === 'undo') setNotice(drawing.undo() ? 'Undo' : 'Nothing to undo')
        else if (name === 'redo') setNotice(drawing.redo() ? 'Redo' : 'Nothing to redo')
        else if (name === 'clear') setNotice(drawing.clear() ? 'Canvas cleared. Undo brings it back' : 'Nothing to clear')
        else if (name === 'reset') {
          drawing.reset()
          const storage = safeStorage()
          if (storage) clearAutosave(storage)
          setNotice('Started a new blank drawing')
        } else if (name === 'savePng') {
          const blob = await drawing.toPng()
          if (!blob) {
            setNotice('Nothing to save')
          } else {
            downloadBlob(blob, pngFileName())
            setNotice('PNG saved')
          }
        } else if (name === 'saveProject') {
          const strokes = drawing.getStrokes()
          if (strokes.length === 0) {
            setNotice('Nothing to save')
          } else {
            const text = serializeDrawing(strokes, drawing.getSize())
            downloadBlob(new Blob([text], { type: 'application/json' }), projectFileName())
            setNotice('Project saved')
          }
        } else if (name === 'toggleEraser') {
          const erasing = colorIdRef.current === 'eraser'
          setColorId(erasing ? colorBeforeEraser.current : 'eraser')
          setNotice(erasing ? 'Pen' : 'Eraser')
        } else if (name === 'sizeDown' || name === 'sizeUp') {
          const kind = toolRef.current.erase ? 'eraser' : 'pen'
          const next = toolRef.current.sizePx + (name === 'sizeUp' ? SIZE_STEP[kind] : -SIZE_STEP[kind])
          changeSize(next)
        }
      } catch {
        setProblem('That did not work. The browser refused to save the file.')
      }
    },
    [drawing, changeSize],
  )

  async function openFile(file) {
    setProblem('')
    try {
      if (file.size > MAX_FILE_CHARS) throw new DrawingFileError('That file is too big to be a GestureOS drawing.')
      const { strokes } = parseDrawing(await file.text())
      if (!drawing.load(strokes)) throw new DrawingFileError('That drawing has no strokes in it.')
      setNotice('Project opened. Undo goes back')
    } catch (error) {
      setProblem(error instanceof DrawingFileError ? error.message : 'Could not read that file.')
    }
  }

  // Keyboard shortcuts (see lib/shortcuts.js). They are ignored while you type in a box.
  useEffect(() => {
    function handleKey(event) {
      const shortcut = shortcutFor(event)
      if (!shortcut) return
      if (shortcut.preventDefault) event.preventDefault()
      runCommand(shortcut.command)
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [runCommand])

  // Esc is an emergency stop: whatever mode is running, go back to Draw. The agent also has its own
  // fist stop, so this is a second way out.
  const { activeMode, returnToDraw } = agent
  useEffect(() => {
    if (activeMode === 'draw') return undefined
    function handleEscape(event) {
      if (event.key === 'Escape') returnToDraw()
    }
    window.addEventListener('keydown', handleEscape)
    return () => window.removeEventListener('keydown', handleEscape)
  }, [activeMode, returnToDraw])

  // Keep the drawing in this browser, and write it out one last time when the page closes.
  useEffect(() => {
    const storage = safeStorage()
    if (!storage) return undefined
    const autosaver = createAutosaver({ drawing, storage, onError: setProblem })
    window.addEventListener('pagehide', autosaver.flush)
    return () => {
      window.removeEventListener('pagehide', autosaver.flush)
      autosaver.flush()
      autosaver.dispose()
    }
  }, [drawing])

  // Hide the message again after a moment
  useEffect(() => {
    if (!notice) return undefined
    const timer = setTimeout(() => setNotice(''), 1800)
    return () => clearTimeout(timer)
  }, [notice])

  // Opened without choosing: do not switch the webcam on, ask for a choice first.
  if (!chosen) {
    return (
      <section className="studio studio--empty">
        <h1 className="studio__title">Gesture Studio</h1>
        <p>
          No mode chosen yet. <Link to="/#get-started">Pick one or two hands</Link> to start.
        </p>
      </section>
    )
  }

  return (
    <section className="studio">
      <header className="studio__header">
        <h1 className="studio__title">Gesture Studio</h1>
        <HandModeSwitch
          hands={hands}
          twoHands={twoHands}
          onChange={(count) => setSearchParams({ hands: String(count) }, { replace: true })}
        />
      </header>

      {requestedHands === '2' && !twoHands && (
        <p className="studio__note">
          Two-hand tracking is not available yet, so the agent follows one hand.
        </p>
      )}

      <div className="studio__layout">
        <aside className="studio__side studio__side--left">
          <Instructions group="gestures" />
        </aside>

        <div className="studio__center">
          <div className="studio__stage">
            <AgentStatusBar agent={agent} />
            <CameraScreen agent={agent} drawing={drawing} tool={tool} onCommand={runCommand} notice={notice} />
          </div>
          <ModePanel agent={agent} />
          <DrawingToolbar
            drawing={drawing}
            tool={tool}
            sizePx={tool.sizePx}
            onSizeChange={changeSize}
            onCommand={runCommand}
            onOpenFile={openFile}
            problem={problem}
          />
          <ColorPalette
            selectedId={colorId}
            onSelect={setColorId}
            customColor={customColor}
            onCustomChange={setCustomColor}
          />
        </div>

        <aside className="studio__side studio__side--right">
          <Instructions group="canvas" />
        </aside>
      </div>
    </section>
  )
}

export default StudioPage
