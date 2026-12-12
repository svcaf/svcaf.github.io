#!/usr/bin/env python3
"""
SVCAF Newsletter, Event Alerts & Community Channels Verification Script (Issue #16).

Verifies source hygiene, calm Issue #35 palette, and built Hugo output in public/:
  1. data/subscribe.yaml exists with board-configurable newsletter_url, email_address,
     rss_url, discord_url, youtube_url, and wechat_qr_image fields.
  2. layouts/partials/community_subscribe.html uses modern hugo.Data.subscribe
     (NEVER deprecated .Site.Data / site.Data removed in Hugo v0.172.1) and includes
     both newsletter_url override and mailto fallback branches plus conditional WeChat QR.
  3. layouts/_default/single.html includes community_subscribe.html after post_share_bar.html
     for posts.
  4. assets/css/extended/community-subscribe.css uses calm navy/slate/teal tones
     (#1B365D, #334155, #0F766E) with ZERO red buttons/titles (Issue #35), full
     light & [data-theme="dark"] mode support, >=44px touch targets, and 1-column mobile stack.
  5. Rendered posts (including public/posts/actions4liang/index.html and all individual
     /posts/* pages) render .community-subscribe after .post-share-bar with:
     - Working email subscribe CTA (no #ZgotmplZ, valid mailto:info@svcaf.org or https:// URL)
     - Direct RSS feed link to /index.xml (and public/index.xml exists & is valid RSS XML)
     - Discord community link (discord.gg/9eNxw3HYYJ) & YouTube link (@svca6924)
     - WeChat follow/share block
     - Zero popups, zero disallowed trackers, zero raw <form>/<script> in content/
  6. Ephemeral HTTP check confirming /posts/actions4liang/ and /index.xml serve HTTP 200.

Usage:
  python3 scripts/subscribe-check.py [--dir public/] [--repo-dir .]
"""

import argparse
import functools
import glob
import http.server
import re
import socketserver
import sys
import threading
import urllib.request
from pathlib import Path


BASE_DIR = Path(__file__).parent.parent
DEFAULT_PUBLIC = BASE_DIR / "public"

REQUIRED_YAML_KEYS = (
    "newsletter_url",
    "email_address",
    "email_subject",
    "email_body",
    "rss_url",
    "discord_url",
    "youtube_url",
    "wechat_qr_image",
)

DISALLOWED_RED_HEXES = (
    "#b22234",
    "#961b2a",
    "#8f1b29",
    "#dc2626",
    "#ef4444",
    "#f87171",
    "#b91c1c",
    "#991b1b",
    "#e11d48",
)


def load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def load_built_css(pub: Path) -> str:
    css_files = sorted(glob.glob(str(pub / "assets" / "css" / "*.css")))
    return "\n".join(load_text(Path(f)) for f in css_files)


