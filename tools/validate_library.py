"""Check the published CodeArts-compatible skill catalog and bundled local links."""
import json
import re
from pathlib import Path
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
NAME_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")


def frontmatter(path):
    content = path.read_text(encoding="utf-8-sig")
    lines = content.splitlines()
    if not lines or lines[0] != "---":
        raise ValueError(f"{path}: missing YAML frontmatter")
    try:
        end = lines.index("---", 1)
    except ValueError:
        raise ValueError(f"{path}: unclosed YAML frontmatter") from None
    fields = {}
    for line in lines[1:end]:
        if not line or line.startswith(" "):
            continue
        key, separator, value = line.partition(":")
        if not separator or key in fields:
            raise ValueError(f"{path}: bad or repeated metadata field")
        fields[key] = value.strip()
    if not fields.get("name") or not fields.get("description") or not any(lines[end + 1:]):
        raise ValueError(f"{path}: incomplete skill")
    return fields, "\n".join(lines[end + 1:])


def validate(root=ROOT):
    catalog = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
    expected = [skill["id"] for group in catalog["groups"] for skill in group["skills"]]
    if len(expected) != len(set(expected)) or not expected:
        raise ValueError("duplicate or empty skill catalog")
    paths = {path.parent.name: path for path in (root / "skills").glob("*/SKILL.md")}
    if set(expected) != set(paths):
        raise ValueError("catalog and skills directory differ")
    for name, path in paths.items():
        fields, body = frontmatter(path)
        if (len(name) > 64 or not NAME_PATTERN.fullmatch(name) or fields["name"] != name
                or len(fields["description"]) > 1024):
            raise ValueError(f"{name}: invalid CodeArts skill metadata")
        for link in re.findall(r"\]\(([^)\s]+)\)", body):
            if "://" in link or link.startswith("#") or link.startswith("mailto:"):
                continue
            relative = unquote(link.split("#", 1)[0])
            target = (path.parent / relative).resolve()
            if not target.is_relative_to(path.parent.resolve()) or not target.exists():
                raise ValueError(f"{name}: unresolved local link {link}")
    core = root / "skills" / "xhs-crossborder-commerce" / "scripts"
    for name in ("reference-video-structure", "multimodal-video-review"):
        for filename in ("common.py", "media.py"):
            if (root / "skills" / name / "scripts" / filename).read_bytes() != (core / filename).read_bytes():
                raise ValueError(f"{name}: reused media engine differs from the core")
    agent_fields, _ = frontmatter(root / "agents" / "crossborder-video-dev.md")
    if agent_fields["name"] != "crossborder-video-dev" or agent_fields.get("mode") != "primary":
        raise ValueError("invalid reference agent metadata")
    return {"skills": len(paths), "groups": len(catalog["groups"]),
            "reference_agents": 1, "media_engine_consistency": True, "valid": True}


if __name__ == "__main__":
    print(json.dumps(validate(), ensure_ascii=False, indent=2))

