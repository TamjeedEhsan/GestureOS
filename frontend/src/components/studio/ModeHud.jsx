import { useEffect, useState } from 'react'
import { liveSummary } from '../../lib/modeView.js'

// The line over the camera that says what the active mode is doing. The agent sends the state 30 times a
// second; React only hears about it when the words or the bar change by a visible step.
function ModeHud({ on, mode }) {
  const [view, setView] = useState(null)

  useEffect(() => {
    let last = ''
    const apply = (next) => {
      const key = next ? `${next.text}|${next.tone}|${next.progress === null ? '' : Math.round(next.progress * 20)}` : ''
      if (key === last) return
      last = key
      setView(next)
    }
    const removers = [
      on('hand_landmarks', (data) => apply(liveSummary(mode, data.state))),
      on('hand_lost', () => apply(liveSummary(mode, { settling: 0 }))),
      on('reset', () => apply(null)),
    ]
    return () => {
      removers.forEach((remove) => remove())
      apply(null)
    }
  }, [on, mode])

  if (mode === 'draw') return null
  const shown = view ?? { text: mode, tone: 'info', progress: null }
  return (
    <div className={`mode-hud mode-hud--${shown.tone}`} data-mode={mode} role="status">
      <span className="mode-hud__text">{shown.text}</span>
      {shown.progress !== null && (
        <span className="mode-hud__bar" aria-hidden="true">
          <span style={{ width: `${Math.round(Math.min(1, Math.max(0, shown.progress)) * 100)}%` }} />
        </span>
      )}
    </div>
  )
}

export default ModeHud
