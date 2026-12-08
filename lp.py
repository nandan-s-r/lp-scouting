"""Top-level launcher for the 247 VC LP Scouting Terminal."""

from pathlib import Path
import sys

from harness.terminal import main as terminal_main


if __name__ == "__main__":
    sys.exit(terminal_main(["--workspace", str(Path(__file__).resolve().parent), *sys.argv[1:]]))
