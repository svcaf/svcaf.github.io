#!/usr/bin/env python3
"""
SVCAF WordPress Debris & 404 Link Cleanup Verification Script (Issue #11)

Verifies source markdown in content/ and built Hugo output in public/ against
Issue #11 acceptance criteria:
  1. Zero raw WordPress shortcodes ([infobox], [hb_gallery], [separator],
     [section], [h4]) or Simple Membership / WP Archive / theme demo text
     anywhere in content/ or built public/ HTML.
  2. Dead WP stub files and broken content/education/_index.md are removed,
     while genuine evergreen research/civic articles in content/pages/ remain.
  3. Zero broken internal links (href="/...") across key pages in public/:
     /programs/educate/, /programs/engage/, /programs/recognize/, /about/,
     /donate/, /get-involved/, /posts/svcaf-provides-donation-match-for-sffa/,
     and /pages/harvard-amicus-brief-filed-by-svcaf/, plus clean PDF link
     syntax (no trailing whitespace) in svcaf-provides-donation-match-for-sffa.
  4. All legacy alias redirect pages exist in public/ and emit valid meta
     refresh redirects to their canonical targets.
  5. Zero broken/unrendered markdown artifacts (***** or concatenated PDF links
     on harvard-amicus-brief-filed-by-svcaf, trailing-space italics in
     ai4legislation-seminar-5, or unrendered ** markers in
     lunar-new-year-party-2024).

Usage: python3 scripts/wp-cleanup-check.py [--dir public/]
"""

from __future__ import annotations

import argparse
import http.server
import re
import socketserver
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote, unquote

BASE_DIR = Path(__file__).parent.parent
CONTENT_DIR = BASE_DIR / "content"
DEFAULT_PUBLIC = BASE_DIR / "public"

WP_SHORTCODE_RE = re.compile(
    r"\[/?(?:infobox|hb_gallery|separator|section|h4)\b",
    re.IGNORECASE,
)

WP_DEBRIS_STRINGS = [
    "swpm-pw-reset-form",
    "swpm_pass_reset_processing_msg",
    "simple-membership/images/join-now-button",
    "Insert Payment Button For Your Paid Membership",
    "This is our Archive Page Template",
    "Switch Tour Sides",
    "Byklaw Articles",
    "Treasurer: Cheny Gao",
    "Free membership is disabled on this site",
]

REMOVED_FILES = [
    "content/education/_index.md",
    "content/pages/membership-join.md",
    "content/pages/membership-login.md",
    "content/pages/membership-profile.md",
    "content/pages/membership-registration.md",
    "content/pages/account.md",
    "content/pages/register.md",
    "content/pages/password-reset.md",
    "content/pages/protected.md",
    "content/pages/2015-membership.md",
    "content/pages/join-us.md",
    "content/pages/archive-page.md",
    "content/pages/gallery.md",
    "content/pages/photo-gallery.md",
    "content/pages/officers.md",
    "content/pages/bylaw.md",
    "content/pages/public-releases.md",
    "content/pages/right-side-tour.md",
]

PRESERVED_EVERGREEN_PAGES = [
    # Note: content/pages/education.md was unified into content/programs/educate.md
    # in Issue #15 (with /programs/education/ redirecting to /programs/educate/).
    "content/pages/chinese-exclusion-act.md",
    "content/pages/harvard-amicus-brief-filed-by-svcaf.md",
    "content/pages/the-voice-of-asian-americans-scholarship.md",
    "content/pages/non-profit-organizations-can-lobby.md",
    "content/pages/2019%e5%b9%b4%e5%ba%a6%e5%8a%a0%e5%b7%9e%e7%ab%8b%e6%b3%95%e8%ae%ba%e6%96%87%e5%a4%a7%e8%b5%9b.md",
]

LINK_CHECK_PAGES = [
    "programs/educate/index.html",
    "programs/engage/index.html",
    "programs/recognize/index.html",
    "about/index.html",
    "donate/index.html",
    "get-involved/index.html",
    "posts/svcaf-provides-donation-match-for-sffa/index.html",
    "pages/harvard-amicus-brief-filed-by-svcaf/index.html",
]

