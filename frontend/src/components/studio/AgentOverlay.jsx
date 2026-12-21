import { useState } from 'react'
import Button from '../Button.jsx'
import './AgentOverlay.css'

function Panel({ spinner = false, title, children }) {
  return (
    <div className="agent-overlay" role="status">
      {spinner && <span className="agent-overlay__spinner" aria-hidden="true" />}
      <h2 className="agent-overlay__title">{title}</h2>
      {children}
    </div>
  )
}

function PairingForm({ pairing, error, onPair }) {
  const [code, setCode] = useState('')
  const [systemControl, setSystemControl] = useState(false)

  function submit(event) {
    event.preventDefault()
    if (code.trim()) onPair(code, { systemControl })
  }

  return (
    <form className="agent-overlay__form" onSubmit={submit}>
      <label className="agent-overlay__label" htmlFor="pairing-code">
        Pairing code
      </label>
      <div className="agent-overlay__field">
        <input
          id="pairing-code"
          className="agent-overlay__input"
          value={code}
          onChange={(event) => setCode(event.target.value.toUpperCase())}
          placeholder="ABCD-EFGH"
          maxLength={9}
          autoComplete="off"
          autoCapitalize="characters"
          spellCheck={false}
          autoFocus
        />
        <Button type="submit" disabled={pairing || !code.trim()}>
          {pairing ? 'Checking…' : 'Connect'}
        </Button>
      </div>
      <label className="agent-overlay__check">
        <input
          type="checkbox"
          checked={systemControl}
          onChange={(event) => setSystemControl(event.target.checked)}
        />
        Allow GestureOS to control this computer (mouse, volume, zoom, media). Needs the agent started with
        --allow-system-control.
      </label>
      {error && (
        <p className="agent-overlay__error" role="alert">
          {error}
        </p>
      )}
    </form>
  )
}

// What the camera screen says while the camera is not showing: connecting, pairing, camera
// off, errors. Returns nothing while the picture is live.
// previewFailed: the camera is on but the picture stopped arriving.
function AgentOverlay({ agent, previewFailed }) {
  const { connection, notice, engine } = agent

  if (connection === 'checking') {
    return (
      <Panel spinner title="Looking for the agent…">
        <p>Checking this computer for the GestureOS agent.</p>
      </Panel>
    )
  }

  if (connection === 'offline') {
    return (
      <Panel title="Can’t reach the agent">
        <p>The agent is the Python program that reads your webcam. Start it in a terminal:</p>
        <pre className="agent-overlay__code">
          <code>{'cd backend\npython server.py'}</code>
        </pre>
        <p className="agent-overlay__small">
          This page keeps looking by itself. Open GestureOS at http://localhost:5173 — other
          addresses are blocked on purpose.
        </p>
        {notice && <p className="agent-overlay__small">{notice}</p>}
        <Button onClick={agent.retryNow}>Try again</Button>
      </Panel>
    )
  }

  if (connection === 'unpaired') {
    return (
      <Panel title="Pair with the agent">
        <p>
          {notice || 'Type the pairing code that the agent printed in its terminal. Only you can see it.'}
        </p>
        <PairingForm pairing={agent.pairing} error={agent.pairingError} onPair={agent.pair} />
      </Panel>
    )
  }

  if (connection === 'connecting') {
    return (
      <Panel spinner title="Connecting…">
        <p>Signing in to the agent.</p>
      </Panel>
    )
  }

  if (connection === 'reconnecting') {
    return (
      <Panel spinner title="Connection lost">
        <p>{notice || 'Trying to reach the agent again.'}</p>
        <Button onClick={agent.retryNow}>Try now</Button>
      </Panel>
    )
  }

  if (connection === 'disconnected') {
    return (
      <Panel title="Disconnected">
        <p>The camera is off. Connect again when you want to use GestureOS.</p>
        <Button onClick={agent.connect}>Connect</Button>
      </Panel>
    )
  }

  if (connection === 'incompatible') {
    return (
      <Panel title="This agent doesn’t match">
        <p>{notice}</p>
      </Panel>
    )
  }

  // connected
  const state = engine?.state
  if (state === 'running') {
    return previewFailed ? (
      <Panel spinner title="Picture interrupted">
        <p>Trying to bring the camera picture back.</p>
      </Panel>
    ) : null
  }
  if (!state) {
    return (
      <Panel spinner title="Connected">
        <p>Asking the agent about the camera.</p>
      </Panel>
    )
  }
  if (state === 'starting') {
    return (
      <Panel spinner title="Turning on the camera…">
        <p>This takes a second or two.</p>
      </Panel>
    )
  }
  if (state === 'stopping') {
    return (
      <Panel spinner title="Turning off the camera…">
        <p>Giving the webcam back.</p>
      </Panel>
    )
  }
  if (state === 'error') {
    return (
      <Panel title="Camera problem">
        <p>{engine.error?.message ?? 'The camera stopped working.'}</p>
        <Button onClick={agent.startTracking} disabled={agent.action !== ''}>
          Try again
        </Button>
      </Panel>
    )
  }
  return (
    <Panel title="Camera is off">
      <p>Press Start tracking to turn on your webcam. Your picture never leaves this computer.</p>
    </Panel>
  )
}

export default AgentOverlay
