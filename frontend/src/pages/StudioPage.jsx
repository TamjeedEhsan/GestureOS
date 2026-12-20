import { useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import CameraScreen from '../components/studio/CameraScreen.jsx'
import ColorPalette from '../components/studio/ColorPalette.jsx'
import Instructions from '../components/studio/Instructions.jsx'
import { PALETTE } from '../lib/palette.js'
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

      <CameraScreen />
      <ColorPalette selectedId={colorId} onSelect={setColorId} />
      <Instructions />
    </section>
  )
}

export default StudioPage