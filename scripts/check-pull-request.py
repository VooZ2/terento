#!/usr/bin/env python3
"""Check that a pull request follows the change rules in AGENTS.md.

Usage: check-pull-request.py name|merge OWNER/REPOSITORY NUMBER

name    The branch, the target and the title. Runs before the tests.
merge   The level, the reviews and the documentation in the description. Runs after
        the tests. For a batch, every pull request in it is checked as well.

The pull request is read from GitHub at run time, so after a corrected title or
description only the failed job has to run again. Pull requests of bots are skipped, a
branch in a fork can have any name, and the names of GitHub's Revert button are accepted.
"merge" compares commits in the current directory, which needs the full history.
"""
import json
import re
import subprocess
import sys
from fnmatch import fnmatchcase
from pathlib import Path

AREAS = ("App", "API", "Admin", "Web", "Docs", "CI", "Batch")
TOPIC = r"[a-z0-9][a-z0-9.-]*"
VERSION = r"\d+\.\d+\.\d+"
BATCH = r"batch-\d{4}-\d{2}-\d{2}(?:-\d+)?"
# Only these go straight to main. Everything else joins a batch first.
TO_MAIN = (BATCH, rf"release-{VERSION}", rf"hotfix-(?!{VERSION}$){TOPIC}", r"revert-\d+-.+")
BRANCHES = TO_MAIN + (rf"(?:api|web|docs|ci)/{TOPIC}",)
LEVELS = ".github/review-levels.json"
REASON = r"not needed, \S.{9,}"


def matches(patterns, text):
    return any(re.fullmatch(pattern, text) for pattern in patterns)


def is_bot(pull):
    return pull["user"]["type"] == "Bot"


def in_fork(pull):  # a deleted fork has no repository
    return (pull["head"]["repo"] or {}).get("full_name") != pull["base"]["repo"]["full_name"]


def target_errors(pull):
    if pull["base"]["ref"] != "main" or matches(TO_MAIN, pull["head"]["ref"]) and not in_fork(pull):
        return []
    return ["Only a batch, release or hotfix branch merges into main. "
            "Change the base of this pull request to the open batch-<date> branch."]


def name_errors(pull):
    if is_bot(pull):
        return []
    errors = []
    if not in_fork(pull):
        if matches(BRANCHES, pull["head"]["ref"]):
            errors += target_errors(pull)
        else:
            errors.append(
                f"Branch {pull['head']['ref']!r}: use batch-<date>, release-<version>, hotfix-<version>-<topic>, "
                "hotfix-<topic>, api/<topic>, web/<topic>, docs/<topic> or ci/<topic>.")
    if not re.match(rf"(?:{'|'.join(AREAS)}): \S|Revert \"", pull["title"]):
        errors.append(f"Title {pull['title']!r}: start with the area: {', '.join(f'{area}:' for area in AREAS)}.")
    return errors


def lowest_level(paths, rules):
    """The first matching pattern gives the level of a path; the riskiest path counts."""
    return max((next((level for pattern, level in rules["levels"] if fnmatchcase(path, pattern)), 2)
                for path in paths), default=1)


def fields(description):
    text = re.sub(r"<!--.*?-->", "", description or "", flags=re.S).replace("\r", "")
    return {name.lower(): value.strip() for name, value in
            re.findall(r"^[-*]? ?(Level|Review|Design|Documentation|Scenarios|Real device):[ \t]*(.*)$", text, flags=re.M)}


def go_errors(name, value, approved):
    match = re.fullmatch(r"GO ([0-9a-f]{7,40})", value)
    if not match:
        return [f"{name}: write 'GO <commit>' after the review."]
    return [] if approved(match[1]) else [
        f"{name}: the GO for {match[1]} does not cover the last commit. Review the difference."]


def description_errors(description, paths, rules, approved):
    """`approved(commit)` tells whether a GO for that commit still covers the pull request."""
    given, errors = fields(description), []
    lowest = lowest_level(paths, rules)
    level = int(given["level"]) if re.fullmatch("[123]", given.get("level", "")) else 0
    if level < lowest:
        errors.append(f"Level: write 1, 2 or 3. The changed files need at least {lowest}.")
    level = max(level, lowest)
    if level > 1:
        errors += go_errors("Review", given.get("review", ""), approved)
    documents = [path for path in paths if path.endswith(".md") and not fnmatchcase(path, "site/*")]
    documentation = given.get("documentation", "")
    if not (documentation == "updated" and documents or re.fullmatch(REASON, documentation)):
        errors.append("Documentation: write 'updated' and change the document, or 'not needed, <reason>'.")
    if any(fnmatchcase(path, pattern) for path in paths for pattern in rules["visual"]):
        design = given.get("design", "")
        if not re.fullmatch(REASON, design):
            errors += go_errors("Design", design, approved)
    if level == 3:
        errors += [f"{name}: write what was done, or 'not needed, <reason>'."
                   for name in ("Scenarios", "Real device") if len(given.get(name.lower(), "")) < 10]
    return errors


