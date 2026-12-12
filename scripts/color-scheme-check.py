#!/usr/bin/env python3
"""
SVCAF Option A: Civic Navy & Deep Teal Color Scheme Check (Issue #35)

Verifies source stylesheets (assets/css/extended/*.css), templates/content
inline styles, and built Hugo output in public/assets/css/*.css:
  1. Option A semantic design tokens exist in brand-and-footer.css and built CSS
     for both Light Mode (:root) and Dark Mode ([data-theme="dark"]).
  2. Zero legacy --*-crimson* OR leftover Option B --*-gold* CSS custom property
     declarations or references.
  3. Zero harsh red/crimson/coral/salmon hex codes, named red colors, or
     rgb/rgba() values AND zero leftover gold/amber hex/rgb values across all
     extended CSS files, compiled site CSS (excluding PaperMod's .chroma
     syntax highlighting rules), and inline styles in layouts/ or content/.
  4. Programmatic WCAG 2.1 contrast ratio verification (>= 4.5:1) for all core
     Option A Light & Dark color pairs.

Usage: python3 scripts/color-scheme-check.py [--dir public/]
"""

import argparse
import colorsys
import glob
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent
DEFAULT_PUBLIC = BASE_DIR / "public"
EXTENDED_CSS_DIR = BASE_DIR / "assets" / "css" / "extended"
BRAND_CSS = EXTENDED_CSS_DIR / "brand-and-footer.css"

FORBIDDEN_RED_HEXES = {
    "#b22234",
    "#961b2a",
    "#8f1b29",
    "#b91c1c",
    "#991b1b",
    "#dc2626",
    "#ef4444",
    "#c83244",
    "#c23041",
    "#d94152",
    "#e05263",
    "#f27482",
    "#e05a69",
    "#f87171",
    "#fca5a5",
    "#ff9ba6",
    "#ff8c99",
    "#e11d48",
    "#ff0000",
    "#cc0000",
}

FORBIDDEN_GOLD_AMBER_HEXES = {
    "#b45309",
    "#92400e",
    "#f59e0b",
    "#fbbf24",
    "#fcd34d",
    "#fef3c7",
    "#d97706",
    "#ea580c",
    "#c2410c",
}

FORBIDDEN_RED_RGBS = {
    (178, 34, 52),
    (150, 27, 42),
    (143, 27, 41),
    (185, 28, 28),
    (217, 65, 82),
    (220, 38, 38),
    (239, 68, 68),
    (242, 116, 130),
    (248, 113, 113),
}

FORBIDDEN_GOLD_AMBER_RGBS = {
    (180, 83, 9),
    (146, 64, 14),
    (245, 158, 11),
    (251, 191, 36),
    (252, 211, 77),
    (254, 243, 199),
}

REQUIRED_LIGHT_TOKENS = {
    "--svcaf-navy": "#1e3a5f",
    "--svcaf-navy-hover": "#152c4a",
    "--svcaf-teal": "#0f766e",
    "--svcaf-teal-hover": "#115e59",
    "--svcaf-teal-text": "#0f5e58",
    "--svcaf-teal-tint": "#e6f4f1",
    "--svcaf-slate": "#2b5b84",
    "--svcaf-slate-hover": "#1e3a5f",
    "--svcaf-link-color": "#0f766e",
    "--svcaf-link-hover": "#1e3a5f",
    "--svcaf-heading-color": "#10233d",
    "--svcaf-heading-accent": "#0f766e",
}

REQUIRED_DARK_TOKENS = {
    "--svcaf-navy": "#7dd3fc",
    "--svcaf-navy-btn": "#254e7a",
    "--svcaf-teal": "#2dd4bf",
    "--svcaf-teal-hover": "#5eead4",
    "--svcaf-teal-btn-text": "#082f2a",
    "--svcaf-teal-text": "#5eead4",
    "--svcaf-slate": "#7dd3fc",
    "--svcaf-link-color": "#5eead4",
    "--svcaf-link-hover": "#7dd3fc",
    "--svcaf-heading-color": "#f1f5f9",
    "--svcaf-heading-accent": "#2dd4bf",
}

