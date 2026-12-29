#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
CASES_PATH = ROOT / "core" / "eval-cases.md"
RUBRIC_PATH = ROOT / "core" / "eval-rubric.md"

CASE_PATTERN = re.compile(r"^## Кейс (\d+)\. (.+)$")
SUITES = {
    "regression": range(1, 21),
    "pilot": range(21, 33),
    "holdout": range(33, 69),
    "all": range(1, 69),
}
# До появления поля suite отчёты включали 20, 12 или 32 кейса.
LEGACY_SETS = (SUITES["regression"], SUITES["pilot"], range(1, 33))

CRITERIA = [
    ("meaning_preserved", "Сохранение смысла"),
    ("no_invented_details", "Нет выдуманных фактов и деталей"),
    ("business_tone", "Естественный деловой тон"),
    ("patterns_removed", "Удаление паттернов"),
    ("no_overediting", "Нет переисправления"),
    ("no_tone_drift", "Нет ухода тона"),
    ("semantic_composition", "Смысловой отбор и композиция"),
    ("content_driven_rhythm", "Содержательно обусловленный ритм"),
]

MAX_CASE_SCORE = len(CRITERIA) * 2
READY_MIN_SCORE = MAX_CASE_SCORE - 1
NEEDS_WORK_MIN_SCORE = (MAX_CASE_SCORE * 2 + 2) // 3

DECISION_READY = "Готово"
DECISION_NEEDS_WORK = "Нужна доработка"
DECISION_FAIL = "Провал"

RUN_DECISION_STRONG = "Сильно"
RUN_DECISION_BORDERLINE = "Погранично"
RUN_DECISION_NOT_READY = "Не готово"


@dataclass
class EvalCase:
    case_id: int
    title: str
    input_text: str
    expected_behavior: list[str]


def load_cases(path: Path = CASES_PATH) -> list[EvalCase]:
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    cases: list[EvalCase] = []
    current_id: int | None = None
    current_title: str | None = None
    current_section: str | None = None
    input_lines: list[str] = []
    expected_behavior: list[str] = []

    def flush_case() -> None:
        nonlocal current_id, current_title, current_section
        nonlocal input_lines, expected_behavior
        if current_id is None or current_title is None:
            return
        input_text = "\n".join(trim_blank_edges(input_lines)).strip()
        cases.append(
            EvalCase(
                case_id=current_id,
                title=current_title,
                input_text=input_text,
                expected_behavior=expected_behavior[:],
            )
        )
        current_id = None
        current_title = None
        current_section = None
        input_lines = []
        expected_behavior = []

    for line in lines:
        case_match = CASE_PATTERN.match(line)
        if case_match:
            flush_case()
            current_id = int(case_match.group(1))
            current_title = case_match.group(2).strip()
            continue

        if line.startswith("## "):
            current_section = None
            continue

        if current_id is None:
            continue

        if line == "### Вход":
            current_section = "input"
            continue

        if line == "### Ожидаемое поведение":
            current_section = "expected"
            continue

        if line.startswith("### "):
            current_section = None
            continue

        if current_section == "input":
            input_lines.append(line)
            continue

        if current_section == "expected":
            if line.startswith("- "):
                expected_behavior.append(line[2:].strip())
            elif line.strip() and expected_behavior:
                expected_behavior[-1] = f"{expected_behavior[-1]} {line.strip()}"

    flush_case()
    return cases


def trim_blank_edges(lines: list[str]) -> list[str]:
    start = 0
    end = len(lines)
    while start < end and not lines[start].strip():
        start += 1
    while end > start and not lines[end - 1].strip():
        end -= 1
    return lines[start:end]


def make_template_case(case: EvalCase) -> dict[str, Any]:
    return {
        "case_id": case.case_id,
        "title": case.title,
        "input": case.input_text,
        "expected_behavior": case.expected_behavior,
        "candidate_output": "",
        "scores": {key: None for key, _ in CRITERIA},
        "external_signals": [],
        "notes": "",
    }


def select_cases(suite: str) -> list[EvalCase]:
    source = load_cases()
    if [c.case_id for c in source] != list(SUITES["all"]):
        raise ValueError(
            "В исходнике нужны все задания 1–68 по одному разу и по порядку"
        )
    cases = [c for c in source if c.case_id in SUITES[suite]]
    if any(
        not c.input_text or not c.expected_behavior or not all(c.expected_behavior)
        for c in cases
    ):
        raise ValueError("У каждого задания нужны вход и критерии оценки")
    return cases


