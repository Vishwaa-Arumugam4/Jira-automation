import unittest
from dataclasses import dataclass
from unittest.mock import patch

from app.models.release_profile import (
    PartnerAPIReleaseProfile,
    PolarisReleaseProfile,
    ReleaseProfile,
    TransformersReleaseProfile,
)
from app.validation import InputValidationError


class ReleaseProfileTests(unittest.TestCase):
    def test_tags_resolve_registered_profiles_case_insensitively(self):
        for tag, expected in (
            ("Polaris-v2.17.211", PolarisReleaseProfile),
            ("papi-v1", PartnerAPIReleaseProfile),
            ("TRANSFORMERS-v1", TransformersReleaseProfile),
        ):
            with self.subTest(tag=tag):
                profile_class = ReleaseProfile.resolve_project_profile_from_tag(tag)
                self.assertIs(profile_class, expected)
                self.assertEqual(profile_class().get_project_id_for_issue("CPES-10"), 11639)

    def test_new_subclass_registers_without_modifying_the_resolver(self):
        with patch.dict(ReleaseProfile._registry):
            @dataclass
            class ExampleProfile(ReleaseProfile, profile_key="example"):
                project_name: str = "example"
                confluence_page_name: str = "Example release"

            self.assertIs(
                ReleaseProfile.resolve_project_profile_from_tag("Example-v1"),
                ExampleProfile,
            )
            with self.assertRaisesRegex(InputValidationError, "Duplicate"):
                class Duplicate(ReleaseProfile, profile_key="EXAMPLE"):
                    pass

    def test_invalid_or_unknown_tags_fail_explicitly(self):
        for tag in ("Polaris", "Polaris-", "Other-v1", "", " Polaris-v1"):
            with self.subTest(tag=tag):
                with self.assertRaises(InputValidationError):
                    ReleaseProfile.resolve_project_profile_from_tag(tag)

    def test_disallowed_or_unconfigured_teams_fail_explicitly(self):
        with self.assertRaisesRegex(InputValidationError, "not allowed"):
            PartnerAPIReleaseProfile().get_project_id_for_issue("VP-10")
        with self.assertRaisesRegex(KeyError, "VP"):
            PolarisReleaseProfile().get_project_id_for_issue("VP-10")

    def test_issue_keys_and_project_ids_are_not_format_validated(self):
        profile = PolarisReleaseProfile(jira_project_id_mapper={"CPES": "0"})
        self.assertEqual(profile.get_project_id_for_issue("CPES-invalid"), 0)
        profile.jira_project_id_mapper["CPES"] = "-1"
        self.assertEqual(profile.get_project_id_for_issue("CPES-0"), -1)

    def test_mapping_overrides_are_preserved_and_not_shared(self):
        profile = PolarisReleaseProfile(jira_project_id_mapper={"VP": "10002"})
        self.assertEqual(profile.get_project_id_for_issue("VP-10"), 10002)
        self.assertNotIn("VP", PolarisReleaseProfile().jira_project_id_mapper)
