# Milo — Stage 3 technical documentation

## Architecture

```mermaid
flowchart LR
    CAM[GS130W camera<br/>MIPI, 640x480 NV12] --> MK[marker.py<br/>rotate + unsquash to 753x640<br/>find_red / find_leaf]
    MK -->|flag area %| DEMO[demo.py / scan.py<br/>state machine]
    MK -->|leaf crop| MODEL[ResNet18 INT8<br/>BPU, 160x160 NV12]
    MODEL -->|class + confidence| DEMO
    IMU[GY-521 MPU6050<br/>I2C bus 0] --> IMUPY[imu.py<br/>roll / pitch / yaw, 100 Hz thread]
    IMUPY --> GAIT[walk.py / walk_straight.py / turn.py<br/>IK + Bezier, 50 Hz]
    DEMO --> GAIT
    GAIT --> PCA[2x PCA9685<br/>I2C bus 5] --> SERVOS[12x DS3225 servos]
    DEMO --> LCD[16x2 LCD<br/>I2C bus 5, 0x27]
    DEMO --> ALERT[alert.py]
    ALERT --> UPLIFT[Uplift AI<br/>Urdu voice note]
    ALERT --> WA[WhatsApp Cloud API<br/>photo + text + voice]
```

**Demo flow (`demo.py`):** stand → calibrate the IMU → walk straight with heading correction → stop when the red flag fills `STOP_AREA` % of the picture for 0.3 s → glide to stand → 3 s countdown → turn 90° using the IMU → done. The LCD shows each step.

**Scan flow (`scan.py`, standing still):** wait for the flag (or run `now`) → find the leaf by its green colour → average the model's output over 5 frames → save the crop and a picture of where it looked → show the result on the LCD → if confidence ≥ 60%, send the farmer alert in the background → LCD shows "Farmer notified".

### Concurrent workloads

- **BPU:** plant disease inference on each scan.
- **CPU, camera thread:** `MarkerWatcher` reads frames and runs the red-flag detector continuously in `demo.py`.
- **CPU, main thread:** the 50 Hz gait loop writes 12 servos over I2C.
- **CPU, IMU thread:** a 100 Hz complementary filter for roll, pitch and yaw.
- **Background threads:** the LCD writer and the farmer alert sender, so neither holds up walking or scanning.

## Files

| File | What it does |
| --- | --- |
| `spotmicro_servos.py` | PCA9685 driver and servo map. `scan`, `set <servo> <angle>`, `leg`, `off` |
| `stand.py` | Glides all 12 servos from their current angles to the stand pose over 2 s |
| `read_servos.py` | Reads back the angle each servo was last set to |
| `imu.py` | MPU6050 reader: gyro bias calibration, complementary filter, `tilted()` at 25° |
| `walk.py` | 2D leg inverse kinematics, Bézier foot swing, diagonal trot. Modes `test`, `trot`, `walk` |
| `walk_straight.py` | Walk with PI heading correction from the IMU yaw |
| `turn.py` | Turn in place until the IMU yaw reaches the target angle |
| `marker.py` | Camera wrapper (white-balance settle, rotate, unsquash), red flag and leaf finders |
| `live.py` | Browser view of the camera with the leaf box and flag outline, port 8080 |
| `scan.py` | Flag-triggered or immediate leaf scan with the BPU model, LCD and farmer alert |
| `demo.py` | Full walking demo: walk to the flag, stop, turn |
| `predict_x5.py` | Run the model on one image file (no camera) |
| `alert.py`, `farmer_msgs.py` | Urdu/English farmer messages, Uplift voice notes, WhatsApp and Telegram senders |
| `lcd_boot.py` | Boot screen: "Milo online!" and the board's IP (systemd service `lcd-boot.service`) |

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
| Stand pose (`stand.py`) | FR 135/105/188, FL 135/90/70, RR 135/85/185, RL 135/30/65 | Set one joint at a time with `spotmicro_servos.py set`, matching legs by eye |
| Servo directions | Right side: bigger angle = thigh forward, knee bends more. Left side mirrored | Direction test on Dec 14 |
| Leg lengths | Thigh 105 mm, shin 135 mm | Measured pivot to pivot |
| Stand foot position | Front (−10, 200) mm, rear (−15, 195) mm from the thigh pivot | Measured on the table |
| IMU offsets | Roll 0.8°, pitch 1.6° | Read in the stand pose after the IMU was screwed in. Mounted upside down, X to the rear |
| Gyro bias | 200 samples at startup | Automatic. Keep Milo still for the first second |
| Gait | Period 0.7 s, stride 45 mm, lift 30 mm | Tuned on a wood floor |
| Heading correction | KP 1.2, KI 0.15, max 18 mm | Tuned with `walk_straight.py` |
| Camera | 3 s white-balance settle, width stretched to 753 px | The sensor is 1088×1280, scaled to 640×480, which squashes it |
| Leaf colour | HSV (40–95, 12–150, 60–255) | Sampled from camera frames of the printed leaves |
| Flag stop distance | `STOP_AREA = 4.0` % | `(update after measuring with marker.py)` |

