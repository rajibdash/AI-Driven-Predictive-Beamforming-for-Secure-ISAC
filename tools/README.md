# Tools

Checks and website build for the repository. These scripts are not part of the study, and they produce no results.

| File | Task |
| --- | --- |
| [check_repo.py](ci/check_repo.py) | Links, tables, file types, and the rules in [AGENTS](../AGENTS.md) that can be checked automatically |
| [build_site.py](ci/build_site.py) | Turns all documents into a website |
| [check_render.py](ci/check_render.py) | Opens the website in Chrome, and checks links, equations, and diagrams |

## Pipeline

Defined in [ci.yml](../.github/workflows/ci.yml) and [security.yml](../.github/workflows/security.yml). It runs for each pull request and each change of `main`.

| Stage | What it does | When |
| --- | --- | --- |
| **Validation** | Runs `check_repo.py`, and checks the workflow files with actionlint | Always |
| **Security** | Searches the Git history for secrets, checks dependencies for known vulnerabilities, and analyses scripts and workflows with CodeQL | Always, and every Monday |
| **Build** | Builds the website and checks it in Chrome | After validation |
| **Code** | Lints, builds, and tests the Python package, with the exact versions of [requirements.txt](../requirements.txt) | Only when `pyproject.toml` exists |
| **Package** | Stores source, website, and SHA-256 checksums for 30 days | After all stages above |
| **Deployment** | Publishes the website on GitHub Pages | Only on `main`, and only when switched on |
| **Release** | Creates a draft release with a signed build record | Only for a tag such as `v0.1.0`. The owner publishes it |

**Design baseline:** validation fails if a page of the [baseline](../docs/design-baseline.md) differs from its checksum.

**Design review:** a further rule allowed only descriptions in `src/`, `configs/`, `experiments/`, and `tests/`. It ended with baseline B1. It applies again if [AGENTS](../AGENTS.md) contains the line "Current phase: design review".

**To switch on deployment**, the owner does two steps in the repository settings:

1. Pages: set the source to "GitHub Actions".
2. Secrets and variables, Actions, Variables: add `DEPLOY_PAGES` with the value `true`.

**What the pipeline cannot check:** whether a number, a source, or a 3GPP statement is correct. That remains part of the [review](../docs/review-status.md).

## Run locally

Use a virtual environment, and a new folder for the website:

```text
pip install --require-hashes -r tools/ci/requirements.txt
python tools/ci/check_repo.py
python tools/ci/build_site.py /tmp/site
python tools/ci/check_render.py /tmp/site google-chrome
```
