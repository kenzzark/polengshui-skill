#!/usr/bin/env python3
"""Validate package references and reproducible smoke-result structure (not model quality)."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

def validate(root):
    errors = []
    required = ["SKILL.md", "README.md", "VERSION", "LICENSE", "agents/openai.yaml",
                "evals/测试用例.json", "evals/rubric.json"]
    for name in required:
        if not (root / name).is_file():
            errors.append(f"missing: {name}")
    if errors:
        return errors
    skill = (root / "SKILL.md").read_text()
    header = re.match(r"\A---\n(.*?)\n---\n", skill, re.S)
    if not header:
        errors.append("SKILL.md must start with YAML frontmatter")
    else:
        text = header.group(1)
        if not re.search(r"^name: polengshui-skill$", text, re.M):
            errors.append("skill name differs from install name")
        description = re.search(r'^description: "(.*)"$', text, re.M)
        if not description or not 1 <= len(description.group(1)) <= 1024:
            errors.append("missing/invalid description")
        version = (root / "VERSION").read_text().strip()
        if f'version: "{version}"' not in text:
            errors.append("VERSION and skill metadata differ")
    interface = (root / "agents/openai.yaml").read_text()
    if "$polengshui-skill" not in interface:
        errors.append("default prompt lacks explicit invocation")
    # Validate local Markdown links; external URLs and fragment-only links are not fetched.
    for path in root.rglob("*.md"):
        if ".git" in path.parts:
            continue
        for match in re.finditer(r"\]\(([^)]+)\)", path.read_text()):
            target = match.group(1).strip().strip("<>")
            if re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", target) or target.startswith("#"):
                continue
            target = unquote(target.split("#", 1)[0])
            if target and not (path.parent / target).is_file() and not (path.parent / target).is_dir():
                errors.append(f"broken link: {path.relative_to(root)} -> {target}")
    try:
        cases = json.loads((root / "evals/测试用例.json").read_text())
        rubric = json.loads((root / "evals/rubric.json").read_text())
        ids = [c["id"] for c in cases]
        if len(set(ids)) != len(ids) or not ids:
            errors.append("case IDs must be nonempty and unique")
        if set(ids) != {c["id"] for c in rubric["cases"]}:
            errors.append("rubric/case IDs differ")
        for case in cases:
            if not case["prompt"].strip() or not case["artifacts"]:
                errors.append(f"empty task: {case['id']}")
            for name in case["artifacts"]:
                fixture = (root / "evals/fixtures" / name).resolve()
                if not fixture.is_relative_to((root / "evals/fixtures").resolve()) or not fixture.is_file():
                    errors.append(f"invalid fixture: {name}")
        result_dir = root / "evals/results/v0.2.0"
        if result_dir.is_dir():
            for condition in ["plain", "short", "previous", "candidate"]:
                path = result_dir / f"{condition}.json"
                if not path.is_file():
                    errors.append(f"missing result: {condition}")
                    continue
                rows = json.loads(path.read_text())
                if len(rows) != len(ids) or {r["id"] for r in rows} != set(ids):
                    errors.append(f"wrong result IDs: {condition}")
                if any(not isinstance(r["response"], str) or not r["response"].strip() for r in rows):
                    errors.append(f"empty response: {condition}")
            manifest = result_dir / "manifest.json"
            if not manifest.is_file():
                errors.append("missing result manifest")
            else:
                data = json.loads(manifest.read_text())
                for name, digest in data["sha256"].items():
                    path = (root / name).resolve()
                    if not path.is_relative_to(root.resolve()) or not path.is_file():
                        errors.append(f"invalid manifest path: {name}")
                    elif hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                        errors.append(f"changed evaluated file: {name}")
    except (ValueError, KeyError, TypeError) as exc:
        errors.append(f"invalid evaluation data: {exc}")
    return errors

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    errors = validate(args.root)
    if errors:
        for error in errors:
            print("FAIL:", error)
        return 1
    print("PASS: structure, local links, cases and available result hashes")
    print("This does not grade model behavior or prove effectiveness.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
