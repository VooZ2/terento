#!/usr/bin/env python3
"""Static contracts for pinned and complete GitHub Actions workflows."""

from __future__ import annotations

import re
import json
import os
import subprocess
import tempfile
import textwrap
import shutil
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
PINNED_ACTION = re.compile(r"^\s*uses:\s*[^\s@]+@[0-9a-f]{40}\s*$")


def verify_refresh_flow():
    import importlib.util
    from unittest.mock import patch
    spec = importlib.util.spec_from_file_location("refresh_flow", REPO_ROOT / "scripts/integrate-compatibility-refresh.py")
    flow = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(flow)
    flow.allowed(flow.FACT_FILES)
    flow.allowed(flow.GENERATED_METADATA_FILES)
    # build-compatibility-pages.py rewrites the Home trust strip, so Home is a refresh fact too.
    expected_markdown = {f"site/{prefix}{page}index.md"
                         for prefix in ("", "de/", "fr/", "pl/", "cs/", "it/") for page in ("compatibility/", "")}
    assert {p for p in flow.FACT_FILES if p.endswith(".md")} == expected_markdown
    assert {p.replace(".md", ".html") for p in expected_markdown} <= set(flow.FACT_FILES)
    for unrelated in ("site/download/index.md", "site/de/guides/install-garmin-maps-mac/index.md"):
        try:
            flow.allowed([unrelated])
        except RuntimeError:
            pass
        else:
            raise AssertionError("unrelated Markdown accepted")

    try:
        flow.allowed(["site/download/index.html"])
    except RuntimeError:
        pass
    else:
        raise AssertionError("unrelated content accepted")
    calls = []
    with patch.dict(os.environ, GITHUB_REPOSITORY=flow.REPO), patch.object(flow, "run", side_effect=lambda *a, **k: calls.append(a) or ""):
        flow.main()
    assert all(c[0] == "git" for c in calls), "no diff must not touch GitHub"

    def exercise_prepare(generated_paths):
        events = []
        final_sha = "f" * 40

        def fake_run(*args, **kwargs):
            events.append(("run", args))
            if args == ("git", "diff", "--name-only", "HEAD"):
                return "\n".join(generated_paths)
            if args == ("git", "rev-parse", "HEAD"):
                return final_sha
            return ""

        with patch.object(flow, "commit_files",
                          side_effect=lambda files, title: events.append(("commit", files, title))), \
             patch.object(flow, "run", side_effect=fake_run):
            assert flow.prepare_refresh_commits() == final_sha
        return events

    changed_events = exercise_prepare(flow.GENERATED_METADATA_FILES)
    changed_labels = [event[2] for event in changed_events if event[0] == "commit"]
    assert changed_labels == [flow.TITLE, flow.SITEMAP_TITLE]
    assert changed_events.index(("commit", flow.FACT_FILES, flow.TITLE)) < changed_events.index(
        ("run", ("python3", "scripts/generate-sitemap.py", "--write")))
    assert ("run", ("python3", "scripts/generate-sitemap.py", "--check")) in changed_events
    assert ("run", ("git", "diff", "--", *flow.GENERATED_METADATA_FILES)) in changed_events

    unchanged_events = exercise_prepare([])
    unchanged_labels = [event[2] for event in unchanged_events if event[0] == "commit"]
    assert unchanged_labels == [flow.TITLE], "unchanged sitemap must not create an empty commit"
    assert not any(event[0] == "run" and event[1][:3] == ("git", "diff", "--")
                   for event in unchanged_events)

    delayed_sha = "c" * 40
    with patch.object(flow, "gh", side_effect=[
        {"number": 310, "headRefOid": "b" * 40},
        {"number": 310, "headRefOid": delayed_sha},
    ]), patch.object(flow.time, "sleep") as sleeper:
        assert flow.wait_for_pr_head(flow.BRANCH, delayed_sha) == {
            "number": 310, "headRefOid": delayed_sha
        }
        sleeper.assert_called_once_with(5)

    staged_calls = []
    with patch.object(flow, "run", side_effect=lambda *a, **k: staged_calls.append(a) or
                      ("\n".join(flow.FACT_FILES) if a == ("git", "diff", "--cached", "--name-only") else "")):
        flow.commit_files(flow.FACT_FILES, flow.TITLE)
    assert staged_calls == [
        ("git", "add", "--", *flow.FACT_FILES),
        ("git", "diff", "--cached", "--name-only"),
        ("git", "diff", "--cached", "--check"),
        ("git", "commit", "-m", flow.TITLE, "-m", flow.MARKER),
    ]

    sha = "a" * 40
    with patch.object(flow, "run", return_value="") as command:
        flow.delete_merged_branch(sha)
        assert command.call_count == 1, "auto-deleted branch must not cause a second delete"
    with patch.object(flow, "run", return_value="b" * 40 + "\trefs/heads/" + flow.BRANCH):
        try:
            flow.delete_merged_branch(sha)
        except RuntimeError:
            pass
        else:
            raise AssertionError("changed branch deleted")
    old = dict(databaseId=1, headSha=sha, event="workflow_dispatch", status="completed", conclusion="success")
    wrong = dict(old, databaseId=2, headSha="b" * 40)
    fresh = dict(old, databaseId=3)
    calls = []
    with patch.object(flow, "runs", side_effect=[[old], [old, wrong, fresh]]), \
         patch.object(flow, "run", side_effect=lambda *a, **k: calls.append(a) or ""), \
         patch.object(flow, "gh", return_value={"headSha": sha, "conclusion": "success", "jobs": [{"name": "build-and-test", "conclusion": "success"}]}):
        assert flow.dispatch_and_wait("swift-ci.yml", flow.BRANCH, sha) == 3
    assert any(c[:4] == ("gh", "workflow", "run", "swift-ci.yml") for c in calls)
    assert any(c[:4] == ("gh", "run", "watch", "3") for c in calls)
    pending_pr = dict(databaseId=4, headSha=sha, event="pull_request", status="completed", conclusion="action_required")
    calls = []
    with patch.object(flow, "runs", return_value=[pending_pr]), \
         patch.object(flow, "run", side_effect=lambda *a, **k: calls.append(a) or ""), \
         patch.object(flow, "gh", return_value={
             "headSha": sha,
             "conclusion": "success",
             "jobs": [{"name": "build-and-test", "conclusion": "success"}],
         }):
        flow.ensure_pull_request_checks(flow.BRANCH, sha)
    assert any(c[:4] == ("gh", "run", "rerun", "4") for c in calls)
    assert any(c[:4] == ("gh", "run", "watch", "4") for c in calls)
    with patch.object(flow, "runs", return_value=[old]), patch.object(flow, "run") as command:
        assert flow.dispatch_and_wait("deploy-site.yml", "main", sha, reuse=True) == 1
        command.assert_not_called()
    for result in ({"headSha": "b" * 40, "conclusion": "success", "jobs": []},
                   {"headSha": sha, "conclusion": "success", "jobs": [{"name": "build-and-test", "conclusion": "failure"}]}):
        with patch.object(flow, "runs", side_effect=[[], [fresh]]), patch.object(flow, "run"), patch.object(flow, "gh", return_value=result):
            try:
                flow.dispatch_and_wait("swift-ci.yml", flow.BRANCH, sha)
            except RuntimeError:
                pass
            else:
                raise AssertionError("wrong SHA or failed required job accepted")
    verify_refresh_deploys_main(flow, sha)
    source = (REPO_ROOT / "scripts/integrate-compatibility-refresh.py").read_text()
    for guard in ('len(prs) > 1', 'marker not in', 'if not prs', 'wait_for_pr_head',
                  'ensure_pull_request_checks', '"event"] == "pull_request"',
                  'FACT_FILES', 'GENERATED_METADATA_FILES', 'SITEMAP_TITLE',
                  '--force-with-lease=refs/heads/{branch}:{old}',
                  '"--required", "--watch"', '"CLEAN"', '"--match-head-commit", sha',
                  'merged["state"] != "MERGED"', 'merged["mergeCommit"]["oid"]', 'reuse=True'):
        assert guard in source, guard
    assert source.index('commit_files(FACT_FILES, TITLE)') < source.index(
        'scripts/generate-sitemap.py", "--write"')
    assert source.index('scripts/generate-sitemap.py", "--check"') < source.index(
        'sha = prepare()')
    assert source.index('ensure_pull_request_checks(branch, sha)') < source.index(
        '"gh", "pr", "checks"')
    assert source.index('merged["state"] != "MERGED"') < source.index('dispatch_and_wait("deploy-site.yml"')
    assert "HEAD:main" not in source and "HEAD:beta" not in source and "--admin" not in source
    assert '"--base", "beta"' not in source and "refs/heads/beta" not in source, (
        "production automation must target main only"
    )
    refresh_call = source[source.index("integrate(BRANCH, MARKER, TITLE"):]
    assert 'ci_inputs=("-f", "selection_base=main")' in refresh_call.split("\n\n")[0], (
        "the compatibility refresh tests only its site changes, not the full native matrix"
    )