## Safety

- **Software limits:**
  - Every servo command is clamped to 0–270°.
  - Gait commands can't move a joint more than 60° from the stand pose (`MAX_DEV`).
  - IK reach is capped 5 mm short of a fully straight leg.
- **Tilt cutoff:** past 25° of roll or pitch, the walk, turn and demo scripts stop and glide back to stand.
- **Timeouts:** `demo.py` gives up after 40 s without seeing a flag. `turn.py` gives up after 25 s, in case the feet are slipping.
- **Ctrl+C:** glides back to stand, never stops mid-step.
- **Emergency stop:** the rocker switch on the rear cover cuts battery power to all three buck converters.
- **Battery:** checked with a multimeter before each session. Charge at about 7.0 V, balance mode.
- **Privacy:** keys live only in `~/milo_secrets.env` on the X5 (`chmod 600`), which is ignored by git.
- **Farmer advice:** messages only ever say to consult an agriculture expert. They never name a pesticide or a dose.

## Known issues

- **Printed photos can lose disease detail.** A home print of potato early blight came out with faint pinkish spots, and the model called it late blight. The same image file, and the same image on a phone screen, were classified correctly. A real fix is fine-tuning on photos taken through Milo's own camera.
- **The model is overconfident.** It reports 99%+ even when it's wrong.
- **The model was trained on PlantVillage only:** single leaves on plain backgrounds, not field photos.
- **Plastic shoulder horns slip.** They have been re-glued and remounted, and the metal 25T arms don't fit the shoulder joint. Re-check the stand pose after any knock.
- **The RR shoulder (RR-1) has play** even when powered, so that leg can tuck inward.
- **Feet slip on smooth wood.** Hot glue was added to the rear feet. On carpet the front feet can't lift high enough.
- **Heat:** the X5 reached 77 °C running YOLO with no cooling inside the body.
- **The camera is one program at a time.** Only one script can open it, and the ROS `mipi_cam` node locks it too.
- **WhatsApp limits:** the 24-hour rule applies (send Milo's number a message before a demo), and the test access token expires.
- **ROS 2:** `(to be decided: add a ROS 2 node, or describe it here as a known gap)`.

## Failure recovery

| Problem | Fix |
| --- | --- |
| "Could not open the MIPI camera" | Another script or a ROS camera launch is using it. Stop it (`pkill -f mipi_cam`, or Ctrl+C the other script) and retry |
| Picture looks yellow or blue | It needs the white-balance settle. Use the current `marker.py`, which waits 3 s |
| `PCA#1 not found at 0x40` | Run `python3 spotmicro_servos.py scan` and `i2cdetect -y -r 5`. Check the SDA/SCL wires and buck power to the boards |
| IMU errors or the tilt cutoff fires at rest | Run `i2cdetect -y -r 0` and look for 0x68. Re-run `python3 imu.py` in stand and update `ROLL_OFF`/`PITCH_OFF` |
| A leg sits wrong in stand | The horn slipped. Re-seat it, find the new angle with `spotmicro_servos.py set`, and update `STAND` in `stand.py` and `walk.py` |
| Walk drifts to one side | Check `walk_straight.py`'s "heading off by" result. If correction makes it worse, set `FLIP = True` |
| Wrong disease result | Open `live.py`. The green leaf box should hug the leaf. Move the photo closer, add light, or use a screen |
| "Message failed" on the LCD | The WhatsApp token expired (make a new one in Meta's API Setup and update `WA_TOKEN`), or the 24-hour window closed (message Milo's number) |
| LCD blank | Run `python3 lcd_boot.py`. It shows the current IP on line 2 |
| Script broken after an edit | Last known-good versions are in `~/old_versions/` on the X5 |
