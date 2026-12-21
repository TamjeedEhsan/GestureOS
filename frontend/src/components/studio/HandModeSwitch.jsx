import './HandModeSwitch.css'

// One hand or two hands. Two hands stays switched off until the agent says it can track two
// (see canUseTwoHands in lib/capabilities.js). Today it tracks one, so the option is shown but disabled.
// hands:     1 or 2, what the page is set to
// twoHands:  whether the agent supports two hands
// onChange:  called with 1 or 2
function HandModeSwitch({ hands, twoHands, onChange }) {
  return (
    <div className="hand-switch" role="group" aria-label="Number of hands">
      <button
        type="button"
        className="hand-switch__option"
        aria-pressed={hands === 1}
        onClick={() => onChange(1)}
      >
        One hand
      </button>
      <button
        type="button"
        className="hand-switch__option"
        aria-pressed={hands === 2}
        disabled={!twoHands}
        title={twoHands ? undefined : 'The agent tracks one hand for now.'}
        onClick={() => onChange(2)}
      >
        Two hands
        {!twoHands && <span className="hand-switch__soon">Soon</span>}
      </button>
    </div>
  )
}

export default HandModeSwitch
