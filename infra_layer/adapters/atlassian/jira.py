from dataclasses import dataclass, field
from typing import List
from .api_client import ApiClient
from .client import JiraClient
from .utils import JiraUtils
from app.constants import JIRA_BASE, CPES_PROJECT_KEY
from app.validation import validate_issue_key, validate_text

@dataclass
class JiraAadpter:

    jira_client: JiraClient
    jira_utils: JiraUtils
    api_client: ApiClient = field(default_factory=ApiClient)

    #GET ENDPOINTS#
    def check_jira_issue_fix_version(self, issue_id: str, version_name: str) -> bool:
        validate_issue_key(issue_id)
        validate_text(version_name, "version_name")
        url = f"{JIRA_BASE}/issue/{issue_id}"
        headers = self.jira_client.get_headers()
        response = self.api_client.request(method="GET", url=url, params={"fields": "fixVersions"}, headers=headers,)
        versions = response.json()["fields"]["fixVersions"]
        print(versions)
        if any(version["name"] == version_name for version in versions):
            return True
        return False
    
    def check_jira_project_fix_version(self, version_name: str) -> bool:
        validate_text(version_name, "version_name")
        url = f"{JIRA_BASE}/project/{CPES_PROJECT_KEY}/versions"
        headers = self.jira_client.get_headers()
        response = self.api_client.request(method="GET", url=url, headers=headers,)
        versions = [version.get("name") for version in response.json()]
        if any(version == version_name for version in versions):
            return True
        return False

    #POST ENDPOINTS#
    def get_epic_issues(self, epic_id: str) -> List[str]:
        validate_issue_key(epic_id, "epic_id")
        url = f"{JIRA_BASE}/search/jql"
        payload = self.jira_utils.get_epic_payload(epic_id)
        headers = self.jira_client.get_headers()
        issue_ids = []
        while True:
            response = self.api_client.request(method="POST", url=url, headers=headers, payload=payload)
            result = response.json()
            issue_ids.extend(issue["key"] for issue in result["issues"])
            next_page = result.get("nextPageToken")
            if not next_page:
                return issue_ids
            payload = {**payload, "nextPageToken": next_page}

    def create_jira_fix_version(self, version_name: str) -> bool:
        validate_text(version_name, "version_name")
        url = f"{JIRA_BASE}/version"
        headers = self.jira_client.get_headers()
        payload = self.jira_utils.get_fix_version_create_payload(version_name=version_name)
        response = self.api_client.request(method="POST", url=url, headers=headers, payload=payload,)
        if not response.status_code == 201:
            return False
        return True


    #PUT ENDPOINTS#
    def update_issue_fix_version(self, issue_id: str, version_name: str) -> None:
        """Add the version without replacing others; the orchestrator checks if it is missing."""
        validate_issue_key(issue_id)
        url = f"{JIRA_BASE}/issue/{issue_id}"
        headers = self.jira_client.get_headers()
        payload = self.jira_utils.get_issue_update_payload(version_name)
        self.api_client.request(method="PUT", url=url, headers=headers, payload=payload)