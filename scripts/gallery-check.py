#!/usr/bin/env python3
"""
SVCAF Photo Gallery Rendering, Accessibility & Media Verification
Verifies built Hugo output in public/ against Issue #9 acceptance criteria:
  1. PaperMod `.post-content img` margin/radius reset for `.gallery-item img`
     and `.lightbox-inner img` (fixes gray top-bar bug).
  2. Touch-device caption visibility (`@media (hover: none), (max-width: 768px)`)
     and dark-mode surface token (`var(--code-bg)` instead of `#eee`).
  3. Lightbox & gallery-item DOM/a11y hygiene: zero empty `src` on `<img>`,
     `role="dialog"` + `aria-modal="true"` + `aria-label` on `#lightbox`,
     `tabindex="0"` + `role="button"` on `.gallery-item`, and `hideMeta: true`.
  4. Real Event Photos Only Policy (content + format detection):
     - Every gallery image must exist in `static/` and `public/` and be a real
       photographic JPEG/WebP (rejects PNG screenshots, slides, flyers, covers).
     - Content-level pixel heuristic (when Pillow is available) rejects images
       with >=30% flat near-white background (slides/screenshots/flyers even if
       re-encoded as JPEG).
     - Rejects non-photo asset patterns (screenshot, flyer, promotion, diagram,
       title, cover, qr, og-default).

Usage: python3 scripts/gallery-check.py [--dir public/]
"""

import argparse
import glob
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
DEFAULT_PUBLIC = BASE_DIR / "public"
STATIC_DIR = BASE_DIR / "static"
MAX_CURATED_BYTES = 2 * 1024 * 1024  # 2 MiB ceiling to prevent 3MB+ bloat


class GalleryHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.all_imgs: list[dict[str, str | None]] = []
        self.article_imgs: list[dict[str, str | None]] = []
        self.lightbox_div: dict[str, str | None] | None = None
        self.gallery_items: list[dict[str, str | None]] = []
        self.has_post_meta = False
        self.h2_texts: list[str] = []
        self._in_article = False
        self._in_h2 = False
        self._h2_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        classes = (attr_map.get("class") or "").split()

        if tag == "article":
            self._in_article = True
        elif tag == "img":
            self.all_imgs.append(attr_map)
            if self._in_article:
                self.article_imgs.append(attr_map)
        elif tag == "div" and self._in_article:
            if attr_map.get("id") == "lightbox":
                self.lightbox_div = attr_map
            if "gallery-item" in classes:
                self.gallery_items.append(attr_map)
            if "post-meta" in classes:
                self.has_post_meta = True
        elif tag == "h2" and self._in_article:
            self._in_h2 = True
            self._h2_buf = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "article":
            self._in_article = False
        elif tag == "h2" and self._in_h2:
            self._in_h2 = False
            self.h2_texts.append("".join(self._h2_buf).strip())

    def handle_data(self, data: str) -> None:
        if self._in_h2:
            self._h2_buf.append(data)


def load_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def load_built_css(pub: Path) -> str:
    css_files = sorted(glob.glob(str(pub / "assets" / "css" / "*.css")))
    return "\n".join(load_text(Path(f)) for f in css_files)


def normalize_css(css: str) -> str:
    return re.sub(r"\s+", " ", css).strip()


NON_PHOTO_PATTERN = re.compile(
    r"(screenshot|promotion|flyer|diagram|title|cover|og-default|qr[-_]?code|seminar-\d+|we-the-people)",
    re.IGNORECASE,
)


def is_jpeg_or_webp(path: Path) -> tuple[bool, str]:
    """Inspect magic bytes (not file extension) to verify JPEG or WebP photo."""
    head = path.read_bytes()[:12]
    if head[:3] == b"\xff\xd8\xff":
        return True, "JPEG"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return True, "WEBP"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return False, "PNG"
    return False, "UNKNOWN"