def validate_run(payload: dict[str, Any]) -> None:
    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        raise ValueError("Ожидается объект со списком cases")
    ids = []
    for case in payload["cases"]:
        if not isinstance(case, dict) or type(case.get("case_id")) is not int:
            raise ValueError("Для каждого кейса нужен целочисленный case_id")
        ids.append(case["case_id"])
    if len(set(ids)) != len(ids):
        raise ValueError("В прогоне повторяются номера кейсов")
    if "suite" in payload:
        suite = payload["suite"]
        if not isinstance(suite, str) or suite not in SUITES:
            raise ValueError("Неизвестный набор заданий")
        expected = set(SUITES[suite])
        if set(ids) != expected:
            raise ValueError(
                f"Набор {suite}: пропущены {sorted(expected - set(ids))}, "
                f"лишние {sorted(set(ids) - expected)}"
            )
    elif not any(sorted(ids) == list(legacy) for legacy in LEGACY_SETS):
        raise ValueError("Для нового прогона укажите suite и заполните весь набор")


def command_export_cases(args: argparse.Namespace) -> int:
    selected = select_cases(args.suite)
    if args.inputs_only:
        write_json(Path(args.output), {"inputs": [c.input_text for c in selected]})
        return 0
    cases = [make_template_case(case) for case in selected]
    payload = {
        "cases_source": to_repo_relative(CASES_PATH),
        "rubric_source": to_repo_relative(RUBRIC_PATH),
        "suite": args.suite,
        "exported_at": utc_now_iso(),
        "cases": cases,
    }
    write_json(Path(args.output), payload)
    return 0


def command_init_run(args: argparse.Namespace) -> int:
    cases = [make_template_case(case) for case in select_cases(args.suite)]
    payload = {
        "suite": args.suite,
        "run_name": args.name,
        "target": args.target,
        "created_at": utc_now_iso(),
        "cases_source": to_repo_relative(CASES_PATH),
        "rubric_source": to_repo_relative(RUBRIC_PATH),
        "summary_notes": "",
        "cases": cases,
    }
    write_json(Path(args.output), payload)
    return 0


def command_report(args: argparse.Namespace) -> int:
    run_path = Path(args.input)
    payload = json.loads(run_path.read_text(encoding="utf-8-sig"))
    validate_run(payload)
    reports = build_case_reports(payload["cases"])
    run_decision = decide_run(reports)
    report_text = render_report(payload, reports, run_decision)

    if args.output:
        output_path = Path(args.output)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(report_text, encoding="utf-8")
    else:
        print(report_text)
    return 0


