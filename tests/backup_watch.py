"""Run scheduled backups against private synthetic data under the native host."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile


REPO = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="citadel-backup-watch-") as root:
        subprocess.run(
            [REPO / ".build" / "citadel-host", shutil.which("kujo"), "run", "--isolated-imports", "--untrusted",
             "--allow-fs-read", "--allow-fs-write", "--allow-fs-delete", "--allow-clock", "--allow-random", "--allow-env-read",
             "--scheduler-no-timeout", REPO / "tests" / "backup_watch_test.kujo"], cwd=REPO,
            env={**os.environ, "CITADEL_HOME": str(Path(root) / "vaults"), "CITADEL_INSTALL": str(REPO),
                 "KUJO_MODULE_PATH": os.pathsep.join((str(REPO), str(REPO / "src")))},
            check=True, timeout=400,
        )