def verify_refresh_deploys_main(flow, sha):
    """A changed snapshot goes through a PR into main and deploys only main's exact merge SHA."""
    from unittest.mock import patch
    merged_sha = "d" * 40

    def scenario(main_head):
        calls = []

        def fake_run(*args, **kwargs):
            calls.append(args)
            if args == ("git", "diff", "--name-only", "HEAD"):
                return flow.FACT_FILES[0]
            if args == ("git", "ls-remote", "origin", "refs/heads/main"):
                return f"{main_head}\trefs/heads/main"
            return ""

        responses = iter([
            [],  # no open PR
            {"number": 512, "headRefOid": sha},
            {"headRefOid": sha, "mergeStateStatus": "CLEAN"},
            {"state": "MERGED", "mergeCommit": {"oid": merged_sha}},
            [],  # no remaining PR
        ])
        with patch.dict(os.environ, GITHUB_REPOSITORY=flow.REPO), \
             patch.object(flow, "run", side_effect=fake_run), \
             patch.object(flow, "gh", side_effect=lambda *a: next(responses)), \
             patch.object(flow, "prepare_refresh_commits", return_value=sha), \
             patch.object(flow, "dispatch_and_wait") as dispatch, \
             patch.object(flow, "ensure_pull_request_checks"), \
             patch.object(flow, "delete_merged_branch"):
            flow.integrate(flow.BRANCH, flow.MARKER, flow.TITLE, flow.BODY, flow.FACT_FILES,
                           flow.OWNED_FILES, flow.prepare_refresh_commits,
                           ci_inputs=("-f", "selection_base=main"))
        return calls, dispatch

    calls, dispatch = scenario(merged_sha)
    create = next(c for c in calls if c[:3] == ("gh", "pr", "create"))
    assert create[create.index("--base") + 1] == "main"
    assert dispatch.call_args_list[-1].args == ("deploy-site.yml", "main", merged_sha)
    assert dispatch.call_args_list[-1].kwargs == {"reuse": True}
    assert not any("refs/heads/beta" in c for c in calls)
    try:
        scenario("e" * 40)
    except RuntimeError:
        pass
    else:
        raise AssertionError("a moved main must not be deployed")


def verify_site_deployment_report(deploy_site):
    """Run the report step: a failed live check is reported as FAILED, never as HEALTHY."""
    step = deploy_site.split("- name: Retain website deployment health", 1)[1]
    script = textwrap.dedent(step.split("run: |\n", 1)[1].split("\n      - name:", 1)[0])
    placeholder = "${{ steps.live_content.outcome }}"
    assert script.count("${{") == 1 and placeholder in script
    for outcome, status in (("success", "HEALTHY"), ("failure", "FAILED")):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            sender = root / "python3"
            sender.write_text("#!/bin/sh\nexit 0\n")
            sender.chmod(0o755)
            subprocess.run(["bash", "-c", script.replace(placeholder, outcome)], cwd=REPO_ROOT, check=True,
                           env={**os.environ, "PATH": f"{root}:{os.environ['PATH']}", "RUNNER_TEMP": str(root),
                                "GITHUB_REPOSITORY": "VooZ2/terento", "GITHUB_RUN_ID": "1",
                                "GITHUB_RUN_ATTEMPT": "1", "GITHUB_SHA": "a" * 40, "OPERATIONS_INGEST_SECRET": "x"})
            report = json.loads((root / "terento-site-deployment.json").read_text())
        assert report["status"] == status
        assert report["details"] == {"site_container": "success", "live_manifest": outcome}


def verify_released_fixture_adapter():
    import importlib.util
    spec = importlib.util.spec_from_file_location("released_fixture", REPO_ROOT / "scripts/prepare-released-catalog-tests.py")
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)
    current = (REPO_ROOT / adapter.TEST_PATH).read_text()
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        target = root / adapter.TEST_PATH
        target.parent.mkdir(parents=True)
        runtime = root / "Sources" / "decoder.swift"
        runtime.parent.mkdir()
        runtime.write_text("immutable released production source")
        target.write_text(current)
        adapter.prepare(root)
        assert target.read_text() == current, "fixed tests must remain byte-identical"
        historical = "\n".join(old for old, _, count in adapter.REPLACEMENTS for _ in range(count))
        for name, provider_id, count in adapter.MATRICES:
            contour = ('            let requiresBundledContourFixture = ProcessInfo.processInfo.environment[\n'
                       '                "TERENTO_CATALOG_CONTRACT_PATH"\n'
                       '            ] == nil') if provider_id == "opentopomap" else ""
            historical += f'''\n    private static func {name}() {{
        do {{
            let data = try Data(contentsOf: identityContractCatalogURL)
            let allRowsPass = packages.count == {count} && packages.allSatisfy {{ package in true }}
{contour}
        }} catch {{}}
    }}
'''
        historical += "\n    private static func unchangedConfiguredCatalogCompatibility() {}"
        target.write_text(historical)
        adapter.prepare(root)
        patched = target.read_text()
        assert "Release 26.05" not in patched
        assert "version: package.version" in patched
        assert patched.count("for catalogURL in matrixURLs") == 2
        assert patched.count("provider != nil && rowCountMatches") == 2
        assert patched.count("? packages.count == expectedRowCount : !packages.isEmpty") == 2
        assert patched.count("installationEligibility = provider.map") == 2
        assert patched.count("actualRows=") == 2 and patched.count("expectedRows=") == 2
        assert patched.count("missing-provider") == 2
        assert "? 63 : 0" in patched and "? 177 : 0" in patched
        assert "let requiresBundledContourFixture = catalogURL == bundledCatalogURL" in patched
        assert "unchangedConfiguredCatalogCompatibility() {}" in patched
        assert 'health = "HEALTHY"' not in patched
        adapter.prepare(root)
        assert target.read_text() == patched
        modern = "    private static func testBlockedCatalogStaysVisible() {}\n" + "\n".join(
            new for _, new, count in adapter.REPLACEMENTS for _ in range(count)) + "".join(
            f"\n            let allRowsPass = packages.count == {count} && packages.allSatisfy {{ package in"
            for _, _, count in adapter.MATRICES)
        target.write_text(modern)
        adapter.prepare(root)
        modern_patched = target.read_text()
        assert "? packages.count == 177 : !packages.isEmpty" in modern_patched
        assert "? packages.count == 63 : !packages.isEmpty" in modern_patched
        assert "let allRowsPass = packages.count ==" not in modern_patched
        assert runtime.read_text() == "immutable released production source"
        for drift in (historical.replace("Release 26.05", "Release 26.09"), historical + "\nRelease 26.05", historical.replace("packages.count == 63", "packages.count >= 63"), historical.replace("testEveryBundledFreizeitkarteRowMatchesProviderIdentity", "unknownMatrix")):
            target.write_text(drift)
            try:
                adapter.prepare(root)
            except ValueError:
                assert target.read_text() == drift, "unknown source must not be partially rewritten"
            else:
                raise AssertionError("unknown historical fixture accepted")


