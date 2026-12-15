#!/usr/bin/env python3
"""
Milo walking: 2D inverse kinematics + Bezier foot swing, trot gait, IMU tilt cutoff.

Run `stand` first, then:
  python3 walk.py test [secs]   # all feet move 2 cm up/down together (check the IK)
  python3 walk.py trot [secs]   # trot in place (diagonal pairs lift, no stride)
  python3 walk.py walk [secs]   # trot forward
Ctrl+C at any time -> glides back to the stand pose.
Tilts past 25 deg -> stops and goes back to stand.
"""
import sys, math, time
from smbus2 import SMBus
from spotmicro_servos import SERVOS, PCA_ADDR, I2C_BUS, TRIM, angle_to_us, pca_set_pulse, pca_init
from imu import IMU

# ------------------------------------------------------------ robot geometry ---
L1, L2 = 105.0, 135.0              # thigh, shin (mm), pivot to pivot / knee to foot tip
# foot tip relative to thigh pivot in the stand pose: (x forward mm, z down mm)
STAND_FOOT = {"F": (-10.0, 200.0), "R": (-15.0, 195.0)}
Z_TRIM = {"FR": 0, "FL": 0, "RR": 0, "RL": 0}   # mm, + pushes that foot down

# stand pose (keep in sync with stand.py)
STAND = {
    "FR-1": 130, "FR-2": 105, "FR-3": 188,
    "FL-1": 135, "FL-2": 90,  "FL-3": 70,
    "RR-1": 135, "RR-2": 75, "RR-3": 185,
    "RL-1": 135, "RL-2": 45,  "RL-3": 65,
}

# servo directions: right side bigger number = thigh forward / knee bends more,
# left side is mirrored
SIDE_DIR = {"R": +1, "L": -1}

LEGS = ["FR", "FL", "RR", "RL"]
MAX_DEV = 60                       # never move a servo more than this from stand (deg)

# --------------------------------------------------------------- gait tuning ---
PERIOD = 0.7                       # seconds per full step cycle (lower = faster)
STRIDE = 45.0                      # mm of foot travel per step (walk mode)
STRIDE_SCALE = {"L": 1.0, "R": 1.0}   # lower R if it veers left, lower L if it veers right
LIFT = 30.0                        # mm foot lift during swing
LIFT_FRONT = 30.0
LIFT_EXTRA = {"FR": 0, "FL": 0, "RR": 0, "RL": 0}   # extra mm of lift per leg
TEST_AMP = 20.0                    # mm up/down in test mode
RAMP = 1.5                         # seconds to ease in / out
DT = 0.02                          # 50 Hz loop
PHASE = {"FR": 0.0, "RL": 0.0, "FL": 0.5, "RR": 0.5}   # diagonal pairs


# -------------------------------------------------------------------- IK ---
def ik(x, z):
    """Foot (x forward, z down) from thigh pivot -> (thigh deg, knee bend deg).
    thigh: 0 = straight down, + = forward. knee: 0 = straight, + = more bent.
    Knee points backward."""
    d = min(math.hypot(x, z), L1 + L2 - 5)
    c = (d * d - L1 * L1 - L2 * L2) / (2 * L1 * L2)
    q2 = math.acos(max(-1.0, min(1.0, c)))
    q1 = math.atan2(x, z) - math.atan2(L2 * math.sin(q2), L1 + L2 * math.cos(q2))
    return math.degrees(q1), math.degrees(q2)


STAND_Q = {leg: ik(*STAND_FOOT[leg[0]]) for leg in LEGS}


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
    """First half of the cycle: stance (foot slides back on the ground).
    Second half: swing (foot lifts along a Bezier curve and moves forward)."""
    if phase < 0.5:
        s = phase / 0.5
        return stride / 2 - stride * s, 0.0
    s = (phase - 0.5) / 0.5
    x = bez(-stride / 2, -stride / 2, stride / 2, stride / 2, s)
    up = bez(0, lift / 0.75, lift / 0.75, 0, s)     # peak height = lift
    return x, -up                                    # z is down, so lift is negative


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
            write(bus, name, start.get(name, end[name]) + (end[name] - start.get(name, end[name])) * t)
        time.sleep(DT)


# ------------------------------------------------------------------ main ---
def run(mode, secs):
    with SMBus(I2C_BUS) as bus:
        init(bus)
        for name, a in STAND.items():
            write(bus, name, a)
        print("Calibrating IMU, keep Milo still...")
        imu = IMU()
        print(f"Mode: {mode} for {secs:.0f}s  (Ctrl+C to stop)")

        last = dict(STAND)
        t0 = time.time()
        try:
            while True:
                loop_start = time.time()
                t = loop_start - t0
                if t >= secs:
                    break
                if imu.tilted():
                    print(f"\nTILT! roll {imu.roll:.1f} pitch {imu.pitch:.1f} -> back to stand")
                    break
                a = max(0.0, min(1.0, t / RAMP, (secs - t) / RAMP))   # ease in and out

                for leg in LEGS:
                    x0, z0 = STAND_FOOT[leg[0]]; z0 += Z_TRIM[leg]
                    if mode == "test":
                        dx, dz = 0.0, -TEST_AMP * a * math.sin(2 * math.pi * t / 2.0)
                    else:
                        p = (t / PERIOD + PHASE[leg]) % 1.0
                        dx, dz = foot_offset(p, STRIDE * STRIDE_SCALE[leg[1]] * a if mode == "walk" else 0.0, ((LIFT_FRONT if leg[0] == "F" else LIFT) + LIFT_EXTRA[leg]) * a)
                    for name, ang in leg_servos(leg, x0 + dx, z0 + dz).items():
                        write(bus, name, ang)
                        last[name] = ang

                print(f"t {t:4.1f}s  roll {imu.roll:5.1f}  pitch {imu.pitch:5.1f}", end="\r")
                time.sleep(max(0.0, DT - (time.time() - loop_start)))
        except KeyboardInterrupt:
            print("\nStopped.")
        finally:
            glide(bus, last, STAND)
            print("\nBack to stand.")


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args[0] not in ("test", "trot", "walk"):
        sys.exit(__doc__)
    run(args[0], float(args[1]) if len(args) > 1 else 10.0)
