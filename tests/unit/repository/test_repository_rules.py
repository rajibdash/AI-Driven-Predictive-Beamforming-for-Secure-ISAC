#!/usr/bin/env python3
# Author: Rajib Dash
"""The repository check finds forbidden access to the truth (AGENTS.md, rule 4), and the README
states the same progress and gaps as the pages that keep them."""
import importlib.util
import re

import pytest


@pytest.fixture(scope="module")
def check_repo(root):
    """Load the script, which is not part of a package."""
    path = root / "tools" / "ci" / "check_repo.py"
    spec = importlib.util.spec_from_file_location("check_repo", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("part, line, allowed", [
    ("policies", "from secure_isac.scenarios import road", False),
    ("trust", "import secure_isac.evaluation", False),
    ("predictors", "from ..scenarios import road", False),
    ("predictors", "from .. import evaluation", False),
    ("predictors", "from secure_isac import config", True),
    ("policies", "from ..radio import codebook", True),
    ("evaluation", "from ..scenarios import road", True),
])
def test_imports(check_repo, tmp_path, part, line, allowed):
    name = f"src/secure_isac/{part}/example.py"
    (tmp_path / name).parent.mkdir(parents=True)
    (tmp_path / name).write_text(line + "\n", "utf-8")
    assert (check_repo.check_imports(tmp_path, [name]) == []) is allowed


def test_readme_names_the_current_work_and_the_open_findings(root):
    """The README is often read alone, so it must not stay behind the roadmap."""
    readme = (root / "README.md").read_text("utf-8")
    roadmap = (root / "docs" / "roadmap.md").read_text("utf-8")
    rows = re.findall(r"^\| \*\*(M\S+)\*\* \|.*\| (.+?) \|$", roadmap, re.M)
    current = [name for name, status in rows if status in ("In progress", "In review")]
    line = re.search(r"^\*\*Work items in progress or in review:\*\*(.*)$", readme, re.M)
    assert line and re.findall(r"M\d+\.\d+", line[1]) == current
    status = (root / "docs" / "review-status.md").read_text("utf-8")
    findings = [row[1] for row in re.finditer(r"^\| \*\*(F\d+)\*\* \|.*$", status, re.M)
                if "**Open.**" in row[0]]
    line = re.search(r"^\*\*Known gaps:\*\*(.*)$", readme, re.M)
    assert line and re.findall(r"F\d+", line[1]) == findings


def test_first_lines_of_every_source_file(root, check_repo):
    """Python files name the interpreter, and all source files their author."""
    author = "Author: Rajib Dash"
    for name in check_repo.tracked_files(root):
        lines = (root / name).read_text("utf-8").split("\n") if re.search(
            r"\.(py|c|cpp|h|hpp|inc)$", name) else None
        if lines and name.endswith(".py"):
            assert lines[:2] == ["#!/usr/bin/env python3", f"# {author}"], name
        elif lines:
            assert lines[0] == f"// {author}", name


def test_every_corner_case_has_a_test_or_a_work_item(root):
    """docs/traceability.md names the test file of each corner case, or why there is none yet."""
    cases = set(re.findall(r"^\| \*\*(CC\d+)\*\*",
                           (root / "docs" / "use-cases.md").read_text("utf-8"), re.M))
    page = (root / "docs" / "traceability.md").read_text("utf-8")
    rows = dict(re.findall(r"^\| \*\*(CC\d+)\*\* \| (.*) \|$", page, re.M))
    assert rows.keys() == cases
    for name, evidence in rows.items():
        file = re.search(r"\((\.\./tests/corner_cases/\w+\.py)\)", evidence)
        if file:
            text = (root / "docs" / file[1]).resolve().read_text("utf-8")
            assert re.search(rf"\b{name}\b", text), f"{name} is not named in {file[1]}"
        else:
            assert re.search(r"Not built.*\bM\d+\.\d+|Not built.*\bv\d", evidence), name
