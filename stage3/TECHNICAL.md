# Milo — Stage 3 technical documentation

## Architecture

```mermaid
flowchart LR
    CAM[GS130W camera<br/>MIPI, 640x480 NV12] --> MK[marker.py<br/>rotate + unsquash to 753x640]
    MK --> FLAG[marker_np.py<br/>pink flag + black X, distance in cm]
    MK --> LEAF[plant_demo_np.py<br/>find and straighten the leaf photo]
    LEAF --> MODEL[ResNet18 INT8<br/>BPU, 160x160 NV12]
    FLAG --> DEMO[milo_ros_demo.py<br/>ROS 2 node /milo_demo]
    MODEL --> DEMO
    IMU[GY-521 MPU6050<br/>I2C bus 0] --> IMUPY[imu.py<br/>roll / pitch / yaw, 100 Hz thread]
    IMUPY --> GAIT[walk3_dec26.py / turn_dec25.py<br/>IK + Bezier, 50 Hz]
    DEMO --> GAIT
    GAIT --> PCA[2x PCA9685<br/>I2C bus 5] --> SERVOS[12x DS3225 servos]
    DEMO --> LCD[16x2 LCD<br/>I2C bus 5, 0x27]
    DEMO -->|/milo/diagnosis| ALERT[milo_ros_alert.py<br/>ROS 2 node /farmer_alert]
    ALERT -->|/milo/alert_result| DEMO
    DEMO -->|/milo/status| MON[milo_ros_monitor.py<br/>ROS 2 node /milo_monitor]
    ALERT --> UPLIFT[Uplift AI<br/>Urdu voice note]
    ALERT --> WA[WhatsApp Cloud API<br/>photo + text + voice]
```

**Demo flow (`milo_ros_demo.py`):**

1. Load the model, open the camera and calibrate the IMU.
2. Walk straight with heading correction until the flag is within 40 cm (3 close sightings within 0.6 s).
3. Return to stand, wait 3 s, then turn 90° to the plant, measured by the IMU.
4. Look for the leaf, up to 3 tries.
5. Watch the leaf live for 35 s. Every look runs the model twice on the BPU (normal and mirrored view), and all looks are averaged.
6. If the average is at least 80% sure, publish the diagnosis. The alert node messages the farmer and publishes the result.
7. Turn back to the row by the angle the IMU measured, and stop.

The LCD shows each step.

### ROS 2 nodes and topics

All topics use `std_msgs/String`.

| Topic | From | To | Content |
| --- | --- | --- | --- |
| `/milo/status` | `/milo_demo` | `/milo_monitor` | What Milo is doing now, same text as the LCD |
| `/milo/diagnosis` | `/milo_demo` | `/farmer_alert`, `/milo_monitor` | JSON: `class`, `confidence`, `image`, `send` |
| `/milo/alert_result` | `/farmer_alert` | `/milo_demo`, `/milo_monitor` | JSON: `ok`, `info` |

The walking loop stays inside one process, so ROS 2 messages can't delay the servos. If the alert node isn't running, the demo sends the message directly.

### Concurrent workloads

- **While walking:** the 50 Hz gait loop, the flag detector on every camera frame, and the 100 Hz IMU thread.
- **While watching the leaf:** BPU inference in the main thread, and the camera thread that feeds it and draws the live browser view.
- **In the background:** the LCD writer, the ROS 2 node and the alert sender, so none of them hold up walking or scanning.

### Multi-sensor timing

The camera and IMU each run in their own thread and keep their latest reading. The gait loop reads both every 20 ms and never waits for either one. If the camera gives no new frame for 1 s while walking, Milo stops. The IMU is recalibrated at the start of every turn. While Milo stands still to scan, any gyro drift is dropped.

## Files

