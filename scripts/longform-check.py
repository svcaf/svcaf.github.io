#!/usr/bin/env python3
"""
SVCAF Long-Form Reading & Typography Checker (Issue #18)

Verifies built Hugo output in public/ for:
  1. Collapsible Table of Contents rendered on long guides with >=3 headings
     (e.g., designing-next-generation-constitutions, california-minor-consent-and-confidentiality-laws),
     collapsed by default (TocOpen = false), without cluttering short utility pages.
  2. Long-form typography, accessible >=44px controls, and @media print rules
     in the bundled CSS stylesheet.
  3. PDF download cards with .pdf-badge and automatic human-readable file sizes
     on /about/bylaws-and-policies/ (and reference PDFs).
  4. Consolidated responsive California Minor Consent guide (clean title, no
     [Edit](#) artifacts, structured headings, lang-jump bar, and clean alias
     redirect from /posts/ca-minor-consent-and-confidentiality-laws/).

Usage: python3 scripts/longform-check.py [--dir public/]
"""

import argparse
import glob
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
DEFAULT_PUBLIC = BASE_DIR / "public"


def read_html(pub: Path, rel_path: str) -> str:
    p = pub / rel_path
    if not p.exists():
        return ""
    return p.read_text(encoding="utf-8", errors="replace")


def has_toc_block(html: str) -> bool:
    return bool(re.search(r'<div\s+class=["\']?toc["\']?\b', html))


def check_toc(pub: Path, failures: list[str]) -> None:
    # 1a. Flagship long guide: designing-next-generation-constitutions
    const_path = "pages/designing-next-generation-constitutions/index.html"
    const_html = read_html(pub, const_path)
    if not const_html:
        failures.append(f"Missing built page: {const_path}")
    else:
        if not has_toc_block(const_html):
            failures.append(f"Expected collapsible .toc on {const_path}")
        else:
            toc_m = re.search(r'<div\s+class=["\']?toc["\']?[^>]*>(.*?)</div>\s*(?:<div\s+class=["\']?post-content|<nav)', const_html, re.DOTALL)
            toc_block = toc_m.group(0) if toc_m else const_html
            if re.search(r"<details\b[^>]*\bopen\b", toc_block):
                failures.append(f"TOC on {const_path} should be collapsed by default (TocOpen = false)")
            toc_links = re.findall(r'<a\s+[^>]*href=["\']?#[^"\'>\s]+', toc_block)
            if len(toc_links) < 10:
                failures.append(f"Expected >=10 TOC anchor links on {const_path}, found {len(toc_links)}")

    # 1b. Consolidated long guide: california-minor-consent-and-confidentiality-laws
    minor_path = "posts/california-minor-consent-and-confidentiality-laws/index.html"
    minor_html = read_html(pub, minor_path)
    if not minor_html:
        failures.append(f"Missing built page: {minor_path}")
    elif not has_toc_block(minor_html):
        failures.append(f"Expected collapsible .toc on {minor_path}")

    # 1c. Short utility pages should NOT be cluttered with TOC
    for short_page in (
        "contact/index.html",
        "about/bylaws-and-policies/index.html",
        "gallery/index.html",
    ):
        html = read_html(pub, short_page)
        if html and has_toc_block(html):
            failures.append(f"Short/utility page {short_page} should not render .toc")


def check_css(pub: Path, failures: list[str]) -> None:
    css_files = sorted(glob.glob(str(pub / "assets" / "css" / "stylesheet*.css")))
    if not css_files:
        failures.append("No built stylesheet found under public/assets/css/stylesheet*.css")
        return

    css = "\n".join(Path(f).read_text(encoding="utf-8", errors="replace") for f in css_files)

    # Check @media print block
    print_match = re.search(r"@media\s+print\s*\{(.*)", css, re.DOTALL)
    if not print_match:
        failures.append("Built CSS missing @media print stylesheet")
    else:
        print_css = print_match.group(1)
        for selector in (
            ".header",
            ".footer",
            ".footer-social",
            ".top-link",
            ".paginav",
            ".post-share-bar",
            ".lang-jump-bar",
        ):
            if selector not in print_css:
                failures.append(f"@media print CSS missing hidden selector: {selector}")

    # Check longform reading classes & accessibility metrics
    if not re.search(r"line-height\s*:\s*1\.8\b", css):
        failures.append("Built CSS missing long-form line-height: 1.8")
    for cls in (".lang-jump-bar", ".pdf-download-card", ".pdf-badge"):
        if cls not in css:
            failures.append(f"Built CSS missing required class: {cls}")
    if not re.search(r"min-height\s*:\s*44px\b", css):
        failures.append("Built CSS missing accessible min-height: 44px tap targets")


