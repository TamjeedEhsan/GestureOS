import asyncio

import pytest

from event_hub import AsyncSubscription, EventHub


def test_every_listener_gets_the_events_in_order_and_can_be_removed():
    hub = EventHub()
    first, second = [], []
    remove = hub.add_sink(lambda events, latest: first.append((events, latest)))
    hub.add_sink(lambda events, latest: second.append((events, latest)))
    assert hub.count == 2
    hub.publish(["a", "b"], latest="frame")
    remove()
    hub.publish(["c"])
    assert first == [(["a", "b"], "frame")]
    assert second == [(["a", "b"], "frame"), (["c"], None)]
    assert hub.count == 1


def test_a_broken_listener_does_not_stop_the_others():
    hub = EventHub()
    seen = []

    def broken(events, latest):
        raise RuntimeError("boom")

    hub.add_sink(broken)
    hub.add_sink(lambda events, latest: seen.append(events))
    hub.publish(["x"])
    assert seen == [["x"]]


def run(coroutine):
    return asyncio.run(coroutine)


def test_events_are_kept_and_only_the_newest_frame_is():
    async def scenario():
        hub = EventHub()
        sub = AsyncSubscription(hub)
        hub.publish(["e1"], latest="f1")
        hub.publish(["e2"], latest="f2")
        await asyncio.sleep(0)
        events, latest = await asyncio.wait_for(sub.get(), 1)
        sub.close()
        return events, latest, hub.count

    assert run(scenario()) == (["e1", "e2"], "f2", 0)


def test_get_waits_until_something_is_published_from_another_thread():
    async def scenario():
        hub = EventHub()
        sub = AsyncSubscription(hub)
        loop = asyncio.get_running_loop()
        loop.call_later(0.05, lambda: loop.run_in_executor(None, hub.publish, ["late"]))
        events, _ = await asyncio.wait_for(sub.get(), 2)
        sub.close()
        return events

    assert run(scenario()) == ["late"]


def test_a_listener_that_falls_too_far_behind_is_flagged_instead_of_growing():
    async def scenario():
        hub = EventHub()
        sub = AsyncSubscription(hub, max_events=3)
        hub.publish(["1", "2"])
        hub.publish(["3", "4"])
        await asyncio.sleep(0)
        await asyncio.wait_for(sub.get(), 1)
        flagged = sub.overflowed
        sub.close()
        return flagged

    assert run(scenario()) is True


def test_a_closed_subscription_ignores_late_messages():
    async def scenario():
        hub = EventHub()
        sub = AsyncSubscription(hub)
        sub.close()
        hub.publish(["x"])
        await asyncio.sleep(0)
        return hub.count, sub._events

    count, events = run(scenario())
    assert count == 0 and not events
