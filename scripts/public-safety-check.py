#!/usr/bin/env python3
"""
SVCAF Public Safety Special Project Verification Suite
Verifies built HTML under public/projects/ and source markdown under content/projects/.

Usage:
  python3 scripts/public-safety-check.py --dir public/
"""

import argparse
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
CONTENT_DIR = BASE_DIR / "content" / "projects"

VALID_TAGS = {
    "civic-education", "education-policy", "immigration", "election-law", "legal-rights",
    "healthcare", "firearm-safety", "advocacy", "community-action", "legislation",
    "affirmative-action", "sffa-lawsuit", "election-integrity", "ai4legislation",
    "community-events", "awards", "chinese-american", "anti-discrimination", "volunteer",
    "ai-technology", "svcaf-news",
}

HIGH_RISK_TAGS = {
    "healthcare": ["hospital", "medical", "health", "doctor", "nurse", "clinic", "kaiser",
                   "covid", "pandemic", "mask", "ppe", "vaccine", "医疗", "医院", "健康"],
    "firearm-safety": ["firearm", "gun", "shooting", "weapon", "枪", "射击"],
    "volunteer": ["volunteer", "donation", "donate", "志愿", "捐"],
    "immigration": ["immigration", "visa", "green card", "citizen", "移民", "签证"],
    "ai-technology": ["artificial intelligence", "openclaw", "chatgpt", "人工智能", "machine learning",
                      "ai4", "ai coding", "ai tool", "ai model", "ai programming", "ai agent",
                      "coding tool", "large language"],
    "awards": ["award", "honor", "recognition", "prize", "winner", "奖", "荣誉"],
    "sffa-lawsuit": ["sffa", "harvard", "unc", "north carolina", "supreme court", "哈佛", "最高法院"],
}

DEEP_DIVES = [
    (
        "subway-response-and-fare-evasion",
        10,
        [
            "https://www.osc.ny.gov/state-agencies/audits/2026/11/24/selected-aspects-safety-and-security-subway-facilities-follow",
            "https://www.nyc.gov/site/nypd/stats/reports-analysis/subway-fare-evasion.page",
            "https://www.nysenate.gov/legislation/laws/PBA/1209-A",
            "https://data.ny.gov/en/Transportation/MTA-NYCT-Subway-Fare-Evasion-Beginning-2018/6kj3-ijvb/data_preview",
            "https://johnjayrec.nyc/2024/08/01/prrc80_ticketpunch/",
        ],
    ),
    (
        "school-to-night-handoff-gaps",
        20,
        [
            "https://ojjdp.ojp.gov/publications/2022-national-report-ch3.pdf#page=19",
            "https://onlinelibrary.wiley.com/doi/full/10.4073/csr.2016.3",
            "https://www.ibo.nyc.gov/assets/ibo/downloads/pdf/education/2026/2026-july-keeping-students-in-school.pdf",
            "https://pubmed.ncbi.nlm.nih.gov/29456270/",
            "https://www.theguardian.com/us-news/2026/dec/11/girl-custody-jacky-jie-cai-liang-attack",
            "https://www.fox5ny.com/news/teen-suspects-brooklyn-family-court-jacky-liang-fatal-beating",
        ],
    ),
    (
        "accountable-consequences-without-corporal-punishment",
        30,
        [
            "https://incarcerationlaw.com/documents/Featured-opinions/Jackson-v-Bishop.pdf",
            "https://pubmed.ncbi.nlm.nih.gov/34197808/",
            "https://www.ojp.gov/library/publications/studying-deterrence-among-high-risk-adolescents",
            "https://capolicylab.org/wp-content/uploads/2024/01/Can-Restorative-Justice-Conferencing-Reduce-Recidivism-Evidence-from-the-Make-it-Right-Program-1.pdf",
            "https://www.nysenate.gov/legislation/laws/FCT/320.5",
        ],
    ),
    (
        "judicial-accountability-and-discretion",
        40,
        [
            "https://www.nysenate.gov/legislation/laws/FCT/320.5",
            "https://www.nyc.gov/site/macj/courts/family-court.page",
            "https://www.fox5ny.com/news/teen-suspects-brooklyn-family-court-jacky-liang-fatal-beating",
            "https://www.theguardian.com/us-news/2026/dec/11/girl-custody-jacky-jie-cai-liang-attack",
            "https://www.brooklynda.org/2026/12/04/statement-by-brooklyn-da-eric-gonzalez-following-todays-death-of-jacky-jie-cai-liang/",
        ],
    ),
    (
        "outcome-based-juvenile-justice-accountability",
        50,
        [
            "https://www.osc.ny.gov/files/reports/osdc/pdf/nyc-juvenile-justice-report-november-2026.pdf",
            "https://criminaljustice.cityofnewyork.us/reports/nyc-youth-crime-in-context-arrest-recidivism/",
            "https://www.nysenate.gov/legislation/laws/SOS/404",
            "https://www.nysenate.gov/legislation/laws/PEN/30.00",
            "https://www.cbsnews.com/news/jacky-liang-family-arrives-us-subway-attack-rallies/",
            "https://www.theguardian.com/us-news/2026/dec/11/girl-custody-jacky-jie-cai-liang-attack",
        ],
    ),
    (
        "victim-compensation-and-parental-liability",
        60,
        [
            "https://www.nysenate.gov/legislation/laws/EXC/631",
            "https://treasurer.sf.gov/economicjustice/reports/better-everyone-repairing-harm-crime-survivors-and-young-people",
            "https://www.cbsnews.com/news/jacky-liang-family-arrives-us-subway-attack-rallies/",
        ],
    ),
    (
        "structural-family-policy-roots",
        70,
        [
            "https://www.census.gov/newsroom/press-releases/2026/new-estimates-on-families-and-living-arrangements.html",
            "https://www.nber.org/papers/w33776",
            "https://www.irs.gov/irb/2025-45_IRB",
            "https://www.nysenate.gov/legislation/laws/SOS/111-C",
        ],
    ),
]

