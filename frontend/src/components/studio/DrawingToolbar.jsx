import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { BRUSH } from '../../lib/drawing.js'
import './DrawingToolbar.css'

// The buttons under the camera: which tool is active, brush size, history and files.
// Every button does the same as its keyboard shortcut or hand gesture; nothing here is
// the only way to do something.
//
// drawing:      from createDrawing() (read only here, for the disabled states)
// tool:         { color, erase, label }  what the pen draws with right now
// sizePx:       the brush size in pixels (on a 1280 px wide picture)
// onSizeChange: called with a new size in pixels
// onCommand:    called with 'undo' | 'redo' | 'clear' | 'savePng' | 'saveProject' | 'reset'
// onOpenFile:   called with a File chosen with "Open project"
// problem:      an error message to show under the buttons, or ''
function DrawingToolbar({ drawing, tool, sizePx, onSizeChange, onCommand, onOpenFile, problem }) {
  const { empty, canUndo, canRedo } = useSyncExternalStore(drawing.subscribe, drawing.getSnapshot)
  const range = tool.erase ? BRUSH.eraser : BRUSH.pen
  const fileInput = useRef(null)

  // Reset cannot be undone, so it asks twice: the first click arms it for a few seconds.
  const [confirmReset, setConfirmReset] = useState(false)
  useEffect(() => {
    if (!confirmReset) return undefined
    const timer = setTimeout(() => setConfirmReset(false), 3500)
    return () => clearTimeout(timer)
  }, [confirmReset])

  function handleReset() {
    if (!confirmReset) {
      setConfirmReset(true)
      return
    }
    setConfirmReset(false)
    onCommand('reset')
  }

  function handleFile(event) {
    const file = event.target.files?.[0]
    event.target.value = '' // so choosing the same file again still counts
    if (file) onOpenFile(file)
  }

  return (
    <section className="drawing-toolbar" aria-label="Drawing tools">
      <div className="drawing-toolbar__row">
        <div className="drawing-toolbar__tool" aria-live="polite">
          <span
            className={`drawing-toolbar__swatch ${tool.erase ? 'drawing-toolbar__swatch--eraser' : ''}`}
            style={tool.erase ? undefined : { background: tool.color }}
            aria-hidden="true"
          />
          <span>
            <strong>{tool.label}</strong>
            <span className="drawing-toolbar__muted"> · {sizePx} px</span>
          </span>
        </div>

        <label className="drawing-toolbar__size">
          <span>{tool.erase ? 'Eraser size' : 'Brush size'}</span>
          <input
            type="range"
            min={range.min}
            max={range.max}
            step="1"
            value={sizePx}
            onChange={(event) => onSizeChange(Number(event.target.value))}
          />
        </label>
      </div>

      <div className="drawing-toolbar__row drawing-toolbar__row--buttons">
        <div className="drawing-toolbar__group" role="group" aria-label="History">
          <button type="button" className="tool-button" disabled={!canUndo} onClick={() => onCommand('undo')} title="Undo (U)">
            Undo
          </button>
          <button type="button" className="tool-button" disabled={!canRedo} onClick={() => onCommand('redo')} title="Redo (R)">
            Redo
          </button>
          <button type="button" className="tool-button" disabled={empty} onClick={() => onCommand('clear')} title="Clear the canvas (C). Undo brings it back.">
            Clear
          </button>
        </div>

        <div className="drawing-toolbar__group" role="group" aria-label="Files">
          <button type="button" className="tool-button" disabled={empty} onClick={() => onCommand('savePng')} title="Download as a transparent PNG (S)">
            Save PNG
          </button>
          <button type="button" className="tool-button" disabled={empty} onClick={() => onCommand('saveProject')} title="Download a project file you can open again">
            Save project
          </button>
          <button type="button" className="tool-button" onClick={() => fileInput.current?.click()} title="Open a project file">
            Open project
          </button>
          <input
            ref={fileInput}
            type="file"
            accept=".json,application/json"
            className="drawing-toolbar__file"
            onChange={handleFile}
            aria-label="Open a project file"
            tabIndex={-1}
          />
          <button
            type="button"
            className={`tool-button ${confirmReset ? 'tool-button--danger' : ''}`}
            disabled={empty && !canUndo && !canRedo}
            onClick={handleReset}
            title="Start a new blank drawing. This cannot be undone."
          >
            {confirmReset ? 'Click again to reset' : 'Reset'}
          </button>
        </div>
      </div>

      {problem && (
        <p className="drawing-toolbar__problem" role="alert">
          {problem}
        </p>
      )}
    </section>
  )
}

export default DrawingToolbar
