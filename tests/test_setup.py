"""Run the launchd reload of setup.sh against a fake launchctl."""
import re
import subprocess
import unittest
from pathlib import Path

SETUP = Path(__file__).resolve().parents[1] / "setup.sh"

# bootstrap fails while launchd is still removing the old service.
FAKE_LAUNCHCTL = """
set -euo pipefail
failures=$1
launchctl() {
  echo "$1"
  if [ "$1" = bootstrap ] && [ "$failures" -gt 0 ]; then
    echo "Bootstrap failed: 5: Input/output error" >&2
    return 5
  fi
}
sleep() { failures=$((failures - 1)); }
"""


class LoadLaunchAgentTests(unittest.TestCase):
    def _load(self, failures: int) -> subprocess.CompletedProcess:
        source = SETUP.read_text(encoding="utf-8")
        function = re.search(r"^load_launch_agent\(\) \{\n.*?^\}\n", source, re.M | re.S).group(0)
        script = f'{FAKE_LAUNCHCTL}\n{function}\nload_launch_agent gui/501 dev.test /tmp/test.plist\necho loaded\n'
        return subprocess.run(["bash", "-c", script, "bash", str(failures)], capture_output=True, text=True)

    def test_retries_until_the_old_service_is_gone(self):
        result = self._load(failures=3)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("loaded", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_reports_a_service_that_never_loads(self):
        result = self._load(failures=1000)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("loaded", result.stdout)
        self.assertIn("ERROR: launchd did not load dev.test", result.stderr)
        self.assertIn("5: Input/output error", result.stderr)


if __name__ == "__main__":
    unittest.main()
