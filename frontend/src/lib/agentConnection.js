// Talks to the GestureOS agent (the Python program on this computer).
// It follows docs/API.md exactly: REST for start, stop and pairing, one WebSocket for events,
// and a separate picture stream for the camera. It knows nothing about React.
//
//   const agent = createAgentConnection()
//   agent.connect()                       // looks for the agent, signs in, opens the WebSocket
//   agent.subscribe(listener)             // called when the state below changes (not for every frame)
//   agent.getSnapshot()                   // the current state
//   agent.on('hand_landmarks', handler)   // busy messages go to handlers, never through React state
//
// The state ("snapshot"):
//   connection   'checking' | 'offline' | 'unpaired' | 'connecting' | 'connected'
//                | 'reconnecting' | 'disconnected' | 'incompatible'
//   notice       a sentence that explains the connection state, or ''
//   pairing      true while the pairing code is being checked
//   pairingError why the code was refused, or ''
//   engine       what the agent says about the camera: { state, error, ... }, or null
//   action       'starting' | 'stopping' while a request is on its way, else ''
//   actionError  why the last start or stop failed, or ''
//   handPresent  whether a hand is visible
//   previewUrl   the address of the camera picture (it holds a one-use ticket), or '' while there is none
//   previewError true when asking for a picture ticket failed; refreshPreview() tries again
//   systemControl true when this pairing may control the computer (mouse, volume, zoom, media)
//   modes        the modes the agent offers (see docs/API.md, GET /modes), or null until it has told us
//   activeMode   the id of the mode that is active ('draw' when nothing else is)
//   modeSettings what each mode can be set to: { mode: { fields: [...], values: {...} } }
//   modeAction   the mode id (or 'settings:<id>') of a request on its way, else ''
//   modeError    why the last mode request failed, or ''
//   modeNotice   a sentence about a mode that ended by itself (the emergency fist), or ''

export const AGENT_HTTP = 'http://127.0.0.1:8000'
export const AGENT_WS = 'ws://127.0.0.1:8000/api/v1/ws'

const API = '/api/v1'
const API_VERSION = 1
const SESSION_KEY = 'gestureos.session'
const RETRY_DELAYS = [1000, 2000, 4000, 5000] // then every 5 seconds
const HEARTBEAT_MS = 10000 // ask "are you there?" this often...
const MAX_INVALID_MESSAGES = 20 // ...and give up on an agent that sends this much nonsense

export class AgentError extends Error {
  constructor(code, message, status = 0, retryAfter = 0) {
    super(message)
    this.code = code
    this.status = status
    this.retryAfter = retryAfter
  }
}

const INITIAL = {
  connection: 'checking',
  notice: '',
  pairing: false,
  pairingError: '',
  engine: null,
  action: '',
  actionError: '',
  handPresent: false,
  previewUrl: '',
  previewError: false, // asking for a camera-picture ticket failed
  systemControl: false,
  modes: null,
  activeMode: 'draw',
  modeSettings: {},
  modeAction: '',
  modeError: '',
  modeNotice: '',
}

const isNumber = (value) => typeof value === 'number' && Number.isFinite(value)
const isPoint = (point) => Array.isArray(point) && point.length === 2 && point.every(isNumber)

// --- what a valid message looks like. Anything else is thrown away. ------------------------------
const VALIDATORS = {
  hand_landmarks: (d) =>
    Array.isArray(d.hands) &&
    d.hands.length > 0 &&
    d.hands.every((h) => Array.isArray(h.landmarks) && h.landmarks.length === 21 && h.landmarks.every(isPoint)) &&
    Boolean(d.frame) &&
    isNumber(d.frame.width) &&
    isNumber(d.frame.height) &&
    d.frame.width > 0 &&
    d.frame.height > 0,
  drawing_event: (d) =>
    ['pen_down', 'pen_up', 'undo', 'redo'].includes(d.event) && (d.point === undefined || d.point === null || isPoint(d.point)),
  engine_status: (d) => typeof d.state === 'string',
  hand_detected: (d) => isNumber(d.hand_id),
  hand_lost: (d) => isNumber(d.hand_id),
  connection_status: (d) => typeof d.state === 'string',
  connection_established: (d) => isNumber(d.protocol_version),
  error: (d) => typeof d.code === 'string',
  mode_changed: (d) => typeof d.mode === 'string' && (d.reason === undefined || typeof d.reason === 'string'),
}

