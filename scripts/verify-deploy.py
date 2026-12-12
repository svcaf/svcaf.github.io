#!/usr/bin/env python3
"""
SVCAF Post-Merge Live Deployment Verifier (Issue #27)

Confirms that a merged `main` commit actually built, deployed, and is live on https://svcaf.org/:
  1. Checks GitHub Actions `Deploy Hugo to GitHub Pages` for the target commit SHA on `main`
     completed with conclusion == 'success' (optionally waiting with --wait).
  2. Checks all PR/deploy workflows are active (none silently disabled_inactivity).
  3. Fetches live https://svcaf.org/ (cache-busted) and verifies HTTP 200 and
     `<meta name="build-sha" content="<sha>">` matches origin/main HEAD SHA.

Usage:
  python3 scripts/verify-deploy.py [--sha <sha>] [--wait <seconds>] [--url https://svcaf.org/]
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = "svcaf/svcaf.github.io"
REQUIRED_ACTIVE_WORKFLOWS = {
    ".github/workflows/deploy.yml",
    ".github/workflows/render-check.yml",
    ".github/workflows/content-quality.yml",
    ".github/workflows/opsec-scan.yml",
    ".github/workflows/wordpress-artifacts.yml",
    ".github/workflows/youtube-check.yml",
}


def load_token() -> str:
    env_tok = os.environ.get("GITHUB_ACCESS_TOKEN_SVCAF") or os.environ.get("GITHUB_TOKEN")
    if env_tok:
        return env_tok.strip()
    env_file = Path.home() / ".env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("GITHUB_ACCESS_TOKEN_SVCAF="):
                return line.strip().split("=", 1)[1].strip().strip('"').strip("'")
    raise RuntimeError("GITHUB_ACCESS_TOKEN_SVCAF not found in env or ~/.env")


def gh_get(path: str, token: str):
    url = path if path.startswith("http") else f"https://api.github.com/repos/{REPO}{path}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "svcaf-verify-deploy",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_remote_main_sha(token: str) -> str:
    ref = gh_get("/git/ref/heads/main", token)
    return ref["object"]["sha"]


def fetch_live_build_sha(live_url: str) -> tuple[int, str | None]:
    sep = "&" if "?" in live_url else "?"
    url = f"{live_url}{sep}_cb={int(time.time())}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "svcaf-verify-deploy",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        html = resp.read().decode("utf-8", errors="replace")
        m = re.search(r'<meta\s+name=["\']?build-sha["\']?\s+content=["\']?([0-9a-f]{7,40})["\']?', html, re.I)
        return resp.status, (m.group(1) if m else None)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sha", default="", help="Expected commit SHA (defaults to remote main HEAD)")
    parser.add_argument("--wait", type=int, default=0, help="Max seconds to wait for deploy & CDN propagation")
    parser.add_argument("--url", default="https://svcaf.org/", help="Live site URL")
    args = parser.parse_args()

    token = load_token()
    target_sha = args.sha or get_remote_main_sha(token)
    deadline = time.time() + max(args.wait, 0)

    # 1. Verify required PR/deploy workflows are active
    failures: list[str] = []
    wfs = gh_get("/actions/workflows", token).get("workflows", [])
    for wf in wfs:
        if wf["path"] in REQUIRED_ACTIVE_WORKFLOWS and wf["state"] != "active":
            failures.append(f"Workflow {wf['path']} is NOT active (state={wf['state']})")
        elif wf["state"] != "active":
            print(f"WARN: Non-PR workflow {wf['path']} is {wf['state']}")

    # 2. Wait/check Deploy Hugo to GitHub Pages run for target_sha
    deploy_ok = False
    while True:
        runs = gh_get(f"/actions/runs?head_sha={target_sha}&per_page=10", token).get("workflow_runs", [])
        deploy_runs = [r for r in runs if r["name"] == "Deploy Hugo to GitHub Pages"]
        if deploy_runs:
            latest = deploy_runs[0]
            if latest["status"] == "completed":
                if latest["conclusion"] == "success":
                    print(f"OK: Deploy Hugo to GitHub Pages succeeded for {target_sha[:7]} ({latest['html_url']})")
                    deploy_ok = True
                    break
                failures.append(
                    f"Deploy Hugo to GitHub Pages FAILED for {target_sha[:7]} "
                    f"(conclusion={latest['conclusion']}, {latest['html_url']})"
                )
                break
            if time.time() < deadline:
                print(f"Waiting for deploy run {latest['id']} ({latest['status']})...", flush=True)
                time.sleep(10)
                continue
            failures.append(f"Deploy Hugo to GitHub Pages still {latest['status']} for {target_sha[:7]}")
            break
        if time.time() < deadline:
            print(f"Waiting for deploy run to start for {target_sha[:7]}...", flush=True)
            time.sleep(5)
            continue
        failures.append(f"No 'Deploy Hugo to GitHub Pages' workflow run found for {target_sha[:7]}")
        break

    # 3. Verify live site serves target_sha
    if deploy_ok or not args.wait:
        while True:
            try:
                status, live_sha = fetch_live_build_sha(args.url)
                if status == 200 and live_sha == target_sha:
                    print(f"OK: Live {args.url} verified serving commit {live_sha[:7]}")
                    break
                if time.time() < deadline:
                    print(f"Waiting for CDN propagation (live={live_sha}, expected={target_sha[:7]})...", flush=True)
                    time.sleep(10)
                    continue
                failures.append(
                    f"Live {args.url} (HTTP {status}) build-sha={live_sha!r} does not match expected {target_sha}"
                )
                break
            except Exception as exc:
                if time.time() < deadline:
                    time.sleep(10)
                    continue
                failures.append(f"Failed to fetch live {args.url}: {exc}")
                break

    if failures:
        print(f"FAIL: {len(failures)} deployment verification issue(s):")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)

    print("PASS: Production deployment and live site SHA fully verified.")
    sys.exit(0)


if __name__ == "__main__":
    main()
