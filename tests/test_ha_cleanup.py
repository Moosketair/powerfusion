import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

RUNNER = Path(__file__).resolve().parents[1] / 'tests/ha_lab/run.sh'


@unittest.skipUnless(shutil.which('bash'), 'Bash is required for the Docker runner')
class LabCleanupTests(unittest.TestCase):
    def test_cleanup_attempts_all_own_resources_even_if_broker_removal_fails(self):
        stub = """\
docker() {
    printf '%s\\n' "$*" >> "$PF_CALLS"
    case "$1 $2" in
        'network create') printf 'lab-net\\n' ;;
        'run --detach')
            if [[ "$*" == *container:lab-ha* ]]; then
                printf 'lab-broker\\n'
            else
                printf 'lab-ha\\n'
            fi ;;
        'wait lab-ha') printf '%s\\n' "$PF_EXIT" ;;
        'rm -f')
            if [[ "$3" == lab-broker ]]; then
                printf 'lab broker removal failure\\n' >&2
                return 9
            fi ;;
    esac
}
"""
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)
            script, calls = path / 'stub.sh', path / 'calls'
            script.write_text(stub)
            for lab_status, expected in ((0, 1), (7, 7)):
                with self.subTest(lab_status=lab_status):
                    calls.write_text('')
                    res = subprocess.run(
                        ['bash', RUNNER],
                        env={**os.environ, 'BASH_ENV': str(script), 'PF_CALLS': str(calls),
                             'PF_EXIT': str(lab_status)},
                        capture_output=True, text=True, timeout=5,
                    )
                    self.assertEqual(res.returncode, expected, res)
                    self.assertIn('lab broker removal failure', res.stderr)
                    self.assertEqual(calls.read_text().splitlines()[-3:],
                                     ['rm -f lab-broker', 'rm -f lab-ha', 'network rm lab-net'])
