#!/usr/bin/env python3
"""Tests for hypr-switcher's TouchTracker: synthetic multi-touch evdev frames, no touchpad,
no GTK window. Run: python3 ~/.config/hypr/switcher/test-tracker.py  (exit 1 on a failure)

Each case is a real situation that went wrong or could have (2026-12-15/16): wobbly starts,
resting thumbs, blinking fingers, staggered lifts, a 4th finger, kernel buffer overflow."""

import importlib.machinery
import importlib.util
import os
import sys

os.environ["SWITCHER_TEST"] = "1"
HERE = os.path.dirname(os.path.abspath(__file__))
_loader = importlib.machinery.SourceFileLoader("sw", os.path.join(HERE, "hypr-switcher"))
_spec = importlib.util.spec_from_loader("sw", _loader)
sw = importlib.util.module_from_spec(_spec)
_loader.exec_module(sw)

R = 12  # touchpad units per mm in these sims
SLOT, TID, X, Y = sw.ABS_MT_SLOT, sw.ABS_MT_TRACKING_ID, sw.ABS_MT_POSITION_X, sw.ABS_MT_POSITION_Y
TOOL = {1: 0x145, 2: 0x14D, 3: 0x14E, 4: 0x14F}


class Sim:
    def __init__(self):
        self.log, self.t, self.n, self.tid, self.fing = [], 0.0, 0, 100, {}
        self.tr = sw.TouchTracker(R, R, lambda: self.log.append("begin"), self.log.append,
                                  lambda c: self.log.append("commit" if c else "cancel"),
                                  on_vertical=self.log.append)

    def frame(self, evs, dt=0.01):
        self.t += dt
        for e in evs:
            self.tr.feed(*e, self.t)
        self.tr.feed(sw.EV_SYN, sw.SYN_REPORT, 0, self.t)

    def tool(self, n):
        ev = []
        if self.n:
            ev.append((sw.EV_KEY, TOOL[self.n], 0))
        if n:
            ev.append((sw.EV_KEY, TOOL[n], 1))
        self.n = n
        return ev

    def down(self, slots, x=600, y=400):
        ev = []
        for s in slots:
            self.fing[s] = [x + s * 150, y]
            self.tid += 1
            ev += [(sw.EV_ABS, SLOT, s), (sw.EV_ABS, TID, self.tid),
                   (sw.EV_ABS, X, self.fing[s][0]), (sw.EV_ABS, Y, y)]
        self.frame(ev + self.tool(len(self.fing)))
        return self

    def move(self, mm_x, mm_y=0.0, frames=10, slots=None):
        for _ in range(frames):
            ev = []
            for s in (slots or list(self.fing)):
                self.fing[s][0] += mm_x * R / frames
                self.fing[s][1] += mm_y * R / frames
                ev += [(sw.EV_ABS, SLOT, s), (sw.EV_ABS, X, int(self.fing[s][0])),
                       (sw.EV_ABS, Y, int(self.fing[s][1]))]
            self.frame(ev)
        return self

    def up(self, slots, dt=0.01):
        ev = []
        for s in slots:
            del self.fing[s]
            ev += [(sw.EV_ABS, SLOT, s), (sw.EV_ABS, TID, -1)]
        self.frame(ev + self.tool(len(self.fing)), dt)
        return self

    def fourth(self):
        self.fing[3] = [1200, 400]
        self.tid += 1
        self.frame([(sw.EV_ABS, SLOT, 3), (sw.EV_ABS, TID, self.tid), (sw.EV_ABS, X, 1200),
                    (sw.EV_ABS, Y, 400)] + self.tool(4))
        return self


ALL = [0, 1, 2]


def blink(s):
    s.down(ALL).move(15).up([2]).move(0, 0, 3, slots=[0, 1])
    s.down([2], x=s.fing[0][0] - 300).move(15).up(ALL)


def dropped(s):
    s.down(ALL).move(20)
    s.tr.feed(sw.EV_SYN, sw.SYN_DROPPED, 0, s.t)
    s.tr.feed(sw.EV_ABS, sw.ABS_MT_POSITION_X, 9999, s.t)   # discarded
    s.frame([])                                             # the SYN_REPORT ending the batch
    s.move(20)


def rearm(s):
    s.down(ALL).move(28).up([2]).down([2], x=s.fing[0][0] - 300).up([2])
    t = s.t
    s.tr.flush(t + 0.05)
    s.log.append("pending" if s.tr.tracking and s.tr.dropped_at is not None else "not-pending")
    s.tr.flush(t + 0.3)


def jitter(s):
    s.down(ALL).move(12.2)
    for _ in range(6):
        s.move(-0.8, 0, 2).move(0.8, 0, 2)
    s.up(ALL)


def step20(mm, s):
    s.tr.step_mm = 20
    s.down(ALL).move(mm).up(ALL)


