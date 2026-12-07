# GestureOS

Control your workspace with your hands. GestureOS is a browser-based app that tracks hand gestures through your webcam.

> **Status:** in development. The landing page and app shell are done. Live hand tracking and drawing are coming next.

## Planned features

- Track one or both hands in the browser (21 landmarks per hand)
- Draw in the air with your index finger and switch tools with a pinch
- Save drawings as projects

## Tech stack

- React 19 + Vite
- React Router
- MediaPipe hand tracking (planned)
- FastAPI + PostgreSQL backend (planned)

Other scripts: `npm run build` (production build), `npm run lint`, `npm run preview`.

## Project structure

```
frontend/src/
├── components/   # Button, Card, Navbar, HandIcon and landing sections
├── layouts/      # MainLayout (navbar + page + footer)
├── pages/        # Landing, Studio and other routes
└── styles/       # design tokens and global styles
```
