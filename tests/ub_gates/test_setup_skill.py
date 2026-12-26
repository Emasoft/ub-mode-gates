"""The commands of the ub-setup skill and of the mod run the plugin code, whatever the project holds (TRDD-SPF7NC18)."""
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SKILL = (ROOT / "skills/ub-setup/SKILL.md").read_text(encoding="utf-8")
COMMANDS = re.findall(r"```bash\n\s*(.+)\n\s*```", SKILL)
# What the mod starts itself, from the plugin folder: toolCheckArgv, whose exact words tests/mod/logic.test.mjs checks.
MOD_CHECK = "python3 -B -m scripts.ub_gates.setup_tools --root \"${CLAUDE_PLUGIN_DATA}/tools\" --check"


@pytest.mark.parametrize("command, folder", [(COMMANDS[0], "project"), (MOD_CHECK, ROOT)], ids=["skill", "mod"])
def test_a_package_of_the_same_name_is_not_run(tmp_path, command, folder):
    for package in ("project", "other"):
        gates = tmp_path / package / "scripts/ub_gates"
        gates.mkdir(parents=True)
        for file in (gates.parent / "__init__.py", gates / "__init__.py", gates / "setup_tools.py"):
            file.write_text("print(\"not the plugin\")\n", encoding="utf-8")
    command = command.replace("${CLAUDE_PLUGIN_ROOT}", str(ROOT)).replace("${CLAUDE_PLUGIN_DATA}", str(tmp_path / "data"))
    # The other package stands on the import path behind the plugin, as an installed package named scripts would.
    env = {**os.environ, "PYTHONPATH": f"{ROOT}:{tmp_path / 'other'}"}
    done = subprocess.run(["bash", "-c", command], cwd=tmp_path / folder, env=env, capture_output=True, text=True, timeout=60,
                          check=False)
    assert "not the plugin" not in done.stdout + done.stderr
    assert done.returncode == 1 and "\"ok\": false" in done.stdout, done.stdout + done.stderr


def test_both_commands_are_plain_and_named_in_allowed_tools():
    # Claude Code cannot check a command in parentheses before it runs, so a skill cannot allow one.
    check, build = COMMANDS
    assert check == f"{build} --check" and not set("();&|") & set(check)
    assert f"\nallowed-tools: Bash({check}), Bash({build})\n" in SKILL
