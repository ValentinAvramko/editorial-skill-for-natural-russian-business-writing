"""Целевые проверки состава выборок, экспорта и порогов отчёта."""

import argparse
import json
from pathlib import Path
import tempfile
import unittest

import eval_runner as er


def filled(index):
    return {
        "case_id": index,
        "title": f"Пример {index}",
        "candidate_output": "Текст",
        "scores": dict.fromkeys((key for key, _ in er.CRITERIA), 2),
    }


class RunTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)

    def report(self, payload):
        src = self.directory / "run.json"
        src.write_text(json.dumps(payload), encoding="utf-8")
        dest = self.directory / "report.md"
        er.command_report(argparse.Namespace(input=src, output=dest))
        return dest.read_text(encoding="utf-8")

    def test_suites_and_input_isolation(self):
        for suite, ids in er.SUITES.items():
            cases = er.select_cases(suite)
            self.assertEqual([c.case_id for c in cases], list(ids))
            dst = self.directory / "tasks.json"
            args = er.build_parser().parse_args(
                [
                    "export-cases",
                    "--suite",
                    suite,
                    "--inputs-only",
                    "--output",
                    str(dst),
                ]
            )
            args.func(args)
            self.assertEqual(
                json.loads(dst.read_text(encoding="utf-8")),
                {"inputs": [c.input_text for c in cases]},
            )
            run = {"suite": suite, "cases": [filled(i) for i in ids]}
            self.assertIn(f"`Готово`: {len(ids)}", self.report(run))

    def test_old_reports(self):
        for ids in (range(1, 21), range(1, 33), range(21, 33)):
            self.assertIn("Сильно", self.report({"cases": [filled(i) for i in ids]}))

    def test_invalid_runs(self):
        ids = list(er.SUITES["holdout"])
        for bad in ([], ids[:-1], ids + [68], ids[:-1] + [67], [1] + ids[1:]):
            with self.subTest(ids=bad), self.assertRaises(ValueError):
                self.report({"suite": "holdout", "cases": [filled(i) for i in bad]})
        for bad in ("", " \n ", None, 2):
            rows = [filled(i) for i in ids]
            rows[0]["candidate_output"] = bad
            with self.subTest(answer=bad), self.assertRaises(ValueError):
                self.report({"suite": "holdout", "cases": rows})
        for bad in (-1, 3, True, 2.0, "2", None):
            rows = [filled(i) for i in ids]
            rows[0]["scores"]["business_tone"] = bad
            with self.subTest(score=bad), self.assertRaises(ValueError):
                self.report({"suite": "holdout", "cases": rows})

    def test_decision_boundaries(self):
        for total, expected in [
            (10, er.DECISION_FAIL),
            (11, er.DECISION_NEEDS_WORK),
            (14, er.DECISION_NEEDS_WORK),
            (15, er.DECISION_READY),
        ]:
            row = filled(1)
            for key, _ in er.CRITERIA[2 : 2 + 16 - total]:
                row["scores"][key] = 1
            r = er.build_case_reports([row])[0]
            self.assertEqual((r["total"], r["decision"]), (total, expected))
        for key in ("meaning_preserved", "no_invented_details"):
            row = filled(1)
            row["scores"][key] = 0
            self.assertEqual(
                er.build_case_reports([row])[0]["decision"], er.DECISION_FAIL
            )


if __name__ == "__main__":
    unittest.main()
