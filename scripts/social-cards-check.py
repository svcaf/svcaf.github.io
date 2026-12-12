#!/usr/bin/env python3
"""
SVCAF Social Cards, Thumbnails, Share Bar & Copybox Verification Script (Issue #8).

Verifies rendered HTML in public/ for:
  1. Branded 1200x630 PNG default OG image at public/images/og-default.png
  2. Valid, non-duplicate og:title, og:description, og:image, twitter:card
     (summary_large_image), and twitter:image across all non-redirect pages
  3. Automatic local-image OG/Twitter fallback on posts without cover.image
  4. Visual post card thumbnails (<figure class="entry-cover">) on / and /posts/
  5. Zero-tracker .post-share-bar on every single post page
  6. Working .copybox / .copybox-btn widgets on actions4liang
  7. No raw <script>, <iframe>, or <form> tags in content/

Usage:
  python3 scripts/social-cards-check.py --dir public/
"""

import argparse
import re
import struct
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlparse


BASE_DIR = Path(__file__).parent.parent
CONTENT_DIR = BASE_DIR / "content"

TOP_4_EXPECTED_COVERS = {
    "posts/actions4liang/index.html": "/wp-content/uploads/2026/12/Liang-1.png",
    "posts/openclaw-seminar-ai-workflows-for-civic-engagement-tony-guan-april-4-2026/index.html": (
        "/wp-content/uploads/2026/03/svcaf-openclaw-seminar-tony-guan-april2026.png"
    ),
    "posts/svcaf-openclaw-seminar-recap-ai-agents-automation-whats-possible/index.html": (
        "/wp-content/uploads/2026/03/svcaf-seminar-01_title.png"
    ),
    "posts/forum-what-should-you-do-if-uc-turned-you-down-april-5-2026/index.html": (
        "/wp-content/uploads/2026/03/svcaf-uc-seminar-april2026.png"
    ),
}

DISALLOWED_TRACKERS = (
    "api.qrserver.com",
    "chart.googleapis.com",
    "platform.twitter.com/widgets.js",
    "connect.facebook.net",
    "addthis.com",
    "sharethis.com",
)


class MetaAndElementParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.is_redirect = False
        self.og = {}
        self.twitter = {}
        self.entry_covers = []
        self.in_entry_cover = False
        self.has_share_bar = False
        self.share_copy_btns = 0
        self.share_wechat_btns = 0
        self.share_x_links = 0
        self.share_fb_links = 0
        self.share_email_links = 0
        self.copybox_count = 0
        self.copybox_btns = 0
        self.copybox_sources = 0

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        cls = set((attr.get("class") or "").split())

        if tag == "meta":
            http_equiv = (attr.get("http-equiv") or "").lower()
            if http_equiv == "refresh":
                self.is_redirect = True
            prop = attr.get("property") or ""
            name = attr.get("name") or ""
            content = attr.get("content") or ""
            if prop.startswith("og:"):
                self.og.setdefault(prop, []).append(content)
            if name.startswith("twitter:"):
                self.twitter.setdefault(name, []).append(content)

        if (tag == "figure" and "entry-cover" in cls) or (tag == "div" and "svcaf-news-thumb" in cls):
            self.in_entry_cover = tag
        elif tag == "img" and self.in_entry_cover:
            self.entry_covers.append(
                {
                    "src": attr.get("src") or "",
                    "loading": attr.get("loading") or "",
                    "alt": attr.get("alt") or "",
                }
            )

        if "post-share-bar" in cls:
            self.has_share_bar = True
        if "data-share-copy" in attr:
            self.share_copy_btns += 1
        if "data-share-wechat" in attr:
            self.share_wechat_btns += 1
        if tag == "a":
            href = attr.get("href") or ""
            if "twitter.com/intent/tweet" in href or "x.com/intent/tweet" in href:
                self.share_x_links += 1
            if "facebook.com/sharer/sharer.php" in href:
                self.share_fb_links += 1
            if href.startswith("mailto:?subject="):
                self.share_email_links += 1

        if "copybox" in cls:
            self.copybox_count += 1
        if "copybox-btn" in cls:
            self.copybox_btns += 1
        if "data-copybox-source" in attr:
            self.copybox_sources += 1

    def handle_endtag(self, tag):
        if self.in_entry_cover and tag == self.in_entry_cover:
            self.in_entry_cover = False


def read_png_dimensions(path: Path):
    data = path.read_bytes()
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def url_to_public_path(pub_dir: Path, url: str) -> Path:
    parsed = urlparse(url)
    rel = unquote(parsed.path).lstrip("/")
    return pub_dir / rel


