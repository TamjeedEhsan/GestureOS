// Tests for lib/agentConnection.js. Run with:  npm test
// They use a fake agent (fetch and WebSocket) and a fake clock, so no browser or Python is needed.
import assert from 'node:assert/strict'
import { beforeEach, describe, it } from 'node:test'
import { AGENT_HTTP, createAgentConnection, parseMessage } from './agentConnection.js'

const flush = () => new Promise((resolve) => setTimeout(resolve, 0))
const settle = async () => {
  for (let i = 0; i < 6; i++) await flush()
}

class FakeSocket {
  static all = []
  constructor(url) {
    this.url = url
    this.sent = []
    this.closed = false
    FakeSocket.all.push(this)
  }
  send(text) {
    this.sent.push(JSON.parse(text))
  }
  close() {
    this.closed = true
  }
  // helpers for the test, playing the agent's part
  say(type, data = {}) {
    this.onmessage?.({ data: JSON.stringify({ type, timestamp: 1, data }) })
  }
  raw(text) {
    this.onmessage?.({ data: text })
  }
  drop(code = 1006) {
    this.onclose?.({ code })
  }
}

function fakeTimers() {
  const timers = { now: 0, pending: [], intervals: [] }
  timers.setTimeout = (fn, ms) => {
    const timer = { fn, at: timers.now + ms }
    timers.pending.push(timer)
    return timer
  }
  timers.clearTimeout = (timer) => {
    timers.pending = timers.pending.filter((t) => t !== timer)
  }
  timers.setInterval = (fn, ms) => {
    const timer = { fn, every: ms }
    timers.intervals.push(timer)
    return timer
  }
  timers.clearInterval = (timer) => {
    timers.intervals = timers.intervals.filter((t) => t !== timer)
  }
  timers.advance = async (ms) => {
    timers.now += ms
    const due = timers.pending.filter((t) => t.at <= timers.now)
    timers.pending = timers.pending.filter((t) => t.at > timers.now)
    due.forEach((t) => t.fn())
    await settle()
  }
  timers.tick = async () => {
    timers.intervals.forEach((t) => t.fn())
    await settle()
  }
  return timers
}

const MODES = [
  { id: 'draw', name: 'Draw', requires_system_control: false, available: true, unavailable_reason: '', gestures: [], has_settings: false },
  { id: 'keyboard', name: 'Keyboard', requires_system_control: false, available: true, unavailable_reason: '', gestures: [], has_settings: false },
  { id: 'mouse', name: 'Mouse', requires_system_control: true, available: true, unavailable_reason: '', gestures: [], has_settings: true },
  { id: 'volume', name: 'Volume', requires_system_control: true, available: false, unavailable_reason: 'Only works on Windows.', gestures: [], has_settings: true },
]
const MODE_SETTINGS = {
  mouse: {
    fields: [{ name: 'sensitivity', label: 'Sensitivity', min: 0.5, max: 2, step: 0.1, default: 1, unit: '', description: '' }],
    values: { sensitivity: 1 },
  },
}

