#!/usr/bin/env python3
"""Reject a pull request whose branch or title does not follow AGENTS.md.

The title is read from GitHub at run time, so a corrected title needs only a
re-run of the failed job. Pull requests of bots are skipped, a branch in a fork
can have any name, and the names that GitHub's Revert button gives are accepted.
"""
import json
import re
import subprocess
import sys

AREAS = ("App", "API", "Admin", "Web", "Docs", "CI")
TOPIC = r"[a-z0-9][a-z0-9.-]*"
VERSION = r"\d+\.\d+\.\d+"
BRANCHES = (
    rf"release-{VERSION}",
    rf"hotfix-{VERSION}-{TOPIC}",
    rf"(?:api|web|docs|ci)/{TOPIC}",
    r"revert-\d+-.+",
)


def name_errors(pull):
    if pull["user"]["type"] == "Bot":
        return []
    errors = []
    head, base = pull["head"], pull["base"]
    in_fork = (head["repo"] or {}).get("full_name") != base["repo"]["full_name"]  # a deleted fork has no repository
    if not in_fork and not any(re.fullmatch(pattern, head["ref"]) for pattern in BRANCHES):
        errors.append(
            f"Branch {head['ref']!r}: use release-<version>, hotfix-<version>-<topic>, "
            "api/<topic>, web/<topic>, docs/<topic> or ci/<topic>.")
    if not re.match(rf"(?:{'|'.join(AREAS)}): \S|Revert \"", pull["title"]):
        errors.append(f"Title {pull['title']!r}: start with the area: {', '.join(f'{area}:' for area in AREAS)}.")
    return errors


if __name__ == "__main__":
    repository, number = sys.argv[1:]
    errors = name_errors(json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{repository}/pulls/{number}"], text=True, timeout=60)))
    if errors:
        sys.exit("\n".join(errors + ["See AGENTS.md, Branches and pull requests."]))
    print("PASS: branch and title")
