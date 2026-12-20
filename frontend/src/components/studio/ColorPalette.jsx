import { PALETTE } from '../../lib/palette.js'
import './ColorPalette.css'

// A row of color swatches plus the eraser.
// selectedId: the id of the chosen color (see lib/palette.js)
// onSelect:   called with the id of the swatch that was clicked
function ColorPalette({ selectedId, onSelect }) {
  const selected = PALETTE.find((color) => color.id === selectedId)

  return (
    <section className="color-palette" aria-label="Drawing colors">
      <div className="color-palette__swatches">
        {PALETTE.map((color) => (
          <button
            key={color.id}
            type="button"
            className={`color-palette__swatch ${color.value ? '' : 'color-palette__swatch--eraser'}`}
            style={color.value ? { '--swatch': color.value } : undefined}
            aria-label={color.label}
            aria-pressed={color.id === selectedId}
            onClick={() => onSelect(color.id)}
          >
            {color.value ? null : 'Eraser'}
          </button>
        ))}
      </div>
      <p className="color-palette__selected" aria-live="polite">
        Selected: <strong>{selected?.label}</strong>
      </p>
    </section>
  )
}

export default ColorPalette