EXPECTED_REDIRECTS = {
    "/education/": "/programs/educate/",
    "/programs/education/": "/programs/educate/",
    "/pages/bylaw/": "/about/bylaws-and-policies/",
    "/pages/officers/": "/about/",
    "/pages/gallery/": "/gallery/",
    "/pages/photo-gallery/": "/gallery/",
    "/pages/join-us/": "/get-involved/",
    "/pages/membership-join/": "/get-involved/",
    "/pages/membership-registration/": "/get-involved/",
    "/pages/register/": "/get-involved/",
    "/pages/2015-membership/": "/get-involved/",
    "/pages/archive-page/": "/archives/",
    "/pages/public-releases/": "/posts/a-forum-with-edward-blum/",
}


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        return


class _ReuseTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True


def load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def strip_html_tags(html: str) -> str:
    # Remove script/style blocks first
    no_scripts = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", "", html, flags=re.I | re.S)
    return re.sub(r"<[^>]+>", "", no_scripts)


def extract_article_html(html: str) -> str:
    m = re.search(r"<article[^>]*>(.*?)</article>", html, re.DOTALL | re.IGNORECASE)
    return m.group(1) if m else html


def extract_hrefs(html: str) -> list[str]:
    hrefs: list[str] = []
    for match in re.finditer(r'\bhref=(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))', html):
        href = match.group(1) or match.group(2) or match.group(3) or ""
        if href:
            hrefs.append(href)
    return hrefs


def resolve_internal_href(pub: Path, href: str) -> bool:
    path_only = href.split("#", 1)[0].split("?", 1)[0]
    decoded = unquote(path_only).lstrip("/")
    if not decoded:
        return (pub / "index.html").is_file()
    candidate = pub / decoded
    if candidate.is_file():
        return True
    if (candidate / "index.html").is_file():
        return True
    # Also check raw percent-encoded path if filename on disk is encoded
    raw_candidate = pub / path_only.lstrip("/")
    if raw_candidate.is_file() or (raw_candidate / "index.html").is_file():
        return True
    return False


def check_wp_debris(pub: Path, errors: list[str]) -> None:
    # 1a. Removed dead files
    for rel in REMOVED_FILES:
        p = BASE_DIR / rel
        if p.exists():
            errors.append(f"Dead WP stub still exists: {rel}")

    # 1b. Preserved evergreen pages
    for rel in PRESERVED_EVERGREEN_PAGES:
        p = BASE_DIR / rel
        if not p.exists():
            errors.append(f"Evergreen page unexpectedly missing: {rel}")

    # 1c. Scan all markdown files in content/
    for md in sorted(CONTENT_DIR.rglob("*.md")):
        text = load_text(md)
        rel = md.relative_to(BASE_DIR)
        m = WP_SHORTCODE_RE.search(text)
        if m:
            errors.append(f"Raw WP shortcode {m.group(0)!r} in {rel}")
        for needle in WP_DEBRIS_STRINGS:
            if needle in text:
                errors.append(f"WP debris text {needle!r} in {rel}")

    # 1d. Scan all built HTML files in public/
    for html_file in sorted(pub.rglob("*.html")):
        text = load_text(html_file)
        rel = html_file.relative_to(pub)
        plain = strip_html_tags(text)
        m = WP_SHORTCODE_RE.search(plain)
        if m:
            errors.append(f"Raw WP shortcode {m.group(0)!r} in public/{rel}")
        for needle in WP_DEBRIS_STRINGS:
            if needle in text:
                errors.append(f"WP debris text {needle!r} in public/{rel}")


