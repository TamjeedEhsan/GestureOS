// What the Studio says about each mode. Pure functions, so they can be tested without a browser.
// The agent owns the truth (docs/API.md, GET /modes); this only turns it into words and numbers.

export const DRAW = 'draw'

// One mode as the panel shows it.
//   status: 'active'            this mode is running
//           'ready'             can be switched on
//           'needs-permission'  this pairing was made without system control
//           'unavailable'       the computer cannot do it (the reason is in `reason`)
//           'busy'              the camera is off, so no mode can run yet
export function modeStatus(mode, { systemControl, cameraOn }) {
  if (mode.active) return { status: 'active', reason: '' }
  if (mode.requires_system_control && !systemControl) {
    return {
      status: 'needs-permission',
      reason: 'Pair again with “Allow GestureOS to control this computer” ticked to use this mode.',
    }
  }
  if (!mode.available) return { status: 'unavailable', reason: mode.unavailable_reason || 'Not available on this computer.' }
  if (!cameraOn) return { status: 'busy', reason: 'Start tracking first.' }
  return { status: 'ready', reason: '' }
}

const percent = (value) => `${Math.round(Math.min(1, Math.max(0, Number(value) || 0)) * 100)}%`

// A short line for the live readout over the camera, from the mode's `state`.
// Returns { text, tone, progress } or null when there is nothing to say.
//   tone:     'info' | 'warn' | 'alert'
//   progress: 0..1 or null (a bar is drawn for a countdown)
export function liveSummary(mode, state) {
  if (!state || mode === DRAW) return null
  if (Number(state.emergency_progress) > 0) {
    return { text: 'Hold the fist to stop…', tone: 'alert', progress: state.emergency_progress }
  }
  if (Number(state.exit_progress) > 0) {
    return { text: 'Hold the fist to leave the keyboard…', tone: 'alert', progress: state.exit_progress }
  }
  if (typeof state.error === 'string' && state.error) {
    return { text: `Problem: ${state.error.slice(0, 120)}`, tone: 'alert', progress: null }
  }
  if (Number(state.settling) > 0) {
    return { text: `Get ready, starting in ${Math.max(1, Math.ceil(state.settling))} s`, tone: 'warn', progress: null }
  }
  if (mode === 'mouse') {
    if (state.dragging) return { text: 'Dragging', tone: 'info', progress: null }
    if (state.scrolling) return { text: 'Scrolling', tone: 'info', progress: null }
    if (state.pinching) return { text: 'Pinching', tone: 'info', progress: null }
    return { text: 'Mouse', tone: 'info', progress: null }
  }
  if (mode === 'volume') {
    if (Number(state.mute_progress) > 0) return { text: 'Hold to mute or unmute…', tone: 'warn', progress: state.mute_progress }
    const muted = state.muted === true ? ' (muted)' : ''
    const lock = state.locked ? ' locked' : ''
    return { text: `Volume ${percent(state.level)}${muted}${lock}`, tone: 'info', progress: null }
  }
  if (mode === 'zoom') return { text: `Zoom ${percent(state.level)}${state.locked ? ' locked' : ''}`, tone: 'info', progress: null }
  if (mode === 'media') {
    if (state.message) return { text: String(state.message), tone: 'info', progress: state.progress ?? null }
    return { text: 'Media', tone: 'info', progress: null }
  }
  return null
}

// What the setting slider shows, e.g. "1.5" or "35 points/s".
export function formatValue(field, value) {
  const number = Number.isInteger(field.step) ? String(Math.round(value)) : Number(value).toFixed(1)
  return field.unit ? `${number} ${field.unit}` : number
}
