from typing import Dict, List, Optional
from urllib.parse import unquote

from app.constants import (
    EREBUS_JIRA_BOARD_BASE_URL,
    EREBUS_POLARIS_GITHUB_BRANCH_BASE_URL,
    EREBUS_POLARIS_GITHUB_PR_BASE_URL,
)
from app.validation import validate_text
from .change_rows import ChangeRowData, paragraph_content


class AuditTrail:
    CONTAINER_ID = "audit-trails-container"

    def _field(self, label: str, value: str, href: Optional[str] = None) -> Dict:
        paragraph = paragraph_content(value, href)
        paragraph["content"].insert(0, {
            "type": "text", "text": f"{label}: ", "marks": [{"type": "strong"}],
        })
        return paragraph

    def build(self, change: ChangeRowData, local_id: str) -> List[Dict]:
        """Build an anchored section for the shared audit dropdown."""
        validate_text(change.audit_trail, "audit trail commit hash")
        ticket = change.jira_ticket.removeprefix(EREBUS_JIRA_BOARD_BASE_URL)
        pr_number = change.pull_request.removeprefix(EREBUS_POLARIS_GITHUB_PR_BASE_URL)
        return [
            {
                "type": "paragraph",
                "content": [{
                    "type": "inlineExtension",
                    "attrs": {
                        "extensionType": "com.atlassian.confluence.macro.core",
                        "extensionKey": "anchor",
                        "localId": f"{local_id}-anchor",
                        "parameters": {
                            "macroParams": {"": {"value": local_id}},
                            "macroMetadata": {"title": "Anchor"},
                        },
                    },
                }],
            },
            {
                "type": "heading",
                "attrs": {"level": 3, "localId": local_id},
                "content": [{
                    "type": "text",
                    "text": f"{change.tag_name} | {ticket} | PR #{pr_number} | {change.audit_trail}",
                }],
            },
            self._field("Commit", change.audit_trail),
            self._field("PR", f"#{pr_number}", change.pull_request),
            self._field(
                "Branch",
                unquote(change.branch.removeprefix(EREBUS_POLARIS_GITHUB_BRANCH_BASE_URL)),
                change.branch,
            ),
            self._field("Author", change.author),
            self._field("Jira", ticket, change.jira_ticket),
            self._field("Release", change.tag_name),
        ]