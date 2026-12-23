"""Install selected public skills into an existing CodeArts project."""
import argparse
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
AVAILABLE = {p.name: p for p in sorted((ROOT / "skills").iterdir())
             if p.is_dir() and (p / "SKILL.md").is_file()}


def checked_root(project, relative):
    destination = project / relative
    if not destination.resolve().is_relative_to(project):
        raise ValueError(f"destination outside project: {relative}")
    return destination


def install(project, selected, *, dry_run=False, agent=False):
    project = project.resolve()
    if not project.is_dir():
        raise ValueError("target project must already exist")
    skill_root = checked_root(project, ".codeartsdoer/skills")
    agent_root = checked_root(project, ".codeartsdoer/agents") if agent else None
    messages = []
    for name in sorted(set(selected)):
        if name not in AVAILABLE:
            raise ValueError(f"unknown skill: {name}")
        destination = skill_root / name
        if destination.exists() or destination.is_symlink():
            messages.append(f"KEEP {name}")
            continue
        if dry_run:
            messages.append(f"PLAN {name}")
            continue
        skill_root.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix=".import-skill-", dir=skill_root) as temp:
            candidate = Path(temp) / name
            copytree(AVAILABLE[name], candidate, ignore=lambda _path, names: {
                item for item in names if item == "__pycache__" or item.endswith(".pyc")
            })
            if destination.exists() or destination.is_symlink():
                messages.append(f"KEEP {name}")
                continue
            try:
                candidate.rename(destination)
            except FileExistsError:
                messages.append(f"KEEP {name}")
                continue
        messages.append(f"INSTALLED {name}")

    if agent:
        name = "crossborder-video-dev.md"
        target = agent_root / name
        if target.exists() or target.is_symlink():
            messages.append(f"KEEP_AGENT {name}")
        elif dry_run:
            messages.append(f"PLAN_AGENT {name}")
        else:
            agent_root.mkdir(parents=True, exist_ok=True)
            # Exclusive create protects existing agent configurations.
            try:
                with target.open("xb") as stream:
                    stream.write((ROOT / "agents" / name).read_bytes())
            except FileExistsError:
                messages.append(f"KEEP_AGENT {name}")
            else:
                messages.append(f"INSTALLED_AGENT {name}")
    return messages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--skill", action="append", choices=sorted(AVAILABLE), help="repeat for selected skills")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--agent", action="store_true", help="also install the reference agent")
    args = parser.parse_args()
    try:
        messages = install(args.project, args.skill or AVAILABLE, dry_run=args.dry_run, agent=args.agent)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print("\n".join(messages))


if __name__ == "__main__":
    main()