// A pretend agent. agent.up = false makes every request fail like a closed port.
function fakeAgent() {
  const agent = { up: true, apiVersion: 1, calls: [], engine: 'stopped', codeOk: true, sessionOk: true, mode: 'draw' }
  const engineBody = () => ({ state: agent.engine, mode: 'draw', error: null, hand_present: false })
  agent.fetch = async (url, options = {}) => {
    const path = url.replace(AGENT_HTTP, '')
    agent.calls.push({ method: options.method ?? 'GET', path, headers: options.headers, keepalive: options.keepalive })
    if (!agent.up) throw new TypeError('Failed to fetch')
    const reply = (status, body, headers = {}) => ({
      ok: status < 400,
      status,
      headers: { get: (name) => headers[name.toLowerCase()] ?? null },
      json: async () => {
        if (body === undefined) throw new Error('no body')
        return body
      },
    })
    if (path === '/health') return reply(200, { status: 'ok', service: 'gestureos-agent', api_version: agent.apiVersion })
    if (path === '/api/v1/session' && options.method === 'DELETE') {
      if (agent.deleteFails) throw new TypeError('Failed to fetch')
      agent.sessionOk = false
      return reply(204, undefined)
    }
    if (path === '/api/v1/session') {
      if (agent.codeStatus) {
        return reply(agent.codeStatus, { error: { code: 'x', message: 'no' } }, agent.codeStatus === 429 ? { 'retry-after': '42' } : {})
      }
      agent.sessionOk = true
      agent.pairBody = JSON.parse(options.body)
      if (agent.pairBody.system_control && agent.systemControlDisabled) {
        return reply(403, { error: { code: 'system_control_disabled', message: 'off' } })
      }
      const scopes = agent.pairBody.system_control ? ['basic', 'system'] : ['basic']
      return reply(201, { session: { token: 'TOKEN', scopes } })
    }
    if (!agent.sessionOk) return reply(401, { error: { code: 'unauthorized', message: 'Missing or invalid session token.' } })
    if (path === '/api/v1/engine/start') {
      if (agent.startError) return reply(409, { error: { code: 'engine_stopping', message: 'Tracking is still stopping.' } })
      agent.engine = 'starting'
      return reply(202, { changed: true, engine: engineBody() })
    }
    if (path === '/api/v1/modes' && (options.method ?? 'GET') === 'GET') {
      return reply(200, { active: agent.mode, modes: MODES.map((m) => ({ ...m, active: m.id === agent.mode })) })
    }
    if (path === '/api/v1/modes/settings') return reply(200, { settings: structuredClone(MODE_SETTINGS) })
    let match = path.match(/^\/api\/v1\/modes\/([a-z]+)\/activate$/)
    if (match) {
      if (agent.modeError) return reply(agent.modeError.status, { error: agent.modeError.body })
      agent.mode = match[1]
      return reply(200, { changed: true, engine: { ...engineBody(), mode: agent.mode } })
    }
    match = path.match(/^\/api\/v1\/modes\/([a-z]+)\/settings$/)
    if (match) {
      if (agent.settingsError) return reply(422, { error: agent.settingsError })
      agent.patches = [...(agent.patches ?? []), [match[1], JSON.parse(options.body)]]
      return reply(200, { mode: match[1], values: { ...MODE_SETTINGS[match[1]].values, ...JSON.parse(options.body) } })
    }
    if (path === '/api/v1/preview/ticket') {
      if (agent.ticketStatus) return reply(agent.ticketStatus, { error: { code: 'x', message: 'no' } })
      agent.tickets = (agent.tickets ?? 0) + 1
      return reply(200, { ticket: `T${agent.tickets}`, expires_in: 30 })
    }
    if (path === '/api/v1/engine/stop') {
      agent.engine = 'stopped'
      return reply(200, { changed: true, engine: engineBody() })
    }
    return reply(404, { error: { code: 'not_found', message: 'nope' } })
  }
  return agent
}

function setup({ session } = {}) {
  FakeSocket.all = []
  const agent = fakeAgent()
  const timers = fakeTimers()
  const store = new Map(session ? [['gestureos.session', JSON.stringify(session)]] : [])
  const storage = {
    getItem: (key) => store.get(key) ?? null,
    setItem: (key, value) => store.set(key, value),
    removeItem: (key) => store.delete(key),
  }
  const connection = createAgentConnection({ fetchFn: agent.fetch, WebSocketImpl: FakeSocket, storage, timers })
  const changes = []
  connection.subscribe(() => changes.push(connection.getSnapshot()))
  const socket = () => FakeSocket.all.at(-1)
  const snapshot = () => connection.getSnapshot()
  // plays the agent's side of a normal sign-in
  const signIn = async () => {
    socket().say('connection_established', { connection_id: 'abc', protocol_version: 1, auth_timeout_seconds: 5 })
    socket().say('connection_status', { state: 'authenticated', scopes: ['basic'] })
    socket().say('engine_status', { state: agent.engine, mode: 'draw', error: null, hand_present: false })
    await settle()
  }
  return { agent, timers, store, connection, changes, socket, snapshot, signIn }
}

const SESSION = { token: 'TOKEN' }
const landmarks = (extra = {}) => ({
  hands: [{ hand_id: 0, landmarks: Array.from({ length: 21 }, () => [0.5, 0.5]), fingers: [0, 1, 0, 0, 0] }],
  mode: 'draw',
  state: { pose: 'pen', pen: true },
  frame: { width: 1280, height: 720 },
  ...extra,
})