def flat_white_background_ratio(path: Path) -> float | None:
    """Return fraction of near-white pixels (>=240 RGB) to detect slides/screenshots/flyers."""
    try:
        from PIL import Image
    except ImportError:
        return None
    with Image.open(path) as im:
        rgb = im.convert("RGB").resize((200, 150))
        pixels = list(rgb.get_flattened_data() if hasattr(rgb, "get_flattened_data") else rgb.getdata())
    white = sum(1 for r, g, b in pixels if r >= 240 and g >= 240 and b >= 240)
    return white / len(pixels)


def run_checks(pub: Path) -> list[str]:
    failures: list[str] = []

    gallery_path = pub / "gallery" / "index.html"
    if not gallery_path.exists():
        return [f"Missing built gallery page: {gallery_path}"]

    built_css = load_built_css(pub)
    if not built_css:
        return [f"No built CSS files found under {pub / 'assets' / 'css'}"]

    css_norm = normalize_css(built_css)
    html = load_text(gallery_path)

    # 1. PaperMod `.post-content img` margin/radius reset for gallery & lightbox
    gallery_img_rule = re.search(
        r"\.post-content\s+\.gallery-item\s+img\s*\{([^}]*)\}", css_norm
    )
    if not gallery_img_rule:
        failures.append(
            "Built CSS missing `.post-content .gallery-item img` override rule"
        )
    else:
        body = gallery_img_rule.group(1)
        if not re.search(r"\bmargin\s*:\s*0\b", body):
            failures.append(
                "`.post-content .gallery-item img` must reset `margin: 0`"
            )
        if not re.search(r"\bborder-radius\s*:\s*0\b", body):
            failures.append(
                "`.post-content .gallery-item img` must reset `border-radius: 0`"
            )
        if not re.search(r"\bobject-fit\s*:\s*cover\b", body):
            failures.append(
                "`.post-content .gallery-item img` must keep `object-fit: cover`"
            )
        if not re.search(r"\bwidth\s*:\s*100%", body) or not re.search(
            r"\bheight\s*:\s*100%", body
        ):
            failures.append(
                "`.post-content .gallery-item img` must keep `width: 100%; height: 100%`"
            )

    lightbox_img_rule = re.search(
        r"\.post-content\s+\.lightbox-inner\s+img\s*\{([^}]*)\}", css_norm
    )
    if not lightbox_img_rule or not re.search(
        r"\bmargin\s*:\s*0\b", lightbox_img_rule.group(1)
    ):
        failures.append(
            "Built CSS missing `.post-content .lightbox-inner img { margin: 0; }`"
        )

    # 2. Touch-device caption visibility & dark-mode background token
    touch_media = re.search(
        r"@media\s*\(\s*hover\s*:\s*none\s*\)\s*,\s*\(\s*max-width\s*:\s*768px\s*\)\s*\{(.*?)\}\s*\}",
        css_norm,
    )
    if not touch_media:
        failures.append(
            "Built CSS missing `@media (hover: none), (max-width: 768px)` block for touch captions"
        )
    else:
        media_body = touch_media.group(1)
        if ".gallery-caption-overlay" not in media_body or not re.search(
            r"\bopacity\s*:\s*1\b", media_body
        ):
            failures.append(
                "Touch media query must make `.gallery-caption-overlay` visible (`opacity: 1`)"
            )

    gallery_item_rule = re.search(r"\.gallery-item\s*\{([^}]*)\}", css_norm)
    if not gallery_item_rule:
        failures.append("Built CSS missing `.gallery-item` rule")
    else:
        item_body = gallery_item_rule.group(1)
        if "#eee" in item_body.lower():
            failures.append(
                "`.gallery-item` still uses hardcoded `#eee` background (must use `var(--code-bg)`)"
            )
        if "var(--code-bg)" not in item_body:
            failures.append(
                "`.gallery-item` missing `var(--code-bg)` dark-mode-friendly background"
            )

    # Ensure mobile lightbox >=44px controls remain intact
    close_rule = re.search(r"\.lightbox-close\s*\{([^}]*)\}", css_norm)
    if not close_rule or "min-width:44px" not in close_rule.group(1).replace(" ", ""):
        failures.append("`.lightbox-close` lost its >=44px touch target sizing")
    if re.search(r"@media\s*\(max-width:\s*600px\)\s*\{\s*\.lightbox-nav\s*\{\s*display:\s*none", css_norm):
        failures.append("`.lightbox-nav` is hidden on mobile (display:none)")

    # 3. Parse gallery HTML for DOM, a11y, hideMeta, and media checks
    parser = GalleryHTMLParser()
    parser.feed(html)

    if parser.has_post_meta:
        failures.append(
            "Gallery page still renders `.post-meta` (set `hideMeta: true` in frontmatter)"
        )

    # Zero empty-src <img> tags anywhere on /gallery/index.html
    for img in parser.all_imgs:
        src = img.get("src")
        if src is None or not src.strip():
            failures.append(
                f"Gallery page has an <img> with empty/missing src attribute: {img}"
            )

    lightbox_img = None
    gallery_photo_srcs: list[str] = []
    for img in parser.article_imgs:
        src = img.get("src")
        alt = img.get("alt")
        if img.get("id") == "lightbox-img":
            lightbox_img = img
        if src is None or not src.strip():
            continue
        if alt is None or not alt.strip():
            failures.append(f"Gallery photo has empty alt attribute: src={src}")
        if not src.startswith("data:"):
            gallery_photo_srcs.append(src)

    if lightbox_img is None:
        failures.append("Gallery page missing `#lightbox-img` element")
    else:
        lb_src = lightbox_img.get("src") or ""
        if not lb_src.startswith("data:image/"):
            failures.append(
                f"`#lightbox-img` should use a valid inline data URI placeholder, got: {lb_src!r}"
            )

    if parser.lightbox_div is None:
        failures.append("Gallery page missing `#lightbox` container")
    else:
        if parser.lightbox_div.get("role") != "dialog":
            failures.append("`#lightbox` missing `role=\"dialog\"`")
        if parser.lightbox_div.get("aria-modal") != "true":
            failures.append("`#lightbox` missing `aria-modal=\"true\"`")
        if not (parser.lightbox_div.get("aria-label") or "").strip():
            failures.append("`#lightbox` missing non-empty `aria-label`")

    if not parser.gallery_items:
        failures.append("Gallery page has no `.gallery-item` elements")
    else:
        missing_a11y = [
            idx
            for idx, item in enumerate(parser.gallery_items)
            if item.get("tabindex") != "0" or item.get("role") != "button"
        ]
        if missing_a11y:
            failures.append(
                f"{len(missing_a11y)} `.gallery-item` element(s) missing `tabindex=\"0\"` or `role=\"button\"`"
            )

    # 4. Real Event Photos Only Policy (format, pixel content, & existence checks)
    if len(set(gallery_photo_srcs)) < 20:
        failures.append(
            f"Expected at least 20 real event photos in gallery, found {len(set(gallery_photo_srcs))}"
        )

    for src in gallery_photo_srcs:
        rel = src.lstrip("/")
        static_file = STATIC_DIR / rel
        pub_file = pub / rel
        if not static_file.exists() or static_file.stat().st_size <= 100:
            failures.append(f"Gallery image missing from static/: {src}")
            continue
        if not pub_file.exists():
            failures.append(f"Gallery image missing from built public/: {src}")

        if static_file.stat().st_size > MAX_CURATED_BYTES:
            failures.append(
                f"Gallery image exceeds 2 MiB ({static_file.stat().st_size} bytes): {src}"
            )

        ok_fmt, fmt_name = is_jpeg_or_webp(static_file)
        if not ok_fmt:
            failures.append(
                f"Gallery image is {fmt_name} (screenshots/flyers/slides/covers not allowed; use real JPEG/WebP event photos): {src}"
            )

        if NON_PHOTO_PATTERN.search(src):
            failures.append(
                f"Gallery image matches forbidden non-photo asset pattern (screenshot/flyer/slide/cover): {src}"
            )

        white_ratio = flat_white_background_ratio(static_file)
        if white_ratio is not None and white_ratio >= 0.30:
            failures.append(
                f"Gallery image has {white_ratio:.0%} flat near-white background (looks like slide/screenshot/flyer, not a real event photo): {src}"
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
        print(f"FAIL: {len(failures)} gallery check(s) failed:")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)

    print("PASS: All gallery checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
