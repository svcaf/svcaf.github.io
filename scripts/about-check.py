#!/usr/bin/env python3
"""
SVCAF About & 501(c)(3) Transparency Hub Verification Suite (Issue #13)

Verifies built Hugo output in public/ (and live HTTP 200 serving via an
ephemeral local server) for:
  1. All /about/* pages built & serving HTTP 200 (including new /about/privacy/).
  2. 501(c)(3) trust badge & EIN 47-3798752 on /about/ and /about/bylaws-and-policies/.
  3. Clean bilingual sections & 10+ Year Impact Timeline (2015-2026) on /about/.
  4. Officers (2025-2026) & 9 Board of Directors with consistent "Cheney Gao"
     spelling (zero "Cheny Gao" anywhere under /about/*) and officer role notes.
  5. Governance & Transparency Hub: ProPublica Nonprofit Explorer + IRS TEOS
     links, PDF download cards, Annual & Gala Reports Archive, and Privacy link.
  6. Polished bilingual /about/mission/ and honest static-site /about/privacy/.
  7. Zero legacy blog meta dates (.post-meta / .entry-footer) on /about/*.
  8. All internal links on /about/* resolve to real files in public/, and
     about-hub.css rules (including dark mode) are present in the built CSS.

Usage: python3 scripts/about-check.py [--dir public/]
"""

import argparse
import functools
import glob
import http.server
import re
import socketserver
import sys
import threading
import urllib.parse
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
DEFAULT_PUBLIC = BASE_DIR / "public"

ABOUT_PAGES = [
    "about/index.html",
    "about/board-of-directors/index.html",
    "about/bylaws-and-policies/index.html",
    "about/mission/index.html",
    "about/privacy/index.html",
]

ABOUT_URLS = [
    "/about/",
    "/about/board-of-directors/",
    "/about/bylaws-and-policies/",
    "/about/mission/",
    "/about/privacy/",
]


def read_html(pub: Path, rel_path: str) -> str:
    p = pub / rel_path
    if not p.exists():
        return ""
    return p.read_text(encoding="utf-8", errors="replace")


def check_internal_links(pub: Path, rel_path: str, html: str, failures: list[str]) -> None:
    main_m = re.search(r"<main\b[^>]*>(.*?)</main>", html, re.DOTALL)
    body = main_m.group(1) if main_m else html
    hrefs = re.findall(r'href=(?:"([^"]+)"|\'([^\']+)\'|([^\s>]+))', body)
    for g1, g2, g3 in hrefs:
        href = g1 or g2 or g3
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        if href.startswith(("http://", "https://")):
            if href.startswith("https://svcaf.org/"):
                href = href[len("https://svcaf.org"):]
            else:
                continue
        if not href.startswith("/"):
            continue
        clean = urllib.parse.unquote(href.split("#", 1)[0].split("?", 1)[0])
        target = pub / clean.lstrip("/")
        if target.is_dir():
            target = target / "index.html"
        if not target.exists():
            failures.append(f"{rel_path}: broken internal link '{href}' (missing {target})")


def check_no_meta_leaks(rel_path: str, html: str, failures: list[str]) -> None:
    if re.search(r'class=["\']?[^"\'>]*\bpost-meta\b', html):
        failures.append(f"{rel_path}: legacy .post-meta block leaked (set hideMeta: true)")
    if re.search(r'class=["\']?[^"\'>]*\bentry-footer\b', html):
        failures.append(f"{rel_path}: legacy .entry-footer block leaked (set hideMeta: true on child pages)")
    for stale_date in ("May 23, 2015", "January 25, 2016"):
        if stale_date in html:
            failures.append(f"{rel_path}: stale legacy date '{stale_date}' found in rendered HTML")


