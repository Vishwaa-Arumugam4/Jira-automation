from typing import List

from app.constants import ReleaseOrchestatorInit, POLARIS_RELEASE_PAGE_PARENT_ID
from app.models.release_profile import ReleaseProfile
from app.validation import InputValidationError
from app.version_control.pr_processor import PRProcessor
from infra_layer.adapters.atlassian.jira import JiraAadpter
from infra_layer.adapters.atlassian.confluence import ConfluenceAdapter
from infra_layer.adapters.atlassian.utils import ConfluenceUtils
from infra_layer.adapters.atlassian.client import ConfluenceClient
from infra_layer.adapters.atlassian.client import JiraClient
from infra_layer.adapters.atlassian.utils import JiraUtils
from app.release_notes_builder.notes_builder import ReleaseNotesBuilder

class ReleaseOrchestrator:

    def __init__(self, release_orch_params: ReleaseOrchestatorInit):
        if not isinstance(release_orch_params, ReleaseOrchestatorInit):
            raise InputValidationError("release_orch_params must be a ReleaseOrchestatorInit configuration.")
        self.pr_processor = release_orch_params.pr_processor
        self.jira_service = release_orch_params.jira_service
        self.confluence_service = release_orch_params.confluence_service
        self.notes_builder = release_orch_params.notes_builder
        self.current_tag = release_orch_params.current_tag
        self.confluence_page_id = release_orch_params.confluence_page_id
        self.confluence_page_version = release_orch_params.version_number
        self.release_profile = release_orch_params.release_profile

    def _group_issues_by_project(self, issue_ids: List[str]) -> dict[int, list[str]]:
        issues_by_project: dict[int, list[str]] = {}
        for issue_id in dict.fromkeys(issue_ids):
            project_id = self.release_profile.get_project_id_for_issue(issue_id)
            issues_by_project.setdefault(project_id, []).append(issue_id)
        return issues_by_project

    def _ensure_project_version(self, project_id: int) -> None:
        if self.jira_service.check_jira_project_fix_version(
            project_id=project_id, version_name=self.current_tag
        ):
            return
        created = self.jira_service.create_jira_fix_version(
            project_id=project_id, version_name=self.current_tag
        )
        if not created:
            raise RuntimeError(
                f"Failed to create fix version in Jira project {project_id}; aborting."
            )

    def _update_project_issues(self, project_id: int, issue_ids: List[str]) -> None:
        missing_version = [
            issue_id for issue_id in issue_ids
            if not self.jira_service.check_jira_issue_fix_version(
                issue_id=issue_id, version_name=self.current_tag
            )
        ]
        if not missing_version:
            return
        self._ensure_project_version(project_id)
        for issue_id in missing_version:
            self.jira_service.update_issue_fix_version(
                issue_id=issue_id, version_name=self.current_tag
            )

    def _validate_and_update_issue_put(self, issue_ids: List[str]) -> None:
        issues_by_project = self._group_issues_by_project(issue_ids)
        for project_id, project_issues in issues_by_project.items():
            self._update_project_issues(project_id, project_issues)

    def execute(self) -> dict:
        """Prepare release notes, update Jira, then publish Confluence once."""
        result = self.pr_processor.process()
        for commit in result.commits:
            if commit.issue_key is not None:
                self.release_profile.get_project_id_for_issue(commit.issue_key)
        changes = [
            self.notes_builder.get_change_rows_data_object(
                parsed_commit=commit, release_tag=self.current_tag
            )
            for commit in result.commits
        ]
        for change in changes:
            print(change)
            self.notes_builder.add_change_rows(change)
            self.notes_builder.add_audit_trail(change)
        updated_adf = self.notes_builder.build()
        issue_ids = list(result.features.feature_ids)
        for epic_id in result.epics.epic_ids:
            issue_ids.extend(self.jira_service.get_epic_issues(epic_id))
            issue_ids.append(epic_id)
        issue_ids.extend(result.bugs.bug_ids)
        self._validate_and_update_issue_put(list(dict.fromkeys(issue_ids)))
        self.confluence_service.update_confluence_page_content(
            page_id=self.confluence_page_id,
            adf=updated_adf,
            version=self.confluence_page_version,
            page_title=self.release_profile.confluence_page_name,
        )
        return updated_adf

def main(commits: List[str], current_tag: str) -> int:
    """Preflight input and run the release flow, allowing failures to propagate."""
    processor = PRProcessor(commits=commits)
    result = processor.process()
    profile = ReleaseProfile.resolve_project_profile_from_tag(current_tag)()
    for commit in result.commits:
        if commit.issue_key is not None:
            profile.get_project_id_for_issue(commit.issue_key)
    confluence_utils = ConfluenceUtils()
    jira_client = JiraClient()
    confluence_client = ConfluenceClient()
    confluence_service = ConfluenceAdapter(
        confluence_client=confluence_client, confluence_utils=confluence_utils
    )
    page_id = confluence_service.get_child_page(
        POLARIS_RELEASE_PAGE_PARENT_ID, page_title=profile.confluence_page_name
    )
    source_adf = confluence_service.get_page_atlas_doc_format_content(page_id)
    version_number = confluence_service.get_page_version(page_id)
    notes_builder = ReleaseNotesBuilder(source_adf=source_adf)
    config = ReleaseOrchestatorInit(
        pr_processor=processor,
        jira_service=JiraAadpter(jira_client=jira_client, jira_utils=JiraUtils()),
        confluence_service=confluence_service,
        notes_builder=notes_builder,
        current_tag=current_tag,
        confluence_page_id=page_id,
        version_number=version_number,
        release_profile=profile,
    )
    ReleaseOrchestrator(config).execute()
    return 0
