#!/usr/bin/env python3
"""
SVCAF Donate & Get Involved Verification Script (Issue #5)

Verifies built Hugo output in public/ and source markdown in content/ against
Issue #5 acceptance criteria:
  1. Modernized /donate/ page (hideMeta, 501(c)(3) + EIN 47-3798752 trust banner,
     Zelle 0% fee + pre-filled receipt mailto, Corporate Employer Matching with
     Benevity/YourCause/CyberGrants + valid matching guide link, Check by Mail,
     Online/Wire/Stock/DAF note, all 6 sponsorship cards including Emerald ($5,000) &
     Founders' Circle ($10,000) with IRS-friendly WeChat sponsor recognition, link to /get-involved/)
  2. Dedicated /get-involved/ page (hideMeta, bilingual intro, 4 volunteer role cards,
     pre-filled volunteer signup mailto CTA, verified Discord 9eNxw3HYYJ, X/YouTube/Facebook
     links, cross-links to /donate/ and /projects/public-safety/)
  3. Clean Hugo alias redirects for /volunteer/ and /join-us/ -> /get-involved/
     (plus preserved /donations/ and /pages/donations/ -> /donate/)
  4. Header Donate CTA pill CSS rules in built stylesheet (desktop + mobile + dark mode)
  5. Strict static-site hygiene: zero <form>, <script>, <iframe>, hardcoded svcaf.org
     links, or stale Discord links in markdown; all internal links resolve; HTTP 200
     verification via ephemeral in-process HTTP server.

Usage: python3 scripts/donate-involved-check.py [--dir public/]
"""

import argparse
import functools
import glob
import html as html_lib
import http.server
import re
import socketserver
import sys
import threading
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

BASE_DIR = Path(__file__).parent.parent
DEFAULT_PUBLIC = BASE_DIR / "public"

MATCHING_GUIDE_PATH = (
    "/posts/%e9%80%9a%e8%bf%87%e9%9b%87%e4%b8%bb%e6%8a%8a%e4%b9%89%e5%b7%a5"
    "%e5%b0%8f%e6%97%b6%e6%8d%a2%e9%92%b1%e6%8d%90%e9%9d%9e%e7%9b%88%e5%88%a9"
    "%e7%bb%84%e7%bb%87/"
)


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):  # noqa: A002
        return


class _ReuseTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True