def check_about_index(pub: Path, failures: list[str]) -> None:
    rel = "about/index.html"
    html = read_html(pub, rel)
    if not html:
        failures.append(f"Missing built page: {rel}")
        return

    check_no_meta_leaks(rel, html, failures)
    check_internal_links(pub, rel, html, failures)

    if "<p>About SVCAF</p>" in html:
        failures.append(f"{rel}: unformatted '<p>About SVCAF</p>' text still present")
    if "关于硅谷华人协会基金会" not in html:
        failures.append(f"{rel}: missing bilingual heading '关于硅谷华人协会基金会'")
    if not re.search(r"<h2\b[^>]*>[^<]*About SVCAF", html):
        failures.append(f"{rel}: missing formatted <h2> heading for 'About SVCAF'")
    if 'class="post-description"' not in html and "class=post-description" not in html:
        failures.append(f"{rel}: missing page description (.post-description)")

    # 501(c)(3) trust badge
    for token in ("April 2015", "501(c)(3)", "47-3798752", "San Jose, CA"):
        if token not in html:
            failures.append(f"{rel}: trust badge missing '{token}'")

    # 10+ Year Impact Timeline milestones
    for milestone in (
        "2015",
        "2017",
        "2018",
        "2020",
        "2024",
        "Ed Blum",
        "Catharine Baker",
        "2020 Census",
        "SFFA v. Harvard",
        "Louis D. Brandeis Center",
        "Voice of Asian Americans",
        "COVID-19",
        "10th Anniversary",
        "AI4Legislation",
        "/projects/public-safety/",
    ):
        if milestone not in html:
            failures.append(f"{rel}: 10-year impact timeline missing '{milestone}'")

    # Current Officers (2025-2026)
    for officer in (
        "Chunhua Liao",
        "Jeff Tang",
        "Bu He (Emily He)",
        "Jason Xu",
        "Cheney Gao",
        "December 1, 2024",
    ):
        if officer not in html:
            failures.append(f"{rel}: officers section missing '{officer}'")

    # Direct navigation links to subpages
    for sub in (
        "/about/mission/",
        "/about/board-of-directors/",
        "/about/bylaws-and-policies/",
        "/about/privacy/",
    ):
        if sub not in html:
            failures.append(f"{rel}: missing direct link to '{sub}'")


def check_board(pub: Path, failures: list[str]) -> None:
    rel = "about/board-of-directors/index.html"
    html = read_html(pub, rel)
    if not html:
        failures.append(f"Missing built page: {rel}")
        return

    check_no_meta_leaks(rel, html, failures)
    check_internal_links(pub, rel, html, failures)

    if 'class="post-description"' not in html and "class=post-description" not in html:
        failures.append(f"{rel}: missing description (.post-description)")

    for member in (
        "Chunhua Liao",
        "Jason Xu",
        "Bu He",
        "Jeff Tang",
        "Quan He",
        "Tony Guan",
        "Tony Xu",
        "Cheney Gao",
        "Jenny Yuan",
    ):
        if member not in html:
            failures.append(f"{rel}: missing board member '{member}'")

    for role in ("President", "Vice President", "Secretary", "Treasurer"):
        if role not in html:
            failures.append(f"{rel}: missing officer role annotation '{role}'")

    if "about-board-grid" not in html:
        failures.append(f"{rel}: missing responsive board card grid (.about-board-grid)")
    if "mailto:info@svcaf.org" not in html:
        failures.append(f"{rel}: missing board contact email mailto:info@svcaf.org")
    if "discord.gg/9eNxw3HYYJ" not in html:
        failures.append(f"{rel}: missing Discord contact link")
    if "advisory" not in html.lower():
        failures.append(f"{rel}: missing note regarding historical advisory records under review")


def check_governance(pub: Path, failures: list[str]) -> None:
    rel = "about/bylaws-and-policies/index.html"
    html = read_html(pub, rel)
    if not html:
        failures.append(f"Missing built page: {rel}")
        return

    check_no_meta_leaks(rel, html, failures)
    check_internal_links(pub, rel, html, failures)

    if "Governance, Bylaws" not in html or "Transparency" not in html:
        failures.append(f"{rel}: missing updated title 'Governance, Bylaws & Transparency'")
    if 'class="post-description"' not in html and "class=post-description" not in html:
        failures.append(f"{rel}: missing description (.post-description)")

    # 501(c)(3) legal & tax-exempt metadata
    for token in (
        "Silicon Valley Chinese Association Foundation",
        "47-3798752",
        "April 2015",
        "1631 N 1st St, Ste 100, San Jose, CA 95112",
    ):
        if token not in html:
            failures.append(f"{rel}: missing 501(c)(3) detail '{token}'")

    # Required external verification tools
    for url in (
        "https://projects.propublica.org/nonprofits/organizations/473798752",
        "https://apps.irs.gov/app/eos/",
    ):
        if url not in html:
            failures.append(f"{rel}: missing public verification link '{url}'")

    # Governance PDFs & Annual/Gala Archive
    for asset in (
        "/wp-content/uploads/2018/09/SVCA-Foundation-Bylaw-version-3.pdf",
        "/wp-content/uploads/2016/01/SVCA-Foundation-Conflict-of-Interest-Policy.pdf",
        "/files/svcaf-2016-new-year-party-presentation.pdf",
        "/wp-content/uploads/2017/02/SVCA-Foundation-Annual-Gala-2017.pdf",
        "/posts/svcaf2019galareport/",
        "/posts/lunar-new-year-party-2024/",
        "/about/privacy/",
    ):
        if asset not in html:
            failures.append(f"{rel}: missing expected report/policy link '{asset}'")

    pdf_cards = re.findall(r'class=["\']?[^"\'>]*\bpdf-download-card\b', html)
    if len(pdf_cards) < 4:
        failures.append(f"{rel}: expected >=4 .pdf-download-card items (2 bylaws + >=2 gala PDFs), found {len(pdf_cards)}")

    if re.search(r'<div\s+class=["\']?toc["\']?\b', html):
        failures.append(f"{rel}: utility page should not render .toc (breaks longform-check.py)")


