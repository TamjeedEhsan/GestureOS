"""Checks, on your own computer, that GestureOS can really control it.

Run it from this folder (with the venv active):   python check_system_control.py

It does NOT use the camera. For each thing a mode can do, it asks first, does one small, harmless
step, and asks you to confirm that you saw it, then puts everything back:

    mouse    moves the cursor in a small square and back; scrolls a little down and up
    volume   reads the volume, nudges it by 2 points and back; mutes and unmutes
    zoom     turns the Windows Magnifier on at 2x, then closes it
    media    presses Play/Pause twice (it only sends the keys; it does not start a player)

Answer y to try a step, anything else to skip it. Press Ctrl+C at any time: it puts things back.
"""
import sys
import time

from system_control import SystemControl


def ask(question):
    return input(f"{question} [y/N] ").strip().lower() == "y"


def run_checks(system, ask=ask, say=print, pause=time.sleep):
    """Returns {step: "ok" | "failed" | "skipped"}. Each step is undone before the next starts."""
    results = {}

    def step(name, intro, action, undo, confirm):
        say(f"\n--- {name} ---")
        if not ask(intro):
            results[name] = "skipped"
            return
        try:
            action()
        except Exception as exc:                  # tell the person what is wrong instead of crashing
            say(f"  It failed: {exc}")
            results[name] = "failed"
        else:
            results[name] = "ok" if ask(confirm) else "failed"
        finally:
            try:
                undo()
            except Exception as exc:
                say(f"  Could not put it back: {exc}")

    caps = system.capabilities()
    say("What this computer supports:")
    for mode, (works, why) in caps.items():
        say(f"  {mode:7} {'yes' if works else 'NO - ' + why}")

    def works(mode):
        return caps.get(mode, (False, ""))[0]

    if works("mouse"):
        start = system.mouse_position()
        w, h = system.screen_size()

        def square():
            x, y = start
            for dx, dy in ((60, 0), (60, 60), (0, 60), (0, 0)):
                system.move_mouse(min(w - 5, x + dx), min(h - 5, y + dy))
                pause(0.2)

        step("mouse move", "Move the cursor in a small square?", square,
             lambda: system.move_mouse(*start), "Did the cursor move in a square and come back?")

        def scroll():
            system.scroll(-3)
            pause(0.3)
            system.scroll(3)

        step("scroll", "Scroll the window under the cursor down 3 lines and back up?", scroll, lambda: None,
             "Did the page move down and back?")

    if works("volume"):
        original = system.get_volume()
        muted = system.get_mute()

        def nudge():
            system.set_volume(min(1.0, original + 0.02) if original < 0.98 else original - 0.02)
            pause(0.5)

        step("volume", "Change the volume by 2 points and back?", nudge, lambda: system.set_volume(original),
             "Did the Windows volume change slightly and return?")

        def toggle_mute():
            system.set_mute(not muted)
            pause(0.8)

        step("mute", "Mute (or unmute) for a moment?", toggle_mute, lambda: system.set_mute(muted),
             "Did the mute icon change and come back?")

    if works("zoom"):
        step("zoom", "Turn the Windows Magnifier on at 2x for a moment?", lambda: (system.set_zoom(2), pause(1.5)),
             system.reset_zoom, "Did the screen zoom in and then return to normal?")

    if works("media"):
        step("media", "Send the Play/Pause key twice (this can start or stop music or video)?",
             lambda: (system.press_key("playpause"), pause(0.8), system.press_key("playpause")), lambda: None,
             "Did the media player react (or the media key reach Windows)?")

    say("\nResults:")
    for name, outcome in results.items():
        say(f"  {name:11} {outcome}")
    return results


def main():
    try:
        results = run_checks(SystemControl())
    except KeyboardInterrupt:
        print("\nStopped.")
        return 130
    return 1 if "failed" in results.values() else 0


if __name__ == "__main__":
    sys.exit(main())
