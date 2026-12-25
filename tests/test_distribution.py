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
                    self.assertNotIn("\\", dest, (doc, dest))
                    local = (doc.parent / dest.split("#")[0]).resolve()
                    self.assertTrue(local.is_relative_to(base) and
                                    (local.is_file() or (local == SKILL and local.is_dir())), (doc, dest))

    def test_documented_commands_resolve(self):
        for doc in ROOT.rglob("*.md"):
            if any(s.startswith(".") for s in doc.relative_to(ROOT).parts):
                continue
            base = SKILL if doc.is_relative_to(SKILL) else ROOT
            for script in re.findall(r"\bpython ([\w./-]+\.py)\b", doc.read_text(encoding="utf-8")):
                target = (base / script).resolve()
                self.assertTrue(target.is_relative_to(base) and target.is_file(), (doc, script))

    def test_skill_identity(self):
        card = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(card.startswith("---\n"))
        header = card.split("---", 2)[1]
        self.assertIn(f"name: {SKILL.name}\n", header)
        self.assertIn("description: ", header)
        self.assertNotIn("[TODO", card)
        self.assertIn("$" + SKILL.name, (SKILL / "agents/openai.yaml").read_text(encoding="utf-8"))

    def test_portable_skill_is_general(self):
        case_only = re.compile(r"(?i)openlet|4pro|任务\s*[二四五245]|task[- ]?[245]\b|搬箱|开关件对齐|食品盒收纳")
        files = [*SKILL.rglob("*.md"), *SKILL.rglob("*.yaml"), *SKILL.rglob("*.py"),
                 ROOT / "README.md", ROOT / "README.en.md"]
        for file in files:
            if file.is_relative_to(SKILL / "scripts" / "openlet"):
                # Only this opt-in integration knows the platform name.
                continue
            # The optional product has its own name and paths. The skill metadata
            # and training guide must remain independent of the platform.
            body = file.read_text(encoding="utf-8")
            if file.parent == ROOT:
                body = re.sub(r"openlet-workbench\.zip|openlet\.py|apps/openlet/README\.md|"
                              r"OpenLET (?:评测工作台|workbench)", "adapter", body)
            elif file.name == "SKILL.md":
                self.assertNotIn("openlet", body.split("---", 2)[1].lower())
            body = re.sub(r"scripts/openlet/(?:README\.md|cli\.py)", "adapter", body)
            self.assertNotRegex(body, case_only, str(file))
        self.assertIn("scripts/openlet/README.md", (SKILL / "SKILL.md").read_text(encoding="utf-8"))
        for name in ("requirements.txt", "LICENSE"):
            self.assertEqual((SKILL / name).read_bytes(), (ROOT / name).read_bytes())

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