def check_internal_links(pub: Path, errors: list[str]) -> None:
    for rel in LINK_CHECK_PAGES:
        p = pub / rel
        if not p.is_file():
            errors.append(f"Expected built page missing: public/{rel}")
            continue
        html = load_text(p)
        for href in extract_hrefs(html):
            if not href.startswith("/") or href.startswith("//"):
                continue
            if not resolve_internal_href(pub, href):
                errors.append(f"Broken internal link in public/{rel}: {href}")

    # Check source markdown for broken trailing space on SFFA amicus PDF link
    sffa_md = CONTENT_DIR / "posts" / "svcaf-provides-donation-match-for-sffa.md"
    if sffa_md.is_file():
        sffa_text = load_text(sffa_md)
        if "/files/archive-20210331104529484_amicus-brief.pdf " in sffa_text:
            errors.append(
                "Trailing space in PDF link in content/posts/svcaf-provides-donation-match-for-sffa.md"
            )
    else:
        errors.append("Missing content/posts/svcaf-provides-donation-match-for-sffa.md")

    # Verify the two fixed links on educate.md resolve to real built pages
    educate_html_path = pub / "programs" / "educate" / "index.html"
    if educate_html_path.is_file():
        educate_html = load_text(educate_html_path)
        for expected_target in [
            "/posts/知道你的权力-当遭遇执法人员时中英文对照/",
            "/pages/2019年度加州立法论文大赛/",
        ]:
            encoded = quote(expected_target, safe="/")
            if expected_target not in educate_html and encoded not in educate_html:
                errors.append(
                    f"Missing fixed link target {expected_target} in public/programs/educate/index.html"
                )


def check_alias_redirects(pub: Path, errors: list[str]) -> None:
    for alias_path, expected_target in EXPECTED_REDIRECTS.items():
        rel_dir = alias_path.strip("/")
        html_path = pub / rel_dir / "index.html"
        if not html_path.is_file():
            errors.append(f"Missing alias redirect page: public/{rel_dir}/index.html")
            continue
        html = load_text(html_path)
        has_refresh = bool(re.search(r"http-equiv=[\"']?refresh[\"']?", html, re.IGNORECASE))
        if not has_refresh:
            errors.append(
                f"Alias page public/{rel_dir}/index.html is not a meta-refresh redirect"
            )
            continue
        # Verify redirect target ends with expected_target
        m = re.search(r"url=([^\"'>\s]+)", html, re.IGNORECASE)
        if not m:
            errors.append(f"Alias page public/{rel_dir}/index.html has no refresh url=")
            continue
        target_url = unquote(m.group(1))
        if not target_url.endswith(expected_target):
            errors.append(
                f"Alias {alias_path} redirects to {target_url!r}, expected suffix {expected_target!r}"
            )
        if not resolve_internal_href(pub, expected_target):
            errors.append(
                f"Alias {alias_path} target {expected_target} does not exist in public/"
            )