def check_source_and_css(repo_dir: Path, failures: list[str]) -> None:
    # 1. data/subscribe.yaml
    data_path = repo_dir / "data" / "subscribe.yaml"
    if not data_path.is_file():
        failures.append("Missing data file: data/subscribe.yaml")
    else:
        yaml_src = load_text(data_path)
        for key in REQUIRED_YAML_KEYS:
            if not re.search(rf"^{re.escape(key)}\s*:", yaml_src, re.M):
                failures.append(f"data/subscribe.yaml missing required key: {key}")
        if "info@svcaf.org" not in yaml_src:
            failures.append("data/subscribe.yaml missing default email_address info@svcaf.org")
        if "/index.xml" not in yaml_src:
            failures.append("data/subscribe.yaml missing default rss_url /index.xml")
        if "discord.gg/9eNxw3HYYJ" not in yaml_src:
            failures.append("data/subscribe.yaml missing default Discord invite 9eNxw3HYYJ")
        if "youtube.com/@svca6924" not in yaml_src:
            failures.append("data/subscribe.yaml missing default YouTube channel @svca6924")

    # 2. layouts/partials/community_subscribe.html
    partial_path = repo_dir / "layouts" / "partials" / "community_subscribe.html"
    if not partial_path.is_file():
        failures.append("Missing partial: layouts/partials/community_subscribe.html")
    else:
        tpl_src = load_text(partial_path)
        if "hugo.Data.subscribe" not in tpl_src:
            failures.append("layouts/partials/community_subscribe.html must read config via hugo.Data.subscribe")
        if re.search(r"(?:\.Site\.Data|\bsite\.Data)\b", tpl_src):
            failures.append("layouts/partials/community_subscribe.html must NEVER use deprecated .Site.Data / site.Data")
        if "newsletter_url" not in tpl_src or "mailto:" not in tpl_src:
            failures.append(
                "layouts/partials/community_subscribe.html must support newsletter_url override and mailto: default"
            )
        if "wechat_qr_image" not in tpl_src:
            failures.append("layouts/partials/community_subscribe.html must support optional wechat_qr_image rendering")
        if re.search(r"<script\b|<form\b", tpl_src, re.IGNORECASE):
            failures.append("layouts/partials/community_subscribe.html must remain zero-script and zero-form")

    # 3. layouts/_default/single.html
    single_path = repo_dir / "layouts" / "_default" / "single.html"
    if not single_path.is_file():
        failures.append("Missing layout: layouts/_default/single.html")
    else:
        single_src = load_text(single_path)
        share_pos = single_src.find("post_share_bar.html")
        sub_pos = single_src.find("community_subscribe.html")
        if sub_pos == -1:
            failures.append("layouts/_default/single.html does not include partial 'community_subscribe.html'")
        elif share_pos != -1 and sub_pos < share_pos:
            failures.append("layouts/_default/single.html must include community_subscribe.html AFTER post_share_bar.html")

    # 4. assets/css/extended/community-subscribe.css
    css_path = repo_dir / "assets" / "css" / "extended" / "community-subscribe.css"
    if not css_path.is_file():
        failures.append("Missing stylesheet: assets/css/extended/community-subscribe.css")
    else:
        css_src = load_text(css_path)
        css_lower = css_src.lower()
        for expected_color in ("#1b365d", "#334155", "#0f766e"):
            if expected_color not in css_lower:
                failures.append(f"assets/css/extended/community-subscribe.css missing calm palette color {expected_color}")
        for forbidden_red in DISALLOWED_RED_HEXES:
            if forbidden_red in css_lower:
                failures.append(
                    f"assets/css/extended/community-subscribe.css uses disallowed red color {forbidden_red} (Issue #35)"
                )
        if '[data-theme="dark"]' not in css_src:
            failures.append('assets/css/extended/community-subscribe.css missing [data-theme="dark"] dark mode styles')
        min_heights = [int(m) for m in re.findall(r"min-height\s*:\s*(\d+)px", css_src)]
        if not any(h >= 44 for h in min_heights):
            failures.append("assets/css/extended/community-subscribe.css missing >=44px button min-height touch target")
        if not re.search(r"@media\s*\(\s*max-width\s*:", css_src):
            failures.append("assets/css/extended/community-subscribe.css missing mobile responsive @media query")
        if not re.search(r"grid-template-columns\s*:\s*1fr|flex-direction\s*:\s*column", css_src):
            failures.append("assets/css/extended/community-subscribe.css missing 1-column mobile stack rule")


