"""Jira API client wrapper for Jira MCP Server."""

import json
from typing import Any, Optional
import requests
from atlassian import Jira


class JiraError(Exception):
    """Custom exception for Jira API errors with user-friendly message."""
    def __init__(self, message: str, status_code: int = None):
        self.message = message
        self.status_code = status_code
        super().__init__(self.message)


class JiraClient:
    """Wrapper around atlassian-python-api Jira client.

    Translates raw API responses into formatted text strings
    and converts HTTP errors into user-friendly JiraError messages.
    """

    def __init__(self, url: str, email: str, api_token: str):
        self._url = url.rstrip("/")
        self._jira = Jira(
            url=self._url,
            username=email,
            password=api_token,
            cloud=True,
        )

    # ── Internal helpers ──────────────────────────────────────────

    def _safe_call(self, method, *args, **kwargs) -> Any:
        """Execute a Jira API call with centralised error handling."""
        try:
            return method(*args, **kwargs)
        except requests.HTTPError as e:
            status = e.response.status_code
            body = e.response.text[:300]
            messages = {
                401: "Authentication failed. Check JIRA_EMAIL and JIRA_API_TOKEN in your .env file.",
                403: "Permission denied. Your account does not have access to this resource.",
                404: "Resource not found. Verify the issue key, project key, or board ID.",
                409: "Conflict. The issue may have been updated by someone else. Reload and retry.",
                429: "Rate limit exceeded. Jira API allows ~100 requests per minute. Please wait.",
            }
            msg = messages.get(
                status,
                f"Jira API error (HTTP {status}): {body}",
            )
            raise JiraError(msg, status_code=status) from e
        except requests.ConnectionError as e:
            raise JiraError(
                f"Could not connect to Jira at {self._url}. "
                "Check the URL and your internet connection."
            ) from e
        except Exception as e:
            raise JiraError(f"Unexpected error: {str(e)}") from e

    def _format_issue(self, issue: dict) -> str:
        """Format a single Jira issue as a readable text block."""
        fields = issue.get("fields", {})
        key = issue.get("key", "?")

        # Priority
        priority = fields.get("priority") or {}
        priority_str = priority.get("name", "None")

        # Assignee
        assignee = fields.get("assignee") or {}
        assignee_str = assignee.get("displayName", "Unassigned")

        # Labels
        labels = fields.get("labels") or []
        labels_str = ", ".join(labels) if labels else "None"

        # Description — handle both string and ADF (Atlassian Document Format)
        desc_raw = fields.get("description")
        description = self._extract_text(desc_raw) if desc_raw else ""

        return (
            f"KEY: {key}\n"
            f"SUMMARY: {fields.get('summary', '')}\n"
            f"STATUS: {(fields.get('status') or {}).get('name', '?')}\n"
            f"ISSUE TYPE: {(fields.get('issuetype') or {}).get('name', '?')}\n"
            f"PRIORITY: {priority_str}\n"
            f"ASSIGNEE: {assignee_str}\n"
            f"REPORTER: {(fields.get('reporter') or {}).get('displayName', '?')}\n"
            f"LABELS: {labels_str}\n"
            f"CREATED: {fields.get('created', '?')}\n"
            f"UPDATED: {fields.get('updated', '?')}\n"
            f"DESCRIPTION:\n{description}"
        ).strip()

    def _format_issues(self, issues: list, total: int = None) -> str:
        """Format multiple issues as compact lines."""
        if not issues:
            return "No issues found."

        lines = [f"Found {len(issues)} issue(s)" + (f" (of {total})" if total else "") + ":"]
        for issue in issues:
            fields = issue.get("fields", {})
            key = issue.get("key", "?")
            summary = fields.get("summary", "")
            status = (fields.get("status") or {}).get("name", "?")
            priority = (fields.get("priority") or {}).get("name", "?")
            assignee = (fields.get("assignee") or {}).get("displayName", "Unassigned")
            lines.append(f"  {key:15s} | {status:15s} | {priority:8s} | {assignee:20s} | {summary}")
        return "\n".join(lines)

    def _adf_text(self, text: str, marks: list = None) -> dict:
        """Build ADF text node."""
        node = {"type": "text", "text": text}
        if marks:
            node["marks"] = marks
        return node

    def _adf_paragraph(self, *text_nodes: dict) -> dict:
        """Build ADF paragraph node."""
        return {"type": "paragraph", "content": list(text_nodes) if text_nodes else [{"type": "text", "text": ""}]}

    def _adf_heading(self, level: int, text: str) -> dict:
        """Build ADF heading node."""
        return {
            "type": "heading",
            "attrs": {"level": level},
            "content": [{"type": "text", "text": text}],
        }

    def _adf_bullet_list(self, *items: str) -> dict:
        """Build ADF bullet list from string items."""
        list_items = []
        for item in items:
            list_items.append({
                "type": "listItem",
                "content": [{"type": "paragraph", "content": [{"type": "text", "text": item}]}],
            })
        return {"type": "bulletList", "content": list_items}

    def _adf_ordered_list(self, *items: str) -> dict:
        """Build ADF ordered list from string items."""
        list_items = []
        for i, item in enumerate(items):
            list_items.append({
                "type": "listItem",
                "content": [{"type": "paragraph", "content": [{"type": "text", "text": item}]}],
            })
        return {"type": "orderedList", "content": list_items}

    def _adf_code_block(self, text: str) -> dict:
        """Build ADF code block."""
        return {"type": "codeBlock", "attrs": {"language": "text"}, "content": [{"type": "text", "text": text}]}

    def _adf_rule(self) -> dict:
        """Build ADF rule/separator."""
        return {"type": "rule"}

    def _make_adf(self, *nodes: dict) -> str:
        """Wrap ADF nodes into full document and return JSON string.

        Returns the dict directly — atlassian-python-api serializes it correctly.
        """
        return {
            "version": 1,
            "type": "doc",
            "content": list(nodes),
        }

    def _to_adf(self, desc: str | dict) -> dict:
        """Convert string or dict to ADF. If already ADF dict, return as-is."""
        if isinstance(desc, dict):
            return desc  # Already ADF, pass through

        lines = desc.split("\n")
        nodes = []
        i = 0
        while i < len(lines):
            line = lines[i].strip()

            if not line:
                i += 1
                continue

            # Heading level 2
            if line.startswith("## "):
                nodes.append(self._adf_heading(2, line[3:].strip()))
                i += 1
                continue

            # Heading level 3
            if line.startswith("### "):
                nodes.append(self._adf_heading(3, line[4:].strip()))
                i += 1
                continue

            # Bullet list (group consecutive items)
            if line.startswith("- "):
                items = []
                while i < len(lines) and lines[i].strip().startswith("- "):
                    items.append(lines[i].strip()[2:])
                    i += 1
                nodes.append(self._adf_bullet_list(*items))
                continue

            # Regular paragraph
            para_lines = []
            while i < len(lines) and lines[i].strip() and not lines[i].strip().startswith(("## ", "### ", "- ")):
                para_lines.append(lines[i].strip())
                i += 1
            if para_lines:
                nodes.append(self._adf_paragraph(self._adf_text(" ".join(para_lines))))

        if not nodes:
            nodes.append(self._adf_paragraph(self._adf_text(desc)))

        return self._make_adf(*nodes)

    def _build_task_description(self, summary: str, module: str = None,
                                 sprint: str = None, details: list = None,
                                 dod: list = None, tech: list = None) -> dict:
        """Build a professional ADF description for a task issue."""
        nodes = []

        # Sprint & module badge section
        tags = []
        if sprint:
            tags.append(sprint)
        if module:
            tags.append(module)
        if tags:
            nodes.append(self._adf_paragraph(
                self._adf_text(" | ".join(tags), [{"type": "strong"}])
            ))
            nodes.append(self._adf_rule())

        # Mô tả
        nodes.append(self._adf_heading(2, "Mô tả"))
        if details:
            for d in details:
                nodes.append(self._adf_paragraph(self._adf_text(d)))
        else:
            nodes.append(self._adf_paragraph(self._adf_text(summary)))

        # Kỹ thuật
        if tech:
            nodes.append(self._adf_heading(3, "Chi tiết kỹ thuật"))
            nodes.append(self._adf_bullet_list(*tech))
            nodes.append(self._adf_rule())

        # Definition of Done
        if dod:
            nodes.append(self._adf_heading(2, "Definition of Done"))
            nodes.append(self._adf_bullet_list(*dod))

        return self._make_adf(*nodes)

    def _extract_text(self, desc: Any) -> str:
        """Extract plain text from ADF or plain string description."""
        if isinstance(desc, str):
            return desc
        if isinstance(desc, dict):
            # Atlassian Document Format
            texts = []

            def _walk(node):
                if isinstance(node, dict):
                    if node.get("type") == "text" and node.get("text"):
                        texts.append(node["text"])
                    for v in node.values():
                        _walk(v)
                elif isinstance(node, list):
                    for item in node:
                        _walk(item)

            _walk(desc)
            return "\n".join(texts)
        return str(desc)

    def _resolve_account_id(self, user: str) -> str:
        """Resolve email or display name to account ID."""
        # If it looks like an account ID already (variable length hash), return as-is
        if user and len(user) >= 20 and ":" not in user and "@" not in user:
            return user
        users = self._safe_call(self._jira.user_find_by_user_string, query=user)
        if users and len(users) > 0 and not isinstance(users, str):
            return users[0].get("accountId", user)
        return user

    # ── Issue Management ──────────────────────────────────────────

    def create_issue(
        self,
        project_key: str,
        summary: str,
        issue_type: str,
        description: str = None,
        priority: str = None,
        labels: list = None,
        assignee: str = None,
    ) -> str:
        fields = {
            "project": {"key": project_key},
            "summary": summary,
            "issuetype": {"name": issue_type},
        }
        if description:
            # Convert plain string to ADF for rich rendering in Jira Cloud
            fields["description"] = self._to_adf(description)
        if priority:
            fields["priority"] = {"name": priority}
        if labels:
            fields["labels"] = labels
        if assignee:
            account_id = self._resolve_account_id(assignee)
            fields["assignee"] = {"accountId": account_id}

        # Direct POST with json= for proper ADF serialization (issue_create uses data= which breaks nested dicts)
        result = self._safe_call(self._jira.post, "rest/api/3/issue", json={"fields": fields})
        key = result.get("key", "?")
        return f"Created {key} ({issue_type}): {summary}"

    def get_issue(self, issue_key: str) -> str:
        result = self._safe_call(self._jira.issue, issue_key)
        return self._format_issue(result)

    def update_issue(self, issue_key: str, **fields) -> str:
        update_fields = {}
        field_map = {
            "summary": "summary",
            "priority": ("priority", "name"),
        }
        for key, value in fields.items():
            if value is None:
                continue
            if key in field_map:
                mapping = field_map[key]
                if isinstance(mapping, tuple):
                    update_fields[mapping[0]] = {mapping[1]: value}
                else:
                    update_fields[mapping] = value
            elif key == "description":
                # Convert to ADF for rich rendering in Jira Cloud
                update_fields["description"] = self._to_adf(value)
            elif key == "labels":
                update_fields["labels"] = value
            elif key == "assignee":
                account_id = self._resolve_account_id(value)
                update_fields["assignee"] = {"accountId": account_id}

        if update_fields:
            # Use v3 API for ADF compatibility (update_issue_field uses v2 which rejects ADF)
            self._safe_call(
                self._jira.put,
                f"rest/api/3/issue/{issue_key}",
                data={"fields": update_fields},
                params={"notifyUsers": "true"},
            )
        changed = ", ".join(update_fields.keys()) if update_fields else "nothing"
        return f"Updated {issue_key}: {changed}"

    def delete_issue(self, issue_key: str) -> str:
        # Hard delete via REST API (archive endpoint is not available on all plans)
        self._safe_call(self._jira.delete_issue, issue_key)
        return f"Deleted {issue_key}"

    def search_issues(self, jql: str, max_results: int = 50) -> str:
        max_results = min(max(max_results, 1), 200)
        # Jira Cloud requires POST to /rest/api/3/search/jql (GET /search deprecated)
        payload = {
            "jql": jql,
            "maxResults": max_results,
            "fields": ["summary", "status", "priority", "assignee", "issuetype", "created", "updated", "description", "labels", "reporter"],
        }
        response = self._safe_call(
            self._jira.post,
            "rest/api/3/search/jql",
            json=payload,
        )
        issues = response.get("issues", [])
        total = response.get("total", len(issues))
        return self._format_issues(issues, total=total)

    # ── Comments ──────────────────────────────────────────────────

    def add_comment(self, issue_key: str, comment: str) -> str:
        self._safe_call(self._jira.issue_add_comment, issue_key, comment)
        return f"Comment added to {issue_key}"

    def get_comments(self, issue_key: str) -> str:
        comments = self._safe_call(self._jira.issue_get_comments, issue_key)
        if not comments:
            return f"No comments on {issue_key}"

        # comments may be list or dict with 'comments' key
        if isinstance(comments, dict):
            comments = comments.get("comments", [])

        lines = [f"Comments on {issue_key} ({len(comments)} total):"]
        for i, c in enumerate(comments, 1):
            author = (c.get("author") or {}).get("displayName", "?")
            body = c.get("body", "")
            if isinstance(body, dict):
                body = self._extract_text(body)
            created = c.get("created", "?")
            lines.append(f"\n#{i} by {author} on {created}:")
            lines.append(body)
        return "\n".join(lines)

    # ── Workflow Transitions ──────────────────────────────────────

    def get_transitions(self, issue_key: str) -> str:
        transitions = self._safe_call(self._jira.get_issue_transitions, issue_key)
        if not transitions:
            return f"No transitions available for {issue_key}"

        lines = [f"Available transitions for {issue_key}:"]
        for t in transitions:
            tid = str(t.get("id", "?"))
            tname = t.get("name", "?")
            t_to = t.get("to", {})
            tstatus = t_to.get("name", str(t_to)) if isinstance(t_to, dict) else str(t_to)
            lines.append(f"  [{tid:4s}] {tname:25s} → {tstatus}")
        return "\n".join(lines)

    def transition_issue(self, issue_key: str, transition_name_or_id: str) -> str:
        # Try ID first (numeric)
        if transition_name_or_id.isdigit():
            self._safe_call(
                self._jira.set_issue_status_by_transition_id,
                issue_key,
                int(transition_name_or_id),
            )
        else:
            self._safe_call(self._jira.set_issue_status, issue_key, transition_name_or_id)
        return f"Transitioned {issue_key} via '{transition_name_or_id}'"

    # ── Project Management ────────────────────────────────────────

    def list_projects(self) -> str:
        projects = self._safe_call(self._jira.projects)
        if not projects:
            return "No projects found."

        lines = [f"Projects ({len(projects)} total):"]
        for p in projects:
            key = p.get("key", "?")
            name = p.get("name", "?")
            lead = (p.get("lead") or {}).get("displayName", "?")
            ptype = p.get("projectTypeKey", "?")
            lines.append(f"  {key:12s} | {name:35s} | {lead:20s} | {ptype}")
        return "\n".join(lines)

    def get_project(self, project_key: str) -> str:
        p = self._safe_call(self._jira.project, project_key)
        return (
            f"KEY: {p.get('key', '?')}\n"
            f"NAME: {p.get('name', '?')}\n"
            f"LEAD: {(p.get('lead') or {}).get('displayName', '?')}\n"
            f"TYPE: {p.get('projectTypeKey', '?')}\n"
            f"URL: {p.get('self', '?')}"
        )

    # ── Board & Sprint Management ─────────────────────────────────

    def list_boards(self, project_key: str = None) -> str:
        try:
            kwargs = {}
            if project_key:
                kwargs["project_key_or_id"] = project_key
            boards = self._jira.get_all_agile_boards(**kwargs)
        except Exception as e:
            raise JiraError(
                "Jira Agile API is not available. Boards and sprints require "
                "a Jira Software license. Your Jira Cloud Free plan may not "
                "include this feature."
            ) from e

        if not boards:
            return "No boards found."

        # boards may be dict with 'values' key
        if isinstance(boards, dict):
            boards = boards.get("values", boards)

        lines = [f"Boards ({len(boards)} total):"]
        for b in boards:
            bid = str(b.get("id", "?"))
            bname = b.get("name", "?")
            btype = b.get("type", "?")
            lines.append(f"  [{bid:6s}] {bname:30s} ({btype})")
        return "\n".join(lines)

    def list_sprints(self, board_id: int, state: str = None) -> str:
        try:
            kwargs = {}
            if state:
                kwargs["state"] = state
            sprints = self._jira.get_all_sprints_from_board(board_id, **kwargs)
        except Exception as e:
            raise JiraError(
                "Jira Agile API is not available. Sprints require "
                "a Jira Software license."
            ) from e

        if isinstance(sprints, dict):
            sprints = sprints.get("values", sprints)

        if not sprints:
            return f"No sprints found for board {board_id}."

        lines = [f"Sprints for board {board_id} ({len(sprints)} total):"]
        for s in sprints:
            sid = str(s.get("id", "?"))
            sname = s.get("name", "?")
            sstate = s.get("state", "?")
            lines.append(f"  [{sid:6s}] {sname:30s} ({sstate})")
        return "\n".join(lines)

    def get_active_sprint(self, board_id: int) -> str:
        result = self.list_sprints(board_id, state="active")
        if "No sprints" in result:
            return f"No active sprint found for board {board_id}."
        # Parse out just the first active sprint from the result
        lines = result.split("\n")
        if len(lines) > 1:
            header = lines[0]
            sprint_line = lines[1]
            return f"{header}\n{sprint_line}"
        return result

    def get_sprint_issues(self, sprint_id: int) -> str:
        # Use JQL — works on all plan tiers without needing Agile API
        return self.search_issues(f"sprint = {sprint_id}", max_results=200)

    def create_sprint(self, name: str, board_id: int, start_date: str = None, end_date: str = None, goal: str = None) -> str:
        """Create a new sprint on a board."""
        try:
            sprint = self._safe_call(
                self._jira.create_sprint,
                name=name,
                board_id=board_id,
                start_date=start_date,
                end_date=end_date,
                goal=goal,
            )
            sid = sprint.get("id", "?")
            sname = sprint.get("name", name)
            return f"Created sprint [{sid}] {sname}"
        except JiraError as e:
            raise JiraError(
                "Jira Agile API is not available. Creating sprints requires "
                "a Jira Software license."
            ) from e

    # ── User Management ───────────────────────────────────────────

    def search_users(self, query: str, max_results: int = 10) -> str:
        max_results = min(max(max_results, 1), 50)
        users = self._safe_call(self._jira.user_find_by_user_string, query=query, limit=max_results)
        if isinstance(users, str):
            return f"User search returned: {users}"
        if not users:
            return f"No users found matching '{query}'."

        lines = [f"Users matching '{query}' ({len(users)} total):"]
        for u in users:
            if isinstance(u, str):
                lines.append(f"  {u}")
                continue
            name = u.get("displayName", "?")
            email = u.get("emailAddress", "No email")
            account = u.get("accountId", "?")
            active = u.get("active", True)
            status = "Active" if active else "Inactive"
            lines.append(f"  {account:30s} | {name:25s} | {email:30s} | {status}")
        return "\n".join(lines)


# ── Smoke test ─────────────────────────────────────────────────────
if __name__ == "__main__":
    import os
    from dotenv import load_dotenv

    load_dotenv()
    url = os.getenv("JIRA_URL")
    email = os.getenv("JIRA_EMAIL")
    token = os.getenv("JIRA_API_TOKEN")

    if not all([url, email, token]):
        print("ERROR: Missing Jira credentials in .env file.")
        exit(1)

    client = JiraClient(url, email, token)
    print("[OK] Connected to Jira")
    print(client.list_projects())
