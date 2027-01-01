#!/usr/bin/env python3
# Author: Rajib Dash
"""Check documents and repository rules. Uses only the standard library.

Run from the repository root: python tools/ci/check_repo.py
After an approved change of a frozen page: python tools/ci/check_repo.py --freeze
"""
import ast
import hashlib
import re
import subprocess
import sys
from pathlib import Path

MAX_BYTES = 5_000_000  # for one file
# Generated data and trained models do not belong into Git.
DATA_TYPES = {".pkl", ".pickle", ".pt", ".pth", ".ckpt", ".safetensors", ".onnx",
              ".parquet", ".npy", ".npz", ".h5", ".mat"}
# Paths of a personal computer
LOCAL_PATH = re.compile(r"/Users/\w|/home/\w|[A-Z]:\\Users\\|/private/tmp")
# While AGENTS.md contains this text, the folders below may hold only descriptions.
DESIGN_PHASE = "Current phase: design review"
DESCRIPTION_ONLY = ("src/", "configs/", "experiments/", "tests/")
# AGENTS.md: these parts must not have access to the truth.
NO_TRUTH = {"trust", "predictors", "policies"}
TRUTH = {"scenarios", "evaluation"}

# docs/design-baseline.md: pages that change only with a decision of the owner.
BASELINE = "docs/baseline.sha256"
FROZEN = {"src/README.md"} | {f"docs/{n}.md" for n in (
    "architecture", "software-architecture", "ml-requirements", "evaluation",
    "system-budgets", "signalling", "beam-selection")}


def slug(heading):
    """Anchor that GitHub gives to a heading."""
    text = re.sub(r"<[^>]+>", "", heading)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text).lower()
    return re.sub(r"[^\w\- ]", "", text).strip().replace(" ", "-")


def without_code_blocks(text):
    """Code can contain text that looks like a link or a heading."""
    return re.sub(r"^```.*?^```", "", text, flags=re.S | re.M)


def tracked_files(root):
    """Files in Git, and new files that are not ignored."""
    out = subprocess.run(["git", "ls-files", "-coz", "--exclude-standard"], cwd=root,
                         check=True, capture_output=True, text=True).stdout
    return sorted(f for f in set(out.split("\0")) if f and (root / f).is_file())


def check_markdown(root, files):
    """Check headings, code blocks, links, and tables of all documents."""
    pages = {f: (root / f).read_text("utf-8") for f in files if f.endswith(".md")}
    anchors = {f: [slug(h) for h in re.findall(r"^#+ (.*)$", without_code_blocks(t), re.M)]
               for f, t in pages.items()}
    problems = []
    for f, text in pages.items():
        for a in {a for a in anchors[f] if anchors[f].count(a) > 1}:
            problems.append(f"{f}: heading '{a}' occurs more than once")
        if len(re.findall(r"^```", text, re.M)) % 2:
            problems.append(f"{f}: code block is not closed")
        for link in re.findall(r"\]\(([^)\s]+)\)", without_code_blocks(text)):
            if re.match(r"[a-z]+:", link):
                continue
            path, _, anchor = link.partition("#")
            target = (root / f).parent.joinpath(path).resolve() if path else root.resolve() / f
            if not target.is_relative_to(root.resolve()) or not target.exists():
                problems.append(f"{f}: link target not found: {link}")
                continue
            name = target.relative_to(root.resolve()).as_posix()
            if anchor and name in anchors and anchor not in anchors[name]:
                problems.append(f"{f}: heading not found: {link}")
        for table in re.findall(r"(?:^\|.*\n)+", text, re.M):
            if len({row.count("|") for row in table.strip().split("\n")}) > 1:
                problems.append(f"{f}: table rows differ in length: {table[:50].strip()}")
    return problems


def check_files(root, files):
    """Check the type, size, and content of all files."""
    problems = []
    agents = root / "AGENTS.md"
    design = agents.exists() and DESIGN_PHASE in agents.read_text("utf-8")
    for f in files:
        path = root / f
        if path.suffix.lower() in DATA_TYPES:
            problems.append(f"{f}: data and weights are not stored in Git")
        if path.stat().st_size > MAX_BYTES:
            problems.append(f"{f}: larger than {MAX_BYTES // 1_000_000} MB")
        if design and f.startswith(DESCRIPTION_ONLY) and path.suffix != ".md":
            problems.append(f"{f}: only descriptions are allowed during the design review")
        if path.suffix in {".md", ".svg", ".yml", ".yaml", ".toml"}:
            if LOCAL_PATH.search(path.read_text("utf-8")):
                problems.append(f"{f}: contains a path of a personal computer")
    return problems


def check_imports(root, files):
    """Parts without access to the truth must not import parts that hold it."""
    problems = []
    for f in files:
        parts = Path(f).parts
        if not f.endswith(".py") or parts[:2] != ("src", "secure_isac") or len(parts) < 4:
            continue
        if parts[2] not in NO_TRUTH:
            continue
        package = list(parts[1:-1])
        for node in ast.walk(ast.parse((root / f).read_text("utf-8"), f)):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                # Each dot of a relative import leads one folder up.
                base = package[:len(package) - node.level + 1] if node.level else []
                module = ".".join(base + ([node.module] if node.module else []))
                names = [f"{module}.{a.name}" for a in node.names]
            for name in names:
                part = name.split(".")
                if part[0] == "secure_isac" and len(part) > 1 and part[1] in TRUTH:
                    problems.append(f"{f}:{node.lineno}: '{parts[2]}' must not import '{part[1]}'")
    return problems


def baseline_lines(root, files):
    """One 'checksum  path' line for each frozen page."""
    frozen = sorted(FROZEN | {f for f in files if f.startswith("docs/specs/")})
    return [f"{hashlib.sha256((root / f).read_bytes()).hexdigest()}  {f}"
            for f in frozen if (root / f).is_file()]


def check_baseline(root, files):
    """Report each frozen page that was changed, added, or removed."""
    path = root / BASELINE
    if not path.exists():
        return [f"{BASELINE}: file is missing"]
    # Lines that are only in one of the two lists
    changed = set(path.read_text("utf-8").split("\n")) ^ set(baseline_lines(root, files)) - {""}
    return [f"{f}: differs from the design baseline, see docs/design-baseline.md"
            for f in sorted({line.split("  ")[1] for line in changed if line})]


def main():
    """Run all checks. The exit code is 1 if there is a problem."""
    root = Path.cwd()
    files = tracked_files(root)
    if sys.argv[1:] == ["--freeze"]:
        (root / BASELINE).write_text("\n".join(baseline_lines(root, files)) + "\n", "utf-8")
    problems = check_markdown(root, files) + check_files(root, files) + check_imports(root, files)
    problems += check_baseline(root, files)
    for p in problems:
        print("ERROR", p)
    print(f"{len(files)} files checked, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