class _SponsorshipParser(HTMLParser):
    """Parse .sponsorship-card items and .sponsorship-footnote cleanly via HTML DOM."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cards: list[dict[str, object]] = []
        self.footnote_text: list[str] = []
        self.footnote_hrefs: list[str] = []
        self._stack: list[tuple[str, set[str]]] = []
        self._cur_card: dict[str, object] | None = None
        self._in_card_depth = 0
        self._in_tier = False
        self._in_subtitle = False
        self._in_pill = False
        self._in_li = False
        self._cur_li: list[str] = []
        self._cur_pill: list[str] = []
        self._in_footnote_depth = 0

    @staticmethod
    def _normalize(text: str) -> str:
        return re.sub(r"\s+", " ", text.replace("\u2019", "'")).strip()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        classes = set((attr_map.get("class") or "").split())
        self._stack.append((tag, classes))

        if "sponsorship-card" in classes and self._cur_card is None:
            self._cur_card = {
                "classes": classes,
                "tier": "",
                "subtitle": "",
                "prices": [],
                "benefits": [],
            }
            self._in_card_depth = len(self._stack)
        elif self._cur_card is not None:
            if "sponsorship-tier" in classes:
                self._in_tier = True
            elif "sponsorship-subtitle" in classes:
                self._in_subtitle = True
            elif "sponsorship-price-pill" in classes:
                self._in_pill = True
                self._cur_pill = []
            elif tag == "li":
                self._in_li = True
                self._cur_li = []

        if "sponsorship-footnote" in classes and self._in_footnote_depth == 0:
            self._in_footnote_depth = len(self._stack)
        if self._in_footnote_depth > 0 and tag == "a" and attr_map.get("href"):
            self.footnote_hrefs.append(attr_map["href"])

    def handle_endtag(self, tag: str) -> None:
        if not self._stack:
            return
        # Pop matching tag cleanly (handles void elements omitted from endtag)
        while self._stack:
            popped_tag, classes = self._stack.pop()
            if self._cur_card is not None:
                if "sponsorship-tier" in classes:
                    self._in_tier = False
                if "sponsorship-subtitle" in classes:
                    self._in_subtitle = False
                if "sponsorship-price-pill" in classes and self._in_pill:
                    self._in_pill = False
                    val = self._normalize("".join(self._cur_pill))
                    if val:
                        self._cur_card["prices"].append(val)
                if popped_tag == "li" and self._in_li:
                    self._in_li = False
                    val = self._normalize("".join(self._cur_li))
                    if val:
                        self._cur_card["benefits"].append(val)
                if len(self._stack) < self._in_card_depth:
                    self._cur_card["tier"] = self._normalize(str(self._cur_card["tier"]))
                    self._cur_card["subtitle"] = self._normalize(str(self._cur_card["subtitle"]))
                    self.cards.append(self._cur_card)
                    self._cur_card = None
                    self._in_card_depth = 0
            if self._in_footnote_depth > 0 and len(self._stack) < self._in_footnote_depth:
                self._in_footnote_depth = 0
            if popped_tag == tag:
                break

    def handle_data(self, data: str) -> None:
        if self._cur_card is not None:
            if self._in_tier:
                self._cur_card["tier"] = str(self._cur_card["tier"]) + data
            elif self._in_subtitle:
                self._cur_card["subtitle"] = str(self._cur_card["subtitle"]) + data
            elif self._in_pill:
                self._cur_pill.append(data)
            elif self._in_li:
                self._cur_li.append(data)
        if self._in_footnote_depth > 0:
            self.footnote_text.append(data)


def parse_sponsorship_section(html: str) -> _SponsorshipParser:
    parser = _SponsorshipParser()
    parser.feed(html)
    parser.close()
    return parser


def load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def load_built_css(pub: Path) -> str:
    css_files = sorted(glob.glob(str(pub / "assets" / "css" / "*.css")))
    return "\n".join(load_text(Path(f)) for f in css_files)


def extract_hrefs(html: str) -> list[str]:
    hrefs: list[str] = []
    for match in re.finditer(r'\bhref=(?:"([^"]+)"|\'([^\']+)\'|([^\s>]+))', html):
        href = match.group(1) or match.group(2) or match.group(3) or ""
        hrefs.append(href)
    return hrefs


def resolve_internal_link(pub: Path, href: str) -> bool:
    if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
        return True
    parsed = urlparse(href)
    if parsed.scheme in ("http", "https"):
        if parsed.netloc not in ("svcaf.org", "www.svcaf.org"):
            return True
        path = parsed.path
    elif not parsed.scheme and href.startswith("/"):
        path = parsed.path
    else:
        return True

    decoded = unquote(path).lstrip("/")
    if not decoded:
        return (pub / "index.html").exists()

    target = pub / decoded
    if target.is_file():
        return True
    if target.is_dir() and (target / "index.html").is_file():
        return True
    return False


def check_http_routes(pub: Path, routes: list[str]) -> list[str]:
    failures: list[str] = []
    handler = functools.partial(_QuietHandler, directory=str(pub))
    server = _ReuseTCPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        for route in routes:
            url = f"http://127.0.0.1:{port}{route}"
            try:
                with urllib.request.urlopen(url, timeout=5) as resp:
                    if resp.status != 200:
                        failures.append(f"HTTP {resp.status} for {route} (expected 200)")
            except urllib.error.HTTPError as exc:
                failures.append(f"HTTP {exc.code} for {route} (expected 200)")
            except Exception as exc:  # pragma: no cover
                failures.append(f"HTTP request failed for {route}: {exc}")
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
    return failures


def check_source_markdown(failures: list[str]) -> None:
    donate_md = BASE_DIR / "content" / "donate.md"
    involved_md = BASE_DIR / "content" / "get-involved.md"

    for md_path in (donate_md, involved_md):
        if not md_path.exists():
            failures.append(f"Missing required markdown file: {md_path.relative_to(BASE_DIR)}")
            continue
        text = load_text(md_path)
        rel = md_path.relative_to(BASE_DIR)

        if not re.search(r"^hideMeta:\s*true\b", text, re.M):
            failures.append(f"{rel}: missing 'hideMeta: true' in frontmatter")
        if not re.search(r"^description:\s*\S+", text, re.M):
            failures.append(f"{rel}: missing 'description' in frontmatter")

        body = re.sub(r"\A---.*?---\s*", "", text, count=1, flags=re.S)
        for forbidden in ("<form", "<script", "<iframe"):
            if re.search(forbidden, body, re.I):
                failures.append(f"{rel}: forbidden raw HTML tag '{forbidden}' found in markdown")

        if re.search(r"https?://(?:www\.)?svcaf\.org", body, re.I):
            failures.append(f"{rel}: hardcoded https://svcaf.org URL found (use root-relative paths)")

        if "yXnx9xnP" in text:
            failures.append(f"{rel}: stale Discord invite 'yXnx9xnP' found")


def run_checks(pub: Path) -> list[str]:
    failures: list[str] = []

    check_source_markdown(failures)

    donate_path = pub / "donate" / "index.html"
    involved_path = pub / "get-involved" / "index.html"
    volunteer_alias = pub / "volunteer" / "index.html"
    join_us_alias = pub / "join-us" / "index.html"
    donations_alias = pub / "donations" / "index.html"
    pages_donations_alias = pub / "pages" / "donations" / "index.html"

    for p in (donate_path, involved_path):
        if not p.exists():
            failures.append(f"Missing built page: {p}")

    for alias_path, expected_target in (
        (volunteer_alias, "/get-involved/"),
        (join_us_alias, "/get-involved/"),
        (donations_alias, "/donate/"),
        (pages_donations_alias, "/donate/"),
    ):
        if not alias_path.exists():
            failures.append(f"Missing alias redirect page: {alias_path}")
        else:
            alias_html = load_text(alias_path)
            if expected_target not in alias_html:
                failures.append(
                    f"Alias page {alias_path} does not redirect to {expected_target}"
                )

    if not donate_path.exists() or not involved_path.exists():
        return failures

    donate_html = load_text(donate_path)
    involved_html = load_text(involved_path)
    built_css = load_built_css(pub)

    # 1. /donate/ checks
    if 'class="post-meta"' in donate_html or "class=post-meta" in donate_html:
        failures.append("/donate/: post-meta still rendered (hideMeta: true not effective)")

    if "501(c)(3)" not in donate_html:
        failures.append("/donate/: missing 501(c)(3) tax-exempt status")
    if "47-3798752" not in donate_html:
        failures.append("/donate/: missing EIN 47-3798752")
    if not re.search(r"[\u4e00-\u9fff]", donate_html):
        failures.append("/donate/: missing Chinese bilingual content")
    if "di-trust-banner" not in donate_html:
        failures.append("/donate/: missing .di-trust-banner trust banner")

    # Zelle + pre-filled receipt mailto
    if "Zelle" not in donate_html or "info@svcaf.org" not in donate_html:
        failures.append("/donate/: missing Zelle section or info@svcaf.org")
    if "Silicon Valley Chinese Association Foundation" not in donate_html:
        failures.append("/donate/: missing recipient name Silicon Valley Chinese Association Foundation")
    if not re.search(
        r"mailto:info@svcaf\.org\?subject=SVCAF%20Donation%20Receipt%20Request&(?:amp;)?body=",
        donate_html,
    ):
        failures.append("/donate/: missing pre-filled Zelle receipt mailto link")

    # PayPal online donation option (Issue #2)
    expected_paypal_url = "https://www.paypal.com/donate/?hosted_button_id=RQS74MEBDQR68"
    if expected_paypal_url not in donate_html:
        failures.append(f"/donate/: missing verified PayPal Donate URL ({expected_paypal_url})")
    if "pixel.gif" in donate_html:
        failures.append("/donate/: contains PayPal tracking pixel (pixel.gif must be omitted)")
    if ".di-btn--paypal" not in built_css:
        failures.append("Built CSS missing PayPal CTA button styling (.di-btn--paypal)")

    # Corporate Employer Matching
    for kw in ("Benevity", "YourCause", "CyberGrants"):
        if kw not in donate_html:
            failures.append(f"/donate/: corporate matching section missing '{kw}'")
    donate_hrefs = extract_hrefs(donate_html)
    has_matching_guide_link = any(
        unquote(h).rstrip("/") == unquote(MATCHING_GUIDE_PATH).rstrip("/")
        for h in donate_hrefs
    )
    if not has_matching_guide_link:
        failures.append(
            f"/donate/: missing link to SVCAF employer-matching guide ({MATCHING_GUIDE_PATH})"
        )

    # Check by Mail
    if "1631 N 1st St, Ste 100, San Jose, CA 95112" not in donate_html:
        failures.append("/donate/: missing mailing address 1631 N 1st St, Ste 100, San Jose, CA 95112")

    # Online Card / Recurring / Wire / Stock / DAF note
    for kw in ("DAF", "stock", "wire"):
        if not re.search(kw, donate_html, re.I):
            failures.append(f"/donate/: online/major gifts callout missing '{kw}' mention")

    # Sponsorship cards (6 cards parsed via DOM by .sponsorship-tier heading)
    if "sponsorship-grid" not in donate_html:
        failures.append("/donate/: missing .sponsorship-grid container")
    parsed_sp = parse_sponsorship_section(donate_html)
    if len(parsed_sp.cards) != 6:
        failures.append(
            f"/donate/: expected 6 .sponsorship-card items, found {len(parsed_sp.cards)}"
        )

    def find_card_by_tier(prefix: str) -> dict[str, object] | None:
        for card in parsed_sp.cards:
            if str(card["tier"]).startswith(prefix):
                return card
        return None

    for expected_tier in ("Silver", "Gold", "Platinum", "Diamond", "Emerald", "Founders' Circle"):
        if find_card_by_tier(expected_tier) is None:
            failures.append(f"/donate/: missing sponsorship tier card '{expected_tier}'")

    # Validate Emerald ($5,000) and Founders' Circle ($10,000) independently by tier heading
    rigid_quota_re = re.compile(r"\b\d+\s*(?:x|×|times?)\s*/?\s*(?:month|year|quarter)\b", re.I)
    for tier_name, req_sub, req_zh_tier, req_price, req_class, extra_kw in (
        (
            "Emerald",
            "Community Champion",
            "翡翠",
            "Annual: $5,000",
            "sponsorship-card--emerald",
            "Periodic sponsor recognition",
        ),
        (
            "Founders' Circle",
            "Community Visionary",
            "创始贤达",
            "Annual: $10,000",
            "sponsorship-card--founders",
            "dedicated sponsor spotlight",
        ),
    ):
        card = find_card_by_tier(tier_name)
        if card is None:
            continue
        if req_class not in card["classes"]:
            failures.append(f"/donate/: {tier_name} card missing modifier class '{req_class}'")
        if req_zh_tier not in str(card["tier"]):
            failures.append(f"/donate/: {tier_name} tier heading missing Chinese label '{req_zh_tier}'")
        if req_sub not in str(card["subtitle"]):
            failures.append(f"/donate/: {tier_name} card missing subtitle '{req_sub}'")
        if card["prices"] != [req_price]:
            failures.append(
                f"/donate/: {tier_name} card expected exact pricing [{req_price!r}], got {card['prices']!r}"
            )
        benefits_list: list[str] = card["benefits"]  # type: ignore[assignment]
        benefits_joined = " ".join(benefits_list)
        if not any(
            re.search(r"WeChat\s+(?:community\s+)?groups?", b, re.I) and "SVCAF 微信社群" in b
            for b in benefits_list
        ):
            failures.append(
                f"/donate/: {tier_name} card missing bilingual WeChat community group recognition benefit"
            )
        if not any(
            re.search(r"WeChat\s+(?:Official\s+Account\s+)?articles?", b, re.I) and "微信公众号文章" in b
            for b in benefits_list
        ):
            failures.append(
                f"/donate/: {tier_name} card missing bilingual WeChat Official Account article recognition benefit"
            )
        if extra_kw.lower() not in benefits_joined.lower():
            failures.append(f"/donate/: {tier_name} card missing expected benefit phrase '{extra_kw}'")
        if rigid_quota_re.search(benefits_joined):
            failures.append(f"/donate/: {tier_name} card contains rigid numerical frequency quota")
        if re.search(r"\badvertisement|\badvertising|(?<!不含)广告", benefits_joined, re.I):
            failures.append(
                f"/donate/: {tier_name} card uses commercial advertisement wording (use IRS-friendly acknowledgment wording)"
            )

    # IRS 501(c)(3)-friendly sponsor acknowledgment footnote & pre-filled inquiry CTA
    footnote_txt = re.sub(r"\s+", " ", "".join(parsed_sp.footnote_text)).strip()
    if not footnote_txt:
        failures.append("/donate/: missing .sponsorship-footnote element or text")
    else:
        for req_phrase in (
            "513(i)",
            "neutral sponsor acknowledgments",
            "fair market value",
            "客观的赞助商鸣谢",
            "公允市场价值",
        ):
            if req_phrase.lower() not in footnote_txt.lower():
                failures.append(f"/donate/: .sponsorship-footnote missing '{req_phrase}'")
        if re.search(r"\badvertisement|\badvertising|(?<!不含)广告", footnote_txt, re.I):
            failures.append("/donate/: .sponsorship-footnote uses commercial advertisement wording")

    inquiry_hrefs = [
        html_lib.unescape(h) for h in parsed_sp.footnote_hrefs if h.startswith("mailto:info@svcaf.org")
    ]
    if not inquiry_hrefs:
        failures.append("/donate/: missing mailto:info@svcaf.org sponsorship inquiry CTA in .sponsorship-footnote")
    else:
        qs = parse_qs(urlparse(inquiry_hrefs[0]).query)
        subj = (qs.get("subject") or [""])[0]
        body_param = (qs.get("body") or [""])[0]
        if subj != "SVCAF Sponsorship Inquiry":
            failures.append(f"/donate/: unexpected sponsorship inquiry subject {subj!r}")
        if "Emerald" not in body_param or "Founders' Circle" not in body_param:
            failures.append("/donate/: sponsorship inquiry mailto body missing Emerald / Founders' Circle options")

    for css_sel in (
        ".sponsorship-card.sponsorship-card--emerald",
        ".sponsorship-card.sponsorship-card--founders",
        ".sponsorship-price-pill.sponsorship-price-pill--emerald",
        ".sponsorship-price-pill.sponsorship-price-pill--founders",
        ".sponsorship-footnote",
        ".sponsorship-footnote-copy code",
    ):
        if css_sel not in built_css:
            failures.append(f"Built CSS missing required selector '{css_sel}'")

    # Cross-link to /get-involved/
    if not any(h.endswith("/get-involved/") for h in donate_hrefs):
        failures.append("/donate/: missing cross-link to /get-involved/")

    # 2. /get-involved/ checks
    if 'class="post-meta"' in involved_html or "class=post-meta" in involved_html:
        failures.append("/get-involved/: post-meta still rendered (hideMeta: true not effective)")
    if not re.search(r"[\u4e00-\u9fff]", involved_html):
        failures.append("/get-involved/: missing Chinese bilingual content")

    for role_kw in (
        "AI4Legislation",
        "Public Safety",
        "Community Events",
        "Translation",
    ):
        if role_kw not in involved_html:
            failures.append(f"/get-involved/: missing volunteer role '{role_kw}'")

    if not re.search(
        r"mailto:info@svcaf\.org\?subject=SVCAF%20Volunteer%20Interest&(?:amp;)?body=",
        involved_html,
    ):
        failures.append("/get-involved/: missing pre-filled volunteer signup mailto CTA")

    if "https://discord.gg/9eNxw3HYYJ" not in involved_html:
        failures.append("/get-involved/: missing verified Discord invite https://discord.gg/9eNxw3HYYJ")
    if "yXnx9xnP" in involved_html:
        failures.append("/get-involved/: contains stale Discord invite yXnx9xnP")

    for social_url in (
        "https://x.com/svcaf_official",
        "https://www.youtube.com/@svca6924",
        "https://www.facebook.com/svcafoundation",
    ):
        if social_url not in involved_html:
            failures.append(f"/get-involved/: missing social link {social_url}")

    involved_hrefs = extract_hrefs(involved_html)
    if not any(h.endswith("/donate/") for h in involved_hrefs):
        failures.append("/get-involved/: missing cross-link to /donate/")
    if not any(h.endswith("/projects/public-safety/") for h in involved_hrefs):
        failures.append("/get-involved/: missing cross-link to /projects/public-safety/")

    # 3. Internal link resolution on both pages
    for page_label, hrefs in (("/donate/", donate_hrefs), ("/get-involved/", involved_hrefs)):
        for href in hrefs:
            if not resolve_internal_link(pub, href):
                failures.append(f"{page_label}: broken internal link '{href}'")

    # 4. Header Donate CTA & page styling in built CSS
    if not re.search(r'header\s+#menu\s+a\[href\$=["\']?/donate/["\']?\]', built_css):
        failures.append("Built CSS missing header Donate CTA selector (header #menu a[href$=\"/donate/\"])")
    if ".di-trust-banner" not in built_css or ".di-method-grid" not in built_css or ".di-role-grid" not in built_css:
        failures.append("Built CSS missing donate/get-involved layout classes (.di-trust-banner, .di-method-grid, .di-role-grid)")
    if not re.search(r"\[data-theme=['\"]?dark['\"]?\][^{]*\.di-", built_css):
        failures.append("Built CSS missing dark mode rules for donate/get-involved components")
    if not re.search(r"min-height:\s*44px", built_css):
        failures.append("Built CSS missing >=44px touch target rules")

    # 5. Live HTTP 200 verification against built public/ directory
    failures.extend(
        check_http_routes(
            pub,
            [
                "/donate/",
                "/get-involved/",
                "/volunteer/",
                "/join-us/",
                MATCHING_GUIDE_PATH,
                "/projects/public-safety/",
            ],
        )
    )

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
        print(f"FAIL: {len(failures)} donate & get-involved check(s) failed:")
        for item in failures:
            print(f"  - {item}")
        sys.exit(1)

    print("PASS: All donate & get-involved checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
