# SVCAF Site Scripts

## integrity-scan.py

Scans all Hugo posts for site integrity issues.

### What it checks
- **Missing local images** — `/wp-content/uploads/` paths referenced in posts but file not in `static/`
- **External CDN images** — Images hosted on 3rd-party CDNs (LinkedIn, etc.) that may expire
- **Duplicate images** — Same image appearing at top AND in body of post
- **Posts missing images** — Event/Chinese-language posts with no images at all
- **Tag validation** — Enforces exactly 3 tags from the 23-tag controlled vocabulary (see TAGGING-RULES.md)
- **Semantic consistency** — High-risk tags must have supporting keywords in post body

### Usage
```bash
# Quick scan with report
python scripts/integrity-scan.py --report

# JSON output (for automation)
python scripts/integrity-scan.py --json

# Run from repo root
cd /path/to/svcaf-site && python scripts/integrity-scan.py
```

### Exit codes
- `0` — No critical issues (missing files or duplicates)
- `1` — Critical issues found

### GitHub Actions
- Runs on every push to main
- Runs every Monday at 10am UTC
- Can be triggered manually via Actions tab
- Report uploaded as artifact after each run

## gallery-check.py (Photo Gallery Policy)

Verifies `/gallery/` rendering, accessibility, and **Real Event Photos Only** policy:
- Only real community event photographs (camera photos of people, rallies, galas, forums, award ceremonies, community service) may appear in `content/gallery.md`.
- Screenshots, Zoom captures, presentation slides, promotional flyers, QR codes, diagrams, and article cover graphics are **not allowed** in `/gallery/`.
- Checks image magic bytes (JPEG/WebP only), rejects non-photo asset patterns, and runs a content-level flat near-white background heuristic (>=30% white fails) to catch slides/screenshots/flyers.

```bash
python3 scripts/gallery-check.py --dir public/
```

## public-safety-check.py (Special Project & 501(c)(3) Nonpartisan Neutrality)

Verifies `content/projects/public-safety/` and built HTML under `public/projects/public-safety/`:
- Enforces bilingual section ordering (`#zh` → `#en` → `#templates`), required primary-source citations, representative lookup links, copyboxes, and render quality.
- Enforces **501(c)(3) nonpartisan editorial neutrality** (see `scripts/NONPARTISAN-EDITORIAL-RULES.md`): fails on one-sided partisan opinion-media references (conservative or liberal), dismissive slogan rhetoric, and loaded partisan catchphrases across project pages and the homepage featured card.

```bash
python3 scripts/public-safety-check.py --dir public/
```

