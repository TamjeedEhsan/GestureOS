import Button from '../Button.jsx'
import './AgentStatusBar.css'

// connection state -> [label, tone]. The tone picks the color of the dot.
const CONNECTION = {
  checking: ['Looking for the agent…', 'busy'],
  offline: ['Agent offline', 'bad'],
  unpaired: ['Not paired', 'warn'],
  connecting: ['Connecting…', 'busy'],
  connected: ['Connected', 'good'],
  reconnecting: ['Reconnecting…', 'busy'],
  disconnected: ['Disconnected', 'idle'],
  incompatible: ['Incompatible agent', 'bad'],
}

const CAMERA = {
  stopped: ['Camera off', 'idle'],
  starting: ['Starting camera…', 'busy'],
  running: ['Camera on', 'good'],
  stopping: ['Stopping camera…', 'busy'],
  error: ['Camera problem', 'bad'],
}

function Chip({ label, tone }) {
  return (
    <span className={`agent-chip agent-chip--${tone}`}>
      <span className="agent-chip__dot" aria-hidden="true" />
      {label}
    </span>
  )
}

// The row above the camera: is the agent connected, is the camera on, and the buttons that
// switch tracking on and off.
function AgentStatusBar({ agent }) {
  const { connection, engine, action, actionError } = agent
  const [connectionLabel, connectionTone] = CONNECTION[connection]
  const cameraState = engine?.state ?? 'stopped'
  const [cameraLabel, cameraTone] = CAMERA[cameraState] ?? CAMERA.stopped
  const connected = connection === 'connected'
  const cameraOn = cameraState === 'running' || cameraState === 'starting'

  return (
    <div className="agent-bar">
      <div className="agent-bar__row">
        <div className="agent-bar__chips" role="status" aria-live="polite">
          <Chip label={connectionLabel} tone={connectionTone} />
          {connected && <Chip label={cameraLabel} tone={cameraTone} />}
        </div>

        <div className="agent-bar__actions">
          {connected &&
            (cameraOn ? (
              <Button variant="secondary" onClick={agent.stopTracking} disabled={action !== ''}>
                {action === 'stopping' ? 'Stopping…' : 'Stop tracking'}
              </Button>
            ) : (
              <Button onClick={agent.startTracking} disabled={action !== '' || cameraState === 'stopping'}>
                {action === 'starting' ? 'Starting…' : 'Start tracking'}
              </Button>
            ))}
          {connected && (
            <button type="button" className="agent-bar__link" onClick={agent.disconnect} disabled={action !== ''}>
              Disconnect
            </button>
          )}
          {connection === 'disconnected' && <Button onClick={agent.connect}>Connect</Button>}
        </div>
      </div>

      {actionError && (
        <p className="agent-bar__error" role="alert">
          {actionError}
        </p>
      )}
    </div>
  )
}

export default AgentStatusBar
