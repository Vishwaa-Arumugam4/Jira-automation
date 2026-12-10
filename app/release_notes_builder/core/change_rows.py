from copy import deepcopy
from dataclasses import dataclass
from typing import Optional
from urllib.parse import quote, unquote
from app.constants import EREBUS_JIRA_BOARD_BASE_URL, EREBUS_POLARIS_GITHUB_BRANCH_BASE_URL, EREBUS_POLARIS_GITHUB_PR_BASE_URL

@dataclass()
class ChangeRowData:
    tag_name : str
    jira_ticket : str
    branch : str
    pull_request : str
    author : str
    audit_trail : str = ""
    audit_trail_id : Optional[str] = None

    def __post_init__(self):
        self.jira_ticket = f"{EREBUS_JIRA_BOARD_BASE_URL}{self.jira_ticket}"
        self.branch = f"{EREBUS_POLARIS_GITHUB_BRANCH_BASE_URL}{quote(self.branch, safe='/')}"
        self.pull_request = f"{EREBUS_POLARIS_GITHUB_PR_BASE_URL}{self.pull_request}"


def paragraph_content(value: str, href: Optional[str] = None) -> dict:
    content = []
    if value:
        text_node = {"type": "text", "text": value}
        if href is not None:
            text_node["marks"] = [{"type": "link", "attrs": {"href": href}}]
        content.append(text_node)
    return {"type": "paragraph", "content": content}


class ChangeRows:

    def __init__(self):
        self._initial_dictionary_object = {}

    def add_table_row(self):
        self._initial_dictionary_object.update({"type": "tableRow", })
        return self

    def add_table_row_with_empty_content(self):
        self._initial_dictionary_object.update({"type": "tableRow", "content": []})
        return self

    def add_table_cell_to_table_row(self, value: str, href: Optional[str] = None):
        self._initial_dictionary_object["content"].append(self.table_cell_content(value, href))
        return self

    def table_cell_content(self, value: str, href: Optional[str] = None) -> dict:
        return {
            "type": "tableCell",
            "content": [paragraph_content(value, href)],
        }

    def build(self, change: ChangeRowData) -> dict:
        """Return an independent six-column ADF row using the data's prefixed URLs."""
        self.add_table_row_with_empty_content()
        self.add_table_cell_to_table_row(change.tag_name)
        self.add_table_cell_to_table_row(
            change.jira_ticket.removeprefix(EREBUS_JIRA_BOARD_BASE_URL),
            href=change.jira_ticket,
        )
        self.add_table_cell_to_table_row(
            unquote(change.branch.removeprefix(EREBUS_POLARIS_GITHUB_BRANCH_BASE_URL)),
            href=change.branch,
        )
        self.add_table_cell_to_table_row(
            f"#{change.pull_request.removeprefix(EREBUS_POLARIS_GITHUB_PR_BASE_URL)}",
            href=change.pull_request,
        )
        self.add_table_cell_to_table_row(change.author)
        self.add_table_cell_to_table_row(
            change.audit_trail,
            href=f"#{change.audit_trail_id}" if change.audit_trail_id else None,
        )
        return deepcopy(self._initial_dictionary_object)

if __name__ == "__main__":
    o = ChangeRows()
    o.add_table_row_with_empty_content().add_table_cell_to_table_row("v2.11.111").add_table_cell_to_table_row("CPES-1234")
    print(o._initial_dictionary_object)