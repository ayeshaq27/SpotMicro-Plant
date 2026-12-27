#!/usr/bin/env python3
"""
Milo: turn on the spot, using the IMU gyro to measure the angle.

Each foot steps along a circle around Milo's middle: the thighs and knees move it
forward/back and the shoulders move it sideways. (turn2.py only did forward/back,
so the feet scrubbed sideways and Milo wandered off its spot.)

Run `stand` first, then:
  python3 turn3.py side           # BOX ONLY: direction check, all feet go to Milo's LEFT, then RIGHT
  python3 turn3.py left 90        # turn to Milo's left by 90 deg
  python3 turn3.py right 45       # turn to Milo's right by 45 deg

Options for one run:
  --back 5     step this many mm backward per step while turning, if Milo creeps forward
               (use a minus number if it creeps backward)
  --flip       use if the direction check goes right first, then left
Ctrl+C glides back to stand. Tilts past 25 deg -> stops.
"""
import argparse, math, time
from collections import deque
from smbus2 import SMBus
import walk2 as w
w.Z_TRIM["FL"] = 3   # FL presses down 3 mm, turning only
from walk_straight2 import lean_in, back_to_stand
w.Z_TRIM["FR"] = 0   # keep the straight-walk FR press out of turns
from imu import IMU

TURN_STRIDE = 25.0     # mm each foot moves forward/back per step
SIDE_RATIO = 1.0       # sideways step / forward step = front-back foot spacing / left-right foot spacing
SIDE_SIGN = -1         # smaller shoulder number = foot moves to Milo's left (all four shoulders)
HIP_OFFSET = 55.0      # mm from the shoulder axis out to the leg (keeps foot height level)
SHOULDER_MAX = 8.0     # deg, never move a shoulder more than this from stand
BACK = 0.0             # mm per step, cancels creeping forward (see --back)
RIGHT = 0.0            # mm per step to Milo's right, cancels sliding left (see --right)
SLOW_DOWN = 25.0       # deg before the target where the steps start to shrink
STOP_EARLY = 2.0       # deg, starts its last step this far before the target (minus = after it)
STALL = 2.0            # s, stop if the heading has not improved by 1 deg in this long
TIMEOUT = 25.0         # give up after this many seconds


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def foot_servos(leg, x, z, side):
    """Servo angles for one leg. side = mm the foot moves toward Milo's left."""
    deg = clamp(math.degrees(math.atan2(side, z)), -SHOULDER_MAX, SHOULDER_MAX)
    outward = deg if leg[1] == "L" else -deg
    z += HIP_OFFSET * math.sin(math.radians(outward))      # swinging out lifts the foot, so reach down
    out = w.leg_servos(leg, x, z)
    out[leg + "-1"] = w.STAND[leg + "-1"] + SIDE_SIGN * deg
    return out


def side_check():
    with SMBus(w.I2C_BUS) as bus:
        w.init(bus)
        lean_in(bus)
        pose = now = w.ready_pose()
        try:
            for label, side in (("LEFT", 15), ("RIGHT", -15)):
                print(f"All feet should move to Milo's {label}")
                goal = dict(pose)
                for leg in w.LEGS:
                    x0, z0 = w.STAND_FOOT[leg[0]]
                    goal.update(foot_servos(leg, x0, z0 + w.Z_TRIM[leg], side))
                w.glide(bus, now, goal, 1.0)
                now = goal
                time.sleep(1.5)
        finally:
            back_to_stand(bus, now)


def turn(direction, angle):
    target = angle if direction == "left" else -angle        # + = left
    with SMBus(w.I2C_BUS) as bus:
        w.init(bus)
        lean_in(bus)
        print("Calibrating IMU, keep Milo still...")
        imu = IMU()
        imu.yaw = 0.0
        print(f"Turning {direction} {angle:.0f} deg on the spot, version 4, back {BACK:.0f}, right {RIGHT:.0f}  (Ctrl+C to stop)")

        last = w.ready_pose()
        recent = deque()             # yaw over the last step cycle, averages out the sway
        best, best_t = 0.0, 0.0      # furthest it has turned, and when
        stop_at = None
        t0 = time.time()
        try:
            while True:
                loop_start = time.time()
                t = loop_start - t0
                if imu.tilted():
                    print(f"\nTILT! roll {imu.roll:.1f} pitch {imu.pitch:.1f} -> back to stand")
                    break

                recent.append((t, imu.yaw))
                while recent[0][0] < t - w.PERIOD:
                    recent.popleft()
                heading = sum(y for _, y in recent) / len(recent)
                err = target - heading                       # + = still needs to go left

                if stop_at is None:
                    done = heading if target > 0 else -heading
                    if done > best + 1.0:
                        best, best_t = done, t
                    if t > w.PERIOD and done >= abs(target) - STOP_EARLY:
                        stop_at = t + 0.6
                    elif t > 3.0 and t - best_t > STALL:
                        print(f"\nStopped turning at {best:.0f} deg, so ending here")
                        stop_at = t + 0.6
                    elif t > TIMEOUT:
                        print("\nTimeout")
                        stop_at = t + 0.6
                elif t >= stop_at:
                    break

                ease = min(1.0, t / w.RAMP)
                if stop_at is not None:
                    ease *= clamp((stop_at - t) / 0.6, 0.0, 1.0)
                turn_step = TURN_STRIDE * ease * (1 if target > 0 else -1)      # full steps to the end

                for leg in w.LEGS:
                    x0, z0 = w.STAND_FOOT[leg[0]]
                    z0 += w.Z_TRIM[leg]
                    p = (t / w.PERIOD + w.PHASE[leg]) % 1.0
                    fwd = (turn_step if leg[1] == "R" else -turn_step) - BACK * abs(turn_step) / TURN_STRIDE
                    side = (turn_step if leg[0] == "F" else -turn_step) * SIDE_RATIO - RIGHT * abs(turn_step) / TURN_STRIDE
                    lift = ((w.LIFT_FRONT if leg[0] == "F" else w.LIFT) + w.LIFT_EXTRA[leg]) * ease
                    dx, dz = w.foot_offset(p, fwd, lift)
                    dy, _ = w.foot_offset(p, side, 0.0)
                    for name, ang in foot_servos(leg, x0 + dx, z0 + dz, dy).items():
                        w.write(bus, name, ang)
                        last[name] = ang

                print(f"heading {heading:+6.1f} / {target:+.0f} deg ", end="\r")
                time.sleep(max(0.0, w.DT - (time.time() - loop_start)))
        except KeyboardInterrupt:
            print("\nStopped.")
        finally:
            back_to_stand(bus, last)
            time.sleep(0.3)
            print(f"\nDone: turned {abs(imu.yaw):.1f} deg in {time.time() - t0:.0f}s (yaw {imu.yaw:+.1f}, + = left)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["left", "right", "side"])
    ap.add_argument("angle", nargs="?", type=float, default=90.0)
    ap.add_argument("--back", type=float, default=BACK)
    ap.add_argument("--right", type=float, default=RIGHT)
    ap.add_argument("--flip", action="store_true")
    o = ap.parse_args()
    BACK = clamp(o.back, -30.0, 30.0)
    RIGHT = clamp(o.right, -20.0, 20.0)
    if o.flip:
        SIDE_SIGN = -SIDE_SIGN
    if o.what == "side":
        side_check()
    else:
        turn(o.what, o.angle)
