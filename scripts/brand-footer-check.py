#!/usr/bin/env python3
"""
SVCAF Brand Identity, Institutional 501(c)(3) Footer & Favicon Verification (Issue #7)
Verifies built Hugo output in public/ and favicon assets against Issue #7 criteria.

Usage: python3 scripts/brand-footer-check.py [--dir public/]
"""

import argparse
import glob
import os
import re
import sys
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).parent.parent
DEFAULT_PUBLIC = BASE_DIR / "public"
STATIC_DIR = BASE_DIR / "static"

REQUIRED_QUICK_LINKS = [
    "/programs/",
    "/projects/public-safety/",
    "/posts/",
    "/donate/",
    "/get-involved/",
    "/gallery/",
    "/about/",
    "/about/bylaws-and-policies/",
    "/about/privacy/",
    "/search/",
]

REQUIRED_SOCIAL_HREFS = {
    "discord": "discord.gg/9eNxw3HYYJ",
    "x": "x.com/svcaf_official",
    "youtube": "youtube.com/@svca6924",
    "facebook": "facebook.com/svcafoundation",
    "email": "mailto:info@svcaf.org",
    "rss": "/index.xml",
}

EXPECTED_FAVICONS = [
    ("favicon-16x16.png", (16, 16)),
    ("favicon-32x32.png", (32, 32)),
    ("apple-touch-icon.png", (180, 180)),
]

MAX_FAVICON_BYTES = 15 * 1024  # 15 KB


