#!/usr/bin/env python3
"""
Milo turn, Dec 25 2026. Same crouch and timing as walk3_dec26.py (pads on all feet).

Run `stand` first, then:
  python3 turn_dec25.py left 90
  python3 turn_dec25.py right 90
  python3 turn_dec25.py right 90 back 5   # try another BACK for this run only

BACK: + steps backward (if it creeps forward), - steps forward (if it creeps backward)
"""
import sys
import walk2 as w
import turn3 as t

BACK = {"left": -14, "right": -14}

w.STAND.update({'FL-1': 140, 'RL-2': 100})
w.DUTY = 0.75
w.PERIOD = 0.9
w.LIFT = w.LIFT_FRONT = 30
w.LIFT_EXTRA['FL'] = w.LIFT_EXTRA['FR'] = 8
w.Z_TRIM['FL'] = w.Z_TRIM['FR'] = 0
w.BODY_SHIFT = 20
w.STAND_FOOT = {k: (x, z - 40) for k, (x, z) in w.shifted(20).items()}


def turn(direction, angle, back=None):
    t.BACK = BACK[direction] if back is None else back
    t.RIGHT = 0
    t.turn(direction, angle - 5)      # it goes about 5 deg past what we ask


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) not in (2, 4) or a[0] not in BACK or (len(a) == 4 and a[2] != "back"):
        sys.exit(__doc__)
    turn(a[0], float(a[1]), float(a[3]) if len(a) == 4 else None)
