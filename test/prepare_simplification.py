"""Готовит шесть исходных вариантов и по запросу седьмой, без оценок и запуска моделей."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

from eval_runner import ROOT, load_cases
from prepare_pilot import BRIEF, instructions

SOURCE = ROOT / "core/experiments/simplification"
NAME = "humanize-russian-business-text"
ARMS = "ABCDEF"
GROUPS = ("штампы", "канцелярит", "заимствования", "кальки", "построение", "чистовые")
CANDIDATE_PREFIX = "0cec179d11cfae2ff6e8b42275733517cd12ddd9e330ba9dd7ac4440ad67afc5"
CHALLENGER_PREFIXES = {
    "7485f8bddadb0c7fbefc3101389cb6328cf4a3a511257bf567e92abd9dd3fdf5": "G",
    "435ad2cfcd5732135b61cfc2a2ef1c4a390a361c654fd73e0d4fcc8e1327ac82": "H",
}


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def read_cases() -> list[dict[str, str]]:
    with (SOURCE / "cases.tsv").open(encoding="utf-8-sig", newline="") as src:
        cases = list(csv.DictReader(src, delimiter="\t"))
    if [row["id"] for row in cases] != [str(i) for i in range(1, 81)]:
        raise ValueError("Нужны все задания 1–80 по одному разу и по порядку")
    seen = set()
    for i, row in enumerate(cases):
        expected = GROUPS[i // 10] if i < 60 else "с нуля"
        if row["group"] != expected or None in row or not all(row.values()):
            raise ValueError(f"Проверьте поля и группу в задании {i + 1}")
        if row["material"] in seen:
            raise ValueError(f"Повтор материала в задании {i + 1}")
        seen.add(row["material"])
    return cases


def prepare(
    baseline: Path, candidate: Path, output: Path, challenger: Path | None = None
) -> None:
    short = (SOURCE / "short.md").read_text(encoding="utf-8").strip()
    examples = (SOURCE / "examples.md").read_text(encoding="utf-8").strip()
    if (
        not short
        or examples.count("**Было.**") != 10
        or examples.count("**Стало.**") != 10
    ):
        raise ValueError("Нужны короткий вариант и десять пар примеров")
    full = instructions(candidate, NAME, candidate=True)
    if digest(full) != CANDIDATE_PREFIX:
        raise ValueError("Для D нужны файлы кандидата ed15293")
    start, body = full.split('<file path="SKILL.md">', 1)
    end = body.rsplit("</file>", 1)[1]
    core = f'{start}<file path="SKILL.md">\n{short}\n</file>'
    pairs = f'\n\n<file path="references/examples.md">\n{examples}\n</file>'
    prefixes = {
        "A": "",
        "B": BRIEF + "\n\n",
        "C": instructions(baseline, NAME),
        "D": full,
        "E": core + end,
        "F": core + pairs + end,
    }
    if challenger is not None:
        new = instructions(challenger, NAME, candidate=True)
        arm = CHALLENGER_PREFIXES.get(digest(new))
        if arm is None:
            raise ValueError("Нужна зафиксированная версия короткого редактора G или H")
        prefixes[arm] = new
    cases = read_cases()
    other = [*prefixes.values(), *(case.input_text for case in load_cases())]
    if any(row["material"] in text for row in cases for text in other):
        raise ValueError(
            "Материал уже есть в инструкциях, примерах или старых заданиях"
        )
    output.mkdir(parents=True, exist_ok=False)
    hashes = {}
    for arm, prefix in prefixes.items():
        (output / arm).mkdir()
        for row in cases:
            task = row["task"] + " Верни только готовый текст."
            material = row["material"]
            if int(row["id"]) > 60:
                material = "Факты и ограничения для нового текста\n" + material
            value = prefix + task + "\n\n" + material + "\n"
            name = f"{arm}/{int(row['id']):02d}.txt"
            (output / name).write_bytes(value.encode("utf-8"))
            hashes[name] = digest(value)
    manifest = json.dumps(hashes, indent=2, sort_keys=True) + "\n"
    (output / "manifest.json").write_bytes(manifest.encode("utf-8"))
    print(f"Входов: {len(hashes)}. SHA-256 manifest.json: {digest(manifest)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument(
        "--candidate", type=Path, required=True, help="Папка skill из ed15293 (D)"
    )
    parser.add_argument(
        "--challenger", type=Path, help="Папка короткого редактора G или H"
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.baseline, args.candidate, args.output, args.challenger)
