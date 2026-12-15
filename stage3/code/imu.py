#!/usr/bin/env python3
import math, time, threading
from smbus2 import SMBus

BUS, ADDR = 0, 0x68
ROLL_OFF, PITCH_OFF = 0.8, 1.6   # readings in stand pose

def s16(h, l):
    v = (h << 8) | l
    return v - 65536 if v > 32767 else v

class IMU:
    def __init__(self):
        self.bus = SMBus(BUS)
        self.bus.write_byte_data(ADDR, 0x6B, 0x00)   # wake up
        self.bus.write_byte_data(ADDR, 0x1A, 0x03)   # low-pass filter
        time.sleep(0.1)
        bx = by = bz = 0
        for _ in range(200):                          # gyro calibration, keep still
            _, _, _, gx, gy, gz = self._read()
            bx += gx; by += gy; bz += gz
            time.sleep(0.005)
        self.bx, self.by = bx / 200, by / 200
        self.bz = bz / 200
        self.yaw = 0.0                                # deg, + = turned left
        ax, ay, az, *_ = self._read()
        self._roll = math.degrees(math.atan2(ay, az))
        self._pitch = math.degrees(math.atan2(-ax, math.hypot(ay, az)))
        self._t = time.time()
        threading.Thread(target=self._loop, daemon=True).start()

    def _read(self):
        d = self.bus.read_i2c_block_data(ADDR, 0x3B, 14)
        ax, ay, az = (s16(d[i], d[i+1]) / 16384.0 for i in (0, 2, 4))
        gx, gy, gz = (s16(d[i], d[i+1]) / 131.0 for i in (8, 10, 12))
        return -ax, ay, -az, -gx, gy, -gz   # IMU upside down, X to rear

    def _loop(self):
        while True:
            try:
                ax, ay, az, gx, gy, gz = self._read()
            except OSError:
                time.sleep(0.02)
                continue
            now = time.time(); dt = now - self._t; self._t = now
            acc_roll = math.degrees(math.atan2(ay, az))
            acc_pitch = math.degrees(math.atan2(-ax, math.hypot(ay, az)))
            self._roll = 0.98 * (self._roll + (gx - self.bx) * dt) + 0.02 * acc_roll
            self._pitch = 0.98 * (self._pitch + (gy - self.by) * dt) + 0.02 * acc_pitch
            self.yaw += (gz - self.bz) * dt
            time.sleep(0.01)

    @property
    def roll(self):
        return self._roll - ROLL_OFF

    @property
    def pitch(self):
        return self._pitch - PITCH_OFF

    def tilted(self, limit=25):
        return abs(self.roll) > limit or abs(self.pitch) > limit

if __name__ == "__main__":
    print("Keep Milo still, calibrating gyro...")
    imu = IMU()
    while True:
        flag = "  TILT!" if imu.tilted() else "       "
        print(f"roll {imu.roll:6.1f}   pitch {imu.pitch:6.1f}{flag}", end="\r")
        time.sleep(0.05)
