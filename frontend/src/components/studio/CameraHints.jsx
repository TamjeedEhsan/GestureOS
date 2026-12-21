import { useEffect, useState, useSyncExternalStore } from 'react'

// What the hand is doing, in words, from the "pose" the agent puts in every hand_landmarks message.
// It only re-renders when the pose changes, not 30 times a second.
const POSES = {
  pen: 'Drawing',
  lift: 'Pen up',
  fist: 'Fist: hold to undo',
  palm: 'Open hand: hold to redo',
  idle: 'Ready',
}

export function GestureBadge({ on, erase }) {
  const [pose, setPose] = useState(null)

  useEffect(() => {
    const removers = [
      on('hand_landmarks', (data) => setPose(data.state?.pose ?? null)),
      on('hand_lost', () => setPose(null)),
      on('reset', () => setPose(null)),
    ]
    return () => removers.forEach((remove) => remove())
  }, [on])

  const label = pose === 'pen' && erase ? 'Erasing' : POSES[pose]
  if (!label) return null
  return (
    <span className="camera-screen__badge camera-screen__badge--bottom" data-pose={pose}>
      {label}
    </span>
  )
}

// Shown while the canvas is empty and a hand is in view
export function EmptyHint({ drawing }) {
  const { empty } = useSyncExternalStore(drawing.subscribe, drawing.getSnapshot)
  if (!empty) return null
  return <span className="camera-screen__hint">Raise your index finger to start drawing</span>
}