class FooterParser(HTMLParser):
    """Extracts the primary site <footer class="footer ..."> structure and links."""

    def __init__(self) -> None:
        super().__init__()
        self.in_footer = False
        self.footer_depth = 0
        self.found_footer = False
        self.footer_classes: list[str] = []
        self.col_count = 0
        self.links: list[dict[str, str]] = []
        self.text_parts: list[str] = []
        self._current_link: dict[str, str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        classes = attr_map.get("class", "").split()

        if not self.in_footer and tag == "footer" and "footer" in classes:
            self.in_footer = True
            self.found_footer = True
            self.footer_depth = 1
            self.footer_classes = classes
            return

        if not self.in_footer:
            return

        if tag == "footer":
            self.footer_depth += 1

        if "svcaf-footer-col" in classes:
            self.col_count += 1

        if tag == "a":
            self._current_link = {
                "href": attr_map.get("href", ""),
                "aria-label": attr_map.get("aria-label", ""),
                "title": attr_map.get("title", ""),
                "text": "",
            }
            self.links.append(self._current_link)

    def handle_endtag(self, tag: str) -> None:
        if not self.in_footer:
            return
        if tag == "a":
            self._current_link = None
        if tag == "footer":
            self.footer_depth -= 1
            if self.footer_depth == 0:
                self.in_footer = False

    def handle_data(self, data: str) -> None:
        if not self.in_footer:
            return
        self.text_parts.append(data)
        if self._current_link is not None:
            self._current_link["text"] += data

    @property
    def text(self) -> str:
        return " ".join("".join(self.text_parts).split())


def load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def load_built_css(pub: Path) -> str:
    css_files = sorted(glob.glob(str(pub / "assets" / "css" / "*.css")))
    return "\n".join(load_text(Path(f)) for f in css_files)


def resolve_internal_href(pub: Path, href: str) -> bool:
    """Verify an internal href (e.g. /about/privacy/ or /index.xml) exists in public/."""
    clean = href.split("#", 1)[0].split("?", 1)[0]
    if not clean.startswith("/"):
        return True
    rel = clean.lstrip("/")
    if not rel:
        return (pub / "index.html").is_file()
    candidate = pub / rel
    if candidate.is_file():
        return True
    if (candidate / "index.html").is_file():
        return True
    return False


def check_png_favicon(path: Path, expected_size: tuple[int, int], label: str, failures: list[str]) -> None:
    if not path.is_file():
        failures.append(f"Missing favicon file: {label} ({path})")
        return
    size_bytes = path.stat().st_size
    if size_bytes >= MAX_FAVICON_BYTES:
        failures.append(
            f"Favicon {label} is too large: {size_bytes} bytes (must be < {MAX_FAVICON_BYTES} bytes / 15 KB)"
        )
    raw = path.read_bytes()
    # Verify real PNG signature and IHDR dimensions (without requiring external deps at runtime, though PIL also works)
    if len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        failures.append(f"Favicon {label} is not a valid PNG image (magic header mismatch)")
        return
    width = int.from_bytes(raw[16:20], "big")
    height = int.from_bytes(raw[20:24], "big")
    if (width, height) != expected_size:
        failures.append(
            f"Favicon {label} has dimensions {width}x{height}, expected {expected_size[0]}x{expected_size[1]}"
        )


def check_footer_on_page(pub: Path, rel_path: str, failures: list[str], full_check: bool = True) -> None:
    page = pub / rel_path
    if not page.is_file():
        failures.append(f"Missing built page: {rel_path}")
        return
    html = load_text(page)
    parser = FooterParser()
    parser.feed(html)

    if not parser.found_footer:
        failures.append(f"{rel_path}: missing <footer class='footer'>")
        return

    if "svcaf-footer" not in parser.footer_classes:
        failures.append(f"{rel_path}: <footer> missing 'svcaf-footer' institutional class")

    if parser.col_count != 3:
        failures.append(f"{rel_path}: expected 3 institutional footer columns (.svcaf-footer-col), found {parser.col_count}")

    ftext = parser.text
    for required_text in (
        "Silicon Valley Chinese Association Foundation",
        "硅谷华人协会基金会",
        "501(c)(3)",
        "47-3798752",
        "1631 N 1st St, Ste 100, San Jose, CA 95112",
    ):
        if required_text not in ftext:
            failures.append(f"{rel_path}: <footer> missing required text: {required_text!r}")

    if not full_check:
        return

    hrefs = [lnk["href"] for lnk in parser.links]
    for qlink in REQUIRED_QUICK_LINKS:
        if not any(h == qlink or h.endswith(qlink) for h in hrefs):
            failures.append(f"{rel_path}: <footer> missing required Quick Link: {qlink}")

    # Verify all internal links in footer resolve to built files
    for lnk in parser.links:
        href = lnk["href"]
        if href.startswith("/") and not resolve_internal_href(pub, href):
            failures.append(f"{rel_path}: broken internal link in <footer>: {href}")

    # Verify all social + RSS links exist and carry non-empty aria-label
    for name, needle in REQUIRED_SOCIAL_HREFS.items():
        matching = [lnk for lnk in parser.links if needle in lnk["href"]]
        if not matching:
            failures.append(f"{rel_path}: <footer> missing social/feed link for '{name}' ({needle})")
        else:
            if not any(lnk["aria-label"].strip() for lnk in matching):
                failures.append(f"{rel_path}: <footer> social/feed link '{name}' missing accessible aria-label")

    # Ensure core PaperMod footer scripts & controls were not lost
    for script_token in ("theme-toggle", "top-link", "menu-toggle"):
        if script_token not in html:
            failures.append(f"{rel_path}: missing expected footer control/script hook '{script_token}'")

    # Issue #38: Footer GitHub repo link + commit SHA link + Pacific commit time
    repo_url = "https://github.com/svcaf/svcaf.github.io"
    if not any(lnk["href"].rstrip("/") == repo_url for lnk in parser.links):
        failures.append(f"{rel_path}: <footer> missing GitHub repository link ({repo_url})")

    footer_html_m = re.search(r"<footer\b[^>]*class=[\"']?[^\"'>]*\bfooter\b[^>]*>.*?</footer>", html, re.S | re.I)
    footer_html = footer_html_m.group(0) if footer_html_m else ""
    if "svcaf-footer-build" not in footer_html:
        failures.append(f"{rel_path}: <footer> missing .svcaf-footer-build metadata container")

    time_m = re.search(
        r"<time\b[^>]*datetime=[\"']?(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)[\"']?[^>]*>([^<]*)</time>",
        footer_html,
    )
    if not time_m:
        failures.append(f"{rel_path}: missing footer timestamp with UTC datetime attribute")
    else:
        instant = datetime.fromisoformat(time_m[1].replace("Z", "+00:00"))
        local = instant.astimezone(ZoneInfo("America/Los_Angeles"))
        expected = f"{local:%b} {local.day}, {local.year} · {local.hour % 12 or 12}:{local:%M %p %Z}"
        if time_m[2] != expected:
            failures.append(f"{rel_path}: expected Pacific time {expected!r}, got {time_m[2]!r}")

    build_sha = os.environ.get("HUGO_BUILD_SHA", "").strip()
    if build_sha:
        commit_url = f"{repo_url}/commit/{build_sha}"
        short_sha = build_sha[:7]
        commit_links = [lnk for lnk in parser.links if lnk["href"] == commit_url]
        if not commit_links:
            failures.append(f"{rel_path}: <footer> missing build commit link ({commit_url})")
        elif short_sha not in commit_links[0]["text"]:
            failures.append(f"{rel_path}: <footer> commit link text missing short SHA {short_sha!r}")


def check_css(pub: Path, failures: list[str]) -> None:
    css = load_built_css(pub)
    if not css:
        failures.append("No built CSS found in public/assets/css/")
        return

    css_lower = css.lower()

    # Brand CSS tokens (Option A: Civic Navy & Deep Teal — Issue #35)
    if "--svcaf-navy:#1e3a5f" not in css_lower and "--svcaf-navy: #1e3a5f" not in css_lower:
        failures.append("Built CSS missing --svcaf-navy: #1E3A5F token")
    if "--svcaf-teal:#0f766e" not in css_lower and "--svcaf-teal: #0f766e" not in css_lower:
        failures.append("Built CSS missing --svcaf-teal: #0F766E token")

    # Dark mode brand tokens under [data-theme="dark"] / [data-theme=dark]
    if not re.search(r"\[data-theme=['\"]?dark['\"]?\][^{]*\{[^}]*--svcaf-footer-bg", css_lower):
        failures.append("Built CSS missing dark-mode brand/footer tokens under [data-theme='dark']")

    # Focus-visible ring using --svcaf-navy
    if not re.search(r":focus-visible[^{]*\{[^}]*outline\s*:\s*2px\s+solid\s+var\(--svcaf-navy\)", css_lower):
        failures.append("Built CSS missing focus-visible ring rule (outline: 2px solid var(--svcaf-navy))")

    # Hide redundant standalone body > .footer-social
    if not re.search(r"body\s*>\s*\.footer-social\s*\{\s*display\s*:\s*none", css_lower):
        failures.append("Built CSS missing 'body > .footer-social { display: none; }' rule")

    # 3-column desktop footer grid + responsive mobile stacking + >=44px tap targets
    if ".svcaf-footer-grid" not in css_lower:
        failures.append("Built CSS missing .svcaf-footer-grid responsive layout")
    if not re.search(r"\.svcaf-footer-social\s+a\s*\{[^}]*min-width\s*:\s*44px", css_lower):
        failures.append("Built CSS missing >=44px min-width tap target on .svcaf-footer-social a")
    if not re.search(r"\.svcaf-footer-links\s+a\s*\{[^}]*min-height\s*:\s*44px", css_lower):
        failures.append("Built CSS missing >=44px min-height tap target on .svcaf-footer-links a")


def check_static_metadata(pub: Path, failures: list[str]) -> None:
    # /contact/ must not leak .post-meta (e.g. "May 5, 2015 · 1 min · SVCAF")
    contact_path = pub / "contact" / "index.html"
    if not contact_path.is_file():
        failures.append("Missing built page: contact/index.html")
    else:
        contact_html = load_text(contact_path)
        if re.search(r'class=["\']?[^"\'>]*\bpost-meta\b', contact_html):
            failures.append("contact/index.html still leaks .post-meta block (add hideMeta: true to content/contact.md)")
        if "May 5, 2015" in contact_html:
            failures.append("contact/index.html still renders legacy 'May 5, 2015' date")
        desc_match = re.search(r'<meta\s+name=["\']?description["\']?\s+content=["\']([^"\']+)["\']', contact_html, re.I)
        if not desc_match or len(desc_match.group(1).strip()) < 25:
            failures.append("contact/index.html missing concise meta description")

    # content/programs/_index.md must have hideMeta: true and /programs/ must not have .post-meta
    programs_md = BASE_DIR / "content" / "programs" / "_index.md"
    if programs_md.is_file():
        fm_match = re.match(r"^---\n(.*?)\n---", load_text(programs_md), re.S)
        if not fm_match or not re.search(r"^hideMeta:\s*true\b", fm_match.group(1), re.M):
            failures.append("content/programs/_index.md missing 'hideMeta: true' in frontmatter")
    programs_html_path = pub / "programs" / "index.html"
    if programs_html_path.is_file():
        if re.search(r'class=["\']?[^"\'>]*\bpost-meta\b', load_text(programs_html_path)):
            failures.append("programs/index.html leaks .post-meta block")


def run_checks(pub: Path) -> list[str]:
    failures: list[str] = []

    # 1. Institutional 3-column 501(c)(3) footer
    check_footer_on_page(pub, "index.html", failures, full_check=True)
    for rel in ("contact/index.html", "about/index.html", "programs/index.html", "posts/index.html"):
        check_footer_on_page(pub, rel, failures, full_check=False)

    # 2. Properly sized PNG favicons (< 15 KB) in static/ and public/
    for fname, dims in EXPECTED_FAVICONS:
        check_png_favicon(STATIC_DIR / fname, dims, f"static/{fname}", failures)
        check_png_favicon(pub / fname, dims, f"public/{fname}", failures)

    # 3. Clean static page metadata
    check_static_metadata(pub, failures)

    # 4. Brand design system & footer CSS
    check_css(pub, failures)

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
        print(f"FAIL: {len(failures)} brand & footer check(s) failed:")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)

    print("PASS: All brand identity, 501(c)(3) footer, favicon, and metadata checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
