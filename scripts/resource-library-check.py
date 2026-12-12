#!/usr/bin/env python3
"""
SVCAF Unified Resource Library & Program Pillar Verification Suite (Issue #15)

Verifies source files in content/ and built Hugo output in public/ (plus live
HTTP 200 serving via an ephemeral local server) against Issue #15 criteria:
  1. Legacy content/pages/education.md is deleted and both /programs/education/
     and /education/ emit valid meta-refresh redirects to /programs/educate/.
  2. All 3 program pillars (educate, engage, recognize) set hideMeta: true and
     emit zero .post-meta blocks in built HTML.
  3. All 28 curated bilingual guides from legacy education.md + the GitHub
     open-source mirror (https://github.com/svcaf/Education-Articles) appear on
     /programs/educate/ with fixed canonical URLs (zero broken/redirect legacy
     links and no duplicate CA Minor Consent entry).
  4. Flagship assets are prominently surfaced:
     - /programs/engage/: Public Safety Special Project (/projects/public-safety/)
       under Current Initiatives, and SVCAF U.S. Supreme Court Amicus Brief
       (/pages/harvard-amicus-brief-filed-by-svcaf/) under SFFA v. Harvard.
     - /programs/recognize/: The Voice of Asian Americans Scholarship ($2,000)
       (/pages/the-voice-of-asian-americans-scholarship/) alongside the Voice
       of Chinese Americans Award.
  5. Clean resource-library.css styling is compiled into built CSS with calm
     navy/slate/teal palette (Issue #35 — zero red/crimson tones), dark mode
     support, >=44px touch targets, and mobile overflow safeguards.
  6. Zero broken internal links or missing in-page anchors across all 3 program
     pages, and HTTP 200 live serving on all program pages, redirects, and
     flagship target pages.

Usage: python3 scripts/resource-library-check.py [--dir public/]
"""

from __future__ import annotations

import argparse
import glob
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
CSS_FILE = BASE_DIR / "assets" / "css" / "extended" / "resource-library.css"
DEFAULT_PUBLIC = BASE_DIR / "public"

PROGRAM_PILLARS = ["educate", "engage", "recognize"]

# All 28 curated guides from legacy content/pages/education.md (with fixed canonical paths)
# plus the GitHub open-source mirror.
REQUIRED_EDUCATE_TARGETS = [
    # AI4Legislation Research & APIs (5)
    "/pages/comprehensive-api-resources-for-ai-driven-legislative-analysis/",
    "/pages/the-landscape-of-law-evaluation/",
    "/pages/ai-for-automated-ballot-filling/",
    "/pages/ai-driven-voter-mimicry/",
    "/pages/designing-next-generation-constitutions/",
    # General Law / 普法话题 (9)
    "/posts/知道你的权力-当遭遇执法人员时中英文对照/",
    "/pages/加州枪支安全证书学习手册的中英文对照版本-v/",
    "/pages/posse-comitatus-act/",
    "/pages/chinese-exclusion-act/",
    "/pages/the-roots-of-our-partisan-divide/",
    "/posts/ca-political-donations/",
    "/posts/foreign-nationals/",
    "/wp-content/uploads/2020/08/CA-Ballot-Initiative-Final-En-CN-Bilingual.pdf",
    "/posts/california-minor-consent-and-confidentiality-laws/",
    # Voter Education / 选民教育 (4)
    "/pages/fate-of-ballot-measures-often-depends-on-the-wording/",
    "/posts/aca-5-is-a-wolf-in-sheeps-clothing/",
    "/posts/proposition-209-how-californias-battle-over-affirmative-action-exposed-deep-flaws-with-direct-democracy/",
    "/posts/california-election-integrity-in-jeopardy-with-vote-by-mail-ballots-to-every-voter/",
    # Non-Profit & 501(c)(3) Guides / 非盈利组织指南 (6)
    "/files/svcaf-501c3-explainer.pdf",
    "/posts/通过雇主把义工小时换钱捐非盈利组织/",
    "tinyurl.com/howto501c3",
    "/pages/yes-you-can-and-should-nonprofit-advocacy-as-a-core-competency/",
    "/pages/non-profit-organizations-can-lobby/",
    "/pages/benefits-of-filing-the-501h-election/",
    # Career & Public Forums (4 from legacy education.md)
    "/pages/becoming-warren-buffett-2017-hbo-documentary-films/",
    "/files/buffett-uf-lecture-1998.pdf",
    "/posts/jason-lu/",
    "https://mp.weixin.qq.com/s/rm9US1bQ8cqb4HrOkTKfZA",
    # Open-source mirror
    "https://github.com/svcaf/Education-Articles",
]

