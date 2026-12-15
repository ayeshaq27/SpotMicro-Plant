#!/usr/bin/env python3
"""Boot screen for Milo's 16x2 LCD: name on line 1, current IP on line 2.

Waits up to 60 s for the network at boot, then leaves the text on screen.
Run it again by hand after switching Wi-Fi:  python3 ~/lcd_boot.py
"""
import socket
import subprocess
import time

from RPLCD.i2c import CharLCD

I2C_PORT = 5        # same bus as i2cdetect -y -r 5
LCD_ADDR = 0x27
WAIT_SECONDS = 60


def get_ip():
    # Ask the OS which local address it would use to reach the internet (no data is sent).
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if not ip.startswith("127."):
                return ip
    except OSError:
        pass
    # Fallback: first address from hostname -I (works on a network with no internet).
    try:
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=2).stdout.split()
        return next((a for a in out if "." in a and not a.startswith("127.")), None)
    except Exception:
        return None


def main():
    lcd = CharLCD(i2c_expander="PCF8574", address=LCD_ADDR, port=I2C_PORT, cols=16, rows=2)
    lcd.clear()
    lcd.write_string("Milo online!")

    ip = None
    deadline = time.time() + WAIT_SECONDS
    while time.time() < deadline:
        ip = get_ip()
        if ip:
            break
        lcd.cursor_pos = (1, 0)
        lcd.write_string("Waiting for net ")
        time.sleep(2)

    lcd.cursor_pos = (1, 0)
    lcd.write_string((ip or "No network").ljust(16)[:16])
    lcd.close(clear=False)


if __name__ == "__main__":
    main()
