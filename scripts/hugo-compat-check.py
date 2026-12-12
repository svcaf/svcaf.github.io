#!/usr/bin/env python3
"""
SVCAF Hugo Compatibility & CI Hygiene Checker (Issue #27)

Prevents local-vs-CI Hugo breakage and silent PR-check suppression:
  1. Verifies .hugo-version pins an explicit semver Hugo release.
  2. Fails if any workflow uses unpinned hugo-version: 'latest'.
  3. Fails if any PR-gating workflow mixes `pull_request:` with `schedule:`
     (GitHub auto-disables scheduled workflows after 60 days of inactivity,
     which silently kills PR checks on the same workflow file).
  4. Fails if layouts/ uses Hugo APIs removed in modern Hugo (e.g., .Site.Data / site.Data).
  5. Warns if local `hugo version` lags behind pinned .hugo-version.

Usage: python3 scripts/hugo-compat-check.py [--repo-dir .]
"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).parent.parent

REMOVED_HUGO_APIS = [
    (re.compile(r"(?:\.Site\.Data|\bsite\.Data)\b"), "Use 'hugo.Data' instead of '.Site.Data'/'site.Data' (removed in Hugo v0.172+)"),
    (re.compile(r"\.Site\.IsMultiLingual\b"), "Use 'hugo.IsMultilingual' instead of '.Site.IsMultiLingual'"),
    (re.compile(r"\.Site\.GoogleAnalytics\b"), "Use '.Site.Config.Services.GoogleAnalytics.ID'"),
    (re.compile(r"\.Site\.DisqusShortname\b"), "Use '.Site.Config.Services.Disqus.Shortname'"),
    (re.compile(r"\.Site\.Author\b"), "'.Site.Author' was removed in Hugo; use '.Site.Params.author'"),
    (re.compile(r"\.Site\.Social\b"), "'.Site.Social' was removed in Hugo; use '.Site.Params'"),
    (re.compile(r"\.Page\.Hugo\b"), "Use global 'hugo' instead of '.Page.Hugo'"),
]


def parse_semver(ver: str):
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", ver)
    return tuple(int(x) for x in m.groups()) if m else None


def run_checks(repo_dir: Path) -> tuple[list[str], list[str]]:
    failures: list[str] = []
    warnings: list[str] = []

    # 1. Pinned .hugo-version
    ver_file = repo_dir / ".hugo-version"
    pinned_ver = None
    if not ver_file.is_file():
        failures.append("Missing .hugo-version file pinning exact Hugo version for CI parity")
    else:
        raw_ver = ver_file.read_text(encoding="utf-8").strip()
        if not re.fullmatch(r"\d+\.\d+\.\d+", raw_ver):
            failures.append(f".hugo-version must be an exact semver (e.g. 0.172.1), got: {raw_ver!r}")
        else:
            pinned_ver = raw_ver

    # 2 & 3. Workflow checks
    wf_dir = repo_dir / ".github" / "workflows"
    if wf_dir.is_dir():
        deploy_has_pr = False
        for wf in sorted(wf_dir.glob("*.yml")):
            text = wf.read_text(encoding="utf-8", errors="ignore")
            rel = wf.relative_to(repo_dir)
            if re.search(r"hugo-version:\s*['\"]?latest['\"]?", text):
                failures.append(f"{rel}: unpinned hugo-version: 'latest' (read from .hugo-version instead)")
            has_pr = bool(re.search(r"^\s*pull_request\s*:", text, re.M))
            has_sched = bool(re.search(r"^\s*schedule\s*:", text, re.M))
            has_paths = bool(re.search(r"^\s*paths(?:-ignore)?\s*:", text, re.M))
            if has_pr and has_sched:
                failures.append(
                    f"{rel}: mixes 'pull_request:' and 'schedule:' — GitHub 60-day inactivity auto-disable will silently break PR checks"
                )
            if has_pr and has_paths:
                failures.append(
                    f"{rel}: uses 'paths:'/'paths-ignore:' on a pull_request workflow — if required by branch protection, non-matching PRs deadlock forever ('Expected — Waiting for status to be reported')"
                )
            if wf.name == "deploy.yml" and has_pr:
                deploy_has_pr = True
        if (wf_dir / "deploy.yml").is_file() and not deploy_has_pr:
            failures.append(".github/workflows/deploy.yml must trigger on pull_request so Hugo builds are gated before merge")

    # 4. Removed Hugo APIs in layouts/
    layouts_dir = repo_dir / "layouts"
    if layouts_dir.is_dir():
        for tpl in sorted(layouts_dir.rglob("*.html")):
            rel = tpl.relative_to(repo_dir)
            for lineno, line in enumerate(tpl.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                for pat, msg in REMOVED_HUGO_APIS:
                    if pat.search(line):
                        failures.append(f"{rel}:{lineno}: {msg}")

    # 5. Local-vs-CI Hugo version parity warning (non-blocking warning on older dev machines)
    if pinned_ver:
        try:
            out = subprocess.check_output(["hugo", "version"], text=True, stderr=subprocess.STDOUT)
            local_t = parse_semver(out)
            pinned_t = parse_semver(pinned_ver)
            if local_t and pinned_t and local_t < pinned_t:
                warnings.append(
                    f"Local Hugo v{'.'.join(map(str, local_t))} is older than pinned CI Hugo v{pinned_ver} "
                    f"(upgrade locally or rely on PR 'build' check to verify v{pinned_ver} compatibility)"
                )
        except Exception:
            pass

    return failures, warnings


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-dir", default=str(BASE_DIR))
    args = parser.parse_args()

    failures, warnings = run_checks(Path(args.repo_dir))
    for w in warnings:
        print(f"WARN: {w}")
    if failures:
        print(f"FAIL: {len(failures)} Hugo compatibility / CI hygiene check(s) failed:")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)

    print("PASS: Hugo compatibility & CI hygiene checks passed.")
    sys.exit(0)


if __name__ == "__main__":
    main()
