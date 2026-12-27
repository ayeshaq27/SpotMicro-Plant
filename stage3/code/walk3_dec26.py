#!/usr/bin/env python3
"""
Milo walk 3, Dec 25 2026. Goes straight, no slide (pads on all four feet).
Crouch 40, lean 20, lift 30 (+8 front feet), aim 0, small step to the right
on every step (SIDE) to cancel the slide left.

Run `stand` first, then:
  python3 walk3_dec26.py 20              # walk 20 seconds
  python3 walk3_dec26.py 20 stride 55    # longer steps for this run only
"""
import math, sys
import walk2 as w, walk_straight2 as ws

STRIDE = 45      # mm per step
SIDE = 0.15       # sideways step to Milo's right, as a share of the forward step

w.STAND.update({'FL-1': 140, 'RL-2': 100})
w.DUTY = 0.75
w.PERIOD = 0.9
w.STRIDE = ws.STRIDE = STRIDE
w.LIFT = ws.LIFT = 30
w.LIFT_FRONT = ws.LIFT_FRONT = 30
w.LIFT_EXTRA['FL'] = w.LIFT_EXTRA['FR'] = 8
w.Z_TRIM['FR'] = 0
w.BODY_SHIFT = 20
w.STAND_FOOT = {k: (x, z - 40) for k, (x, z) in w.shifted(20).items()}

plain = w.leg_servos


def sidestep(leg, x, z):
    left = -SIDE * (x - w.STAND_FOOT[leg[0]][0])
    a = math.atan2(left, z)
    z += 55 * math.sin(a if leg[1] == 'L' else -a)      # keeps the foot height level
    out = plain(leg, x, z)
    out[leg + '-1'] = w.STAND[leg + '-1'] - math.degrees(a)
    return out


w.leg_servos = sidestep

if __name__ == "__main__":
    args = sys.argv[1:]
    if "stride" in args:
        i = args.index("stride")
        w.STRIDE = ws.STRIDE = max(20.0, min(70.0, float(args[i + 1])))
        del args[i:i + 2]
    print(f"stride {w.STRIDE:g} mm")
    ws.main(float(args[0]) if args else 10.0, True, 0)
