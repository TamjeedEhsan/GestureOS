"""Local GestureOS agent: a small FastAPI server that only your own computer can reach.

Start it from this folder with:  python server.py
"""
import asyncio
import contextlib
import time

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from camera_stream import CameraStream

HOST = "127.0.0.1"   # localhost only: other computers on your network cannot connect
PORT = 8000

# The only web pages allowed to talk to this agent (the React dev server).
ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]

app = FastAPI(title="GestureOS agent")
camera = CameraStream()

# CORS protects normal HTTP requests from other websites.
# It does NOT cover WebSockets, so /ws checks the origin itself.
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    """Lets the website check that the agent is running."""
    return {"status": "ok"}


async def send_frames(ws: WebSocket):
    """Send every new camera frame to the page, as fast as they arrive."""
    last_id = 0
    last_seq = camera.event()["seq"]    # only commands that happen from now on
    while True:
        if camera.error:
            await ws.send_json({"type": "error", "message": camera.error})
            return
        frame = camera.latest()
        if frame and frame["id"] != last_id:
            last_id = frame["id"]
            # Frames can be skipped when the page is slow, so a command is attached to the
            # next frame that is sent, and only once per page.
            event = camera.event()
            command = None
            if event["seq"] > last_seq:
                command, last_seq = event["name"], event["seq"]
            await ws.send_json({**frame, "state": {**frame["state"], "command": command}})
        await asyncio.sleep(0.005)


async def stop_streaming(task):
    """Stop sending frames and give up this page's hold on the camera."""
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError, Exception):
        await task
    await asyncio.to_thread(camera.release)    # may wait a moment for the camera thread to end


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    # Browsers always send an Origin header. Refuse any page that is not ours,
    # so a random website you visit cannot control your computer through this agent.
    if ws.headers.get("origin") not in ALLOWED_ORIGINS:
        await ws.close(code=1008)    # 1008 = policy violation
        return

    await ws.accept()
    await ws.send_json({"type": "hello", "agent": "gestureos", "version": 1})

    streaming = None                 # the task that sends frames, while the camera is on
    try:
        while True:
            try:
                message = await ws.receive_json()
            except ValueError:       # the page sent something that is not JSON
                await ws.send_json({"type": "error", "message": "invalid JSON"})
                continue

            kind = message.get("type")
            if kind == "ping":
                await ws.send_json({"type": "pong", "time": time.time()})
            elif kind == "start":
                if streaming is not None and streaming.done():     # it ended after an error
                    await stop_streaming(streaming)
                    streaming = None
                if streaming is None:
                    camera.acquire()
                    streaming = asyncio.create_task(send_frames(ws))
                await ws.send_json({"type": "started"})
            elif kind == "stop":
                if streaming is not None:
                    await stop_streaming(streaming)
                    streaming = None
                await ws.send_json({"type": "stopped"})
            else:
                await ws.send_json({"type": "error", "message": "unknown message type"})
    except WebSocketDisconnect:
        pass                         # the page closed the connection
    finally:
        if streaming is not None:    # never leave the camera on after the page is gone
            await stop_streaming(streaming)


if __name__ == "__main__":
    uvicorn.run(app, host=HOST, port=PORT)