// What to tell the person when a mode ends by itself.
const MODE_ENDED = {
  emergency_stop: 'Emergency stop: the fist switched the controls off and returned to Draw.',
  exit_mode: 'Left keyboard mode: the fist returned to Draw.',
}

// Returns the message, or null when it is not a valid message.
export function parseMessage(raw) {
  let message
  try {
    message = JSON.parse(raw)
  } catch {
    return null
  }
  if (!message || typeof message !== 'object' || typeof message.type !== 'string') return null
  if (!isNumber(message.timestamp) || !message.data || typeof message.data !== 'object') return null
  const check = VALIDATORS[message.type]
  return !check || check(message.data) ? message : null
}

// --- the connection -----------------------------------------------------------------------------------
// Everything it needs from the browser can be replaced, so it can be tested without one.
export function createAgentConnection({
  http = AGENT_HTTP,
  wsUrl = AGENT_WS,
  fetchFn = (...args) => globalThis.fetch(...args),
  WebSocketImpl = globalThis.WebSocket,
  storage = globalThis.sessionStorage,
  timers = {
    setTimeout: (...args) => globalThis.setTimeout(...args),
    clearTimeout: (...args) => globalThis.clearTimeout(...args),
    setInterval: (...args) => globalThis.setInterval(...args),
    clearInterval: (...args) => globalThis.clearInterval(...args),
  },
} = {}) {
  let state = { ...INITIAL }
  const listeners = new Set()
  const handlers = new Map() // message type -> Set of functions

  let generation = 0 // goes up when we start over, so answers to old requests are ignored
  let session = readSession()
  let socket = null
  let retryTimer = null
  let heartbeat = null
  let awaitingPong = false
  let attempts = 0
  let wasConnected = false // has this page been connected? decides "offline" or "reconnecting"
  let userClosed = false
  let authRefused = false
  let invalidCount = 0
  let engineVersion = 0 // goes up with every engine_status that arrives over the WebSocket
  let previewTicket = '' // a one-use ticket for the camera picture: it opens one picture, once
  let previewAsking = false

  // --- state ---------------------------------------------------------------------------------------
  function set(patch) {
    state = { ...state, ...patch }
    const running = state.engine?.state === 'running' && Boolean(session)
    state.systemControl = Boolean(session?.systemControl)
    state.previewUrl =
      running && previewTicket ? `${http}${API}/preview?ticket=${encodeURIComponent(previewTicket)}` : ''
    listeners.forEach((listener) => listener())
  }

  function emit(type, data) {
    for (const handler of handlers.get(type) ?? []) {
      try {
        handler(data)
      } catch (error) {
        console.error(`GestureOS: a ${type} handler failed`, error)
      }
    }
  }

  function setEngine(engine) {
    const before = state.engine?.state
    const patch = { engine }
    if (engine.state !== 'running') {
      patch.handPresent = false
      patch.previewError = false
      patch.activeMode = 'draw' // the agent always returns to Draw when tracking stops
      previewTicket = ''
    } else if (typeof engine.hand_present === 'boolean') patch.handPresent = engine.hand_present
    set(patch)
    if (engine.state === 'running' && before !== 'running') {
      refreshPreview()
      loadModes() // the keyboard layout is only known once tracking runs
    }
    if (before === 'running' && engine.state !== 'running') emit('reset')
  }

  // Asks for a new picture ticket. The picture address is built from it, so a new ticket reloads the
  // picture. A ticket works once and only for a few seconds: ask again whenever the picture has to restart.
  async function refreshPreview() {
    if (!session || state.engine?.state !== 'running' || previewAsking) return
    const mine = generation
    previewAsking = true
    try {
      const data = await request('POST', '/preview/ticket')
      if (mine !== generation || state.engine?.state !== 'running') return
      previewTicket = data.ticket
      set({ previewError: false })
    } catch (error) {
      if (mine !== generation) return
      if (error.status === 401) sessionEnded('Your pairing ended. Enter the pairing code again.')
      else set({ previewError: true })
    } finally {
      previewAsking = false
    }
  }

  function loseEngine() {
    const wasRunning = state.engine?.state === 'running'
    previewTicket = ''
    set({ engine: null, handPresent: false, action: '', previewError: false, activeMode: 'draw', modeAction: '' })
    if (wasRunning) emit('reset')
  }

  // --- the session (pairing) -------------------------------------------------------------------------
  function readSession() {
    try {
      const saved = JSON.parse(storage?.getItem(SESSION_KEY) ?? 'null')
      return saved?.token ? { token: saved.token, systemControl: saved.systemControl === true } : null
    } catch {
      return null
    }
  }

  function saveSession(next) {
    session = next
    try {
      if (next) storage?.setItem(SESSION_KEY, JSON.stringify(next))
      else storage?.removeItem(SESSION_KEY)
    } catch {
      // storage can be blocked; pairing then has to be repeated after a reload
    }
  }

  function sessionEnded(notice) {
    saveSession(null)
    stopTimers()
    closeSocket()
    loseEngine()
    set({ connection: 'unpaired', notice, pairingError: '', modes: null, modeSettings: {}, modeError: '', modeNotice: '' })
  }

  // --- REST --------------------------------------------------------------------------------------------
  async function request(method, path, { body, keepalive = false } = {}) {
    const headers = {}
    if (session) headers.Authorization = `Bearer ${session.token}`
    if (body !== undefined) headers['Content-Type'] = 'application/json'
    let response
    try {
      response = await fetchFn(`${http}${API}${path}`, {
        method,
        headers,
        body: body === undefined ? undefined : JSON.stringify(body),
        keepalive,
      })
    } catch {
      throw new AgentError('unreachable', 'Can’t reach the agent.')
    }
    if (response.status === 204) return null
    let data = null
    try {
      data = await response.json()
    } catch {
      // not JSON: handled below
    }
    if (!response.ok) {
      const problem = data?.error
      throw new AgentError(
        problem?.code ?? 'http_error',
        problem?.message ?? `The agent answered with an error (${response.status}).`,
        response.status,
        Number(response.headers?.get?.('retry-after')) || 0,
      )
    }
    return data
  }

  // --- finding the agent and signing in -------------------------------------------------------------------
  function stopTimers() {
    if (retryTimer) timers.clearTimeout(retryTimer)
    if (heartbeat) timers.clearInterval(heartbeat)
    retryTimer = heartbeat = null
    awaitingPong = false
  }

  function closeSocket() {
    const old = socket
    socket = null
    if (!old) return
    old.onmessage = old.onclose = old.onerror = null
    try {
      old.close()
    } catch {
      // already closed
    }
  }

  function scheduleRetry() {
    if (retryTimer) timers.clearTimeout(retryTimer)
    const delay = RETRY_DELAYS[Math.min(attempts, RETRY_DELAYS.length - 1)]
    attempts += 1
    retryTimer = timers.setTimeout(() => {
      retryTimer = null
      attemptConnect()
    }, delay)
  }

  async function attemptConnect() {
    const mine = generation
    let health
    try {
      const response = await fetchFn(`${http}/health`)
      health = await response.json()
    } catch {
      health = null
    }
    if (mine !== generation) return

    if (!health || health.status !== 'ok') {
      set({ connection: wasConnected ? 'reconnecting' : 'offline' })
      scheduleRetry()
      return
    }
    if (health.api_version !== API_VERSION) {
      set({
        connection: 'incompatible',
        notice: `This agent speaks API version ${health.api_version}, but this page needs version ${API_VERSION}. Update GestureOS.`,
      })
      return
    }
    if (!session) {
      set({ connection: 'unpaired', notice: state.notice })
      return
    }
    openSocket()
  }

  function openSocket() {
    closeSocket()
    authRefused = false
    invalidCount = 0
    const ws = new WebSocketImpl(wsUrl)
    socket = ws
    set({ connection: wasConnected ? 'reconnecting' : 'connecting' })

    ws.onmessage = (event) => {
      if (socket === ws) handleMessage(ws, event.data)
    }
    ws.onclose = (event) => {
      if (socket !== ws) return
      socket = null
      connectionLost(event.code)
    }
    ws.onerror = () => {} // a close always follows
  }

  function handleMessage(ws, raw) {
    const message = parseMessage(raw)
    if (!message) {
      invalidCount += 1
      console.warn('GestureOS: ignored an invalid message from the agent')
      if (invalidCount >= MAX_INVALID_MESSAGES) {
        stopTimers()
        closeSocket()
        loseEngine()
        set({
          connection: 'incompatible',
          notice: 'The agent keeps sending messages this page cannot read. Update GestureOS.',
        })
      }
      return
    }
    invalidCount = 0
    const { type, data } = message

    if (type === 'connection_established') {
      if (data.protocol_version !== API_VERSION) {
        stopTimers()
        closeSocket()
        set({ connection: 'incompatible', notice: 'The agent uses a different message protocol. Update GestureOS.' })
        return
      }
      ws.send(JSON.stringify({ type: 'auth', data: { token: session.token } }))
    } else if (type === 'connection_status') {
      if (data.state === 'authenticated') {
        wasConnected = true
        attempts = 0
        set({ connection: 'connected', notice: '' })
        startHeartbeat(ws)
        loadModes()
        loadModeSettings()
      } else if (data.state === 'shutting_down') {
        set({ notice: 'The agent is shutting down.' })
      }
    } else if (type === 'error') {
      if (['invalid_token', 'auth_required'].includes(data.code)) {
        authRefused = true
        sessionEnded('The agent restarted, so the old pairing is no longer valid. Enter the new pairing code.')
      }
    } else if (type === 'engine_status') {
      engineVersion += 1
      setEngine(data)
    } else if (type === 'mode_changed') {
      set({
        activeMode: data.mode,
        modeNotice: MODE_ENDED[data.reason] ?? '',
        modes: state.modes ? state.modes.map((m) => ({ ...m, active: m.id === data.mode })) : state.modes,
      })
      if (data.mode === 'keyboard') loadModes()
    } else if (type === 'hand_detected') {
      set({ handPresent: true })
    } else if (type === 'hand_lost') {
      set({ handPresent: false })
    } else if (type === 'pong') {
      awaitingPong = false
    }
    emit(type, data)
  }

  function startHeartbeat(ws) {
    if (heartbeat) timers.clearInterval(heartbeat)
    awaitingPong = false
    heartbeat = timers.setInterval(() => {
      if (socket !== ws) return
      if (awaitingPong) {
        // The agent has not answered a whole interval: the connection is dead.
        socket = null
        ws.onmessage = ws.onclose = ws.onerror = null
        try {
          ws.close()
        } catch {
          // already closed
        }
        connectionLost(1006)
        return
      }
      awaitingPong = true
      try {
        ws.send(JSON.stringify({ type: 'ping' }))
      } catch {
        // the close handler deals with it
      }
    }, HEARTBEAT_MS)
  }

  function connectionLost(code) {
    stopTimers()
    if (userClosed || authRefused) return
    if (code === 4401) {
      sessionEnded('Your pairing ended. Enter the pairing code again.')
      return
    }
    loseEngine()
    const notice =
      code === 1008
        ? 'The agent refused this page. Open GestureOS at http://localhost:5173.'
        : state.notice === 'The agent is shutting down.'
          ? state.notice
          : ''
    set({ connection: wasConnected ? 'reconnecting' : 'offline', notice })
    scheduleRetry()
  }

  // --- what the page can ask for ---------------------------------------------------------------------------------
  function connect() {
    generation += 1
    userClosed = false
    wasConnected = false
    attempts = 0
    stopTimers()
    closeSocket()
    set({ ...INITIAL, connection: 'checking', notice: '' })
    attemptConnect()
  }

  function retryNow() {
    if (retryTimer) timers.clearTimeout(retryTimer)
    retryTimer = null
    generation += 1
    attemptConnect()
  }

  async function pair(code, { systemControl = false } = {}) {
    if (state.pairing) return
    const mine = generation
    set({ pairing: true, pairingError: '' })
    try {
      const body = { code: String(code).trim(), system_control: Boolean(systemControl) }
      const data = await request('POST', '/session', { body })
      if (mine !== generation) return
      saveSession({ token: data.session.token, systemControl: (data.session.scopes ?? []).includes('system') })
      wasConnected = false
      set({ pairing: false, notice: '' })
      openSocket()
    } catch (error) {
      if (mine !== generation) return
      if (error.code === 'unreachable') {
        set({ pairing: false, connection: wasConnected ? 'reconnecting' : 'offline' })
        scheduleRetry()
        return
      }
      let text = error.message
      if (error.code === 'system_control_disabled') {
        text = 'The agent was started without system control. Stop it and start it again with: python server.py --allow-system-control'
      } else if (error.status === 429) {
        text = `Too many wrong codes. Try again in ${error.retryAfter || 60} seconds.`
      } else if (error.status === 401) {
        text = 'That code is not right. Look at the terminal where the agent is running.'
      }
      set({ pairing: false, pairingError: text })
    }
  }

  // Runs start or stop. A new engine snapshot over the WebSocket beats the one in the answer,
  // because the WebSocket may already have told us the camera is running.
  async function control(path, action) {
    if (state.connection !== 'connected' || state.action) return
    const mine = generation
    const seen = engineVersion
    set({ action, actionError: '' })
    try {
      const data = await request('POST', path)
      if (mine !== generation) return
      if (seen === engineVersion) setEngine(data.engine)
      set({ action: '' })
    } catch (error) {
      if (mine !== generation) return
      if (error.status === 401) {
        sessionEnded('Your pairing ended. Enter the pairing code again.')
      } else if (error.code === 'unreachable') {
        set({ action: '', actionError: 'Can’t reach the agent.' })
      } else {
        set({ action: '', actionError: error.message })
      }
    }
  }

  const startTracking = () => {
    const engine = state.engine?.state
    if (engine === 'starting' || engine === 'running') return Promise.resolve()
    return control('/engine/start', 'starting')
  }

  const stopTracking = () => {
    const engine = state.engine?.state
    if (!engine || engine === 'stopped') return Promise.resolve()
    return control('/engine/stop', 'stopping')
  }

  // The person chose to disconnect: switch the camera off, end the session on the agent (which closes
  // its WebSocket and camera picture and cancels its tickets), forget it here, and ask for pairing again.
  async function disconnect() {
    generation += 1
    userClosed = true
    stopTimers()
    const running = ['starting', 'running'].includes(state.engine?.state)
    previewTicket = '' // the picture goes away at once
    set({ action: 'stopping', actionError: '' })
    let ended = true
    try {
      if (running) await request('POST', '/engine/stop').catch(() => {})
      await request('DELETE', '/session')
    } catch (error) {
      // 401 means the session is already gone, which is what we wanted
      ended = error.status === 401
    }
    closeSocket()
    saveSession(null)
    loseEngine()
    userClosed = false
    wasConnected = false
    set({
      modes: null,
      modeSettings: {},
      modeError: '',
      modeNotice: '',
      connection: 'unpaired',
      pairingError: '',
      notice: ended
        ? 'Disconnected. Enter the pairing code to connect again.'
        : 'Disconnected here, but the agent could not be reached to end the session. Restarting the agent ends it.',
    })
  }

  // --- modes ---------------------------------------------------------------------------------------------
  function modeProblem(error) {
    if (error.status === 401) {
      sessionEnded('Your pairing ended. Enter the pairing code again.')
      return null
    }
    return error.code === 'unreachable' ? 'Can’t reach the agent.' : error.message
  }

  async function loadModes() {
    if (!session) return
    const mine = generation
    try {
      const data = await request('GET', '/modes')
      if (mine !== generation) return
      set({ modes: data.modes, activeMode: data.active })
    } catch (error) {
      if (mine !== generation) return
      const text = modeProblem(error)
      if (text !== null) set({ modeError: text })
    }
  }

  async function loadModeSettings() {
    if (!session) return
    const mine = generation
    try {
      const data = await request('GET', '/modes/settings')
      if (mine !== generation) return
      set({ modeSettings: data.settings })
    } catch (error) {
      if (mine !== generation) return
      const text = modeProblem(error)
      if (text !== null) set({ modeError: text })
    }
  }

  // Switch to a mode. Only ids from the agent's own list are sent, so nothing else can be asked for.
  async function activateMode(id) {
    if (state.connection !== 'connected' || state.modeAction) return
    if (typeof id !== 'string' || !state.modes?.some((m) => m.id === id)) return
    const mine = generation
    set({ modeAction: id, modeError: '', modeNotice: '' })
    try {
      const data = await request('POST', `/modes/${encodeURIComponent(id)}/activate`)
      if (mine !== generation) return
      set({ modeAction: '', activeMode: data.engine?.mode ?? id })
      loadModes()
    } catch (error) {
      if (mine !== generation) return
      const text = modeProblem(error)
      if (text !== null) set({ modeAction: '', modeError: text })
    }
  }

  const returnToDraw = () => activateMode('draw')

  // Change a mode's settings. The agent checks them again and answers with what it kept.
  async function saveModeSettings(mode, values) {
    if (state.connection !== 'connected' || !state.modeSettings[mode]) return false
    const mine = generation
    set({ modeError: '' })
    try {
      const data = await request('PATCH', `/modes/${encodeURIComponent(mode)}/settings`, { body: values })
      if (mine !== generation) return false
      set({
        modeSettings: {
          ...state.modeSettings,
          [mode]: { ...state.modeSettings[mode], values: data.values },
        },
      })
      return true
    } catch (error) {
      if (mine !== generation) return false
      const text = modeProblem(error)
      if (text !== null) set({ modeError: text })
      return false
    }
  }

  // The page is going away (another page, or the tab closes): give the camera back.
  function release() {
    generation += 1
    userClosed = true
    stopTimers()
    if (session && ['starting', 'running'].includes(state.engine?.state)) {
      request('POST', '/engine/stop', { keepalive: true }).catch(() => {})
    }
    closeSocket()
    previewTicket = ''
    state = { ...INITIAL }
    emit('reset')
  }

  return {
    connect,
    retryNow,
    pair,
    startTracking,
    stopTracking,
    disconnect,
    release,
    refreshPreview,
    activateMode,
    returnToDraw,
    saveModeSettings,
    getSnapshot: () => state,
    subscribe(listener) {
      listeners.add(listener)
      return () => listeners.delete(listener)
    },
    on(type, handler) {
      if (!handlers.has(type)) handlers.set(type, new Set())
      handlers.get(type).add(handler)
      return () => handlers.get(type).delete(handler)
    },
  }
}
