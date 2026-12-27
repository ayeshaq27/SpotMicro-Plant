# Robotics Dream Keeper Challenge — Winter 2026

**Participant:** Ayesha Qureshi
**Board:** D-Robotics RDK X5 (8GB) with the RDK Stereo Camera GS130W
**Long-term project:** An agricultural quadruped (SpotMicro-based) that inspects multi-crop farms in Sindh, Pakistan, and sends findings to farmers as voice messages in their own language.

---

## Stage 1 — Ignite

| Challenge | Status | Evidence |
| --- | --- | --- |
| 1. Board bring-up (flash, network, SSH, check-in) | ✅ Done | `stage1/evidence/` |
| 2. Sensor explorer (stereo camera over MIPI, ROS 2 node) | ✅ Done | `stage1/evidence/`, [`docs/camera-setup.md`](docs/camera-setup.md) |
| 3. First AI task (YOLO object detection) | ✅ Done | `stage1/evidence/` |

Community check-in: [`(Discord permalink)`](https://discord.com/channels/1300358874280230994/1562841654505898034/1569480691559694438)

---

## Stage 2 — Build

Proposal, architecture, BOM and roadmap: [`stage2/PROPOSAL.md`](stage2/PROPOSAL.md) · [`stage2/ROADMAP.md`](stage2/ROADMAP.md)

---

## Stage 3 — Launch: Milo, the crop-inspecting robot dog

Milo is a 12-servo SpotMicro quadruped built around the RDK X5. It walks a straight line along a plant row using IMU heading correction, stops about 40 cm from a neon pink flag marked with a black X, and turns 90° to face the plant. It then watches the leaf live for 35 seconds while a 38-class plant disease model runs on the X5's BPU. The diagnosis goes over ROS 2 to a separate alert node, which sends the farmer the leaf photo, the diagnosis in Urdu and English, and an Urdu voice note on WhatsApp (voice by Uplift AI). Finally, Milo turns back to the row.

**Demo video:** https://youtu.be/ck6mrfsxZyk

| Challenge | Status | Evidence |
| --- | --- | --- |
| 1. Prototype integration (AI model, ROS 2, servos, IMU, camera, LCD) | ✅ Done | `stage3/code/`, [`stage3/TECHNICAL.md`](stage3/TECHNICAL.md) |
| 2. Real-time AI inference on the BPU | ✅ Done | [Benchmarks](#benchmarks), [`bpu_perf.txt`](stage3/evidence/bpu_perf.txt), demo video |
| 3. Demo video, docs, repo | ✅ Done | [Video](https://youtu.be/ck6mrfsxZyk) · [`stage3/TECHNICAL.md`](stage3/TECHNICAL.md) |

### Measured results

- **Disease model accuracy:** 99.2% top-1 on the PlantVillage validation split (10,861 images, 38 classes, ResNet18 at 160×160).
- **Inference on the BPU:** 2.59 ms average over 200 frames (`hrt_model_exec perf`), and 2.8–2.9 ms during the live demo. The quantized model matches the float model with a cosine similarity of 0.9997.
- **Final demo run (Dec 27, wood floor, printed photo):** Milo looked at the leaf 71 times in 35 s. A few looks said tomato, but the average was **grape black rot, 84%**, which was correct.
- **Through Milo's camera, with printed photos:**

  | Photo | Result |
  | --- | --- |
  | Grape black rot (print) | ✅ Correct |
  | Potato early blight (phone screen) | ✅ Correct, 98% |
  | Potato early blight (home print) | ❌ Said potato late blight. The print lost the spot detail |
  | Corn common rust (home print) | ❌ Said corn gray leaf spot, even after a 35 s live watch. The print is the likely cause |

- **Straight walking:** a 20 s walk on a wood floor ended 2.6° off its starting heading (Dec 25).
- **Turning:** 90° targets measured 96° left and 95° right (Dec 25), so `turn_dec25.py` now asks for 5° less.
- **Farmer alert:** scan to WhatsApp photo + text + Urdu voice note, end to end on the Meta WhatsApp Cloud API test number.

The demo uses printed leaf photos because there was no farm access in winter. It hasn't been tested on live plants.

### Quick start

Everything runs on the X5 as root, from the home folder. RDKOS 3.5.0 already includes ROS 2 (TogetheROS Humble), `hobot_dnn` and `hobot_vio`. The code also needs `opencv-python` and `numpy`. `ffmpeg` is optional: with it, the voice note arrives as a proper WhatsApp voice message instead of an audio file.

```bash
# 1. Get the code onto the X5 (from your computer)
git clone https://github.com/ayeshaq27/SpotMicro-Plant.git
cd SpotMicro-Plant/stage3/code
scp *.py marker_np_cal.json root@<board-ip>:~/
ssh root@<board-ip> "mkdir -p ~/plant"
scp plant_resnet18_160_bayese_nv12.bin classes.txt predict_x5.py root@<board-ip>:~/plant/

# 2. On the X5: install the Python packages
pip3 install smbus2 RPLCD

# 3. Check the hardware
i2cdetect -y -r 5                     # PCA9685 0x40 + 0x41, LCD 0x27
i2cdetect -y -r 0                     # IMU 0x68
python3 spotmicro_servos.py scan      # both servo boards answer

# 4. Stand, then calibrate the flag distance once (flag exactly 50 cm from the camera)
python3 stand.py
python3 marker_np.py calibrate 50
```

**Run the demo.** Open three terminals on the X5 and run this in each one first:

```bash
source /opt/tros/humble/setup.bash
```

| Terminal | Command | What it does |
| --- | --- | --- |
| 1 | `python3 milo_ros_alert.py` | Waits for a diagnosis, then messages the farmer |
| 2 | `python3 milo_ros_monitor.py` | Prints every ROS 2 message live |
| 3 | `python3 stand.py && python3 milo_ros_demo.py` | Milo's full demo |

- **Test without sending a message:** add `--no-send` to `milo_ros_demo.py`.
- **Test without walking:** add `--scan-only`, with Milo already facing the leaf.
- **Camera view:** open `http://<board-ip>:8080` while the demo runs.
- **Without ROS 2:** `python3 stand.py && python3 demo_dec25.py` runs the same demo in one process.

**Farmer alerts (optional):** put the keys in `~/milo_secrets.env` on the X5. This file is never committed. See the top of `alert.py` for the keys it needs. Then run `python3 alert.py send Potato___Early_blight` to test. For a run without the keys, use `--no-send`.

### Stop and safe shutdown

- **Ctrl+C** in terminal 3 glides all legs back to the stand pose. Ctrl+C also stops the other two nodes.
- **Automatic stops:** Milo stops and returns to stand if it tilts past 25°, loses the camera for 1 s while walking, or walks 40 s without finding a flag.
- **Go limp:** `python3 spotmicro_servos.py off` stops the servo pulses. Hold Milo first.
- **Emergency stop:** the rocker switch on the rear cover cuts the battery to all three buck converters (servos and X5).
- **Battery:** check it with a multimeter before each session. Full is 8.4 V. Stop and charge at about 7.0 V.

Recovery steps for common failures are in [`stage3/TECHNICAL.md`](stage3/TECHNICAL.md#failure-recovery).

### Benchmarks

| Model / workload | Runs on | Input | Latency / rate | Notes |
| --- | --- | --- | --- | --- |
| ResNet18 plant disease, INT8 (`plant_resnet18_160_bayese_nv12.bin`) | BPU | 160×160 NV12 | 2.59 ms average, 385 FPS | `hrt_model_exec perf`, 1 thread, 200 frames |
| Same model in the live demo | BPU | 160×160 NV12 | 2.8–2.9 ms per inference | Timed around each BPU call in `plant_demo_np.py` |
| Full live look (camera frame, find the photo, clean it up, 2 inferences) | CPU + BPU | 753×640 BGR | About 2 looks per second | 71 looks in 35 s |
| Walking gait (IK + Bézier swing, 12 servos over I2C) | CPU | — | 50 Hz loop | Runs alongside the flag detector |

**BPU proof:** [`stage3/evidence/bpu_perf.txt`](stage3/evidence/bpu_perf.txt) is the full `hrt_model_exec perf` output.

**Running at the same time:** the 50 Hz walk and the camera flag detector while Milo walks, then BPU inference and the live camera view while it watches the leaf.

---

## Hardware

- RDK X5 8GB kit
- RDK Stereo Camera GS130W (dual SC132GS global-shutter sensors, MIPI CSI-2)
- 64GB microSD card
- SpotMicro 3D-printed body with 12x DS3225 servos and 2x PCA9685 servo drivers
- GY-521 (MPU6050) IMU and a 16x2 I2C LCD
- 2S 7.4 V 5200 mAh LiPo with three buck converters
- Mac laptop as the development computer

## Software and dependencies

| Component | Version |
| --- | --- |
| RDKOS system image | 3.5.0 |
| TogetheROS (ROS 2 Humble) | Preinstalled with RDKOS |
| `tros-humble-mipi-cam` | 2.5.2 |
| RDK Studio (macOS) | Used to flash the image and manage device connections |
| YOLO model | YOLOv8n (`yolov8_640x640_nv12.bin`, preinstalled, COCO 80 classes) via `dnn_node_example` |

---

## Setup

### 1. Flash the image

1. Insert the microSD card into the Mac's card reader.
2. Open RDK Studio, choose the RDK X5 and the RDKOS image, and flash the card.
3. Insert the card into the X5's microSD slot and power on.

### 2. Connect to the network

Connect to the board first, either over USB-C (see Troubleshooting if it times out) or an existing Wi-Fi connection, then join Wi-Fi from the board's terminal:

```bash
nmcli device wifi rescan
nmcli device wifi list
nmcli device wifi connect "<network-name>" password "<password>"
```

Find the board's IP address:

```bash
hostname -I
```

### 3. SSH from the development computer

With the Mac on the same network:

```bash
ssh root@<board-ip>
```

### 4. Stereo camera

```bash
source /opt/tros/humble/setup.bash
ros2 launch mipi_cam mipi_cam_dual_channel_websocket.launch.py mipi_image_width:=1280 mipi_image_height:=1088 mipi_lpwm_enable:=True
```

Then open `http://<board-ip>:8000` in a browser on the same network and click **Web Display**.

Full walkthrough, including cable orientation and what each command does: [`docs/camera-setup.md`](docs/camera-setup.md).

### 5. YOLO object detection

```bash
source /opt/tros/humble/setup.bash
export CAM_TYPE=mipi
ros2 launch dnn_node_example dnn_node_example.launch.py dnn_example_config_file:=config/yolov8workconfig.json dnn_example_image_width:=640 dnn_example_image_height:=480
```

Then open `http://<board-ip>:8000` and click **Web Display**. Detected objects appear with labeled boxes.

- `export CAM_TYPE=mipi` tells the example to use the MIPI camera instead of a USB camera.
- `dnn_example_config_file` selects the model. `yolov8workconfig.json` points to YOLOv8n compiled for the X5's BPU (AI accelerator).
- The YOLO example runs **one** camera of the stereo pair, unlike the dual-camera launch in section 4.

---

## Troubleshooting

### YOLO: camera fails with `creat_vse_node failed, ret -10`

**Symptom:** The YOLO example loaded the model fine, but `mipi_cam` died with `creat_vse_node(1176) failed, ret -10`, then `capture init failture`. The codec and websocket nodes then reported no image or AI data.
**Cause (likely):** The VSE (video scaling engine) couldn't produce the requested output sizes from the 1280×1088 sensor. The camera node also produces a 1920×1080 output by default, which is larger than the sensor.
**Fix:** Request a smaller resolution:

```bash
dnn_example_image_width:=640 dnn_example_image_height:=480
```

### Camera: `capture init failure`

**Symptom:** `mipi_cam` failed with `[init]->cap capture init failture`, followed by errors from the codec and websocket nodes saying they weren't receiving images.
**What I checked:** Setting the correct resolution for the SC132GS sensors (1280×1088) didn't help. System image (3.5.0) and `mipi-cam` package (2.5.2) versions were new enough, which pointed to hardware.
**Fix:** The ribbon cables were flipped at the camera end. On the GS130W, the gold contacts face **away** from the camera's circuit board (the opposite of the GS130WI). After flipping both cables, the log showed `cap sc132gs-1280p init success`.

### USB-C connection times out in RDK Studio

**Symptom:** RDK Studio's USB-C (Type-C direct) connection to `192.168.128.10` timed out, and its prompt to set up the Mac's network adapter didn't complete.
**Fix:** Set the Mac's USB network adapter IP manually, then SSH directly:

```bash
# On the Mac (adapter name may differ; RDK Studio's connect dialog shows it)
sudo ifconfig en7 192.168.128.100 netmask 255.255.255.0
ping 192.168.128.10
ssh root@192.168.128.10
```

This resets when the cable is unplugged or the Mac restarts, so rerun the `ifconfig` command after reconnecting.

### Board keeps dropping off Wi-Fi

**Symptom:** The board went offline repeatedly and SSH sessions timed out.
**What I checked:** Turning off Wi-Fi power saving didn't fix it. The signal strength where the board was sitting was weak (around 52). `nmcli device wifi list` shows signal strength in the `SIGNAL` column.
**Fix:** Move the board closer to the router, or use a stronger network. A phone hotspot right next to the board also works.

---

## Repository layout

```
.
├── README.md
├── docs/
│   └── camera-setup.md   # Stereo camera bring-up notes
├── stage1/
│   └── evidence/         # Screenshots and clips (Wi-Fi details, IPs, and serials redacted)
├── stage2/               # Proposal, roadmap, diagrams
├── hardware/             # 3D print files for the parts I changed
└── stage3/
    ├── TECHNICAL.md      # Architecture, interfaces, calibration, safety, known issues, recovery
    ├── code/             # Everything that runs on Milo, including the compiled model
    └── evidence/         # BPU benchmark output, camera snaps and scan pictures
```

## Credits

- **Original SpotMicro design:** [Spotmicro - robot dog](https://www.thingiverse.com/thing:3445283) by Deok-yeon Kim (KDY0523), licensed under Creative Commons Attribution. Milo's body is based on this design. I changed some of the printed parts to fit the RDK X5, the stereo camera and the LCD, and added screw holes to the shoulder joints for the servo horns. The changed parts are in [`hardware/`](hardware/README.md).
- **Walking gait reference:** [spotMicro](https://github.com/mike4192/spotMicro) by Mike (mike4192), MIT License. Milo's walk was unstable at first, so I researched other SpotMicro builds and noticed that Mike's robot walks in a lower crouch and spends less time balancing on two feet. Trying the same on Milo cut the body sway and led to the final walk in `walk3_dec26.py`.

Thank you both for sharing your work.

## Notes

No Wi-Fi passwords, tokens, private keys, or device serials are published in this repository. Milo's API keys live only in `~/milo_secrets.env` on the board, which git ignores.
