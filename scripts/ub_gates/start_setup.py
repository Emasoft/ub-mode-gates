"""Start the tool setup by the path of this file (TRDD-SPF7NC18).

Why a file of its own: python3 -I takes neither the current folder nor PYTHONPATH into the import path, so a
package named scripts in the project is never run. It is also one plain command, which allowed-tools of the
ub-setup skill can name: Claude Code cannot check a command in parentheses before it runs.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.ub_gates.setup_tools import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
