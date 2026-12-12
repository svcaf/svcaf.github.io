#!/usr/bin/env python3
"""
SVCAF Bilingual Language Filter & Evergreen Contact Page Verification (Issue #10)

Verifies built Hugo output in public/ and source content/ against Issue #10 criteria:
  1. Accessible .lang-filter-bar on /posts/ (and paginated /posts/page/N/) with
     All · 全部, English · 英文, and 中文 · Chinese buttons (>=44px tap targets,
     aria-pressed, live count status).
  2. Automatic Hugo-template language classification on every post card:
     data-lang in {en, zh, bilingual} with matching .lang-badge (EN, 中文, 中/EN),
     all 3 classifications represented across /posts/, and spot-checks on known posts.
  3. Lightweight vanilla JS inside /posts/ supporting ?lang=zh and ?lang=en URL params.
  4. Bilingual Simplified Chinese + English /contact/ page preserving email, Discord,
     X, Facebook, YouTube, San Jose address, and 501(c)(3) EIN 47-3798752 without
     leaking .post-meta or TOC.
  5. Calm navy/slate/teal CSS (no red/crimson accents in bilingual-filter.css),
     light & dark mode rules, and >=44px tap targets.
  6. Zero raw <script> tags in content/**/*.md.

Usage:
  python3 scripts/bilingual-check.py [--dir public/]
"""

import argparse
import glob
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
DEFAULT_PUBLIC = BASE_DIR / "public"
CONTENT_DIR = BASE_DIR / "content"
CSS_SOURCE = BASE_DIR / "assets" / "css" / "extended" / "bilingual-filter.css"

VALID_LANGS = {"en", "zh", "bilingual"}
EXPECTED_BADGE_TEXT = {
    "en": "EN",
    "zh": "中文",
    "bilingual": "中/EN",
}

FORBIDDEN_RED_TOKENS = (
    "#b22234",
    "#961b2a",
    "#8f1b29",
    "#dc2626",
    "#ef4444",
    "#f27482",
    "crimson",
)


class PostsListParser(HTMLParser):
    """Parse /posts/ HTML for language filter bar, buttons, cards, and badges."""

    def __init__(self) -> None:
        super().__init__()
        self.has_filter_bar = False
        self.filter_buttons: dict[str, dict] = {}
        self.has_status = False
        self.status_aria_live = ""
        self.cards: list[dict] = []

        self._cur_btn_key: str | None = None
        self._cur_btn_text: list[str] = []
        self._in_article = False
        self._cur_card: dict | None = None
        self._in_badge = False
        self._badge_text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = dict(attrs)
        cls = set((attr.get("class") or "").split())

        if "lang-filter-bar" in cls:
            self.has_filter_bar = True

        if tag == "button" and "data-lang-filter" in attr:
            key = (attr.get("data-lang-filter") or "").strip()
            self._cur_btn_key = key
            self._cur_btn_text = []
            self.filter_buttons[key] = {
                "type": attr.get("type") or "",
                "aria-pressed": attr.get("aria-pressed"),
                "classes": cls,
                "text": "",
            }

        if "lang-filter-status" in cls:
            self.has_status = True
            self.status_aria_live = attr.get("aria-live") or ""

        if tag == "article" and ("post-entry" in cls or "first-entry" in cls):
            self._in_article = True
            self._cur_card = {
                "data-lang": attr.get("data-lang"),
                "badge": None,
                "href": "",
            }

        if self._in_article and self._cur_card is not None:
            if "lang-badge" in cls:
                self._in_badge = True
                self._badge_text = []
            if tag == "a" and "entry-link" in cls:
                self._cur_card["href"] = attr.get("href") or ""

    def handle_data(self, data: str) -> None:
        if self._cur_btn_key is not None:
            self._cur_btn_text.append(data)
        if self._in_badge:
            self._badge_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "button" and self._cur_btn_key is not None:
            self.filter_buttons[self._cur_btn_key]["text"] = "".join(self._cur_btn_text).strip()
            self._cur_btn_key = None
            self._cur_btn_text = []

        if self._in_badge and tag == "span":
            if self._cur_card is not None:
                self._cur_card["badge"] = "".join(self._badge_text).strip()
            self._in_badge = False
            self._badge_text = []

        if tag == "article" and self._in_article:
            if self._cur_card is not None:
                self.cards.append(self._cur_card)
            self._in_article = False
            self._cur_card = None


