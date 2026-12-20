import './Instructions.css'

// Everything is data, so adding a key later means adding one line here.
const GROUPS = {
  modes: {
    title: 'Modes',
    items: [
      { key: 'D', name: 'Draw', hint: 'Index finger up to draw' },
      { key: 'K', name: 'Keyboard', hint: 'Hover a key, pinch to type' },
      { key: 'M', name: 'Mouse', hint: 'Index moves, pinch clicks' },
      { key: 'V', name: 'Volume', hint: 'Pinch to set, pinky up to lock' },
      { key: 'Z', name: 'Zoom', hint: 'Pinch to set, pinky up to lock' },
      { key: 'P', name: 'Media', hint: 'Palm plays, index skips' },
    ],
  },
  canvas: {
    title: 'Canvas',
    items: [
      { key: 'U', name: 'Undo', hint: 'Or hold a fist' },
      { key: 'R', name: 'Redo', hint: 'Or hold an open palm' },
      { key: 'C', name: 'Clear', hint: 'Wipes the whole drawing' },
      { key: 'S', name: 'Save', hint: 'Downloads a transparent PNG' },
    ],
  },
}

// One list of keys, with no box around it. group is 'modes' or 'canvas'.
function Instructions({ group }) {
  const { title, items } = GROUPS[group]

  return (
    <section className="instructions" aria-label={title}>
      <h2 className="instructions__title">{title}</h2>
      <ul className="instructions__list">
        {items.map((item) => (
          <li key={item.key} className="instructions__item">
            <kbd className="instructions__key">{item.key}</kbd>
            <span>
              <span className="instructions__name">{item.name}</span>
              <span className="instructions__hint">{item.hint}</span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

export default Instructions