def verify_scoped_transport() -> None:
    """Exercise the real request script with a local SSH spy; no network or secrets."""
    script = REPO_ROOT / "scripts/infra/deploy-vps-image.sh"
    subprocess.run(["bash", "-n", str(script)], check=True)
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        spy = root / "ssh"
        spy.write_text("#!/usr/bin/env python3\n" +
            "import json, os, pathlib, sys\n" +
            "args=sys.argv[1:]; key=pathlib.Path(args[args.index('-i')+1])\n" +
            "assert key.stat().st_mode & 0o777 == 0o600\n" +
            "assert 'VPS_SSH_KEY' not in os.environ\n" +
            "pathlib.Path(os.environ['SSH_RECORD']).write_text(json.dumps(args))\n")
        spy.chmod(0o700)
        record = root / "record.json"
        env = dict(os.environ, PATH=str(root)+os.pathsep+os.environ["PATH"],
                   GITHUB_REPOSITORY="VooZ2/terento", GITHUB_REF="refs/heads/main",
                   GITHUB_SHA="a"*40, VPS_IMAGE_DIGEST="sha256:"+"b"*64,
                   VPS_SSH_KEY="synthetic-test-key", RUNNER_TEMP=temporary,
                   SSH_RECORD=str(record))
        for role, ref in (("api", "refs/heads/main"), ("site", "refs/heads/main")):
            result = subprocess.run(["bash", str(script), role], env=dict(env, GITHUB_REF=ref), capture_output=True)
            assert result.returncode == 0, result.stderr.decode()
            args = json.loads(record.read_text())
            assert args[-2:] == [f"terento-ci-{role}@179.198.204.47", "deploy sha256:"+"b"*64+" "+"a"*40]
            assert "StrictHostKeyChecking=yes" in args and "IdentitiesOnly=yes" in args
            key = Path(args[args.index("-i")+1])
            assert not key.parent.exists(), "temporary credentials must be removed"
            record.unlink()
        # Exercise the real retry boundary with a local spy; no connection or delay.
        spy.write_text(spy.read_text() +
            "scenario=os.environ.get('SSH_SCENARIO', '')\n" +
            "counter=pathlib.Path(os.environ.get('SSH_COUNTER', '/dev/null'))\n" +
            "attempt=int(counter.read_text())+1 if counter.exists() else 1\n" +
            "counter.write_text(str(attempt))\n" +
            "if scenario=='timeout' or (scenario=='recover' and attempt<3):\n" +
            " print('ssh: connect to host example port 22: Connection timed out',file=sys.stderr); sys.exit(255)\n" +
            "if scenario in {'lost','auth'}:\n" +
            " print('Connection closed by remote host' if scenario=='lost' else 'Permission denied (publickey)',file=sys.stderr); sys.exit(255)\n")
        sleeper = root / "sleep"
        sleeper.write_text("#!/bin/sh\nexit 0\n")
        sleeper.chmod(0o700)
        counter = root / "attempts"
        for scenario, expected_code, attempts in (("recover", 0, 3), ("timeout", 255, 3), ("lost", 255, 1), ("auth", 255, 1)):
            counter.unlink(missing_ok=True)
            result = subprocess.run(["bash", str(script), "site"],
                env=dict(env, SSH_SCENARIO=scenario, SSH_COUNTER=str(counter)), capture_output=True)
            assert result.returncode == expected_code, result.stderr.decode()
            assert int(counter.read_text()) == attempts
            record.unlink(missing_ok=True)
        rejected = [(["root"], {}), (["site", "extra"], {}),
                    (["api"], {"GITHUB_REF": "refs/tags/v0.1.0"}),
                    (["site"], {"GITHUB_REF": "refs/tags/v0.1.0"}),
                    (["site"], {"GITHUB_REF": "refs/heads/unreviewed"}),
                    (["site"], {"GITHUB_REF": "refs/heads/beta"}),
                    (["api"], {"GITHUB_REF": "refs/heads/beta"}),
                    (["site"], {"GITHUB_REPOSITORY": "someone/terento"}),
                    (["api"], {"VPS_IMAGE_DIGEST": "sha256:"+"b"*64+"; id"}),
                    (["api"], {"GITHUB_SHA": "a"*40+" x"})]
        for args, changes in rejected:
            result = subprocess.run(["bash", str(script), *args], env=dict(env, **changes), capture_output=True)
            assert result.returncode == 64, (args, changes, result.returncode)
            assert not record.exists(), "invalid input reached SSH"
        assert not list(root.glob("rukas-ssh.*"))



def verify_http_transport():
    """Exercise real retry policy with synthetic curl results; no sleeps/network."""
    import importlib.util
    import contextlib
    import io
    from types import SimpleNamespace
    spec = importlib.util.spec_from_file_location("ci_http", REPO_ROOT / "scripts/ci_http.py")
    http = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(http)

    def exercise(sequence, arguments=("--fail",), expected=0):
        pending = list(sequence)
        calls, delays = [], []
        def run(command, **kwargs):
            calls.append(command)
            code, status, body = pending.pop(0)
            Path(command[command.index("--output") + 1]).write_bytes(body)
            assert "--compressed" in command
            return SimpleNamespace(returncode=code, stdout=status.encode())
        with contextlib.redirect_stderr(io.StringIO()):
            result = http.request("synthetic", list(arguments), run=run, sleep=delays.append)
        assert result[0] == expected, result
        assert not pending, pending
        assert delays == [2, 4][:len(calls)-1]
        return result[1]

    assert exercise([(28, "200", b"partial"), (0, "200", b"complete")]) == b"complete"
    for status in ("502", "503", "504", "525"):
        assert exercise([(0, status, b"edge"), (0, "200", b"ok")]) == b"ok"
    exercise([(28, "000", b"")] * 3, expected=75)
    exercise([(0, "503", b"")] * 3, expected=75)
    exercise([(0, "401", b"unauthorized")], expected=1)
    exercise([(60, "000", b"")], expected=1)
    assert exercise([(0, "401", b"")], ("-w", "%{http_code}")) == b"401"
    # A security mismatch (unexpected 200) reaches the caller immediately.
    assert exercise([(0, "200", b"")], ("-w", "%{http_code}")) == b"200"
    # Malformed JSON is never repaired or retried by transport.
    body = exercise([(0, "200", b"broken JSON")])
    try:
        json.loads(body)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid JSON accepted")
    for body, accepted in ((b'{ "status": "ok" }', True), (b'{"status":"down"}', False)):
        result = subprocess.run(["jq", "-e", '.status == "ok"'], input=body, capture_output=True)
        assert (result.returncode == 0) == accepted
    from unittest.mock import patch
    import sys
    # Only exhausted transport errors may become delivery warnings.
    for transport_code, expected in ((75, 0), (1, 1), (0, 0)):
        with patch.object(sys, 'argv', ['ci_http.py', '--observation', 'report']), \
             patch.object(http, 'request', return_value=(transport_code, b'')), \
             patch.dict(os.environ, {'GITHUB_STEP_SUMMARY': ''}), \
             contextlib.redirect_stderr(io.StringIO()):
            assert http.main() == expected



