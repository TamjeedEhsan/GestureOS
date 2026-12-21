// What the agent can do, read from its engine status (see docs/API.md).
// Two hands only switches on when the agent reports that it tracks two or more.
export function canUseTwoHands(engine) {
  return Number(engine?.max_hands) >= 2
}
