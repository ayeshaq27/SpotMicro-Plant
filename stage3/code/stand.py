import time
from smbus2 import SMBus

ADDR = {1: 0x40, 2: 0x41}
SERVOS = {
    "RR-3": (1, 0),  "RR-2": (1, 1),  "RR-1": (1, 2),
    "RL-3": (1, 4),  "RL-2": (1, 5),  "RL-1": (1, 6),
    "FR-3": (2, 10), "FR-2": (2, 11), "FR-1": (2, 12),
    "FL-3": (2, 13), "FL-2": (2, 14), "FL-1": (2, 15),
}
TRIM = {"RL-1": 0}
MIN_US, MAX_US, MAX_ANGLE = 500, 2500, 270

STAND = {
    "FR-1": 132, "FR-2": 95, "FR-3": 188,
    "FL-1": 140, "FL-2": 175,  "FL-3": 70,
    "RR-1": 117, "RR-2": 170,  "RR-3": 180,
    "RL-1": 132, "RL-2": 100, "RL-3": 70,
}
DURATION, STEPS = 2.0, 40

def init(bus, a):
    if bus.read_byte_data(a, 0xFE) == 121:
        return
    old = bus.read_byte_data(a, 0x00)
    bus.write_byte_data(a, 0x00, (old & 0x7F) | 0x10)
    bus.write_byte_data(a, 0xFE, 121)
    bus.write_byte_data(a, 0x00, old & 0xEF)
    time.sleep(0.005)
    bus.write_byte_data(a, 0x00, (old & 0xEF) | 0xA0)

def write(bus, name, angle):
    board, ch = SERVOS[name]
    a = max(0, min(MAX_ANGLE, angle + TRIM.get(name, 0)))
    ticks = int((MIN_US + a / MAX_ANGLE * (MAX_US - MIN_US)) * 4096 / 20000)
    bus.write_i2c_block_data(ADDR[board], 0x06 + 4 * ch, [0, 0, ticks & 0xFF, ticks >> 8])

def read(bus, name):
    board, ch = SERVOS[name]
    r = bus.read_i2c_block_data(ADDR[board], 0x06 + 4 * ch, 4)
    ticks = r[2] | (r[3] & 0x0F) << 8
    if r[3] & 0x10 or ticks == 0:
        return None
    us = ticks * 20000 / 4096
    return (us - MIN_US) / (MAX_US - MIN_US) * MAX_ANGLE - TRIM.get(name, 0)

with SMBus(5) as bus:
    for a in ADDR.values():
        init(bus, a)
    start = {}
    for name in STAND:
        cur = read(bus, name)
        if cur is None:
            write(bus, name, STAND[name])
            time.sleep(0.3)
            cur = STAND[name]
        start[name] = cur
    for i in range(1, STEPS + 1):
        t = i / STEPS
        for name in STAND:
            write(bus, name, start[name] + (STAND[name] - start[name]) * t)
        time.sleep(DURATION / STEPS)
    print("Standing pose set.")