def verify_quality_results():
    import importlib.util
    spec = importlib.util.spec_from_file_location("ci_results", REPO_ROOT / "scripts/check-ci-results.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    results = {key: "skipped" for key in module.SUITES.values()}
    results.update(CHANGES_RESULT="success", SHARED_RESULT="success", LIVE_RESULT="skipped")
    module.validate(["shared", "ci"], results)
    for selected, actual, live in [
        (["app", "ci"], results, False),
        (["ci"], dict(results, CHANGES_RESULT="failure"), False),
        (["ci"], dict(results, NATIVE_RESULT="failure"), False),
        (["ci"], results, True),
        (["unknown"], results, False),
    ]:
        try:
            module.validate(selected, actual, live)
        except ValueError:
            pass
        else:
            raise AssertionError("incomplete selected quality gate accepted")
    module.validate(["app", "ci"], dict(results, APP_RESULT="success", LIVE_RESULT="success"), True)

def load_pull_request_check():
    import importlib.util
    spec = importlib.util.spec_from_file_location("pull_request_check", REPO_ROOT / "scripts/check-pull-request.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verify_pull_request_names():
    """The name check accepts exactly the branches, targets and titles that AGENTS.md lists."""
    module = load_pull_request_check()

    def errors(branch="api/open-problems", title="API: count web installs", user="User", fork=False, base="batch-2027-01-15"):
        head = {"ref": branch, "repo": {"full_name": "someone/terento" if fork else "VooZ2/terento"}}
        return module.name_errors({"user": {"type": user}, "title": title, "head": head,
                                   "base": {"ref": base, "repo": {"full_name": "VooZ2/terento"}}})

    to_main = ("batch-2027-01-15", "batch-2027-01-15-2", "release-1.4.1", "hotfix-1.4.1-install-crash", "hotfix-catalog-down")
    for branch in to_main + ("api/a", "web/map-styles", "docs/readme", "ci/mac-runner"):
        assert not errors(branch=branch), branch
        assert len(errors(branch=branch, base="main")) == (branch not in to_main), branch
    for branch in ("terento-claude/project-thread-uw9ino", "claude/api", "release-next", "hotfix-1.4.1", "batch-next", "api/", "api/Two Words", "main"):
        assert len(errors(branch=branch)) == 1, branch
    for title in ("Shorten the documentation", "Site: new page", "api: lowercase", "API:", "API:no space", "Catalog API: fix"):
        assert len(errors(title=title)) == 1, title
    assert len(errors(branch="fix", title="Fix")) == 2
    # A contributor cannot know the open batch: the merge check stops the pull request, not the tests.
    assert not errors(branch="fix", fork=True, base="main") and errors(branch="fix", title="Fix", fork=True)
    assert not errors(branch="revert-889-ci/xcode-cloud-required", base="main", title='Revert "CI: run the macOS suites in Xcode Cloud"')
    assert not errors(branch="dependabot/pip/urllib3-2.8.1", title="Bump urllib3", user="Bot", base="main")

    rules = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8").split("## Branches and pull requests", 1)[1]
    listed = re.findall(r"^\| `([^`]+)` \|", rules, re.M)
    assert len(listed) == 8, listed
    for branch in listed:
        name = branch.replace("<version>", "1.4.1").replace("<topic>", "topic").replace("<date>", "2027-01-15")
        assert not errors(branch=name), branch
    assert tuple(re.findall(r"`(\w+):`", rules)) == module.AREAS
    # The name check runs before any suite, so a wrong name does not use runner time. The
    # merge check runs after them in the required job, so a GO can be added without new tests.
    workflow = (WORKFLOWS / "swift-ci.yml").read_text(encoding="utf-8")
    assert workflow.index("check-pull-request.py name") < workflow.index("id: selection")
    gate = workflow.split("\n  build-and-test:\n", 1)[1].split("\n  publish-operational-report:\n", 1)[0]
    # A green result for a batch must not count for main after the target changes. Both names are
    # results, not skipped jobs, because GitHub counts a skipped required job as passed.
    assert "github.base_ref != 'main'" in gate and "if: always()" in gate
    assert gate.index("check-ci-results.py") < gate.index("check-pull-request.py merge")
    assert "fetch-depth: 0" in gate and "pull-requests: read" in gate
    assert '      - "batch-*"\n' in workflow.split("pull_request:", 1)[1].split("schedule:", 1)[0]


def verify_pull_request_descriptions():
    """A pull request needs its level, a GO for its last commit and a word about the documents."""
    module = load_pull_request_check()
    rules = json.loads((REPO_ROOT / ".github/review-levels.json").read_text(encoding="utf-8"))
    for path, level in {
        "README.md": 1, "site/de/index.html": 1, "site/styles.css": 1, "site/map-styles/map-styles.js": 2,
        "backend/catalog-api/src/terento_catalog/admin.py": 2, "new-folder/file.py": 2, "scripts/check-pull-request.py": 2,
        "app/TerentoCore/Sources/TerentoPoC/Views/ConnectScreen.swift": 2,
        "app/TerentoCore/Sources/TerentoPoC/Installation/New.swift": 3, "app/TerentoCore/Sources/LibMTPBridge/bridge.c": 3,
        "backend/catalog-api/src/terento_catalog/new_provider.py": 3, "backend/catalog-api/src/terento_catalog/device_catalog.py": 3,
        "backend/catalog-api/src/terento_catalog/collectors/garmin/parser.py": 3, "backend/catalog-api/src/terento_catalog/support_reports.py": 3,
        "backend/catalog-api/src/terento_catalog/migrate.py": 3, "backend/catalog-api/src/terento_catalog/migrations/001_initial.sql": 2,
        "app/TerentoCore/Sources/TerentoPoC/Resources/Maps/catalog.json": 3, "app/Terento/Info.plist": 3, "Terento.xcodeproj/project.pbxproj": 3,
        "contracts/released-catalog-clients.json": 3, "contracts/release-hardware-gates.json": 3, "site-deploy/Caddyfile": 3,
        "Tests/release-source-verification-tests.py": 2, "contracts/map-catalog.schema.json": 3, "scripts/infra/terento-deploy.py": 3, "site/updates/macos-arm64.json": 3,
    }.items():
        assert module.lowest_level([path], rules) == level, path
    assert module.lowest_level(["README.md", "contracts/map-event.schema.json"], rules) == 3
    # A renamed file must not lose its level without notice.
    tracked = subprocess.check_output(["git", "ls-files"], cwd=REPO_ROOT, text=True).splitlines()
    for pattern in [item for item, _ in rules["levels"]] + rules["visual"]:
        assert any(module.fnmatchcase(path, pattern) for path in tracked), f"review-levels.json: no file matches {pattern}"

    template = (REPO_ROOT / ".github/PULL_REQUEST_TEMPLATE.md").read_text(encoding="utf-8")
    assert list(module.fields(template)) == ["level", "review", "design", "documentation", "scenarios", "real device"]
    assert not any(module.fields(template).values()), "the template must not pass by itself"

    def count(paths, reviewed=("abc1234",), **given):
        text = "\r\n".join(f"- {name.replace('_', ' ')}: {value}" for name, value in given.items())
        return len(module.description_errors(text, paths, rules, lambda commit: commit in reviewed))

    skip = "not needed, no document names it"
    code, native, style = ["scripts/a.py"], ["app/TerentoCore/Sources/LibMTPBridge/a.c"], ["site/styles.css"]
    assert count(["README.md"], Level=1, Documentation="updated") == 0
    assert count(["README.md"]) == 2
    assert count(code, Level=2, Review="GO abc1234", Documentation=skip) == 0
    assert count(code, Level=1, Review="GO abc1234", Documentation=skip) == 1, "a level below the path"
    assert count(code, Level=2, Review="GO def5678", Documentation=skip) == 1, "a GO for another commit"
    for review in ("", "NO-GO abc1234", "GO", "abc1234", "pending"):
        assert count(code, Level=2, Review=review, Documentation=skip) == 1, review
    for documentation in ("", "updated", "not needed", "not needed, no", "yes"):
        assert count(code, Level=2, Review="GO abc1234", Documentation=documentation) == 1, documentation
    assert count(code + ["site/index.md"], Level=2, Review="GO abc1234", Documentation="updated") == 1, "a generated page is no document"
    assert count(style, Level=1, Documentation=skip) == 1, "a visible change without a design review"
    assert count(style, Level=1, Documentation=skip, Design="GO abc1234") == 0
    assert count(native, Level=3, Review="GO abc1234", Documentation=skip) == 2
    assert count(native, Level=3, Review="GO abc1234", Documentation=skip, Scenarios="12 cases before the code",
                 Real_device="fenix 8, install and remove pass") == 0
    assert module.fields("<!--\nLevel: 3\n-->\nLevel: 1") == {"level": "1"}


def verify_pull_request_history():
    """A GO covers later clean merges of the target only, and a batch hides no unchecked change."""
    import contextlib
    module = load_pull_request_check()
    rules = {"levels": [["*.md", 1]], "visual": []}
    with tempfile.TemporaryDirectory() as folder, contextlib.chdir(folder):
        def git(*arguments):
            return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com",
                                            "-c", "commit.gpgsign=false", *arguments], text=True, stderr=subprocess.DEVNULL).strip()

        def commit(name, text):
            Path(name).write_text(text)
            git("add", "-A")
            git("commit", "-qm", name)
            return git("rev-parse", "HEAD")

        def merge(branch):
            git("merge", "-q", "--no-ff", "-m", "merge", branch)
            return git("rev-parse", "HEAD")

        git("init", "-qb", "main")
        commit("a.py", "1\n")
        git("checkout", "-qb", "work")
        reviewed = commit("b.py", "1\n")
        assert module.covers(reviewed, reviewed, "main") and module.covers(reviewed[:8], reviewed, "main")
        assert not module.covers("0" * 40, reviewed, "main")
        git("checkout", "-q", "main")
        commit("c.py", "1\n")
        git("checkout", "-q", "work")
        clean = merge("main")
        assert module.covers(reviewed, clean, "main")
        Path("b.py").write_text("changed inside the merge\n")
        git("add", "-A")
        git("commit", "-q", "--amend", "--no-edit")
        assert not module.covers(reviewed, git("rev-parse", "HEAD"), "main"), "a merge that carries its own change"
        git("reset", "-q", "--hard", clean)
        assert not module.covers(reviewed, commit("b.py", "2\n"), "main"), "a later commit"
        git("reset", "-q", "--hard", clean)

        git("checkout", "-qb", "batch-2027-01-15", "main")
        joined = merge("work")
        text = f"Level: 2\nReview: GO {reviewed}\nDocumentation: not needed, no document names it"

        def batch(body=text, sha=joined, documents=None, fork=False, user="User"):
            head = git("rev-parse", "HEAD")
            item = {"number": 1, "merge_commit_sha": sha, "merged_at": "2027-01-15", "body": body,
                    "user": {"type": user}, "head": {"sha": clean}}
            pull = {"user": {"type": "User"}, "body": f"Documentation: GO {documents or head}",
                    "head": {"ref": "batch-2027-01-15", "sha": head, "repo": {"full_name": "someone/x" if fork else "o/r"}},
                    "base": {"ref": "main", "repo": {"full_name": "o/r"}}}
            return module.merge_errors(pull, [item], rules, "main", head)

        assert not batch()
        assert batch(body=None, user="Bot"), "a person's commit in a pull request of a bot"
        assert batch(body=None) and batch(sha="0" * 40) and batch(documents="0" * 40) and batch(fork=True)
        git("checkout", "-q", "main")
        commit("d.py", "1\n")
        git("checkout", "-q", "batch-2027-01-15")
        moved = merge("main")
        assert not batch(documents=joined), "main may move after the reviews"
        commit("e.py", "1\n")
        assert len(batch()) == 1, "a commit that no pull request brought"

        def amend(start):
            git("reset", "-q", "--hard", start)
            Path("a.py").write_text("changed inside the merge\n")
            git("commit", "-qa", "--amend", "--no-edit")
            return git("rev-parse", "HEAD")

        amend(moved)
        assert len(batch()) == 1, "a merge of main that carries its own change"
        assert len(batch(sha=amend(joined))) == 1, "a merge of a pull request that carries more than was reviewed"
        git("reset", "-q", "--hard", "main")
        git("merge", "-q", "--squash", "work")
        git("commit", "-qm", "squash")
        assert not batch(sha=git("rev-parse", "HEAD")), "a squash of the reviewed change"

        # The levels of the target count, not those that the pull request brings.
        Path(".github").mkdir()
        assert git("checkout", "-qb", "levels", "main") == ""
        Path(module.LEVELS).write_text('{"levels": [["*", 1]], "visual": []}')
        assert module.levels("main")["levels"] == [["*", 1]], "a target without the file"
        commit(module.LEVELS, '{"levels": [], "visual": []}')
        Path(module.LEVELS).write_text('{"levels": [["*", 1]], "visual": []}')
        assert module.levels("levels")["levels"] == []