| File | What it does |
| --- | --- |
| `milo_ros_demo.py` | **The full demo** as a ROS 2 node. Runs `demo_dec25.py` and publishes status and diagnosis |
| `milo_ros_alert.py` | ROS 2 node that messages the farmer when a diagnosis arrives |
| `milo_ros_monitor.py` | ROS 2 node that prints every Milo topic |
| `demo_dec25.py` | The same demo without ROS 2. Joins the final walk and turns to `plant_demo_np.py` |
| `plant_demo_np.py` | Demo steps, leaf photo finder, 35 s live watch and browser view |
| `demo_np.py` | Walk-to-flag logic, LCD writer, safety stops and the camera web page (port 8080) |
| `walk3_dec26.py` | Final walk: lower crouch, small sideways step. Settings on top of `walk2.py` |
| `walk2.py` | 2D leg inverse kinematics, Bézier foot swing, diagonal trot |
| `walk_straight2.py` | PI heading correction from the IMU yaw |
| `turn_dec25.py` | Final turn settings on top of `turn3.py` |
| `turn3.py` | Turn on the spot until the IMU reaches the target angle |
| `marker_np.py`, `marker_np_cal.json` | Pink flag detector with distance, and its calibration |
| `marker.py` | Camera wrapper (white-balance settle, rotate, unsquash) |
| `scan_np.py` | BPU model wrapper and leaf scan. Also runs alone, standing still |
| `alert.py`, `farmer_msgs.py` | Urdu/English farmer messages, Uplift voice notes, WhatsApp and Telegram senders |
| `spotmicro_servos.py` | PCA9685 driver and servo map. `scan`, `set <servo> <angle>`, `leg`, `off` |
| `stand.py` | Glides all 12 servos to the stand pose over 2 s |
| `imu.py` | MPU6050 reader: gyro bias calibration, complementary filter, `tilted()` at 25° |
| `lcd_boot.py` | Boot screen: "Milo online!" and the board's IP (systemd service `lcd-boot.service`) |
| `predict_x5.py`, `classes.txt` | Run the model on one image file, and the 38 class names |
| `plant_resnet18_160_bayese_nv12.bin` | The compiled INT8 model for the X5's BPU |

## Interfaces

### I2C map

| Bus | Address | Device |
| --- | --- | --- |
| 5 (pins 3/5) | 0x40 | PCA9685 #1, top plate, rear legs (no address jumper) |
| 5 | 0x41 | PCA9685 #2, bottom plate, front legs (A0 bridged) |
| 5 | 0x27 | 16x2 LCD (PCF8574 backpack, VCC on 5 V) |
| 0 (pins 27/28) | 0x68 | GY-521 MPU6050 IMU |

### Servo channels

Left and right are from Milo's point of view. -1 = shoulder, -2 = thigh, -3 = knee/foot.

| Leg | -3 | -2 | -1 | Board |
| --- | --- | --- | --- | --- |
| Rear right (RR) | ch0 | ch1 | ch2 | 0x40 |
| Rear left (RL) | ch4 | ch5 | ch6 | 0x40 |
| Front right (FR) | ch10 | ch11 | ch12 | 0x41 |
| Front left (FL) | ch13 | ch14 | ch15 | 0x41 |

Servo pulses run at 50 Hz, 500–2500 µs over 0–270°.

### Power

2S 7.4 V LiPo (5200 mAh) → rocker switch → three buck converters: two for the servo boards and one set to 5 V for the X5.

### Model input and output

- **Input:** 1×3×160×160, fed as NV12. Normalization (ImageNet mean/std) is built into the compiled model.
- **Output:** 38 logits. Softmax is applied on the CPU. Class order is in `classes.txt` (alphabetical PlantVillage folder names).
- **Conversion:** PyTorch → ONNX → `hb_mapper makertbin` (OpenExplorer X5 toolchain Docker), INT8 with 114 calibration images. Cosine similarity of the quantized output: 0.9997.

## Calibration

