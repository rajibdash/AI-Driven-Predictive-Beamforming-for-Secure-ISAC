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
