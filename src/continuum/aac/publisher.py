"""Isolated demo process. Only this executable publishes to ntfy.sh."""

from pathlib import Path
import sys
import os
from threading import Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from continuum.notify import Delivery, NtfyNotifier


class Output:
    def put(self, result):
        print(result, flush=True)


def main():
    provider = NtfyNotifier(sys.stdin.readline(80).strip())
    worker = Delivery(sys.argv[1], provider, Output())

    # Closing the parent's pipe signals shutdown, including unexpected exits.
    def stop():
        os.read(0, 1)
        worker.stop.set()

    Thread(target=stop, daemon=True).start()
    worker.run()


if __name__ == "__main__":
    main()
