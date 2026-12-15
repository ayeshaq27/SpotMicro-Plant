#!/usr/bin/env python3
"""
Milo: turn in place, using the IMU gyro to measure how far it has turned.

Run `stand` first, then:
  python3 turn.py left 90     # turn to Milo's left by 90 deg
  python3 turn.py right 45    # turn to Milo's right by 45 deg
Ctrl+C glides back to stand. Tilts past 25 deg -> stops.

Reuses walk.py's IK, foot trajectory, servo code and tuned settings
(period, lift, Z_TRIM, LIFT_EXTRA), so tuning walk.py also tunes turning.
"""
import sys, time
from smbus2 import SMBus
import walk as w
from imu import IMU

TURN_STRIDE = 25.0     # mm per step: outer side steps forward, inner side steps back
SLOW_DOWN = 20.0       # deg before the target where steps start to shrink (less overshoot)
MIN_SCALE = 0.35       # smallest step size near the target (fraction of TURN_STRIDE)
TIMEOUT = 25.0         # give up after this many seconds

# settings added to walk.py later; fall back safely if one is missing
Z_TRIM = getattr(w, "Z_TRIM", {leg: 0 for leg in w.LEGS})
LIFT_EXTRA = getattr(w, "LIFT_EXTRA", {leg: 0 for leg in w.LEGS})
LIFT_FRONT = getattr(w, "LIFT_FRONT", w.LIFT)


def turn(direction, angle):
    outer = "R" if direction == "left" else "L"     # side that steps forward
    with SMBus(w.I2C_BUS) as bus:
        w.init(bus)
        for name, a in w.STAND.items():
            w.write(bus, name, a)
        print("Calibrating IMU, keep Milo still...")
        imu = IMU()
        imu.yaw = 0.0
        print(f"Turning {direction} {angle:.0f} deg  (Ctrl+C to stop)")

        last = dict(w.STAND)
        t0 = time.time()
        try:
            while True:
                loop_start = time.time()
                t = loop_start - t0
                turned = abs(imu.yaw)
                if turned >= angle:
                    break
                if t > TIMEOUT:
                    print(f"\nTimeout after {TIMEOUT:.0f}s - feet may be slipping")
                    break
                if imu.tilted():
                    print(f"\nTILT! roll {imu.roll:.1f} pitch {imu.pitch:.1f} -> back to stand")
                    break

                ramp = max(0.0, min(1.0, t / w.RAMP))                        # ease in
                slow = max(MIN_SCALE, min(1.0, (angle - turned) / SLOW_DOWN))  # ease off near target

                for leg in w.LEGS:
                    x0, z0 = w.STAND_FOOT[leg[0]]
                    z0 += Z_TRIM.get(leg, 0)
                    p = (t / w.PERIOD + w.PHASE[leg]) % 1.0
                    stride = (TURN_STRIDE if leg[1] == outer else -TURN_STRIDE) * ramp * slow
                    lift = ((LIFT_FRONT if leg[0] == "F" else w.LIFT) + LIFT_EXTRA.get(leg, 0)) * ramp
                    dx, dz = w.foot_offset(p, stride, lift)
                    for name, ang in w.leg_servos(leg, x0 + dx, z0 + dz).items():
                        w.write(bus, name, ang)
                        last[name] = ang

                print(f"turned {turned:5.1f} / {angle:.0f} deg   yaw {imu.yaw:+6.1f}", end="\r")
                time.sleep(max(0.0, w.DT - (time.time() - loop_start)))
        except KeyboardInterrupt:
            print("\nStopped.")
        finally:
            w.glide(bus, last, w.STAND)
            time.sleep(0.3)
            print(f"\nDone: turned {abs(imu.yaw):.1f} deg (yaw {imu.yaw:+.1f}, + = left)")


if __name__ == "__main__":
    args = sys.argv[1:]
    if len(args) < 1 or args[0] not in ("left", "right"):
        sys.exit(__doc__)
    turn(args[0], float(args[1]) if len(args) > 1 else 90.0)
