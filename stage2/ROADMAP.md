# SpotMicro-Plant — Roadmap

| Field | Value |
|---|---|
| **Version** | v1.0 |
| **Date** | 2026-11-25 |
| **Scope** | Stage 2 submission (closes Nov 26) → Stage 3 final submission (closes Dec 15, 2026) |
| **Source of truth** | Full milestone detail, exit criteria and risks in [`PROPOSAL.md`](PROPOSAL.md#32-timeline--roadmap); official dates in the challenge `TIMELINE.md` |

```mermaid
gantt
  title SpotMicro-Plant roadmap (Stage 3 closes Dec 15)
  dateFormat YYYY-MM-DD
  axisFormat %b %d
  section Hardware
  Print + assemble + WAGO power harness   :h1, 2026-11-27, 4d
  Bucks load test, servo calibration, stand :h2, 2026-11-30, 3d
  section Locomotion
  IK + teleop crawl                       :l1, 2026-12-03, 4d
  IMU levelling + safe stop               :l2, 2026-12-06, 3d
  section Perception
  Dataset + train models (laptop)         :p1, 2026-11-27, 6d
  BPU conversion + latency fix            :p2, 2026-12-03, 5d
  section Alerts
  Uplift TTS + Telegram voice note        :a1, 2026-12-04, 5d
  section Integration
  Auto-inspect + mock row runs            :i1, 2026-12-09, 3d
  Demo video                              :milestone, m1, 2026-12-11, 0d
  Final 72-hour window + submit           :crit, i2, 2026-12-12, 3d
  Stage 3 closes                          :milestone, m2, 2026-12-15, 0d
```

![Roadmap Gantt](docs/images/gantt.png)

## Milestones

Status key: ✅ done · 🟡 in progress · ⬜ not started

### W0 — Nov 25–26 · Stage 2 proposal 🟡
- [x] `PROPOSAL.md` (concept, architecture, engineering plan)
- [x] `ROADMAP.md` + diagrams in `docs/images/`
- [ ] Showcase file updated to Stage 2 + community post permalink

### W1 — Nov 27 – Dec 2 · Body, power, models v1 🟡
- [x] Servo label map (FL/FR/RL/RR × shoulder/mid-arm/foot → PCA # + channel)
- [x] Replacement buck converters working
- [x] Longer 22-pin FFC camera cables
- [ ] Print the redesigned parts on the A1 (camera front cover, taller inner shoulders, two-level plates, LCD rear cover)
- [ ] Power harness with WAGO lever connectors + terminal blocks (no soldering)
- [ ] One short makerspace visit: IMU headers + PCA #2 A0 bridge
- [ ] Set bucks to 6.0 / 6.0 / 5.1 V; load test by **Nov 30**
- [ ] I2C scan shows 0x40, 0x41, 0x68, 0x27
- [ ] Colcon workspace + `spotmicro_msgs`, `servo_driver`, `imu_node`; robot stands
- [ ] Dataset assembled; detector + classifier v1 trained on laptop/Colab

### W2 — Dec 3 – Dec 9 · Walk, on-device AI, alerts ⬜
- [ ] IK + teleop crawl, 3 m; IMU levelling; safe stop ≤ 100 ms
- [ ] INT8 conversion → `.bin` on the BPU; root-cause the 2.2 s Stage 1 delay
- [ ] Benchmarks: FPS, latency p95, BPU/CPU %
- [ ] `uplift_tts` + `alert_manager` → Telegram voice note on the phone

### W3 — Dec 10 – Dec 15 · Integrate and ship ⬜
- [ ] `mission_manager` auto-inspect at each plant; LCD status
- [ ] 6-plant mock row, 3 full runs; endurance ≥ 15 min
- [ ] **Dec 11:** record the demo video
- [ ] **Dec 12–15 (final 72-hour window):** final checklist, docs, test reports
- [ ] Showcase PR opened **by Dec 14** (one day of margin)

### Stretch (only if W2 finishes early)
- Trot gait · autonomous approach between plants with stereo depth · WhatsApp delivery

## Pivot checkpoints (from the risk register)

| Date | Check | If it fails |
|---|---|---|
| Nov 30 | Bucks hold their voltage under stand load | RC UBECs for the servo rails |
| Dec 6 | 3 m teleop crawl | Stand-and-scan demo |
| Dec 6 | On-board latency < 1 s | 320×320 input, classifier-only |
| Dec 8 | Own-photo accuracy ≥ 70 % | Fewer classes |
| Dec 9 | Uplift TTS ≤ 10 s | Cached phrase bank |

## GitHub Projects mapping

- One **milestone** per week (W1, W2, W3).
- One **issue** per exit criterion, labelled `exit-criteria`. It is closed only when the result is measured and recorded in `docs/test-reports/`.
- Board columns: `Backlog → In progress → Blocked → Done`.
- The public board link goes in `README.md` and the showcase PR.