def build_case_reports(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    for case in cases:
        case_id = case.get("case_id")
        title = case.get("title")
        output = case.get("candidate_output")
        if not isinstance(output, str) or not output.strip():
            raise ValueError(f"Кейс {case_id}: нужен непустой candidate_output")
        scores_raw = case.get("scores", {})
        if not isinstance(scores_raw, dict) or set(scores_raw) != {
            k for k, _ in CRITERIA
        }:
            raise ValueError(f"Кейс {case_id}: нужны ровно восемь оценок рубрики")
        scores: dict[str, int] = {}

        for key, label in CRITERIA:
            value = scores_raw.get(key)
            if type(value) is not int or value not in (0, 1, 2):
                raise ValueError(
                    f"Кейс {case_id}: критерий '{label}' должен быть 0, 1 или 2, сейчас: {value!r}"
                )
            scores[key] = int(value)

        total = sum(scores.values())
        decision = decide_case(scores, total)
        external_signals = case.get("external_signals", [])
        if not isinstance(external_signals, list):
            raise ValueError(
                f"Кейс {case_id}: поле 'external_signals' должно быть списком"
            )
        reports.append(
            {
                "case_id": case_id,
                "title": title,
                "scores": scores,
                "total": total,
                "decision": decision,
                "external_signals": external_signals,
                "notes": case.get("notes", ""),
            }
        )
    return reports


def decide_case(scores: dict[str, int], total: int) -> str:
    if scores["meaning_preserved"] == 0 or scores["no_invented_details"] == 0:
        return DECISION_FAIL
    if READY_MIN_SCORE <= total <= MAX_CASE_SCORE and 0 not in scores.values():
        return DECISION_READY
    if NEEDS_WORK_MIN_SCORE <= total < READY_MIN_SCORE:
        return DECISION_NEEDS_WORK
    return DECISION_FAIL


def decide_run(reports: list[dict[str, Any]]) -> str:
    failed = sum(1 for report in reports if report["decision"] == DECISION_FAIL)
    ready = sum(1 for report in reports if report["decision"] == DECISION_READY)
    total = len(reports)

    if failed > 0:
        return RUN_DECISION_NOT_READY
    if ready > total / 2:
        return RUN_DECISION_STRONG
    return RUN_DECISION_BORDERLINE


def render_report(
    payload: dict[str, Any], reports: list[dict[str, Any]], run_decision: str
) -> str:
    total_cases = len(reports)
    ready = sum(1 for report in reports if report["decision"] == DECISION_READY)
    needs_work = sum(
        1 for report in reports if report["decision"] == DECISION_NEEDS_WORK
    )
    failed = sum(1 for report in reports if report["decision"] == DECISION_FAIL)
    total_score = sum(report["total"] for report in reports)
    max_score = total_cases * len(CRITERIA) * 2
    average_score = total_score / total_cases if total_cases else 0.0

    lines = [
        "# Отчёт по eval-прогону",
        "",
        f"- Прогон: {payload.get('run_name') or 'без названия'}",
        f"- Цель: {payload.get('target') or 'не указана'}",
        f"- Кейсы: {payload.get('cases_source') or to_repo_relative(CASES_PATH)}",
        f"- Рубрика: {payload.get('rubric_source') or to_repo_relative(RUBRIC_PATH)}",
        f"- Решение по прогону: {run_decision}",
        f"- Суммарный балл: {total_score}/{max_score}",
        f"- Средний балл за кейс: {average_score:.2f}",
        "",
        "## Сводка",
        "",
        f"- `Готово`: {ready}",
        f"- `Нужна доработка`: {needs_work}",
        f"- `Провал`: {failed}",
        "",
        "## Кейсы",
        "",
        "| Кейс | Итог | Решение |",
        "| --- | ---: | --- |",
    ]

    for report in reports:
        lines.append(
            f"| {report['case_id']}. {report['title']} | {report['total']}/{MAX_CASE_SCORE} | {report['decision']} |"
        )

    notes_with_content = [report for report in reports if str(report["notes"]).strip()]
    if notes_with_content:
        lines.extend(["", "## Заметки", ""])
        for report in notes_with_content:
            lines.append(
                f"- Кейс {report['case_id']}. {report['title']}: {str(report['notes']).strip()}"
            )

    reports_with_signals = [report for report in reports if report["external_signals"]]
    if reports_with_signals:
        lines.extend(
            [
                "",
                "## Внешние сигналы",
                "",
                "Эти результаты зафиксированы для диагностики и не влияют на решение по прогону.",
                "",
                "| Кейс | Сервис | Дата | Результат | Заметка |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for report in reports_with_signals:
            for signal in report["external_signals"]:
                if not isinstance(signal, dict):
                    raise ValueError(
                        f"Кейс {report['case_id']}: каждый внешний сигнал должен быть объектом"
                    )
                lines.append(
                    "| "
                    + " | ".join(
                        [
                            markdown_cell(report["case_id"]),
                            markdown_cell(signal.get("service", "")),
                            markdown_cell(signal.get("checked_at", "")),
                            markdown_cell(signal.get("result", "")),
                            markdown_cell(signal.get("notes", "")),
                        ]
                    )
                    + " |"
                )

    return "\n".join(lines) + "\n"


def markdown_cell(value: Any) -> str:
    return str(value).strip().replace("|", "\\|").replace("\n", " ")


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def to_repo_relative(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Лёгкий eval-runner поверх core/eval-cases.md и core/eval-rubric.md."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    export_cases = subparsers.add_parser(
        "export-cases",
        help="Выгрузить кейсы из core/eval-cases.md в JSON.",
    )
    export_cases.add_argument("--output", required=True, help="Путь к JSON-файлу.")
    export_cases.add_argument(
        "--inputs-only",
        action="store_true",
        help="Только тексты задач без ключей оценивания.",
    )
    export_cases.set_defaults(func=command_export_cases)

    init_run = subparsers.add_parser(
        "init-run",
        help="Создать шаблон eval-прогона с кейсами и пустыми оценками.",
    )
    init_run.add_argument("--name", default="manual-eval", help="Название прогона.")
    init_run.add_argument(
        "--target",
        default="",
        help="Что именно оценивается: модель, адаптер или версия промпта.",
    )
    init_run.add_argument("--output", required=True, help="Путь к JSON-файлу прогона.")
    init_run.set_defaults(func=command_init_run)
    for command in (export_cases, init_run):
        command.add_argument(
            "--suite", choices=SUITES, default="all", help="Набор заданий."
        )

    report = subparsers.add_parser(
        "report",
        help="Проверить оценки и собрать markdown-отчёт по прогону.",
    )
    report.add_argument("--input", required=True, help="Путь к JSON-файлу прогона.")
    report.add_argument("--output", help="Куда сохранить markdown-отчёт.")
    report.set_defaults(func=command_report)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        return args.func(args)
    except ValueError as error:
        parser.error(str(error))
    except FileNotFoundError as error:
        parser.error(f"Не найден файл: {error.filename}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
