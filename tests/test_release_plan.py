"""packaging/release-plan.sh: when a release builds its packages, and when it publishes ones already built."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from couch_doom import __version__

ROOT = Path(__file__).resolve().parents[1]
TAG = f"v{__version__}"

pytestmark = pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="runs on GitHub's Linux")


def _plan(tmp_path, runs=(), packages=5, tagged=False, **env):
    """Run the script with stand-ins for `gh` and `git`. `runs` is what each look for the earlier run finds."""
    (tmp_path / "runs").write_text("".join(f"{line}\n" for line in runs))
    (tmp_path / "gh").write_text(f"""#!/bin/sh
case "$2" in
  *artifacts) echo {packages} ;;
  *) head -n 1 "{tmp_path}/runs"; sed -i.bak 1d "{tmp_path}/runs" ;;
esac
""")
    (tmp_path / "git").write_text(f"#!/bin/sh\n{'echo abc refs/tags/' + TAG if tagged else ':'}\n")
    for tool in ("gh", "git"):
        (tmp_path / tool).chmod(0o755)
    out = tmp_path / "out"
    env = {"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": TAG, "GITHUB_EVENT_NAME": "push", "GITHUB_REPOSITORY": "o/r",
           "GITHUB_SHA": "0123456789", "GITHUB_OUTPUT": str(out), "POLL_SECONDS": "0", **env}
    done = subprocess.run(["bash", "packaging/release-plan.sh"], cwd=ROOT, capture_output=True, text=True,
                          env={**os.environ, "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}", **env})
    return dict(line.split("=", 1) for line in out.read_text().splitlines()) if done.returncode == 0 else done.stderr


def test_main_builds_a_version_only_until_it_is_released(tmp_path):
    main = {"GITHUB_REF_TYPE": "branch", "GITHUB_REF_NAME": "main"}
    assert _plan(tmp_path, **main) == {"name": TAG, "build": "true", "run": ""}
    (tmp_path / "out").unlink()
    assert _plan(tmp_path, tagged=True, **main) == {"name": TAG, "build": "false", "run": ""}


def test_a_tag_publishes_what_main_built_waiting_for_it_if_needed(tmp_path):
    runs = ["7 queued -", "7 in_progress -", "7 completed success"]
    assert _plan(tmp_path, runs) == {"name": TAG, "build": "false", "run": "7"}


@pytest.mark.parametrize("runs, packages", [(["- - -"], 0), (["7 completed failure"], 5), (["7 completed cancelled"], 2),
                                            (["7 completed success"], 0), (["7 completed success"], 4)])
def test_a_tag_builds_for_itself_when_main_left_nothing_complete(tmp_path, runs, packages):
    assert _plan(tmp_path, runs, packages) == {"name": TAG, "build": "true", "run": ""}


def test_a_tag_that_is_not_the_apps_version_stops_there(tmp_path):
    assert TAG in _plan(tmp_path, GITHUB_REF_NAME="v0.0.1")


def test_a_manual_run_makes_dev_packages(tmp_path):
    manual = {"GITHUB_REF_TYPE": "branch", "GITHUB_REF_NAME": "main", "GITHUB_EVENT_NAME": "workflow_dispatch"}
    assert _plan(tmp_path, **manual) == {"name": "dev-0123456", "build": "true", "run": ""}
