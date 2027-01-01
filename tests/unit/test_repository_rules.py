# Author: Rajib Dash
"""The repository check finds forbidden access to the truth (AGENTS.md, rule 4)."""
import importlib.util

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
