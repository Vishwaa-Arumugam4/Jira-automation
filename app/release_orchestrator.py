import json
from typing import List

from app.constants import ReleaseOrchestatorInit, POLARIS_RELEASE_PAGE_PARENT_ID
from app.validation import InputValidationError, validate_text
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

    def _update_issues(self, issue_id: str, jira_version_available: bool, jira_version_issue_available: bool) -> bool:
        if jira_version_issue_available:
            return False

        if not jira_version_available:
            created = self.jira_service.create_jira_fix_version(version_name=self.current_tag)
            if not created:
                raise RuntimeError("Failed to create fix version; Aborting!!")

        self.jira_service.update_issue_fix_version(issue_id=issue_id, version_name=self.current_tag)
        return True

    def _validate_and_update_issue_put(self, issue_ids: List[str]) -> None:
        for issue_id in issue_ids:
            jira_version_available = self.jira_service.check_jira_project_fix_version(version_name=self.current_tag)
            jira_version_issue_available = self.jira_service.check_jira_issue_fix_version(issue_id=issue_id, version_name=self.current_tag)
            self._update_issues(issue_id, jira_version_available, jira_version_issue_available)

    def execute(self) -> dict:
        """Prepare release notes, update Jira, then publish Confluence once."""
        validate_text(self.current_tag, "current_tag")
        result = self.pr_processor.process()
        changes = [
            self.notes_builder.get_change_rows_data_object(
                parsed_commit=commit, release_tag=self.current_tag
            )
            for commit in result.commits
        ]
        for change in changes:
            print(change)
            self.notes_builder.add_change_rows(change)
            # self.notes_builder.add_audit_trail(change)
        # updated_adf = self.notes_builder.build()
        # issue_ids = list(result.features.feature_ids)
        # for epic_id in result.epics.epic_ids:
        #     issue_ids.extend(self.jira_service.get_epic_issues(epic_id))
        #     issue_ids.append(epic_id)
        # issue_ids.extend(result.bugs.bug_ids)
        # self._validate_and_update_issue_put(list(dict.fromkeys(issue_ids)))
        # self.confluence_service.update_confluence_page_content(page_id=self.confluence_page_id, adf=updated_adf, version=self.confluence_page_version)
        # return updated_adf

def main(commits: List[str], current_tag: str) -> int:
    """Preflight input and run the release flow, allowing failures to propagate."""
    validate_text(current_tag, "current_tag")
    processor = PRProcessor(commits=commits)
    processor.process()
    confluence_utils = ConfluenceUtils()
    jira_client = JiraClient()
    confluence_client = ConfluenceClient()
    confluence_service = ConfluenceAdapter(
        confluence_client=confluence_client, confluence_utils=confluence_utils
    )
    page_id = confluence_service.get_child_page(POLARIS_RELEASE_PAGE_PARENT_ID)
    source_adf = confluence_service.get_page_atlas_doc_format_content(page_id)
    version_number = confluence_service.get_page_version(page_id)
    notes_builder = ReleaseNotesBuilder(source_adf=source_adf)
    notes_builder._source_adf_json
    config = ReleaseOrchestatorInit(
        pr_processor=processor,
        jira_service=JiraAadpter(jira_client=jira_client, jira_utils=JiraUtils()),
        confluence_service=confluence_service,
        notes_builder=notes_builder,
        current_tag=current_tag,
        confluence_page_id=page_id,
        version_number=version_number
    )
    ReleaseOrchestrator(config).execute()
    return 0


if __name__ == "__main__":
    commits = [
        "1ae10bb5c Merge pull request #1254 from sky-uk/feature/CPES-2764/observability (author: sky-philip)",
        "1f5fa0c2c Merge pull request #1252 from sky-uk/bugfix/CPES-2759/commercial-fix (author: Vishwaa)",
        "f016eea82 Merge pull request #1251 from sky-uk/bugfix/CPES-2758/observabiility-fix (author: Vishwaa)",
    ]
    raise SystemExit(main(commits, "Polaris-v2.17.211"))