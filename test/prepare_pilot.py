"""Подготовить только входы пилота A–E. Ничего не устанавливает и не запускает."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from eval_runner import ROOT, load_cases

PILOT_IDS = range(21, 33)
# SHA-256 содержимого Markdown после нормализации переводов строк и упаковки.
# Для сравнения с v2.0 наборы C–E должны оставаться прежними.
SOURCE_DIGESTS = {
    "humanize-russian-business-text": "cc8c375e1c434477dabe583ea926f50fc2e0dbe30ac34551e0f1a784e7234990",
    "redaktura": "f32ed6b3bf10ba00bf1eca0f57d6ed3820bf4302c56e1f132f6c11ab45b10d40",
    "humanizer-ru": "bf02fa6ee66b224ae4353c3d9fd875fe65c304938c98e73a27cc5e9a58a142dd",
}
BRIEF = (
    "Отредактируй русский деловой текст для указанного адресата. Сохрани позицию автора, "
    "факты, сроки, условия и степень уверенности. Убери канцелярит и лишние повторы. "
    "Хорошие фразы оставь. Верни только готовый текст."
)


def instructions(folder: Path, name: str) -> str:
    files = [folder / "SKILL.md"]
    if name == "humanizer-ru":
        files.append(folder / "edit-log.md")
    files.extend(sorted((folder / "references").glob("*.md")))
    parts = []
    for path in files:
        body = path.read_text(encoding="utf-8").strip()
        parts.append(
            f'<file path="{path.relative_to(folder).as_posix()}">\n{body}\n</file>'
        )
    bundle = "\n\n".join(parts)
    if hashlib.sha256(bundle.encode("utf-8")).hexdigest() != SOURCE_DIGESTS[name]:
        raise ValueError(
            f"Проверьте версию и полный состав Markdown для {name} в {folder}"
        )
    return (
        f"Используй ${name}. Ниже даны инструкция и справочники. "
        "Работай только с переданным текстом без внешних инструментов.\n\n"
        f"{bundle}\n\nЗадание пользователя\n\n"
    )


def prepare(baseline: Path, redaktura: Path, humanizer: Path, output: Path) -> None:
    cases = [case for case in load_cases() if case.case_id in PILOT_IDS]
    if [case.case_id for case in cases] != list(PILOT_IDS) or any(
        not case.input_text or not case.expected_behavior for case in cases
    ):
        raise ValueError(
            "Нужны все задания 21–32 с входами и критериями по одному разу"
        )
    prefixes = {
        "A": "",
        "B": BRIEF + "\n\n",
        "C": instructions(baseline, "humanize-russian-business-text"),
        "D": instructions(redaktura, "redaktura"),
        "E": instructions(humanizer, "humanizer-ru"),
    }
    output.mkdir(parents=True, exist_ok=False)
    for arm, prefix in prefixes.items():
        folder = output / arm
        folder.mkdir()
        for case in cases:
            (folder / f"{case.case_id}.txt").write_bytes(
                (prefix + case.input_text + "\n").encode("utf-8")
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=ROOT / "adapters/skill")
    parser.add_argument("--redaktura", type=Path, required=True)
    parser.add_argument("--humanizer", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.baseline, args.redaktura, args.humanizer, args.output)
