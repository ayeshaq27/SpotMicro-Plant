"""Run Milo's plant disease model on the RDK X5 BPU.

Usage (on the X5):
    python3 predict_x5.py leaf.jpg
    python3 predict_x5.py leaf.jpg --crop 0.6      # keep only the middle 60% (for camera shots)
"""
import argparse
import time
import cv2
import numpy as np
from hobot_dnn import pyeasy_dnn as dnn

SIZE = 160
UNSURE_BELOW = 0.60


def bgr_to_nv12(bgr):
    h, w = bgr.shape[:2]
    yuv = cv2.cvtColor(bgr, cv2.COLOR_BGR2YUV_I420).reshape(h * w * 3 // 2)
    y = yuv[:h * w]
    uv = yuv[h * w:].reshape(2, h * w // 4).transpose(1, 0).reshape(h * w // 2)
    return np.concatenate([y, uv])


def center_crop(img, frac):
    h, w = img.shape[:2]
    side = int(min(h, w) * frac)
    y0, x0 = (h - side) // 2, (w - side) // 2
    return img[y0:y0 + side, x0:x0 + side]


def pretty(name):
    crop, disease = name.split("___")
    return crop.replace("_", " "), disease.replace("_", " ").strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--model", default="plant_resnet18_160_bayese_nv12.bin")
    ap.add_argument("--classes", default="classes.txt")
    ap.add_argument("--crop", type=float, default=1.0, help="fraction of the centre to keep (1.0 = whole image)")
    args = ap.parse_args()

    classes = [c for c in open(args.classes).read().splitlines() if c]
    model = dnn.load(args.model)[0]

    img = cv2.imread(args.image)
    if img is None:
        raise SystemExit(f"Could not read {args.image}")
    if args.crop < 1.0:
        img = center_crop(img, args.crop)
    nv12 = bgr_to_nv12(cv2.resize(img, (SIZE, SIZE), interpolation=cv2.INTER_LINEAR))

    t0 = time.time()
    logits = model.forward(nv12)[0].buffer.reshape(-1).astype(np.float32)
    ms = (time.time() - t0) * 1000

    probs = np.exp(logits - logits.max())
    probs /= probs.sum()
    top = probs.argsort()[::-1][:3]

    crop, disease = pretty(classes[top[0]])
    if probs[top[0]] < UNSURE_BELOW:
        print(f"Unsure ({probs[top[0]]:.0%}). Best guess: {crop} - {disease}")
    else:
        print(f"{crop}: {disease} ({probs[top[0]]:.0%})")
    print("Top 3:")
    for i in top:
        c, d = pretty(classes[i])
        print(f"  {probs[i]:6.1%}  {c} - {d}")
    print(f"Inference: {ms:.1f} ms")


if __name__ == "__main__":
    main()