REP_LOOKUP_URLS = [
    "https://council.nyc.gov/districts/",
    "https://www.nysenate.gov/find-my-senator",
    "https://nyassembly.gov/mem/search/",
]

HUB_PRIMARY_URLS = [
    "https://www.brooklynda.org/2026/12/04/statement-by-brooklyn-da-eric-gonzalez-following-todays-death-of-jacky-jie-cai-liang/",
    "https://apnews.com/article/f436c9c9b65d2c1e8428286f1fcf9c81",
    "https://www.theguardian.com/us-news/2026/dec/11/girl-custody-jacky-jie-cai-liang-attack",
    "https://www.cbsnews.com/news/jacky-liang-family-arrives-us-subway-attack-rallies/",
    "https://www.fox5ny.com/news/teen-suspects-brooklyn-family-court-jacky-liang-fatal-beating",
    "https://www.osc.ny.gov/files/reports/osdc/pdf/nyc-juvenile-justice-report-november-2026.pdf",
    "https://criminaljustice.cityofnewyork.us/reports/nyc-youth-crime-in-context-arrest-recidivism/",
    "https://www.nyc.gov/site/nypd/news/PR018/nypd-fewest-shooting-incidents-shooting-victims-murders-recorded-history-the",
    "https://www.nysenate.gov/legislation/laws/FCT/320.5",
]

EMOJI_BULLETS = ["✅", "🔹", "◆", "♦", "▶", "▸", "🔸", "🔶", "🔷"]

# 501(c)(3) Nonpartisan editorial neutrality checks:
# Catch one-sided partisan opinion-media targeting, slogan-dismissal rhetoric,
# and loaded partisan catchphrases across Public Safety project content.
CONSERVATIVE_OPINION_MEDIA = [
    r"\bfox\s*news\b",
    r"福克斯新闻",
    r"\bjesse\s+watters\b",
    r"\bsean\s+hannity\b",
    r"\btucker\s+carlson\b",
    r"\bnewsmax\b",
    r"\bbreitbart\b",
]

LIBERAL_OPINION_MEDIA = [
    r"\bmsnbc\b",
    r"\brachel\s+maddow\b",
    r"\bthe\s+young\s+turks\b",
    r"\bmother\s+jones\b",
    r"\bjacobin\b",
    r"\bslate\b",
    r"\bhuffpost\b",
]

PARTISAN_DISMISSAL_PHRASES = [
    ("党派口号式对立", "Avoid labeling debate as one-sided partisan slogans"),
    ("抛开情绪与口号", "Avoid dismissing viewpoints as 'emotion and slogans'"),
    ("空喊重刑", "Avoid loaded dismissal of deterrence/sentencing arguments"),
    ("避免以偏概全", "Avoid dismissive caveat against official/law-enforcement testimony"),
    ("只盯着“案发后的警车与监狱”", "Avoid caricature of law-enforcement priorities"),
    ("三振出局就能救他", "Avoid singling out one side's 'Three Strikes' proposal asymmetrically"),
    ("beyond media slogans", "Avoid dismissive 'beyond media slogans' framing"),
    ("polarized media slogans", "Avoid dismissive 'polarized media slogans' framing"),
    ("moves beyond media slogans", "Avoid dismissive 'media slogans' framing"),
    ("not blanket slogans", "Avoid labeling curfew proposals as 'blanket slogans'"),
    ("slogans that fail in practice", "Avoid dismissing policy proposals as 'slogans that fail'"),
    ("unconstitutional slogans", "Avoid dismissing community deterrence concerns as 'slogans'"),
    ("cannot arrest their way out", "Avoid partisan catchphrase 'cannot arrest their way out'"),
    ("can't arrest their way out", "Avoid partisan catchphrase 'can't arrest their way out'"),
    ('why "three strikes" alone', "Avoid singling out 'Three Strikes' without balanced framing"),
]


