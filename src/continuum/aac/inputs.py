"""Local input workers. Only the UI thread consumes results."""

import json
import subprocess
import sys
import uuid
from threading import Lock, Thread
from time import perf_counter
from typing import ClassVar

from .board import hit, neutral
from .protocol import LIMIT, decode
from .runtime import ROOT, interpreter

GAZE = interpreter("gaze")
VOICE = ROOT / "audio-speech/listen.py"


def spoken(code, output):
    if code == 0 and output in (b"1\n", b"2\n", b"3\n", b"4\n"):
        return int(output)
    return None


class Continuity:
    """Summarize uninterrupted observations without queuing old positions."""

    def __init__(self, size):
        self.size = size
        self.prev = None
        self.first = 0

    def observe(self, sample, now):
        seq, stamp, state, point = sample
        if state != "tracking" or not 0 <= now - stamp <= 0.25:
            self.prev = None
            return seq
        region = (hit(self.size, point), neutral(self.size, point))
        if self.prev is None or not (
            seq == self.prev[0] + 1
            and 0 < stamp - self.prev[1] <= 0.25
            and region == self.prev[2]
        ):
            self.first = seq
        self.prev = (seq, stamp, region)
        return self.first


class Source:
    def __init__(self, token, size, camera, mic=None, monitor=None):
        self.token, self.size = token, size
        self.session = uuid.uuid4().hex
        self.lock = Lock()
        self.first = 0
        self.latest = self.digit = None
        self.ready = self.done = self.reset = False
        self.mic_name = ""
        self.next_mic = None
        self.feedback = ""
        self.pausing = self.paused = self.verified = False
        self.eyes = token[0] in ("Eyes", "Monitor")
        self.monitor = monitor
        args = (
            [
                GAZE,
                "-I",
                ROOT / "eye-gaze/worker.py",
                self.session,
                *map(str, size),
                str(camera),
            ]
            if self.eyes
            else [sys.executable, "-I", VOICE, "--aac"]
        )
        if self.eyes and monitor:
            args.append("--monitor-only" if token[0] == "Monitor" else "--share")
        if not self.eyes and mic is not None:
            args.extend(["--mic", str(mic)])
        self.process = subprocess.Popen(
            args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.errors = Thread(target=self.drain_errors, daemon=True)
        self.errors.start()
        Thread(target=self.read, daemon=True).start()

    def drain_errors(self):
        with self.process.stderr as stream:
            while line := stream.readline(512):
                if line.startswith(b"AAC_MIC "):
                    fields = line.strip().split(b" ", 2)
                    if len(fields) == 3 and fields[1].isdigit():
                        self.next_mic = int(fields[1])
                        self.mic_name = fields[2].decode("ascii", "replace")[:26]
                elif line.strip() == b"AAC_HEARD":
                    self.feedback = "Hearing speech…"
                elif line.strip() == b"AAC_REPEAT":
                    self.feedback = "Missed it · Say one digit again"
                elif line.strip() == b"AAC_READY":
                    self.ready = True

    def read(self):
        p = self.process
        try:
            with p.stdout as stream:
                if self.eyes:
                    continuity = Continuity(self.size)
                    while line := stream.readline(
                        (4096 if self.monitor else LIMIT) + 1
                    ):
                        if line.rstrip(b"\r\n") == b"PAUSED":
                            with self.lock:
                                if not self.pausing:
                                    raise ValueError(
                                        "Unexpected camera acknowledgement"
                                    )
                                self.latest = None
                                self.reset = False
                                self.paused = True
                                continuity = Continuity(self.size)
                            continue
                        if self.monitor:
                            if len(line) > 4096 or not line.endswith(b"\n"):
                                raise ValueError("Invalid shared packet")
                            packet = json.loads(line)
                            if not isinstance(packet, dict):
                                raise ValueError("Invalid shared packet")
                            vector = packet.pop("features")
                            line = (json.dumps(packet) + "\n").encode()
                        sample = decode(line, self.session, self.size)
                        with self.lock:
                            if self.paused:
                                raise ValueError(
                                    "Unexpected frame after camera release"
                                )
                            if self.pausing:
                                if sample[2] == "calibrating":
                                    self.verified = False
                                continue
                            if self.monitor:
                                self.monitor.feed(sample[1], vector)
                            if self.latest and self.latest[2] == "calibrating":
                                self.reset = True
                            self.first = continuity.observe(sample, perf_counter())
                            self.latest = sample
                else:
                    output = stream.readline(4)
                    if output.endswith(b"\n"):
                        code = p.wait(timeout=1)
                        if not stream.read(1):
                            self.digit = spoken(code, output.replace(b"\r\n", b"\n"))
        except (
            ValueError,
            KeyError,
            OverflowError,
            RecursionError,
            OSError,
            subprocess.TimeoutExpired,
        ):
            pass
        finally:
            if p.poll() is None:
                p.kill()
            p.wait()
            p.stdin.close()
            self.errors.join(timeout=0.25)
            self.done = True

    def take(self):
        with self.lock:
            result = self.latest, self.reset, self.first
            self.latest, self.reset = None, False
            return result

    def command(self, command):
        try:
            self.process.stdin.write(command)
            self.process.stdin.flush()
        except (OSError, ValueError):
            self.kill()
            return False
        return True

    def pause(self, verified):
        with self.lock:
            self.pausing = True
            self.verified = (
                verified
                and not self.reset
                and (self.latest is None or self.latest[2] != "calibrating")
            )
            self.latest = None
        self.command(b"P")

    def resume(self, token):
        with self.lock:
            if not self.paused or self.done:
                return False
            self.token = token
            self.pausing = self.paused = False
        return self.command(b"R")

    def stop(self):
        if self.process.poll() is None:
            self.process.stdin.close()

    def kill(self):
        if self.process.poll() is None:
            self.process.kill()


class Keys:
    """Track normalized keys only while the board has focus."""

    digits: ClassVar = {
        **{48 + i: i for i in range(1, 5)},
        **{96 + i: i for i in range(1, 5)},
    }
    watched = set(digits) | {112, 113, 114, 116, 117, 119, 120, 123, 27, 32}

    def __init__(self):
        self.held = set()
        self.pending = None

    def down(self, key, modified, token, now):
        if key not in self.watched or key in self.held:
            return
        self.held.add(key)
        self.pending = None
        if modified:
            return
        if key in self.digits:
            if len(self.held) == 1:
                self.pending = now + 0.055, token, self.digits[key]
        else:
            return key

    def poll(self, now):
        if self.pending and now >= self.pending[0]:
            _, token, digit = self.pending
            self.pending = None
            return token, digit


class DemoPublisher:
    """Keep the topic out of arguments, event payloads and sensor subprocesses."""

    def __init__(self, path, topic, notices):
        self.process = subprocess.Popen(
            [sys.executable, "-I", ROOT / "src/continuum/aac/publisher.py", path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.process.stdin.write(topic + "\n")
        self.process.stdin.flush()
        self.stopping = False
        self.notices = notices
        Thread(target=self.read, daemon=True).start()

    def read(self):
        with self.process.stdout as stream:
            for line in stream:
                self.notices.put(line.strip())
        if not self.stopping:
            self.notices.put("failed")

    def close(self):
        self.stopping = True
        self.process.stdin.close()
        try:
            self.process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=2)
