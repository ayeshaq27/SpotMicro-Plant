#!/usr/bin/env python3
"""
Milo -> farmer on WhatsApp and/or Telegram: the leaf photo with an Urdu + English caption,
then an Urdu voice note made by Uplift AI. Sends to every channel that's set up.

Secrets live in ~/milo_secrets.env on Milo (never in the repo):
  TELEGRAM_TOKEN=123456:ABC...       # from @BotFather
  TELEGRAM_CHAT_ID=123456789         # find it with: python3 alert.py chatid
  UPLIFT_API_KEY=sk_api_...          # from upliftai.org
  UPLIFT_VOICE=v_8eelc901            # optional: any voiceId from Uplift's Voice Gallery
  WA_TOKEN=EAA...                    # WhatsApp Cloud API access token (Meta App Dashboard > WhatsApp > API Setup)
  WA_PHONE_ID=123456789012345        # "Phone number ID" of the test number, on the same page
  WA_TO=16471234567                  # your WhatsApp number, country code + number, no + or spaces

Commands:
  python3 alert.py chatid                       # after you message your bot, shows your chat id
  python3 alert.py voices test                  # makes 1 Urdu voice note (check the key + voice)
  python3 alert.py voices demo                  # makes the voice notes for the demo classes
  python3 alert.py voices all                   # makes all of them (from ~/plant/classes.txt)
  python3 alert.py voices demo redo             # remakes them, e.g. after changing UPLIFT_VOICE
  python3 alert.py send Potato___Early_blight   # sends a test message to your phone
  python3 alert.py wa-hello                     # sends Meta's hello_world template (checks WhatsApp setup)

WhatsApp 24-hour rule: Milo can only send its own messages within 24 h of your last
message to its WhatsApp number. Before a demo, send it "hi".

Voice notes are saved in ~/voice/ and reused, so each one is only made once.
If one is missing when Milo needs it, it's made on the spot.
"""
import json, os, sys, threading, time, uuid, urllib.parse, urllib.request, urllib.error
from farmer_msgs import urdu, text_message, slug

SECRETS = os.path.expanduser("~/milo_secrets.env")
VOICE_DIR = os.path.expanduser("~/voice")
CLASSES = os.path.expanduser("~/plant/classes.txt")
UPLIFT_URL = "https://api.upliftai.org/v1/synthesis/text-to-speech"
UPLIFT_VOICE = "v_8eelc901"          # Uplift's "Info/Education" voice
UPLIFT_FORMAT = "MP3_22050_128"
DEMO = ["Potato___Early_blight", "Potato___Late_blight", "Potato___healthy",
        "Grape___Black_rot", "Grape___healthy", "Tomato___Late_blight", "Tomato___healthy"]