def check_nonpartisan_neutrality(errors):
    targets = sorted((CONTENT_DIR / "public-safety").glob("*.md"))
    home_layout = BASE_DIR / "layouts" / "index.html"
    if home_layout.exists():
        targets.append(home_layout)

    for path in targets:
        raw = path.read_text(encoding="utf-8")
        # For layouts/index.html, restrict check to the Featured Special Project block
        if path.name == "index.html":
            m = re.search(
                r'<section class="svcaf-featured-project".*?</section>',
                raw,
                re.DOTALL,
            )
            text = m.group(0) if m else ""
            label = "layouts/index.html (featured-project)"
        else:
            text = raw
            label = f"content/projects/public-safety/{path.name}"

        text_l = text.lower()
        for phrase, reason in PARTISAN_DISMISSAL_PHRASES:
            if phrase.lower() in text_l:
                errors.append(f"{label}: nonpartisan neutrality violation — found {phrase!r} ({reason})")

        con_hits = [p for p in CONSERVATIVE_OPINION_MEDIA if re.search(p, text, re.IGNORECASE)]
        lib_hits = [p for p in LIBERAL_OPINION_MEDIA if re.search(p, text, re.IGNORECASE)]
        if bool(con_hits) != bool(lib_hits):
            side = "conservative" if con_hits else "liberal"
            matched = con_hits or lib_hits
            errors.append(
                f"{label}: one-sided partisan opinion-media reference ({side}: {matched}) "
                "without balanced treatment of the opposite perspective"
            )


def parse_frontmatter(md_text):
    m = re.match(r"^---\n(.*?)\n---\n", md_text, re.DOTALL)
    if not m:
        return "", md_text
    return m.group(1), md_text[m.end():]


def extract_list_field(fm, key):
    m = re.search(rf"^{key}:\s*\[([^\]]*)\]", fm, re.MULTILINE)
    if m:
        return [x.strip().strip("'\"") for x in m.group(1).split(",") if x.strip()]
    m = re.search(rf"^{key}:\s*\n((?:[ \t]+-[ \t]+.+\n?)+)", fm, re.MULTILINE)
    if m:
        return [x.strip().strip("'\"") for x in re.findall(r"-\s+(.+)", m.group(1))]
    return []


def check_render_quality(html, label, errors):
    body_match = re.search(r"<article[^>]*>(.*?)</article>", html, re.DOTALL)
    body_html = body_match.group(1) if body_match else html
    paras = re.findall(r"<p[^>]*>(.*?)</p>", body_html, re.DOTALL)
    for p_html in paras:
        text = re.sub(r"<[^>]+>", "", p_html)
        if len(re.findall(r"[；;]\s*-?\s*\d+\.\s+\S", text)) >= 1 or len(re.findall(r"-\s*\d+\.\s+", text)) >= 2:
            errors.append(f"{label}: collapsed numbered list in <p>: {text[:100]!r}")
        for emoji in EMOJI_BULLETS:
            if re.search(rf"(^|[.。！？!?\n])\s*{re.escape(emoji)}\s+\S", text):
                errors.append(f"{label}: emoji bullet {emoji} in <p>: {text[:100]!r}")
        if "**" in text:
            errors.append(f"{label}: raw unrendered '**' bold marker in <p>: {text[:100]!r}")
    for li_html in re.findall(r"<li[^>]*>(.*?)</li>", body_html, re.DOTALL):
        li_text = re.sub(r"<[^>]+>", "", li_html)
        if "**" in li_text:
            errors.append(f"{label}: raw unrendered '**' bold marker in <li>: {li_text[:100]!r}")
    if re.search(r"</a>\s*-\s*<a\b", body_html):
        errors.append(f"{label}: collapsed link list in HTML")


