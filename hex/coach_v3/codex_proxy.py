"""JSON-RPC over the official local 'codex app-server proxy' byte tunnel.

The control socket uses WebSocket frames, not stdio JSON lines. No host,
token, socket override or daemon lifecycle control is accepted here.
"""
import base64
import hashlib
import json
import os
import queue
import struct
import subprocess
import threading
import time

import gpt_cli

GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_MESSAGE = 12 << 20

def _read_exact(stream, count):
    buf = bytearray()
    while len(buf) < count:
        section = stream.read(count - len(buf))
        if not section:
            raise EOFError()
        buf.extend(section)
    return bytes(buf)


def _upgrade(reader, writer):
    key = base64.b64encode(os.urandom(16))
    writer.write(b"GET / HTTP/1.1\r\nHost: localhost\r\n"
                 b"Connection: Upgrade\r\nUpgrade: websocket\r\n"
                 b"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: " + key + b"\r\n\r\n")
    writer.flush()
    status = reader.readline(1024).split()
    if status[:2] != [b"HTTP/1.1", b"101"]:
        raise ValueError("Local WebSocket upgrade rejected")
    headers = {}
    for _ in range(48):
        line = reader.readline(4096)
        if line == b"\r\n":
            break
        k, sep, v = line.partition(b":")
        if not sep or not line.endswith(b"\r\n") or k.lower() in headers:
            raise ValueError("Invalid WebSocket header")
        headers[k.lower()] = v.strip()
    else:
        raise ValueError("Too many headers")
    accept = base64.b64encode(hashlib.sha1(key + GUID).digest())
    if (headers.get(b"sec-websocket-accept") != accept
            or headers.get(b"upgrade", b"").lower() != b"websocket"
            or b"upgrade" not in [x.strip() for x in headers.get(b"connection", b"").lower().split(b",")]
            or b"sec-websocket-extensions" in headers or b"sec-websocket-protocol" in headers):
        raise ValueError("Invalid local WebSocket response")


def _frame(op, payload):
    n = len(payload)
    if n > MAX_MESSAGE or (op >= 8 and n > 125):
        raise ValueError("Message too long")
    head = bytes([128 | op])
    if n < 126:
        head += bytes([128 | n])
    elif n < 65536:
        head += b"\xfe" + struct.pack("!H", n)
    else:
        head += b"\xff" + struct.pack("!Q", n)
    mask = os.urandom(4)
    data = bytearray(payload)
    for i, octet in enumerate(mask):
        data[i::4] = data[i::4].translate(bytes(v ^ octet for v in range(256)))
    return head + mask + data


def _messages(reader, control):
    parts = None
    while True:
        first, second = _read_exact(reader, 2)
        op, final = first & 15, first & 128
        if first & 112 or second & 128 or op not in (0, 1, 8, 9, 10):
            raise ValueError("Unsupported local frame")
        n = second
        if op >= 8 and (not final or n > 125):
            raise ValueError("Malformed control")
        if n >= 126:
            n = int.from_bytes(_read_exact(reader, 2 if n == 126 else 8), "big")
        if n > MAX_MESSAGE or (op < 8 and parts is not None and n + len(parts) > MAX_MESSAGE):
            raise ValueError("Local message too large")
        if op == 8:
            return
        payload = _read_exact(reader, n)
        if op >= 8:
            if op == 9:
                control(10, payload)
            continue
        if (op == 1) != (parts is None):
            raise ValueError("Malformed continuation")
        if op == 1:
            parts = bytearray()
        parts.extend(payload)
        if final:
            obj = json.loads(parts.decode("utf8"))
            parts = None
            if not isinstance(obj, dict):
                raise ValueError("Malformed RPC")
            yield obj


class Proxy(gpt_cli.Server):
    """A single short-lived client. Closing it only disconnects this proxy."""
    shared = True

    def __init__(self, exe, cwd, env):
        self.q = queue.Queue(maxsize=1536)
        self.n, self.why, self.account_ok = 0, "", False
        self.models, self.default = {}, ""
        self.stopping = threading.Event()
        self.ready = threading.Event()
        self.opened = False
        self.output = threading.Lock()
        self.proc = subprocess.Popen([exe, "app-server", "proxy"], cwd=str(cwd), env=env,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, creationflags=gpt_cli.NO_WINDOW)
        self.readers = [threading.Thread(target=fn, daemon=True) for fn in (self._read, self._err)]
        for t in self.readers:
            t.start()

    def _write(self, op, raw):
        with self.output:
            if self.stopping.is_set():
                raise EOFError()
            self.proc.stdin.write(_frame(op, raw))
            self.proc.stdin.flush()

    def _read(self):
        try:
            _upgrade(self.proc.stdout, self.proc.stdin)
            self.opened = True
            self.ready.set()
            for message in _messages(self.proc.stdout, self._write):
                if self.stopping.is_set():
                    return
                self.q.put_nowait(message)
        except (OSError, ValueError, EOFError, queue.Full, RecursionError):
            pass
        finally:
            self.ready.set()
            try:
                self.q.put_nowait(None)
            except queue.Full:
                self.stopping.set()

    def open(self, deadline, alive=lambda: True, *, catalog=False):
        while not self.ready.wait(.025):
            if not alive():
                raise gpt_cli.Cancelled()
            if time.monotonic() >= deadline:
                raise TimeoutError()
        if not self.opened:
            raise EOFError()
        super().open(deadline, alive, catalog=catalog)

    def send(self, obj):
        self._write(1, json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf8"))

    def close(self):
        self.stopping.set()
        super().close()
