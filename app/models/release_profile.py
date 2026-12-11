from dataclasses import dataclass, field
from typing import List, Dict, ClassVar, Type
from app.validation import InputValidationError

@dataclass
class ReleaseProfile:
    project_name: str = ""
    confluence_page_name: str = ""
    allowed_team_names: List[str] = field(default_factory=list)
    jira_project_id_mapper: Dict[str, str] = field(default_factory=dict)
    project_name_mapper: Dict[str, str] = field(default_factory=dict)
    _registry : ClassVar[Dict[str, Type["ReleaseProfile"]]] = {}

    def __init_subclass__(cls, *, profile_key: str) -> None:
        super().__init_subclass__()
        key = profile_key.casefold()
        if key in ReleaseProfile._registry:
            raise InputValidationError(f"Duplicate release profile: {key}.")
        ReleaseProfile._registry[key] = cls

    def _get_allowed_team(self, issue_id: str) -> str:
        issue_key = issue_id.partition("-")[0]
        if issue_key not in self.allowed_team_names:
            raise InputValidationError(
                f"Team {issue_key} is not allowed for release profile {self.project_name}."
            )
        return issue_key

    def get_project_id_for_issue(self, issue_id: str) -> int:
        issue_key = self._get_allowed_team(issue_id)
        return int(self.jira_project_id_mapper[issue_key])

    def get_project_name_for_issue(self, issue_id: str) -> str:
        issue_key = self._get_allowed_team(issue_id)
        return self.project_name_mapper[issue_key]

    @classmethod
    def resolve_project_profile_from_tag(cls, tag_name: str) -> Type["ReleaseProfile"]:
        prefix_name, separator, version = tag_name.partition("-")
        if not separator or not version:
            raise InputValidationError("Expected a release tag such as Polaris-v1.2.3.")
        profile_class = cls._registry.get(prefix_name.casefold())
        if profile_class is None:
            raise InputValidationError(f"Unknown release profile: {prefix_name}.")
        return profile_class


@dataclass
class PolarisReleaseProfile(ReleaseProfile, profile_key="Polaris"):

    project_name : str = "Polaris"
    confluence_page_name : str = "Upcoming Polaris Release"
    allowed_team_names: List[str] = field(default_factory=lambda: ["CPES", "VP"])
    jira_project_id_mapper: Dict[str, str] = field(
        default_factory=lambda: {"CPES": "11639"}
    )
    project_name_mapper: Dict[str, str] = field(
        default_factory=lambda: {"CPES": "Content Platform Erebus"}
    )


@dataclass
class PartnerAPIReleaseProfile(ReleaseProfile, profile_key="PAPI"):
    project_name : str = "PAPI"
    confluence_page_name : str = "Upcoming PAPI Release"
    allowed_team_names: List[str] = field(default_factory=lambda: ["CPES"])
    jira_project_id_mapper: Dict[str, str] = field(
        default_factory=lambda: {"CPES": "11639"}
    )
    project_name_mapper: Dict[str, str] = field(
        default_factory=lambda: {"CPES": "Content Platform Erebus"}
    )



@dataclass
class TransformersReleaseProfile(ReleaseProfile, profile_key="Transformers"):
    project_name : str = "Transformers"
    confluence_page_name : str = "Upcoming Transformers Release"
    allowed_team_names: List[str] = field(default_factory=lambda: ["CPES"])
    jira_project_id_mapper: Dict[str, str] = field(
        default_factory=lambda: {"CPES": "11639"}
    )
    project_name_mapper: Dict[str, str] = field(
        default_factory=lambda: {"CPES": "Content Platform Erebus"}
    )