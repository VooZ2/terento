#!/usr/bin/env python3
"""Wait until Xcode Cloud has passed one macOS suite for this source.

Usage: wait-for-xcode-cloud.py app|native [--weekly]

Xcode Cloud reports each workflow as a commit status. A result counts for the
checked commit and for commits that differ from it only in files no macOS suite
reads. With --weekly it is the newest result of the last day and a half on
`main`: Xcode Cloud tests `main` on Monday morning, GitHub can start its own weekly
run up to a day later, and `main` can change in between. The check runs of Xcode Cloud are not used: they
can stay "in progress" after the build has ended.
"""
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

REPO = "VooZ2/terento"
CONTEXTS = {"app": "Terento | App tests", "native": "Terento | Native tests"}
REPORTER = "xcode-cloud[bot]"
HISTORY = 100
POLL = 30
START_LIMIT = 15 * 60
RESULT_LIMIT = 75 * 60
WEEKLY = timedelta(hours=36)
# Files that neither macOS suite reads, checked by Tests/ci-test-selection-tests.py.
# This is narrower than the suite selection for a pull request: the suites also
# read the API source and the contracts, whose changes do not select them.
UNREAD_FOLDERS = (".github/", "site/", "site-deploy/")
UNREAD_FILES = {"README.md", "RELEASE_NOTES.md", "Tests/README.md"}
READ_ANYWAY = ("site/updates/",)


def git(*arguments):
    return subprocess.check_output(["git", *arguments], text=True)


def unread(path):
    return path in UNREAD_FILES or (path.startswith(UNREAD_FOLDERS) and not path.startswith(READ_ANYWAY))


def same_source(head, tips=(), git=git):
    """`head`, then commits of its history and of `tips` that give the suites the same files."""
    commits = [head]
    for commit in git("rev-list", f"--max-count={HISTORY}", head, *tips).split():
        if commit != head and all(map(unread, git(
                "diff", "--name-only", "--no-renames", commit, head).splitlines())):
            commits.append(commit)
    return commits


def main_history(head, git=git):
    """`head` and the earlier states of the branch, without the commits of merged pull requests."""
    return git("rev-list", "--first-parent", f"--max-count={HISTORY}", head).split()


def merged_tips(head):
    """The tested commit of the pull request merged as `head`; a squash leaves it out of the history."""
    try:
        for pull in json.loads(subprocess.check_output(
                ["gh", "api", f"repos/{REPO}/commits/{head}/pulls"], text=True, timeout=60)):
            if pull["merged_at"] and pull["merge_commit_sha"] == head:
                git("fetch", "--quiet", "origin", f"refs/pull/{pull['number']}/head")
                return [git("rev-parse", "FETCH_HEAD").strip()]
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"The merged pull request was not found ({type(error).__name__}).", flush=True)
    return []


def status(suite, commit, since=None):
    """Newest Xcode Cloud status of the suite: (state, link), or None."""
    replies = json.loads(subprocess.check_output(
        ["gh", "api", f"repos/{REPO}/commits/{commit}/statuses?per_page=100"], text=True, timeout=60))
    for reply in replies:
        if reply["context"] == CONTEXTS[suite] and (reply["creator"] or {}).get("login") == REPORTER:
            if since and datetime.fromisoformat(reply["created_at"].replace("Z", "+00:00")) < since:
                return None
            return reply["state"], reply["target_url"]
    return None


def wait(suite, commits, status=status, clock=time.monotonic, sleep=time.sleep):
    head, started, watched = commits[0], clock(), commits
    while True:
        elapsed, running, ended = clock() - started, [], None
        try:
            for commit in watched:
                found = status(suite, commit)
                if found and found[0] == "pending":
                    running.append(commit)
                elif found:
                    ended = commit, *found
                    break
            # Later rounds ask only about the head and the commits that have a build.
            watched = [head, *(commit for commit in [*running, *(ended or ())[:1]] if commit != head)]
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
            print(f"GitHub did not answer ({type(error).__name__}), asking again.", flush=True)
            running, ended = [], None
        if ended:
            commit, state, link = ended
            if state == "success":
                return True, f"passed on {commit}: {link}"
            if commit == head or (not running and elapsed >= START_LIMIT):
                return False, f"failed on {commit}: {link}"
        elif not running and elapsed >= START_LIMIT:
            return False, (f"did not start for {head}. In Xcode, start the workflow "
                           f"\"{CONTEXTS[suite].split(' | ')[1]}\" for this branch, then rerun this job.")
        if elapsed >= RESULT_LIMIT:
            return False, f"has no result for {head} yet. Rerun this job when the build has ended."
        sleep(POLL)


def main():
    suite = sys.argv[1]
    head = git("rev-parse", "HEAD").strip()
    if "--weekly" in sys.argv[2:]:
        commits, since = main_history(head), datetime.now(timezone.utc) - WEEKLY
    else:
        commits, since = same_source(head, merged_tips(head)), None
    passed, message = wait(suite, commits, lambda name, commit: status(name, commit, since))
    print(f"Xcode Cloud {suite} suite {message}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