def check_content_hygiene(failures):
    for md in sorted(CONTENT_DIR.rglob("*.md")):
        text = md.read_text(encoding="utf-8")
        parts = text.split("---", 2)
        body = parts[2] if len(parts) >= 3 and text.startswith("---") else text
        for forbidden in ("<script", "<iframe", "<form"):
            if re.search(forbidden, body, re.IGNORECASE):
                failures.append(f"Raw {forbidden}> found in {md.relative_to(BASE_DIR)}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", default=str(BASE_DIR / "public"))
    args = parser.parse_args()

    pub_dir = Path(args.dir)
    if not pub_dir.exists():
        print(f"ERROR: {pub_dir} does not exist. Run Hugo build first.")
        sys.exit(2)

    failures = []

    # 1. Branded default OG image
    og_default = pub_dir / "images" / "og-default.png"
    if not og_default.exists():
        failures.append("Missing default OG image: public/images/og-default.png")
    else:
        dims = read_png_dimensions(og_default)
        if dims != (1200, 630):
            failures.append(f"og-default.png dimensions expected (1200, 630), got {dims}")

    # 2. Scan all HTML pages
    html_files = sorted(pub_dir.rglob("*.html"))
    checked_pages = 0
    post_pages_checked = 0
    fallback_post_with_local_img_count = 0

    for html_path in html_files:
        rel = html_path.relative_to(pub_dir).as_posix()
        if rel == "404.html":
            continue

        raw = html_path.read_text(encoding="utf-8", errors="ignore")
        p = MetaAndElementParser()
        p.feed(raw)

        if p.is_redirect:
            continue

        checked_pages += 1

        # Meta tags
        for key in ("og:title", "og:description", "og:image"):
            vals = [v.strip() for v in p.og.get(key, []) if v.strip()]
            if not vals:
                failures.append(f"{rel}: missing {key}")
            elif key == "og:image" and len(vals) > 1:
                failures.append(f"{rel}: duplicate og:image tags ({len(vals)}): {vals}")

        tw_card = [v.strip() for v in p.twitter.get("twitter:card", []) if v.strip()]
        tw_img = [v.strip() for v in p.twitter.get("twitter:image", []) if v.strip()]
        if tw_card != ["summary_large_image"]:
            failures.append(f"{rel}: twitter:card expected ['summary_large_image'], got {tw_card}")
        if len(tw_img) != 1:
            failures.append(f"{rel}: expected exactly 1 twitter:image, got {tw_img}")

        og_imgs = [v.strip() for v in p.og.get("og:image", []) if v.strip()]
        if og_imgs and tw_img and og_imgs[0] != tw_img[0]:
            failures.append(f"{rel}: og:image ({og_imgs[0]}) != twitter:image ({tw_img[0]})")

        if og_imgs:
            img_file = url_to_public_path(pub_dir, og_imgs[0])
            if not img_file.exists():
                failures.append(f"{rel}: og:image target does not exist in public/: {og_imgs[0]}")

        # Tracker check
        for tracker in DISALLOWED_TRACKERS:
            if tracker in raw:
                failures.append(f"{rel}: disallowed external tracker/API found: {tracker}")

        # Homepage checks
        if rel == "index.html":
            if not og_imgs or not og_imgs[0].endswith("/images/og-default.png"):
                failures.append(f"index.html: expected og:image to end with /images/og-default.png, got {og_imgs}")
            if len(p.entry_covers) < 3:
                failures.append(f"index.html: expected >=3 .entry-cover thumbnails, got {len(p.entry_covers)}")

        # Posts list checks
        if rel == "posts/index.html":
            if len(p.entry_covers) < 5:
                failures.append(f"posts/index.html: expected >=5 .entry-cover thumbnails, got {len(p.entry_covers)}")
            for cov in p.entry_covers:
                if cov["loading"] != "lazy":
                    failures.append(f"posts/index.html: thumbnail missing loading='lazy': {cov['src']}")
                if not url_to_public_path(pub_dir, cov["src"]).exists():
                    failures.append(f"posts/index.html: thumbnail target missing: {cov['src']}")

        # Top 4 explicit cover checks
        if rel in TOP_4_EXPECTED_COVERS:
            expected_suffix = TOP_4_EXPECTED_COVERS[rel]
            if not og_imgs or not og_imgs[0].endswith(expected_suffix):
                failures.append(f"{rel}: expected og:image ending with {expected_suffix}, got {og_imgs}")

        # Individual post pages (exclude posts/index.html and posts/page/N/index.html)
        if rel.startswith("posts/") and rel != "posts/index.html" and not rel.startswith("posts/page/"):
            post_pages_checked += 1
            if not p.has_share_bar:
                failures.append(f"{rel}: missing .post-share-bar")
            else:
                if p.share_copy_btns < 1:
                    failures.append(f"{rel}: share bar missing Copy Link button")
                if p.share_x_links < 1:
                    failures.append(f"{rel}: share bar missing X/Twitter share link")
                if p.share_fb_links < 1:
                    failures.append(f"{rel}: share bar missing Facebook share link")
                if p.share_email_links < 1:
                    failures.append(f"{rel}: share bar missing Email share link")
                if p.share_wechat_btns < 1:
                    failures.append(f"{rel}: share bar missing WeChat share button")

            if rel not in TOP_4_EXPECTED_COVERS and og_imgs and not og_imgs[0].endswith("/images/og-default.png"):
                fallback_post_with_local_img_count += 1

        # Actions4liang copybox checks
        if rel == "posts/actions4liang/index.html":
            if p.copybox_count < 2:
                failures.append(f"{rel}: expected >=2 .copybox widgets, got {p.copybox_count}")
            if p.copybox_btns < 2:
                failures.append(f"{rel}: expected >=2 .copybox-btn buttons, got {p.copybox_btns}")
            if p.copybox_sources < 2:
                failures.append(f"{rel}: expected >=2 [data-copybox-source] blocks, got {p.copybox_sources}")

    if fallback_post_with_local_img_count < 20:
        failures.append(
            f"Expected >=20 older posts without cover.image to auto-extract local og:image, got {fallback_post_with_local_img_count}"
        )

    # 3. Content hygiene check
    check_content_hygiene(failures)

    print(
        f"Checked {checked_pages} HTML pages ({post_pages_checked} posts, "
        f"{fallback_post_with_local_img_count} auto-extracted post OG images)."
    )

    if failures:
        print(f"\nFAIL: {len(failures)} issue(s) found:")
        for f in failures[:40]:
            print(f"  - {f}")
        if len(failures) > 40:
            print(f"  ... and {len(failures) - 40} more")
        sys.exit(1)

    print("PASS: All social card, thumbnail, share bar, and copybox checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
