#!/usr/bin/env python3
"""
Milo's full demo with the Dec 25 walk and turns. This is the one to run.

Run `stand` first, then:
  python3 demo_dec25.py --no-send    # test, no WhatsApp message
  python3 demo_dec25.py              # the real thing

Runs plant_demo_np.py (flag, scan, message) with walk3_dec26.py and turn_dec25.py.
"""
import os, runpy
HOME = os.path.dirname(os.path.abspath(__file__))

import walk3_dec26                      # sets the crouch, timing and side step
import walk_straight2 as ws
import demo_np as d

ws.AIM = 0.0                            # walk straight, no extra 5 deg on the turns
d.TURN3 = os.path.join(HOME, "turn_dec25.py")
d.TURN_EXTRA = []

runpy.run_path(os.path.join(HOME, "plant_demo_np.py"), run_name="__main__")
