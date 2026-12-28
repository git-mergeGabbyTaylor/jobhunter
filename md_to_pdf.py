#!/usr/bin/env python3
"""Convert a Markdown resume to an ATS-friendly PDF using headless Chrome.

Zero third-party Python dependencies required.
Usage:
    python3 scripts/md_to_pdf.py path/to/resume.md [output.pdf]
"""

import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "google-chrome",
    "chromium",
    "chromium-browser",
]

CSS = """
@page {
  size: letter;
  margin: 0.55in 0.65in;
}
body {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  font-size: 10pt;
  line-height: 1.38;
  color: #1a1a1a;
  margin: 0;
  padding: 0;
}
h1 {
  font-size: 20pt;
  font-weight: 600;
  margin: 0 0 4pt 0;
  color: #111111;
}
h2 {
  font-size: 12pt;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  border-bottom: 1px solid #cccccc;
  padding-bottom: 2pt;
  margin: 12pt 0 6pt 0;
  color: #111111;
}
h3 {
  font-size: 10.5pt;
  font-weight: 700;
  margin: 8pt 0 2pt 0;
  color: #222222;
}
p {
  margin: 2pt 0 6pt 0;
}
ul {
  margin: 2pt 0 6pt 0;
  padding-left: 16pt;
}
li {
  margin-bottom: 3pt;
}
hr {
  border: none;
  border-top: 1px solid #e0e0e0;
  margin: 6pt 0;
}
strong {
  font-weight: 600;
}
em {
  color: #444444;
}
"""


def find_chrome() -> str | None:
    for candidate in CHROME_CANDIDATES:
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
        found = shutil.which(candidate)
        if found:
            return found
    return None


def inline_md(text: str) -> str:
    escaped = html.escape(text, quote=False)
    # Links: [label](url)
    escaped = re.sub(
        r"\[([^\]]+)\]\((https?://[^)]+)\)",
        r'<a href="\2">\1</a>',
        escaped,
    )
    # Bold: **text**
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    # Italic: *text*
    escaped = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", escaped)
    return escaped


def md_to_html(md_text: str) -> str:
    lines = md_text.splitlines()
    out: list[str] = []
    in_list = False

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    for raw in lines:
        line = raw.rstrip()
        stripped = line.strip()

        if not stripped:
            close_list()
            continue

        if stripped == "---" or stripped == "***":
            close_list()
            out.append("<hr>")
            continue

        if stripped.startswith("### "):
            close_list()
            out.append(f"<h3>{inline_md(stripped[4:])}</h3>")
        elif stripped.startswith("## "):
            close_list()
            out.append(f"<h2>{inline_md(stripped[3:])}</h2>")
        elif stripped.startswith("# "):
            close_list()
            out.append(f"<h1>{inline_md(stripped[2:])}</h1>")
        elif stripped.startswith("- ") or stripped.startswith("* "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{inline_md(stripped[2:])}</li>")
        else:
            close_list()
            out.append(f"<p>{inline_md(stripped)}</p>")

    close_list()
    body = "\n".join(out)
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        f"<style>{CSS}</style></head><body>{body}</body></html>"
    )


def convert_md_to_pdf(md_path: Path, pdf_path: Path) -> None:
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError(
            "Google Chrome / Chromium not found. Install Chrome or Chromium to export PDFs."
        )

    md_text = md_path.read_text(encoding="utf-8")
    html_doc = md_to_html(md_text)

    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".html", encoding="utf-8", delete=False
    ) as tmp:
        tmp.write(html_doc)
        tmp_html = Path(tmp.name)

    try:
        with tempfile.TemporaryDirectory() as user_data_dir:
            cmd = [
                chrome,
                "--headless=new",
                f"--user-data-dir={user_data_dir}",
                "--disable-gpu",
                "--no-sandbox",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path.resolve()}",
                tmp_html.resolve().as_uri(),
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
            if proc.returncode != 0 or not pdf_path.exists():
                # Fallback to older --headless flag if --headless=new fails
                cmd[1] = "--headless"
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
                if proc.returncode != 0 or not pdf_path.exists():
                    raise RuntimeError(
                        f"Chrome PDF export failed: {proc.stderr.strip() or proc.stdout.strip()}"
                    )
    finally:
        tmp_html.unlink(missing_ok=True)


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python3 scripts/md_to_pdf.py <input.md> [output.pdf]", file=sys.stderr)
        return 1

    md_path = Path(sys.argv[1])
    if not md_path.is_file():
        print(f"Error: file not found: {md_path}", file=sys.stderr)
        return 1

    pdf_path = Path(sys.argv[2]) if len(sys.argv) >= 3 else md_path.with_suffix(".pdf")
    convert_md_to_pdf(md_path, pdf_path)
    print(f"Saved PDF: {pdf_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
