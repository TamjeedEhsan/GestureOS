"""Carries messages from the camera thread to any number of listeners.

The camera thread calls publish(). Every listener ("sink") is a function that gets called with
what was published. The web layer uses AsyncSubscription, which hands the messages over to
asyncio safely. Tests can use a plain function.
"""
import asyncio
import collections
import logging
import threading

logger = logging.getLogger(__name__)


class EventHub:
    def __init__(self):
        self._sinks = []
        self._lock = threading.Lock()

    @property
    def count(self):
        """How many listeners there are right now."""
        return len(self._sinks)

    def add_sink(self, sink):
        """sink(events, latest) is called from the publishing thread. Returns a function that removes it."""
        with self._lock:
            self._sinks = [*self._sinks, sink]

        def remove():
            with self._lock:
                self._sinks = [s for s in self._sinks if s is not sink]
        return remove

    def publish(self, events=(), latest=None):
        """events: messages that every listener must get, in order.
        latest: a picture or frame that a slow listener may skip, as long as it gets the newest."""
        for sink in self._sinks:
            try:
                sink(list(events), latest)
            except Exception:       # one broken listener must not stop the camera
                logger.exception("an event listener failed")


class AsyncSubscription:
    """A listener for code running in an asyncio loop (one per WebSocket or preview stream).

    Events are kept in order and are never dropped. Only the newest "latest" is kept. If a
    listener falls so far behind that max_events pile up, overflowed becomes True and the owner
    should disconnect it instead of letting memory grow.
    """

    def __init__(self, hub, max_events=500):
        self._loop = asyncio.get_running_loop()
        self._max = max_events
        self._events = collections.deque()
        self._latest = None
        self._wake = asyncio.Event()
        self._closed = False
        self.overflowed = False
        self._remove = hub.add_sink(self._from_any_thread)

    def _from_any_thread(self, events, latest):
        try:
            self._loop.call_soon_threadsafe(self._push, events, latest)
        except RuntimeError:        # the loop has already closed
            pass

    def _push(self, events, latest):
        if self._closed:
            return
        if len(self._events) + len(events) > self._max:
            self.overflowed = True
        else:
            self._events.extend(events)
        if latest is not None:
            self._latest = latest
        self._wake.set()

    def send(self, events):
        """Put events into this listener's queue, from any thread (for example "end", to stop a stream)."""
        try:
            self._loop.call_soon_threadsafe(self._push, list(events), None)
        except RuntimeError:        # the loop has already closed
            pass

    async def get(self):
        """Wait until something arrives. Returns (events, latest); latest may be None."""
        while not (self._events or self._latest is not None or self.overflowed):
            self._wake.clear()
            await self._wake.wait()
        events, latest = list(self._events), self._latest
        self._events.clear()
        self._latest = None
        return events, latest

    def close(self):
        self._closed = True
        self._remove()
