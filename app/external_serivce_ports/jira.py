from typing import List, Protocol

class JiraService(Protocol):
    def get_epic_issues(self, epic_id: str) -> List[str]:
        ...

    def check_jira_issue_fix_version(self, issue_id: str, version_name: str) -> bool:
        ...

    def check_jira_project_fix_version(self, project_id: int, version_name: str) -> bool:
        ...

    def create_jira_fix_version(self, project_id: int, version_name: str) -> bool:
        ...

    def update_issue_fix_version(self, issue_id: str, version_name: str,) -> None:
        """Add a missing fix version without replacing versions already on the issue."""
        ...