from dataclasses import dataclass
from typing import TYPE_CHECKING
from app.validation import InputValidationError
from app.models.release_profile import ReleaseProfile

if TYPE_CHECKING:
    from app.version_control.pr_processor import PRProcessor
    from app.external_serivce_ports.jira import JiraService
    from app.external_serivce_ports.confluence import ConfluenceSevice
    from app.release_notes_builder.notes_builder import ReleaseNotesBuilder

@dataclass
class ReleaseOrchestatorInit:
    """Receive dependencies explicitly; importing constants must not create clients."""
    pr_processor : "PRProcessor"
    jira_service : "JiraService"
    confluence_service: "ConfluenceSevice"
    notes_builder : "ReleaseNotesBuilder"
    current_tag : str
    confluence_page_id : str
    version_number : int
    release_profile: ReleaseProfile

    def __post_init__(self) -> None:
        if not isinstance(self.release_profile, ReleaseProfile):
            raise InputValidationError("release_profile must be a ReleaseProfile configuration.")
        if not callable(getattr(self.pr_processor, "process", None)):
            raise InputValidationError("pr_processor must provide a callable process method.")
        if not all(
            callable(getattr(self.jira_service, method, None))
            for method in ("get_epic_issues", "update_issue_fix_version")
        ):
            raise InputValidationError(
                "jira_service must provide get_epic_issues and update_issue_fix_version methods."
            )

#JIRA
REPO_NAME = "cti-cntdel-polaris-app-source"
BUG_CATEGORY = ["bug-fix", "bugfix", "bug", "fix-bug", "fix", "defect"]
FEATURE_CATEGORY = ["ft", "feature", "feat"]
EPIC_CATEGORY = ["epic"]
CLOUD_ID = "59fab34e-a035-41d1-a5da-0b50266eeb81"
AUTH_URL = "https://auth.atlassian.com/oauth/token"
JIRA_BASE = f"https://api.atlassian.com/ex/jira/{CLOUD_ID}/rest/api/3"
CPES_PROJECT_KEY = "11639"

#CONFLUENCE
CONFLUENCE_BASE = f"https://api.atlassian.com/ex/confluence/{CLOUD_ID}/wiki/api/v2"
CONFLUENCE_SPACE_ID = "32047110"
POLARIS_RELEASE_PAGE_PARENT_ID = "162842654"

#JSON_FILE_NAMES
POLARIS_BOILER_PLATE = "upcoming_release_page.json"

#POLARIS
DEFAULT_POLARIS_PAGE_TITLE = "Polaris Upcoming Release"
DEFAULT_PAPI_PAGE_TITLE = "Upcoming-PAPI-Release"
DEFAULT_TRANSFORMERS_PAGE_TITLE = "Upcoming-Transformers-Release"

#UTILS
EREBUS_JIRA_BOARD_BASE_URL = "https://sky-group.atlassian.net/browse/"
EREBUS_POLARIS_GITHUB_PR_BASE_URL = "https://github.com/sky-uk/cti-cntdel-polaris-app-source/pull/"
EREBUS_POLARIS_GITHUB_BRANCH_BASE_URL = "https://github.com/sky-uk/cti-cntdel-polaris-app-source/tree/"


JIRA_PROJECT_KEY_MAPPER = {
    "CPES" : "11639",
    "VP" : ""
}