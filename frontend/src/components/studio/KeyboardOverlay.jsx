import { useEffect, useState } from 'react'

// The on-screen keyboard. The agent does the typing; this only shows the keys (from the layout the agent
// sent), the key under your finger, and what was typed. It updates at most about 15 times a second.
function KeyboardOverlay({ on, layout }) {
  const [view, setView] = useState({ hover: null, text: '', flash: 0 })

  useEffect(() => {
    let latest = null
    const timer = setInterval(() => {
      if (!latest) return
      const next = latest
      latest = null
      setView((old) =>
        old.hover === next.hover && old.text === next.text && old.flash === next.flash ? old : next,
      )
    }, 66)
    const removers = [
      on('hand_landmarks', (data) => {
        const s = data.state
        if (s && typeof s.text === 'string') latest = { hover: s.hover ?? null, text: s.text, flash: s.flash > 0 ? 1 : 0 }
      }),
      on('hand_lost', () => {
        latest = { ...(latest ?? view), hover: null, flash: 0 }
      }),
    ]
    return () => {
      clearInterval(timer)
      removers.forEach((remove) => remove())
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [on])

  if (!Array.isArray(layout) || layout.length === 0) return null
  return (
    <div className="keyboard-overlay" aria-label="On-screen keyboard">
      <div className="keyboard-overlay__text" data-testid="typed-text">
        {view.text || 'Pinch a key to type here'}
      </div>
      <div className="keyboard-overlay__keys">
        {layout.map(([label, left, top, right, bottom]) => (
          <span
            key={label}
            className={`keyboard-overlay__key ${view.hover === label ? 'is-hover' : ''} ${view.hover === label && view.flash ? 'is-pressed' : ''}`}
            style={{
              left: `${left * 100}%`,
              top: `${top * 100}%`,
              width: `${(right - left) * 100}%`,
              height: `${(bottom - top) * 100}%`,
            }}
          >
            {label}
          </span>
        ))}
      </div>
    </div>
  )
}

export default KeyboardOverlay