# Legacy broken or redirect URLs that must NOT be linked on /programs/educate/
FORBIDDEN_EDUCATE_URLS = [
    "/posts/aca-5-一只披着羊皮的狼/",
    "/pages/jason-lu/",
    "/posts/《知道你的权力-当遭遇执法人员时》中英文对照/",
    "/pages/加州《枪支安全证书学习手册》的中英文对照版本-v/",
]

# Red/crimson tokens forbidden in resource-library.css per Issue #35
FORBIDDEN_RED_PATTERNS = [
    re.compile(r"#b22234", re.I),
    re.compile(r"#961b2a", re.I),
    re.compile(r"#dc2626", re.I),
    re.compile(r"#ef4444", re.I),
    re.compile(r"#f87171", re.I),
    re.compile(r"#f27482", re.I),
    re.compile(r"\bcrimson\b", re.I),
]


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        return


class _ReuseTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True


def load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def extract_hrefs(html: str) -> list[str]:
    hrefs: list[str] = []
    for m in re.finditer(r'\bhref=(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))', html):
        href = m.group(1) or m.group(2) or m.group(3) or ""
        if href:
            hrefs.append(href)
    return hrefs


def extract_ids(html: str) -> set[str]:
    ids: set[str] = set()
    for m in re.finditer(r'\bid=(?:"([^"]+)"|\'([^\']+)\'|([^\s>]+))', html):
        val = m.group(1) or m.group(2) or m.group(3)
        if val:
            ids.add(val)
    return ids


def resolve_internal_href(pub: Path, href: str) -> bool:
    path_only = href.split("#", 1)[0].split("?", 1)[0]
    decoded = unquote(path_only).lstrip("/")
    if not decoded:
        return (pub / "index.html").is_file()
    candidate = pub / decoded
    if candidate.is_file() or (candidate / "index.html").is_file():
        return True
    raw_candidate = pub / path_only.lstrip("/")
    return raw_candidate.is_file() or (raw_candidate / "index.html").is_file()


def html_contains_target(html: str, target: str) -> bool:
    if target in html:
        return True
    if target.startswith("/"):
        encoded = quote(target, safe="/")
        if encoded in html or encoded.lower() in html.lower():
            return True
    return False


def check_sources_and_meta(pub: Path, errors: list[str]) -> None:
    legacy_edu = CONTENT_DIR / "pages" / "education.md"
    if legacy_edu.exists():
        errors.append("Legacy duplicate file content/pages/education.md still exists (must be merged and deleted)")

    for pillar in PROGRAM_PILLARS:
        md_path = CONTENT_DIR / "programs" / f"{pillar}.md"
        if not md_path.is_file():
            errors.append(f"Missing program pillar source: content/programs/{pillar}.md")
            continue
        md_text = load_text(md_path)
        fm_match = re.match(r"^---\n(.*?)\n---", md_text, re.DOTALL)
        if not fm_match or not re.search(r"^\s*hideMeta:\s*true\s*$", fm_match.group(1), re.MULTILINE):
            errors.append(f"content/programs/{pillar}.md missing 'hideMeta: true' in frontmatter")

        html_path = pub / "programs" / pillar / "index.html"
        if not html_path.is_file():
            errors.append(f"Missing built page: public/programs/{pillar}/index.html")
            continue
        html = load_text(html_path)
        if re.search(r'class=["\']?[^"\'>]*\bpost-meta\b', html):
            errors.append(f"public/programs/{pillar}/index.html still renders .post-meta block")


def check_redirects(pub: Path, errors: list[str]) -> None:
    for alias in ("/programs/education/", "/education/"):
        rel = alias.strip("/")
        html_path = pub / rel / "index.html"
        if not html_path.is_file():
            errors.append(f"Missing alias redirect page: public/{rel}/index.html")
            continue
        html = load_text(html_path)
        if not re.search(r"http-equiv=[\"']?refresh[\"']?", html, re.IGNORECASE):
            errors.append(f"public/{rel}/index.html is not a meta-refresh redirect to /programs/educate/")
            continue
        m = re.search(r"url=([^\"'>\s]+)", html, re.IGNORECASE)
        if not m or not unquote(m.group(1)).endswith("/programs/educate/"):
            errors.append(f"Alias {alias} does not redirect to /programs/educate/ (found: {m.group(1) if m else 'none'})")


