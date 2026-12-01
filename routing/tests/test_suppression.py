import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from routing.plan import ROOT, build_plan, load_config, load_overrides, load_rows

HERE = Path(__file__).resolve().parent
ROWS = load_rows(HERE.parent / "input" / "todays_soldouts.csv")
GOLDEN = json.loads((HERE / "fixtures" / "plan_2_15_0.json").read_text())
HEADER = "deal_id,merchant_id,reason,source,added_on\n"


def task_ids(today, carried):
    return [p["task_id"] for p in today + carried]


class SuppressionOnTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.file = Path(self.dir.name) / "suppressions.csv"

    def plan(self, body):
        self.file.write_text(HEADER + body)
        config = dict(load_config(), suppress_soldout_tasks=True, suppression_file=str(self.file))
        with mock.patch("sys.stderr"):
            return build_plan(ROWS, config=config)

    def test_listed_deal_gets_no_task(self):
        ids = task_ids(*self.plan("D11006-2,M11006,auto-replenish weekly,desk,2026-12-01\n"))
        self.assertNotIn("T-0001", ids)
        self.assertIn("T-0003", ids)  # same merchant, other deal

    def test_merchant_row_covers_all_its_deals(self):
        ids = task_ids(*self.plan(",M10766,manual arrangement,merchant_ops,2026-12-01\n"))
        self.assertNotIn("T-0009", ids)
        self.assertNotIn("T-0017", ids)

    def test_promised_callback_is_kept(self):
        ids = task_ids(*self.plan(",M11543,test,desk,2026-12-01\n"))
        self.assertIn("T-0004", ids)  # callback promised
        self.assertNotIn("T-0022", ids)  # plain restock on the same merchant

    def test_freed_time_goes_to_the_next_task(self):
        golden_today = [p["task_id"] for p in GOLDEN["today"]]
        first_restock = next(p for p in GOLDEN["today"] if p["reason"] == "restock")
        today, _ = self.plan(f"{first_restock['deal_id']},,test,desk,2026-12-01\n")
        self.assertEqual(len(today), len(golden_today))
        self.assertEqual([p["task_id"] for p in today][-1], GOLDEN["carried"][0]["task_id"])

    def test_bad_file_suppresses_nothing(self):
        result = self.plan(",,no id,desk,2026-12-01\n")
        self.assertEqual(json.loads(json.dumps(dict(zip(["today", "carried"], result)))), GOLDEN)

    def test_missing_file_suppresses_nothing(self):
        config = dict(load_config(), suppress_soldout_tasks=True,
                      suppression_file=str(Path(self.dir.name) / "nope.csv"))
        with mock.patch("sys.stderr"):
            result = build_plan(ROWS, config=config)
        self.assertEqual(json.loads(json.dumps(dict(zip(["today", "carried"], result)))), GOLDEN)


class SwitchLocationTest(unittest.TestCase):
    def test_env_override_wins(self):
        with mock.patch("routing.plan.load_overrides",
                        return_value={"routing": {"suppress_soldout_tasks": True}}):
            self.assertIs(load_config()["suppress_soldout_tasks"], True)

    def test_shipped_overrides_leave_the_switch_to_routing_json(self):
        # Rollback means switching it off in config/routing.json; an override would beat that.
        self.assertNotIn("suppress_soldout_tasks", load_overrides().get("routing", {}))
        self.assertIn("suppress_soldout_tasks",
                      json.loads((ROOT / "config" / "routing.json").read_text()))


if __name__ == "__main__":
    unittest.main()