CASES = [
    ("slide right 40 mm", lambda s: s.down(ALL).move(40).up(ALL), ["begin", 1, 2, 3, "commit"]),
    ("slide right then back", lambda s: s.down(ALL).move(30).move(-30).up(ALL), ["begin", 1, 2, 1, 0, "commit"]),
    ("slide left 28 mm", lambda s: s.down(ALL).move(-28).up(ALL), ["begin", -1, -2, "commit"]),
    ("slide starting 2 mm upward (the random-popup bug)",
     lambda s: s.down(ALL).move(0.3, -2, 4).move(30, -1).up(ALL), ["begin", 1, 2, "commit"]),
    ("slide with a slight downward drift", lambda s: s.down(ALL).move(30, 8).up(ALL), ["begin", 1, 2, "commit"]),
    ("swipe up 25 mm (tracker reports it; the daemon ignores up)",
     lambda s: s.down(ALL).move(2, -25).up(ALL), ["up"]),
    ("swipe down 20 mm", lambda s: s.down(ALL).move(-3, 20).up(ALL), ["down"]),
    ("swipe up starting 2 mm sideways", lambda s: s.down(ALL).move(2, 0, 4).move(1, -22).up(ALL), ["up"]),
    ("short 6 mm swipe: nothing", lambda s: s.down(ALL).move(0, -6).up(ALL), []),
    ("diagonal 12x12 mm: nothing", lambda s: s.down(ALL).move(7, -7).up(ALL), []),
    ("3-finger tap: nothing", lambda s: s.down(ALL).move(0.5, 0.3, 2).up(ALL), []),
    ("4th finger mid-slide: cancel", lambda s: s.down(ALL).move(20).fourth(), ["begin", 1, "cancel"]),
    ("3 fingers up, then a 4th: nothing", lambda s: s.down(ALL).move(0, -15).fourth(), []),
    ("finger blinks off mid-slide", blink, ["begin", 1, 2, "commit"]),
    ("fingers lift one by one",
     lambda s: s.down(ALL).move(28).up([0], .02).up([1], .03).up([2], .02), ["begin", 1, 2, "commit"]),
    ("swipe down, last finger rests (flush)",
     lambda s: (s.down(ALL).move(0, 20).up([0, 1]), s.tr.flush(s.t + 0.3)), ["down"]),
    ("finger wobbling on a boundary: no flicker", jitter, ["begin", 1, "commit"]),
    ("step 20 mm: 21 mm already moves one (no extra margin outward)",
     lambda s: step20(21, s), ["begin", 1, "commit"]),
    ("step 20 mm: 25 then back to 17 stays (margin only on the way back)",
     lambda s: (setattr(s.tr, "step_mm", 20), s.down(ALL).move(25).move(-8).up(ALL)),
     ["begin", 1, "commit"]),
    ("step 20 mm: 25 then back to 15 returns", lambda s: (setattr(s.tr, "step_mm", 20),
     s.down(ALL).move(25).move(-10).up(ALL)), ["begin", 1, 0, "commit"]),
    ("fast flick right then far left crosses the start",
     lambda s: s.down(ALL).move(26, 0, 4).move(-40, 0, 2).up(ALL), ["begin", 1, 2, 0, -1, "commit"]),
    ("step 20 mm: 30 mm moves one window", lambda s: step20(30, s), ["begin", 1, "commit"]),
    ("step 20 mm: 45 mm left moves two", lambda s: step20(-45, s), ["begin", -1, -2, "commit"]),
    ("thumb resting + 2 fingers slide: nothing",
     lambda s: s.down(ALL).move(30, 0, 10, slots=[0, 1]).up(ALL), []),
    ("thumb resting + 2 fingers swipe down: nothing",
     lambda s: s.down(ALL).move(0, 25, 10, slots=[0, 1]).up(ALL), []),
    ("one finger lagging, same way: still a slide",   # mean (30+30+10)/3 = 1.94 steps of 12
     lambda s: s.down(ALL).move(30, 0, 10, slots=[0, 1]).move(10, 0, 10, slots=[2]).up(ALL),
     ["begin", 1, "commit"]),
    ("kernel buffer overflow mid-slide: cancel", dropped, ["begin", 1, "cancel"]),
    ("finger back, then lifted again: re-armed check", rearm, ["begin", 1, 2, "pending", "commit"]),
]


def main():
    failed = 0
    for name, fn, expect in CASES:
        s = Sim()
        fn(s)
        ok = s.log == expect
        failed += not ok
        print(("PASS" if ok else "FAIL"), name, s.log, "" if ok else f"expected {expect}")
    # the daemon's words: the swipe-up switcher was dropped (2026-12-16)
    words = sw.parse_words(b"next show up3 down3 commit bogus cancel")
    ok = words == ["next", "down3", "commit", "cancel"]
    failed += not ok
    print(("PASS" if ok else "FAIL"), "FIFO words (show/up3 gone)", words)
    print(f"{len(CASES) + 1 - failed}/{len(CASES) + 1} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
