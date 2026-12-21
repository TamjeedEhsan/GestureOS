# GestureOS frontend

The React 19 + Vite page for GestureOS. The full setup, architecture and troubleshooting are in the
[main README](../README.md).

```powershell
npm install
npm run dev      # http://localhost:5173 (the agent only accepts this address)
npm test         # unit tests
npm run lint
npm run build
```

Where things are:

* `src/lib/agentConnection.js` is the client for the Python agent (pairing, WebSocket, modes, preview). It does not use React.
* `src/hooks/useAgent.js` connects it to React.
* `src/components/studio/` is the Studio: camera screen, mode panel, keyboard overlay, drawing toolbar and colors.
* `src/lib/drawing.js` keeps the strokes, undo and redo. `src/lib/persistence.js` saves and opens drawings.
