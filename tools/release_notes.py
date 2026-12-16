"""Release notes that also list the pull requests merged through a feature branch.

GitHub's generated notes only list the pull requests merged into main. A
batch of changes that went through a feature branch (one small pull request
per change, then one pull request feature -> main) shows up as a single line.
This script takes GitHub's generated notes and adds, under each such pull
request, the pull requests that were merged into its branch.

Usage (in the release workflow, with GH_TOKEN set):
    python tools/release_notes.py OWNER/REPO TAG > notes.md
"""
from __future__ import annotations

import json
import re
import subprocess
import sys

PR_URL = re.compile(r"https://github\.com/[^/\s]+/[^/\s]+/pull/(\d+)")


def gh_api(path: str, *args: str) -> object:
    out = subprocess.run(["gh", "api", path, *args], check=True, capture_output=True, text=True)
    return json.loads(out.stdout or "null")


def pr_numbers(notes: str) -> list[int]:
    """The pull requests named in GitHub's generated notes, in order, once each."""
    seen: list[int] = []
    for match in PR_URL.finditer(notes):
        number = int(match.group(1))
        if number not in seen:
            seen.append(number)
    return seen


def branch_prs(pulls: list[dict], branch: str, since: str, until: str) -> list[dict]:
    """Pull requests merged into `branch` after `since` and up to `until`
    (ISO times), oldest first. `since` may be empty (first release)."""
    picked = [p for p in pulls
              if p.get("merged_at") and (p.get("base") or {}).get("ref") == branch
              and since < p["merged_at"] <= until]
    return sorted(picked, key=lambda p: p["merged_at"])


def feature_section(groups: list[tuple[dict, list[dict]]]) -> str:
    """Markdown for each feature pull request and the pull requests it brought in."""
    if not groups:
        return ""
    lines = ["## Changes merged through feature branches", ""]
    for parent, children in groups:
        lines.append(f"* {parent['title']} (#{parent['number']}):")
        lines.extend(f"  * {child['title']} (#{child['number']})" for child in children)
    return "\n".join(lines) + "\n"


def with_feature_prs(notes: str, section: str) -> str:
    """Puts the section before the "Full Changelog" line (or at the end)."""
    if not section:
        return notes
    marker = "**Full Changelog**"
    at = notes.find(marker)
    if at < 0:
        return notes.rstrip() + "\n\n" + section
    return notes[:at].rstrip() + "\n\n" + section + "\n" + notes[at:]


def closed_pulls(repo: str) -> list[dict]:
    pulls: list[dict] = []
    for page in range(1, 11):
        batch = gh_api(f"repos/{repo}/pulls?state=closed&per_page=100&page={page}")
        if not batch:
            break
        pulls.extend(batch)
    return pulls


def main(repo: str, tag: str) -> str:
    try:
        since = gh_api(f"repos/{repo}/releases/latest").get("published_at") or ""
    except subprocess.CalledProcessError:
        since = ""
    notes = gh_api(f"repos/{repo}/releases/generate-notes", "-f", f"tag_name={tag}")["body"]
    pulls = closed_pulls(repo)
    by_number = {p["number"]: p for p in pulls}
    groups = []
    for number in pr_numbers(notes):
        parent = by_number.get(number) or gh_api(f"repos/{repo}/pulls/{number}")
        branch = (parent.get("head") or {}).get("ref", "")
        if not branch or not parent.get("merged_at"):
            continue
        children = branch_prs(pulls, branch, since, parent["merged_at"])
        if children:
            groups.append((parent, children))
    return with_feature_prs(notes, feature_section(groups))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: release_notes.py OWNER/REPO TAG")
    sys.stdout.write(main(sys.argv[1], sys.argv[2]))
