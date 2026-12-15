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

with SMBus(5) as bus:
    for name, (board, ch) in SERVOS.items():
        r = bus.read_i2c_block_data(ADDR[board], 0x06 + 4 * ch, 4)
        if r[3] & 0x10 or (r[2] | (r[3] & 0x0F) << 8) == 0:
            print(f"{name:5}  off / never set")
            continue
        ticks = r[2] | (r[3] & 0x0F) << 8
        us = ticks * 20000 / 4096
        angle = (us - MIN_US) / (MAX_US - MIN_US) * MAX_ANGLE - TRIM.get(name, 0)
        print(f"{name:5}  {angle:6.1f} deg   ({us:.0f} us)")
