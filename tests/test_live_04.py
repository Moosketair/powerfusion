from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
try:
    from live_04 import measure, select
    from replay_03 import synthetic_case
finally:
    sys.path.remove(str(TOOLS))


class Live04Tests(unittest.TestCase):
    def test_stream_export_is_minimized_and_has_bounded_intervals(self):
        def line(t, east, name):
            ts = datetime.fromtimestamp(t, timezone.utc).isoformat()
            row = json.dumps({"current_summ_delivered": f"{east / 1000:.3f}", "apparent_power": 500,
                              "active_power": "unverified_value", "serial": "private_identifier"})
            return f"{ts} MQTT publish: topic '{name}', payload '{row}'\n"
        lines = [line(t, 9000000 + e, "lab/TIC") for t, e in ((100, 0), (111, 2), (125, 4), (170, 6))]
        lines.insert(1, line(101, 45000, "lab/OTHER"))
        lines.append(line(190, 9000008, "lab/TIC"))
        rows, counts = select(lines, "lab/TIC", 100, 190)
        summary = measure(rows, counts, 90)
        self.assertEqual(summary["publications"], 4)
        self.assertEqual(summary["init_from_first_publication_s"], 25.)
        self.assertAlmostEqual(summary["covered_pct"], 100 * (30 + 20) / 90)
        self.assertEqual(summary["method_covered_s"], {"east_mean": 50.})
        self.assertEqual(summary["unavailable_run_s"]["n"], 2)
        self.assertNotRegex(json.dumps(summary), "private_identifier|unverified_value|9000000|lab/")

    def test_unchanged_counter_at_zero_and_low_charge_abstention(self):
        zero = synthetic_case("steady", 12345, 0)["own"]["bounded_east"]
        low = synthetic_case("steady", 12345, 25)["steady"]["bounded_east"]
        tested = synthetic_case("steady", 12345, 150)["steady"]["bounded_east"]
        self.assertEqual(zero["coverage_pct"], 0.)
        self.assertEqual(low["coverage_pct"], 20.)
        self.assertEqual(tested["coverage_pct"], 100.)