def check_pdf_showcase(pub: Path, failures: list[str]) -> None:
    bylaws_path = "about/bylaws-and-policies/index.html"
    html = read_html(pub, bylaws_path)
    if not html:
        failures.append(f"Missing built page: {bylaws_path}")
        return

    badges = re.findall(r'class=["\']?[^"\'>]*\bpdf-badge\b', html)
    if len(badges) < 2:
        failures.append(f"Expected >=2 .pdf-badge elements on {bylaws_path}, found {len(badges)}")

    cards = re.findall(r'class=["\']?[^"\'>]*\bpdf-download-card\b', html)
    if len(cards) < 2:
        failures.append(f"Expected >=2 .pdf-download-card links on {bylaws_path}, found {len(cards)}")

    sizes = re.findall(r"\b\d+(?:\.\d+)?\s*(?:KB|MB|B)\b", html)
    if len(sizes) < 2:
        failures.append(f"Expected >=2 human-readable PDF file sizes on {bylaws_path}, found {sizes}")


def check_minor_consent_consolidation(pub: Path, failures: list[str]) -> None:
    # 4a. Alias redirect from old mobile post URL
    alias_path = "posts/ca-minor-consent-and-confidentiality-laws/index.html"
    alias_html = read_html(pub, alias_path)
    if not alias_html:
        failures.append(f"Missing alias redirect page: {alias_path}")
    else:
        has_refresh = bool(
            re.search(
                r'http-equiv=["\']?refresh["\']?[^>]*california-minor-consent-and-confidentiality-laws',
                alias_html,
                re.IGNORECASE,
            )
        )
        if not has_refresh:
            failures.append(
                f"{alias_path} is not redirecting via meta refresh to /posts/california-minor-consent-and-confidentiality-laws/"
            )

    # 4b. Canonical consolidated responsive guide
    canon_path = "posts/california-minor-consent-and-confidentiality-laws/index.html"
    canon_html = read_html(pub, canon_path)
    if not canon_html:
        failures.append(f"Missing canonical page: {canon_path}")
    else:
        title_m = re.search(r"<title>(.*?)</title>", canon_html, re.DOTALL)
        title_text = title_m.group(1) if title_m else ""
        if "电脑版" in title_text or "手机版" in title_text:
            failures.append(f"Canonical guide title still contains 电脑版/手机版: {title_text}")

        h1_m = re.search(r"<h1[^>]*>(.*?)</h1>", canon_html, re.DOTALL)
        h1_text = h1_m.group(1) if h1_m else ""
        if "电脑版" in h1_text or "手机版" in h1_text:
            failures.append(f"Canonical guide H1 still contains 电脑版/手机版: {h1_text}")

        if re.search(r"<a[^>]*href=[\"']?#[\"']?[^>]*>Edit</a>", canon_html):
            failures.append(f"Canonical guide still contains WordPress [Edit](#) artifact")

        h2_count = len(re.findall(r"<h2\b", canon_html))
        if h2_count < 4:
            failures.append(f"Expected >=4 <h2> section headings in canonical guide, found {h2_count}")

        if "lang-jump-bar" not in canon_html:
            failures.append(f"Expected .lang-jump-bar quick-jump navigation in {canon_path}")

        if "pdf-badge" not in canon_html:
            failures.append(f"Expected .pdf-badge reference PDF card in {canon_path}")

    # 4c. Internal links updated (no stale "Desktop Version" or duplicate mobile link)
    educate_html = read_html(pub, "programs/educate/index.html")
    if educate_html and "Desktop Version" in educate_html:
        failures.append("programs/educate/index.html still contains stale 'Desktop Version' link text")

    education_html = read_html(pub, "programs/education/index.html")
    if education_html and ("电脑版" in education_html or "手机版" in education_html):
        failures.append("programs/education/index.html still contains stale 电脑版/手机版 duplicate links")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify SVCAF long-form reading & typography features.")
    parser.add_argument("--dir", default=str(DEFAULT_PUBLIC), help="Path to built Hugo public/ directory")
    args = parser.parse_args()

    pub = Path(args.dir)
    if not pub.exists():
        print(f"ERROR: {pub} does not exist. Run Hugo build first.", file=sys.stderr)
        return 2

    failures: list[str] = []
    check_toc(pub, failures)
    check_css(pub, failures)
    check_pdf_showcase(pub, failures)
    check_minor_consent_consolidation(pub, failures)

    if failures:
        print(f"❌ Long-form reading check FAILED ({len(failures)} issues):")
        for f in failures:
            print(f"  - {f}")
        return 1

    print("✅ Long-form reading check PASSED (TOC, typography/print CSS, PDF cards, consolidated guide & alias).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
