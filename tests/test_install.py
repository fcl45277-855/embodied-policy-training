"""The same files travel to every client. These tests never touch real user settings."""

from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import install


class InstallerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "test project 训练"
        self.root.mkdir()
        self.shared = self.root / ".agents" / "skills" / install.NAME
        self.claude = self.root / ".claude" / "skills" / install.NAME
        self.antigravity = self.root / ".gemini" / "config" / "skills" / install.NAME

    def invoke(self, *args):
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()):
            install.main([str(arg) for arg in args])
        return out.getvalue()

    def verify_tree(self, target):
        content = install.payload()
        actual = {f.relative_to(target).as_posix(): f.read_bytes()
                  for f in target.rglob("*") if f.is_file()}
        self.assertEqual(set(actual), set(content))
        for name, data in actual.items():
            self.assertEqual(data, content[name], name)

    def test_project_paths_and_dry_run(self):
        for agent, path in (("codex", self.shared), ("gemini", self.shared),
                            ("antigravity", self.shared), ("claude", self.claude)):
            with self.subTest(agent=agent):
                self.assertEqual(install.destinations(self.root, agent), [path])
                text = self.invoke("--agent", agent, "--project", self.root, "--dry-run")
                self.assertIn(str(path), text)
                self.assertFalse(path.exists())
        self.assertFalse(list(self.root.iterdir()))
        self.invoke("--agent", "all", "--project", self.root)
        self.verify_tree(self.shared)
        self.verify_tree(self.claude)
        self.assertEqual(self.invoke("--agent", "all", "--project", self.root).count("Already installed"), 2)

    def test_home_and_custom_directories(self):
        with patch.object(Path, "home", return_value=self.root):
            self.invoke("--user", "--agent", "all")
        for dest in (self.shared, self.claude, self.antigravity):
            self.verify_tree(dest)
        self.invoke("--skills-dir", self.root / "other-client")
        self.verify_tree(self.root / "other-client" / install.NAME)

    def test_conflict_does_not_change_either_client(self):
        self.claude.mkdir(parents=True)
        local = self.claude / "SKILL.md"
        local.write_bytes(b"local edits")
        with self.assertRaises(SystemExit):
            self.invoke("--project", self.root, "--agent", "all")
        self.assertEqual(local.read_bytes(), b"local edits")
        self.assertFalse(self.shared.exists())

    def test_only_known_files_can_be_distributed(self):
        # Outputs, secrets and datasets created next to the scripts never enter the ZIP.
        source = self.root / "edited-copy"
        for name, payload in install.payload().items():
            path = source / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(payload)
        for extra in ("checkpoint.pt", ".env", "training.log", "scripts/private.py"):
            (source / extra).write_bytes(b"local file")
        self.assertEqual(install.payload(source), install.payload())
        self.assertEqual(set(install.FILES), {f.relative_to(install.SOURCE).as_posix()
                         for f in install.SOURCE.rglob("*") if f.is_file() and
                         f.relative_to(install.SOURCE).parts[0] in ("agents", "references", "scripts")
                         and f.suffix in (".py", ".md", ".yaml")} | {"SKILL.md", "LICENSE", "requirements.txt"})

    def test_download_ready_zip_matches_source(self):
        local = self.root / "one.zip"
        self.invoke("--zip", local)
        with self.assertRaises(SystemExit):
            self.invoke("--zip", local)
        expected = install.payload()
        for archive in (ROOT / "downloads" / f"{install.NAME}.zip", local):
            with zipfile.ZipFile(archive) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(len(z.namelist()), len(expected))
                self.assertEqual(set(z.namelist()), {f"{install.NAME}/{name}" for name in expected})
                for name, content in expected.items():
                    self.assertEqual(z.read(f"{install.NAME}/{name}"), content, name)

    def test_plain_text_works_without_a_repository(self):
        for name in ("INSTRUCTIONS.md", "INSTRUCTIONS.en.md"):
            text = (ROOT / "portable" / name).read_text(encoding="utf-8")
            self.assertRegex(text, r"训练变量|training variables")
            self.assertRegex(text, r"无法|不能|没有运行|cannot")
            self.assertNotIn("](", text)
            self.assertNotIn("$embodied", text)

    def test_require_variables_in_the_skill(self):
        skill = (install.SOURCE / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("训练变量", skill.split("---", 2)[1])
        self.assertIn("references/variables.md", skill)
        self.assertIn("训练变量", (install.SOURCE / "agents/openai.yaml").read_text(encoding="utf-8"))
        self.assertIn("训练变量", (ROOT / "README.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