# ---------- settings ----------
def load_config(quiet=False):
    cfg = {}
    if os.path.exists(SECRETS):
        for line in open(SECRETS, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip().strip('"').strip("'")
    for k in ("TELEGRAM_TOKEN", "TELEGRAM_CHAT_ID", "UPLIFT_API_KEY", "WA_TOKEN", "WA_PHONE_ID", "WA_TO"):
        cfg.setdefault(k, os.environ.get(k, ""))
    return cfg


def tg_ready(cfg):
    return bool(cfg.get("TELEGRAM_TOKEN") and cfg.get("TELEGRAM_CHAT_ID"))


def wa_ready(cfg):
    return bool(cfg.get("WA_TOKEN") and cfg.get("WA_PHONE_ID") and cfg.get("WA_TO"))


def ready(cfg):
    """True if at least one channel is set up (Uplift is optional: without it, no voice note)."""
    return tg_ready(cfg) or wa_ready(cfg)


# ---------- Uplift: Urdu voice notes ----------
def voice_path(class_name):
    return os.path.join(VOICE_DIR, slug(class_name) + ".mp3")


def make_voice(class_name, key, force=False, voice=None):
    """Returns the path of the Urdu voice note, making it with Uplift if needed."""
    path = voice_path(class_name)
    if os.path.exists(path) and not force:
        return path
    if not key:
        raise RuntimeError("no UPLIFT_API_KEY in ~/milo_secrets.env")
    body = json.dumps({"voiceId": voice or UPLIFT_VOICE, "text": urdu(class_name),
                       "outputFormat": UPLIFT_FORMAT}).encode("utf-8")
    req = urllib.request.Request(UPLIFT_URL, data=body, method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            audio = r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Uplift {e.code}: {e.read()[:200].decode('utf-8', 'replace')}")
    if len(audio) < 1000 or audio[:1] in (b"{", b"<"):
        raise RuntimeError(f"Uplift didn't send audio: {audio[:200]!r}")
    os.makedirs(VOICE_DIR, exist_ok=True)
    open(path, "wb").write(audio)
    return path


# ---------- Telegram ----------
def _multipart(fields, files):
    """Builds a multipart/form-data body (no extra libraries needed on Milo)."""
    b = uuid.uuid4().hex
    out = []
    for k, v in fields.items():
        out += [f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n".encode(),
                str(v).encode("utf-8"), b"\r\n"]
    for k, (name, data, ctype) in files.items():
        out += [f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"; filename=\"{name}\"\r\n"
                f"Content-Type: {ctype}\r\n\r\n".encode(), data, b"\r\n"]
    out.append(f"--{b}--\r\n".encode())
    return b"".join(out), f"multipart/form-data; boundary={b}"


def tg(cfg, method, fields=None, files=None):
    url = f"https://api.telegram.org/bot{cfg['TELEGRAM_TOKEN']}/{method}"
    if files:
        data, ctype = _multipart(fields or {}, files)
    else:
        data, ctype = urllib.parse.urlencode(fields or {}).encode(), "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data, method="POST", headers={"Content-Type": ctype})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            res = json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            res = json.loads(e.read())
        except Exception:
            res = {"ok": False, "description": f"HTTP {e.code}"}
    except Exception as e:
        res = {"ok": False, "description": f"no connection: {e}"}
    return res.get("ok", False), res.get("description", "") or res.get("result", "")


def send_telegram(cfg, class_name, confidence, image=None):
    """Photo + caption (or just text), then the Urdu voice note. Returns (ok, info)."""
    chat = cfg["TELEGRAM_CHAT_ID"]
    caption = text_message(class_name, confidence)
    if image and os.path.exists(image):
        ok, info = tg(cfg, "sendPhoto", {"chat_id": chat, "caption": caption},
                      {"photo": (os.path.basename(image), open(image, "rb").read(), "image/jpeg")})
    else:
        ok, info = tg(cfg, "sendMessage", {"chat_id": chat, "text": caption})
    if not ok:
        return False, f"Telegram: {info}"
    path, err = get_voice(cfg, class_name)
    if not path:
        return True, f"text sent, no voice note ({err})"
    audio = open(path, "rb").read()
    ok, info = tg(cfg, "sendVoice", {"chat_id": chat},
                  {"voice": (os.path.basename(path), audio, "audio/mpeg")})
    if not ok:   # some Telegram apps want voice notes as OGG; send it as an audio file instead
        ok, info = tg(cfg, "sendAudio", {"chat_id": chat, "title": "Milo - " + slug(class_name)},
                      {"audio": (os.path.basename(path), audio, "audio/mpeg")})
    return ok, ("photo + text + Urdu voice note sent" if ok else f"text sent, voice failed: {info}")


# ---------- WhatsApp (Meta Cloud API) ----------
GRAPH = "https://graph.facebook.com/v23.0"


def wa_call(cfg, path, payload=None, files=None):
    url = f"{GRAPH}/{path}"
    if files:
        data, ctype = _multipart(payload or {}, files)
    else:
        data, ctype = json.dumps(payload).encode("utf-8"), "application/json"
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "Authorization": f"Bearer {cfg['WA_TOKEN']}", "Content-Type": ctype})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return True, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read()).get("error", {})
        except Exception:
            err = {}
        code, msg = err.get("code"), err.get("message", f"HTTP {e.code}")
        if code == 190:
            msg += " (the WhatsApp token expired: make a new one in API Setup and update WA_TOKEN)"
        if code in (131047, 131026):
            msg += " (24-hour rule: send Milo's WhatsApp number a message first)"
        return False, f"{msg} [code {code}]"
    except Exception as e:
        return False, f"no connection: {e}"


def wa_upload(cfg, path, mime):
    ok, res = wa_call(cfg, f"{cfg['WA_PHONE_ID']}/media", {"messaging_product": "whatsapp", "type": mime},
                      {"file": (os.path.basename(path), open(path, "rb").read(), mime)})
    return (ok and res.get("id")), (res if not ok else "")


def wa_message(cfg, body):
    return wa_call(cfg, f"{cfg['WA_PHONE_ID']}/messages",
                   {"messaging_product": "whatsapp", "recipient_type": "individual", "to": cfg["WA_TO"], **body})


def to_ogg(mp3):
    """WhatsApp shows a real voice-note bubble only for OGG/Opus. Convert if ffmpeg is on Milo."""
    import shutil, subprocess
    if not shutil.which("ffmpeg"):
        return None
    ogg = mp3[:-4] + ".ogg"
    if not os.path.exists(ogg):
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-c:a", "libopus", "-b:a", "32k",
                            "-ac", "1", "-ar", "48000", ogg], capture_output=True)
        if r.returncode != 0:
            return None
    return ogg


