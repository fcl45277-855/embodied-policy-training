"""Check that the skill still works when copied out of the repository."""

from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "embodied-policy-training"


class DistributionTests(unittest.TestCase):
    def test_distribution_links(self):
        for base in [ROOT, SKILL]:
            for doc in base.rglob("*.md"):
                if any(p.startswith(".") for p in doc.relative_to(base).parts):
                    continue
                for dest in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
                    if dest.startswith(("https://", "#")):
                        continue
                    local = (doc.parent / dest.split("#")[0]).resolve()
                    self.assertTrue(local.is_relative_to(base) and
                                    (local.is_file() or (local == SKILL and local.is_dir())), (doc, dest))

    def test_skill_identity(self):
        card = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(card.startswith("---\n"))
        header = card.split("---", 2)[1]
        self.assertIn(f"name: {SKILL.name}\n", header)
        self.assertIn("description: ", header)
        self.assertNotIn("[TODO", card)
        self.assertIn("$" + SKILL.name, (SKILL / "agents/openai.yaml").read_text(encoding="utf-8"))

    def test_installed_demo(self):
        with tempfile.TemporaryDirectory() as tmp:
            installed = Path(tmp) / "new project" / ".agents" / "skills" / SKILL.name
            shutil.copytree(SKILL, installed, ignore=shutil.ignore_patterns("__pycache__"))
            subprocess.run([sys.executable, "-B", str(installed / "scripts" / "demo.py"),
                            "--out", "run", "--recipe", "intercept", "--count", "3"],
                           check=True, cwd=tmp, timeout=120, stdout=subprocess.DEVNULL)
            self.assertTrue((Path(tmp) / "run" / "synthetic-only.json").is_file())


if __name__ == "__main__":
    unittest.main()
