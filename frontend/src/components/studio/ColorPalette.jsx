import { CUSTOM_ID, PALETTE } from '../../lib/palette.js'
import './ColorPalette.css'

// A grid of color swatches, an eraser, and a "pick any color" swatch.
// selectedId:     the id of the chosen color (see lib/palette.js), or 'custom'
// onSelect:       called with the id of the swatch that was clicked
// customColor:    the color chosen with the custom picker, like '#ff00aa'
// onCustomChange: called with a new custom color
function ColorPalette({ selectedId, onSelect, customColor, onCustomChange }) {
  const selected = PALETTE.find((color) => color.id === selectedId)
  const customSelected = selectedId === CUSTOM_ID
  const selectedLabel = customSelected ? `Custom (${customColor})` : selected?.label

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

        {/* Opens the browser's own color picker, like "Edit colors" in Paint */}
        <label
          className={`color-palette__swatch color-palette__swatch--custom ${
            customSelected ? 'color-palette__swatch--selected' : ''
          }`}
          style={customSelected ? { '--swatch': customColor } : undefined}
          title="Pick any color"
        >
          <input
            type="color"
            className="color-palette__picker"
            value={customColor}
            aria-label="Custom color"
            onClick={() => onSelect(CUSTOM_ID)}
            onChange={(event) => {
              onCustomChange(event.target.value)
              onSelect(CUSTOM_ID)
            }}
          />
          {customSelected ? null : '+'}
        </label>
      </div>
      <p className="color-palette__selected" aria-live="polite">
        Selected: <strong>{selectedLabel}</strong>
      </p>
    </section>
  )
}

export default ColorPalette