def extract_post_content(html: str) -> str:
    m = re.search(
        r'<div\s+class=["\']?post-content["\']?[^>]*>(.*?)</div>\s*<footer',
        html,
        re.DOTALL | re.IGNORECASE,
    )
    if m:
        return m.group(1)
    m2 = re.search(r"<article[^>]*>(.*?)</article>", html, re.DOTALL | re.IGNORECASE)
    return m2.group(1) if m2 else html


def check_educate_library(pub: Path, errors: list[str]) -> None:
    educate_path = pub / "programs" / "educate" / "index.html"
    if not educate_path.is_file():
        errors.append("Missing public/programs/educate/index.html")
        return
    html = load_text(educate_path)
    body = extract_post_content(html)

    for target in REQUIRED_EDUCATE_TARGETS:
        if not html_contains_target(body, target):
            errors.append(f"/programs/educate/ missing required resource target: {target}")

    for bad in FORBIDDEN_EDUCATE_URLS:
        if html_contains_target(body, bad):
            errors.append(f"/programs/educate/ still references legacy broken/redirect URL: {bad}")

    # Consolidate CA Minor Consent so it is not duplicated
    minor_count = len(re.findall(r"/posts/california-minor-consent-and-confidentiality-laws/", body))
    if minor_count != 1:
        errors.append(
            f"/programs/educate/ expected exactly 1 link to /posts/california-minor-consent-and-confidentiality-laws/, found {minor_count}"
        )

    # Quick-jump category pills & mirror callout
    if "rl-jump-nav" not in body or "rl-pill" not in body:
        errors.append("/programs/educate/ missing quick-jump category pill bar (.rl-jump-nav / .rl-pill)")
    if "rl-mirror-callout" not in body:
        errors.append("/programs/educate/ missing GitHub open-source mirror callout (.rl-mirror-callout)")

    # Verify all in-page jump anchors resolve to real IDs
    ids = extract_ids(html)
    for href in extract_hrefs(body):
        if href.startswith("#") and len(href) > 1:
            anchor = unquote(href[1:])
            if anchor not in ids:
                errors.append(f"/programs/educate/ has broken in-page anchor link: {href}")


def check_engage_and_recognize(pub: Path, errors: list[str]) -> None:
    # Engage: Public Safety Special Project under Current Initiatives + Amicus Brief under SFFA v. Harvard
    engage_path = pub / "programs" / "engage" / "index.html"
    if not engage_path.is_file():
        errors.append("Missing public/programs/engage/index.html")
    else:
        html = load_text(engage_path)
        body = extract_post_content(html)

        if "/projects/public-safety/" not in body:
            errors.append("/programs/engage/ missing link to Public Safety Special Project (/projects/public-safety/)")
        else:
            # Confirm Public Safety appears under Current Initiatives (before Past Efforts)
            idx_ps = body.find("/projects/public-safety/")
            idx_past = body.find("Past Efforts")
            if idx_past != -1 and idx_ps > idx_past:
                errors.append("/programs/engage/ must feature /projects/public-safety/ under Current Initiatives (before Past Efforts)")

        if "/pages/harvard-amicus-brief-filed-by-svcaf/" not in body:
            errors.append("/programs/engage/ missing link to SVCAF U.S. Supreme Court Amicus Brief (/pages/harvard-amicus-brief-filed-by-svcaf/)")
        if "Amicus Brief" not in body:
            errors.append("/programs/engage/ missing 'Amicus Brief' callout/label")

    # Recognize: The Voice of Asian Americans Scholarship ($2,000)
    recognize_path = pub / "programs" / "recognize" / "index.html"
    if not recognize_path.is_file():
        errors.append("Missing public/programs/recognize/index.html")
    else:
        html = load_text(recognize_path)
        body = extract_post_content(html)

        if "/pages/the-voice-of-asian-americans-scholarship/" not in body:
            errors.append("/programs/recognize/ missing link to The Voice of Asian Americans Scholarship (/pages/the-voice-of-asian-americans-scholarship/)")
        if "$2,000" not in body:
            errors.append("/programs/recognize/ missing '$2,000' scholarship highlight")
        if "/posts/svcaf-accepts-nominations-for-the-voice-of-chinese-americans-award/" not in body:
            errors.append("/programs/recognize/ missing Voice of Chinese Americans Award nomination link")


