import './Instructions.css'

// Everything is data, so adding a key later means adding one line here.
// soon: true marks a mode that is not built yet. It is shown dimmed and does nothing.
const GROUPS = {
  modes: {
    title: 'Modes',
    items: [
      { key: 'D', name: 'Draw', hint: 'Index finger up to draw' },
      { key: 'K', name: 'Keyboard', hint: 'Hover a key, pinch to type', soon: true },
      { key: 'M', name: 'Mouse', hint: 'Index moves, pinch clicks', soon: true },
      { key: 'V', name: 'Volume', hint: 'Pinch to set, pinky up to lock', soon: true },
      { key: 'Z', name: 'Zoom', hint: 'Pinch to set, pinky up to lock', soon: true },
      { key: 'P', name: 'Media', hint: 'Palm plays, index skips', soon: true },
    ],
  },
  canvas: {
    title: 'Canvas',
    items: [
      { key: 'U', name: 'Undo', hint: 'Or hold a fist' },
      { key: 'R', name: 'Redo', hint: 'Or hold an open hand' },
      { key: 'C', name: 'Clear', hint: 'Wipes the drawing. Undo brings it back' },
      { key: 'S', name: 'Save', hint: 'Downloads a transparent PNG' },
      { key: 'E', name: 'Eraser', hint: 'Switch the eraser on or off' },
      { key: '[ ]', name: 'Brush size', hint: 'Smaller or bigger' },
    ],
  },
  // What the hand does in Draw mode. The agent recognises these; this page only shows them.
  gestures: {
    title: 'Hand gestures',
    items: [
      { key: 'Index', name: 'Draw', hint: 'Only your index finger up', wide: true },
      { key: 'Two', name: 'Pen up', hint: 'Index and middle finger up: move without drawing', wide: true },
      { key: 'Fist', name: 'Undo', hint: 'Hold a fist for a moment', wide: true },
      { key: 'Palm', name: 'Redo', hint: 'Hold an open hand for a moment', wide: true },
    ],
  },
}

// One list of keys, with no box around it. group is 'modes', 'canvas' or 'gestures'.
function Instructions({ group }) {
  const { title, items } = GROUPS[group]

  return (
    <section className="instructions" aria-label={title}>
      <h2 className="instructions__title">{title}</h2>
      <ul className="instructions__list">
        {items.map((item) => (
          <li key={item.name} className={`instructions__item ${item.soon ? 'instructions__item--soon' : ''}`}>
            <kbd className={`instructions__key ${item.wide ? 'instructions__key--word' : ''}`}>{item.key}</kbd>
            <span>
              <span className="instructions__name">
                {item.name}
                {item.soon && <span className="instructions__soon">Soon</span>}
              </span>
              <span className="instructions__hint">{item.hint}</span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

export default Instructions
