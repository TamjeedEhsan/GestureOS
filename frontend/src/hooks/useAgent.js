import { useCallback, useEffect, useRef, useState } from 'react'

const AGENT_URL = 'ws://127.0.0.1:8000/ws'

// Connects to the GestureOS agent (the Python server on this computer) and asks it
// to switch the camera on. Calls onFrame(frame) for every camera frame.
//
// Returns:
//   status  'connecting' | 'starting' | 'live' | 'offline' | 'error'
//   message the agent's error text, when status is 'error'
//   retry   call it to try connecting again
export function useAgent(onFrame) {
  const [status, setStatus] = useState('connecting')
  const [message, setMessage] = useState('')
  const [attempt, setAttempt] = useState(0)

  // Frames arrive about 30 times a second. Keeping onFrame in a ref means the page
  // does not have to render again for every single frame.
  const onFrameRef = useRef(onFrame)
  useEffect(() => {
    onFrameRef.current = onFrame
  }, [onFrame])

  useEffect(() => {
    let socket = null
    let closedByUs = false

    // Wait a moment before connecting. In development, React runs effects twice
    // (set up, clean up, set up again). The first run is cleaned up before this timer
    // fires, so the camera is not switched on and off for nothing.
    const timer = setTimeout(() => {
      socket = new WebSocket(AGENT_URL)

      socket.onmessage = (event) => {
        const data = JSON.parse(event.data)
        if (data.type === 'hello') {
          setStatus('starting')
          socket.send(JSON.stringify({ type: 'start' }))
        } else if (data.type === 'frame') {
          setStatus('live')
          onFrameRef.current?.(data)
        } else if (data.type === 'error') {
          setMessage(data.message)
          setStatus('error')
        }
      }

      socket.onclose = () => {
        if (closedByUs) return
        setStatus((current) => (current === 'error' ? 'error' : 'offline'))
      }
    }, 50)

    return () => {
      closedByUs = true
      clearTimeout(timer)
      if (socket) {
        if (socket.readyState === WebSocket.OPEN) {
          socket.send(JSON.stringify({ type: 'stop' })) // switches the camera off
        }
        socket.close()
      }
    }
  }, [attempt])

  const retry = useCallback(() => {
    setStatus('connecting')
    setMessage('')
    setAttempt((n) => n + 1)
  }, [])

  return { status, message, retry }
}