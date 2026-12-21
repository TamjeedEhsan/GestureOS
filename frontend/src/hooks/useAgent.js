import { useEffect, useState, useSyncExternalStore } from 'react'
import { createAgentConnection } from '../lib/agentConnection.js'

// Connects this page to the GestureOS agent for as long as the Studio is open.
// All the networking lives in lib/agentConnection.js; this hook only joins it to React.
//
// The page re-renders when something meaningful changes (connected, camera on or off, hand
// appeared or lost). Camera messages arrive about 30 times a second and never reach React:
// they go to handlers added with agent.on(type, handler).
//
// enabled: false keeps the page from connecting (and from switching on the camera) at all.
//
// Returns the state of the connection (see agentConnection.js) plus:
//   pair(code, { systemControl }), activateMode(id), returnToDraw(), saveModeSettings(mode, values), startTracking(), stopTracking(), disconnect(), connect(), retryNow(), on(type, handler)
export function useAgent({ enabled = true } = {}) {
  const [agent] = useState(createAgentConnection)
  const state = useSyncExternalStore(agent.subscribe, agent.getSnapshot)

  useEffect(() => {
    if (!enabled) return undefined
    agent.connect()
    // pagehide also covers closing the tab, where React does not get to clean up
    window.addEventListener('pagehide', agent.release)
    return () => {
      window.removeEventListener('pagehide', agent.release)
      agent.release() // gives the camera back
    }
  }, [agent, enabled])

  return {
    ...state,
    pair: agent.pair,
    startTracking: agent.startTracking,
    stopTracking: agent.stopTracking,
    disconnect: agent.disconnect,
    refreshPreview: agent.refreshPreview,
    activateMode: agent.activateMode,
    returnToDraw: agent.returnToDraw,
    saveModeSettings: agent.saveModeSettings,
    connect: agent.connect,
    retryNow: agent.retryNow,
    on: agent.on,
  }
}