describe('finding the agent', () => {
  it('says offline when the agent is not running, keeps trying, and finds it when it starts', async () => {
    const t = setup()
    t.agent.up = false
    t.connection.connect()
    assert.equal(t.snapshot().connection, 'checking')
    await settle()
    assert.equal(t.snapshot().connection, 'offline')

    t.agent.up = true // the person starts the agent
    await t.timers.advance(1000)
    assert.equal(t.snapshot().connection, 'unpaired')
  })

  it('refuses an agent with a different API version', async () => {
    const t = setup()
    t.agent.apiVersion = 2
    t.connection.connect()
    await settle()
    assert.equal(t.snapshot().connection, 'incompatible')
    assert.match(t.snapshot().notice, /version 2/)
  })

  it('refuses an agent that uses a different message protocol', async () => {
    const t = setup({ session: SESSION })
    t.connection.connect()
    await settle()
    t.socket().say('connection_established', { protocol_version: 9 })
    assert.equal(t.snapshot().connection, 'incompatible')
    assert.equal(t.socket().sent.length, 0) // the token was never sent
  })
})

describe('pairing', () => {
  it('asks for a code when there is no session, then connects with it and remembers it', async () => {
    const t = setup()
    t.connection.connect()
    await settle()
    assert.equal(t.snapshot().connection, 'unpaired')

    await t.connection.pair(' abcd-2345 ')
    assert.deepEqual(JSON.parse(t.store.get('gestureos.session')), { ...SESSION, systemControl: false })
    assert.equal(t.agent.pairBody.system_control, false)
    assert.equal(t.snapshot().connection, 'connecting')
    t.socket().say('connection_established', { protocol_version: 1 })
    assert.deepEqual(t.socket().sent[0], { type: 'auth', data: { token: 'TOKEN' } })
    t.socket().say('connection_status', { state: 'authenticated' })
    assert.equal(t.snapshot().connection, 'connected')
    const pairCall = t.agent.calls.find((c) => c.path === '/api/v1/session')
    assert.equal(pairCall.method, 'POST')
  })

  it('explains a wrong code and a lockout', async () => {
    const t = setup()
    t.connection.connect()
    await settle()
    t.agent.codeStatus = 401
    await t.connection.pair('WRONG')
    assert.equal(t.snapshot().connection, 'unpaired')
    assert.match(t.snapshot().pairingError, /not right/)
    t.agent.codeStatus = 429
    await t.connection.pair('WRONG')
    assert.match(t.snapshot().pairingError, /42 seconds/)
    assert.equal(t.snapshot().pairing, false)
  })

  it('uses a saved session without asking again', async () => {
    const t = setup({ session: SESSION })
    t.connection.connect()
    await settle()
    assert.equal(t.snapshot().connection, 'connecting')
    assert.equal(t.socket().url, 'ws://127.0.0.1:8000/api/v1/ws')
  })

  it('asks again when the agent no longer knows the saved session (it was restarted)', async () => {
    const t = setup({ session: SESSION })
    t.connection.connect()
    await settle()
    t.socket().say('connection_established', { protocol_version: 1 })
    t.socket().say('error', { code: 'invalid_token', message: 'no', recoverable: false })
    assert.equal(t.snapshot().connection, 'unpaired')
    assert.match(t.snapshot().notice, /restarted/)
    assert.equal(t.store.has('gestureos.session'), false)
    t.socket().drop(4401) // the close that follows must not start a reconnect loop
    await t.timers.advance(10000)
    assert.equal(FakeSocket.all.length, 1)
  })
})

