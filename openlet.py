"""Run the local workbench or the same competition CLI used by the skill."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
SKILL_TOOLS = ROOT / "skills" / "embodied-policy-training" / "scripts" / "openlet"
sys.path.insert(0, str(SKILL_TOOLS if SKILL_TOOLS.is_dir() else ROOT / "lib"))


def main():
    if len(sys.argv) == 1 or sys.argv[1] == "web":
        sys.path.insert(0, str(ROOT / "apps" / "openlet"))
        from workbench import main as web
        return web(sys.argv[2:])
    if sys.argv[1] in ("-h", "--help"):
        print("Local workbench: python openlet.py web --help\nCommand line: python openlet.py COMMAND [OPTIONS]\n")
    from cli import main as command
    return command()


if __name__ == "__main__":
    sys.exit(main())