| What | Value | How it was set |
| --- | --- | --- |
| Stand pose (`stand.py`) | FR 132/95/188, FL 140/175/70, RR 117/170/180, RL 132/100/70 (shoulder/thigh/foot) | Set one joint at a time with `spotmicro_servos.py set`, matching legs by eye |
| Servo directions | Right side: bigger angle = thigh forward, knee bends more. Left side mirrored | Direction test on Dec 14 |
| Leg lengths | Thigh 105 mm, shin 135 mm | Measured pivot to pivot |
| Stand foot position | Front (−10, 200) mm, rear (−15, 201) mm from the thigh pivot | Used by the IK in `walk2.py` |
| IMU offsets | Roll 0.8°, pitch 1.6° | Read in the stand pose after the IMU was screwed in. Mounted upside down, X to the rear |
| Gyro bias | 200 samples at startup | Automatic. Keep Milo still for the first second |
| Gait (`walk3_dec26.py`) | Period 0.9 s, each foot down 75% of the time, stride 45 mm, lift 30 mm (+8 mm front), crouch 40 mm, lean 20 mm | Tuned on a wood floor with no-skid pads on all four feet |
| Sideways step | `SIDE = 0.15` | Cancels sliding to the left. Tuned by eye |
| Turns (`turn_dec25.py`) | `BACK = -14`, asks for 5° less | Measured 96° left and 95° right for 90° targets before the 5° fix. The demo takes another 5° off right turns (`RIGHT_EXTRA` in `plant_demo_np.py`) |
| Heading correction | KP 1.2, KI 0.15, max 18 mm | Set in `walk_straight2.py` |
| Camera | 3 s white-balance settle, width stretched to 753 px | The sensor is 1088×1280, scaled to 640×480, which squashes it |
| Leaf photo finder | A dark square with lighter paper around it | Does not depend on leaf colour. The paper colour is used to correct the white balance |
| Flag distance | `k = 2650` (note height in px × distance in cm), stops at 40 cm | `marker_np.py calibrate 50`, flag exactly 50 cm from the camera |

## Safety

- **Software limits:**
  - Every servo command is clamped to 0–270°.
  - Walking and turning can't move a thigh or knee more than 60° from the stand pose (`MAX_DEV`).
  - Turns can't move a shoulder more than 8° (`SHOULDER_MAX`).
  - IK reach is capped 5 mm short of a fully straight leg.
- **Tilt cutoff:** past 25° of roll or pitch, the walk, turn and demo scripts stop and glide back to stand.
- **Timeouts:** the walk gives up after 40 s without a flag. A turn ends after 25 s, or when the heading stops changing for 2 s.
- **Camera loss:** Milo stops walking if there is no new camera frame for 1 s.
- **Ctrl+C:** glides back to stand, never stops mid-step.
- **Emergency stop:** the rocker switch on the rear cover cuts battery power to all three buck converters.
- **Battery:** checked with a multimeter before each session. Charge at about 7.0 V, balance mode.
- **Privacy:** keys live only in `~/milo_secrets.env` on the X5 (`chmod 600`), which is ignored by git.
- **Farmer advice:** messages only ever say to consult an agriculture expert. They never name a pesticide or a dose.

## Known issues

