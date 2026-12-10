from typing import Dict, List
from copy import deepcopy
from uuid import uuid4
from .core.change_rows import ChangeRows, ChangeRowData
from .core.audit_trail import AuditTrail
from app.validation import InputValidationError, validate_text
from app.version_control.pr_processor import ParsedCommit

class ReleaseNotesBuilder:
    """Collect change data separately from the source ADF and audit blocks."""

    def __init__(self, source_adf: Dict):
        self._source_adf_json = deepcopy(source_adf)
        self._new_change_rows: List[ChangeRowData] = []
        self._new_audit_blocks: List[Dict] = []

    @property
    def get_change_rows_object(self):
        return ChangeRows()

    @property
    def get_audit_trail_object(self):
        return AuditTrail()

    def get_change_rows_data_object(
        self, parsed_commit: ParsedCommit, release_tag: str
    ) -> ChangeRowData:
        """Map a ticket-backed commit to row data; reject missing Jira keys."""
        validate_text(release_tag, "release_tag")
        if parsed_commit.issue_key is None:
            raise InputValidationError(
                f"Cannot create a change row for PR #{parsed_commit.pr_number}: "
                "missing Jira issue key."
            )
        return ChangeRowData(
            tag_name=release_tag,
            jira_ticket=parsed_commit.issue_key,
            branch=parsed_commit.branch_name,
            pull_request=str(parsed_commit.pr_number),
            author=parsed_commit.author or "Not supplied",
            audit_trail=parsed_commit.commit_hash,
        )
        
    def add_change_rows(self, change: ChangeRowData) -> "ReleaseNotesBuilder":
        self._new_change_rows.append(change)
        return self

    def build_change_rows_payload(self) -> List[Dict]:
        """Return ADF rows for insertion into the existing changes table."""
        change_rows = self.get_change_rows_object
        return [change_rows.build(change) for change in self._new_change_rows]

    def add_audit_trail(self, change: ChangeRowData) -> "ReleaseNotesBuilder":
        """Queue an audit section linked to a change row already added to this builder."""
        if not any(row is change for row in self._new_change_rows):
            raise InputValidationError("Add the change row before adding its audit trail.")
        if change.audit_trail_id is not None:
            raise InputValidationError("This change row already has an audit trail.")
        local_id = f"audit-trail-{uuid4()}"
        blocks = self.get_audit_trail_object.build(change, local_id)
        change.audit_trail_id = local_id
        self._new_audit_blocks.extend(blocks)
        return self

    def build_audit_trail_payload(self) -> List[Dict]:
        """Return independent anchored sections for the queued change rows."""
        return deepcopy(self._new_audit_blocks)

    def _find_node(self, document: Dict, node_type: str, local_id: str) -> Dict:
        matches = []
        pending = [document]
        while pending:
            node = pending.pop()
            if (
                node.get("type") == node_type
                and node.get("attrs", {}).get("localId") == local_id
            ):
                matches.append(node)
            pending.extend(node.get("content", []))
        if len(matches) != 1:
            raise InputValidationError(
                f"Release page ADF must contain exactly one {node_type} with "
                f"localId '{local_id}'; found {len(matches)}."
            )
        return matches[0]

    def build(self) -> Dict:
        """Append rows and sections to the table and dropdown already present in the ADF."""
        document = deepcopy(self._source_adf_json)
        table = self._find_node(document, "table", "change-rows-id")
        table["content"].extend(self.build_change_rows_payload())
        if self._new_audit_blocks:
            dropdown = self._find_node(document, "expand", AuditTrail.CONTAINER_ID)
            dropdown["content"].extend(self.build_audit_trail_payload())
        return document
