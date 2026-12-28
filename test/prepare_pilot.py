"""Подготовить входы пилота A–E или кандидата F без запуска моделей."""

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


def instructions(folder: Path, name: str, *, candidate: bool = False) -> str:
    files = [folder / "SKILL.md"]
    if name == "humanizer-ru":
        files.append(folder / "edit-log.md")
    references = sorted((folder / "references").glob("*.md"))
    if candidate and (
        name != "humanize-russian-business-text"
        or [path.name for path in references] != ["examples.md", "patterns.md"]
    ):
        raise ValueError("Для F нужны оба справочника редактора и только они")
    files.extend(references)
    parts = []
    for path in files:
        body = path.read_text(encoding="utf-8").strip()
        if not body:
            raise ValueError(f"Пустой файл: {path}")
        parts.append(
            f'<file path="{path.relative_to(folder).as_posix()}">\n{body}\n</file>'
        )
    bundle = "\n\n".join(parts)
    if (
        not candidate
        and hashlib.sha256(bundle.encode()).hexdigest() != SOURCE_DIGESTS[name]
    ):
        raise ValueError(
            f"Проверьте версию и полный состав Markdown для {name} в {folder}"
        )
    return (
        f"Используй ${name}. Ниже даны инструкция и справочники. "
        "Работай только с переданным текстом без внешних инструментов.\n\n"
        f"{bundle}\n\nЗадание пользователя\n\n"
    )


def write_inputs(prefixes: dict[str, str], output: Path) -> None:
    cases = [case for case in load_cases() if case.case_id in PILOT_IDS]
    if [case.case_id for case in cases] != list(PILOT_IDS) or any(
        not case.input_text or not case.expected_behavior for case in cases
    ):
        raise ValueError(
            "Нужны все задания 21–32 с входами и критериями по одному разу"
        )
    output.mkdir(parents=True, exist_ok=False)
    for arm, prefix in prefixes.items():
        folder = output / arm
        folder.mkdir()
        for case in cases:
            (folder / f"{case.case_id}.txt").write_bytes(
                (prefix + case.input_text + "\n").encode("utf-8")
            )


def prepare(baseline: Path, redaktura: Path, humanizer: Path, output: Path) -> None:
    prefixes = {
        "A": "",
        "B": BRIEF + "\n\n",
        "C": instructions(baseline, "humanize-russian-business-text"),
        "D": instructions(redaktura, "redaktura"),
        "E": instructions(humanizer, "humanizer-ru"),
    }
    write_inputs(prefixes, output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--candidate", action="store_true", help="Только F из adapters/skill"
    )
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--redaktura", type=Path)
    parser.add_argument("--humanizer", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    skill = ROOT / "adapters/skill"
    if args.candidate:
        if args.baseline or args.redaktura or args.humanizer:
            parser.error("--candidate нельзя сочетать с параметрами вариантов A–E")
        prefix = instructions(skill, "humanize-russian-business-text", candidate=True)
        write_inputs({"F": prefix}, args.output)
    else:
        if not args.redaktura or not args.humanizer:
            parser.error("Для A–E нужны --redaktura и --humanizer")
        prepare(args.baseline or skill, args.redaktura, args.humanizer, args.output)
