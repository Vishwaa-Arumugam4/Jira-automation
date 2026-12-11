from typing import Protocol, Dict

class ConfluenceSevice(Protocol):

    def get_child_page(self, parent_page_id: str, page_title: str) -> str:
        ...
    
    def get_page_atlas_doc_format_content(self, page_id: str) -> dict:
        ...

    def create_upcoming_confluence_release_page(
        self, confluence_space_id: str, parent_page_id: str, page_title: str
    ) -> dict:
        ...

    def update_confluence_page_content(
        self, page_id: str, adf: Dict, version: int, page_title: str
    ) -> None:
        ...