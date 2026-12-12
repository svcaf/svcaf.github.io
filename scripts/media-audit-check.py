#!/usr/bin/env python3
"""
SVCAF Media Performance, Unused Upload & CI Quality Gate Checker (Issue #12)

Verifies:
  1. Total static/ footprint is under 250 MB.
  2. Zero images under static/wp-content/uploads/ exceed 1.5 MB, and zero
     images anywhere under static/ exceed 2 MB (CI non-regression guard).
  3. Zero unreferenced files remain under static/wp-content/uploads/
     (checking literal paths, URL-encoded/decoded paths, Unicode NFC/NFD,
     and basenames across content/, layouts/, data/, assets/, hugo.toml,
     and scripts/).
  4. Duplicate unused PDF archive-20210331104529484_amicus-brief.pdf-.pdf
     is removed.
  5. Zero broken local static asset links (/wp-content/, /files/, /images/)
     across all content/**/*.md (and built public/**/*.html when --dir is
     provided).
  6. content/posts/svcaf2019galareport.md has zero empty/broken images and
     zero expiring googleusercontent.com image links (and built HTML has
     zero broken/empty <img> elements when --dir is provided).
  7. .github/workflows/content-quality.yml enforces expanded WP shortcode
     patterns (infobox, hb_gallery, separator, section, h4), Simple
     Membership placeholder copy, and runs scripts/media-audit-check.py.

Usage:
  python3 scripts/media-audit-check.py
  python3 scripts/media-audit-check.py --dir public/
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
import urllib.parse
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
STATIC_DIR = BASE_DIR / "static"
UPLOADS_DIR = STATIC_DIR / "wp-content" / "uploads"
CONTENT_DIR = BASE_DIR / "content"
WORKFLOW_FILE = BASE_DIR / ".github" / "workflows" / "content-quality.yml"
GALA_2019_MD = CONTENT_DIR / "posts" / "svcaf2019galareport.md"
DUPLICATE_PDF = STATIC_DIR / "files" / "archive-20210331104529484_amicus-brief.pdf-.pdf"

MAX_STATIC_BYTES = 250 * 1024 * 1024        # 250 MB
MAX_UPLOAD_IMAGE_BYTES = int(1.5 * 1024 * 1024)  # 1.5 MB
MAX_ANY_IMAGE_BYTES = 2 * 1024 * 1024       # 2.0 MB

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tif", ".tiff"}

REQUIRED_CI_TOKENS = [
    "infobox",
    "hb_gallery",
    "separator",
    "section",
    "h4",
    "Insert Payment Button For Your Paid Membership Levels",
    "scripts/media-audit-check.py",
]


def _mb(num_bytes: int) -> str:
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def _build_reference_corpus() -> tuple[list[str], list[str]]:
    """Load searchable text across content/, layouts/, data/, assets/, hugo.toml, scripts/."""
    parts: list[str] = []
    self_path = Path(__file__).resolve()

    for dirname in ("content", "layouts", "data", "assets", "scripts"):
        d = BASE_DIR / dirname
        if not d.exists():
            continue
        for f in sorted(d.rglob("*")):
            if not f.is_file():
                continue
            if "__pycache__" in f.parts or f.suffix == ".pyc":
                continue
            if f.resolve() == self_path:
                continue
            try:
                parts.append(f.read_text(encoding="utf-8", errors="ignore"))
            except OSError:
                continue

    hugo_toml = BASE_DIR / "hugo.toml"
    if hugo_toml.exists():
        parts.append(hugo_toml.read_text(encoding="utf-8", errors="ignore"))

    raw = "\n".join(parts)
    unquoted = urllib.parse.unquote(raw)
    variants = list({
        raw,
        unquoted,
        unicodedata.normalize("NFC", raw),
        unicodedata.normalize("NFD", raw),
        unicodedata.normalize("NFC", unquoted),
        unicodedata.normalize("NFD", unquoted),
    })
    return variants, [v.lower() for v in variants]


def find_unreferenced_uploads() -> tuple[list[Path], list[Path]]:
    """Return (referenced_files, unreferenced_files) under static/wp-content/uploads/."""
    if not UPLOADS_DIR.exists():
        return [], []

    variants, _ = _build_reference_corpus()
    all_files = sorted(f for f in UPLOADS_DIR.rglob("*") if f.is_file())
    referenced: list[Path] = []
    unreferenced: list[Path] = []

    for f in all_files:
        rel = "/" + f.relative_to(STATIC_DIR).as_posix()
        name = f.name
        candidates: set[str] = set()
        for token in (rel, name):
            for norm in (
                token,
                unicodedata.normalize("NFC", token),
                unicodedata.normalize("NFD", token),
            ):
                candidates.add(norm)
                candidates.add(urllib.parse.quote(norm, safe="/"))
                candidates.add(urllib.parse.quote(norm, safe=""))
                candidates.add(urllib.parse.unquote(norm))

        if any(c in v for c in candidates for v in variants):
            referenced.append(f)
        else:
            unreferenced.append(f)

    return referenced, unreferenced


def _asset_exists(root: Path, asset_path: str) -> bool:
    clean = asset_path.split("#", 1)[0].split("?", 1)[0]
    for candidate in (
        clean,
        urllib.parse.unquote(clean),
        unicodedata.normalize("NFC", urllib.parse.unquote(clean)),
        unicodedata.normalize("NFD", urllib.parse.unquote(clean)),
    ):
        p = root / candidate.lstrip("/")
        if p.exists() and p.is_file():
            return True
    return False


def check_static_size(errors: list[str]) -> tuple[int, int]:
    files = [f for f in STATIC_DIR.rglob("*") if f.is_file()]
    total_bytes = sum(f.stat().st_size for f in files)
    print(f"static/ footprint: {_mb(total_bytes)} across {len(files)} files (limit: {_mb(MAX_STATIC_BYTES)})")
    if total_bytes >= MAX_STATIC_BYTES:
        errors.append(
            f"static/ total size {_mb(total_bytes)} exceeds limit {_mb(MAX_STATIC_BYTES)}"
        )
    return total_bytes, len(files)


def check_oversized_images(errors: list[str]) -> None:
    upload_oversized: list[tuple[int, Path]] = []
    any_oversized: list[tuple[int, Path]] = []

    for f in sorted(STATIC_DIR.rglob("*")):
        if not f.is_file() or f.suffix.lower() not in IMAGE_EXTS:
            continue
        size = f.stat().st_size
        rel = f.relative_to(STATIC_DIR)
        if rel.as_posix().startswith("wp-content/uploads/") and size > MAX_UPLOAD_IMAGE_BYTES:
            upload_oversized.append((size, rel))
        if size > MAX_ANY_IMAGE_BYTES:
            any_oversized.append((size, rel))

    if upload_oversized:
        upload_oversized.sort(reverse=True)
        sample = ", ".join(f"{p} ({_mb(sz)})" for sz, p in upload_oversized[:5])
        errors.append(
            f"{len(upload_oversized)} image(s) in static/wp-content/uploads/ exceed "
            f"{_mb(MAX_UPLOAD_IMAGE_BYTES)}: {sample}"
        )

    if any_oversized:
        any_oversized.sort(reverse=True)
        sample = ", ".join(f"{p} ({_mb(sz)})" for sz, p in any_oversized[:5])
        errors.append(
            f"{len(any_oversized)} image(s) in static/ exceed {_mb(MAX_ANY_IMAGE_BYTES)}: {sample}"
        )


def check_unreferenced(errors: list[str]) -> None:
    referenced, unreferenced = find_unreferenced_uploads()
    ref_bytes = sum(f.stat().st_size for f in referenced)
    unref_bytes = sum(f.stat().st_size for f in unreferenced)
    print(
        f"static/wp-content/uploads/: {len(referenced)} referenced ({_mb(ref_bytes)}), "
        f"{len(unreferenced)} unreferenced ({_mb(unref_bytes)})"
    )
    if unreferenced:
        sample = ", ".join(
            f.relative_to(STATIC_DIR).as_posix() for f in unreferenced[:5]
        )
        errors.append(
            f"{len(unreferenced)} unreferenced file(s) ({_mb(unref_bytes)}) in "
            f"static/wp-content/uploads/: {sample}"
        )


def check_duplicate_pdf(errors: list[str]) -> None:
    if DUPLICATE_PDF.exists():
        errors.append(
            f"Duplicate unused PDF still exists: {DUPLICATE_PDF.relative_to(BASE_DIR)}"
        )


def check_markdown_static_links(errors: list[str]) -> None:
    md_pat = re.compile(
        r'(?:!\[[^\]]*\]|\[[^\]]*\])\((/(?:wp-content|files|images)/[^)\s]+)\)'
        r'|(?:src|href)=["\'](/(?:wp-content|files|images)/[^"\']+)["\']'
        r'|(?:^|\s)(?:image|cover)\s*:\s*["\']?(/(?:wp-content|files|images)/[^"\'\s]+)["\']?',
        re.MULTILINE,
    )
    broken: list[tuple[str, str]] = []
    for md in sorted(CONTENT_DIR.rglob("*.md")):
        text = md.read_text(encoding="utf-8", errors="ignore")
        for m in md_pat.finditer(text):
            raw = m.group(1) or m.group(2) or m.group(3)
            if not _asset_exists(STATIC_DIR, raw):
                broken.append((md.relative_to(BASE_DIR).as_posix(), raw))

    if broken:
        sample = ", ".join(f"{f} -> {p}" for f, p in broken[:5])
        errors.append(
            f"{len(broken)} broken local static asset link(s) in content/: {sample}"
        )


def check_gala_2019_markdown(errors: list[str]) -> None:
    if not GALA_2019_MD.exists():
        errors.append("Missing content/posts/svcaf2019galareport.md")
        return

    text = GALA_2019_MD.read_text(encoding="utf-8")
    empty_md_imgs = re.findall(r'!\[[^\]]*\]\(\s*\)', text)
    if empty_md_imgs:
        errors.append(
            f"svcaf2019galareport.md has {len(empty_md_imgs)} empty markdown image(s)"
        )

    empty_html_imgs = re.findall(r'<img\b[^>]*\bsrc=["\']?\s*["\']', text, re.IGNORECASE)
    if empty_html_imgs:
        errors.append(
            f"svcaf2019galareport.md has {len(empty_html_imgs)} empty <img> tag(s)"
        )

    guc_imgs = re.findall(r'googleusercontent\.com', text, re.IGNORECASE)
    if guc_imgs:
        errors.append(
            f"svcaf2019galareport.md still references {len(guc_imgs)} expiring googleusercontent.com URL(s)"
        )

    local_imgs = re.findall(r'!\[[^\]]*\]\((/wp-content/uploads/[^)\s]+)\)', text)
    if len(local_imgs) < 21:
        errors.append(
            f"svcaf2019galareport.md expected 21 localized gala photos, found {len(local_imgs)}"
        )


def check_ci_workflow(errors: list[str]) -> None:
    if not WORKFLOW_FILE.exists():
        errors.append(f"Missing workflow file: {WORKFLOW_FILE.relative_to(BASE_DIR)}")
        return

    text = WORKFLOW_FILE.read_text(encoding="utf-8")
    wp_line_m = re.search(r"WP_SHORTCODES=['\"]([^'\"]+)['\"]", text)
    if not wp_line_m:
        errors.append(
            f"{WORKFLOW_FILE.relative_to(BASE_DIR)} is missing WP_SHORTCODES definition"
        )
    else:
        wp_tokens = set(wp_line_m.group(1).split("|"))
        missing_sc = [
            tok for tok in ("infobox", "hb_gallery", "separator", "section", "h4")
            if tok not in wp_tokens
        ]
        if missing_sc:
            errors.append(
                f"{WORKFLOW_FILE.relative_to(BASE_DIR)} WP_SHORTCODES missing: "
                f"{', '.join(missing_sc)}"
            )

    missing = [
        tok for tok in (
            "Insert Payment Button For Your Paid Membership Levels",
            "scripts/media-audit-check.py",
        )
        if tok not in text
    ]
    if missing:
        errors.append(
            f"{WORKFLOW_FILE.relative_to(BASE_DIR)} is missing required quality gate token(s): "
            f"{', '.join(missing)}"
        )


def check_built_public(pub_dir: Path, errors: list[str]) -> None:
    if not pub_dir.exists():
        errors.append(f"Built directory does not exist: {pub_dir}")
        return

    html_pat = re.compile(
        r'(?:src|href)=["\']?(?:https?://svcaf\.org)?(/(?:wp-content|files|images)/[^"\'\s>]+)'
    )
    broken: list[tuple[str, str]] = []
    html_files = sorted(pub_dir.rglob("*.html"))
    for hf in html_files:
        text = hf.read_text(encoding="utf-8", errors="ignore")
        for m in html_pat.finditer(text):
            raw = m.group(1)
            if not _asset_exists(pub_dir, raw):
                broken.append((hf.relative_to(pub_dir).as_posix(), raw))

    print(f"Scanned {len(html_files)} built HTML files in {pub_dir}: {len(broken)} broken local static asset links")
    if broken:
        sample = ", ".join(f"{f} -> {p}" for f, p in broken[:5])
        errors.append(
            f"{len(broken)} broken local static asset link(s) in {pub_dir}: {sample}"
        )

    gala_html = pub_dir / "posts" / "svcaf2019galareport" / "index.html"
    if not gala_html.exists():
        errors.append(f"Missing rendered page: {gala_html}")
        return

    gala_text = gala_html.read_text(encoding="utf-8")
    img_tags = re.findall(r'<img\b[^>]*>', gala_text, re.IGNORECASE)
    for tag in img_tags:
        src_m = re.search(r'\bsrc=(?:"([^"]*)"|\'([^\']*)\'|([^\s>]+))', tag, re.IGNORECASE)
        src = (src_m.group(1) or src_m.group(2) or src_m.group(3) or "").strip() if src_m else ""
        if not src:
            errors.append(f"Empty <img> src on /posts/svcaf2019galareport/: {tag}")
        elif "googleusercontent.com" in src:
            errors.append(f"Expiring googleusercontent.com <img> on /posts/svcaf2019galareport/: {src[:80]}")

    local_gala_imgs = re.findall(r'/wp-content/uploads/2019/02/[^"\'\s>]+', gala_text)
    if len(local_gala_imgs) < 21:
        errors.append(
            f"Expected >=21 local 2019/02 images in rendered svcaf2019galareport/index.html, found {len(local_gala_imgs)}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="SVCAF media audit & CI quality gate checker")
    parser.add_argument(
        "--dir",
        dest="public_dir",
        default=None,
        help="Optional built Hugo output directory (e.g. public/) to also validate rendered HTML",
    )
    args = parser.parse_args()

    errors: list[str] = []
    check_static_size(errors)
    check_oversized_images(errors)
    check_unreferenced(errors)
    check_duplicate_pdf(errors)
    check_markdown_static_links(errors)
    check_gala_2019_markdown(errors)
    check_ci_workflow(errors)

    if args.public_dir:
        check_built_public(Path(args.public_dir), errors)

    if errors:
        print(f"\nFAIL: {len(errors)} media/CI audit issue(s) found:")
        for e in errors:
            print(f"  - {e}")
        return 1

    print("\nPASS: All Issue #12 media performance, reference integrity, and CI quality checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