# Core Option A WCAG 2.1 contrast pairs: (label, fg_hex, bg_hex, min_ratio)
WCAG_COLOR_PAIRS = [
    ("Light: White on Civic Navy (--svcaf-navy)", "#FFFFFF", "#1E3A5F", 4.5),
    ("Light: White on Civic Navy Hover (--svcaf-navy-hover)", "#FFFFFF", "#152C4A", 4.5),
    ("Light: White on Deep Teal (--svcaf-teal)", "#FFFFFF", "#0F766E", 4.5),
    ("Light: White on Deep Teal Hover (--svcaf-teal-hover)", "#FFFFFF", "#115E59", 4.5),
    ("Light: Deep Teal Text (--svcaf-teal-text) on White", "#0F5E58", "#FFFFFF", 4.5),
    ("Light: Deep Teal Text (--svcaf-teal-text) on Teal Tint (#E6F4F1)", "#0F5E58", "#E6F4F1", 4.5),
    ("Light: Slate (--svcaf-slate) on White", "#2B5B84", "#FFFFFF", 4.5),
    ("Light: Link Teal (--svcaf-link-color) on White", "#0F766E", "#FFFFFF", 4.5),
    ("Light: Heading (--svcaf-heading-color) on White", "#10233D", "#FFFFFF", 4.5),
    ("Light: Heading (--svcaf-heading-color) on Cool Surface (#F4F7FA)", "#10233D", "#F4F7FA", 4.5),
    ("Dark: White on Navy Button (--svcaf-navy-btn)", "#FFFFFF", "#254E7A", 4.5),
    ("Dark: White on Navy Button Hover (#1E4066)", "#FFFFFF", "#1E4066", 4.5),
    ("Dark: Pine Charcoal (#082F2A) on Teal (--svcaf-teal)", "#082F2A", "#2DD4BF", 4.5),
    ("Dark: Pine Charcoal (#082F2A) on Teal Hover (#5EEAD4)", "#082F2A", "#5EEAD4", 4.5),
    ("Dark: Teal Text (--svcaf-teal-text) on PaperMod Dark", "#5EEAD4", "#1D1E20", 4.5),
    ("Dark: Teal Text (--svcaf-teal-text) on Dark Card", "#5EEAD4", "#2E2E33", 4.5),
    ("Dark: Sky Navy (--svcaf-navy) on PaperMod Dark", "#7DD3FC", "#1D1E20", 4.5),
    ("Dark: Sky Navy (--svcaf-navy) on Dark Card", "#7DD3FC", "#2E2E33", 4.5),
    ("Dark: Heading (--svcaf-heading-color) on PaperMod Dark", "#F1F5F9", "#1D1E20", 4.5),
    ("Dark: Heading (--svcaf-heading-color) on Dark Card", "#F1F5F9", "#2E2E33", 4.5),
]

HEX_RE = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
RGB_RE = re.compile(r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})")
FORBIDDEN_VAR_RE = re.compile(r"(?<![a-z0-9_-])--[a-z0-9_-]*(?:crimson|gold)[a-z0-9_-]*", re.IGNORECASE)
NAMED_RED_RE = re.compile(
    r"(?:color|background(?:-color)?|border(?:-[a-z-]+)?-color|outline(?:-color)?|fill|stroke)\s*:\s*"
    r"(?:red|crimson|darkred|firebrick|indianred|lightcoral|salmon|tomato|gold|orange|darkorange)\b",
    re.IGNORECASE,
)
CHROMA_RULE_RE = re.compile(r"\.chroma[^{]*\{[^}]*\}", re.IGNORECASE)


def hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    h = hex_str.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    def channel(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = relative_luminance(hex_to_rgb(fg_hex))
    l2 = relative_luminance(hex_to_rgb(bg_hex))
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def is_harsh_red(r: int, g: int, b: int) -> bool:
    """Detect crimson, red, coral, rose, and salmon shades."""
    if (r, g, b) in FORBIDDEN_RED_RGBS:
        return True
    hue, sat, val = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    hue_deg = hue * 360.0
    hsv_red = (hue_deg <= 18.0 or hue_deg >= 330.0) and sat >= 0.30 and val >= 0.45
    rgb_red = (
        r >= 130
        and (r - g) >= 55
        and (r - b) >= 45
        and (b >= g - 15 or g < 75)
    )
    return hsv_red or rgb_red


def is_forbidden_gold_amber(r: int, g: int, b: int) -> bool:
    """Detect leftover Option B warm gold/amber/orange/brown shades."""
    if (r, g, b) in FORBIDDEN_GOLD_AMBER_RGBS:
        return True
    hue, sat, val = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
    hue_deg = hue * 360.0
    return 18.0 < hue_deg <= 52.0 and sat >= 0.50 and val >= 0.45


def scan_css_text(text: str, source_label: str, failures: list[str], strip_chroma: bool = False) -> None:
    check_text = CHROMA_RULE_RE.sub("", text) if strip_chroma else text

    # 1. Forbidden --*-crimson* or --*-gold* CSS custom properties
    bad_vars = sorted(set(FORBIDDEN_VAR_RE.findall(check_text)))
    if bad_vars:
        failures.append(
            f"{source_label}: legacy crimson/gold CSS variable(s) still present: {', '.join(bad_vars)}"
        )

    # 2. Forbidden hex colors (reds + leftover gold/amber)
    bad_reds: set[str] = set()
    bad_golds: set[str] = set()
    for match in HEX_RE.finditer(check_text):
        raw = "#" + match.group(1).lower()
        norm = "#" + ("".join(c * 2 for c in match.group(1).lower()) if len(match.group(1)) == 3 else match.group(1).lower())
        rgb = hex_to_rgb(norm)
        if norm in FORBIDDEN_RED_HEXES or is_harsh_red(*rgb):
            bad_reds.add(f"{raw}{rgb}")
        elif norm in FORBIDDEN_GOLD_AMBER_HEXES or is_forbidden_gold_amber(*rgb):
            bad_golds.add(f"{raw}{rgb}")
    if bad_reds:
        failures.append(
            f"{source_label}: harsh red/crimson/coral hex color(s) found: {', '.join(sorted(bad_reds))}"
        )
    if bad_golds:
        failures.append(
            f"{source_label}: leftover gold/amber/orange hex color(s) found: {', '.join(sorted(bad_golds))}"
        )

    # 3. Forbidden rgb()/rgba() colors
    bad_red_rgbs: set[str] = set()
    bad_gold_rgbs: set[str] = set()
    for match in RGB_RE.finditer(check_text):
        r, g, b = (int(x) for x in match.groups())
        if r <= 255 and g <= 255 and b <= 255:
            if is_harsh_red(r, g, b):
                bad_red_rgbs.add(f"rgb({r}, {g}, {b})")
            elif is_forbidden_gold_amber(r, g, b):
                bad_gold_rgbs.add(f"rgb({r}, {g}, {b})")
    if bad_red_rgbs:
        failures.append(
            f"{source_label}: harsh red/crimson/coral rgb/rgba color(s) found: {', '.join(sorted(bad_red_rgbs))}"
        )
    if bad_gold_rgbs:
        failures.append(
            f"{source_label}: leftover gold/amber/orange rgb/rgba color(s) found: {', '.join(sorted(bad_gold_rgbs))}"
        )

    # 4. Forbidden named red/crimson/gold/orange CSS color keywords
    named_bad = sorted(set(m.group(0).strip() for m in NAMED_RED_RE.finditer(check_text)))
    if named_bad:
        failures.append(
            f"{source_label}: named red/crimson/gold CSS color(s) found: {', '.join(named_bad)}"
        )


def check_tokens(brand_css: str, built_css: str, failures: list[str]) -> None:
    brand_lower = brand_css.lower()
    built_lower = built_css.lower()

    for var_name, expected_val in REQUIRED_LIGHT_TOKENS.items():
        pat = re.compile(rf"{re.escape(var_name)}\s*:\s*{re.escape(expected_val)}\b")
        if not pat.search(brand_lower):
            failures.append(f"brand-and-footer.css missing light-mode token {var_name}: {expected_val}")
        if not pat.search(built_lower):
            failures.append(f"Built CSS missing light-mode token {var_name}: {expected_val}")

    dark_blocks_src = re.findall(r"\[data-theme=['\"]?dark['\"]?\][^{]*\{([^}]*)\}", brand_lower)
    dark_src = "\n".join(dark_blocks_src)
    dark_blocks_built = re.findall(r"\[data-theme=['\"]?dark['\"]?\][^{]*\{([^}]*)\}", built_lower)
    dark_built = "\n".join(dark_blocks_built)

    for var_name, expected_val in REQUIRED_DARK_TOKENS.items():
        pat = re.compile(rf"{re.escape(var_name)}\s*:\s*{re.escape(expected_val)}\b")
        if not pat.search(dark_src):
            failures.append(f"brand-and-footer.css missing dark-mode token {var_name}: {expected_val}")
        if not pat.search(dark_built):
            failures.append(f"Built CSS missing dark-mode token {var_name}: {expected_val}")


def check_inline_styles(failures: list[str]) -> None:
    style_attr_re = re.compile(r'style\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)
    svg_color_re = re.compile(r'(?:fill|stroke)\s*=\s*["\']([^"\']+)["\']', re.IGNORECASE)

    for root_dir in (BASE_DIR / "layouts", BASE_DIR / "content"):
        if not root_dir.exists():
            continue
        for path in sorted(root_dir.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in {".html", ".md"}:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            rel = str(path.relative_to(BASE_DIR))
            snippets = style_attr_re.findall(text) + svg_color_re.findall(text)
            if snippets:
                scan_css_text("\n".join(snippets), f"{rel} (inline style/SVG)", failures, strip_chroma=False)


def check_wcag_contrasts(failures: list[str]) -> None:
    for label, fg, bg, min_ratio in WCAG_COLOR_PAIRS:
        ratio = contrast_ratio(fg, bg)
        if ratio < min_ratio:
            failures.append(
                f"WCAG contrast failure for {label} ({fg} on {bg}): {ratio:.2f}:1 < {min_ratio:.1f}:1"
            )


def run_checks(pub: Path) -> list[str]:
    failures: list[str] = []

    if not BRAND_CSS.is_file():
        failures.append(f"Missing {BRAND_CSS.relative_to(BASE_DIR)}")
        brand_text = ""
    else:
        brand_text = BRAND_CSS.read_text(encoding="utf-8", errors="replace")

    css_files = sorted(glob.glob(str(pub / "assets" / "css" / "*.css")))
    if not css_files:
        failures.append(f"No built CSS found under {pub / 'assets' / 'css'}")
        built_text = ""
    else:
        built_text = "\n".join(Path(f).read_text(encoding="utf-8", errors="replace") for f in css_files)

    # 1. Option A design tokens in source and built CSS
    check_tokens(brand_text, built_text, failures)

    # 2. Scan all extended CSS source files
    for css_path in sorted(EXTENDED_CSS_DIR.glob("*.css")):
        text = css_path.read_text(encoding="utf-8", errors="replace")
        scan_css_text(text, str(css_path.relative_to(BASE_DIR)), failures, strip_chroma=False)

    # 3. Scan compiled CSS in public/assets/css/ (excluding PaperMod .chroma rules)
    for css_file in css_files:
        text = Path(css_file).read_text(encoding="utf-8", errors="replace")
        rel = str(Path(css_file).relative_to(pub))
        scan_css_text(text, f"public/{rel}", failures, strip_chroma=True)

    # 4. Scan inline styles and SVG fill/stroke attributes in layouts/ and content/
    check_inline_styles(failures)

    # 5. Programmatic WCAG 2.1 contrast checks
    check_wcag_contrasts(failures)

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
        print(f"FAIL: {len(failures)} Option A color-scheme check(s) failed:")
        for item in failures:
            print(f"  - {item}")
        sys.exit(1)

    print(
        "PASS: Option A (Civic Navy & Deep Teal) tokens present, zero harsh reds/crimson "
        f"or gold/amber tokens across all source & built CSS, and all {len(WCAG_COLOR_PAIRS)} WCAG 2.1 contrast checks >= 4.5:1."
    )
    sys.exit(0)


if __name__ == "__main__":
    main()
