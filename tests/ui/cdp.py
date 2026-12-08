"""Minimal Chrome DevTools Protocol client (standard library only).

Starts headless Chrome with a throw-away profile and drives one page:
navigation, JavaScript evaluation and real key presses.
"""

import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.request

CHROME_CANDIDATES = [
    os.environ.get("CHROME_PATH", ""),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]

KEYS = {
    "Tab": ("Tab", 9, None),
    "Enter": ("Enter", 13, "\r"),
    " ": ("Space", 32, " "),
}


def find_chrome():
    for path in CHROME_CANDIDATES:
        if path and os.path.exists(path):
            return path
    return shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chrome")


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Browser:
    def __init__(self, chrome, width=1400, height=760):
        self.profile = tempfile.mkdtemp(prefix="nd-ui-chrome-")
        port = _free_port()
        self.proc = subprocess.Popen(
            [chrome, "--headless=new", f"--remote-debugging-port={port}",
             f"--user-data-dir={self.profile}", "--no-first-run", "--lang=en-US", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        self._id = 0
        self._sock = self._connect(port)
        self.cmd("Page.enable")
        self.cmd("Emulation.setDeviceMetricsOverride", width=width, height=height,
                 deviceScaleFactor=1, mobile=False)

    def _connect(self, port):
        deadline = time.monotonic() + 20
        while True:
            try:
                targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2))
                page = next(t for t in targets if t["type"] == "page")
                break
            except Exception:
                if time.monotonic() > deadline:
                    raise RuntimeError("Chrome did not start")
                time.sleep(0.2)
        path = page["webSocketDebuggerUrl"].split(str(port), 1)[1]
        sock = socket.create_connection(("127.0.0.1", port), timeout=30)
        key = base64.b64encode(os.urandom(16)).decode()
        sock.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                      f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                      "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        self._rf = sock.makefile("rb")
        while self._rf.readline() not in (b"\r\n", b""):
            pass
        return sock

    def _send(self, text):
        data = text.encode()
        n = len(data)
        if n < 126:
            head = bytes([0x81, 0x80 | n])
        elif n < 65536:
            head = bytes([0x81, 0xFE]) + struct.pack(">H", n)
        else:
            head = bytes([0x81, 0xFF]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        self._sock.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _recv(self):
        buf = b""
        while True:
            b0, b1 = self._rf.read(2)
            n = b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._rf.read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._rf.read(8))[0]
            payload = self._rf.read(n)
            if b0 & 0x0F > 2:  # control frame
                continue
            buf += payload
            if b0 & 0x80:
                return json.loads(buf)

    def cmd(self, method, **params):
        self._id += 1
        self._send(json.dumps({"id": self._id, "method": method, "params": params}))
        while True:
            msg = self._recv()
            if msg.get("id") == self._id:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg["result"]

    def js(self, expression):
        res = self.cmd("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in res:
            raise RuntimeError(res["exceptionDetails"].get("exception", {}).get("description", res))
        return res["result"].get("value")

    def goto(self, url, ready="window.Alpine !== undefined", timeout=15):
        self.cmd("Page.navigate", url=url)
        self.wait_for(f"document.readyState === 'complete' && ({ready})", timeout)

    def wait_for(self, expression, timeout=10):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                if self.js(expression):
                    return True
            except RuntimeError:
                pass
            time.sleep(0.1)
        return False

    def press(self, key):
        name, code, text = KEYS[key]
        down = dict(key=key, code=name, windowsVirtualKeyCode=code)
        if text:
            self.cmd("Input.dispatchKeyEvent", type="keyDown", text=text, **down)
        else:
            self.cmd("Input.dispatchKeyEvent", type="rawKeyDown", **down)
        self.cmd("Input.dispatchKeyEvent", type="keyUp", **down)
        time.sleep(0.05)

    def click(self, expression):
        """Real mouse click in the middle of the element the JS expression returns."""
        box = self.js(f"(() => {{ const r = ({expression}).getBoundingClientRect();"
                      " return [r.left + r.width / 2, r.top + r.height / 2]; })()")
        for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
            self.cmd("Input.dispatchMouseEvent", type=kind, x=box[0], y=box[1],
                     button="none" if kind == "mouseMoved" else "left", clickCount=1)

    def close(self):
        try:
            self._sock.close()
        finally:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            shutil.rmtree(self.profile, ignore_errors=True)