describe('tracking', () => {
  async function connected() {
    const t = setup({ session: SESSION })
    t.connection.connect()
    await settle()
    await t.signIn()
    assert.equal(t.snapshot().connection, 'connected')
    return t
  }

  it('starts and stops tracking and follows the agent’s status', async () => {
    const t = await connected()
    assert.equal(t.snapshot().previewUrl, '')

    const starting = t.connection.startTracking()
    assert.equal(t.snapshot().action, 'starting')
    await starting
    assert.equal(t.snapshot().engine.state, 'starting')
    assert.equal(t.snapshot().action, '')
    const request = t.agent.calls.find((c) => c.path === '/api/v1/engine/start')
    assert.equal(request.headers.Authorization, 'Bearer TOKEN')

    t.socket().say('engine_status', { state: 'running', mode: 'draw', error: null, hand_present: false })
    assert.equal(t.snapshot().engine.state, 'running')
    await settle()
    assert.equal(t.snapshot().previewUrl, 'http://127.0.0.1:8000/api/v1/preview?ticket=T1')
    const ticket = t.agent.calls.find((c) => c.path === '/api/v1/preview/ticket')
    assert.equal(ticket.method, 'POST')
    assert.equal(ticket.headers.Authorization, 'Bearer TOKEN')

    await t.connection.stopTracking()
    assert.equal(t.snapshot().engine.state, 'stopped')
    assert.equal(t.snapshot().previewUrl, '')
  })

  it('does not send a second start while one is on its way or the camera is already on', async () => {
    const t = await connected()
    const first = t.connection.startTracking()
    t.connection.startTracking()
    t.connection.startTracking()
    await first
    await t.connection.startTracking() // already starting
    assert.equal(t.agent.calls.filter((c) => c.path === '/api/v1/engine/start').length, 1)
  })

  it('keeps the newer status from the WebSocket when the answer to start arrives late', async () => {
    const t = await connected()
    const starting = t.connection.startTracking()
    t.socket().say('engine_status', { state: 'running', mode: 'draw', error: null, hand_present: false })
    await starting
    assert.equal(t.snapshot().engine.state, 'running')
  })

  it('shows the reason when starting fails', async () => {
    const t = await connected()
    t.agent.startError = true
    await t.connection.startTracking()
    assert.equal(t.snapshot().actionError, 'Tracking is still stopping.')
    assert.equal(t.snapshot().action, '')
    assert.equal(t.snapshot().connection, 'connected')
  })

  it('shows a camera failure from the agent and lets the person try again', async () => {
    const t = await connected()
    await t.connection.startTracking()
    t.socket().say('engine_status', {
      state: 'error',
      error: { code: 'camera_unavailable', message: 'Could not open the camera. Is another program using it?' },
    })
    assert.equal(t.snapshot().engine.state, 'error')
    assert.match(t.snapshot().engine.error.message, /Could not open the camera/)
    t.agent.engine = 'stopped'
    await t.connection.startTracking() // allowed from the error state
    assert.equal(t.agent.calls.filter((c) => c.path === '/api/v1/engine/start').length, 2)
  })

  it('goes back to asking for the code if the session was ended while it was running', async () => {
    const t = await connected()
    t.agent.sessionOk = false
    await t.connection.startTracking()
    assert.equal(t.snapshot().connection, 'unpaired')
  })

  it('tracks whether a hand is visible', async () => {
    const t = await connected()
    await t.connection.startTracking()
    t.socket().say('engine_status', { state: 'running', hand_present: false })
    assert.equal(t.snapshot().handPresent, false)
    t.socket().say('hand_detected', { hand_id: 0 })
    assert.equal(t.snapshot().handPresent, true)
    t.socket().say('hand_lost', { hand_id: 0 })
    assert.equal(t.snapshot().handPresent, false)
    t.socket().say('hand_detected', { hand_id: 0 })
    t.socket().say('engine_status', { state: 'stopped' })
    assert.equal(t.snapshot().handPresent, false)
  })

  it('a page that joins late learns about a visible hand from the status', async () => {
    const t = await connected()
    t.socket().say('engine_status', { state: 'running', hand_present: true })
    assert.equal(t.snapshot().handPresent, true)
  })
})

describe('busy messages', () => {
  it('hand_landmarks and drawing events reach handlers without touching the page state', async () => {
    const t = setup({ session: SESSION })
    t.connection.connect()
    await settle()
    await t.signIn()
    const seen = []
    t.connection.on('hand_landmarks', (data) => seen.push(['landmarks', data.frame.width]))
    t.connection.on('drawing_event', (data) => seen.push([data.event]))
    const before = t.changes.length
    for (let i = 0; i < 100; i++) t.socket().say('hand_landmarks', landmarks())
    t.socket().say('drawing_event', { event: 'pen_down', point: [0.1, 0.2] })
    assert.equal(seen.length, 101)
    assert.deepEqual(seen.at(-1), ['pen_down'])
    assert.equal(t.changes.length, before) // React would not have rendered once
  })

  it('a broken handler cannot break the connection', async () => {
    const t = setup({ session: SESSION })
    t.connection.connect()
    await settle()
    await t.signIn()
    let calls = 0
    t.connection.on('hand_landmarks', () => {
      calls += 1
      throw new Error('boom')
    })
    const originalError = console.error
    console.error = () => {}
    t.socket().say('hand_landmarks', landmarks())
    t.socket().say('hand_landmarks', landmarks())
    console.error = originalError
    assert.equal(calls, 2)
    assert.equal(t.snapshot().connection, 'connected')
  })

  it('handlers can be removed', async () => {
    const t = setup({ session: SESSION })
    t.connection.connect()
    await settle()
    await t.signIn()
    let calls = 0
    const remove = t.connection.on('hand_lost', () => (calls += 1))
    t.socket().say('hand_lost', { hand_id: 0 })
    remove()
    t.socket().say('hand_lost', { hand_id: 0 })
    assert.equal(calls, 1)
  })
})

