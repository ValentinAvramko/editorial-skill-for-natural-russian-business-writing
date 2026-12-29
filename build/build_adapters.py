#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import sys
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parent.parent
CORE_DIR = ROOT / "core"
ADAPTERS_DIR = ROOT / "adapters"
PROMPT_DIR = ADAPTERS_DIR / "prompt"
SKILL_NAME = "humanize-russian-business-text"

PROMPT_SPEC_PATH = CORE_DIR / "prompt-spec.md"
PATTERNS_PATH = CORE_DIR / "patterns.md"
EXAMPLES_PATH = CORE_DIR / "examples.md"

SKILL_PATH = ADAPTERS_DIR / "skill" / "SKILL.md"
PROMPT_PORTABLE_PATH = PROMPT_DIR / "humanize-russian-business-text.prompt.md"
PROMPT_INSTRUCTIONS_PATH = PROMPT_DIR / "humanize-russian-business-text.instructions.md"
PROMPT_PATTERNS_PATH = PROMPT_DIR / "humanize-russian-business-text.patterns.md"
PROMPT_EXAMPLES_PATH = PROMPT_DIR / "humanize-russian-business-text.examples.md"

SYNC_TARGETS = {
    ADAPTERS_DIR / "skill" / "references" / "patterns.md": PATTERNS_PATH,
    ADAPTERS_DIR / "skill" / "references" / "examples.md": EXAMPLES_PATH,
    PROMPT_PATTERNS_PATH: PATTERNS_PATH,
    PROMPT_EXAMPLES_PATH: EXAMPLES_PATH,
}

SECTION_ORDER = [
    "Назначение",
    "Когда использовать",
    "Целевой стиль",
    "Рабочий процесс",
    "Базовые правила",
    "Жанровые ориентиры",
    "Жесткие ограничения",
    "Финальная проверка",
    "Правило выдачи",
]

SKILL_FRONTMATTER = f"""---
name: {SKILL_NAME}
description: Пиши по фактам, разбирай и редактируй русские деловые письма, сообщения, отчёты, отклики и требования. Применяй для точечной правки, перестройки текста и замены жаргона с учётом адресата. Сам по себе перевод, анализ логики или написание кода не требует редактуры.
---
"""

SKILL_INTRO = """# Humanize Russian Business Text
"""

PROMPT_TITLE = "# Редакторская спецификация"

SKILL_REFERENCES_SECTION = """## Примеры и подсказки

Перед правкой или написанием сверься с десятью парами в `references/examples.md`, если они ещё не даны в контексте. При сомнениях в выборе слов смотри `references/patterns.md`. Не переноси факты из примеров. Если файлы недоступны, используй правила выше.
"""

PROMPT_REFERENCES_SECTION = """## Примеры и подсказки

Если приложен `humanize-russian-business-text.examples.md`, перед правкой или написанием сверься с десятью парами. При сомнениях в выборе слов используй приложенный `humanize-russian-business-text.patterns.md`. Не переноси факты из примеров. Без файлов работай по этому промпту.
"""

PROMPT_INSTRUCTIONS_TEXT = """# Humanize Russian Business Text

## Обязательный prompt-файл

Используй только материалы, которые пользователь подключил к этому чату, проекту или Gem. Если среди них нет `humanize-russian-business-text.prompt.md`, сразу попроси подключить его и остановись. Не вызывай инструменты для поиска отсутствующего файла, не ищи его во внешних источниках и не заменяй справочниками.

Если файл подключён, сначала прочитай `humanize-russian-business-text.prompt.md`. Следуй его правилам при написании по фактам, разборе и правке. Соблюдай проверку смысла и формат ответа.

## Reference-файлы

Файлы `humanize-russian-business-text.patterns.md` и `humanize-russian-business-text.examples.md` необязательны. Используй их в случаях, указанных в основном промпте.
"""


@dataclass(frozen=True)
class RenderedFile:
    path: Path
    content: str


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def parse_prompt_spec_sections(text: str) -> dict[str, str]:
    sections: dict[str, str] = {}
    current_title: str | None = None
    current_lines: list[str] = []

    def flush() -> None:
        nonlocal current_title, current_lines
        if current_title is None:
            return
        body = "\n".join(current_lines).strip()
        sections[current_title] = body
        current_title = None
        current_lines = []

    for line in normalize_newlines(text).splitlines():
        if line.startswith("# "):
            continue
        if line.startswith("## "):
            flush()
            current_title = line[3:].strip()
            continue
        if current_title is not None:
            current_lines.append(line)

    flush()
    missing = [title for title in SECTION_ORDER if title not in sections]
    if missing:
        missing_titles = ", ".join(missing)
        raise ValueError(f"В `core/prompt-spec.md` не найдены обязательные секции: {missing_titles}")
    return sections


def render_section(title: str, body: str) -> str:
    return f"## {title}\n\n{body.strip()}\n"


def render_prompt(sections: dict[str, str]) -> str:
    blocks = [PROMPT_TITLE, ""]

    for title in SECTION_ORDER:
        blocks.append(render_section(title, sections[title]).strip())
        blocks.append("")
        if title == "Жесткие ограничения":
            blocks.append(PROMPT_REFERENCES_SECTION.strip())
            blocks.append("")

    return ensure_trailing_newline("\n".join(blocks).strip())


