#!/usr/bin/env python3
"""
Milo walking, version 2 (Dec 22: new horn positions).
Inverse kinematics + smooth foot swing. Diagonal pairs step in turn, and all four
feet share the ground between steps. IMU tilt cutoff at 25 deg.

Run `stand` first, then:
  python3 walk2.py legs           # BOX ONLY: lifts one foot at a time (FR, FL, RR, RL)
  python3 walk2.py test [secs]    # all feet move up/down together
  python3 walk2.py trot [secs]    # step in place
  python3 walk2.py walk [secs]    # walk forward

Try other settings for one run, without editing the file:
  --lift 40      foot lift, mm (max 50)
  --shift 10     how far the body leans forward over the feet, mm (-30 to 30)
  --stride 40    step length, mm (walk only, max 70)
  --period 0.9   seconds per full step cycle (bigger = slower)
Example:  python3 walk2.py trot 5 --lift 30 --shift 20

Ctrl+C at any time -> glides back to the stand pose.
"""
import argparse, math, time
from smbus2 import SMBus
from spotmicro_servos import SERVOS, PCA_ADDR, I2C_BUS, TRIM, angle_to_us, pca_set_pulse, pca_init
from imu import IMU

# --------------------------------------------------------------- gait tuning ---
PERIOD = 0.9        # seconds per full step cycle
DUTY = 0.6          # share of the cycle each foot is down (over 0.5 = all four down between steps)
STRIDE = 40.0       # mm of foot travel per step (walk mode)
LIFT = 30.0         # mm lift, back feet
LIFT_FRONT = 30.0   # mm lift, front feet
BODY_SHIFT = 30.0   # mm the body sits forward over the feet (moves weight off the back)
TEST_AMP = 20.0     # mm up/down in test mode
RAMP = 1.5          # seconds to ease in / out
DT = 0.02           # 50 Hz loop
PHASE = {"FR": 0.0, "RL": 0.0, "FL": 0.5, "RR": 0.5}      # diagonal pairs

# per-leg fixes, all neutral for the new horn positions
Z_TRIM = {"FR": 0, "FL": 0, "RR": 0, "RL": 0}             # mm, + pushes that foot down
LIFT_EXTRA = {"FR": 0, "FL": 0, "RR": 0, "RL": 0}         # extra mm of lift
STRIDE_SCALE = {"L": 1.0, "R": 1.0}

# ------------------------------------------------------------ robot geometry ---
L1, L2 = 105.0, 135.0              # thigh, shin (mm)
# foot tip relative to thigh pivot in the stand pose: (x forward mm, z down mm)
FOOT_AT_STAND = {"F": (-10.0, 200.0), "R": (-15.0, 201.0)}

# same values as ~/stand.py
STAND = {
    "FR-1": 132, "FR-2": 95,  "FR-3": 188,
    "FL-1": 147, "FL-2": 175, "FL-3": 70,
    "RR-1": 117, "RR-2": 170, "RR-3": 180,
    "RL-1": 132, "RL-2": 92,  "RL-3": 70,
}
SIDE_DIR = {"R": +1, "L": -1}      # right: bigger = thigh forward / knee bends more; left mirrored
LEGS = ["FR", "FL", "RR", "RL"]
MAX_DEV = 60                       # never move a servo more than this from stand (deg)


def shifted(shift):
    """Body forward by `shift` mm = feet back by `shift` mm."""
    return {k: (x - shift, z) for k, (x, z) in FOOT_AT_STAND.items()}


STAND_FOOT = shifted(BODY_SHIFT)   # where the feet sit while walking


# -------------------------------------------------------------------- IK ---
def ik(x, z):
    """Foot (x forward, z down) from thigh pivot -> (thigh deg, knee bend deg).
    thigh: 0 = straight down, + = forward. knee: 0 = straight, + = more bent."""
    d = min(math.hypot(x, z), L1 + L2 - 5)
    c = (d * d - L1 * L1 - L2 * L2) / (2 * L1 * L2)
    q2 = math.acos(max(-1.0, min(1.0, c)))
    q1 = math.atan2(x, z) - math.atan2(L2 * math.sin(q2), L1 + L2 * math.cos(q2))
    return math.degrees(q1), math.degrees(q2)


STAND_Q = {leg: ik(*FOOT_AT_STAND[leg[0]]) for leg in LEGS}


def leg_servos(leg, x, z):
    q1, q2 = ik(x, z)
    q1s, q2s = STAND_Q[leg]
    d = SIDE_DIR[leg[1]]
    out = {}
    for name, delta in ((leg + "-2", q1 - q1s), (leg + "-3", q2 - q2s)):
        delta = max(-MAX_DEV, min(MAX_DEV, d * delta))
        out[name] = max(0, min(270, STAND[name] + delta))
    return out


# ------------------------------------------------------- foot trajectory ---
def bez(p0, p1, p2, p3, s):
    u = 1 - s
    return u**3 * p0 + 3 * u**2 * s * p1 + 3 * u * s**2 * p2 + s**3 * p3


def foot_offset(phase, stride, lift):
    """phase 0..DUTY: foot on the ground, sliding back.
    phase DUTY..1: foot in the air, swinging forward.
    The lift starts and ends at zero speed, so the foot lands softly."""
    if phase < DUTY:
        return stride / 2 - stride * phase / DUTY, 0.0
    s = (phase - DUTY) / (1 - DUTY)
    x = bez(-stride / 2, -stride / 2, stride / 2, stride / 2, s)
    return x, -lift * math.sin(math.pi * s) ** 2           # z is down, so lift is negative