def load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def load_built_css(pub: Path) -> str:
    css_files = sorted(glob.glob(str(pub / "assets" / "css" / "*.css")))
    return "\n".join(load_text(Path(f)) for f in css_files)


def check_posts_pages(pub: Path) -> list[str]:
    failures: list[str] = []
    posts_index = pub / "posts" / "index.html"
    if not posts_index.is_file():
        return [f"Missing built posts page: {posts_index}"]

    page_files = [posts_index]
    for page_num in (2, 3, 4, 5):
        pf = pub / "posts" / "page" / str(page_num) / "index.html"
        if pf.is_file():
            page_files.append(pf)

    lang_totals = {"en": 0, "zh": 0, "bilingual": 0}
    seen_slugs: dict[str, str] = {}

    for pf in page_files:
        rel = pf.relative_to(pub)
        html = load_text(pf)
        parser = PostsListParser()
        parser.feed(html)

        # Filter bar checks
        if not parser.has_filter_bar:
            failures.append(f"{rel}: missing .lang-filter-bar container")
        for key, expected_tokens in (
            ("all", ("All", "全部")),
            ("en", ("English", "英文")),
            ("zh", ("中文", "Chinese")),
        ):
            btn = parser.filter_buttons.get(key)
            if not btn:
                failures.append(f"{rel}: missing filter button data-lang-filter='{key}'")
            else:
                if btn["type"] != "button":
                    failures.append(f"{rel}: filter button '{key}' missing type='button'")
                expected_pressed = "true" if key == "all" else "false"
                if btn["aria-pressed"] != expected_pressed:
                    failures.append(
                        f"{rel}: filter button '{key}' expected aria-pressed='{expected_pressed}', got {btn['aria-pressed']!r}"
                    )
                for tok in expected_tokens:
                    if tok not in btn["text"]:
                        failures.append(f"{rel}: filter button '{key}' missing label token '{tok}' (got {btn['text']!r})")

        if not parser.has_status:
            failures.append(f"{rel}: missing .lang-filter-status live count element")
        elif parser.status_aria_live != "polite":
            failures.append(f"{rel}: .lang-filter-status missing aria-live='polite'")

        # Inline JS handler for ?lang= query param
        if "URLSearchParams" not in html or "data-lang-filter" not in html:
            failures.append(f"{rel}: missing vanilla JS handler for ?lang= filtering")
        if not re.search(r"""get\(\s*['"]lang['"]\s*\)""", html):
            failures.append(f"{rel}: JS filter script does not read ?lang= query parameter")

        # Post cards classification and badges
        if not parser.cards:
            failures.append(f"{rel}: found 0 post cards")
        for idx, card in enumerate(parser.cards, 1):
            dlang = card["data-lang"]
            badge = card["badge"]
            href = card["href"]
            if dlang not in VALID_LANGS:
                failures.append(f"{rel}: card #{idx} ({href}) missing valid data-lang (got {dlang!r})")
                continue
            lang_totals[dlang] += 1
            seen_slugs[href] = dlang
            expected_badge = EXPECTED_BADGE_TEXT[dlang]
            if badge != expected_badge:
                failures.append(
                    f"{rel}: card #{idx} ({href}) data-lang='{dlang}' expected .lang-badge '{expected_badge}', got {badge!r}"
                )

    # Confirm all 3 classes actually occur across the archive (catches broken Hugo regex)
    for lang_key in ("en", "zh", "bilingual"):
        if lang_totals[lang_key] < 1:
            failures.append(
                f"Across /posts/ pages, 0 cards classified as '{lang_key}' (totals: {lang_totals}) — check Hugo findRE syntax"
            )

    # Spot-check known posts for classification accuracy
    expected_spot_checks = {
        "/posts/actions4liang/": "bilingual",
        "/posts/openclaw-seminar-ai-workflows-for-civic-engagement-tony-guan-april-4-2026/": "en",
        "/posts/svcaf-board-2023-new-year-meeting/": "zh",
    }
    for slug_suffix, expected_lang in expected_spot_checks.items():
        matched = [lang for href, lang in seen_slugs.items() if href.endswith(slug_suffix)]
        if not matched:
            failures.append(f"Spot-check post not found in /posts/ listings: {slug_suffix}")
        elif matched[0] != expected_lang:
            failures.append(
                f"Spot-check post {slug_suffix} expected data-lang='{expected_lang}', got '{matched[0]}'"
            )

    return failures