def render_skill(sections: dict[str, str]) -> str:
    blocks = [SKILL_FRONTMATTER.strip(), "", SKILL_INTRO.strip(), ""]

    for title in SECTION_ORDER:
        blocks.append(render_section(title, sections[title]).strip())
        blocks.append("")
        if title == "Жесткие ограничения":
            blocks.append(SKILL_REFERENCES_SECTION.strip())
            blocks.append("")

    return ensure_trailing_newline("\n".join(blocks).strip())


def render_prompt_instructions(sections: dict[str, str]) -> str:
    return ensure_trailing_newline(PROMPT_INSTRUCTIONS_TEXT.strip())


def ensure_trailing_newline(text: str) -> str:
    return text.rstrip() + "\n"


def reference_text(source: Path) -> str:
    text = normalize_newlines(read_text(source))
    marker = "\n<!-- end:adapter -->\n"
    if text.count(marker) != 1:
        raise ValueError(f"В {to_repo_relative(source)} нужна одна граница справочника")
    short, _ = text.split(marker)
    if not short.strip():
        raise ValueError(f"Пустой справочник: {to_repo_relative(source)}")
    return ensure_trailing_newline(short.strip())


def build_expected_files() -> list[RenderedFile]:
    prompt_spec = read_text(PROMPT_SPEC_PATH)
    sections = parse_prompt_spec_sections(prompt_spec)
    rendered_prompt = render_prompt(sections)
    rendered = [
        RenderedFile(SKILL_PATH, render_skill(sections)),
        RenderedFile(PROMPT_PORTABLE_PATH, rendered_prompt),
        RenderedFile(PROMPT_INSTRUCTIONS_PATH, render_prompt_instructions(sections)),
    ]

    for target, source in SYNC_TARGETS.items():
        rendered.append(RenderedFile(target, reference_text(source)))
    return rendered


def sync_files(files: list[RenderedFile]) -> int:
    changed = 0
    for rendered in files:
        current = (
            ensure_trailing_newline(normalize_newlines(rendered.path.read_text(encoding="utf-8-sig")).strip())
            if rendered.path.exists()
            else None
        )
        if current != rendered.content:
            rendered.path.parent.mkdir(parents=True, exist_ok=True)
            rendered.path.write_text(rendered.content, encoding="utf-8")
            print(f"updated {to_repo_relative(rendered.path)}")
            changed += 1
        else:
            print(f"ok {to_repo_relative(rendered.path)}")
    print(f"sync complete: {changed} file(s) updated")
    return 0


def check_files(files: list[RenderedFile]) -> int:
    drifted: list[str] = []
    for rendered in files:
        current = (
            ensure_trailing_newline(normalize_newlines(rendered.path.read_text(encoding="utf-8-sig")).strip())
            if rendered.path.exists()
            else ""
        )
        if current != rendered.content:
            drifted.append(to_repo_relative(rendered.path))

    if drifted:
        print("drift detected:")
        for path in drifted:
            print(f"- {path}")
        print("run `python build/build_adapters.py sync` to refresh the generated adapter files.")
        return 1

    print("adapter artifacts are in sync")
    return 0


def command_package(args: argparse.Namespace) -> int:
    files = build_expected_files()
    if check_files(files):
        return 1

    # Берём только файлы поставки. Содержимое рабочей папки может быть личным.
    skill_dir = SKILL_PATH.parent
    metadata = skill_dir / "agents" / "openai.yaml"
    skill = {}
    prompt = {}
    for path in [*(item.path for item in files), metadata]:
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file():
            raise ValueError(f"Нужен обычный файл поставки: {to_repo_relative(path)}")
        content = path.read_text(encoding="utf-8")
        if not content.strip():
            raise ValueError(f"Пустой файл: {to_repo_relative(path)}")
        if path.parent == PROMPT_DIR:
            prompt[path.name] = content
        else:
            skill[f"{SKILL_NAME}/{path.relative_to(skill_dir).as_posix()}"] = content

    output = args.output
    if output.exists():
        raise ValueError(f"Выберите новый каталог для архивов: {output}")
    output.mkdir(parents=True)
    for name, entries in [(SKILL_NAME, skill), (f"{SKILL_NAME}-prompt", prompt)]:
        archive = output / f"{name}.zip"
        with ZipFile(archive, "x") as package:
            for member, content in sorted(entries.items()):
                # Фиксированные дата, права и LF исключают зависимость от checkout.
                info = ZipInfo(member)
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                package.writestr(info, content.encode("utf-8"), compress_type=ZIP_DEFLATED)
        print(f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}")
    return 0


def to_repo_relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Собрать производные adapter-файлы из core и проверить drift."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    sync_parser = subparsers.add_parser(
        "sync", help="Пересобрать prompt/skill entrypoint-файлы и reference-артефакты."
    )
    sync_parser.set_defaults(func=command_sync)

    check_parser = subparsers.add_parser(
        "check", help="Проверить, что производные adapter-файлы синхронизированы."
    )
    check_parser.set_defaults(func=command_check)

    package_parser = subparsers.add_parser(
        "package", help="Проверить сборку и создать два ZIP для локальной установки."
    )
    package_parser.add_argument("--output", type=Path, required=True, help="Новый каталог")
    package_parser.set_defaults(func=command_package)
    return parser


def command_sync(_: argparse.Namespace) -> int:
    return sync_files(build_expected_files())


def command_check(_: argparse.Namespace) -> int:
    return check_files(build_expected_files())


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
