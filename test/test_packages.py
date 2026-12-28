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