def check_mission(pub: Path, failures: list[str]) -> None:
    rel = "about/mission/index.html"
    html = read_html(pub, rel)
    if not html:
        failures.append(f"Missing built page: {rel}")
        return

    check_no_meta_leaks(rel, html, failures)
    check_internal_links(pub, rel, html, failures)

    if "<p>Our Mission</p>" in html:
        failures.append(f"{rel}: unformatted '<p>Our Mission</p>' heading still present")
    if "<ol start=3>" in html or '<ol start="3">' in html:
        failures.append(f"{rel}: broken Chinese mission ordered list (<ol start=3>) still present")
    for snippet in (
        "providing education to Chinese communities on legal and political systems",
        "encouraging active civic engagement and political participation",
        "promoting recognition of Chinese communities",
        "促进华人社区对美国及加州政治法律系统的深入了解",
        "鼓励与倡导华人积极参与各级社区事务",
        "宣传华裔对美国社会的贡献，提升华人形象",
    ):
        if snippet not in html:
            failures.append(f"{rel}: mission text missing required snippet '{snippet}'")


def check_privacy(pub: Path, failures: list[str]) -> None:
    rel = "about/privacy/index.html"
    html = read_html(pub, rel)
    if not html:
        failures.append(f"Missing built page: {rel}")
        return

    check_no_meta_leaks(rel, html, failures)
    check_internal_links(pub, rel, html, failures)

    lower = html.lower()
    for term in ("github pages", "static", "track", "donor", "info@svcaf.org", "discord"):
        if term not in lower:
            failures.append(f"{rel}: privacy policy missing expected topic '{term}'")


def check_spelling_consistency(pub: Path, failures: list[str]) -> None:
    for rel in ABOUT_PAGES:
        html = read_html(pub, rel)
        if "Cheny Gao" in html:
            failures.append(f"{rel}: inconsistent spelling 'Cheny Gao' found (must be 'Cheney Gao')")


def check_css(pub: Path, failures: list[str]) -> None:
    css_files = sorted(glob.glob(str(pub / "assets" / "css" / "stylesheet*.css")))
    if not css_files:
        failures.append("No built stylesheet found under public/assets/css/stylesheet*.css")
        return
    css = "\n".join(Path(f).read_text(encoding="utf-8", errors="replace") for f in css_files)
    for selector in (
        ".about-trust-banner",
        ".about-timeline",
        ".about-board-grid",
        ".about-transparency-grid",
    ):
        if selector not in css:
            failures.append(f"Built CSS missing required class: {selector}")
    if '[data-theme="dark"]' not in css and "[data-theme=dark]" not in css:
        failures.append("Built CSS missing dark mode styles")


def check_http_200(pub: Path, failures: list[str]) -> None:
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            pass

    handler = functools.partial(QuietHandler, directory=str(pub))
    with socketserver.TCPServer(("127.0.0.1", 0), handler) as httpd:
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            for url_path in ABOUT_URLS:
                url = f"http://127.0.0.1:{port}{url_path}"
                try:
                    with urllib.request.urlopen(url, timeout=5) as resp:
                        if resp.status != 200:
                            failures.append(f"HTTP {resp.status} for {url_path} (expected 200)")
                except Exception as exc:
                    failures.append(f"HTTP request failed for {url_path}: {exc}")
        finally:
            httpd.shutdown()


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify SVCAF About & 501(c)(3) Transparency Hub.")
    parser.add_argument("--dir", default=str(DEFAULT_PUBLIC), help="Path to built Hugo public/ directory")
    args = parser.parse_args()

    pub = Path(args.dir)
    if not pub.exists():
        print(f"ERROR: {pub} does not exist. Run Hugo build first.", file=sys.stderr)
        return 2

    failures: list[str] = []
    check_about_index(pub, failures)
    check_board(pub, failures)
    check_governance(pub, failures)
    check_mission(pub, failures)
    check_privacy(pub, failures)
    check_spelling_consistency(pub, failures)
    check_css(pub, failures)
    check_http_200(pub, failures)

    if failures:
        print(f"FAIL: {len(failures)} About & Transparency Hub check(s) failed:")
        for f in failures:
            print(f"  - {f}")
        return 1

    print("PASS: All About & 501(c)(3) Transparency Hub checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