describe('bad messages', () => {
  it('parseMessage accepts good messages and rejects bad ones', () => {
    const good = JSON.stringify({ type: 'hand_lost', timestamp: 5, data: { hand_id: 0 } })
    assert.equal(parseMessage(good).type, 'hand_lost')
    const unknown = JSON.stringify({ type: 'something_new', timestamp: 5, data: {} })
    assert.equal(parseMessage(unknown).type, 'something_new') // newer agents may add types
    for (const bad of [
      'not json',
      '[]',
      'null',
      '{"type":5,"timestamp":1,"data":{}}',
      '{"type":"x","data":{}}',
      '{"type":"x","timestamp":1}',
      '{"type":"hand_landmarks","timestamp":1,"data":{"hands":[{"landmarks":[[0,0]]}],"frame":{"width":1,"height":1}}}',
      '{"type":"hand_landmarks","timestamp":1,"data":{"hands":[],"frame":{"width":1,"height":1}}}',
      '{"type":"drawing_event","timestamp":1,"data":{"event":"explode"}}',
      '{"type":"drawing_event","timestamp":1,"data":{"event":"pen_down","point":["a","b"]}}',
      '{"type":"engine_status","timestamp":1,"data":{"state":5}}',
    ]) {
      assert.equal(parseMessage(bad), null, bad)
    }
  })

  it('ignores invalid messages without crashing, and gives up on an agent that only sends nonsense', async () => {
    const t = setup({ session: SESSION })
    t.connection.connect()
    await settle()
    await t.signIn()
    const originalWarn = console.warn
    console.warn = () => {}
    let drawn = 0
    t.connection.on('hand_landmarks', () => (drawn += 1))
    t.socket().raw('garbage')
    t.socket().say('hand_landmarks', { hands: [] })
    t.socket().say('hand_landmarks', landmarks())
    assert.equal(drawn, 1)
    assert.equal(t.snapshot().connection, 'connected')
    for (let i = 0; i < 25; i++) t.socket().raw('garbage')
    console.warn = originalWarn
    assert.equal(t.snapshot().connection, 'incompatible')
  })
})

