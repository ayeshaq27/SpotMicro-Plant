#!/usr/bin/env python3
"""
Milo: walk forward and use the IMU gyro to hold a straight heading.

Run `stand` first, then:
  python3 walk_straight2.py 10        # walk 10 s, holding the heading it started with
  python3 walk_straight2.py 10 off    # same walk, correction off (to compare)
Ctrl+C glides back to stand. Tilts past 25 deg -> stops.

How it works: the yaw at the start is the target heading. If Milo drifts left
(yaw goes +), the left legs take longer steps and the right legs shorter ones,
which steers it back to the right, and the other way round for a drift right.
STRIDE_SCALE from walk2.py is the baseline; the IMU adds a small correction on top.

Reuses walk2.py's IK, foot trajectory, servo code and tuned settings,
so tuning walk2.py also tunes this.
"""
import sys, time
from smbus2 import SMBus
import walk2 as w
w.Z_TRIM["FR"] = 5   # FR presses down 5 mm, straight walk only
from imu import IMU

KP = 1.2          # mm of step difference per degree of heading error
KI = 0.15         # mm per (degree x second): slowly removes a steady drift
MAX_CORR = 18.0   # mm, largest correction per side (STRIDE is 40)
SMOOTH = 0.5      # s, smooths the side-to-side wobble each step adds to yaw
FLIP = False      # set True only if the correction makes it curve MORE

# gait settings from walk2.py
Z_TRIM = w.Z_TRIM
LIFT_EXTRA = w.LIFT_EXTRA
LIFT_FRONT = w.LIFT_FRONT


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def lean_in(bus):
    """From stand, ease into the walking lean so nothing jerks at the first step."""
    for name, a in w.STAND.items():
        w.write(bus, name, a)
    w.glide(bus, w.STAND, w.ready_pose(), 1.0)


def back_to_stand(bus, last):
    """Put all four feet down first, then ease back to stand."""
    w.glide(bus, last, w.ready_pose(), 0.4)
    w.glide(bus, w.ready_pose(), w.STAND, 0.8)


def walk_straight(bus, imu, secs, heading=0.0, correct=True, last=None):
    """Walk for `secs`, steering toward `heading` (deg, + = left of the start).
    Milo must already be in w.ready_pose() (leaned forward), see lean_in().
    Returns the last servo angles so the caller can glide back to stand.
    demo.py can call this between turns with the same bus and IMU."""
    last = {} if last is None else last       # kept up to date, so Ctrl+C can glide from here
    last.update(w.ready_pose())
    yaw_f = imu.yaw
    integral = 0.0
    corr = 0.0
    t0 = prev = time.time()
    while True:
        loop_start = time.time()
        t = loop_start - t0
        dt = loop_start - prev
        prev = loop_start
        if t >= secs:
            break
        if imu.tilted():
            print(f"\nTILT! roll {imu.roll:.1f} pitch {imu.pitch:.1f} -> back to stand")
            break

        # heading error, smoothed over about one step
        yaw_f += (imu.yaw - yaw_f) * min(1.0, dt / SMOOTH)
        err = heading - yaw_f                     # + means it needs to go left
        if correct and t > w.RAMP:                # let the walk settle in first
            integral = clamp(integral + err * dt, -MAX_CORR / KI, MAX_CORR / KI)
            corr = clamp(KP * err + KI * integral, -MAX_CORR, MAX_CORR)
            if FLIP:
                corr = -corr
        else:
            corr = 0.0

        ramp = clamp(min(t, secs - t) / w.RAMP, 0.0, 1.0)      # ease in and out
        for leg in w.LEGS:
            x0, z0 = w.STAND_FOOT[leg[0]]
            z0 += Z_TRIM.get(leg, 0)
            p = (t / w.PERIOD + w.PHASE[leg]) % 1.0
            base = w.STRIDE * w.STRIDE_SCALE[leg[1]]
            # need to go left -> right side steps longer, left side shorter
            stride = (base + (corr if leg[1] == "R" else -corr)) * ramp
            lift = ((LIFT_FRONT if leg[0] == "F" else w.LIFT) + LIFT_EXTRA.get(leg, 0)) * ramp
            dx, dz = w.foot_offset(p, stride, lift)
            for name, ang in w.leg_servos(leg, x0 + dx, z0 + dz).items():
                w.write(bus, name, ang)
                last[name] = ang

        print(f"t {t:4.1f}s  yaw {imu.yaw:+6.1f}  err {err:+5.1f}  corr {corr:+5.1f} mm", end="\r")
        time.sleep(max(0.0, w.DT - (time.time() - loop_start)))
    return last


AIM = 5.0   # deg to Milo's right while walking, cancels the slide left


def main(secs, correct, aim=AIM):      # aim = deg to Milo's right, cancels sliding left
    with SMBus(w.I2C_BUS) as bus:
        w.init(bus)
        lean_in(bus)
        print("Calibrating IMU, keep Milo still...")
        imu = IMU()
        imu.yaw = 0.0
        print(f"Walking {secs:.0f} s, correction {'ON' if correct else 'OFF'}, aiming {aim:.0f} deg right  (Ctrl+C to stop)")
        last = w.ready_pose()
        try:
            walk_straight(bus, imu, secs, -aim, correct, last)
        except KeyboardInterrupt:
            print("\nStopped.")
        finally:
            back_to_stand(bus, last)
            time.sleep(0.3)
            print(f"\nDone: heading off by {imu.yaw:+.1f} deg (+ = drifted left)")


if __name__ == "__main__":
    args = sys.argv[1:]
    aim = AIM
    if "aim" in args:                      # e.g. python3 walk_straight2.py 10 aim 8
        i = args.index("aim")
        aim = max(-20.0, min(20.0, float(args[i + 1])))
        del args[i:i + 2]
    try:
        secs = float(args[0]) if args else 10.0
    except ValueError:
        sys.exit(__doc__)
    main(secs, not (len(args) > 1 and args[1] == "off"), aim)
