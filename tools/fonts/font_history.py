"""Read committed annotations across the repository directory migration."""
from pathlib import Path
import subprocess


def committed_annotation(page: int, root: Path = Path(__file__).resolve().parents[2]) -> str:
    # Before the migration is committed, HEAD still has the old tree. Never
    # substitute the working copy: these verifiers compare it with HEAD.
    for directory in ("datasets/kangxi-gold", "kangxi-gold"):
        command = ["git", "show", f"HEAD:{directory}/annotations/{page:04d}.gj"]
        result = subprocess.run(command, cwd=root, capture_output=True, text=True)
        if result.returncode == 0:
            return result.stdout
    raise subprocess.CalledProcessError(result.returncode, command, result.stdout, result.stderr)
