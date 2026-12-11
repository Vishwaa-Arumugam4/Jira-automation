from app.constants import CONFLUENCE_SPACE_ID, POLARIS_RELEASE_PAGE_PARENT_ID
from app.external_serivce_ports.confluence import ConfluenceSevice
from app.models.release_profile import ReleaseProfile
from infra_layer.adapters.atlassian.client import ConfluenceClient
from infra_layer.adapters.atlassian.confluence import ConfluenceAdapter
from infra_layer.adapters.atlassian.utils import ConfluenceUtils


class CreateReleasePage:
    def __init__(self, confluence_service: ConfluenceSevice, release_profile: ReleaseProfile):
        self.confluence_service = confluence_service
        self.release_profile = release_profile

    def execute(self) -> dict:
        """Create the default release template page without updating release data."""
        return self.confluence_service.create_upcoming_confluence_release_page(
            confluence_space_id=CONFLUENCE_SPACE_ID,
            parent_page_id=POLARIS_RELEASE_PAGE_PARENT_ID,
            page_title=self.release_profile.confluence_page_name,
        )


def main(current_tag: str) -> int:
    profile = ReleaseProfile.resolve_project_profile_from_tag(current_tag)()
    confluence_service = ConfluenceAdapter(
        confluence_client=ConfluenceClient(),
        confluence_utils=ConfluenceUtils(),
    )
    page = CreateReleasePage(confluence_service, profile).execute()
    print(f"Created release page {page['id']}.")
    return 0