def check_markdown_formatting(pub: Path, errors: list[str]) -> None:
    # 4a. harvard-amicus-brief-filed-by-svcaf
    amicus_md = CONTENT_DIR / "pages" / "harvard-amicus-brief-filed-by-svcaf.md"
    if amicus_md.is_file():
        txt = load_text(amicus_md)
        if "*****" in txt:
            errors.append("Broken '*****' markdown in content/pages/harvard-amicus-brief-filed-by-svcaf.md")
        if ")[Download](" in txt:
            errors.append("Concatenated PDF link in content/pages/harvard-amicus-brief-filed-by-svcaf.md")
    amicus_html = pub / "pages" / "harvard-amicus-brief-filed-by-svcaf" / "index.html"
    if amicus_html.is_file():
        article = extract_article_html(load_text(amicus_html))
        plain = strip_html_tags(article)
        if "****" in plain or "**BRIEF" in plain:
            errors.append("Unrendered bold asterisks in public/pages/harvard-amicus-brief-filed-by-svcaf/index.html")
        if "</a><a" in article:
            errors.append("Concatenated adjacent <a> links in public/pages/harvard-amicus-brief-filed-by-svcaf/index.html")

    # 4b. ai4legislation-seminar-5-recording-slides-and-summary
    sem5_md = CONTENT_DIR / "posts" / "ai4legislation-seminar-5-recording-slides-and-summary.md"
    if sem5_md.is_file():
        if "*Digital Democracy: AI For Good *" in load_text(sem5_md):
            errors.append("Trailing-space italic marker in content/posts/ai4legislation-seminar-5-recording-slides-and-summary.md")
    sem5_html = pub / "posts" / "ai4legislation-seminar-5-recording-slides-and-summary" / "index.html"
    if sem5_html.is_file():
        article = extract_article_html(load_text(sem5_html))
        plain = strip_html_tags(article)
        if "*Digital Democracy: AI For Good *" in plain:
            errors.append("Unrendered '*Digital Democracy: AI For Good *' in built HTML")
        if "<em>Digital Democracy: AI For Good</em>" not in article:
            errors.append("Expected rendered '<em>Digital Democracy: AI For Good</em>' in built HTML")

    # 4c. lunar-new-year-party-2024
    lny_md = CONTENT_DIR / "posts" / "lunar-new-year-party-2024.md"
    if lny_md.is_file():
        if "**2/10/2024 3:00-7:00PM **" in load_text(lny_md):
            errors.append("Trailing-space bold marker in content/posts/lunar-new-year-party-2024.md")
    lny_html = pub / "posts" / "lunar-new-year-party-2024" / "index.html"
    if lny_html.is_file():
        article = extract_article_html(load_text(lny_html))
        plain = strip_html_tags(article)
        if "**" in plain:
            errors.append("Unrendered '**' marker in public/posts/lunar-new-year-party-2024/index.html")


def check_live_http(pub: Path, errors: list[str]) -> None:
    handler = lambda *args, **kwargs: _QuietHandler(*args, directory=str(pub), **kwargs)
    with _ReuseTCPServer(("127.0.0.1", 0), handler) as httpd:
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            urls = [
                "/programs/educate/",
                "/programs/recognize/",
                "/posts/知道你的权力-当遭遇执法人员时中英文对照/",
                "/pages/2019年度加州立法论文大赛/",
                "/posts/华人组织联袂募捐支援湾区医护/",
                "/files/archive-20210331104529484_amicus-brief.pdf",
                "/education/",
                "/pages/bylaw/",
                "/pages/officers/",
                "/pages/gallery/",
                "/pages/join-us/",
                "/pages/archive-page/",
                "/pages/public-releases/",
                "/pages/harvard-amicus-brief-filed-by-svcaf/",
                "/posts/ai4legislation-seminar-5-recording-slides-and-summary/",
                "/posts/lunar-new-year-party-2024/",
            ]
            for path in urls:
                encoded = quote(path, safe="/")
                url = f"http://127.0.0.1:{port}{encoded}"
                try:
                    with urllib.request.urlopen(url, timeout=5) as resp:
                        if resp.status != 200:
                            errors.append(f"HTTP {resp.status} for {path}")
                except urllib.error.HTTPError as exc:
                    errors.append(f"HTTP {exc.code} for {path}")
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"HTTP check error for {path}: {exc}")
        finally:
            httpd.shutdown()


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Issue #11 WP debris and 404 cleanup.")
    parser.add_argument("--dir", default=str(DEFAULT_PUBLIC), help="Built Hugo public directory")
    args = parser.parse_args()

    pub = Path(args.dir)
    if not pub.is_dir():
        print(f"ERROR: {pub} does not exist. Run Hugo build first.", file=sys.stderr)
        return 2

    errors: list[str] = []
    check_wp_debris(pub, errors)
    check_internal_links(pub, errors)
    check_alias_redirects(pub, errors)
    check_markdown_formatting(pub, errors)
    check_live_http(pub, errors)

    if errors:
        print(f"FAIL: {len(errors)} Issue #11 check(s) failed:")
        for err in errors:
            print(f"  - {err}")
        return 1

    print("PASS: All Issue #11 WP debris, 404 link, alias redirect, and markdown checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
