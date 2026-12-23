"""Run the checked-in suites, never an editable install from another checkout."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scratch-root', type=Path, default=root / 'artifacts' / 'test-scratch')
    scratch_root = parser.parse_args().scratch_root.resolve()
    scratch_root.mkdir(parents=True, exist_ok=True)
    scratch = tempfile.mkdtemp(prefix='calibration-', dir=scratch_root)
    environment = dict(os.environ, TEMP=scratch, TMP=scratch, TMPDIR=scratch)
    dependency = root / 'dependencies/cad-calibration'
    paths = [str(root / 'beamng.cad/FramePipeline'), str(dependency / 'Test Harness'),
             str(dependency / 'Vehicle Wizard')]
    try:
        for tests in (root / 'tests', dependency / 'Test Harness/tests', dependency / 'Vehicle Wizard/tests'):
            code = (
                f"import sys,unittest;sys.path[:0]={paths!r};"
                f"suite=unittest.defaultTestLoader.discover({str(tests)!r});"
                "result=unittest.TextTestRunner(verbosity=2).run(suite);"
                "sys.exit(not result.wasSuccessful())"
            )
            result = subprocess.run([sys.executable, '-X', 'utf8', '-c', code], cwd=root, env=environment)
            if result.returncode:
                return result.returncode
        return 0
    finally:
        try:
            os.rmdir(scratch)
        except OSError:
            print(f'Test scratch retained at {scratch}')


if __name__ == '__main__':
    sys.exit(main())
