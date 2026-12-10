from app.validation import validate_issue_key, validate_text
from datetime import date
from app.constants import POLARIS_BOILER_PLATE, CONFLUENCE_SPACE_ID, POLARIS_RELEASE_PAGE_PARENT_ID
from typing import Dict
import json
from pathlib import Path

class JiraUtils:

    def get_epic_payload(self, epic_id: str) -> dict:
        validate_issue_key(epic_id, "epic_id")
        return {
            "jql": (
                'project = "Content Platform Erebus" '
                f'AND parent = "{epic_id}" '
                'ORDER BY updated DESC'
            ),
            "fields": ["summary"],
        }

    def get_issue_update_payload(self, version_name: str) -> dict:
        validate_text(version_name, "version_name")
        return {
            "update": {
                "fixVersions": [
                    {"add": {"name": version_name}}
                ]
            }
        }

    def get_fix_version_create_payload(self, version_name: str) -> dict:
        validate_text(version_name, "version_name")
        return {
            "archived": False,
            "description": "Jira Automation Description",
            "name": f"{version_name}",
            "projectId": 11639,
            "releaseDate": f"{date.today()}",
            "released": False
        }


class ConfluenceUtils:

    def _read_json(self, file_name: str) -> Dict:
        path = Path(__file__).parent / "templates" / file_name
        with path.open("r", encoding="utf-8") as file:
            return json.load(file)

    def get_upcoming_release_template(self) -> Dict:
        """Load the source ADF document, not the Confluence request payload."""
        return self._read_json(POLARIS_BOILER_PLATE)

    def get_upcoming_confluence_release_payload(self, space_id: str, parent_page_id: str):
        polaris_boiler_plate = self.get_upcoming_release_template()
        payload = {
            "spaceId": space_id,
            "status": "current",
            "title" : "Polaris Upcoming Release",
            "parentId" : parent_page_id,
            "body" : {
                "representation": "atlas_doc_format",
                "value" : json.dumps(polaris_boiler_plate)
            }
        }
        return payload

    def get_update_confluence_release_payload(self, page_id: str, payload: Dict, version: int) -> Dict:
        payload = {
            "id": f"{page_id}",
            "status": "current",
            "title": "Polaris Upcoming Release",
            "spaceId": f"{CONFLUENCE_SPACE_ID}",
            "parentId": f"{POLARIS_RELEASE_PAGE_PARENT_ID}",
            "body": {
                "representation": "atlas_doc_format",
                "value": json.dumps(payload)
            },
            "version": {
                "number": version+1,
                "message": "Updated release status to Released"
            }
        }
        return payload
