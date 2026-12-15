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

Milo is a 12-servo SpotMicro quadruped built around the RDK X5. It walks a straight line along a plant row using IMU heading correction. When it sees a red marker flag it stops and finds the leaf in the camera picture. It runs a 38-class plant disease model on the X5's BPU and sends the farmer the leaf photo, the diagnosis in Urdu and English, and an Urdu voice note on WhatsApp (voice by Uplift AI).

| Challenge | Status | Evidence |
| --- | --- | --- |
| 1. Prototype integration (AI model, motors, IMU, camera, LCD) | ✅ Done | `stage3/code/`, `stage3/evidence/` |
| 2. Real-time AI inference on the BPU | ✅ Done | [Benchmarks](#benchmarks) |
| 3. Demo video, docs, repo | ⏳ In progress | Video: `(link)` · [`stage3/TECHNICAL.md`](stage3/TECHNICAL.md) |

### Measured results

- **Disease model accuracy:** 99.2% top-1 on the PlantVillage validation split (10,861 images, 38 classes, ResNet18 at 160×160).
- **Inference on the BPU:** 3.2 ms per leaf with the INT8 `.bin` model (`predict_x5.py`, single image). The quantized model matches the float model with a cosine similarity of 0.9997.
- **Through Milo's camera, with printed photos 20–30 cm away:**

  | Photo | Result |
  | --- | --- |
  | Grape black rot (print) | ✅ Correct, 83% and 98.9% in two runs |
  | Potato early blight (phone screen) | ✅ Correct, 98% |
  | Potato early blight (home print) | ❌ Said potato late blight. The crop was right, but the print lost the spot detail |

- **Straight walking:** with IMU heading correction, Milo ended a 15 s walk on a wood floor +3.5° off its starting heading.
- **Turning (Dec 14):** for 45° left, 45° right and 90° left targets, the final measured turns after the legs settled were 40.4°, 37.0° and 95.9°.
- **Farmer alert:** scan to WhatsApp photo + text + Urdu voice note, end to end on the Meta WhatsApp Cloud API test number.

### Quick start

Everything runs on the X5 as root, from the home folder. Python packages: `smbus2`, `RPLCD`, `opencv-python`, `numpy`. `hobot_dnn` and `hobot_vio` come with RDKOS 3.5.0.

```bash
# 1. Get the code onto the X5 (from your computer)
git clone https://github.com/ayeshaq27/SpotMicro-Plant.git
scp SpotMicro-Plant/stage3/code/*.py root@<board-ip>:~/
ssh root@<board-ip> "mkdir -p ~/plant"
scp plant_resnet18_160_bayese_nv12.bin SpotMicro-Plant/stage3/code/classes.txt SpotMicro-Plant/stage3/code/predict_x5.py root@<board-ip>:~/plant/

# 2. On the X5: install the Python packages
pip3 install smbus2 RPLCD

# 3. Check the hardware
i2cdetect -y -r 5                     # PCA9685 0x40 + 0x41, LCD 0x27
i2cdetect -y -r 0                     # IMU 0x68
python3 spotmicro_servos.py scan      # both servo boards answer

# 4. Stand, then test the camera and the model
python3 stand.py                      # glides all 12 servos to the stand pose
python3 marker.py snap                # saves snap.jpg; red flag area %
cd ~/plant && python3 predict_x5.py leaf.jpg && cd ~

# 5. Run
python3 scan.py now                   # scan the leaf in front of Milo, then alert the farmer
python3 scan.py                       # standing still: wait for the red flag, then scan
python3 demo.py                       # walk until the flag, stop, turn left 90
python3 live.py                       # browser view at http://<board-ip>:8080 (what the camera sees)
```

**Farmer alerts (optional):** put the keys in `~/milo_secrets.env` on the X5. This file is never committed. See the top of `alert.py` for the keys it needs. Then run `python3 alert.py send Potato___Early_blight` to test. Without the file, Milo still scans and shows the result on the LCD.

### Stop and safe shutdown

- **Ctrl+C** in any walking or turning script glides all legs back to the stand pose before exiting.
- **Tilt cutoff:** if roll or pitch passes 25°, Milo stops and returns to stand.
- **Go limp:** `python3 spotmicro_servos.py off` stops the servo pulses.
- **Power off:** the rocker switch on the rear cover cuts the battery to all three buck converters (servos and X5).
- **Battery:** check it with a multimeter before each session. Full is 8.4 V. Stop and charge at about 7.0 V.

Recovery steps for common failures are in [`stage3/TECHNICAL.md`](stage3/TECHNICAL.md#failure-recovery).

### Benchmarks

| Model / workload | Runs on | Input | Latency / rate | Notes |
| --- | --- | --- | --- | --- |
| ResNet18 plant disease, INT8 (`plant_resnet18_160_bayese_nv12.bin`) | BPU | 160×160 NV12 | 3.2 ms per inference (`predict_x5.py`) | `hrt_model_exec perf`: `(fill in)` |
| Leaf finder + red flag detector (OpenCV HSV) | CPU | 753×640 BGR | `(fill in)` | Runs on every camera frame |
| Walking gait (IK + Bézier swing, 12 servos over I2C) | CPU | — | 50 Hz loop | Runs alongside the camera thread in `demo.py` |

BPU proof: `(screenshot of hrt_model_exec perf)`.

---

## Hardware

- RDK X5 8GB kit
- RDK Stereo Camera GS130W (dual SC132GS global-shutter sensors, MIPI CSI-2)
- 64GB microSD card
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
└── stage3/
    ├── TECHNICAL.md      # Architecture, interfaces, calibration, safety, known issues, recovery
    ├── code/             # Everything that runs on Milo
    └── evidence/         # Camera snaps and scan pictures
```

## Notes

No Wi-Fi passwords, tokens, private keys, or device serials are published in this repository. Milo's API keys live only in `~/milo_secrets.env` on the board, which git ignores.
