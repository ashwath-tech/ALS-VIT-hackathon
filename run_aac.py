"""Start the board with its local runtime. Never install or download at launch."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from continuum.aac.runtime import ROOT, interpreter


def launch():
    python = interpreter("aac")
    if not python.is_file():
        sys.exit("Missing AAC environment. Run python setup_aac.py first.")
    if (
        Path(sys.prefix).resolve() != (ROOT / ".venv-aac").resolve()
        or not sys.flags.isolated
    ):
        os.execv(python, [str(python), "-I", str(ROOT / "run_aac.py"), *sys.argv[1:]])
    from continuum.aac.__main__ import main

    main()


if __name__ == "__main__":
    launch()