describe('losing the connection', () => {
  async function running() {
    const t = setup({ session: SESSION })
    t.connection.connect()
    await settle()
    await t.signIn()
    await t.connection.startTracking()
    t.socket().say('engine_status', { state: 'running', hand_present: true })
    return t
  }

  it('reconnects by itself after an unexpected disconnect and tells the page to reset', async () => {
    const t = await running()
    let resets = 0
    t.connection.on('reset', () => (resets += 1))
    t.socket().drop(1006)
    assert.equal(t.snapshot().connection, 'reconnecting')
    assert.equal(t.snapshot().engine, null)
    assert.equal(t.snapshot().handPresent, false)
    assert.equal(t.snapshot().previewUrl, '')
    assert.equal(resets, 1)

    await t.timers.advance(1000)
    assert.equal(FakeSocket.all.length, 2)
    await t.signIn()
    assert.equal(t.snapshot().connection, 'connected')
  })

  it('keeps trying, slower each time, while the agent is down', async () => {
    const t = await running()
    t.agent.up = false
    t.socket().drop(1006)
    await t.timers.advance(1000) // 1st try fails
    await t.timers.advance(2000) // 2nd
    await t.timers.advance(4000) // 3rd
    assert.equal(t.snapshot().connection, 'reconnecting')
    const healthChecks = t.agent.calls.filter((c) => c.path === '/health').length
    assert.equal(healthChecks, 4) // the first one and three retries
    t.agent.up = true
    await t.timers.advance(5000)
    assert.equal(FakeSocket.all.length, 2)
  })

  it('Try now does not wait for the timer', async () => {
    const t = await running()
    t.socket().drop(1006)
    t.connection.retryNow()
    await settle()
    assert.equal(FakeSocket.all.length, 2)
  })

  it('says why when the agent is shutting down', async () => {
    const t = await running()
    t.socket().say('connection_status', { state: 'shutting_down' })
    t.socket().drop(1001)
    assert.equal(t.snapshot().connection, 'reconnecting')
    assert.match(t.snapshot().notice, /shutting down/)
  })

  it('notices a dead connection that never closes (heartbeat)', async () => {
    const t = await running()
    await t.timers.tick() // sends a ping
    assert.deepEqual(t.socket().sent.at(-1), { type: 'ping' })
    t.socket().say('pong', { id: null, server_time: 1 })
    await t.timers.tick() // a second ping, answered too
    t.socket().say('pong', { id: null, server_time: 2 })
    await t.timers.tick() // a third ping, no answer
    await t.timers.tick() // so the connection is declared dead
    assert.equal(t.snapshot().connection, 'reconnecting')
    await t.timers.advance(1000)
    assert.equal(FakeSocket.all.length, 2)
  })

  it('a closed session (4401) means pair again, not reconnect', async () => {
    const t = await running()
    t.socket().drop(4401)
    assert.equal(t.snapshot().connection, 'unpaired')
    await t.timers.advance(10000)
    assert.equal(FakeSocket.all.length, 1)
  })

  it('explains a refused origin', async () => {
    const t = await running()
    t.socket().drop(1008)
    assert.match(t.snapshot().notice, /localhost:5173/)
  })
})


async function runningCamera() {
  const t = setup({ session: SESSION })
  t.connection.connect()
  await settle()
  await t.signIn()
  await t.connection.startTracking()
  t.socket().say('engine_status', { state: 'running', mode: 'draw', error: null, hand_present: false })
  await settle()
  return t
}

describe('camera picture tickets', () => {
  it('the picture address holds a ticket, never the session token', async () => {
    const t = await runningCamera()
    const url = t.snapshot().previewUrl
    assert.match(url, /\?ticket=T1$/)
    assert.equal(url.includes('TOKEN'), false)
    assert.equal(url.includes('key='), false)
  })

  it('refreshPreview gets a new ticket, so the address changes and the picture reloads', async () => {
    const t = await runningCamera()
    await t.connection.refreshPreview()
    assert.match(t.snapshot().previewUrl, /ticket=T2$/)
  })

  it('every time the camera comes on it asks for its own ticket', async () => {
    const t = await runningCamera()
    await t.connection.stopTracking()
    assert.equal(t.snapshot().previewUrl, '')
    t.socket().say('engine_status', { state: 'stopped', mode: 'draw', error: null, hand_present: false })
    t.socket().say('engine_status', { state: 'running', mode: 'draw', error: null, hand_present: false })
    await settle()
    assert.match(t.snapshot().previewUrl, /ticket=T2$/)
  })

  it('does not ask while the camera is off or two asks at once', async () => {
    const t = setup({ session: SESSION })
    t.connection.connect()
    await settle()
    await t.signIn()
    await t.connection.refreshPreview()
    assert.equal(t.agent.tickets ?? 0, 0)
    t.socket().say('engine_status', { state: 'running', mode: 'draw', error: null, hand_present: false })
    await Promise.all([t.connection.refreshPreview(), t.connection.refreshPreview()])
    await settle()
    assert.equal(t.agent.tickets, 1)
  })

  it('reports a failed ticket request and recovers on the next try', async () => {
    const t = setup({ session: SESSION })
    t.agent.ticketStatus = 500
    t.connection.connect()
    await settle()
    await t.signIn()
    t.socket().say('engine_status', { state: 'running', mode: 'draw', error: null, hand_present: false })
    await settle()
    assert.equal(t.snapshot().previewUrl, '')
    assert.equal(t.snapshot().previewError, true)
    t.agent.ticketStatus = 0
    await t.connection.refreshPreview()
    assert.equal(t.snapshot().previewError, false)
    assert.match(t.snapshot().previewUrl, /ticket=T1$/)
  })

  it('a refused ticket (401) means the pairing ended', async () => {
    const t = await runningCamera()
    t.agent.ticketStatus = 401
    await t.connection.refreshPreview()
    assert.equal(t.snapshot().connection, 'unpaired')
    assert.equal(t.snapshot().previewUrl, '')
  })

  it('a used ticket is never offered again when the camera restarts', async () => {
    const t = await runningCamera()
    t.socket().say('engine_status', { state: 'stopped', mode: 'draw', error: null, hand_present: false })
    t.socket().say('engine_status', { state: 'running', mode: 'draw', error: null, hand_present: false })
    assert.equal(t.snapshot().previewUrl, '') // nothing until the new ticket arrives
    await settle()
    assert.match(t.snapshot().previewUrl, /ticket=T2$/)
  })

  it('an old ticket does not outlive the camera', async () => {
    const t = await runningCamera()
    t.socket().say('engine_status', { state: 'stopped', mode: 'draw', error: null, hand_present: false })
    assert.equal(t.snapshot().previewUrl, '')
  })
})

