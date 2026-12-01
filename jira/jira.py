from dataclasses import dataclass, field
from auth.auth_utils import AuthUtils
import requests
import json
from collections import Counter
from constants import PROJECT_KEY, THROUGHPUT_PERIOD, JIRA_SEARCH_URL, PAGE_SIZE


@dataclass
class JiraAPICaller:

    client_id : str
    client_secret : str
    auth_utils : AuthUtils = AuthUtils()
    auth_token : str = field(init=False)
    headers : dict = field(init=False)

    def __post_init__(self):
        self.auth_token = self.auth_utils.get_access_token(self.client_id, self.client_secret)
        self.headers = self.auth_utils.get_auth_headers(self.auth_token)

    def get_payload(self, jql):
        payload = {
            "jql": jql,
            "maxResults": PAGE_SIZE,
            "fields": [
                "summary",
                "issuetype",
                "status",
                "assignee",
                "created",
                "resolutiondate",
                "updated",
                "project",
                "priority"
            ]
        }
        return payload

    def get_jql(self):
        jql = (
            'project = "Content Platform Erebus" '
            'AND Sprint = 114964 '
            'AND status = Closed '
            'ORDER BY updated DESC'
        )
        return jql

    def completed_issues(self):
        jql = self.get_jql()
        print(jql)
        all_issues = []
        next_page_token = None
        while True:

            payload = self.get_payload(jql)

            if next_page_token:
                payload["nextPageToken"] = next_page_token

            response = requests.post(JIRA_SEARCH_URL, headers=self.headers, json=payload, timeout=60)
            response.raise_for_status()
            result = response.json()
            all_issues.extend(result.get("issues", []))
            next_page_token = result.get("nextPageToken")
            if not next_page_token:
                break

        return all_issues

    def calculate_throughput(self):
        completed_issues = self.completed_issues()
        issue_counts = Counter()
        for issue in completed_issues:
            issue_type = issue["fields"]["issuetype"]["name"]
            issue_counts[issue_type] += 1
        total = sum(issue_counts.values())

        return {
            "project": PROJECT_KEY,
            "period": THROUGHPUT_PERIOD,
            "total_throughput": total,
            "breakdown": dict(issue_counts),
            "issues": completed_issues
        }

    def run(self, input: str):
        if input == "throughput":
            result = self.calculate_throughput()
            print(f"\n\n\n\n{result}\n\n\n\n")
            print(json.dumps(result["issues"], indent=2, ensure_ascii=False))