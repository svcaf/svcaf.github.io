#!/usr/bin/env python3
"""
SVCAF Events Calendar & Seminar Video Recordings Hub Verification Suite (Issue #14)

Verifies built Hugo output in public/ (and live HTTP 200 serving via an
ephemeral local HTTP server) plus source hygiene:
  1. /events/ exists in public/events/index.html and serves HTTP 200.
  2. layouts/events/list.html uses modern hugo.Data.events (zero deprecated
     .Site.Data / site.Data APIs that fail on Hugo v0.172.1).
  3. Zero raw <script> tags in content/events/ Markdown files.
  4. Bilingual title ('Events & Seminar Recordings' / '活动与讲座回放') and
     zero legacy .post-meta / .entry-footer leaks.
  5. Section 1 — Upcoming Events: renders upcoming event card with PT date/time,
     location/format badge, details/RSVP CTA, Google Calendar link, and
     client-side .ics download button + VCALENDAR JS generator, plus an empty-state
     fallback branch in layouts/events/list.html.
  6. Section 2 — Past Seminars, Forums & Video Library: renders >= 8 real
     2024-2026 event cards with category filter pills ('All', 'AI & Tech Seminars',
     'Civic & Education Forums', 'Community Events'), verified YouTube recording
     links, slide links, recap links, and SVCAF YouTube channel (@svca6924).
  7. Every internal link on /events/ resolves to an existing file in public/.
  8. Built CSS includes events-hub.css rules (light + dark mode, >=44px controls).

Usage: python3 scripts/events-check.py [--dir public/]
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


def load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def load_built_css(pub: Path) -> str:
    css_files = sorted(glob.glob(str(pub / "assets" / "css" / "*.css")))
    return "\n".join(load_text(Path(f)) for f in css_files)


def check_source_hygiene(repo_dir: Path, failures: list[str]) -> None:
    layout_path = repo_dir / "layouts" / "events" / "list.html"
    if not layout_path.is_file():
        failures.append(f"Missing layout file: {layout_path.relative_to(repo_dir)}")
    else:
        layout_src = load_text(layout_path)
        if "hugo.Data.events" not in layout_src:
            failures.append("layouts/events/list.html must read data via hugo.Data.events")
        if re.search(r"(?:\.Site\.Data|\bsite\.Data)\b", layout_src):
            failures.append("layouts/events/list.html must NEVER use deprecated .Site.Data / site.Data")
        if "ev-empty-state" not in layout_src or "{{- else" not in layout_src and "{{ else" not in layout_src:
            failures.append("layouts/events/list.html must include an empty-upcoming fallback block (.ev-empty-state)")

    data_path = repo_dir / "data" / "events.yaml"
    if not data_path.is_file():
        failures.append("Missing data file: data/events.yaml")

    content_dir = repo_dir / "content" / "events"
    if not content_dir.is_dir():
        failures.append("Missing content directory: content/events/")
    else:
        for md in sorted(content_dir.rglob("*.md")):
            md_src = load_text(md)
            if re.search(r"<script\b", md_src, re.IGNORECASE):
                failures.append(f"{md.relative_to(repo_dir)}: raw <script> tag is forbidden in content/events/ Markdown")


def check_internal_links(pub: Path, rel_path: str, html: str, failures: list[str]) -> None:
    main_m = re.search(r"<main\b[^>]*>(.*?)</main>", html, re.DOTALL)
    body = main_m.group(1) if main_m else html
    hrefs = re.findall(r'href=(?:"([^"]+)"|\'([^\']+)\'|([^\s>]+))', body)
    internal_checked = 0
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
        else:
            internal_checked += 1
    if internal_checked < 8:
        failures.append(f"{rel_path}: expected >= 8 verified internal links (recaps/slides), found {internal_checked}")


def check_rendered_events_page(pub: Path, failures: list[str]) -> None:
    events_path = pub / "events" / "index.html"
    if not events_path.is_file():
        failures.append(f"Missing built page: {events_path}")
        return

    html = load_text(events_path)

    # Bilingual title & no meta leaks
    for token in ("Events &amp; Seminar Recordings", "活动与讲座回放"):
        if token not in html and token.replace("&amp;", "&") not in html:
            failures.append(f"events/index.html missing expected bilingual title text: {token}")
    if re.search(r'class=["\']?[^"\'>]*\bpost-meta\b', html):
        failures.append("events/index.html leaked legacy .post-meta block (set hideMeta: true)")
    if re.search(r'class=["\']?[^"\'>]*\bentry-footer\b', html):
        failures.append("events/index.html leaked legacy .entry-footer block")

    # Section 1: Upcoming Events + Add to Calendar
    if "Upcoming Events" not in html:
        failures.append("events/index.html missing 'Upcoming Events' section")
    upcoming_cards = re.findall(r'class=(?:["\'][^"\']*\b)?ev-upcoming-card\b', html)
    empty = "ev-empty-state" in html
    if empty == bool(upcoming_cards):
        failures.append("Expected either upcoming event cards or the empty schedule message")
    if upcoming_cards:
        if "https://calendar.google.com/calendar/render?action=TEMPLATE" not in html:
            failures.append("events/index.html missing Google Calendar template link")
        if "ev-ics-btn" not in html or "BEGIN:VCALENDAR" not in html or "BEGIN:VEVENT" not in html:
            failures.append("events/index.html missing client-side .ics download button or VCALENDAR generator")

    # Section 2: Past Seminars, Forums & Video Library
    for filter_label in ("All", "AI &amp; Tech Seminars", "Civic &amp; Education Forums", "Community Events"):
        if filter_label not in html and filter_label.replace("&amp;", "&") not in html:
            failures.append(f"events/index.html missing category filter pill: {filter_label}")
    filter_buttons = re.findall(r'data-ev-filter=["\']?([a-z0-9-]+)["\']?', html)
    for required_cat in ("all", "ai-tech", "civic-education", "community"):
        if required_cat not in filter_buttons:
            failures.append(f"events/index.html missing filter button for category '{required_cat}'")

    past_cards = re.findall(r'class=(?:["\'][^"\']*\b)?ev-past-card\b', html)
    if len(past_cards) < 8:
        failures.append(f"events/index.html expected >= 8 past seminar/event cards (.ev-past-card), found {len(past_cards)}")

    rally = "/posts/san-jose-rally-for-jacky-liang/"
    archive = html.partition('ev-past-grid')[2]
    if "San Jose City Hall" not in archive or rally + "#videos" not in archive:
        failures.append("Missing San Jose rally location or video link in the event archive")
    recap = pub / rally.strip("/") / "index.html"
    if not recap.is_file():
        failures.append(f"Missing rally recap at {rally}")
    else:
        article = load_text(recap)
        if not re.search(r'\bid=["\']?videos\b', article):
            failures.append("Missing #videos target on rally recap")
        for clip in ("NRkceFOMCAc", "efCr9xkKl7U", "H8GzV3uth1U", "C0lf7jDodn0", "XB_MUEpf-wA"):
            if f"/embed/{clip}" not in article or f"watch?v={clip}" not in article:
                failures.append(f"Missing YouTube embed or fallback link for {clip}")

    # Verified YouTube recordings + SVCAF YouTube channel
    if "https://www.youtube.com/@svca6924" not in html:
        failures.append("events/index.html missing SVCAF YouTube channel link (https://www.youtube.com/@svca6924)")
    for yt_url in (
        "https://youtu.be/RzWHumK7J_c",
        "https://www.youtube.com/watch?v=oUYEDHhqaI0",
        "https://youtu.be/MvAMJF8fexo",
    ):
        if yt_url not in html:
            failures.append(f"events/index.html missing verified YouTube recording link: {yt_url}")

    # Slides & Recap links
    if "Watch Recording" not in html:
        failures.append("events/index.html missing 'Watch Recording' action button")
    if "View Slides" not in html:
        failures.append("events/index.html missing 'View Slides' action button")
    if "Read Recap" not in html:
        failures.append("events/index.html missing 'Read Recap' action button")

    # Internal links all resolve to real files in public/
    check_internal_links(pub, "events/index.html", html, failures)

    # Built CSS checks
    css = load_built_css(pub)
    for token in (".ev-hub", ".ev-upcoming-card", ".ev-past-card", ".ev-filter-btn", "min-height:44px", "data-theme=dark"):
        # Hugo minify may strip quotes around data-theme=dark or keep them
        if token == "data-theme=dark":
            if 'data-theme="dark"' not in css and "data-theme=dark" not in css:
                failures.append("Built CSS missing dark mode selector for events-hub.css")
        elif token == "min-height:44px":
            if "min-height:44px" not in css and "min-height: 44px" not in css:
                failures.append("Built CSS missing >=44px touch target rule (min-height: 44px)")
        elif token not in css:
            failures.append(f"Built CSS missing events-hub selector: {token}")


def check_live_http_200(pub: Path, failures: list[str]) -> None:
    if not (pub / "events" / "index.html").is_file():
        return

    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

    handler = functools.partial(QuietHandler, directory=str(pub))
    with socketserver.TCPServer(("127.0.0.1", 0), handler) as httpd:
        port = httpd.server_address[1]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{port}/events/"
            req = urllib.request.Request(url)
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status != 200:
                    failures.append(f"HTTP check failed for /events/: status {resp.status}")
                body = resp.read().decode("utf-8", errors="replace")
                if "ev-hub" not in body:
                    failures.append("Live /events/ response missing .ev-hub container")
        except Exception as exc:
            failures.append(f"Live HTTP check failed for /events/: {exc}")
        finally:
            httpd.shutdown()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", default=str(DEFAULT_PUBLIC))
    args = parser.parse_args()

    pub = Path(args.dir)
    if not pub.exists():
        print(f"ERROR: {pub} does not exist. Run hugo first.", file=sys.stderr)
        sys.exit(2)

    failures: list[str] = []
    check_source_hygiene(BASE_DIR, failures)
    check_rendered_events_page(pub, failures)
    check_live_http_200(pub, failures)

    if failures:
        print(f"FAIL: {len(failures)} events hub check(s) failed:")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)

    print("PASS: All Events & Video Hub checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
