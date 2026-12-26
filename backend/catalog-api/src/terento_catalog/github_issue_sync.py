"""Bounded, read-only GitHub polling; only the local review lifecycle changes."""
from __future__ import annotations

import json
import logging
from threading import Event
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

LOGGER = logging.getLogger(__name__)
INTERVAL_SECONDS = 900
MAX_ISSUES = 10  # At most 40 unauthenticated requests/hour from one worker.
REPOSITORY = "https://api.github.com/repos/VooZ2/terento/issues/"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_issue(number: int) -> dict:
    request = Request(REPOSITORY + str(number), headers={
        "Accept": "application/vnd.github+json", "User-Agent": "Terento-admin-issue-sync",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    with build_opener(NoRedirect()).open(request, timeout=10) as response:
        body = response.read(262145)
    if len(body) > 262144:
        raise ValueError("GitHub response exceeds limit")
    document = json.loads(body)
    if (not isinstance(document, dict) or document.get("number") != number
            or document.get("state") not in {"open", "closed"}
            or "pull_request" in document
            or document.get("html_url") != f"https://github.com/VooZ2/terento/issues/{number}"):
        raise ValueError("Unexpected GitHub issue response")
    # Do not retain issue bodies, names, or any other GitHub metadata.
    return {"state": document["state"], "state_reason": document.get("state_reason")}


def apply_closed_issue(connection, number: int, reason: str | None) -> int:
    """Lock and recheck exact links; audit only rows whose lifecycle changes.

    Concurrent relinking serializes on the evidence rows. A mixed/conflicting
    operation is left for manual review, never resolved by a partial match.
    """
    reference = f"#{number}"
    rows = connection.execute("""
        SELECT event_id, diagnostic_status, diagnostic_workflow_status, linked_github_issue,
               COALESCE(operation_id::text, 'legacy:' || event_id::text) AS operation_key
        FROM compatibility_evidence_event
        WHERE COALESCE(operation_id::text, 'legacy:' || event_id::text) IN (
            SELECT COALESCE(operation_id::text, 'legacy:' || event_id::text)
            FROM compatibility_evidence_event WHERE linked_github_issue = %s
        ) ORDER BY event_id FOR UPDATE
    """, (reference,)).fetchall()
    groups = {}
    for row in rows:
        groups.setdefault(row["operation_key"], []).append(row)
    code = "FIXED" if reason == "completed" else "OTHER"
    note = f"GitHub issue #{number} closed ({reason if reason in {'completed', 'not_planned'} else 'unspecified'}); synchronized automatically."
    changed = 0
    for group in groups.values():
        if any(row["linked_github_issue"] != reference for row in group):
            continue
        for row in group:
            if row["diagnostic_status"] != "ACTIVE":
                continue
            connection.execute("""
                UPDATE compatibility_evidence_event
                SET diagnostic_status = 'RESOLVED', resolution_code = %s,
                    resolution_reason = %s, resolution_note = %s,
                    diagnostic_workflow_status = 'OPEN',
                    planned_version = NULL, planned_note = NULL,
                    resolved_at = now(), resolved_by = NULL
                WHERE event_id = %s
            """, (code, code, note, row["event_id"]))
            connection.execute("""
                INSERT INTO compatibility_diagnostic_lifecycle_audit
                    (event_id, previous_status, new_status, resolution_reason,
                     resolution_note, changed_by, previous_workflow_status,
                     new_workflow_status, linked_github_issue)
                VALUES (%s, 'ACTIVE', 'RESOLVED', %s, %s, NULL, %s, 'OPEN', %s)
            """, (row["event_id"], code, note,
                   row.get("diagnostic_workflow_status") or "IN_PROGRESS", reference))
            changed += 1
    return changed


def apply_closed_update_issue(connection, number: int, reason: str | None) -> int:
    """Resolve exact linked update UUIDs without touching update outcomes."""
    reference = f"#{number}"
    rows = connection.execute("""SELECT event_id,diagnostic_status,diagnostic_workflow_status,
        linked_github_issue,resolution_code,resolution_note,planned_version,planned_note
        FROM map_update_diagnostic WHERE linked_github_issue=%s
          AND diagnostic_status='ACTIVE' AND is_local_test IS FALSE
        ORDER BY event_id FOR UPDATE""", (reference,)).fetchall()
    code = 'FIXED' if reason == 'completed' else 'OTHER'
    note = f"GitHub issue #{number} closed ({reason if reason in {'completed','not_planned'} else 'unspecified'}); synchronized automatically."
    changed = 0
    for row in rows:
        if row.get('linked_github_issue') != reference or row.get('diagnostic_status') != 'ACTIVE':
            continue
        previous = {key:row.get(key) for key in ('diagnostic_status','diagnostic_workflow_status','linked_github_issue',
                                                 'resolution_code','resolution_note','planned_version','planned_note')}
        next_state = {**previous,'diagnostic_status':'RESOLVED','diagnostic_workflow_status':'OPEN',
                      'resolution_code':code,'resolution_note':note,'planned_version':None,'planned_note':None}
        connection.execute("""UPDATE map_update_diagnostic SET diagnostic_status='RESOLVED',
            diagnostic_workflow_status='OPEN',resolution_code=%s,resolution_note=%s,
            planned_version=NULL,planned_note=NULL,resolved_at=now(),resolved_by=NULL
            WHERE event_id=%s""", (code,note,row['event_id']))
        connection.execute("""INSERT INTO map_update_diagnostic_audit(event_id,action,previous_state,next_state,changed_by)
            VALUES(%s,'github.closed',%s::jsonb,%s::jsonb,NULL)""", (row['event_id'],json.dumps(previous),json.dumps(next_state)))
        changed += 1
    return changed


def sync_once(database, *, fetch=fetch_issue) -> int:
    changed = 0
    with database.connection() as connection:
        # Transaction lock also prevents concurrent API processes polling twice.
        if not connection.execute("SELECT pg_try_advisory_xact_lock(734820194) AS acquired").fetchone()["acquired"]:
            return 0
        targets = connection.execute("""
            WITH linked AS (
                SELECT linked_github_issue,diagnostic_status FROM compatibility_evidence_event WHERE is_local_test IS NOT TRUE
                UNION ALL
                SELECT linked_github_issue,diagnostic_status FROM map_update_diagnostic WHERE is_local_test IS FALSE
            )
            SELECT DISTINCT substring(e.linked_github_issue from 2)::bigint AS issue_number,
                            s.checked_at
            FROM linked e
            LEFT JOIN admin_github_issue_sync s
                ON e.linked_github_issue = '#' || s.issue_number::text
            WHERE e.diagnostic_status = 'ACTIVE'
              AND e.linked_github_issue ~ '^#[1-9][0-9]{0,9}$'
              AND (s.checked_at IS NULL OR s.checked_at < now() - interval '15 minutes')
            ORDER BY s.checked_at ASC NULLS FIRST, issue_number
            LIMIT %s
        """, (MAX_ISSUES,)).fetchall()
        # Fetch every issue before locking any evidence row, so slow GitHub
        # calls never block admin actions; apply_* re-locks and rechecks.
        checks = []
        for target in targets:
            number = int(target["issue_number"])
            state, reason, error, stop = None, None, None, False
            try:
                issue = fetch(number)
                state, reason = issue["state"], issue.get("state_reason")
            except HTTPError as exc:
                error = f"GitHub HTTP {exc.code}"
                stop = exc.code in {403, 429}
            except (ValueError, OSError, KeyError):
                error = "GitHub state could not be verified"
            checks.append((number, state, reason, error))
            if stop:
                break
        for number, state, reason, error in checks:
            if state == "closed":
                changed += apply_closed_issue(connection, number, reason)
                changed += apply_closed_update_issue(connection, number, reason)
            connection.execute("""
                INSERT INTO admin_github_issue_sync (issue_number, state, error)
                VALUES (%s, %s, %s)
                ON CONFLICT (issue_number) DO UPDATE SET
                    state = COALESCE(EXCLUDED.state, admin_github_issue_sync.state),
                    checked_at = now(), error = EXCLUDED.error
            """, (number, state, error))
    return changed


def sync_health(connection) -> dict:
    row = connection.execute("""
        WITH linked AS (
            SELECT linked_github_issue,diagnostic_status FROM compatibility_evidence_event WHERE is_local_test IS NOT TRUE
            UNION ALL
            SELECT linked_github_issue,diagnostic_status FROM map_update_diagnostic WHERE is_local_test IS FALSE
        )
        SELECT count(DISTINCT e.linked_github_issue) AS linked,
            count(DISTINCT e.linked_github_issue) FILTER (WHERE e.diagnostic_status = 'ACTIVE') AS active,
            count(DISTINCT e.linked_github_issue) FILTER (
                WHERE e.diagnostic_status = 'ACTIVE' AND
                    (s.checked_at IS NULL OR s.checked_at < now() - interval '30 minutes')
            ) AS overdue,
            count(DISTINCT e.linked_github_issue) FILTER (
                WHERE e.diagnostic_status = 'ACTIVE' AND s.error IS NOT NULL
            ) AS errors,
            max(s.checked_at) AS checked_at
        FROM linked e
        LEFT JOIN admin_github_issue_sync s ON e.linked_github_issue = '#' || s.issue_number::text
        WHERE e.linked_github_issue IS NOT NULL
    """).fetchone() or {}
    return dict(row)


def run_sync(database, stop: Event) -> None:
    while not stop.is_set():
        try:
            sync_once(database)
        except Exception:
            LOGGER.exception("GitHub issue synchronization failed; next cycle will retry")
        stop.wait(INTERVAL_SECONDS)
