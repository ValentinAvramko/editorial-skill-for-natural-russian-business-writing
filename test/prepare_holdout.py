"""Подготовить контрольную выборку для зафиксированного редактора без запуска моделей."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from eval_runner import ROOT, load_cases
from prepare_pilot import BRIEF, instructions

ARMS = "ABCEF"
HOLDOUT = range(33, 69)
TRANSFER = (34, 42, 47, 54, 60, 65)
CANDIDATE = "ed15293add22ad8477c9714e4f04a65e574c64b9"
PREFIX_DIGEST = "0cec179d11cfae2ff6e8b42275733517cd12ddd9e330ba9dd7ac4440ad67afc5"
BRIEF_DIGEST = "0550a759f26f1ff3b85c1d14e1a17ffe40faa0cba543f8607286e52f72185f21"


def prepare(baseline: Path, humanizer: Path, candidate: Path, output: Path) -> None:
    name = "humanize-russian-business-text"
    prefixes = {
        "A": "",
        "B": BRIEF + "\n\n",
        "C": instructions(baseline, name),
        "E": instructions(humanizer, "humanizer-ru"),
        "F": instructions(candidate, name, candidate=True),
    }
    if hashlib.sha256(prefixes["F"].encode()).hexdigest() != PREFIX_DIGEST:
        raise ValueError(f"Для F нужен неизменённый skill из {CANDIDATE}")
    if hashlib.sha256(BRIEF.encode()).hexdigest() != BRIEF_DIGEST:
        raise ValueError("Короткая инструкция B изменилась")

    cases = load_cases()
    if [c.case_id for c in cases] != list(range(1, 69)):
        raise ValueError("Нужны все задания 1–68 по одному разу в исходном порядке")
    history = [c.input_text for c in cases[:32]]
    for case in cases[32:]:
        if not case.expected_behavior or not case.input_text:
            raise ValueError(f"Кейс {case.case_id} не заполнен")
        if any(case.input_text in src for src in [*history, *prefixes.values()]):
            raise ValueError(f"Кейс {case.case_id} повторяет доступный текст")
        history.append(case.input_text)

    output.mkdir(parents=True, exist_ok=False)
    for arm, prefix in prefixes.items():
        folder = output / arm
        folder.mkdir()
        for case in cases[32:]:
            text = prefix + case.input_text + "\n"
            (folder / f"{case.case_id}.txt").write_bytes(text.encode("utf-8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--humanizer", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, default=ROOT / "adapters/skill")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.baseline, args.humanizer, args.candidate, args.output)