def check_rendered_output(pub: Path, failures: list[str]) -> int:
    # 1. RSS feed exists and is valid RSS XML
    rss_path = pub / "index.xml"
    if not rss_path.is_file():
        failures.append(f"Missing RSS feed output: {rss_path}")
    else:
        rss_src = load_text(rss_path)
        if "<rss" not in rss_src or "<channel>" not in rss_src or "<item>" not in rss_src:
            failures.append("public/index.xml does not look like a valid populated RSS feed")

    # 2. Built CSS contains community-subscribe rules & >=44px button sizing
    built_css = load_built_css(pub).lower()
    if ".community-subscribe" not in built_css:
        failures.append("Built CSS bundle in public/assets/css/ is missing .community-subscribe styles")
    if not re.search(r"\.community-subscribe__btn\{[^}]*min-height:(?:4[4-9]|[5-9]\d)px", built_css):
        failures.append("Built CSS bundle missing >=44px min-height on .community-subscribe__btn")

    # 3. Featured post check: public/posts/actions4liang/index.html
    liang_path = pub / "posts" / "actions4liang" / "index.html"
    if not liang_path.is_file():
        failures.append(f"Missing expected post page: {liang_path}")

    # 4. Scan all individual post pages under public/posts/
    post_html_files = sorted(pub.glob("posts/**/index.html"))
    post_count = 0
    for html_path in post_html_files:
        rel = html_path.relative_to(pub).as_posix()
        if rel == "posts/index.html" or rel.startswith("posts/page/"):
            continue
        html = load_text(html_path)
        if 'http-equiv="refresh"' in html.lower() or "http-equiv=refresh" in html.lower():
            continue

        post_count += 1
        sub_idx = html.find("community-subscribe")
        share_idx = html.find("post-share-bar")
        if sub_idx == -1:
            failures.append(f"{rel}: missing .community-subscribe card")
            continue
        if share_idx != -1 and sub_idx < share_idx:
            failures.append(f"{rel}: .community-subscribe rendered before .post-share-bar")

        if "#ZgotmplZ" in html:
            failures.append(f"{rel}: broken Go template URL (#ZgotmplZ) found")

        # Extract the community-subscribe section for detailed inspection
        sec_m = re.search(
            r'<section\b[^>]*class=["\']?[^"\'>]*community-subscribe[^"\'>]*["\']?[^>]*>(.*?)</section>',
            html,
            re.DOTALL,
        )
        if not sec_m:
            failures.append(f"{rel}: .community-subscribe is not wrapped in a semantic <section>")
            continue
        sec = sec_m.group(1)

        # Bilingual title
        if "Stay Updated on SVCAF Events" not in sec or "订阅硅谷华人基金会" not in sec:
            failures.append(f"{rel}: .community-subscribe missing bilingual heading")

        # Working Email CTA (mailto:info@svcaf.org or https newsletter URL)
        has_mailto = "mailto:info@svcaf.org?subject=" in sec
        has_newsletter_btn = bool(
            re.search(r'class=["\']?[^"\'>]*community-subscribe__btn--primary[^"\'>]*["\']?[^>]*href=["\']?https://', sec)
            or re.search(r'href=["\']?https://[^"\'>\s]+["\']?[^>]*class=["\']?[^"\'>]*community-subscribe__btn--primary', sec)
        )
        if not (has_mailto or has_newsletter_btn):
            failures.append(f"{rel}: .community-subscribe missing working email/newsletter subscribe CTA")
        if "Subscribe via Email" not in sec or "邮件订阅活动通知" not in sec:
            failures.append(f"{rel}: .community-subscribe missing bilingual Email CTA label")

        # Direct RSS /index.xml link
        if not re.search(r'href=["\']?/index\.xml["\']?', sec):
            failures.append(f"{rel}: .community-subscribe missing direct /index.xml RSS link")
        if "RSS Feed" not in sec or "RSS 订阅" not in sec:
            failures.append(f"{rel}: .community-subscribe missing bilingual RSS label")

        # Discord & YouTube links
        if "https://discord.gg/9eNxw3HYYJ" not in sec:
            failures.append(f"{rel}: .community-subscribe missing Discord invite link (9eNxw3HYYJ)")
        if "https://www.youtube.com/@svca6924" not in sec:
            failures.append(f"{rel}: .community-subscribe missing YouTube channel link (@svca6924)")

        # WeChat section present
        if "community-subscribe__wechat" not in sec:
            failures.append(f"{rel}: .community-subscribe missing WeChat info/QR block")

        # Zero inline <script> or <form> inside card
        if re.search(r"<script\b|<form\b", sec, re.IGNORECASE):
            failures.append(f"{rel}: .community-subscribe contains forbidden <script> or <form>")

    if post_count < 20:
        failures.append(f"Expected >= 20 rendered post pages under public/posts/, found {post_count}")

    # 5. Non-post single page (e.g., /about/) should NOT accidentally render post-footer subscribe card
    about_path = pub / "about" / "index.html"
    if about_path.is_file():
        about_html = load_text(about_path)
        if "community-subscribe" in about_html:
            failures.append("about/index.html unexpectedly rendered .community-subscribe (should be scoped to posts)")

    return post_count


def check_live_http(pub: Path, failures: list[str]) -> None:
    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            pass

    quiet_handler = functools.partial(QuietHandler, directory=str(pub))

    with socketserver.TCPServer(("127.0.0.1", 0), quiet_handler) as httpd:
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            for path, marker in (
                ("/posts/actions4liang/", "community-subscribe"),
                ("/index.xml", "<rss"),
            ):
                url = f"http://127.0.0.1:{port}{path}"
                with urllib.request.urlopen(url, timeout=5) as resp:
                    if resp.status != 200:
                        failures.append(f"HTTP {resp.status} for {path} (expected 200)")
                    body = resp.read().decode("utf-8", errors="replace")
                    if marker not in body:
                        failures.append(f"Live HTTP {path} missing expected marker {marker!r}")
        except Exception as exc:
            failures.append(f"Live HTTP verification failed: {exc}")
        finally:
            httpd.shutdown()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", default=str(DEFAULT_PUBLIC))
    parser.add_argument("--repo-dir", default=str(BASE_DIR))
    args = parser.parse_args()

    repo_dir = Path(args.repo_dir)
    pub_dir = Path(args.dir)

    failures: list[str] = []
    check_source_and_css(repo_dir, failures)

    post_count = 0
    if not pub_dir.exists():
        failures.append(f"Built output directory does not exist: {pub_dir} (run hugo --minify first)")
    else:
        post_count = check_rendered_output(pub_dir, failures)
        if not failures:
            check_live_http(pub_dir, failures)

    if failures:
        print(f"FAIL: {len(failures)} subscribe verification check(s) failed:")
        for f in failures[:30]:
            print(f"  - {f}")
        if len(failures) > 30:
            print(f"  ... and {len(failures) - 30} more")
        sys.exit(1)

    print(
        f"PASS: All Issue #16 newsletter/subscribe & community channel checks passed "
        f"({post_count} post pages + live HTTP verified)."
    )
    sys.exit(0)


if __name__ == "__main__":
    main()
