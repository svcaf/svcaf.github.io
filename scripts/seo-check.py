#!/usr/bin/env python3
"""
SVCAF SEO, Structured Data (JSON-LD), robots.txt, Sitemap, 404 & Analytics Check (Issue #17)

Verifies built Hugo output in public/ for:
  1. public/robots.txt exists with User-agent: *, Allow: /, and Sitemap: https://svcaf.org/sitemap.xml,
     and public/sitemap.xml exists and is well-formed XML.
  2. public/index.html contains valid parseable JSON-LD with @type == "NGO",
     taxID == "47-3798752", alternateName including "SVCAF" & "硅谷华人协会基金会",
     San Jose PostalAddress, nonprofitStatus, foundingDate, email, logo, and sameAs links.
  3. Sample article pages (public/posts/actions4liang/index.html and
     public/projects/public-safety/subway-response-and-fare-evasion/index.html) — plus
     all article pages under posts/ and projects/ — contain valid parseable
     NewsArticle/Article JSON-LD with required fields, and every JSON-LD block across
     public/ parses cleanly with json.loads.
  4. public/404.html renders the bilingual recovery UI ("Page Not Found" + "页面未找到")
     with prominent Search CTA (/search/) and quick-recovery links (/, /projects/public-safety/,
     /programs/, /posts/, /donate/, /about/) — not the bare PaperMod 404 stub.
  5. Zero analytics scripts (cloudflareinsights.com / beacon.min.js / data-cf-beacon)
     are emitted by default when cloudflareAnalyticsToken is unset.

Usage:
  python3 scripts/seo-check.py [--dir public/]
"""

import argparse
import glob
import json
import re
import sys
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
DEFAULT_PUBLIC = BASE_DIR / "public"

EXPECTED_SAME_AS = {
    "https://x.com/svcaf_official",
    "https://www.youtube.com/@svca6924",
    "https://www.facebook.com/svcafoundation",
    "https://discord.gg/9eNxw3HYYJ",
}

SAMPLE_ARTICLES = (
    "posts/actions4liang/index.html",
    "projects/public-safety/subway-response-and-fare-evasion/index.html",
)

REQUIRED_404_LINKS = (
    "/search/",
    "/",
    "/projects/public-safety/",
    "/programs/",
    "/posts/",
    "/donate/",
    "/about/",
)

ANALYTICS_MARKERS = (
    "cloudflareinsights.com",
    "beacon.min.js",
    "data-cf-beacon",
)


class PageInspector(HTMLParser):
    """Extract JSON-LD script blocks, links, and structural signals from HTML."""

    def __init__(self):
        super().__init__()
        self.in_ldjson = False
        self._buf: list[str] = []
        self.jsonld_raw: list[str] = []
        self.links: list[str] = []
        self.is_redirect = False
        self.has_bare_not_found = False
        self.has_svcaf_404 = False

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        if tag == "meta" and (attr.get("http-equiv") or "").lower() == "refresh":
            self.is_redirect = True
        if tag == "script":
            stype = (attr.get("type") or "").strip().lower()
            if stype == "application/ld+json":
                self.in_ldjson = True
                self._buf = []
        if tag == "a":
            href = (attr.get("href") or "").strip()
            if href:
                self.links.append(href)
        cls = set((attr.get("class") or "").split())
        if "not-found" in cls:
            self.has_bare_not_found = True
        if "svcaf-404" in cls:
            self.has_svcaf_404 = True

    def handle_data(self, data):
        if self.in_ldjson:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.in_ldjson:
            self.in_ldjson = False
            self.jsonld_raw.append("".join(self._buf).strip())
            self._buf = []


def parse_page(path: Path) -> tuple[str, PageInspector, list[dict], list[str]]:
    raw = path.read_text(encoding="utf-8", errors="replace")
    inspector = PageInspector()
    inspector.feed(raw)
    parsed: list[dict] = []
    errors: list[str] = []
    for idx, block in enumerate(inspector.jsonld_raw):
        try:
            obj = json.loads(block)
            if isinstance(obj, dict):
                parsed.append(obj)
            elif isinstance(obj, list):
                for item in obj:
                    if isinstance(item, dict):
                        parsed.append(item)
            else:
                errors.append(f"JSON-LD block #{idx} parsed to non-object type {type(obj).__name__}")
        except json.JSONDecodeError as exc:
            errors.append(f"JSON-LD block #{idx} invalid JSON: {exc}")
    return raw, inspector, parsed, errors