def verify_xcode_cloud_gate():
    """The macOS jobs accept only an Xcode Cloud result that covers the source."""
    import contextlib
    import importlib.util
    import io
    spec = importlib.util.spec_from_file_location("xcode_cloud", REPO_ROOT / "scripts/wait-for-xcode-cloud.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def wait(timeline, commits=("head", "old")):
        """`timeline(commit, seconds)` returns a state, None or an exception to raise."""
        now = [0]
        def status(_suite, commit):
            state = timeline(commit, now[0])
            if isinstance(state, Exception):
                raise state
            return state and (state, "link")
        def sleep(seconds):
            now[0] += seconds
        with contextlib.redirect_stdout(io.StringIO()):
            passed, message = module.wait("app", list(commits), status, lambda: now[0], sleep)
        return passed, now[0], message

    one = lambda state, name="head": lambda commit, _now: state if commit == name else None
    assert wait(one("success"))[:2] == (True, 0)
    for state in ("failure", "error"):
        assert wait(one(state))[:2] == (False, 0), state
    # A running build is awaited, also across a GitHub outage.
    assert wait(lambda commit, now: commit == "head" and ("pending" if now < 1200 else "success") or None)[:2] == (True, 1200)
    assert wait(lambda _commit, now: OSError("offline") if now < 90 else "success")[:2] == (True, 90)
    assert wait(one("pending"))[:2] == (False, module.RESULT_LIMIT)
    # No build: fail with the next step instead of passing.
    passed, seconds, message = wait(one(None))
    assert (passed, seconds) == (False, module.START_LIMIT) and "App tests" in message
    # An earlier result counts, but never hides a failure of the commit itself.
    assert wait(one("success", "old"))[:2] == (True, 0)
    assert wait(lambda commit, _now: "failure" if commit == "head" else "success")[0] is False
    assert wait(one("failure", "old"))[:2] == (False, module.START_LIMIT)
    assert wait(lambda commit, now: "failure" if commit == "old" else ("pending" if now < 600 else "success"))[0] is True

    # A build still running for an earlier commit is followed to its end.
    assert wait(lambda commit, now: commit == "old" and ("pending" if now < 1200 else "success") or None,
                ("head", "none", "old"))[:2] == (True, 1200)

    # Only the Xcode Cloud app may report the result, and its newest status wins.
    def reported(*replies, since=None):
        original = module.subprocess.check_output
        module.subprocess.check_output = lambda *_args, **_options: json.dumps([
            {"context": context, "state": state, "creator": {"login": login}, "target_url": "link",
             "created_at": "2026-01-05T05:20:00Z"}
            for context, state, login in replies])
        try:
            return module.status("app", "head", since)
        finally:
            module.subprocess.check_output = original
    name, bot = "Terento | App tests", "xcode-cloud[bot]"
    assert reported((name, "success", bot), (name, "pending", bot)) == ("success", "link")
    assert reported((name, "success", "someone"), ("Terento | Native tests", "success", bot)) is None
    # The weekly run does not accept the answer of an earlier week.
    day = lambda number: module.datetime(2026, 1, number, tzinfo=module.timezone.utc)
    assert reported((name, "success", bot), since=day(5)) == ("success", "link")
    assert reported((name, "success", bot), since=day(6)) is None

    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=root, text=True, stderr=subprocess.DEVNULL)
        git("init")
        git("config", "user.email", "test@example.invalid")
        git("config", "user.name", "Test")
        def commit(path):
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(path)
            git("add", ".")
            git("commit", "-m", path)
            return git("rev-parse", "HEAD").strip()
        tested = commit("app/Terento/A.swift")
        page = commit("site/index.html")
        assert module.same_source(page, git=git) == [page, tested]
        # Files a macOS suite reads need a new result, also when a change to
        # them alone would not select the suite.
        for path in ("app/Terento/B.swift", "backend/catalog-api/src/terento_catalog/compatibility_evidence.py",
                     "contracts/support-report.schema.json", "Tests/run-test-suite.py", "site/updates/macos-arm64.json",
                     "Terento.xcodeproj/project.pbxproj", "THIRD_PARTY_NOTICES.md", "ci_scripts/ci_post_clone.sh"):
            head = commit(path)
            assert module.same_source(head, git=git) == [head], f"an old result hides a change of {path}"
        # A squash merge carries the tested files without the tested commit.
        squashed = git("commit-tree", "HEAD^{tree}", "-m", "squash").strip()
        assert module.same_source(squashed, [head], git) == [squashed, head]
        # The weekly run follows main itself: a change after the Monday build
        # does not hide its result, and a pull request's own commits do not count.
        monday = head
        git("checkout", "-b", "topic")
        topic = commit("backend/catalog-api/a.py")
        git("checkout", "-")
        git("merge", "--no-ff", "-m", "merge", "topic")
        merged = git("rev-parse", "HEAD").strip()
        assert module.main_history(merged, git)[:2] == [merged, monday] and topic not in module.main_history(merged, git)

    workflow = (WORKFLOWS / "swift-ci.yml").read_text(encoding="utf-8")
    clone = (REPO_ROOT / "ci_scripts/ci_post_clone.sh").read_text(encoding="utf-8")
    for suite, context in module.CONTEXTS.items():
        assert (f"run: python3 scripts/wait-for-xcode-cloud.py {suite} "
                "${{ github.event_name == 'schedule' && '--weekly' || '' }}\n") in workflow
        assert f'"{context.split(" | ")[1]}") suite={suite};' in clone, f"{suite} workflow was renamed"
    assert "runs-on: macos" not in workflow
    built = (REPO_ROOT / "ci_scripts/ci_post_xcodebuild.sh").read_text(encoding="utf-8")
    for check in ("run-app-typography-tests.sh", "cmp LICENSE", "cmp THIRD_PARTY_NOTICES.md", "CFBundleIdentifier",
                  "LSMinimumSystemVersion", "Packaging/AppStore/verify-app-store-build.sh"):
        assert check in built, f"built app check is missing: {check}"