def check_contact_page(pub: Path) -> list[str]:
    failures: list[str] = []
    contact_path = pub / "contact" / "index.html"
    if not contact_path.is_file():
        return [f"Missing built contact page: {contact_path}"]

    html = load_text(contact_path)
    article_match = re.search(r"<article\b[^>]*>(.*?)</article>", html, re.S)
    article_html = article_match.group(1) if article_match else html
    plain = re.sub(r"<[^>]+>", " ", article_html)

    han_chars = re.findall(r"[\u4e00-\u9fff]", plain)
    if len(han_chars) < 40:
        failures.append(f"/contact/ has too few Chinese characters ({len(han_chars)}, expected >= 40)")

    for token in ("联系我们", "Contact Us"):
        if token not in article_html:
            failures.append(f"/contact/ missing bilingual label: '{token}'")

    # Preserve all existing English details & links
    required_preserved = (
        "mailto:info@svcaf.org",
        "info@svcaf.org",
        "https://discord.gg/9eNxw3HYYJ",
        "discord.gg/9eNxw3HYYJ",
        "https://x.com/svcaf_official",
        "https://www.facebook.com/svcafoundation",
        "https://www.youtube.com/@svca6924",
        "1631 N 1st St, Ste 100, San Jose, CA 95112",
        "47-3798752",
        "501(c)(3)",
        "Silicon Valley Chinese Association Foundation",
    )
    for req in required_preserved:
        if req not in article_html:
            failures.append(f"/contact/ missing preserved required detail: '{req}'")

    # Must not leak post-meta, legacy date, or TOC
    if re.search(r'class=["\']?[^"\'>]*\bpost-meta\b', html):
        failures.append("/contact/ should not render .post-meta")
    if "May 5, 2015" in html:
        failures.append("/contact/ should not render legacy 'May 5, 2015' date")
    if re.search(r'<div\s+class=["\']?toc["\']?', html):
        failures.append("/contact/ should not render .toc block")

    return failures


def check_css(pub: Path) -> list[str]:
    failures: list[str] = []

    if not CSS_SOURCE.is_file():
        failures.append(f"Missing CSS source file: {CSS_SOURCE}")
    else:
        src = load_text(CSS_SOURCE)
        src_lower = src.lower()
        for bad in FORBIDDEN_RED_TOKENS:
            if bad in src_lower:
                failures.append(f"bilingual-filter.css contains disallowed red/crimson token '{bad}' (use calm navy/slate/teal)")
        if "data-theme" not in src:
            failures.append("bilingual-filter.css missing dark mode ([data-theme='dark']) rules")

    built_css = load_built_css(pub)
    for selector in (".lang-filter-bar", ".lang-filter-btn", ".lang-badge"):
        if selector not in built_css:
            failures.append(f"Built CSS missing selector: {selector}")

    btn_rules = re.findall(r"\.lang-filter-btn\{([^}]*)\}", built_css)
    combined_btn = ";".join(btn_rules)
    if "min-height:44px" not in combined_btn:
        failures.append(".lang-filter-btn missing min-height:44px touch target in built CSS")

    return failures


def check_no_raw_scripts_in_content() -> list[str]:
    failures: list[str] = []
    if not CONTENT_DIR.is_dir():
        return failures
    for md in sorted(CONTENT_DIR.rglob("*.md")):
        text = load_text(md)
        if re.search(r"<script\b", text, re.I):
            failures.append(f"Raw <script> tag found in {md.relative_to(BASE_DIR)} (scripts belong in layouts/, not content/)")
    return failures


def run_checks(pub: Path) -> list[str]:
    failures: list[str] = []
    failures.extend(check_posts_pages(pub))
    failures.extend(check_contact_page(pub))
    failures.extend(check_css(pub))
    failures.extend(check_no_raw_scripts_in_content())
    return failures


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", default=str(DEFAULT_PUBLIC))
    args = parser.parse_args()

    pub = Path(args.dir)
    if not pub.is_dir():
        print(f"ERROR: {pub} does not exist. Run hugo --minify first.", file=sys.stderr)
        sys.exit(2)

    failures = run_checks(pub)
    if failures:
        print(f"FAIL: {len(failures)} bilingual check(s) failed:")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)

    print("PASS: All bilingual language filter, badge, CSS, and /contact/ checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
