"""Install the portable skill or package it for upload. Python 3.10+, no dependencies."""

from __future__ import annotations

import argparse
from pathlib import Path
import tempfile
import zipfile

NAME = "embodied-policy-training"
SOURCE = Path(__file__).resolve().parent / "skills" / NAME
AGENTS = ("codex", "claude", "gemini", "antigravity")
# Read only distribution files. Never copy data, logs, caches or trained weights.
FILES = (
    "SKILL.md", "LICENSE", "requirements.txt", "agents/openai.yaml",
    "references/variables.md", "references/data.md", "references/methods.md",
    "references/training-loop.md", "references/diagnosis.md", "references/new-task.md",
    "scripts/probes.py", "scripts/active_view.py",
    "scripts/align.py", "scripts/compare.py", "scripts/demo.py", "scripts/episodes.py",
    "scripts/intercept.py", "scripts/memory.py", "scripts/policy.py",
    "scripts/timing.py", "scripts/toy.py", "scripts/train.py",
    "scripts/openlet/README.md", "scripts/openlet/cli.py", "scripts/openlet/portal.py",
    "scripts/openlet/delivery.py", "scripts/openlet/tracking.py",
    "scripts/openlet/events.py", "scripts/openlet/metrics.py", "scripts/openlet/summary.py",
    "scripts/openlet/breakdown.py",
)


def payload(source: Path = SOURCE) -> dict[str, bytes]:
    root = source.resolve(strict=True)
    files = {}
    for rel in FILES:
        path = root / rel
        if path.is_symlink() or not path.resolve(strict=True).is_relative_to(root):
            raise ValueError(f"unexpected link in distribution: {rel}")
        files[rel] = path.read_bytes()
    return files


def destinations(root: Path, agent: str, user: bool = False) -> list[Path]:
    """Shared discovery roots are deduplicated for multi-agent projects."""
    root = root.expanduser().resolve(strict=True)
    if not root.is_dir():
        raise NotADirectoryError(root)
    paths = {
        "codex": ".agents/skills",
        "claude": ".claude/skills",
        "gemini": ".agents/skills",
        "antigravity": ".gemini/config/skills" if user else ".agents/skills",
    }
    agents = AGENTS if agent == "all" else (agent,)
    targets = []
    for entry in agents:
        target = root / paths[entry] / NAME
        if not target.resolve().is_relative_to(root):
            raise ValueError(f"destination leaves the selected root: {target}")
        if target not in targets:
            targets.append(target)
    return targets


def already_installed(dest: Path, contents: dict[str, bytes]) -> bool:
    if dest.is_symlink():
        raise FileExistsError(f"refusing to replace a linked skill: {dest}")
    if not dest.exists():
        return False
    for rel, content in contents.items():
        target = dest / rel
        if (not target.is_file() or target.is_symlink()
                or not target.resolve().is_relative_to(dest.resolve())
                or target.read_bytes() != content):
            raise FileExistsError(f"different files at {dest}. Back up the folder outside the "
                                  "skills directory and move it aside before installing.")
    return True


def install(targets: list[Path], contents: dict[str, bytes], dry_run: bool) -> None:
    # Check *all* existing copies before changing anything in a multi-client install.
    plans = [(d, already_installed(d, contents)) for d in targets]
    for dest, same in plans:
        if same:
            print("Already installed:", dest)
        elif dry_run:
            print("Would install:", dest)
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".install-") as tmp:
                staged = Path(tmp) / NAME
                for rel, data in contents.items():
                    path = staged / rel
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
                if dest.exists() or dest.is_symlink():
                    raise FileExistsError(dest)
                staged.rename(dest)
            print("Installed:", dest)


def workbench_payload() -> dict[str, bytes]:
    """The standalone app only needs its static assets and the competition modules."""
    root = Path(__file__).resolve().parent
    paths = {"openlet.py": "openlet.py", "LICENSE": "LICENSE",
             "README.md": "apps/openlet/README.md", "start.cmd": "apps/openlet/start.cmd"}
    for name in ("workbench.py", "index.html", "workbench.js", "theme.css"):
        paths[f"apps/openlet/{name}"] = f"apps/openlet/{name}"
    for rel in FILES:
        if rel.startswith("scripts/openlet/") and rel.endswith(".py"):
            paths["lib/" + Path(rel).name] = f"skills/{NAME}/{rel}"
    result = {}
    for target, source in paths.items():
        path = root / source
        if path.is_symlink() or not path.resolve(strict=True).is_relative_to(root):
            raise ValueError("Invalid workbench source")
        result[target] = path.read_bytes()
    return result


def package(output: Path, contents: dict[str, bytes], dry_run: bool, prefix=NAME) -> None:
    if output.suffix.lower() != ".zip":
        raise ValueError("choose a .zip filename")
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"choose a fresh output file: {output}")
    if dry_run:
        print("Would package:", output)
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x") as z:
        for rel, data in contents.items():
            info = zipfile.ZipInfo(f"{prefix}/{rel}", date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    print("Packaged:", output)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--workbench-zip", type=Path, help="new offline workbench ZIP")
    mode.add_argument("--project", type=Path, help="existing project root")
    mode.add_argument("--user", action="store_true", help="install for the current OS user")
    mode.add_argument("--skills-dir", type=Path, help="parent directory for a different Agent Skills client")
    mode.add_argument("--zip", type=Path, help="create a single-skill ZIP for upload")
    cli.add_argument("--agent", choices=(*AGENTS, "all"), help="required for --project and --user")
    cli.add_argument("--dry-run", action="store_true", help="check paths without writing anything")
    args = cli.parse_args(argv)
    if bool(args.agent) != bool(args.project or args.user):
        cli.error("use --agent with --project or --user only")
    try:
        if args.workbench_zip:
            package(args.workbench_zip.expanduser(), workbench_payload(), args.dry_run,
                    prefix="openlet-workbench")
            return
        contents = payload()
        if args.zip:
            package(args.zip.expanduser(), contents, args.dry_run)
            return
        if args.skills_dir:
            targets = [args.skills_dir.expanduser().resolve() / NAME]
        else:
            targets = destinations(Path.home() if args.user else args.project, args.agent, args.user)
        install(targets, contents, args.dry_run)
    except (OSError, ValueError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
