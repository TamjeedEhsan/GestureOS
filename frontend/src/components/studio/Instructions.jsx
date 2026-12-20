import Card from '../Card.jsx'
import './Instructions.css'

// Everything is data, so adding a key later means adding one line here.
const GROUPS = [
  {
    title: 'Modes',
    items: [
      { key: 'D', name: 'Draw', hint: 'Index finger up to draw, two fingers up to pick a color' },
      { key: 'K', name: 'Keyboard', hint: 'Hover a key and pinch to type' },
      { key: 'M', name: 'Mouse control', hint: 'Move with your index finger, pinch to click' },
      { key: 'V', name: 'Volume', hint: 'Pinch thumb and index finger, pinky up to lock' },
      { key: 'Z', name: 'Zoom', hint: 'Pinch thumb and index finger, pinky up to lock' },
      { key: 'P', name: 'Media', hint: 'Open palm play/pause, index finger next, peace sign previous' },
    ],
  },
  {
    title: 'Canvas',
    items: [
      { key: 'U', name: 'Undo', hint: 'Or hold a fist' },
      { key: 'R', name: 'Redo', hint: 'Or hold an open palm' },
      { key: 'C', name: 'Clear canvas', hint: 'Wipes the whole drawing' },
      { key: 'S', name: 'Save drawing', hint: 'Saves a PNG with a transparent background' },
    ],
  },
]

function Instructions() {
  return (
    <Card title="Controls">
      <div className="instructions__groups">
        {GROUPS.map((group) => (
          <div key={group.title}>
            <h4 className="instructions__group-title">{group.title}</h4>
            <ul className="instructions__list">
              {group.items.map((item) => (
                <li key={item.key} className="instructions__item">
                  <kbd className="instructions__key">{item.key}</kbd>
                  <span>
                    <span className="instructions__name">{item.name}</span>
                    <span className="instructions__hint">{item.hint}</span>
                  </span>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </Card>
  )
}

export default Instructions