def check_internal_links_all_pillars(pub: Path, errors: list[str]) -> None:
    for pillar in PROGRAM_PILLARS:
        rel = f"programs/{pillar}/index.html"
        p = pub / rel
        if not p.is_file():
            continue
        html = load_text(p)
        for href in extract_hrefs(html):
            if href.startswith("https://svcaf.org/"):
                href = href[len("https://svcaf.org"):]
            if not href.startswith("/") or href.startswith("//"):
                continue
            if not resolve_internal_href(pub, href):
                errors.append(f"Broken internal link in public/{rel}: {href}")


def check_css(pub: Path, errors: list[str]) -> None:
    if not CSS_FILE.is_file():
        errors.append("Missing assets/css/extended/resource-library.css")
    else:
        src_css = load_text(CSS_FILE)
        for pat in FORBIDDEN_RED_PATTERNS:
            if pat.search(src_css):
                errors.append(
                    f"assets/css/extended/resource-library.css contains forbidden red/crimson token matching {pat.pattern!r} (Issue #35 requires calm navy/slate/teal)"
                )
        for token in ("#1B365D", "#334155", "#0F766E"):
            if token.lower() not in src_css.lower():
                errors.append(f"assets/css/extended/resource-library.css missing calm palette token {token}")

    css_files = sorted(glob.glob(str(pub / "assets" / "css" / "*.css")))
    built_css = "\n".join(load_text(Path(f)) for f in css_files)
    for selector in (".rl-jump-nav", ".rl-pill", ".rl-spotlight", ".rl-mirror-callout", "data-theme"):
        if selector not in built_css:
            errors.append(f"Built CSS missing expected resource-library selector/token: {selector}")
    if "min-height:44px" not in built_css and "min-height: 44px" not in built_css:
        errors.append("Built CSS missing >=44px touch target rule (min-height: 44px)")


def check_live_http(pub: Path, errors: list[str]) -> None:
    handler = lambda *args, **kwargs: _QuietHandler(*args, directory=str(pub), **kwargs)
    with _ReuseTCPServer(("127.0.0.1", 0), handler) as httpd:
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            urls = [
                "/programs/educate/",
                "/programs/engage/",
                "/programs/recognize/",
                "/programs/education/",
                "/education/",
                "/projects/public-safety/",
                "/pages/harvard-amicus-brief-filed-by-svcaf/",
                "/pages/the-voice-of-asian-americans-scholarship/",
                "/posts/aca-5-is-a-wolf-in-sheeps-clothing/",
                "/posts/jason-lu/",
                "/posts/知道你的权力-当遭遇执法人员时中英文对照/",
                "/pages/加州枪支安全证书学习手册的中英文对照版本-v/",
                "/files/svcaf-501c3-explainer.pdf",
                "/files/buffett-uf-lecture-1998.pdf",
                "/wp-content/uploads/2020/08/CA-Ballot-Initiative-Final-En-CN-Bilingual.pdf",
            ]
            for path in urls:
                encoded = quote(path, safe="/")
                url = f"http://127.0.0.1:{port}{encoded}"
                try:
                    with urllib.request.urlopen(url, timeout=5) as resp:
                        resp.read()
                        if resp.status != 200:
                            errors.append(f"HTTP {resp.status} for {path}")
                except urllib.error.HTTPError as exc:
                    errors.append(f"HTTP {exc.code} for {path}")
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"HTTP check error for {path}: {exc}")
        finally:
            httpd.shutdown()


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Issue #15 unified resource library & flagship program assets.")
    parser.add_argument("--dir", default=str(DEFAULT_PUBLIC), help="Built Hugo public directory")
    args = parser.parse_args()

    pub = Path(args.dir)
    if not pub.is_dir():
        print(f"ERROR: {pub} does not exist. Run Hugo build first.", file=sys.stderr)
        return 2

    errors: list[str] = []
    check_sources_and_meta(pub, errors)
    check_redirects(pub, errors)
    check_educate_library(pub, errors)
    check_engage_and_recognize(pub, errors)
    check_internal_links_all_pillars(pub, errors)
    check_css(pub, errors)
    check_live_http(pub, errors)

    if errors:
        print(f"FAIL: {len(errors)} Issue #15 check(s) failed:")
        for err in errors:
            print(f"  - {err}")
        return 1

    print("PASS: All Issue #15 unified resource library, flagship asset, redirect, CSS, and link checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
