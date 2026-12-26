"""The start file takes the setup of its own plugin (TRDD-SPF7NC18). It runs in this process, so that the gates see it."""
import runpy
import sys
from pathlib import Path

import pytest

START = Path(__file__).resolve().parents[2] / "scripts/ub_gates/start_setup.py"


def test_the_start_file_runs_the_setup_of_its_own_plugin(tmp_path, monkeypatch, capsys):
    gates = tmp_path / "scripts/ub_gates"
    gates.mkdir(parents=True)
    for file in (gates.parent / "__init__.py", gates / "__init__.py", gates / "setup_tools.py"):
        file.write_text("def main():\n    return 7\n", encoding="utf-8")
    monkeypatch.setattr(sys, "path", [str(tmp_path), *sys.path])
    monkeypatch.setattr(sys, "argv", ["start_setup.py", "--root", str(tmp_path / "data"), "--check"])
    # The tests before this one have loaded the plugin already, and a loaded module is taken without a look at the path.
    for name in [name for name in sys.modules if name.split(".")[0] == "scripts"]:
        monkeypatch.delitem(sys.modules, name)
    with pytest.raises(SystemExit) as end:
        runpy.run_path(str(START), run_name="__main__")
    assert end.value.code == 1 and "\"ok\": false" in capsys.readouterr().out