def verify_live_manifest():
    import importlib.util
    spec = importlib.util.spec_from_file_location("live_manifest", REPO_ROOT / "scripts/check-live-release-manifest.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    expected = json.loads((REPO_ROOT / "site/updates/macos-arm64.json").read_text())
    module.validate(expected, dict(expected))
    for field in module.FIELDS:
        for actual in ({k:v for k,v in expected.items() if k != field}, dict(expected, **{field: None})):
            try:
                module.validate(expected, actual)
            except ValueError:
                pass
            else:
                raise AssertionError(f"live manifest accepted invalid {field}")
    stale = dict(expected, build=expected['build'] - 1)
    try:
        module.validate(expected, stale)
    except ValueError:
        pass
    else:
        raise AssertionError("old live build accepted")


def verify_release_reporting(swift):
    """Execute the actual selection shell against real temporary git history."""
    import textwrap
    shell = swift.split("      - name: Select suites from changed paths", 1)[1].split("        run: |\n", 1)[1].split("\n  site-tests:", 1)[0]
    shell = textwrap.dedent(shell)
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        (root / "Tests").mkdir()
        (root / "Tests/select-test-suites.py").write_text((REPO_ROOT / "Tests/select-test-suites.py").read_text())
        manifest = root / "site/updates/macos-arm64.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text('{"build":29}')
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=root, text=True, stderr=subprocess.DEVNULL).strip()
        git("init")
        git("config", "user.email", "test@example.invalid")
        git("config", "user.name", "Test")
        git("add", ".")
        git("commit", "-m", "initial")
        before = git("rev-parse", "HEAD")
        manifest.write_text('{"build":30}')
        git("add", ".")
        git("commit", "-m", "publish next build")
        after = git("rev-parse", "HEAD")
        for event, ref, base, expected in (
            ("push", "refs/heads/main", before, "true"),
            ("pull_request", "refs/pull/1/merge", before, "false"),
            ("push", "refs/heads/beta", before, "false"),
            ("push", "refs/tags/v1.0.0", before, "false"),
            ("workflow_dispatch", "refs/heads/main", "", "false"),
            ("push", "refs/heads/main", after, "false"),
        ):
            output = root / "output"
            output.write_text("")
            subprocess.run(["bash", "-c", shell], cwd=root, check=True, capture_output=True,
                env={**os.environ, "EVENT_NAME":event, "GITHUB_REF":ref, "BASE_SHA":base,
                     "BASE_REF":"main" if event == "pull_request" else "", "GITHUB_SHA":after,
                     "GITHUB_OUTPUT":str(output)})
            values = dict(line.split("=", 1) for line in output.read_text().splitlines())
            assert values["release_manifest_changed"] == expected, (event, ref, values)
            if expected == "true":
                assert set(json.loads(values["suites"])) == {"site", "release", "shared", "ci"}
            if ref.startswith("refs/tags/"):
                assert set(json.loads(values["suites"])) == {"site", "app", "native", "backend", "release", "shared", "ci"}
        # Xcode Cloud does not build a pull request to a batch; the batch itself runs these suites.
        source = root / "app/TerentoCore/Sources/TerentoPoC/App.swift"
        source.parent.mkdir(parents=True)
        source.write_text("// app\n")
        git("add", ".")
        git("commit", "-m", "app change")
        for target, native in (("main", True), ("batch-2027-01-15", False)):
            output.write_text("")
            subprocess.run(["bash", "-c", shell], cwd=root, check=True, capture_output=True,
                env={**os.environ, "EVENT_NAME":"pull_request", "GITHUB_REF":"refs/pull/1/merge", "BASE_SHA":after,
                     "BASE_REF":target, "GITHUB_SHA":git("rev-parse", "HEAD"), "GITHUB_OUTPUT":str(output)})
            suites = set(json.loads(dict(line.split("=", 1) for line in output.read_text().splitlines())["suites"]))
            assert bool(suites & {"app", "native"}) == native and suites, (target, suites)
        git("reset", "--hard", after)
        # A dispatch with selection_base tests only the task branch's changes.
        git("update-ref", "refs/remotes/origin/main", after)
        git("update-ref", "refs/remotes/origin/beta", after)
        page = root / "site/compatibility/index.html"
        page.parent.mkdir(parents=True)
        page.write_text("<html></html>\n")
        git("add", "site/compatibility/index.html")
        git("commit", "-m", "refresh compatibility snapshot")
        refresh_sha = git("rev-parse", "HEAD")
        def dispatch(ref, selection_base):
            output = root / "output"
            output.write_text("")
            process = subprocess.run(["bash", "-c", shell], cwd=root, capture_output=True,
                env={**os.environ, "EVENT_NAME":"workflow_dispatch", "GITHUB_REF":ref, "BASE_SHA":"",
                     "SELECTION_BASE":selection_base, "GITHUB_SHA":refresh_sha, "GITHUB_OUTPUT":str(output)})
            if process.returncode:
                return None
            values = dict(line.split("=", 1) for line in output.read_text().splitlines())
            return set(json.loads(values["suites"]))
        assert dispatch("refs/heads/terento/compatibility-snapshot-refresh", "main") == {"site", "shared", "ci"}
        assert dispatch("refs/heads/terento/compatibility-snapshot-refresh", "beta") is None
        assert dispatch("refs/heads/terento/compatibility-snapshot-refresh", "") == {"site", "app", "native", "backend", "release", "shared", "ci"}
        assert dispatch("refs/heads/terento/compatibility-snapshot-refresh", "origin/beta") is None
        assert dispatch("refs/heads/beta", "beta") is None
        assert dispatch("refs/heads/main", "main") is None
        assert dispatch("refs/tags/v1.0.0", "beta") is None
    report = swift.split("  publish-operational-report:", 1)[1]
    assert "needs.changes.outputs.release_manifest_changed == 'true'" in report
    verify_report_gate(report)
    assert report.index("Reject superseded release metadata") < report.index("Build consolidated health report")
    assert 'scripts/check-live-release-manifest.py "$RUNNER_TEMP/current-release-manifest.json" site/updates/macos-arm64.json' in report
    assert "if: always() && steps.report.outcome == 'success'" in report
    assert 'if [ "$GATE_RESULT" = "success" ]; then' in report

def verify_main_only_job(workflow, job):
    """A production job may run only for VooZ2/terento on main, for every trigger."""
    body = workflow.split(f"\n  {job}:\n", 1)[1]
    body = re.split(r"^  [A-Za-z0-9_-]+:\s*$", body, maxsplit=1, flags=re.M)[0]  # this job only
    condition = re.search(r"^    if: (.+)$", body, re.M)
    assert condition, f"{job} must have its own main-only condition"
    condition = condition.group(1)
    expression = condition.replace("&&", "and").replace("||", "or").replace(
        "github.repository", "repository").replace("github.ref", "ref")
    assert "github." not in expression and "event" not in expression, condition
    def runs(ref, repository="VooZ2/terento"):
        return eval(expression, {}, dict(ref=ref, repository=repository))
    assert runs("refs/heads/main")
    # Old or recreated beta, task branches, tags and PR merges never deploy.
    for ref in ("refs/heads/beta", "refs/heads/terento/task", "refs/tags/v1.0.0-build44",
                "refs/tags/v1.1.0-beta.1-build50", "refs/pull/1/merge"):
        assert not runs(ref), (job, ref)
    assert not runs("refs/heads/main", repository="someone/terento")


def verify_report_gate(report):
    """Only main may send production reports: never beta, task branches or tags."""
    condition = report.split("    if: >-\n", 1)[1].split("\n    needs:", 1)[0]
    expression = " ".join(condition.split())
    assert "startsWith(github.ref, 'refs/tags/v')" not in expression, "a tag must never send a report"
    assert 'git ls-remote origin refs/heads/main' in report
    replacements = (
        ("always() &&", "True and"), ("&&", "and"), ("||", "or"),
        ("needs.changes.outputs.release_manifest_changed", "manifest"),
        ("github.event_name", "event"), ("github.ref", "ref"),
        ("inputs.send_health_report", "send"), ("inputs.run_release_gate", "gate"),
    )
    for old, new in replacements:
        expression = expression.replace(old, new)
    def sends(event, ref, manifest="false", send=False, gate=False):
        return eval(expression, {}, dict(event=event, ref=ref, manifest=manifest, send=send, gate=gate))
    assert sends("push", "refs/heads/main", manifest="true")
    assert sends("schedule", "refs/heads/main")
    assert sends("workflow_dispatch", "refs/heads/main", send=True)
    assert sends("workflow_dispatch", "refs/heads/main", gate=True)
    for event, ref, kwargs in (
        ("push", "refs/heads/beta", {"manifest": "true"}),
        ("schedule", "refs/heads/beta", {}),
        ("workflow_dispatch", "refs/heads/beta", {"send": True, "gate": True}),
        ("workflow_dispatch", "refs/heads/terento/compatibility-snapshot-refresh", {"send": True, "gate": True}),
        ("push", "refs/tags/v1.1.0-beta.1-build50", {}),
        ("push", "refs/tags/v1.0.0-build44", {}),
        ("push", "refs/heads/main", {}),
        ("workflow_dispatch", "refs/heads/main", {}),
        ("pull_request", "refs/pull/1/merge", {}),
    ):
        assert not sends(event, ref, **kwargs), (event, ref, kwargs)


