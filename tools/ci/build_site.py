#!/usr/bin/env python3
# Author: Rajib Dash
"""Build a static website from the Markdown documents.

Run from the repository root: python tools/ci/build_site.py OUTPUT_FOLDER
"""
import html
import os
import re
import shutil
import sys
from pathlib import Path

from markdown_it import MarkdownIt

from check_repo import slug, tracked_files

# Links to files that are not part of the website lead to the repository.
REPO = "https://github.com/rajibdash/AI-Driven-Predictive-Beamforming-for-Secure-ISAC"
# The browser loads a library only if it matches the checksum.
LIBRARIES = (
    ("https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-svg-full.js",
     "sha384-4kE/rQ11E8xT9QgrCBTyvenkuPfQo8rXYQvJZuMgxyPOoUfpatjQPlgdv6V5yhUK"),
    ("https://cdn.jsdelivr.net/npm/mermaid@11.17.2/dist/mermaid.min.js",
     "sha384-EOXBFmc3gx5mb+vn0vPvvGqACToJD24hhacX5Yx+8NUUQrHIle/Qi5Bg9o3zKwW2"),
)
# Written to site.css
STYLE = """
body{font:16px/1.6 system-ui,sans-serif;max-width:1000px;margin:0 auto;padding:1.5rem;color:#1f2328;background:#fff}
a{color:#0757ba}img,svg{max-width:100%;height:auto}h1,h2{border-bottom:1px solid #d1d9e0;padding-bottom:.3rem}
table{display:block;overflow-x:auto;border-collapse:collapse;margin:1rem 0}th,td{border:1px solid #d1d9e0;padding:.4rem .7rem}
th{background:#f6f8fa}code,pre{background:#f6f8fa;border-radius:4px}code{padding:.1rem .3rem}pre{padding:1rem;overflow-x:auto}
pre code{padding:0}.math-block{overflow-x:auto;text-align:center;margin:1rem 0}.mermaid{text-align:center;margin:1rem 0}
blockquote{border-left:4px solid #d1d9e0;margin-left:0;padding-left:1rem;color:#59636e}nav{font-size:.9rem}
"""
# Draws equations and diagrams, and records failures for check_render.py.
SCRIPT = """
(async () => {
  const fail = [];
  const math = [...document.querySelectorAll('.math, .math-block')];
  const diagrams = [...document.querySelectorAll('.mermaid')];
  try {
    await MathJax.startup.promise;
    for (const e of math) {
      const n = await MathJax.tex2svgPromise(e.textContent, {display: e.matches('.math-block')});
      if (n.querySelector('[data-mjx-error], [data-mml-node=merror]')) fail.push('math: ' + e.textContent);
      e.replaceChildren(n);
    }
    document.head.append(MathJax.svgStylesheet());
    mermaid.initialize({startOnLoad: false, securityLevel: 'strict'});
    for (const [i, e] of diagrams.entries()) {
      try { e.innerHTML = (await mermaid.render('diagram' + i, e.textContent)).svg; }
      catch (x) { fail.push('diagram ' + (i + 1) + ': ' + x.message); }
    }
  } catch (x) { fail.push('script: ' + x.message); }
  document.documentElement.dataset.render = JSON.stringify({math: math.length, diagrams: diagrams.length, fail});
})();
"""


def page_name(md):
    """README.md is the start page of its folder."""
    path = Path(md)
    return (path.with_name("index.html") if path.name == "README.md" else path.with_suffix(".html")).as_posix()


def make_parser():
    """Markdown parser that leaves equations and diagrams to the browser."""
    md = MarkdownIt("commonmark", {"html": True}).enable(["table", "strikethrough"])
    default = md.renderer.rules["fence"]

    def fence(tokens, i, options, env):
        """Show blocks of the kinds math and mermaid as a drawing, and others as code."""
        kind, body = tokens[i].info.strip(), html.escape(tokens[i].content)
        if kind == "math":
            return f'<div class="math-block">{body}</div>\n'
        if kind == "mermaid":
            return f'<div class="mermaid">{body}</div>\n'
        return default(tokens, i, options, env)

    md.renderer.rules["fence"] = fence
    return md


def rewrite(link, source, pages, files):
    """Point a repository link to the website, or to GitHub if the file is not on it."""
    if re.match(r"[a-z]+:", link) or link.startswith("#"):
        return link
    path, _, anchor = link.partition("#")
    folder = os.path.dirname(source)
    name = os.path.normpath(os.path.join(folder, path))
    # A link to a folder leads to its README, as on GitHub.
    if os.path.join(name, "README.md") in pages or (name == "." and "README.md" in pages):
        name = os.path.normpath(os.path.join(name, "README.md"))
    if name in pages:
        target = os.path.relpath(page_name(name), folder or ".")
    elif name.startswith("docs/images/") and name in files:
        target = path
    else:
        target = f"{REPO}/blob/main/{name}"
    return target + (f"#{anchor}" if anchor else "")


def build(root, out):
    """Write one page for each Markdown file, with its images, style, and script."""
    files = tracked_files(root)
    pages = {f for f in files if f.endswith(".md") and not f.startswith(".github/")}
    if out.exists():
        sys.exit(f"{out} exists already. Choose a new folder.")
    parser = make_parser()
    for f in sorted(pages):
        tokens = parser.parse((root / f).read_text("utf-8"))
        title = f
        for i, token in enumerate(tokens):
            if token.type == "heading_open":  # the next token holds the text
                token.attrSet("id", slug(tokens[i + 1].content))
                if token.tag == "h1" and title == f:
                    title = tokens[i + 1].content
            for child in token.children or []:
                for key in ("href", "src"):
                    if child.attrGet(key):
                        child.attrSet(key, rewrite(child.attrGet(key), f, pages, files))
        body = parser.renderer.render(tokens, parser.options, {})
        # GitHub writes an equation inside a line as code between two dollar signs.
        body = re.sub(r"\$<code>(.*?)</code>\$", r'<span class="math">\1</span>', body, flags=re.S)
        # Relative path from this page to the start folder
        up = "../" * (len(Path(f).parts) - 1)
        scripts = ""  # the large libraries are loaded only where they are needed
        if 'class="math' in body or 'class="mermaid"' in body:
            scripts = "<script>window.MathJax={startup:{typeset:false}}</script>\n" + "\n".join(
                f'<script src="{url}" integrity="{digest}" crossorigin="anonymous"></script>'
                for url, digest in LIBRARIES) + f'\n<script src="{up}site.js"></script>'
        target = out / page_name(f)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            f'<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<title>{html.escape(title)}</title>\n<link rel="stylesheet" href="{up}site.css">\n</head>\n<body>\n'
            f'<nav><a href="{up}index.html">Start page</a> · <a href="{REPO}/blob/main/{f}">Source</a></nav>\n'
            f'<main>\n{body}</main>\n{scripts}\n</body>\n</html>\n', "utf-8")
    (out / "site.css").write_text(STYLE, "utf-8")
    (out / "site.js").write_text(SCRIPT, "utf-8")
    for f in files:
        if f.startswith("docs/images/"):
            (out / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / f, out / f)
    print(f"{len(pages)} pages written to {out}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    build(Path.cwd(), Path(sys.argv[1]))
