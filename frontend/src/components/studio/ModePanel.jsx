import { useState } from 'react'
import Button from '../Button.jsx'
import { DRAW, formatValue, modeStatus } from '../../lib/modeView.js'
import './ModePanel.css'

const STATUS_LABEL = {
  active: 'Active',
  ready: 'Ready',
  busy: 'Camera off',
  'needs-permission': 'Needs permission',
  unavailable: 'Not available',
}

function SettingsForm({ mode, config, onSave }) {
  const [draft, setDraft] = useState({})
  const values = { ...config.values, ...draft }

  function change(field, raw) {
    setDraft((current) => ({ ...current, [field.name]: Number(raw) }))
  }
  // The slider keeps showing your value until the agent has answered, then shows what the agent kept
  // (which is the same value, or the old one if the agent refused the change).
  async function commit(field) {
    const sent = draft[field.name]
    if (sent === undefined || sent === config.values[field.name]) return
    await onSave(mode.id, { [field.name]: sent })
    setDraft((current) => {
      if (current[field.name] !== sent) return current // moved again while waiting: keep the newer value
      const rest = { ...current }
      delete rest[field.name]
      return rest
    })
  }

  return (
    <div className="mode-panel__settings">
      {config.fields.map((field) => (
        <label key={field.name} className="mode-panel__field">
          <span className="mode-panel__field-top">
            <span>{field.label}</span>
            <output>{formatValue(field, values[field.name])}</output>
          </span>
          <input
            type="range"
            min={field.min}
            max={field.max}
            step={field.step}
            value={values[field.name]}
            onChange={(event) => change(field, event.target.value)}
            onPointerUp={() => commit(field)}
            onKeyUp={() => commit(field)}
            onBlur={() => commit(field)}
            aria-label={field.label}
          />
          {field.description && <span className="mode-panel__hint">{field.description}</span>}
        </label>
      ))}
    </div>
  )
}

function ModeCard({ mode, settings, view, busy, onActivate, onSave }) {
  const [open, setOpen] = useState(false)
  const config = settings[mode.id]
  const canStart = view.status === 'ready' && !busy

  return (
    <li className={`mode-card mode-card--${view.status}`} data-mode={mode.id}>
      <div className="mode-card__top">
        <div>
          <h3 className="mode-card__name">{mode.name}</h3>
          <span className="mode-card__status">{STATUS_LABEL[view.status]}</span>
        </div>
        {mode.id !== DRAW && view.status !== 'active' && (
          <Button
            variant="secondary"
            onClick={() => onActivate(mode.id)}
            disabled={!canStart}
            aria-label={`Switch to ${mode.name}`}
          >
            {busy ? 'Starting…' : 'Use'}
          </Button>
        )}
        {mode.id === DRAW && view.status !== 'active' && (
          <Button onClick={() => onActivate(DRAW)} disabled={busy || view.status === 'busy'}>
            Draw
          </Button>
        )}
      </div>
      <p className="mode-card__text">{mode.description}</p>
      {view.reason && <p className="mode-card__reason">{view.reason}</p>}
      {mode.notes && <p className="mode-card__note">{mode.notes}</p>}

      {mode.gestures?.length > 0 && (
        <ul className="mode-card__gestures">
          {mode.gestures.map(([shape, action]) => (
            <li key={shape + action}>
              <strong>{shape}</strong> {action}
            </li>
          ))}
        </ul>
      )}

      {mode.has_settings && config && (
        <>
          <button type="button" className="mode-card__toggle" onClick={() => setOpen(!open)} aria-expanded={open}>
            {open ? 'Hide settings' : 'Settings'}
          </button>
          {open && <SettingsForm mode={mode} config={config} onSave={onSave} />}
        </>
      )}
    </li>
  )
}

// The list of modes: which one is active, which are available, which cannot work, and why.
function ModePanel({ agent }) {
  const { modes, modeSettings, activeMode, modeAction, modeError, modeNotice, systemControl, connection, engine } = agent
  const cameraOn = engine?.state === 'running'
  if (connection !== 'connected' || !modes) return null
  const active = modes.find((mode) => mode.id === activeMode)

  return (
    <section className="mode-panel" aria-label="Modes">
      <header className="mode-panel__header">
        <div>
          <h2 className="mode-panel__title">Modes</h2>
          <p className="mode-panel__current" role="status">
            Active mode: <strong>{active?.name ?? 'Draw'}</strong>
          </p>
        </div>
        {activeMode !== DRAW && (
          <Button variant="secondary" onClick={agent.returnToDraw} disabled={modeAction !== ''}>
            Stop (Esc)
          </Button>
        )}
      </header>

      <p className="mode-panel__control" data-system-control={systemControl}>
        {systemControl
          ? 'Computer control is on for this pairing.'
          : 'Computer control is off. Mouse, volume, zoom and media need you to pair with permission.'}
      </p>
      {modeNotice && (
        <p className="mode-panel__notice" role="status">
          {modeNotice}
        </p>
      )}
      {modeError && (
        <p className="mode-panel__error" role="alert">
          {modeError}
        </p>
      )}

      <ul className="mode-panel__list">
        {modes.map((mode) => (
          <ModeCard
            key={mode.id}
            mode={mode}
            settings={modeSettings}
            view={modeStatus(mode, { systemControl, cameraOn })}
            busy={modeAction === mode.id}
            onActivate={agent.activateMode}
            onSave={agent.saveModeSettings}
          />
        ))}
      </ul>
    </section>
  )
}

export default ModePanel