- **Loose servo horn screws are the biggest mechanical problem.** If even one horn screw is a little loose, that leg sits at the wrong angle, which throws off the balance and walk of the whole robot. On Milo, the centre screw on the front left shoulder kept working loose, so the servo shaft turned inside the horn. Glue did not fix it. Two things did: reprinting the shoulder joints with screw holes, so the horn screws straight onto the part, and using threadlock on the centre screw. The rear left thigh (RL-2) still has a little play. **Check every horn screw and the stand pose before each session.**
- **Milo has to walk in a low crouch.** Standing even a little higher makes the body sway more and the walk less stable. The final walk and turns crouch 40 mm below the stand pose, with each foot on the ground 75% of the time. The idea came from [mike4192's spotMicro](https://github.com/mike4192/spotMicro), which walks lower than Milo did at first.
- **Printed photos can lose disease detail.** Home prints of potato early blight and corn common rust were read as late blight and gray leaf spot. The potato image was classified correctly from the original file and from a phone screen. A real fix is fine-tuning on photos taken through Milo's own camera.
- **The model can be confidently wrong.** Averaging 35 s of looks and the 80% cutoff reduce this, but don't remove it.
- **The model was trained on PlantVillage only:** single leaves on plain backgrounds, not field photos. The demo looks for a printed photo on paper, so real leaves need the green leaf finder in `marker.py` instead.
- **Drift can change between sessions.** If Milo slides sideways, adjust `SIDE` in `walk3_dec26.py`.
- **Tuned for a wood floor** with no-skid pads on all four feet. Other floors will need new settings.
- **Heat:** the body has vents but no fan. The X5 reached 77 °C running YOLO in an early test.
- **The camera is one program at a time.** Only one script can open it, and the ROS `mipi_cam` node locks it too.
- **WhatsApp limits:** the 24-hour rule applies (send Milo's number a message before a demo), and the test access token expires.

## Failure recovery

| Problem | Fix |
| --- | --- |
| **Milo loses balance, walks badly, or a leg sits wrong in stand** | Check the servo horn screws first. Even one slightly loose horn upsets the whole walk. Glue did not hold. Use a printed joint with screw holes and screw the horn onto it, then put threadlock on the centre screw that holds the horn on the servo shaft, tighten it and leave it to set for a full day. Then find the new angle with `spotmicro_servos.py set` and update `STAND` in `stand.py`, `walk2.py`, `walk3_dec26.py` and `turn_dec25.py` |
| Body sways from side to side while walking | Milo is probably standing too high. Keep the 40 mm crouch: the `z - 40` in `STAND_FOOT`, set the same in both `walk3_dec26.py` and `turn_dec25.py` |
| "Could not open the MIPI camera" | Another script or a ROS camera launch is using it. Stop it (`pkill -f mipi_cam`, or Ctrl+C the other script) and retry |
| Picture looks yellow or blue | The white balance needs time to settle. `marker.py` waits 3 s when it opens the camera |
| `PCA#1 not found at 0x40` | Run `python3 spotmicro_servos.py scan` and `i2cdetect -y -r 5`. Check the SDA/SCL wires and buck power to the boards |
| IMU errors or the tilt cutoff fires at rest | Run `i2cdetect -y -r 0` and look for 0x68. Re-run `python3 imu.py` in stand and update `ROLL_OFF`/`PITCH_OFF` |
| Walk drifts to one side | Line up the back knees in stand first. If it still slides, change `SIDE` in `walk3_dec26.py` a little at a time (smaller = less push to the right) |
| Flag missed, or Milo stops too early or late | Run `python3 marker_np.py` to see the live distance, then `calibrate 50` again |
| "The alert node isn't running" | Start `milo_ros_alert.py` first, after `source /opt/tros/humble/setup.bash` |
| Wrong disease result | Open `http://<board-ip>:8080` during the scan. The green box should hug the photo. Move it closer, add light, or use a better print |
| "Message failed" on the LCD | The WhatsApp token expired (make a new one in Meta's API Setup and update `WA_TOKEN`), or the 24-hour window closed (message Milo's number) |
| Servos feel weak, or the X5 restarts while walking | Low battery is the first thing to check. Stop, measure it with a multimeter, and charge it at about 7.0 V (full is 8.4 V) |
| Camera view link doesn't open | The address the demo prints is fixed in `demo_np.py` (`192.168.0.43`). Use the IP on the boot screen instead: `http://<board-ip>:8080` |
| Front feet drag, or Milo tips to a front corner | Check that all four no-skid pads are still stuck on. If they are, raise the front lift in `walk3_dec26.py` (`LIFT_EXTRA`, now 8 mm) a little at a time |
| IMU not found at 0x68 | Check its header pins for a bad solder joint, and wire it straight to pins 27/28 on the X5, not through a PCA9685 board |
| LCD says "Unsure" and no message is sent | The average was under 80%. Move the photo closer, add light or use a sharper print, then scan again with `--scan-only` |
| X5 gets very hot | Stop the demo, shut the X5 down and let it cool. The body has vents but no fan, so keep the vents clear and runs short |
| LCD text too faint to read | Power the LCD from 5 V, not 3.3 V |
| `No module named 'rclpy'` | ROS 2 is not loaded in that terminal. Run `source /opt/tros/humble/setup.bash`, then start the node again |
| `Remote I/O error`, and Milo stops moving | A loose I2C wire. Hold Milo, switch the battery off, reseat the SDA/SCL wires, then check with `i2cdetect -y -r 5` and `i2cdetect -y -r 0` |
| LCD blank | Run `python3 lcd_boot.py`. It shows the current IP on line 2 |
| Script broken after an edit | Copy the file again from `stage3/code/` in this repo |
