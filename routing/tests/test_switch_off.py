import json
import tempfile
import unittest
from pathlib import Path

from routing.plan import build_plan, load_config, load_rows

HERE = Path(__file__).resolve().parent
ROWS = load_rows(HERE.parent / "input" / "todays_soldouts.csv")
# Output of 2.15.0 (before sold-out suppression was wired) for the shipped input and config.
GOLDEN = json.loads((HERE / "fixtures" / "plan_2_15_0.json").read_text())


def as_json(today, carried):
    return json.loads(json.dumps({"today": today, "carried": carried}))


class SwitchOffTest(unittest.TestCase):
    def test_output_matches_2_15_0(self):
        self.assertEqual(as_json(*build_plan(ROWS)), GOLDEN)

    def test_switch_off_ignores_a_filled_suppression_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "s.csv"
            rows = "".join(f"{r['deal_id']},,test,test,2026-12-01\n" for r in ROWS)
            p.write_text("deal_id,merchant_id,reason,source,added_on\n" + rows)
            config = dict(load_config(), suppress_soldout_tasks=False, suppression_file=str(p))
            self.assertEqual(as_json(*build_plan(ROWS, config=config)), GOLDEN)


if __name__ == "__main__":
    unittest.main()
