#!/usr/bin/env python3
"""
SVCAF Homepage Redesign Verification Script (Issue #3)

Validates the built homepage (public/index.html) against the mission-driven
nonprofit landing page requirements:
  1. Configurable spotlight/announcement banner (data/announcement.yaml)
  2. Mission hero with carousel (#heroCarousel), bilingual headline, 501(c)(3)
     summary, and primary CTAs to /donate/, /programs/, and /contact/
  3. 3-stat Impact & Trust bar
  4. 3 Mission Pillar cards linking to /programs/educate/, /programs/engage/,
     and /programs/recognize/
  5. Curated Latest News section with exactly 6 post cards, NO pagination/
     infinite scroll trigger, and a "View All News" CTA to /posts/
  6. Community connection strip (Discord, YouTube, Donate)
  7. Reachable site footer and zero broken internal links on the homepage

Usage: python3 scripts/homepage-check.py [--dir public/]
"""

import argparse
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlparse

BASE_DIR = Path(__file__).parent.parent
DEFAULT_PUBLIC = BASE_DIR / "public"
ANNOUNCEMENT_FILE = BASE_DIR / "data" / "announcement.yaml"


class ElementNode:
    def __init__(self, tag, attrs):
        self.tag = tag
        self.attrs = dict(attrs)
        self.classes = set(self.attrs.get("class", "").split())
        self.children = []
        self.text_parts = []

    def text(self):
        parts = list(self.text_parts)
        for child in self.children:
            parts.append(child.text())
        return " ".join(" ".join(parts).split())

    def find_all(self, *, tag=None, cls=None, id_val=None):
        matches = []
        if (
            (tag is None or self.tag == tag)
            and (cls is None or cls in self.classes)
            and (id_val is None or self.attrs.get("id") == id_val)
        ):
            matches.append(self)
        for child in self.children:
            matches.extend(child.find_all(tag=tag, cls=cls, id_val=id_val))
        return matches


