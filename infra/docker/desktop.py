import base64
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from PIL import ImageGrab

os.environ.update(DISPLAY=":91", HOME="/tmp", XDG_RUNTIME_DIR="/tmp")
data = json.loads(base64.urlsafe_b64decode(sys.argv[1]))


def launch(*argv):
    subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def xdo(*args):
    subprocess.run(["xdotool", *args], check=True, timeout=3, stdout=subprocess.DEVNULL)


if data["action"] == "start":
    launch("Xvfb", ":91", "-screen", "0", "1024x768x24", "-nolisten", "tcp")
    for _ in range(50):
        if Path("/tmp/.X11-unix/X91").exists():
            break
        time.sleep(0.05)
    if data["mode"] == "browser":
        payload = {"width": 1024, "height": 768, "path": data["path"], "interactive": True}
        launch(
            "node",
            "/opt/gradellm/browser.cjs",
            base64.urlsafe_b64encode(json.dumps(payload).encode()).decode(),
        )
    else:
        target = Path("/workspace", data["path"]).resolve(strict=True)
        if not target.is_relative_to("/workspace") or target.suffix != ".py":
            raise ValueError("Expected a Python application inside the workspace")
        launch("python3", str(target))
    time.sleep(1)
elif data["action"] == "click":
    xdo("mousemove", str(data["x"]), str(data["y"]), "click", "1")
elif data["action"] == "type":
    xdo("type", "--delay", "3", "--", data["text"])
elif data["action"] == "key":
    xdo("key", data["key"])
time.sleep(0.12)
output = io.BytesIO()
ImageGrab.grab(xdisplay=":91").convert("RGB").save(output, format="JPEG", quality=68)
print(base64.b64encode(output.getvalue()).decode())
