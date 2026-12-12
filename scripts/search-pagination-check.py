#!/usr/bin/env python3
"""
SVCAF Search, Topic Browsing, Archives & Pagination Verification (Issue #6)
Verifies built Hugo output in public/ against Issue #6 acceptance criteria:
  1. PaperMod Fuse.js search (/search/) + index.json (English & CJK matches)
  2. Search link in header navigation (with Alt + / accesskey)
  3. Chronological archives (/archives/) grouped by year
  4. Visible numbered pagination on /posts/ (all 5 pages) and /tags/* with NO
     infinite-scroll script hiding .page-footer
  5. Accessible .pagination .page-current contrast (var(--theme), not var(--content))
     and >=44px touch targets
  6. Responsive topic filter chips and quick links (/tags/, /archives/, /search/)
     on /posts/ with every target resolving in public/

Usage: python3 scripts/search-pagination-check.py [--dir public/]
"""

import argparse
import glob
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).parent.parent
DEFAULT_PUBLIC = BASE_DIR / "public"
FUSE_JS_PATH = BASE_DIR / "themes" / "PaperMod" / "assets" / "js" / "fuse.basic.min.js"

REQUIRED_TOPIC_SLUGS = [
    "civic-education",
    "advocacy",
    "ai4legislation",
    "education-policy",
    "sffa-lawsuit",
    "community-events",
    "legal-rights",
]

REQUIRED_QUICK_LINKS = [
    "/tags/",
    "/archives/",
    "/search/",
]


def load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def load_built_css(pub: Path) -> str:
    css_files = sorted(glob.glob(str(pub / "assets" / "css" / "*.css")))
    return "\n".join(load_text(Path(f)) for f in css_files)


def target_exists(pub: Path, path: str) -> bool:
    clean = path.split("#", 1)[0].split("?", 1)[0]
    if not clean or clean == "/":
        return (pub / "index.html").is_file()
    rel = clean.lstrip("/")
    return (pub / rel).is_file() or (pub / rel / "index.html").is_file()