def check_markdown_sources(errors):
    if not CONTENT_DIR.exists():
        errors.append(f"Missing content directory: {CONTENT_DIR}")
        return

    projects_index = CONTENT_DIR / "_index.md"
    ps_index = CONTENT_DIR / "public-safety" / "_index.md"
    for idx in (projects_index, ps_index):
        if not idx.exists():
            errors.append(f"Missing section index: {idx}")
            continue
        raw = idx.read_text(encoding="utf-8")
        fm, body = parse_frontmatter(raw)
        desc_m = re.search(r'^description:\s*"?([^"\n]+)"?', fm, re.MULTILINE)
        if desc_m:
            desc = desc_m.group(1).strip()
            first3 = "\n".join(body.strip().splitlines()[:3])
            if len(desc) > 20 and desc in first3:
                errors.append(f"{idx.name}: description repeated verbatim in first 3 lines of body")
        for bad in ("<script", "<iframe", "<form"):
            if bad in body.lower():
                errors.append(f"{idx}: forbidden raw HTML {bad}")
        if re.search(r"https?://[^\s)\]]*svcaf\.org", body):
            errors.append(f"{idx}: hardcoded svcaf.org URL found")

    for slug, expected_weight, _ in DEEP_DIVES:
        md_path = CONTENT_DIR / "public-safety" / f"{slug}.md"
        if not md_path.exists():
            errors.append(f"Missing deep-dive markdown: {md_path}")
            continue
        raw = md_path.read_text(encoding="utf-8")
        fm, body = parse_frontmatter(raw)
        if not fm:
            errors.append(f"{slug}.md: missing YAML frontmatter")
            continue

        # Required frontmatter fields
        for field in ("title", "description", "date", "weight", "summary_zh", "summary_en", "target_officials"):
            if not re.search(rf"^{field}:", fm, re.MULTILINE):
                errors.append(f"{slug}.md: missing frontmatter field '{field}'")

        weight_m = re.search(r"^weight:\s*(\d+)", fm, re.MULTILINE)
        if not weight_m or int(weight_m.group(1)) != expected_weight:
            errors.append(f"{slug}.md: expected weight {expected_weight}, got {weight_m.group(1) if weight_m else None}")

        tags = extract_list_field(fm, "tags")
        if len(tags) != 3:
            errors.append(f"{slug}.md: must have exactly 3 tags, got {len(tags)} ({tags})")
        for tag in tags:
            if tag not in VALID_TAGS:
                errors.append(f"{slug}.md: invalid tag '{tag}'")
            if tag in HIGH_RISK_TAGS:
                body_l = raw.lower()
                if not any(kw in body_l for kw in HIGH_RISK_TAGS[tag]):
                    errors.append(f"{slug}.md: high-risk tag '{tag}' missing supporting keywords")

        cats = extract_list_field(fm, "categories")
        if "SVCAF" not in cats:
            errors.append(f"{slug}.md: categories must contain 'SVCAF', got {cats}")

        series = extract_list_field(fm, "series")
        if "Public Safety" not in series:
            errors.append(f"{slug}.md: series must contain 'Public Safety', got {series}")

        # Forbidden raw HTML or WP shortcodes or hardcoded svcaf.org
        for bad in ("<script", "<iframe", "<form"):
            if bad in body.lower():
                errors.append(f"{slug}.md: forbidden raw HTML {bad}")
        if re.search(r"https?://[^\s)\]]*svcaf\.org", body):
            errors.append(f"{slug}.md: hardcoded svcaf.org URL found")
        if re.search(r"\b\d{3}-\d{2}-\d{4}\b", raw):
            errors.append(f"{slug}.md: SSN-like digit pattern found")


