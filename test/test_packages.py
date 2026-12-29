"""Проверка состава, установки и воспроизводимости обеих поставок без сети."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
NAME = "humanize-russian-business-text"
SKILL = {
    "SKILL.md",
    "agents/openai.yaml",
    "references/examples.md",
    "references/patterns.md",
}
PROMPT = {
    f"{NAME}.{part}.md" for part in ("prompt", "instructions", "patterns", "examples")
}


class PackagingTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for folder in ("core", "adapters"):
            shutil.copytree(ROOT / folder, self.root / folder)
        (self.root / "build").mkdir()
        shutil.copyfile(
            ROOT / "build/build_adapters.py", self.root / "build/build_adapters.py"
        )

    def build(self, folder: str, *, succeeds: bool = True) -> Path:
        command = [
            sys.executable,
            "build/build_adapters.py",
            "package",
            "--output",
            folder,
        ]
        result = subprocess.run(command, cwd=self.root, capture_output=True)
        self.assertEqual(
            result.returncode == 0, succeeds, result.stdout + result.stderr
        )
        return self.root / folder

    def test_exact_files_installation_and_repeatability(self) -> None:
        adapters = self.root / "adapters"
        for target in ("skill", "prompt"):
            (adapters / target / "personal-notes.md").write_text(
                "private", encoding="utf-8"
            )
        package = self.build("one")
        repeated = self.build("two")
        self.assertEqual(
            {p.name for p in package.iterdir()}, {f"{NAME}.zip", f"{NAME}-prompt.zip"}
        )
        for archive, folder, prefix, names in (
            (f"{NAME}.zip", "skill", f"{NAME}/", SKILL),
            (f"{NAME}-prompt.zip", "prompt", "", PROMPT),
        ):
            original = (package / archive).read_bytes()
            self.assertEqual(original, (repeated / archive).read_bytes())
            with ZipFile(package / archive) as zip_file:
                self.assertCountEqual(zip_file.namelist(), [prefix + n for n in names])
                self.assertIsNone(zip_file.testzip())
                installation = self.root / "installed" / folder
                zip_file.extractall(installation)
                for name in names:
                    source = (adapters / folder / name).read_text(encoding="utf-8")
                    self.assertEqual(
                        (installation / prefix / name).read_bytes(),
                        source.encode("utf-8"),
                    )
        self.build("one", succeeds=False)
        for archive in package.iterdir():
            self.assertEqual(
                archive.read_bytes(), (repeated / archive.name).read_bytes()
            )

    def test_reference_boundary_and_shared_content(self) -> None:
        for name in ("examples", "patterns"):
            path = self.root / "core" / f"{name}.md"
            body = path.read_text(encoding="utf-8")
            marker = "\n<!-- end:adapter -->\n"
            published, extra = body.split(marker)
            self.assertTrue(extra.strip())
            for adapter in (
                f"skill/references/{name}.md",
                f"prompt/{NAME}.{name}.md",
            ):
                target = self.root / "adapters" / adapter
                self.assertEqual(
                    target.read_text(encoding="utf-8"), published.strip() + "\n"
                )
            if name == "examples":
                self.assertEqual(published.count("**Было.**"), 10)
                self.assertEqual(published.count("**Стало.**"), 10)
            # Добавление материалов за границей не должно менять состав поставки.
            path.write_text(body + "\nДополнительный материал.\n", encoding="utf-8")
            self.build(f"{name}-extra")
            for bad in (body.replace(marker, "\n"), body + marker, marker + extra):
                path.write_text(bad, encoding="utf-8")
                self.assertFalse(self.build(f"{name}-broken", succeeds=False).exists())
            path.write_text(body, encoding="utf-8")

    def test_reject_stale_file_or_missing_metadata_before_writing(self) -> None:
        skill = self.root / "adapters/skill"
        original = (skill / "SKILL.md").read_bytes()
        (skill / "SKILL.md").write_bytes(original + b"stale")
        self.assertFalse(self.build("stale", succeeds=False).exists())
        (skill / "SKILL.md").write_bytes(original)
        (skill / "agents/openai.yaml").unlink()
        self.assertFalse(self.build("incomplete", succeeds=False).exists())


if __name__ == "__main__":
    unittest.main()