def check_robots_and_sitemap(pub: Path, failures: list[str]) -> None:
    robots_path = pub / "robots.txt"
    if not robots_path.is_file():
        failures.append("Missing public/robots.txt (enableRobotsTXT = true and layouts/robots.txt required)")
    else:
        robots = robots_path.read_text(encoding="utf-8", errors="replace")
        if not re.search(r"(?m)^User-agent:\s*\*\s*$", robots):
            failures.append("public/robots.txt missing 'User-agent: *'")
        if not re.search(r"(?m)^Allow:\s*/\s*$", robots):
            failures.append("public/robots.txt missing 'Allow: /'")
        if not re.search(r"(?m)^Sitemap:\s*https://svcaf\.org/sitemap\.xml\s*$", robots):
            failures.append("public/robots.txt missing 'Sitemap: https://svcaf.org/sitemap.xml'")

    sitemap_path = pub / "sitemap.xml"
    if not sitemap_path.is_file():
        failures.append("Missing public/sitemap.xml")
    else:
        try:
            tree = ET.parse(sitemap_path)
            root = tree.getroot()
            if not root.tag.endswith("urlset"):
                failures.append(f"public/sitemap.xml root element expected urlset, got {root.tag}")
            locs = [el.text for el in root.iter() if el.tag.endswith("loc") and el.text]
            if len(locs) < 20:
                failures.append(f"public/sitemap.xml has unexpectedly few URLs ({len(locs)})")
            if "https://svcaf.org/" not in locs:
                failures.append("public/sitemap.xml missing homepage URL https://svcaf.org/")
        except ET.ParseError as exc:
            failures.append(f"public/sitemap.xml is not valid XML: {exc}")


def check_homepage_ngo_schema(pub: Path, failures: list[str]) -> None:
    home_path = pub / "index.html"
    if not home_path.is_file():
        failures.append("Missing public/index.html")
        return

    _, _, blocks, parse_errs = parse_page(home_path)
    for err in parse_errs:
        failures.append(f"index.html: {err}")

    ngo_blocks = [b for b in blocks if b.get("@type") == "NGO"]
    if not ngo_blocks:
        failures.append("index.html: missing JSON-LD block with @type == 'NGO'")
        return

    ngo = ngo_blocks[0]
    if ngo.get("@context") != "https://schema.org":
        failures.append(f"index.html NGO JSON-LD: expected @context 'https://schema.org', got {ngo.get('@context')!r}")
    if ngo.get("name") != "Silicon Valley Chinese Association Foundation":
        failures.append(f"index.html NGO JSON-LD: unexpected name {ngo.get('name')!r}")

    alt = ngo.get("alternateName")
    alt_list = alt if isinstance(alt, list) else ([alt] if isinstance(alt, str) else [])
    for expected_alt in ("SVCAF", "硅谷华人协会基金会"):
        if expected_alt not in alt_list:
            failures.append(f"index.html NGO JSON-LD: alternateName missing {expected_alt!r} (got {alt!r})")

    if ngo.get("url") != "https://svcaf.org/":
        failures.append(f"index.html NGO JSON-LD: expected url 'https://svcaf.org/', got {ngo.get('url')!r}")
    if ngo.get("logo") != "https://svcaf.org/images/logo.jpg":
        failures.append(f"index.html NGO JSON-LD: expected logo 'https://svcaf.org/images/logo.jpg', got {ngo.get('logo')!r}")
    if ngo.get("foundingDate") != "2015-04":
        failures.append(f"index.html NGO JSON-LD: expected foundingDate '2015-04', got {ngo.get('foundingDate')!r}")
    if ngo.get("taxID") != "47-3798752":
        failures.append(f"index.html NGO JSON-LD: expected taxID '47-3798752', got {ngo.get('taxID')!r}")
    if ngo.get("nonprofitStatus") != "https://schema.org/Nonprofit501c3":
        failures.append(
            f"index.html NGO JSON-LD: expected nonprofitStatus 'https://schema.org/Nonprofit501c3', "
            f"got {ngo.get('nonprofitStatus')!r}"
        )
    if ngo.get("email") != "info@svcaf.org":
        failures.append(f"index.html NGO JSON-LD: expected email 'info@svcaf.org', got {ngo.get('email')!r}")

    addr = ngo.get("address")
    if not isinstance(addr, dict):
        failures.append(f"index.html NGO JSON-LD: missing PostalAddress object (got {addr!r})")
    else:
        expected_addr = {
            "@type": "PostalAddress",
            "streetAddress": "1631 N 1st St, Ste 100",
            "addressLocality": "San Jose",
            "addressRegion": "CA",
            "postalCode": "95112",
            "addressCountry": "US",
        }
        for k, v in expected_addr.items():
            if addr.get(k) != v:
                failures.append(f"index.html NGO JSON-LD address.{k}: expected {v!r}, got {addr.get(k)!r}")

    same_as = ngo.get("sameAs")
    if not isinstance(same_as, list):
        failures.append(f"index.html NGO JSON-LD: sameAs must be a list, got {same_as!r}")
    else:
        same_as_set = set(same_as)
        missing_social = EXPECTED_SAME_AS - same_as_set
        if missing_social:
            failures.append(f"index.html NGO JSON-LD: sameAs missing social URL(s): {sorted(missing_social)}")
        for item in same_as:
            if not isinstance(item, str) or not item.startswith("https://"):
                failures.append(f"index.html NGO JSON-LD: sameAs contains non-HTTPS entry {item!r}")


