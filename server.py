"""Jira MCP Server — expose Jira operations as MCP tools.

Run with: python server.py
Configure via .env file (see .env.example).
"""

import os
import sys
from dotenv import load_dotenv
from mcp.server.fastmcp import FastMCP

from jira_client import JiraClient, JiraError

# ── Load config ────────────────────────────────────────────────────
load_dotenv()

JIRA_URL = os.getenv("JIRA_URL")
JIRA_EMAIL = os.getenv("JIRA_EMAIL")
JIRA_API_TOKEN = os.getenv("JIRA_API_TOKEN")

if not all([JIRA_URL, JIRA_EMAIL, JIRA_API_TOKEN]):
    print(
        "ERROR: Missing Jira credentials. Copy .env.example to .env "
        "and fill in JIRA_URL, JIRA_EMAIL, and JIRA_API_TOKEN.",
        file=sys.stderr,
    )
    sys.exit(1)

jira_client = JiraClient(JIRA_URL, JIRA_EMAIL, JIRA_API_TOKEN)
mcp = FastMCP("Jira MCP Server")

# ── Helper ─────────────────────────────────────────────────────────


def _handle(result_or_error: str | JiraError) -> str:
    """Unwrap result or convert JiraError to user-friendly string."""
    if isinstance(result_or_error, JiraError):
        return f"Error: {result_or_error.message}"
    return result_or_error


# ═══════════════════════════════════════════════════════════════════
# TOOLS
# ═══════════════════════════════════════════════════════════════════

# ── Issue Management ──────────────────────────────────────────────


@mcp.tool()
def create_issue(
    project_key: str,
    summary: str,
    issue_type: str,
    description: str = None,
    priority: str = None,
    labels: list = None,
    assignee: str = None,
) -> str:
    """Create a new issue in a Jira project.

    Args:
        project_key: Project key (e.g., 'PROJ')
        summary: Issue summary/title
        issue_type: Issue type (e.g., 'Bug', 'Task', 'Story', 'Epic')
        description: Issue description (optional, supports Markdown)
        priority: Priority level (e.g., 'Highest', 'High', 'Medium', 'Low', 'Lowest') (optional)
        labels: List of label strings (optional)
        assignee: Email, display name, or account ID to assign (optional)
    """
    try:
        return jira_client.create_issue(
            project_key, summary, issue_type,
            description=description, priority=priority,
            labels=labels, assignee=assignee,
        )
    except JiraError as e:
        return f"Error: {e.message}"


@mcp.tool()
def get_issue(issue_key: str) -> str:
    """Get detailed information about a Jira issue.

    Args:
        issue_key: Issue key (e.g., 'PROJ-123')
    """
    try:
        return jira_client.get_issue(issue_key)
    except JiraError as e:
        return f"Error: {e.message}"


@mcp.tool()
def update_issue(
    issue_key: str,
    summary: str = None,
    description: str = None,
    priority: str = None,
    labels: list = None,
    assignee: str = None,
) -> str:
    """Update one or more fields of a Jira issue.

    Only provided fields will be changed. Omit a field to leave it as-is.

    Args:
        issue_key: Issue key (e.g., 'PROJ-123')
        summary: New summary/title (optional)
        description: New description (optional)
        priority: New priority level (e.g., 'High', 'Medium') (optional)
        labels: New list of labels (replaces existing) (optional)
        assignee: Email, display name, or account ID to reassign to (optional)
    """
    try:
        return jira_client.update_issue(
            issue_key,
            summary=summary, description=description,
            priority=priority, labels=labels, assignee=assignee,
        )
    except JiraError as e:
        return f"Error: {e.message}"


@mcp.tool()
def delete_issue(issue_key: str) -> str:
    """Permanently delete a Jira issue.

    Warning: This action is irreversible.

    Args:
        issue_key: Issue key (e.g., 'PROJ-123')
    """
    try:
        return jira_client.delete_issue(issue_key)
    except JiraError as e:
        return f"Error: {e.message}"


@mcp.tool()
def search_issues(jql: str, max_results: int = 50) -> str:
    """Search issues using Jira Query Language (JQL).

    Common JQL examples:
        project = PROJ AND status = 'In Progress'
        assignee = currentUser() AND updated >= -7d
        text ~ 'error message'
        project = PROJ ORDER BY priority DESC, created ASC

    Args:
        jql: JQL query string
        max_results: Maximum results to return (1-200, default 50)
    """
    try:
        return jira_client.search_issues(jql, max_results)
    except JiraError as e:
        return f"Error: {e.message}"


# ── Comments ──────────────────────────────────────────────────────


@mcp.tool()
def add_comment(issue_key: str, comment: str) -> str:
    """Add a comment to a Jira issue.

    Args:
        issue_key: Issue key (e.g., 'PROJ-123')
        comment: Comment text (supports Markdown)
    """
    try:
        return jira_client.add_comment(issue_key, comment)
    except JiraError as e:
        return f"Error: {e.message}"


