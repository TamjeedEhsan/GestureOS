import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import { formatValue, liveSummary, modeStatus } from './modeView.js'

const mouse = { id: 'mouse', active: false, available: true, requires_system_control: true, unavailable_reason: '' }

describe('modeStatus', () => {
  it('is active when the agent says so', () => {
    assert.equal(modeStatus({ ...mouse, active: true }, { systemControl: true, cameraOn: true }).status, 'active')
  })
  it('asks for permission before anything else when pairing had no system control', () => {
    const s = modeStatus({ ...mouse, available: false, unavailable_reason: 'x' }, { systemControl: false, cameraOn: true })
    assert.equal(s.status, 'needs-permission')
  })
  it('shows the agent reason when the computer cannot do the mode', () => {
    const s = modeStatus({ ...mouse, available: false, unavailable_reason: 'Only on Windows.' }, { systemControl: true, cameraOn: true })
    assert.deepEqual(s, { status: 'unavailable', reason: 'Only on Windows.' })
  })
  it('waits for the camera, and draw needs no permission', () => {
    assert.equal(modeStatus(mouse, { systemControl: true, cameraOn: false }).status, 'busy')
    const draw = { id: 'draw', active: false, available: true, requires_system_control: false }
    assert.equal(modeStatus(draw, { systemControl: false, cameraOn: true }).status, 'ready')
  })
})

describe('liveSummary', () => {
  it('says nothing in draw mode or without state', () => {
    assert.equal(liveSummary('draw', { pose: 'pen' }), null)
    assert.equal(liveSummary('mouse', null), null)
  })
  it('shows the emergency fist first, with its progress', () => {
    const s = liveSummary('mouse', { emergency_progress: 0.5, settling: 1, dragging: true })
    assert.equal(s.tone, 'alert')
    assert.equal(s.progress, 0.5)
  })
  it('shows the keyboard exit fist', () => {
    assert.equal(liveSummary('keyboard', { exit_progress: 0.3 }).tone, 'alert')
  })
  it('shows a problem the agent reports, shortened', () => {
    const s = liveSummary('mouse', { error: 'x'.repeat(500) })
    assert.equal(s.tone, 'alert')
    assert.ok(s.text.startsWith('Problem: ') && s.text.length < 140)
  })
  it('shows the settle countdown before the mode starts', () => {
    assert.match(liveSummary('volume', { settling: 1.2 }).text, /Get ready/)
  })
  it('describes each system mode', () => {
    assert.equal(liveSummary('mouse', { dragging: true }).text, 'Dragging')
    assert.equal(liveSummary('volume', { level: 0.42, muted: true }).text, 'Volume 42% (muted)')
    assert.equal(liveSummary('zoom', { level: 0.5, locked: true }).text, 'Zoom 50% locked')
    assert.equal(liveSummary('media', { message: 'Paused' }).text, 'Paused')
    assert.equal(liveSummary('volume', { mute_progress: 0.4 }).progress, 0.4)
  })
  it('keeps numbers it cannot trust inside 0 to 100%', () => {
    assert.equal(liveSummary('volume', { level: 7 }).text, 'Volume 100%')
    assert.equal(liveSummary('volume', { level: 'x' }).text, 'Volume 0%')
  })
})

describe('formatValue', () => {
  it('shows whole numbers for whole steps and one decimal otherwise', () => {
    assert.equal(formatValue({ step: 1, unit: 'points/s' }, 35), '35 points/s')
    assert.equal(formatValue({ step: 0.1, unit: '' }, 1.5), '1.5')
  })
})
