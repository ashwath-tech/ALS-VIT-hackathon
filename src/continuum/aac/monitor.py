"""Send fresh observations to the model runtime without blocking Tk."""

import json
from pathlib import Path
from queue import Empty, SimpleQueue, Queue, Full
import subprocess
from threading import Thread, Event
from time import perf_counter

from ..policy import CueConfig, CuePolicy, INSUFFICIENT
from .runtime import interpreter


class Monitor:
    def __init__(self, mode):
        self.mode = mode
        self.status = "Starting model"
        self.samples = Queue(maxsize=2)
        self.results = SimpleQueue()
        self.process = subprocess.Popen(
            [interpreter("live"), "-I", Path(__file__).with_name("scorer.py"), mode],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.last = 0
        self.policy = None
        self.failed = False
        self.generation = 0
        self.overrun = Event()
        self.worker = Thread(target=self.run, daemon=True)
        self.worker.start()

    def feed(self, stamp, vector):
        if self.failed:
            return
        try:
            self.samples.put_nowait((self.generation, stamp, vector))
        except Full:
            # Keep policy mutations on the Tk thread, even on a slow scorer.
            self.overrun.set()

    def reset(self):
        self.generation += 1
        if self.policy:
            self.policy.pause()
            self.status = INSUFFICIENT

    def run(self):
        p = self.process
        try:
            threshold, fingerprint = json.loads(p.stdout.readline())
            self.results.put(("ready", threshold, fingerprint))
            while (item := self.samples.get()) is not None:
                generation, stamp, vector = item
                score = None
                if vector is not None and perf_counter() - stamp <= 0.75:
                    p.stdin.write(json.dumps(vector, allow_nan=False) + "\n")
                    p.stdin.flush()
                    score = json.loads(p.stdout.readline())
                self.results.put((generation, stamp, score))
        except (OSError, ValueError, TypeError):
            self.results.put(("failed", None, None))
        finally:
            if p.poll() is None:
                p.kill()
            p.wait()
            p.stdout.close()
            try:
                p.stdin.close()
            except OSError:
                pass

    def poll(self, now):
        if self.overrun.is_set():
            self.overrun.clear()
            self.reset()
        while True:
            try:
                generation, stamp, score = self.results.get_nowait()
            except Empty:
                break
            if generation == "ready":
                self.policy = CuePolicy(CueConfig(stamp, max(0, stamp - 0.10)))
                self.fingerprint = score
                self.status = INSUFFICIENT
            elif generation == "failed":
                self.failed = True
                self.policy = None
                self.status = "Model unavailable"
            elif generation == self.generation and self.policy and stamp > self.last:
                self.last = stamp
                if not 0 <= now - stamp <= 0.75:
                    score = None
                state = self.policy.observe(stamp, score)
                self.status = state.status
                self.score = state.score
                if state.event:
                    return state.event, dict(
                        model=self.mode,
                        score=state.score,
                        threshold=self.policy.config.threshold,
                        schema=self.fingerprint,
                    )
        if self.policy and now - self.last > 0.75:
            self.status = INSUFFICIENT
            self.policy.clear_evidence()
        return None

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=2)
        try:
            self.samples.put_nowait(None)
        except Full:
            pass  # A pending write to the closed child also ends the worker.
        self.worker.join(timeout=1)
