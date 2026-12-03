from __future__ import annotations

import unittest

from folovo import factcheck

FACTS = [
    {"fact_id": "F1", "metric": "收入增长", "value": 30, "unit": "%"},
    {"fact_id": "F2", "metric": "毛利率", "value": 60, "unit": "%"},
]


class MetricBindingTest(unittest.TestCase):
    def test_swapped_metric_and_value_fails(self) -> None:
        result = factcheck.check_metric_bindings(FACTS, "本季度收入增长 60%，毛利率 30%")
        self.assertEqual("fail", result["status"])
        self.assertEqual(2, len(result["findings"]))
        self.assertEqual({"收入增长", "毛利率"},
                         {row["metric"] for row in result["findings"]})

    def test_correct_pairing_passes(self) -> None:
        result = factcheck.check_metric_bindings(FACTS, "收入增长 30%，毛利率 60%")
        self.assertEqual("checked", result["status"])
        self.assertEqual([], result["findings"])
        self.assertEqual(2, result["checked"])

    def test_number_without_nearby_metric_is_not_bound(self) -> None:
        result = factcheck.check_metric_bindings(
            FACTS, "收入增长 30%。" + "其他业务说明。" * 8 + "新增 60 条记录")
        self.assertEqual("checked", result["status"])
        self.assertEqual(1, result["checked"])
        self.assertEqual([], result["findings"])

    def test_unstructured_facts_stay_existence_only(self) -> None:
        result = factcheck.check_metric_bindings([], "收入增长 60%")
        self.assertEqual("existence_only", result["status"])
        self.assertEqual(0, result["structured_facts"])
        self.assertEqual([], result["findings"])

    def test_aliases_and_units_are_checked(self) -> None:
        facts = [{"fact_id": "F3", "metric": "响应延迟", "aliases": ["延迟"],
                  "value": 10, "unit": "秒"}]
        ok = factcheck.check_metric_bindings(facts, "延迟约 10 秒")
        self.assertEqual("checked", ok["status"])
        bad_unit = factcheck.check_metric_bindings(facts, "延迟约 10 分钟")
        self.assertEqual("fail", bad_unit["status"])


if __name__ == "__main__":
    unittest.main()
