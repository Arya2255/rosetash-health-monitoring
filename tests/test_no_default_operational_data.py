import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class NoDefaultOperationalDataTests(unittest.TestCase):
    def test_normal_start_has_no_sample_people_or_gateway_locations(self):
        env = os.environ.copy()
        env.pop("ROZTASH_DEMO_MODE", None)
        check = (
            "import data, map_data; "
            "assert data.DEMO_MODE is False; "
            "assert data.EMPLOYEES == []; "
            "assert data.FACTORY_ZONES == []; "
            "assert data.WEEK_HOURS == []; "
            "assert data.ZONE_NAMES == []; "
            "assert data.ZONE_GW == {}; "
            "assert map_data.MAP_GATEWAYS == []; "
            "assert map_data.MAP_ENTRANCE is None"
        )
        result = subprocess.run(
            [sys.executable, "-c", check],
            cwd=os.path.join(ROOT, "src"),
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