def check_built_html(pub_dir, errors):
    projects_html = pub_dir / "projects" / "index.html"
    if not projects_html.exists():
        errors.append(f"Missing built page: {projects_html}")
    else:
        txt = projects_html.read_text(encoding="utf-8")
        if "/projects/public-safety/" not in txt:
            errors.append("projects/index.html missing link to /projects/public-safety/")

    hub_html_path = pub_dir / "projects" / "public-safety" / "index.html"
    if not hub_html_path.exists():
        errors.append(f"Missing built page: {hub_html_path}")
    else:
        hub_html = hub_html_path.read_text(encoding="utf-8")
        if "/posts/actions4liang/" not in hub_html:
            errors.append("public-safety hub missing cross-link to /posts/actions4liang/")
        for url in REP_LOOKUP_URLS:
            if url not in hub_html:
                errors.append(f"public-safety hub missing representative lookup link: {url}")
        for url in HUB_PRIMARY_URLS:
            if url not in hub_html:
                errors.append(f"public-safety hub missing primary-source URL: {url}")

        # Issue #49: verify updated Dec 12, 2026 case status & timeline (no stale Dec 10 status)
        for stale in ("截至2026年12月10日", "As of December 10, 2026"):
            if stale in hub_html:
                errors.append(f"public-safety hub contains stale case-status date: {stale!r}")
        for required_marker in (
            "截至2026年12月12日",
            "As of December 12, 2026",
            "December 14, 2026",
            "18 months",
            "non-secure group home",
        ):
            if required_marker not in hub_html:
                errors.append(f"public-safety hub missing updated case-status fact: {required_marker!r}")

        # Check all 7 cards appear in weight order
        prev_pos = -1
        for slug, _, _ in DEEP_DIVES:
            needle = f"/projects/public-safety/{slug}/"
            pos = hub_html.find(needle)
            if pos == -1:
                errors.append(f"public-safety hub missing deep-dive card link: {needle}")
            elif pos < prev_pos:
                errors.append(f"public-safety hub deep-dive card out of order: {slug}")
            else:
                prev_pos = pos

        check_render_quality(hub_html, "projects/public-safety/index.html", errors)

    for slug, _, required_urls in DEEP_DIVES:
        page_path = pub_dir / "projects" / "public-safety" / slug / "index.html"
        if not page_path.exists():
            errors.append(f"Missing built deep-dive page: {page_path}")
            continue
        html = page_path.read_text(encoding="utf-8")

        # Strict section ordering: #zh before #en before #templates (works with hugo and hugo --minify)
        zh_m = re.search(r'<h2[^>]*\bid=(?:"zh"|zh)(?=[\s>])[^>]*>', html)
        en_m = re.search(r'<h2[^>]*\bid=(?:"en"|en)(?=[\s>])[^>]*>', html)
        tpl_m = re.search(r'<h2[^>]*\bid=(?:"templates"|templates)(?=[\s>])[^>]*>', html)
        if not zh_m:
            errors.append(f"{slug}: missing <h2 id=\"zh\">")
        if not en_m:
            errors.append(f"{slug}: missing <h2 id=\"en\">")
        if not tpl_m:
            errors.append(f"{slug}: missing <h2 id=\"templates\">")
        if zh_m and en_m and tpl_m:
            if not (zh_m.start() < en_m.start() < tpl_m.start()):
                errors.append(f"{slug}: headings out of order (#zh -> #en -> #templates)")

        # Top quick-jump bar
        for anchor in ("#zh", "#en", "#templates"):
            if not re.search(rf'href=(?:"{re.escape(anchor)}"|{re.escape(anchor)})(?=[\s>])', html):
                errors.append(f"{slug}: missing quick-jump link href={anchor}")
        if "/projects/public-safety/" not in html:
            errors.append(f"{slug}: missing navigation link to /projects/public-safety/")

        # Collapsible TOC
        if "<details" not in html:
            errors.append(f"{slug}: missing collapsible TOC (<details>)")

        # Copybox & copy button
        copybox_count = len(re.findall(r'class=(?:"[^"]*\bps-copybox\b[^"]*"|ps-copybox(?=[\s>]))', html))
        copybtn_count = len(re.findall(r'class=(?:"[^"]*\bps-copy-btn\b[^"]*"|ps-copy-btn(?=[\s>]))', html))
        if copybox_count < 2:
            errors.append(f"{slug}: expected at least 2 .ps-copybox blocks, found {copybox_count}")
        if copybtn_count < 2:
            errors.append(f"{slug}: expected at least 2 .ps-copy-btn buttons, found {copybtn_count}")

        # Primary-source URLs
        for url in required_urls:
            if url not in html:
                errors.append(f"{slug}: missing required primary-source URL {url}")

        # Representative lookup links
        for url in REP_LOOKUP_URLS:
            if url not in html:
                errors.append(f"{slug}: missing representative lookup link {url}")

        check_render_quality(html, f"projects/public-safety/{slug}/index.html", errors)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", default=str(BASE_DIR / "public"), help="Built Hugo public directory")
    args = parser.parse_args()

    pub_dir = Path(args.dir)
    errors = []

    check_markdown_sources(errors)
    check_nonpartisan_neutrality(errors)
    if not pub_dir.exists():
        errors.append(f"Built public directory does not exist: {pub_dir}")
    else:
        check_built_html(pub_dir, errors)

    if errors:
        print(f"❌ Public Safety Special Project check FAILED ({len(errors)} error(s)):")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)
    else:
        print("✅ Public Safety Special Project check PASSED (all pages, anchors, copyboxes, citations, tags, and render checks clean).")
        sys.exit(0)


if __name__ == "__main__":
    main()