def check_fuse_queries(index_path: Path, search_js_text: str) -> list[str]:
    """Run PaperMod's bundled Fuse.js against index.json for English & CJK queries."""
    failures: list[str] = []
    node_bin = shutil.which("node")
    if not node_bin or not FUSE_JS_PATH.is_file():
        return failures

    # Verify fuseOpts made it into the compiled search bundle
    if "ignoreLocation" not in search_js_text and "ignorelocation" not in search_js_text:
        failures.append("Built search.js missing ignoreLocation Fuse option")
    if "0.3" not in search_js_text and ".3" not in search_js_text:
        failures.append("Built search.js missing threshold 0.3 Fuse option")

    script = r"""
const fs = require('fs');
const vm = require('vm');
const fuseCode = fs.readFileSync(process.argv[1], 'utf8');
const data = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const ctx = { console };
vm.createContext(ctx);
vm.runInContext(fuseCode, ctx);
const Fuse = ctx.Fuse || (ctx.window && ctx.window.Fuse);
if (typeof Fuse !== 'function') {
  console.error('Could not load Fuse constructor');
  process.exit(2);
}
const fuse = new Fuse(data, {
  isCaseSensitive: false,
  shouldSort: true,
  location: 0,
  distance: 1000,
  threshold: 0.3,
  minMatchCharLength: 1,
  ignoreLocation: true,
  keys: ['title', 'permalink', 'summary', 'content'],
});
const queries = ['SFFA', 'AI4Legislation', 'education', '哈佛', '教育', '立法'];
const summary = {};
for (const q of queries) {
  const res = fuse.search(q, { limit: 20 });
  summary[q] = res.length;
}
console.log(JSON.stringify(summary));
"""
    proc = subprocess.run(
        [node_bin, "-e", script, str(FUSE_JS_PATH), str(index_path)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        failures.append(f"Fuse.js query check failed to execute: {proc.stderr.strip()}")
        return failures

    try:
        counts = json.loads(proc.stdout.strip())
    except json.JSONDecodeError as exc:
        failures.append(f"Fuse.js query check returned invalid JSON: {exc}")
        return failures

    for query, count in counts.items():
        if count < 1:
            failures.append(f"Fuse.js query '{query}' returned 0 results against public/index.json")

    return failures


def run_checks(pub: Path) -> list[str]:
    failures: list[str] = []

    home_path = pub / "index.html"
    posts_path = pub / "posts" / "index.html"
    search_path = pub / "search" / "index.html"
    archives_path = pub / "archives" / "index.html"
    index_json_path = pub / "index.json"
    gallery_path = pub / "gallery" / "index.html"

    # 1. Search page & index.json
    if not search_path.is_file():
        failures.append(f"Missing built search page: {search_path}")
    else:
        search_html = load_text(search_path)
        for token in ("searchbox", "searchInput", "searchResults"):
            if token not in search_html:
                failures.append(f"/search/ page missing expected element: #{token}")
        if "index.json" not in search_html:
            failures.append("/search/ page missing preload/reference to index.json")
        if "English" not in search_html or "中文" not in search_html:
            failures.append("/search/ page missing bilingual placeholder (English / 中文)")
        search_js_files = sorted(glob.glob(str(pub / "assets" / "js" / "search*.js")))
        if not search_js_files:
            failures.append("Missing compiled PaperMod search JS bundle in public/assets/js/")
        else:
            search_js_text = load_text(Path(search_js_files[0]))
            if index_json_path.is_file():
                failures.extend(check_fuse_queries(index_json_path, search_js_text))

    if not index_json_path.is_file():
        failures.append(f"Missing search index: {index_json_path}")
    else:
        try:
            idx = json.loads(load_text(index_json_path))
        except json.JSONDecodeError as exc:
            failures.append(f"public/index.json is not valid JSON: {exc}")
            idx = []
        if not isinstance(idx, list) or len(idx) < 75:
            failures.append(f"public/index.json has too few entries: {len(idx) if isinstance(idx, list) else 'non-list'}")
        else:
            has_cjk = any(re.search(r"[\u4e00-\u9fff]", (item.get("title", "") + item.get("content", ""))) for item in idx)
            if not has_cjk:
                failures.append("public/index.json contains no Chinese (CJK) content")
            for item in idx:
                pl = item.get("permalink", "")
                if pl.endswith("/search/") or pl.endswith("/archives/"):
                    failures.append(f"public/index.json should exclude utility page: {pl}")

    # 2. Search in header navigation
    if not home_path.is_file():
        failures.append(f"Missing built homepage: {home_path}")
    else:
        home_html = load_text(home_path)
        if not re.search(r'href=[^\s>]*\/search\/?["\']?[^>]*>.*?Search', home_html, re.S):
            failures.append("Header navigation missing Search link to /search/")
        if not re.search(r'accesskey=["\']?/["\']?', home_html):
            failures.append("Header Search link missing accesskey='/' (Alt + /)")

    # 3. Chronological Archives (/archives/)
    if not archives_path.is_file():
        failures.append(f"Missing built archives page: {archives_path}")
    else:
        archives_html = load_text(archives_path)
        for year in ("2026", "2025", "2020", "2015"):
            if f'id={year}' not in archives_html and f'id="{year}"' not in archives_html:
                failures.append(f"/archives/ missing year section: {year}")
        archive_entries = len(re.findall(r'class=["\']?archive-entry\b', archives_html))
        if archive_entries < 75:
            failures.append(f"/archives/ has too few post entries ({archive_entries}, expected >= 75)")

    # 4. Pagination & No Infinite-Scroll Footer Trap
    if not posts_path.is_file():
        failures.append(f"Missing built posts page: {posts_path}")
    else:
        posts_html = load_text(posts_path)

        # Must NOT have infinite-scroll hiding .page-footer
        if "scroll-sentinel" in posts_html or "pageFooter" in posts_html:
            failures.append("/posts/ still contains infinite-scroll script hiding .page-footer")
        if re.search(r'\.page-footer["\']?\).*?display\s*=\s*["\']none["\']', posts_html, re.S):
            failures.append("/posts/ still hides .page-footer via inline JS (display='none')")

        if home_path.is_file():
            home_html = load_text(home_path)
            if "scroll-sentinel" in home_html:
                failures.append("Homepage still contains infinite-scroll script")
            if "heroCarousel" not in home_html:
                failures.append("Homepage missing heroCarousel script/markup")
            if "menu-toggle" not in home_html:
                failures.append("Homepage missing mobile menu-toggle script/markup")

        if gallery_path.is_file():
            gallery_html = load_text(gallery_path)
            if "openLightbox" not in gallery_html:
                failures.append("Gallery page missing openLightbox script (regressed extend_footer.html)")

        # Must have visible numbered pagination on /posts/ linking to pages 2..5
        if not re.search(r'<nav\b[^>]*class=["\']?pagination\b', posts_html):
            failures.append("/posts/ missing <nav class='pagination'>")
        if not re.search(r'class=["\']?page-current\b', posts_html):
            failures.append("/posts/ pagination missing .page-current indicator")
        for page_num in (2, 3, 4, 5):
            if f"/posts/page/{page_num}/" not in posts_html:
                failures.append(f"/posts/ pagination missing link to /posts/page/{page_num}/")
            page_file = pub / "posts" / "page" / str(page_num) / "index.html"
            if not page_file.is_file():
                failures.append(f"Missing paginated posts page: {page_file}")
            else:
                page_html = load_text(page_file)
                if not re.search(r'class=["\']?prev\b', page_html):
                    failures.append(f"/posts/page/{page_num}/ missing previous page link (.prev)")

        # Tag pagination check (civic-education has >20 posts -> multiple pages)
        tag_page1 = pub / "tags" / "civic-education" / "index.html"
        tag_page2 = pub / "tags" / "civic-education" / "page" / "2" / "index.html"
        if not tag_page1.is_file() or not tag_page2.is_file():
            failures.append("Missing paginated tag pages for /tags/civic-education/")
        else:
            tag_html = load_text(tag_page1)
            if "/tags/civic-education/page/2/" not in tag_html:
                failures.append("/tags/civic-education/ missing pagination link to page 2")

        # 6. Topic Filter Chips & Quick Links on /posts/
        if "topic-filter-bar" not in posts_html:
            failures.append("/posts/ missing .topic-filter-bar container")

        for slug in REQUIRED_TOPIC_SLUGS:
            href = f"/tags/{slug}/"
            if href not in posts_html:
                failures.append(f"/posts/ topic filter missing link to {href}")
            if not target_exists(pub, href):
                failures.append(f"Topic filter target does not exist in public/: {href}")

        for quick_href in REQUIRED_QUICK_LINKS:
            if not re.search(rf'href=["\']?[^"\'\s>]*{re.escape(quick_href)}["\']?', posts_html):
                failures.append(f"/posts/ missing quick link to {quick_href}")
            if not target_exists(pub, quick_href):
                failures.append(f"Quick link target does not exist in public/: {quick_href}")

    # 5. CSS Contrast & Touch Target checks
    built_css = load_built_css(pub)
    page_current_rules = re.findall(r"\.pagination\s+\.page-current\{([^}]*)\}", built_css)
    if not page_current_rules:
        failures.append("Built CSS missing .pagination .page-current rule")
    else:
        combined_current = ";".join(page_current_rules)
        if "var(--content)" in combined_current:
            failures.append(".pagination .page-current still uses var(--content) (dark-on-dark contrast bug)")
        if "var(--theme)" not in combined_current:
            failures.append(".pagination .page-current does not set color: var(--theme)")

    # Check 44px touch targets on pagination links
    pag_link_rules = re.findall(r"\.pagination\s+a[^\{]*\{([^}]*)\}", built_css)
    combined_pag_links = ";".join(pag_link_rules)
    if "min-width:44px" not in combined_pag_links or "min-height:44px" not in combined_pag_links:
        failures.append("Pagination links missing min-width:44px / min-height:44px touch targets")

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
        print(f"FAIL: {len(failures)} search/pagination check(s) failed:")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)

    print("PASS: All search, archives, topic filter, and pagination checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
