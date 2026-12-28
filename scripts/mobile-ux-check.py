#!/usr/bin/env python3
"""
SVCAF Mobile Navigation, Responsive Tables & Touch Usability Verification
Verifies built Hugo output in public/ against Issue #4 acceptance criteria.

Usage: python3 scripts/mobile-ux-check.py [--dir public/]
"""

import argparse
import glob
import html as html_lib
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
DEFAULT_PUBLIC = BASE_DIR / "public"


def load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def load_built_css(pub: Path) -> str:
    css_files = sorted(glob.glob(str(pub / "assets" / "css" / "*.css")))
    return "\n".join(load_text(Path(f)) for f in css_files)


def run_checks(pub: Path) -> list[str]:
    failures: list[str] = []

    home_path = pub / "index.html"
    donate_path = pub / "donate" / "index.html"
    gallery_path = pub / "gallery" / "index.html"
    about_path = pub / "about" / "index.html"
    liang_path = pub / "posts" / "actions4liang" / "index.html"

    for p in (home_path, donate_path, gallery_path, about_path, liang_path):
        if not p.exists():
            failures.append(f"Missing expected built page: {p}")
    if failures:
        return failures

    home_html = load_text(home_path)
    donate_html = load_text(donate_path)
    gallery_html = load_text(gallery_path)
    about_html = load_text(about_path)
    liang_html = load_text(liang_path)
    built_css = load_built_css(pub)

    # 1. Accessible mobile hamburger button & menu drawer
    toggle_match = re.search(r"<button\b[^>]*\bid=[\"']?menu-toggle[\"']?[^>]*>", home_html)
    if not toggle_match:
        failures.append("Header missing mobile hamburger toggle button (#menu-toggle)")
    else:
        tag = toggle_match.group(0)
        for attr in ("aria-expanded", "aria-controls", "aria-label"):
            if attr not in tag:
                failures.append(f"#menu-toggle missing accessibility attribute: {attr}")

    for nav_item in ("Home", "Programs", "News", "Donate", "Contact", "Gallery", "About"):
        if f">{nav_item}<" not in home_html:
            failures.append(f"Navigation missing expected item: {nav_item}")

    if "menu-toggle" not in built_css or "#menu.open" not in built_css:
        failures.append("Built CSS missing mobile drawer rules (#menu-toggle / #menu.open)")

    # 2. Global responsive table wrapper for Markdown tables
    for label, html in (("about", about_html), ("actions4liang", liang_html)):
        if "<table" in html and "table-responsive" not in html:
            failures.append(f"Page '{label}' has a <table> not wrapped in .table-responsive")

    # 3. Donate page uses responsive sponsorship cards instead of wide 4-col table
    if "sponsorship-grid" not in donate_html or "sponsorship-card" not in donate_html:
        failures.append("Donate page missing responsive .sponsorship-grid / .sponsorship-card markup")
    tier_headings = [
        re.sub(r"\s+", " ", html_lib.unescape(m.group(1)).replace("\u2019", "'")).strip()
        for m in re.finditer(
            r'<div[^>]*class=(?:"[^"]*\bsponsorship-tier\b[^"]*"|\'[^\']*\bsponsorship-tier\b[^\']*\'|sponsorship-tier(?=[\s>]))[^>]*>(.*?)</div>',
            donate_html,
            re.S,
        )
    ]
    if len(tier_headings) != 6:
        failures.append(f"Donate page expected 6 .sponsorship-tier cards, found {len(tier_headings)}")
    for tier in ("Silver", "Gold", "Platinum", "Diamond", "Emerald", "Founders' Circle"):
        if not any(h.startswith(tier) for h in tier_headings):
            failures.append(f"Donate page missing sponsorship tier card: {tier}")

    # 4. Touch-friendly carousel (swipe + reduced motion + >=44px controls)
    carousel_script_match = re.search(r"<script>[^<]*heroCarousel.*?</script>", home_html, re.S)
    carousel_script = carousel_script_match.group(0) if carousel_script_match else ""
    if "touchstart" not in carousel_script or "touchend" not in carousel_script:
        failures.append("Homepage hero carousel missing touch swipe handlers (touchstart/touchend)")
    if "prefers-reduced-motion" not in carousel_script:
        failures.append("Homepage hero carousel missing prefers-reduced-motion check")
    if re.search(r"\.carousel-btn\{[^}]*width:36px", built_css):
        failures.append("Carousel prev/next buttons are still 36px (must be >=44px touch target)")
    if re.search(r"\.carousel-dots\s+\.dot\{[^}]*width:10px;height:10px", built_css):
        failures.append("Carousel dot buttons are still 10x10px touch targets")

    # 5. Touch-friendly gallery lightbox (mobile nav visible + swipe support)
    if re.search(r"@media\(max-width:600px\)\{\.lightbox-nav\{display:none", built_css):
        failures.append("Gallery CSS hides .lightbox-nav below 600px (display:none)")
    if "touchstart" not in gallery_html or "touchend" not in gallery_html:
        failures.append("Gallery lightbox missing touch swipe handlers (touchstart/touchend)")

    return failures


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", default=str(DEFAULT_PUBLIC))
    args = parser.parse_args()

    pub = Path(args.dir)
    if not pub.exists():
        print(f"ERROR: {pub} does not exist. Run hugo first.", file=sys.stderr)
        sys.exit(2)

    failures = run_checks(pub)
    if failures:
        print(f"FAIL: {len(failures)} mobile UX check(s) failed:")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)

    print("PASS: All mobile UX checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