def validate_article_schema(rel: str, blocks: list[dict], failures: list[str]) -> None:
    article_blocks = [b for b in blocks if b.get("@type") in ("Article", "NewsArticle")]
    if not article_blocks:
        failures.append(f"{rel}: missing JSON-LD block with @type 'NewsArticle' or 'Article'")
        return

    art = article_blocks[0]
    if art.get("@context") != "https://schema.org":
        failures.append(f"{rel}: Article JSON-LD @context expected 'https://schema.org', got {art.get('@context')!r}")
    for req_key in ("headline", "datePublished", "dateModified", "description", "image"):
        val = art.get(req_key)
        if not isinstance(val, str) or not val.strip():
            failures.append(f"{rel}: Article JSON-LD missing non-empty '{req_key}' (got {val!r})")

    img = art.get("image") or ""
    if isinstance(img, str) and not img.startswith("https://svcaf.org/"):
        failures.append(f"{rel}: Article JSON-LD image expected absolute SVCAF URL, got {img!r}")

    author = art.get("author")
    if isinstance(author, dict):
        if not author.get("name"):
            failures.append(f"{rel}: Article JSON-LD author missing 'name'")
    elif isinstance(author, list) and author:
        if not all(isinstance(a, dict) and a.get("name") for a in author):
            failures.append(f"{rel}: Article JSON-LD author list has entry missing 'name'")
    else:
        failures.append(f"{rel}: Article JSON-LD missing valid 'author' (got {author!r})")

    pub = art.get("publisher")
    if not isinstance(pub, dict) or pub.get("@type") != "NGO":
        failures.append(f"{rel}: Article JSON-LD publisher must reference SVCAF NGO (@type: 'NGO'), got {pub!r}")
    else:
        if pub.get("name") != "Silicon Valley Chinese Association Foundation":
            failures.append(f"{rel}: Article JSON-LD publisher.name unexpected: {pub.get('name')!r}")
        logo = pub.get("logo")
        if not isinstance(logo, dict) or logo.get("url") != "https://svcaf.org/images/logo.jpg":
            failures.append(f"{rel}: Article JSON-LD publisher.logo.url unexpected: {logo!r}")

    main_entity = art.get("mainEntityOfPage")
    if not isinstance(main_entity, dict) or not (main_entity.get("@id") or "").startswith("https://svcaf.org/"):
        failures.append(f"{rel}: Article JSON-LD mainEntityOfPage.@id invalid: {main_entity!r}")