def send_whatsapp(cfg, class_name, confidence, image=None):
    caption = text_message(class_name, confidence)
    if image and os.path.exists(image):
        mid, err = wa_upload(cfg, image, "image/jpeg")
        if not mid:
            return False, f"photo upload: {err}"
        ok, res = wa_message(cfg, {"type": "image", "image": {"id": mid, "caption": caption}})
    else:
        ok, res = wa_message(cfg, {"type": "text", "text": {"body": caption}})
    if not ok:
        return False, res
    path, err = get_voice(cfg, class_name)
    if not path:
        return True, f"text sent, no voice note ({err})"
    ogg = to_ogg(path)
    if ogg:
        mid, err = wa_upload(cfg, ogg, "audio/ogg")
        audio = {"id": mid, "voice": True} if mid else None
    else:
        mid, err = wa_upload(cfg, path, "audio/mpeg")
        audio = {"id": mid} if mid else None
    if not audio:
        return True, f"text sent, voice upload failed: {err}"
    ok, res = wa_message(cfg, {"type": "audio", "audio": audio})
    return ok, ("photo + text + Urdu voice note sent" if ok else f"text sent, voice failed: {res}")


def get_voice(cfg, class_name):
    try:
        return make_voice(class_name, cfg.get("UPLIFT_API_KEY"), voice=cfg.get("UPLIFT_VOICE")), ""
    except Exception as e:
        return None, str(e)


def send(class_name, confidence, image=None, cfg=None):
    """Sends to every channel that's set up. Returns (ok, info); ok if at least one worked."""
    cfg = cfg or load_config()
    results = []
    if wa_ready(cfg):
        results.append(("WhatsApp",) + send_whatsapp(cfg, class_name, confidence, image))
    if tg_ready(cfg):
        results.append(("Telegram",) + send_telegram(cfg, class_name, confidence, image))
    if not results:
        return False, "no WhatsApp or Telegram set up in ~/milo_secrets.env"
    info = "; ".join(f"{name}: {inf}" for name, ok, inf in results)
    return any(ok for _, ok, _ in results), info


def send_in_background(class_name, confidence, image=None, on_done=None):
    """For scan.py: sends without holding up the robot. on_done(ok, info) is called after."""
    def run():
        ok, info = send(class_name, confidence, image)
        print(f"\nFarmer message: {'sent' if ok else 'NOT sent'} - {info}")
        if on_done:
            on_done(ok, info)
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


# ---------- command line ----------
def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd, cfg = sys.argv[1], load_config()

    if cmd == "chatid":
        if not cfg.get("TELEGRAM_TOKEN"):
            sys.exit("Put TELEGRAM_TOKEN in ~/milo_secrets.env first.")
        url = f"https://api.telegram.org/bot{cfg['TELEGRAM_TOKEN']}/getUpdates"
        res = json.loads(urllib.request.urlopen(url, timeout=20).read())
        chats = {}
        for u in res.get("result", []):
            m = u.get("message") or u.get("edited_message") or {}
            c = m.get("chat", {})
            if c:
                chats[c["id"]] = c.get("first_name") or c.get("title") or ""
        if not chats:
            sys.exit("No messages yet. Send your bot any message in Telegram, then run this again.")
        for cid, name in chats.items():
            print(f"TELEGRAM_CHAT_ID={cid}   ({name})")

    elif cmd == "wa-hello":
        if not wa_ready(cfg):
            sys.exit("Put WA_TOKEN, WA_PHONE_ID and WA_TO in ~/milo_secrets.env first.")
        ok, res = wa_message(cfg, {"type": "template",
                                   "template": {"name": "hello_world", "language": {"code": "en_US"}}})
        print("Sent hello_world. Reply to it on WhatsApp to open the 24-hour window." if ok else f"Failed: {res}")

    elif cmd == "voices":
        mode = sys.argv[2] if len(sys.argv) > 2 else "demo"
        redo = "redo" in sys.argv[3:]          # remake existing notes, e.g. after changing the voice
        classes = (["Potato___Early_blight"] if mode == "test" else DEMO if mode == "demo"
                   else [c for c in open(CLASSES).read().splitlines() if c.strip()])
        for c in classes:
            try:
                p = make_voice(c, cfg.get("UPLIFT_API_KEY"), force=(mode == "test" or redo),
                               voice=cfg.get("UPLIFT_VOICE"))
                print(f"  {os.path.getsize(p) // 1024:4d} KB  {p}")
            except Exception as e:
                sys.exit(f"  failed on {c}: {e}")
        print(f"Voice notes are in {VOICE_DIR}/")

    elif cmd == "send":
        c = sys.argv[2] if len(sys.argv) > 2 else "Potato___Early_blight"
        conf = float(sys.argv[3]) if len(sys.argv) > 3 else 0.95
        image = sys.argv[4] if len(sys.argv) > 4 else None
        print(text_message(c, conf))
        ok, info = send(c, conf, image)
        print(("Sent: " if ok else "Failed: ") + str(info))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