def verify_backend_bootstrap_shells():
    """Exercise the missing-dependency path without installing packages."""
    for shell in ("sh", "bash", "zsh"):
        executable = shutil.which(shell)
        if executable is None:
            continue
        with tempfile.TemporaryDirectory(prefix="terento bootstrap ") as directory:
            root = Path(directory)
            tests = root / "Tests"
            tests.mkdir()
            shutil.copy(REPO_ROOT / "Tests/backend-python-runtime.sh", tests)
            binaries = root / "bin"
            binaries.mkdir()
            python = binaries / "python3.13"
            python.write_text("""#!/bin/sh
if [ "$1" = "-" ]; then
    input=$(cat)
    case "$input" in *importlib.metadata*) exit 1;; *) exit 0;; esac
fi
if [ "$2" = "venv" ]; then
    mkdir -p "$3/bin"
    cp "$0" "$3/bin/python"
else
    printf '%s\\n' "$@" > "$BOOTSTRAP_ARGUMENTS"
fi
""")
            python.chmod(0o755)
            runner = tests / "runner.sh"
            runner.write_text('set -eu\n. "$(dirname "$0")/backend-python-runtime.sh"\n')
            arguments = root / "arguments"
            env = dict(os.environ, PATH=f"{binaries}:{os.environ['PATH']}",
                       BOOTSTRAP_ARGUMENTS=str(arguments))
            env.pop("TERENTO_PYTHON_BIN", None)
            subprocess.run([executable, str(runner)], env=env, check=True,
                           capture_output=True, text=True)
            assert arguments.read_text().splitlines() == [
                "-m", "pip", "install", "--disable-pip-version-check", "-e",
                f"{root}/backend/catalog-api[test]",
            ], f"{shell} must pass the literal test extra as one argument"
    print("PASS: clean backend bootstrap preserves test extra across shells")