def check_articles_and_all_jsonld(pub: Path, failures: list[str]) -> tuple[int, int]:
    for rel in SAMPLE_ARTICLES:
        p = pub / rel
        if not p.is_file():
            failures.append(f"Missing expected sample article page: public/{rel}")
            continue
        _, _, blocks, parse_errs = parse_page(p)
        for err in parse_errs:
            failures.append(f"{rel}: {err}")
        validate_article_schema(rel, blocks, failures)

    total_pages = 0
    article_pages = 0
    for html_path in sorted(pub.rglob("*.html")):
        rel = html_path.relative_to(pub).as_posix()
        raw, inspector, blocks, parse_errs = parse_page(html_path)
        if inspector.is_redirect:
            continue
        total_pages += 1

        for err in parse_errs:
            failures.append(f"{rel}: {err}")

        # Zero analytics scripts by default when token is unset
        for marker in ANALYTICS_MARKERS:
            if marker in raw:
                failures.append(f"{rel}: unexpected analytics marker {marker!r} emitted when token is unset")

        # Validate Article/NewsArticle schema on all regular post & project leaf pages
        is_post_leaf = (
            rel.startswith("posts/")
            and rel != "posts/index.html"
            and not rel.startswith("posts/page/")
        )
        is_project_leaf = (
            rel.startswith("projects/")
            and rel.count("/") >= 3
            and not rel.endswith("/page/index.html")
            and "/page/" not in rel
        )
        if is_post_leaf or is_project_leaf:
            article_pages += 1
            validate_article_schema(rel, blocks, failures)

    return total_pages, article_pages


def check_404_page(pub: Path, failures: list[str]) -> None:
    p404 = pub / "404.html"
    if not p404.is_file():
        failures.append("Missing public/404.html")
        return

    raw, inspector, _, parse_errs = parse_page(p404)
    for err in parse_errs:
        failures.append(f"404.html: {err}")

    if inspector.has_bare_not_found and not inspector.has_svcaf_404:
        failures.append("404.html still renders bare PaperMod .not-found stub instead of custom bilingual recovery page")
    if not inspector.has_svcaf_404:
        failures.append("404.html missing .svcaf-404 recovery container")

    for phrase in ("Page Not Found", "页面未找到"):
        if phrase not in raw:
            failures.append(f"404.html missing bilingual heading text: {phrase!r}")

    link_set = set(inspector.links)
    for req_href in REQUIRED_404_LINKS:
        if req_href not in link_set:
            failures.append(f"404.html missing required recovery link: {req_href}")

    # Verify CSS rules for 404 page are compiled into stylesheet
    css_files = sorted(glob.glob(str(pub / "assets" / "css" / "*.css")))
    built_css = "\n".join(Path(f).read_text(encoding="utf-8", errors="replace") for f in css_files)
    if ".svcaf-404" not in built_css:
        failures.append("Built CSS missing .svcaf-404 styles (assets/css/extended/seo-and-404.css)")
    if ".svcaf-404-cta-primary" not in built_css:
        failures.append("Built CSS missing .svcaf-404-cta-primary styles")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", default=str(DEFAULT_PUBLIC))
    args = parser.parse_args()

    pub = Path(args.dir)
    if not pub.is_dir():
        print(f"ERROR: {pub} does not exist. Run Hugo build first.", file=sys.stderr)
        sys.exit(2)

    failures: list[str] = []

    check_robots_and_sitemap(pub, failures)
    check_homepage_ngo_schema(pub, failures)
    total_pages, article_pages = check_articles_and_all_jsonld(pub, failures)
    check_404_page(pub, failures)

    print(
        f"Checked robots.txt, sitemap.xml, 404.html, homepage NGO JSON-LD, and "
        f"{total_pages} HTML pages ({article_pages} posts/projects articles)."
    )

    if failures:
        print(f"\nFAIL: {len(failures)} SEO/schema/404 check(s) failed:")
        for f in failures[:40]:
            print(f"  - {f}")
        if len(failures) > 40:
            print(f"  ... and {len(failures) - 40} more")
        sys.exit(1)

    print("PASS: All SEO, Schema.org JSON-LD, robots.txt, 404, and zero-analytics checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