def git(*arguments, check=True):
    run = subprocess.run(["git", *arguments], capture_output=True, text=True, timeout=120)
    if check and run.returncode:
        raise RuntimeError(f"git {arguments[0]}: {run.stderr.strip()}")
    return run


def lines(*arguments):
    return git(*arguments).stdout.split()


def is_ancestor(old, new):
    return git("merge-base", "--is-ancestor", old, new, check=False).returncode == 0


def is_clean_merge(commit, base):
    """A merge of the base that is exactly what git makes without a conflict."""
    first, *others = lines("rev-list", "--parents", "-n1", commit)[1:]
    if len(others) != 1 or not is_ancestor(others[0], base):
        return False
    merged = git("merge-tree", "--write-tree", first, others[0], check=False)
    return merged.returncode == 0 and merged.stdout.split()[0] == lines("rev-parse", f"{commit}^{{tree}}")[0]


def covers(reviewed, head, base):
    """A GO stays valid until something other than a clean merge of the base is added."""
    if git("rev-parse", "--verify", f"{reviewed}^{{commit}}", check=False).returncode or not is_ancestor(reviewed, head):
        return False
    return all(is_clean_merge(commit, base) for commit in lines("rev-list", head, f"^{reviewed}", f"^{base}"))


def changed_paths(base, head):
    return git("-c", "core.quotePath=false", "diff", "--name-only", "--no-renames", f"{base}...{head}").stdout.splitlines()


def batch_errors(pull, merged, rules, base, head):
    """Every change of a batch came from a checked pull request, and its documents were read together."""
    errors = go_errors("Documentation", fields(pull["body"]).get("documentation", ""),
                       lambda commit: covers(commit, head, base))
    joined = {item["merge_commit_sha"]: item for item in merged if item["merged_at"]}
    for commit in lines("rev-list", "--first-parent", head, f"^{base}"):
        parents = lines("rev-list", "--parents", "-n1", commit)[1:]
        item = joined.get(commit)
        if item is None:
            if len(parents) != 2 or not is_ancestor(parents[1], base):
                errors.append(f"{commit[:7]} is in the batch without a pull request.")
        elif not is_bot(item):
            before, tip = parents[0], item["head"]["sha"]
            errors += [f"#{item['number']}: {error}" for error in description_errors(
                item["body"], changed_paths(before, commit), rules, lambda go: covers(go, tip, before))]
    return errors


def merge_errors(pull, merged, rules, base, head):
    if is_bot(pull):
        return []
    if matches((BATCH,), pull["head"]["ref"]) and not in_fork(pull):
        return batch_errors(pull, merged, rules, base, head)
    return target_errors(pull) + description_errors(
        pull["body"], changed_paths(base, head), rules, lambda commit: covers(commit, head, base))


def api(path):
    return json.loads(subprocess.check_output(["gh", "api", path], text=True, timeout=60))


def main(mode, repository, number):
    pull = api(f"repos/{repository}/pulls/{number}")
    if mode == "name":
        return name_errors(pull)
    merged = []
    if matches((BATCH,), pull["head"]["ref"]):
        merged = api(f"repos/{repository}/pulls?state=closed&base={pull['head']['ref']}&per_page=100")
    git("fetch", "--quiet", "--no-tags", "origin", f"+refs/heads/{pull['base']['ref']}:refs/gate/base",
        *(f"+refs/pull/{item['number']}/head:refs/gate/{item['number']}" for item in [pull, *merged]))
    return merge_errors(pull, merged, json.loads(Path(LEVELS).read_text()), "refs/gate/base", pull["head"]["sha"])


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] not in ("name", "merge"):
        sys.exit(__doc__)
    found = main(*sys.argv[1:])
    if found:
        sys.exit("\n".join(found + ["See AGENTS.md, Review levels and Branches and pull requests. "
                                    "After you correct the pull request, re-run the failed job."]))
    print(f"PASS: {sys.argv[1]}")
