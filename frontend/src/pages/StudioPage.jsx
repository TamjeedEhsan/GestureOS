import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import AgentStatusBar from '../components/studio/AgentStatusBar.jsx'
import CameraScreen from '../components/studio/CameraScreen.jsx'
import ColorPalette from '../components/studio/ColorPalette.jsx'
import Instructions from '../components/studio/Instructions.jsx'
import { useAgent } from '../hooks/useAgent.js'
import { createDrawing } from '../lib/drawing.js'
import { CUSTOM_ID, DEFAULT_CUSTOM_COLOR, PALETTE } from '../lib/palette.js'
import './StudioPage.css'

const modeLabels = {
  1: 'One hand',
  2: 'Two hands',
}

function StudioPage() {
  const [searchParams] = useSearchParams()
  const hands = searchParams.get('hands')
  const mode = modeLabels[hands]
  const [colorId, setColorId] = useState(PALETTE[0].id)
  const [customColor, setCustomColor] = useState(DEFAULT_CUSTOM_COLOR)
  const [drawing] = useState(createDrawing)
  const [notice, setNotice] = useState('')

  // The connection to the Python agent. It only connects once a mode has been chosen.
  const agent = useAgent({ enabled: Boolean(mode) })

  // What the pen draws with: a color, or the eraser
  const tool = useMemo(() => {
    if (colorId === CUSTOM_ID) return { color: customColor, erase: false }
    const choice = PALETTE.find((color) => color.id === colorId)
    return { color: choice.value, erase: choice.value === null }
  }, [colorId, customColor])

  // Undo, redo, clear and save. Used by both the keyboard and the hand gestures.
  const runCommand = useCallback(
    (name) => {
      if (name === 'undo') setNotice(drawing.undo() ? 'Undo' : 'Nothing to undo')
      else if (name === 'redo') setNotice(drawing.redo() ? 'Redo' : 'Nothing to redo')
      else if (name === 'clear') {
        drawing.clear()
        setNotice('Canvas cleared')
      } else if (name === 'save') setNotice(drawing.save() ? 'Drawing saved' : 'Nothing to save')
    },
    [drawing],
  )

  // Keyboard shortcuts: U, R, C and S
  useEffect(() => {
    const keys = { u: 'undo', r: 'redo', c: 'clear', s: 'save' }
    function handleKey(event) {
      if (event.ctrlKey || event.metaKey || event.altKey) return // leave Ctrl+S, Ctrl+R etc. alone
      const command = keys[event.key.toLowerCase()]
      if (command) runCommand(command)
    }
    window.addEventListener('keydown', handleKey)
    return () => window.removeEventListener('keydown', handleKey)
  }, [runCommand])

  // Hide the message again after a moment
  useEffect(() => {
    if (!notice) return
    const timer = setTimeout(() => setNotice(''), 1500)
    return () => clearTimeout(timer)
  }, [notice])

  // Opened without choosing: do not switch the webcam on, ask for a choice first.
  if (!mode) {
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
        <span className="studio__mode">{mode}</span>
      </header>

      {hands === '2' && (
        <p className="studio__note">
          Two-hand tracking is coming soon. For now the agent follows one hand.
        </p>
      )}

      <div className="studio__layout">
        <aside className="studio__side studio__side--left">
          <Instructions group="modes" />
        </aside>

        <div className="studio__center">
          <div className="studio__stage">
            <AgentStatusBar agent={agent} />
            <CameraScreen agent={agent} drawing={drawing} tool={tool} onCommand={runCommand} notice={notice} />
          </div>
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