class SimpleDOMParser(HTMLParser):
    VOID_TAGS = {
        "area", "base", "br", "col", "embed", "hr", "img", "input",
        "link", "meta", "param", "source", "track", "wbr",
    }

    def __init__(self):
        super().__init__()
        self.root = ElementNode("document", [])
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = ElementNode(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in self.VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        node = ElementNode(tag, attrs)
        self.stack[-1].children.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if data:
            self.stack[-1].text_parts.append(data)


def normalize_href(href):
    """Normalize internal URLs (absolute svcaf.org or root-relative) to path."""
    if not href:
        return ""
    parsed = urlparse(href)
    if parsed.scheme in ("http", "https") and parsed.netloc in ("svcaf.org", "www.svcaf.org"):
        return parsed.path or "/"
    if not parsed.scheme and href.startswith("/"):
        return parsed.path
    return href


def parse_announcement_yaml(path):
    """Lightweight parser for flat key: value YAML (avoids PyYAML dependency)."""
    data = {}
    if not path.exists():
        return None
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip()
        if val.startswith('"') and val.endswith('"'):
            val = val[1:-1]
        elif val.startswith("'") and val.endswith("'"):
            val = val[1:-1]
        elif val.lower() == "true":
            val = True
        elif val.lower() == "false":
            val = False
        data[key] = val
    return data


def internal_target_exists(pub_dir, path):
    """Verify an internal root-relative path resolves to a file in public/."""
    clean = unquote(path.split("#", 1)[0].split("?", 1)[0])
    if not clean or clean == "/":
        return (pub_dir / "index.html").is_file()
    rel = clean.lstrip("/")
    candidates = [
        pub_dir / rel,
        pub_dir / rel / "index.html",
    ]
    return any(c.is_file() for c in candidates)


def run_checks(pub_dir):
    failures = []
    index_path = pub_dir / "index.html"
    if not index_path.is_file():
        return [f"Missing built homepage: {index_path}"]

    html = index_path.read_text(encoding="utf-8")
    parser = SimpleDOMParser()
    parser.feed(html)
    doc = parser.root

    # 1. Configurable spotlight banner
    announcement = parse_announcement_yaml(ANNOUNCEMENT_FILE)
    if announcement is None:
        failures.append(f"Missing configurable announcement data file: {ANNOUNCEMENT_FILE}")
    else:
        for required_key in (
            "enabled", "badge", "title", "summary",
            "cta_label", "cta_url", "secondary_label", "secondary_url",
        ):
            if required_key not in announcement:
                failures.append(f"data/announcement.yaml missing key: '{required_key}'")

        spotlights = doc.find_all(cls="svcaf-spotlight")
        if announcement.get("enabled") is True:
            if len(spotlights) != 1:
                failures.append(f"Expected 1 spotlight banner (.svcaf-spotlight) when enabled=true, found {len(spotlights)}")
            else:
                sp = spotlights[0]
                sp_hrefs = {normalize_href(a.attrs.get("href", "")) for a in sp.find_all(tag="a")}
                cta_url = announcement.get("cta_url", "")
                sec_url = announcement.get("secondary_url", "")
                if cta_url and normalize_href(cta_url) not in sp_hrefs:
                    failures.append(f"Spotlight banner missing primary CTA link to '{cta_url}' (found: {sorted(sp_hrefs)})")
                if sec_url and normalize_href(sec_url) not in sp_hrefs:
                    failures.append(f"Spotlight banner missing secondary CTA link to '{sec_url}' (found: {sorted(sp_hrefs)})")
                if announcement.get("title") and announcement["title"] not in sp.text():
                    failures.append("Spotlight banner missing configured title text")
        elif announcement.get("enabled") is False:
            if spotlights:
                failures.append("Spotlight banner rendered even though enabled=false")

    # 2. Mission Hero Section
    heroes = doc.find_all(cls="svcaf-hero")
    if len(heroes) != 1:
        failures.append(f"Expected 1 mission hero section (.svcaf-hero), found {len(heroes)}")
    else:
        hero = heroes[0]
        hero_text = hero.text()
        h1s = hero.find_all(tag="h1")
        if not h1s:
            failures.append("Mission hero missing <h1> headline")
        else:
            h1_text = h1s[0].text()
            if "Empowering Chinese Americans" not in h1_text:
                failures.append(f"Mission hero <h1> should highlight 'Empowering Chinese Americans', got: {h1_text!r}")
            if not re.search(r"[\u4e00-\u9fff]", h1_text):
                failures.append("Mission hero <h1> should be bilingual-friendly (include Chinese text)")

        if "501(c)(3)" not in hero_text:
            failures.append("Mission hero missing 501(c)(3) nonprofit mission summary")

        hero_hrefs = {normalize_href(a.attrs.get("href", "")) for a in hero.find_all(tag="a")}
        for required_cta in ("/donate/", "/programs/", "/contact/"):
            if required_cta not in hero_hrefs:
                failures.append(f"Mission hero missing primary CTA link to '{required_cta}' (found: {sorted(hero_hrefs)})")

        carousels = hero.find_all(id_val="heroCarousel")
        if len(carousels) != 1:
            failures.append("Mission hero missing #heroCarousel element")
        else:
            slides = carousels[0].find_all(cls="slide")
            dots = carousels[0].find_all(id_val="carouselDots")
            if len(slides) < 3:
                failures.append(f"Expected >=3 carousel slides inside #heroCarousel, found {len(slides)}")
            if len(dots) != 1:
                failures.append("Hero carousel missing #carouselDots container")

    # 3. Impact & Trust Bar
    impact_bars = doc.find_all(cls="svcaf-impact-bar")
    if len(impact_bars) != 1:
        failures.append(f"Expected 1 impact & trust bar (.svcaf-impact-bar), found {len(impact_bars)}")
    else:
        stats = impact_bars[0].find_all(cls="svcaf-impact-stat")
        if len(stats) != 3:
            failures.append(f"Expected 3 stats in impact bar (.svcaf-impact-stat), found {len(stats)}")
        impact_text = impact_bars[0].text()
        for token in ("501(c)(3)", "2015", "80+"):
            if token not in impact_text:
                failures.append(f"Impact bar missing expected stat token: '{token}'")

    # 4. Three Mission Pillar Cards
    pillar_sections = doc.find_all(cls="svcaf-pillars")
    if len(pillar_sections) != 1:
        failures.append(f"Expected 1 mission pillars section (.svcaf-pillars), found {len(pillar_sections)}")
    else:
        cards = pillar_sections[0].find_all(cls="svcaf-pillar-card")
        if len(cards) != 3:
            failures.append(f"Expected 3 mission pillar cards (.svcaf-pillar-card), found {len(cards)}")
        pillar_hrefs = {normalize_href(a.attrs.get("href", "")) for a in pillar_sections[0].find_all(tag="a")}
        for required_pillar in ("/programs/educate/", "/programs/engage/", "/programs/recognize/"):
            if required_pillar not in pillar_hrefs:
                failures.append(f"Mission pillars missing link to '{required_pillar}' (found: {sorted(pillar_hrefs)})")

    # 5. Curated Latest News & Events (6 cards, NO infinite scroll pagination, /posts/ CTA)
    news_sections = doc.find_all(cls="svcaf-news-section")
    if len(news_sections) != 1:
        failures.append(f"Expected 1 latest news section (.svcaf-news-section), found {len(news_sections)}")
    else:
        news = news_sections[0]
        news_cards = news.find_all(cls="svcaf-news-card")
        if len(news_cards) != 6:
            failures.append(f"Expected exactly 6 curated news cards (.svcaf-news-card), found {len(news_cards)}")
        for idx, card in enumerate(news_cards, 1):
            card_links = [normalize_href(a.attrs.get("href", "")) for a in card.find_all(tag="a")]
            if not any(h.startswith("/posts/") and h != "/posts/" for h in card_links):
                failures.append(f"News card #{idx} does not link to a /posts/<slug>/ article")

        all_news_links = news.find_all(cls="svcaf-view-all-btn")
        if not any(normalize_href(a.attrs.get("href", "")) == "/posts/" for a in all_news_links):
            failures.append("Latest news section missing 'View All News' CTA (.svcaf-view-all-btn) linking to '/posts/'")

    # Ensure no pagination .next link (which would activate infinite scroll in extend_footer.html)
    for nav in doc.find_all(cls="pagination"):
        if nav.find_all(cls="next"):
            failures.append("Homepage should NOT render .pagination .next (infinite scroll must be disabled on homepage)")

    # 6. Community Connection Strip
    comm_strips = doc.find_all(cls="svcaf-community-strip")
    if len(comm_strips) != 1:
        failures.append(f"Expected 1 community connection strip (.svcaf-community-strip), found {len(comm_strips)}")
    else:
        comm_hrefs = {a.attrs.get("href", "") for a in comm_strips[0].find_all(tag="a")}
        norm_comm_hrefs = {normalize_href(h) for h in comm_hrefs}
        if not any("discord.gg/9eNxw3HYYJ" in h for h in comm_hrefs):
            failures.append("Community strip missing Discord link (https://discord.gg/9eNxw3HYYJ)")
        if not any("youtube.com/@svca6924" in h for h in comm_hrefs):
            failures.append("Community strip missing YouTube link (https://www.youtube.com/@svca6924)")
        if "/donate/" not in norm_comm_hrefs:
            failures.append("Community strip missing /donate/ link")

    # 7. Site footer reachable
    footers = doc.find_all(tag="footer", cls="footer")
    if not footers:
        failures.append("Homepage missing site <footer class='footer'>")

    # 8. Zero broken internal links on homepage
    main_nodes = doc.find_all(tag="main")
    scope = main_nodes[0] if main_nodes else doc
    checked = set()
    for a in scope.find_all(tag="a"):
        raw = a.attrs.get("href", "").strip()
        if not raw or raw.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        norm = normalize_href(raw)
        if norm.startswith("/") and norm not in checked:
            checked.add(norm)
            if not internal_target_exists(pub_dir, norm):
                failures.append(f"Broken internal link on homepage: '{raw}' (resolved '{norm}')")

    # 9. Verify compiled stylesheet contains homepage styles
    css_links = [
        normalize_href(link.attrs.get("href", ""))
        for link in doc.find_all(tag="link")
        if "stylesheet" in link.attrs.get("rel", "")
    ]
    homepage_css_loaded = False
    for css_href in css_links:
        if css_href.startswith("/"):
            css_file = pub_dir / css_href.lstrip("/")
            if css_file.is_file():
                css_text = css_file.read_text(encoding="utf-8", errors="ignore")
                if ".svcaf-home" in css_text and ".svcaf-pillar-card" in css_text:
                    homepage_css_loaded = True
                    break
    if not homepage_css_loaded:
        failures.append("Compiled stylesheet does not include homepage.css (.svcaf-home / .svcaf-pillar-card)")

    # 10. Guard against removed Hugo v0.156+ template APIs (.Site.Data / site.Data -> hugo.Data)
    layouts_dir = BASE_DIR / "layouts"
    if layouts_dir.is_dir():
        removed_api_re = re.compile(r"(?:\.Site\.Data|\bsite\.Data)\b")
        for tpl in sorted(layouts_dir.rglob("*.html")):
            text = tpl.read_text(encoding="utf-8", errors="ignore")
            for lineno, line in enumerate(text.splitlines(), 1):
                if removed_api_re.search(line):
                    rel = tpl.relative_to(BASE_DIR)
                    failures.append(
                        f"Removed Hugo API in {rel}:{lineno}: use 'hugo.Data' instead of '.Site.Data'/'site.Data'"
                    )

    # 11. Public Safety Special Project discovery links (Issue #37)
    ps_path = "/projects/public-safety/"
    if announcement and announcement.get("enabled") is True:
        ann_urls = {
            normalize_href(str(announcement.get("cta_url", ""))),
            normalize_href(str(announcement.get("secondary_url", ""))),
        }
        if ps_path not in ann_urls:
            failures.append(f"data/announcement.yaml should link to '{ps_path}' when enabled (got: {sorted(ann_urls)})")

    featured_sections = doc.find_all(cls="svcaf-featured-project")
    if len(featured_sections) != 1:
        failures.append(f"Expected 1 evergreen Featured Special Project section (.svcaf-featured-project), found {len(featured_sections)}")
    else:
        fp_hrefs = {normalize_href(a.attrs.get("href", "")) for a in featured_sections[0].find_all(tag="a")}
        if ps_path not in fp_hrefs:
            failures.append(f"Featured Special Project section missing link to '{ps_path}' (found: {sorted(fp_hrefs)})")

    for rel_page in ("programs/index.html", "programs/engage/index.html", "programs/educate/index.html"):
        page_file = pub_dir / rel_page
        if not page_file.is_file():
            failures.append(f"Missing expected program page: {rel_page}")
            continue
        page_html = page_file.read_text(encoding="utf-8", errors="ignore")
        p_parser = SimpleDOMParser()
        p_parser.feed(page_html)
        mains = p_parser.root.find_all(tag="main")
        body_scope = mains[0] if mains else p_parser.root
        body_hrefs = {normalize_href(a.attrs.get("href", "")) for a in body_scope.find_all(tag="a")}
        if ps_path not in body_hrefs:
            failures.append(f"{rel_page}: main content missing link to Public Safety Special Project ('{ps_path}')")

    return failures


def main():
    parser = argparse.ArgumentParser(description="Verify SVCAF redesigned homepage")
    parser.add_argument("--dir", default=str(DEFAULT_PUBLIC), help="Built public/ directory")
    args = parser.parse_args()

    pub_dir = Path(args.dir)
    if not pub_dir.exists():
        print(f"ERROR: {pub_dir} does not exist. Run Hugo build first.")
        sys.exit(2)

    print(f"🏠 Checking redesigned homepage in {pub_dir}...")
    failures = run_checks(pub_dir)
    if failures:
        print(f"\n❌ Homepage check FAILED ({len(failures)} issue(s)):")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)

    print("✅ Homepage check PASSED — all sections, CTAs, links, and styles verified.")
    sys.exit(0)


if __name__ == "__main__":
    main()