describe('leaving', () => {
  it('disconnect switches the camera off, ends the session, closes the socket and asks for pairing again', async () => {
    const t = setup({ session: SESSION })
    t.connection.connect()
    await settle()
    await t.signIn()
    await t.connection.startTracking()
    t.socket().say('engine_status', { state: 'running', hand_present: false })
    await settle()
    assert.ok(t.snapshot().previewUrl)
    const socket = t.socket()
    await t.connection.disconnect()
    assert.equal(t.snapshot().connection, 'unpaired')
    assert.match(t.snapshot().notice, /pairing code/)
    assert.equal(t.snapshot().engine, null)
    assert.equal(t.snapshot().previewUrl, '')
    assert.ok(t.agent.calls.some((c) => c.path === '/api/v1/engine/stop'))
    assert.ok(t.agent.calls.some((c) => c.path === '/api/v1/session' && c.method === 'DELETE' && c.headers.Authorization === 'Bearer TOKEN'))
    assert.equal(socket.closed, true)
    assert.equal(t.store.has('gestureos.session'), false) // forgotten: a reload must not sign in again
    await t.timers.advance(20000)
    assert.equal(FakeSocket.all.length, 1) // no reconnect

    // pairing is needed again, and then everything works as before
    await t.connection.pair('ABCD-2345')
    await settle()
    assert.equal(FakeSocket.all.length, 2)
    await t.signIn()
    assert.equal(t.snapshot().connection, 'connected')

    // and a lost connection after that is retried as usual
    t.socket().drop(1006)
    assert.equal(t.snapshot().connection, 'reconnecting')
    await t.timers.advance(1000)
    assert.ok(FakeSocket.all.length >= 3)
  })

  it('disconnect drops the picture before it waits for the agent', async () => {
    const t = await runningCamera()
    assert.ok(t.snapshot().previewUrl)
    const pending = t.connection.disconnect()
    assert.equal(t.snapshot().previewUrl, '')
    await pending
  })

  it('disconnect still forgets the session when the agent cannot be reached, and says so', async () => {
    const t = await runningCamera()
    t.agent.deleteFails = true
    await t.connection.disconnect()
    assert.equal(t.snapshot().connection, 'unpaired')
    assert.equal(t.store.has('gestureos.session'), false)
    assert.match(t.snapshot().notice, /could not be reached/)
  })

  it('release (leaving the page) stops a running camera even as the page closes', async () => {
    const t = setup({ session: SESSION })
    t.connection.connect()
    await settle()
    await t.signIn()
    await t.connection.startTracking()
    t.socket().say('engine_status', { state: 'running', hand_present: false })
    const socket = t.socket()
    t.connection.release()
    const stop = t.agent.calls.find((c) => c.path === '/api/v1/engine/stop')
    assert.ok(stop)
    assert.equal(stop.keepalive, true) // still sent while the tab is closing
    assert.equal(socket.closed, true)
    await t.timers.advance(20000)
    assert.equal(FakeSocket.all.length, 1)
  })

  it('release does not touch the camera when it is off, and the page can connect again after it', async () => {
    const t = setup({ session: SESSION })
    t.connection.connect()
    await settle()
    await t.signIn()
    t.connection.release()
    assert.equal(t.agent.calls.some((c) => c.path === '/api/v1/engine/stop'), false)
    t.connection.connect() // React development mode sets the page up twice
    await settle()
    assert.equal(t.snapshot().connection, 'connecting')
  })

  it('answers to requests from before a restart are ignored', async () => {
    const t = setup()
    t.connection.connect()
    t.connection.release() // cleaned up before the first answer arrives
    t.connection.connect()
    await settle()
    assert.equal(t.snapshot().connection, 'unpaired')
    assert.equal(FakeSocket.all.length, 0)
  })
})