@mcp.tool()
def get_comments(issue_key: str) -> str:
    """Retrieve all comments on a Jira issue.

    Args:
        issue_key: Issue key (e.g., 'PROJ-123')
    """
    try:
        return jira_client.get_comments(issue_key)
    except JiraError as e:
        return f"Error: {e.message}"


# ── Workflow Transitions ──────────────────────────────────────────


@mcp.tool()
def get_transitions(issue_key: str) -> str:
    """List available workflow transitions for a Jira issue.

    Use this before transition_issue() to see what options are available.

    Args:
        issue_key: Issue key (e.g., 'PROJ-123')
    """
    try:
        return jira_client.get_transitions(issue_key)
    except JiraError as e:
        return f"Error: {e.message}"


@mcp.tool()
def transition_issue(issue_key: str, transition_name_or_id: str) -> str:
    """Move a Jira issue through a workflow transition.

    Use get_transitions() first to see available options.
    Accepts either the transition name (e.g., 'In Progress', 'Done')
    or numeric ID (e.g., '11').

    Args:
        issue_key: Issue key (e.g., 'PROJ-123')
        transition_name_or_id: Transition name or numeric ID
    """
    try:
        return jira_client.transition_issue(issue_key, transition_name_or_id)
    except JiraError as e:
        return f"Error: {e.message}"


# ── Project Management ────────────────────────────────────────────


@mcp.tool()
def list_projects() -> str:
    """List all Jira projects accessible to the authenticated user."""
    try:
        return jira_client.list_projects()
    except JiraError as e:
        return f"Error: {e.message}"


@mcp.tool()
def get_project(project_key: str) -> str:
    """Get detailed information about a specific Jira project.

    Args:
        project_key: Project key (e.g., 'PROJ')
    """
    try:
        return jira_client.get_project(project_key)
    except JiraError as e:
        return f"Error: {e.message}"


# ── Board & Sprint Management ─────────────────────────────────────


@mcp.tool()
def list_boards(project_key: str = None) -> str:
    """List Scrum/Kanban boards visible to the user.

    Note: Requires Jira Software license. Free plan may not support this.

    Args:
        project_key: Filter by project key (optional)
    """
    try:
        return jira_client.list_boards(project_key)
    except JiraError as e:
        return f"Error: {e.message}"


@mcp.tool()
def list_sprints(board_id: int, state: str = None) -> str:
    """List sprints for a given board.

    Note: Requires Jira Software license. Free plan may not support this.

    Args:
        board_id: Board ID (numeric, from list_boards)
        state: Filter by state — 'active', 'future', or 'closed' (optional)
    """
    try:
        return jira_client.list_sprints(board_id, state)
    except JiraError as e:
        return f"Error: {e.message}"


@mcp.tool()
def get_active_sprint(board_id: int) -> str:
    """Get the currently active sprint for a board.

    Note: Requires Jira Software license. Free plan may not support this.

    Args:
        board_id: Board ID (numeric, from list_boards)
    """
    try:
        return jira_client.get_active_sprint(board_id)
    except JiraError as e:
        return f"Error: {e.message}"


@mcp.tool()
def get_sprint_issues(sprint_id: int) -> str:
    """Get all issues in a given sprint.

    Uses JQL so it works on all plan tiers including Free.

    Args:
        sprint_id: Sprint ID (numeric, from list_sprints)
    """
    try:
        return jira_client.get_sprint_issues(sprint_id)
    except JiraError as e:
        return f"Error: {e.message}"


@mcp.tool()
def create_sprint(name: str, board_id: int, start_date: str = None, end_date: str = None, goal: str = None) -> str:
    """Create a new sprint on a board.

    Note: Requires Jira Software license. Free plan may not support this.

    Args:
        name: Sprint name (e.g., 'Sprint 2: Menu Management')
        board_id: Board ID (numeric, from list_boards)
        start_date: Start date in ISO format (e.g., '2026-07-20T08:00:00.000+07:00') (optional)
        end_date: End date in ISO format (e.g., '2026-08-02T18:00:00.000+07:00') (optional)
        goal: Sprint goal description (optional)
    """
    try:
        return jira_client.create_sprint(name, board_id, start_date, end_date, goal)
    except JiraError as e:
        return f"Error: {e.message}"


# ── User Management ───────────────────────────────────────────────


@mcp.tool()
def search_users(query: str, max_results: int = 10) -> str:
    """Search for Jira users by display name, email, or username.

    Args:
        query: Search string (partial name, email, or username)
        max_results: Maximum results to return (default 10, max 50)
    """
    try:
        return jira_client.search_users(query, max_results)
    except JiraError as e:
        return f"Error: {e.message}"


# ═══════════════════════════════════════════════════════════════════
# ENTRY POINT
# ═══════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    mcp.run(transport="stdio")
