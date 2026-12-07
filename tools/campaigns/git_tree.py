"""Read committed Git objects without checking out candidate source."""
import subprocess


def git(*args, cwd=None):
    result = subprocess.run(["git", *map(str, args)], cwd=cwd, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip() or f"git {args[0]} failed")
    return result.stdout.decode("utf-8").rstrip("\n")