beforeEach(() => {
  FakeSocket.all = []
})

describe('modes', () => {
  async function connected(options) {
    const t = setup()
    t.agent.up = true
    t.connection.connect()
    await settle()
    await t.connection.pair('ABCD-2345', options)
    t.socket().say('connection_established', { protocol_version: 1 })
    t.socket().say('connection_status', { state: 'authenticated' })
    await settle()
    return t
  }

  it('asks for system control only when the person opted in, and remembers the answer', async () => {
    const t = await connected({ systemControl: true })
    assert.equal(t.agent.pairBody.system_control, true)
    assert.equal(t.snapshot().systemControl, true)
  })

  it('explains when the agent was started without system control', async () => {
    const t = setup()
    t.agent.systemControlDisabled = true
    t.connection.connect()
    await settle()
    await t.connection.pair('ABCD-2345', { systemControl: true })
    assert.match(t.snapshot().pairingError, /--allow-system-control/)
    assert.equal(t.snapshot().connection, 'unpaired')
  })

  it('loads the modes and their settings once connected', async () => {
    const t = await connected()
    const snap = t.snapshot()
    assert.deepEqual(snap.modes.map((m) => m.id), ['draw', 'keyboard', 'mouse', 'volume'])
    assert.equal(snap.activeMode, 'draw')
    assert.equal(snap.modeSettings.mouse.values.sensitivity, 1)
  })

  it('activates a mode from the agent list and refuses ids it was not given', async () => {
    const t = await connected({ systemControl: true })
    await t.connection.activateMode('mouse')
    assert.equal(t.snapshot().activeMode, 'mouse')
    const before = t.agent.calls.length
    await t.connection.activateMode('rm -rf')
    await t.connection.activateMode('../session')
    assert.equal(t.agent.calls.length, before)
  })

  it('shows why a mode could not start', async () => {
    const t = await connected({ systemControl: true })
    t.agent.modeError = { status: 503, body: { code: 'mode_unavailable', message: 'Volume only works on Windows.' } }
    await t.connection.activateMode('volume')
    assert.equal(t.snapshot().modeError, 'Volume only works on Windows.')
    assert.equal(t.snapshot().activeMode, 'draw')
    assert.equal(t.snapshot().modeAction, '')
  })

  it('follows mode_changed from the agent and explains an emergency stop', async () => {
    const t = await connected({ systemControl: true })
    await t.connection.activateMode('mouse')
    t.socket().say('mode_changed', { mode: 'draw', previous: 'mouse', armed: false, reason: 'emergency_stop' })
    const snap = t.snapshot()
    assert.equal(snap.activeMode, 'draw')
    assert.match(snap.modeNotice, /Emergency stop/)
    assert.equal(snap.modes.find((m) => m.id === 'mouse').active, false)
  })

  it('keeps the settings the agent answered with', async () => {
    const t = await connected({ systemControl: true })
    await t.connection.saveModeSettings('mouse', { sensitivity: 1.5 })
    assert.deepEqual(t.agent.patches, [['mouse', { sensitivity: 1.5 }]])
    assert.equal(t.snapshot().modeSettings.mouse.values.sensitivity, 1.5)
  })

  it('keeps the old settings and shows the problem when the agent refuses a change', async () => {
    const t = await connected({ systemControl: true })
    t.agent.settingsError = { code: 'validation_error', message: 'The settings are not valid.' }
    const ok = await t.connection.saveModeSettings('mouse', { sensitivity: 9 })
    assert.equal(ok, false)
    assert.equal(t.snapshot().modeSettings.mouse.values.sensitivity, 1)
    assert.equal(t.snapshot().modeError, 'The settings are not valid.')
  })

  it('forgets the modes when the session ends', async () => {
    const t = await connected({ systemControl: true })
    await t.connection.disconnect()
    assert.equal(t.snapshot().modes, null)
    assert.equal(t.snapshot().activeMode, 'draw')
  })
})