def main() -> int:
    verify_backend_bootstrap_shells()
    workflow_files = sorted(WORKFLOWS.glob("*.yml")) + sorted(WORKFLOWS.glob("*.yaml"))
    assert workflow_files, "no GitHub workflows found"
    for workflow in workflow_files:
        source = workflow.read_text(encoding="utf-8")
        assert "permissions:" in source, f"{workflow.name}: permissions must be explicit"
        for line_number, line in enumerate(source.splitlines(), start=1):
            if line.lstrip().startswith("uses:"):
                local_call = re.fullmatch(
                    r"\s*uses: (\./\.github/workflows/[a-z0-9-]+\.yml)\s*", line
                )
                if local_call:
                    assert (REPO_ROOT / local_call.group(1)).is_file(), "local workflow is missing"
                assert PINNED_ACTION.match(line) or local_call, (
                    f"{workflow.name}:{line_number}: action must be pinned to a full SHA"
                )

    swift = (WORKFLOWS / "swift-ci.yml").read_text(encoding="utf-8")
    for contract in (
        "send_health_report:",
        "run_release_gate:",
        "github.event_name == 'workflow_dispatch' && inputs.send_health_report",
        "inputs.send_health_report || inputs.run_release_gate",
        "'build-and-test (not for main)' || 'build-and-test' }}",
        "Tests/select-test-suites.py --json --stdin",
        "selection_base:",
        "SELECTION_BASE: ${{ inputs.selection_base }}",
        "if: github.event_name == 'schedule' || (github.event_name == 'workflow_dispatch' && inputs.selection_base == '') || startsWith(github.ref, 'refs/tags/v')",
        "LIVE_REQUIRED: ${{ github.event_name == 'schedule' || (github.event_name == 'workflow_dispatch' && inputs.selection_base == '') || startsWith(github.ref, 'refs/tags/v') }}",
        "docker build --pull=false -f site-deploy/Dockerfile",
        "scripts/send-weekly-health-report.py",
        "TERENTO_OPERATIONS_INGEST_SECRET",
        "SMTP2GO_USERNAME",
        "SMTP2GO_PASSWORD",
        "https://api.terento.app/internal/operations/observations",
        "https://api.terento.app/internal/operations/report-context",
        'catalog_\\(.id)_status',
        '"$RUNNER_TEMP/terento-operational-report.json" "$RUNNER_TEMP/terento-catalog-report-context.json"',
    ):
        assert contract in swift, f"swift-ci.yml is missing {contract!r}"
    assert '"freizeitkarte"' not in swift and '"opentopomap"' not in swift, (
        "the weekly report must pass every report-context provider through, not a hardcoded subset"
    )

    reusable = (WORKFLOWS / "reusable-catalog-api-quality.yml").read_text(encoding="utf-8")
    for contract in (
        "workflow_call:", "postgres:16-alpine", 'python-version: "3.12"',
        'node-version: "22"', 'backend/catalog-api[test]',
        "Tests/run-backend-tests.sh", "Database(settings.database_url).health()",
        "docker build --pull=false -t terento-catalog-api:ci",
        'PGLITE_VERSION: "0.5.8"',
        "PGLITE_INTEGRITY: \"sha512-",
        "--no-save --ignore-scripts",
        '"@electric-sql/pglite@$PGLITE_VERSION"',
        "entry.integrity !== process.env.PGLITE_INTEGRITY",
        'echo "PGLITE_MODULE_PATH=$pglite_root/node_modules/@electric-sql/pglite" >> "$GITHUB_ENV"',
        'CI: "true"',
    ):
        assert contract in reusable, f"reusable API quality gate is missing {contract!r}"
    assert reusable.index("Install pinned PGlite") < reusable.index("Tests/run-backend-tests.sh"), (
        "PostgreSQL regressions need PGlite before the backend suite runs"
    )
    assert reusable.count("          terento-catalog-migrate\n") == 2
    assert "secrets." not in reusable
    assert "ref:" not in reusable, "checkout must use the caller commit"
    assert "uses: ./.github/workflows/reusable-catalog-api-quality.yml" in swift
    assert "      - backend-tests" in swift

    deploy_api = (WORKFLOWS / "deploy-catalog-api.yml").read_text(encoding="utf-8")
    assert "uses: ./.github/workflows/reusable-catalog-api-quality.yml" in deploy_api
    assert "confirm_production_deploy:" in deploy_api
    assert "default: false" in deploy_api
    assert "github.event_name == 'workflow_dispatch'" in deploy_api
    assert "inputs.confirm_production_deploy == true" in deploy_api
    assert "vars.TERENTO_FIXED_OPS_INSTALLED == 'true'" in deploy_api
    assert "  migrate:" not in deploy_api
    assert "bash scripts/infra/migrate-vps-image.sh" not in deploy_api
    assert "needs.publish.outputs.migration_063_sha256" not in deploy_api
    assert "needs.publish.outputs.migrate_py_sha256" not in deploy_api
    assert "bash scripts/infra/deploy-vps-image.sh api" in deploy_api
    assert "needs: publish" in deploy_api

    cache_pattern = re.search(r"grep -Eiq '([^']+)' \"\$policy_headers_file\"", deploy_api).group(1)
    for header, expected in [
        ("cache-control: no-store\r\n", True),
        ("Cache-Control: private, no-store\n", True),
        ("cache-control: no-store, private\r\n", True),
        ("cache-control: public\r\n", False),
        ("cache-control: no-store-invalid\r\n", False),
    ]:
        result = subprocess.run(["grep", "-Ei", cache_pattern], input=header,
                                text=True, capture_output=True)
        assert (result.returncode == 0) == expected, repr(header)

    assert "needs: tests" in deploy_api, "catalog deploy must wait for backend tests"
    assert "Retain API deployment health" in deploy_api
    assert "https://api.terento.app/internal/operations/report-context" in deploy_api
    assert "retry_curl()" in deploy_api
    assert "map-catalog" in deploy_api
    assert "python3 scripts/ci_http.py" in deploy_api
    assert "map-catalog --fail --silent --show-error --compressed" in deploy_api
    assert "--max-time 60" in deploy_api
    assert "--retry 1" not in deploy_api
    assert "verify-release-client-contract:" in deploy_api
    assert "Packaging/validate-released-map-catalog.sh" in deploy_api
    assert "TERENTO_ADMIN_ACCESS_REQUIRED: 'false'" in deploy_api
    deploy_site = (WORKFLOWS / "deploy-site.yml").read_text(encoding="utf-8")
    assert "Retain website deployment health" in deploy_site
    verify_site_deployment_report(deploy_site)
    assert "--observation deployment-observation" in deploy_site
    assert "--observation deployment-observation" in deploy_api
    publisher = (WORKFLOWS / "publish-vps-images.yml").read_text(encoding="utf-8")
    assert "workflow_call:" in publisher
    assert "digest: ${{ steps.image.outputs.digest }}" in publisher
    assert "value: ${{ jobs.publish.outputs.digest }}" in publisher
    assert "refs/tags/" not in publisher
    assert "pull_succeeded=false" in publisher
    assert "GHCR pull attempt" in publisher
    assert 'sleep $((attempt * 2))' in publisher
    assert "VPS_SSH_KEY" not in publisher and "environment:" not in publisher
    assert "secrets." not in publisher.replace("secrets.GITHUB_TOKEN", "TOKEN")
    assert "io.terento.migration.063.sha256" not in publisher
    assert "io.terento.migrate.py.sha256" not in publisher
    assert "migration_063_sha256" not in publisher
    assert "migrate_py_sha256" not in publisher
    assert "value: ${{ jobs.publish.outputs.build_timestamp }}" in publisher
    for gate in ("Tests/run-site-tests.sh", "Tests/run-release-documentation-tests.sh",
                 "Tests/run-release-legal-content-tests.sh"):
        assert gate in publisher
    for role, source in (("api", deploy_api), ("site", deploy_site)):
        assert "needs: publish" in source
        assert f"environment: rukas-{role}" in source
        assert f"bash scripts/infra/deploy-vps-image.sh {role}" in source
        assert "${{ needs.publish.outputs.digest }}" in source
        assert "github.ref == 'refs/heads/main'" in source
        assert "refs/heads/beta" not in source, f"{role} production deploy must run from main only"
        assert "github.event_name == 'workflow_dispatch' ||" not in source
        assert "TERENTO_SITE_SSH" not in source
        assert "scp " not in source and "bash -s" not in source
        assert "Synchronize operations ingest secret" not in source

    assert not (WORKFLOWS / "build-catalog-migration-candidate.yml").exists()
    assert not (REPO_ROOT / "scripts/infra/migrate-vps-image.sh").exists()
    assert "candidate_source_ref" not in publisher
    assert "candidate_source_sha" not in publisher
    publisher_validation = publisher.index("name: Validate release source and target")
    publisher_build = publisher.index("name: Build and publish immutable release")
    assert publisher_validation < publisher_build
    assert publisher.index('git status --porcelain=v1 --untracked-files=all', publisher_validation) < publisher.index('docker build --platform linux/amd64', publisher_build)
    assert publisher.index('git show --check --oneline "$GITHUB_SHA"', publisher_validation) < publisher.index('docker push "$image:$image_tag"', publisher_build)
    assert publisher.count('image_tag="sha-$GITHUB_SHA"') == 1
    assert "CANDIDATE_SOURCE_" not in publisher
    assert "candidate-" not in publisher
    assert 'local_image_id="$(docker image inspect --format \'{{.Id}}\' "$image:$image_tag")"' in publisher
    assert '[[ "$pulled_image_id" == "$local_image_id" ]]' in publisher
    assert 'docker push "$image:latest"' not in publisher
    assert 'docker push "$image:current"' not in publisher
    assert 'docker push "$image:production"' not in publisher
    assert '[[ "$(git rev-parse HEAD)" == "$GITHUB_SHA" ]]' in publisher
    rejection = (WORKFLOWS / "check-vps-access.yml").read_text(encoding="utf-8")
    assert "expect 64 id" in rejection
    assert "expect 0 " not in rejection and "expect 1 " not in rejection
    assert "f7e394d" not in rejection
    assert "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in swift
    assert "tags:" not in deploy_site, "a tag must not duplicate the main site deployment"
    for dockerfile in ("site-deploy/Dockerfile", "backend/catalog-api/Dockerfile"):
        for line in (REPO_ROOT / dockerfile).read_text(encoding="utf-8").splitlines():
            if line.startswith("FROM "):
                assert re.match(r"FROM \S+:\S+@sha256:[0-9a-f]{64}(\s|$)", line), f"{dockerfile} base image must be tag@digest: {line}"
    dockerignore = (REPO_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    for private in ("site/AGENTS.md", "site/**/README.md"):
        assert private in dockerignore, f"the public site image must not serve {private}"
    for needed in ("site", "site-deploy", "site-deploy/Caddyfile"):
        assert needed not in dockerignore, f"the site image needs {needed}"
    assert "scripts/check-live-release-manifest.py" in deploy_site
    assert "run: python3 scripts/verify-live-site.py" in deploy_site
    assert "write" not in re.findall(r"^\s+(?:actions|contents|pull-requests): (\w+)", deploy_site.split("\n  deploy:\n", 1)[1], re.M)
    assert "gh pr" not in deploy_site and "git push" not in deploy_site
    assert "internal/infra/vps/deployment/site/compose.json" not in deploy_site
    assert "git diff --quiet" in deploy_site
    assert "steps.current.outputs.deploy == 'true'" in deploy_site
    assert '"site/**"' in deploy_site
    assert '"!site/**/*.md"' not in deploy_site, "generated Markdown sidecars must trigger site deployment"
    trigger = {path.removesuffix("/**") for path in re.findall(r'^      - "([^!"]+)"$', deploy_site, re.M)}
    freshness = deploy_site.split('git diff --quiet "$GITHUB_SHA" "$latest" -- ', 1)[1].split("':(exclude)", 1)[0]
    assert trigger == set(freshness.replace("\\", " ").split()), "the trigger and the freshness check must cover the same files"
    assert '"!site-deploy/**/*.md"' in deploy_site, "repository documentation should not trigger site deployment"
    assert "':(exclude)site-deploy/**/*.md'" in deploy_site
    assert "actions/upload-artifact@" in swift
    assert "actions/upload-artifact@" in reusable
    assert "schedule:" in swift
    assert "github.event_name == 'schedule' || startsWith(github.ref" not in swift
    verify_release_reporting(swift)
    verify_quality_results()
    verify_pull_request_names()
    verify_pull_request_descriptions()
    verify_pull_request_history()
    verify_xcode_cloud_gate()
    verify_live_manifest()
    verify_http_transport()
    verify_scoped_transport()
    refresh = (WORKFLOWS / "refresh-compatibility-snapshot.yml").read_text(encoding="utf-8")
    assert "cron: \"0 */6 * * *\"" in refresh
    verify_main_only_job(refresh, "refresh")
    for name, jobs in (("deploy-site.yml", ("publish", "deploy")), ("deploy-catalog-api.yml", ("publish",)),
                       ("publish-vps-images.yml", ("publish",)), ("check-vps-access.yml", ("check",))):
        for job in jobs:
            verify_main_only_job((WORKFLOWS / name).read_text(encoding="utf-8"), job)
    assert "workflow_dispatch:" in refresh
    assert "scripts/update-compatibility-snapshot.py" in refresh
    assert "Detect factual changes" not in refresh and "steps.diff.outputs.changed" not in refresh, (
        "the integrator owns the factual-file list and the no-change exit"
    )
    assert not re.search(r"git\s+push[^\n]*:(main|beta)", refresh)
    assert "          ref: main\n" in refresh and "ref: beta" not in refresh
    assert "actions: write" in refresh
    assert "pull-requests: write" in refresh
    assert "scripts/ci_http.py compatibility-snapshot --fail" in refresh
    assert '--input "$RUNNER_TEMP/compatibility-live.json"' in refresh
    assert "Tests/compatibility-snapshot-growth-tests.cjs" in refresh
    assert "scripts/integrate-compatibility-refresh.py" in refresh
    verify_refresh_flow()
    verify_released_fixture_adapter()
    deploy_site = (WORKFLOWS / "deploy-site.yml").read_text(encoding="utf-8")
    assert "compatibility-page" in deploy_site
    assert "live-compatibility.html" in deploy_site
    assert "live Compatibility snapshot does not match deployed main output" in deploy_site
    codeql = (WORKFLOWS / "codeql.yml").read_text(encoding="utf-8")
    codeql_refs = re.findall(r"uses:\s*github/codeql-action/[^@\s]+@([0-9a-f]{40})", codeql)
    assert len(codeql_refs) >= 2 and len(set(codeql_refs)) == 1, "CodeQL steps must use the same pinned version"
    assert "name: CodeQL (python)" in codeql
    assert "languages: python" in codeql
    assert "build-mode: none" in codeql
    assert "language: swift" not in codeql
    print(f"PASS: {len(workflow_files)} workflows use pinned actions and required quality gates")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
