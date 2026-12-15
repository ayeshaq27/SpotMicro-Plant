#!/usr/bin/env python3
"""
SpotMicro servo setter for RDK X5 + two PCA9685 boards.

Rear servos -> PCA#1 (0x40, top plate), front servos -> PCA#2 (0x41, bottom plate).

Usage examples:
  python3 spotmicro_servos.py scan            # check both PCA9685 boards answer on I2C
  python3 spotmicro_servos.py center          # move all 12 servos to 90 deg, one at a time
  python3 spotmicro_servos.py all 90          # same as center, any angle
  python3 spotmicro_servos.py set FL-3 120    # move one servo
  python3 spotmicro_servos.py leg FL 90       # move all 3 servos on one leg
  python3 spotmicro_servos.py off             # stop sending pulses (servos go limp)

Needs:  pip3 install smbus2   (run with sudo if you get a permission error on /dev/i2c-*)
"""

import sys
import time

from smbus2 import SMBus

# ---------------------------------------------------------------- settings ---
I2C_BUS = 5          # check with: i2cdetect -l   then   sudo i2cdetect -y -r <bus>
PCA_ADDR = {
    1: 0x40,          # PCA#1 (top plate, REAR legs)   - no jumpers
    2: 0x41,          # PCA#2 (bottom plate, FRONT legs) - A0 bridged
}

PWM_FREQ = 50        # Hz, standard for hobby servos
MIN_US = 500         # pulse width at 0 deg   (check your servo's datasheet)
MAX_US = 2500        # pulse width at MAX_ANGLE (270 deg)
MAX_ANGLE = 270
STEP_DELAY = 0.3     # seconds between servos, so they don't all spike current at once

# name: (pca board, channel)  - matches the tape labels, e.g. "FL-3 · P1·2"
SERVOS = {
    "RR-3": (1, 0),  "RR-2": (1, 1),  "RR-1": (1, 2),
    "RL-3": (1, 4),  "RL-2": (1, 5),  "RL-1": (1, 6),
    "FR-3": (2, 10), "FR-2": (2, 11), "FR-1": (2, 12),
    "FL-3": (2, 13), "FL-2": (2, 14), "FL-1": (2, 15),
}

# Per-servo trim in degrees, filled in later during calibration
# (e.g. if FL-1 looks 4 deg off at 90, set "FL-1": -4)
TRIM = {name: 0 for name in SERVOS}
TRIM["RL-1"] = 0   # re-seated after getting stuck, Dec 3

# ------------------------------------------------------------- PCA9685 ---
MODE1, MODE2, PRESCALE, LED0_ON_L = 0x00, 0x01, 0xFE, 0x06


def pca_init(bus, addr, freq=PWM_FREQ):
    prescale = round(25_000_000 / (4096 * freq)) - 1
    bus.write_byte_data(addr, MODE1, 0x10)        # sleep so prescale can be set
    bus.write_byte_data(addr, PRESCALE, prescale)
    bus.write_byte_data(addr, MODE2, 0x04)        # totem-pole outputs
    bus.write_byte_data(addr, MODE1, 0x00)        # wake
    time.sleep(0.005)
    bus.write_byte_data(addr, MODE1, 0xA0)        # restart + auto-increment


def pca_set_pulse(bus, addr, channel, pulse_us):
    ticks = int(pulse_us * PWM_FREQ * 4096 / 1_000_000)
    ticks = max(0, min(4095, ticks))
    bus.write_i2c_block_data(addr, LED0_ON_L + 4 * channel,
                             [0, 0, ticks & 0xFF, ticks >> 8])


def pca_channel_off(bus, addr, channel):
    bus.write_i2c_block_data(addr, LED0_ON_L + 4 * channel, [0, 0, 0, 0x10])


# ------------------------------------------------------------- helpers ---
def angle_to_us(angle):
    angle = max(0, min(MAX_ANGLE, angle))
    return MIN_US + (MAX_US - MIN_US) * angle / MAX_ANGLE


def set_servo(bus, name, angle):
    board, ch = SERVOS[name]
    target = angle + TRIM[name]
    pca_set_pulse(bus, PCA_ADDR[board], ch, angle_to_us(target))
    print(f"{name:5s} PCA#{board} ch{ch} -> {target:.0f} deg")


def init_boards(bus):
    for board, addr in PCA_ADDR.items():
        try:
            pca_init(bus, addr)
        except OSError:
            sys.exit(f"PCA#{board} not found at 0x{addr:02X} on bus {I2C_BUS}. "
                     f"Run 'python3 {sys.argv[0]} scan' to check wiring/address.")


def scan(bus):
    for board, addr in PCA_ADDR.items():
        try:
            bus.read_byte_data(addr, MODE1)
            print(f"PCA#{board} OK at 0x{addr:02X}")
        except OSError:
            print(f"PCA#{board} MISSING at 0x{addr:02X}")


def main():
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)

    cmd = args[0].lower()
    with SMBus(I2C_BUS) as bus:
        if cmd == "scan":
            scan(bus)
            return

        if cmd == "off":
            for board, ch in SERVOS.values():
                pca_channel_off(bus, PCA_ADDR[board], ch)
            print("All servo outputs off.")
            return

        init_boards(bus)

        if cmd in ("center", "all"):
            angle = float(args[1]) if cmd == "all" else 90
            for name in SERVOS:
                set_servo(bus, name, angle)
                time.sleep(STEP_DELAY)

        elif cmd == "set":
            name, angle = args[1].upper(), float(args[2])
            if name not in SERVOS:
                sys.exit(f"Unknown servo {name}. Options: {', '.join(SERVOS)}")
            set_servo(bus, name, angle)

        elif cmd == "leg":
            leg, angle = args[1].upper(), float(args[2])
            names = [n for n in SERVOS if n.startswith(leg + "-")]
            if not names:
                sys.exit("Leg must be FL, FR, RL or RR")
            for name in names:
                set_servo(bus, name, angle)
                time.sleep(STEP_DELAY)

        else:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