# ---------------------------------------------------------------- servos ---
def init(bus):
    for addr in PCA_ADDR.values():
        if bus.read_byte_data(addr, 0xFE) != 121:   # only re-init if not already at 50 Hz
            pca_init(bus, addr)


def write(bus, name, angle):
    board, ch = SERVOS[name]
    pca_set_pulse(bus, PCA_ADDR[board], ch, angle_to_us(angle + TRIM.get(name, 0)))


def glide(bus, start, end, secs=0.8):
    steps = max(1, int(secs / DT))
    for i in range(1, steps + 1):
        t = i / steps
        for name in end:
            a = start.get(name, end[name])
            write(bus, name, a + (end[name] - a) * t)
        time.sleep(DT)


def ready_pose():
    """Servo angles with the body shifted, all feet down."""
    pose = dict(STAND)
    for leg in LEGS:
        x, z = STAND_FOOT[leg[0]]
        pose.update(leg_servos(leg, x, z + Z_TRIM[leg]))
    return pose


# ------------------------------------------------------------------ main ---
def lift_each_leg(bus, last):
    for leg in LEGS:
        lift = (LIFT_FRONT if leg[0] == "F" else LIFT) + LIFT_EXTRA[leg]
        x, z = STAND_FOOT[leg[0]]
        up = leg_servos(leg, x, z + Z_TRIM[leg] - lift)
        down = {n: last[n] for n in up}
        print(f"{leg}: lifting {lift:.0f} mm   " + "   ".join(f"{n} {down[n]:.0f} -> {up[n]:.0f}" for n in up))
        last.update(up)
        glide(bus, down, up, 0.6)
        time.sleep(0.8)
        glide(bus, up, down, 0.6)
        last.update(down)
        time.sleep(0.4)


def run(mode, secs):
    with SMBus(I2C_BUS) as bus:
        init(bus)
        for name, a in STAND.items():
            write(bus, name, a)
        print("Calibrating IMU, keep Milo still...")
        imu = IMU()
        last = dict(STAND)
        tilt = {"FR+RL up": [], "FL+RR up": []}
        try:
            ready = ready_pose()
            last = dict(ready)
            glide(bus, STAND, ready, 1.0)
            if mode == "legs":
                lift_each_leg(bus, last)
                return
            print(f"{mode} {secs:.0f}s   lift {LIFT:.0f}  shift {BODY_SHIFT:.0f}  stride "
                  f"{STRIDE if mode == 'walk' else 0:.0f}  period {PERIOD}   (Ctrl+C to stop)")
            yaw0 = getattr(imu, "yaw", 0.0)
            t0 = time.time()
            while True:
                loop_start = time.time()
                t = loop_start - t0
                if t >= secs:
                    break
                if imu.tilted():
                    print(f"\nTILT! roll {imu.roll:.1f} pitch {imu.pitch:.1f} -> back to stand")
                    break
                a = max(0.0, min(1.0, t / RAMP, (secs - t) / RAMP))      # ease in and out
                for leg in LEGS:
                    x0, z0 = STAND_FOOT[leg[0]]
                    z0 += Z_TRIM[leg]
                    if mode == "test":
                        dx, dz = 0.0, -TEST_AMP * a * math.sin(2 * math.pi * t / 2.0)
                    else:
                        p = (t / PERIOD + PHASE[leg]) % 1.0
                        lift = (LIFT_FRONT if leg[0] == "F" else LIFT) + LIFT_EXTRA[leg]
                        stride = STRIDE * STRIDE_SCALE[leg[1]] if mode == "walk" else 0.0
                        dx, dz = foot_offset(p, stride * a, lift * a)
                    for name, ang in leg_servos(leg, x0 + dx, z0 + dz).items():
                        write(bus, name, ang)
                        last[name] = ang
                if mode != "test" and a >= 1.0:
                    if (t / PERIOD) % 1.0 >= DUTY:
                        tilt["FR+RL up"].append((imu.roll, imu.pitch))
                    elif (t / PERIOD + 0.5) % 1.0 >= DUTY:
                        tilt["FL+RR up"].append((imu.roll, imu.pitch))
                print(f"t {t:4.1f}s  roll {imu.roll:5.1f}  pitch {imu.pitch:5.1f}", end="\r")
                time.sleep(max(0.0, DT - (time.time() - loop_start)))
            print()
            for pair, v in tilt.items():
                if v:
                    print(f"  {pair}:  average roll {sum(r for r, _ in v) / len(v):+.1f}"
                          f"   pitch {sum(q for _, q in v) / len(v):+.1f}")
            if mode != "test" and hasattr(imu, "yaw"):
                print(f"  turned {imu.yaw - yaw0:+.1f} deg  (+ = left)")
        except KeyboardInterrupt:
            print("\nStopped.")
        finally:
            glide(bus, last, STAND)
            print("Back to stand.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["legs", "test", "trot", "walk"])
    ap.add_argument("secs", nargs="?", type=float, default=5.0)
    ap.add_argument("--lift", type=float)
    ap.add_argument("--shift", type=float, default=BODY_SHIFT)
    ap.add_argument("--stride", type=float, default=STRIDE)
    ap.add_argument("--period", type=float, default=PERIOD)
    o = ap.parse_args()
    if o.lift is not None:
        LIFT = LIFT_FRONT = max(0.0, min(50.0, o.lift))
    BODY_SHIFT = max(-30.0, min(30.0, o.shift))
    STAND_FOOT = shifted(BODY_SHIFT)
    STRIDE = max(0.0, min(70.0, o.stride))
    PERIOD = max(0.5, o.period)
    run(o.mode, o.secs)
