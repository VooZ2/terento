#!/usr/bin/env python3
"""Drop macOS suites that already passed on the identical source tree.

A push to main (or a release tag on it) carries the tree its pull request was
tested with, because main accepts only up-to-date pull requests. The macOS
suites are then not repeated. Every doubt keeps the suite selected: no merged
pull request, a different tree, a job that was skipped or did not pass, or an
unavailable API.
"""
import json
import subprocess
import sys

REPO = "VooZ2/terento"
MAC_JOBS = {"app": "macOS app tests", "native": "Native safety tests"}


def api(path):
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{REPO}/{path}"], text=True, timeout=60))


def remaining_suites(suites, sha, api=api):
    if not set(suites) & set(MAC_JOBS):
        return suites
    try:
        head = next(
            pull["head"]["sha"] for pull in api(f"commits/{sha}/pulls")
            if pull["merged_at"] and pull["merge_commit_sha"] == sha and pull["base"]["ref"] == "main"
        )
        if api(f"git/commits/{head}")["tree"]["sha"] != api(f"git/commits/{sha}")["tree"]["sha"]:
            return suites
        passed = {
            check["name"] for check in api(f"commits/{head}/check-runs?per_page=100")["check_runs"]
            if check["conclusion"] == "success" and check["app"]["slug"] == "github-actions"
        }
    except (StopIteration, KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"Keeping every selected suite: {type(error).__name__}", file=sys.stderr)
        return suites
    return [suite for suite in suites if MAC_JOBS.get(suite) not in passed]


if __name__ == "__main__":
    print(json.dumps(remaining_suites(json.loads(sys.argv[1]), sys.argv[2])))
