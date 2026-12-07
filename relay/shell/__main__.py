"""Run the tool: `python3 -m relay.shell <command> ...`."""

import sys

from relay.shell.cli import run_default

if __name__ == "__main__":
    sys.exit(run_default())
