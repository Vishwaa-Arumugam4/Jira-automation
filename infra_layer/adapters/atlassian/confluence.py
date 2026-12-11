import json
from dataclasses import dataclass, field
from typing import List, Dict
from .api_client import ApiClient
from .client import ConfluenceClient
from .utils import ConfluenceUtils
from app.constants import CONFLUENCE_BASE, DEFAULT_POLARIS_PAGE_TITLE, CONFLUENCE_SPACE_ID
from app.validation import InputValidationError

@dataclass
class ConfluenceAdapter:

    confluence_client: ConfluenceClient
    confluence_utils: ConfluenceUtils
    api_client: ApiClient = field(default_factory=ApiClient)


    #GET ENDPOINTS#
    def get_child_page(
        self, parent_page_id: str, page_title: str = DEFAULT_POLARIS_PAGE_TITLE
    ) -> str:
        """Get the current page that needs to be updated - returns appropriate page id"""
        url = f"{CONFLUENCE_BASE}/pages/{parent_page_id}/children"
        headers = self.confluence_client.get_headers()
        response = self.api_client.request(method="GET", url=url, headers=headers)
        results = response.json()['results']
        result_page = next(
            (page for page in results if page["title"] == page_title),
            None
        )
        if result_page is None:
            raise InputValidationError(
                f"Release page '{page_title}' was not found "
                f"under parent page {parent_page_id}."
            )
        return result_page["id"]

    def get_page_atlas_doc_format_content(self, page_id: str) -> dict:
        """Returns the current page as ADF (JSON)"""
        url = f"{CONFLUENCE_BASE}/pages/{page_id}?body-format=atlas_doc_format"
        headers = self.confluence_client.get_headers()
        response = self.api_client.request(method="GET", url=url, headers=headers)
        return json.loads(response.json()["body"]["atlas_doc_format"]["value"])

    def get_page_version(self, page_id: str) -> str:
        """Returns the current page version number"""
        url = f"{CONFLUENCE_BASE}/pages/{page_id}?body-format=atlas_doc_format"
        headers = self.confluence_client.get_headers()
        response = self.api_client.request(method="GET", url=url, headers=headers)
        return response.json()["version"]["number"]

    #POST ENDPOINTS#
    def create_upcoming_confluence_release_page(
        self, confluence_space_id: str, parent_page_id: str,
        page_title: str = DEFAULT_POLARIS_PAGE_TITLE,
    ) -> dict:
        url = f"{CONFLUENCE_BASE}/pages"
        headers = self.confluence_client.get_headers()
        payload = self.confluence_utils.get_upcoming_confluence_release_payload(
            confluence_space_id, parent_page_id, page_title=page_title
        )
        response = self.api_client.request(method="POST", url=url, headers=headers, payload=payload)
        return response.json()

    #PUT ENDPOINTS
    def update_confluence_page_content(
        self, page_id: str, adf: Dict, version: int,
        page_title: str = DEFAULT_POLARIS_PAGE_TITLE,
    ) -> None:
        url = f"{CONFLUENCE_BASE}/pages/{page_id}"
        headers = self.confluence_client.get_headers()
        payload = self.confluence_utils.get_update_confluence_release_payload(
            page_id=page_id, payload=adf, version=version, page_title=page_title
        )
        print(payload)
        response = self.api_client.request(method="PUT", url=url, headers=headers, payload=payload)
        print(response)