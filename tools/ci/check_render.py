#!/usr/bin/env python3
# Author: Rajib Dash
"""Open the built website in Chrome, and check links, equations, and diagrams.

Run: python tools/ci/check_render.py SITE_FOLDER [CHROME_PROGRAM]
"""
import html
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def check_links(site):
    """Find links inside the website whose file or heading does not exist."""
    problems, ids, pages = [], {}, {p.resolve(): p.read_text("utf-8") for p in site.rglob("*.html")}
    for p, text in pages.items():
        ids[p] = set(re.findall(r' id="([^"]+)"', text))
    for p, text in pages.items():
        for link in re.findall(r'(?:href|src)="([^"]+)"', text):
            link = html.unescape(link)
            if re.match(r"[a-z]+:", link):  # links to other websites are not checked
                continue
            path, _, anchor = link.partition("#")
            target = (p.parent / path).resolve() if path else p
            if not target.is_file():
                problems.append(f"{p.name}: file not found: {link}")
            elif anchor and target in ids and anchor not in ids[target]:
                problems.append(f"{p.name}: heading not found: {link}")
    return problems


def render(chrome, page):
    """Return the result that site.js writes into the page. Try twice, as loading can be slow."""
    for _ in range(2):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            try:
                out = subprocess.run(
                    [chrome, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={profile}",
                     "--virtual-time-budget=30000", "--dump-dom", page.resolve().as_uri()],
                    capture_output=True, text=True, timeout=60).stdout
            except subprocess.TimeoutExpired as e:
                # The page may be complete even if Chrome did not end in time.
                out = e.stdout or ""
                out = out.decode("utf-8", "replace") if isinstance(out, bytes) else out
        found = re.search(r'<html[^>]* data-render="([^"]*)"', out)
        if found:
            return json.loads(html.unescape(found[1]))
    return {"math": 0, "diagrams": 0, "fail": ["page was not rendered"]}


def main():
    """Check all pages. The exit code is 1 if there is a problem."""
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    site, chrome = Path(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else "google-chrome"
    problems = check_links(site)
    # Only pages with equations or diagrams load site.js.
    pages = [p for p in sorted(site.rglob("*.html")) if "site.js" in p.read_text("utf-8")]
    if not pages:
        problems.append("no page with equations or diagrams was found")
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda p: render(chrome, p), pages))
    for p, r in zip(pages, results):
        print(f"{p.relative_to(site)}: {r['math']} equations, {r['diagrams']} diagrams, {len(r['fail'])} failed")
        problems += [f"{p.relative_to(site)}: {x}" for x in r["fail"]]
    for x in problems:
        print("ERROR", x)
    print(f"{sum(r['math'] for r in results)} equations, {sum(r['diagrams'] for r in results)} diagrams, "
          f"{len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
