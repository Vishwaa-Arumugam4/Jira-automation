"""Run with: venv/bin/python -m unittest discover -s tests -v

These tests never contact Jira. FakeJira records the issue keys it receives.
The end-to-end test covers commits -> processor -> orchestrator -> fake Jira,
not the unfinished AWS/Git orchestration or real Jira updates.
"""

import io
import json
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from dataclasses import asdict
from unittest.mock import Mock

from app.constants import (
    EREBUS_JIRA_BOARD_BASE_URL,
    EREBUS_POLARIS_GITHUB_BRANCH_BASE_URL,
    EREBUS_POLARIS_GITHUB_PR_BASE_URL,
    ReleaseOrchestatorInit,
)
from app.release_notes_builder.notes_builder import ReleaseNotesBuilder
from app.release_notes_builder.core.change_rows import ChangeRowData
from app.release_orchestrator import ReleaseOrchestrator
from app.models.release_profile import ReleaseProfile, PolarisReleaseProfile
from app.validation import InputValidationError
from app.version_control.pr_processor import PRProcessor
from infra_layer.adapters.atlassian.utils import ConfluenceUtils


class FakeJira:
    def __init__(self):
        self.updated_issues = []
        self.requested_epics = []
        self.epic_children = {}
        self.project_version_available = True
        self.issue_versions = set()
        self.created_versions = []
        self.checked_projects = []

    def check_jira_project_fix_version(self, project_id, version_name):
        self.checked_projects.append((project_id, version_name))
        return self.project_version_available or (project_id, version_name) in self.created_versions

    def check_jira_issue_fix_version(self, issue_id, version_name):
        return (issue_id, version_name) in self.issue_versions

    def create_jira_fix_version(self, project_id, version_name):
        self.created_versions.append((project_id, version_name))
        return True

    def update_issue_fix_version(self, issue_id, version_name):
        self.updated_issues.append((issue_id, version_name))
        self.issue_versions.add((issue_id, version_name))

    def get_epic_issues(self, epic_id):
        self.requested_epics.append(epic_id)
        return self.epic_children[epic_id]


def make_release_profile():
    return ReleaseProfile(
        project_name="test",
        confluence_page_name="Test release",
        allowed_team_names=["APP", "CPES", "VP"],
        jira_project_id_mapper={"APP": "10001", "CPES": "11639", "VP": "10002"},
    )


class PRProcessorTests(unittest.TestCase):
    def test_invalid_commit_collections_have_actionable_errors(self):
        for commits in (None, "", "abc123", 1, {}, ("abc123",)):
            with self.subTest(commits=commits):
                with self.assertRaisesRegex(ValueError, "commits must be a list"):
                    PRProcessor(commits=commits).process()

    def test_invalid_entries_identify_the_commit_position(self):
        valid = "abc123 Merge pull request #1 from team/feature/APP-10-title"
        for commit in (None, 12, {}, "", "   ", "not a merge commit"):
            with self.subTest(commit=commit):
                with self.assertRaisesRegex(ValueError, "commit 2"):
                    PRProcessor(commits=[valid, commit]).process()

    def test_invalid_merge_inputs_are_rejected(self):
        commits = [
            "a Merge pull request #1 from team/feature/APP-10",
            f"{'a' * 65} Merge pull request #1 from team/feature/APP-10",
            "abc123 Merge pull request #0 from team/feature/APP-10",
            "abc123 Merge pull request #1 from team/feature/APP-10 (author: a\nb)",
        ]
        branches = [
            "APP-10/", "APP-10//title", "APP-10/../title", "APP-10.lock",
            "APP-10/.hidden", "APP-10@{title", "APP-10\\title", "APP-10?",
            "APP-10/title.", "APP-10/\x00title",
        ]
        commits.extend(
            f"abc123 Merge pull request #1 from team/feature/{branch}"
            for branch in branches
        )
        for commit in commits:
            with self.subTest(commit=commit):
                with self.assertRaisesRegex(ValueError, "commit"):
                    PRProcessor(commits=[commit]).process()

    def test_returns_full_commit_metadata(self):
        commit = (
            "1ae10bb5c Merge pull request #1254 "
            "from sky-uk/feature/CPES-2764/observability"
        )

        result = PRProcessor(commits=[commit]).process()

        self.assertEqual(len(result.commits), 1)
        self.assertEqual(
            asdict(result.commits[0]),
            {
                "raw": commit,
                "commit_hash": "1ae10bb5c",
                "pr_number": 1254,
                "owner": "sky-uk",
                "branch_name": "feature/CPES-2764/observability",
                "category": "feature",
                "issue_key": "CPES-2764",
                "message": (
                    "Merge pull request #1254 "
                    "from sky-uk/feature/CPES-2764/observability"
                ),
                "author": None,
            },
        )

    def test_parses_author_payload_and_preserves_groups_and_original_lines(self):
        commits = [
            "1ae10bb5c Merge pull request #1254 from sky-uk/feature/CPES-2764/observability (author: release-bot)",
            "1f5fa0c2c Merge pull request #1252 from sky-uk/bugfix/CPES-2759/commercial-fix (author: Example Developer)",
            "f016eea82 Merge pull request #1251 from sky-uk/bugfix/CPES-2758/observability-fix (author: Example Developer)",
        ]

        result = PRProcessor(commits=commits).process()

        self.assertEqual(
            [commit.author for commit in result.commits],
            ["release-bot", "Example Developer", "Example Developer"],
        )
        self.assertEqual([commit.raw for commit in result.commits], commits)
        self.assertEqual(
            [commit.branch_name for commit in result.commits],
            [
                "feature/CPES-2764/observability",
                "bugfix/CPES-2759/commercial-fix",
                "bugfix/CPES-2758/observability-fix",
            ],
        )
        self.assertEqual(
            result.commits[0].message,
            "Merge pull request #1254 from sky-uk/feature/CPES-2764/observability",
        )
        self.assertEqual(result.features.feature_ids, ["CPES-2764"])
        self.assertEqual(result.bugs.bug_ids, ["CPES-2759", "CPES-2758"])
        self.assertEqual(result.epics.epic_ids, [])

    def test_author_can_contain_parentheses(self):
        commit = (
            "abc123 Merge pull request #1 from team/feature/APP-10-title "
            "(author: Example Developer (Release Team))"
        )

        result = PRProcessor(commits=[commit]).process()

        self.assertEqual(result.commits[0].author, "Example Developer (Release Team)")
        self.assertEqual(result.commits[0].branch_name, "feature/APP-10-title")

    def test_malformed_author_suffix_is_rejected(self):
        commit = "abc123 Merge pull request #1 from team/feature/APP-10-title"
        suffixes = [
            " (author: )",
            " (author:   )",
            " (author: Example Developer",
            " (author: Example Developer) extra text",
        ]

        for suffix in suffixes:
            with self.subTest(suffix=suffix):
                with self.assertRaisesRegex(ValueError, "commit"):
                    PRProcessor(commits=[commit + suffix]).process()

    def test_issue_key_allows_uppercase_project_digits_and_underscores(self):
        commit = "abc123 Merge pull request #1 from team/feature/APP_2-10-title"

        result = PRProcessor(commits=[commit]).process()

        self.assertEqual(result.commits[0].issue_key, "APP_2-10")
        self.assertEqual(result.features.feature_ids, ["APP_2-10"])

    def test_issue_keys_are_extracted_without_format_validation(self):
        tickets = ["app-10", "2APP-10", "APP-10oops", "APP-+10", "APP-\u0661", "APP-", "APP-0"]

        for ticket in tickets:
            with self.subTest(ticket=ticket):
                commit = f"abc123 Merge pull request #1 from team/feature/{ticket}"
                result = PRProcessor(commits=[commit]).process()
                self.assertEqual(result.commits[0].issue_key, ticket)
                self.assertEqual(result.features.feature_ids, [ticket])

    def test_preserves_hyphenated_and_nested_branch_names_in_input_order(self):
        commits = [
            "abc123 Merge pull request #1 from team/bug-fix/APP-10-fix-retention",
            "abc124 Merge pull request #2 from team/feature/APP-20/observability/logs",
        ]

        result = PRProcessor(commits=commits).process()

        self.assertEqual(
            [commit.branch_name for commit in result.commits],
            ["bug-fix/APP-10-fix-retention", "feature/APP-20/observability/logs"],
        )
        self.assertEqual([commit.issue_key for commit in result.commits], ["APP-10", "APP-20"])
        self.assertEqual([commit.raw for commit in result.commits], commits)
        self.assertEqual(result.bugs.bug_ids, ["APP-10"])
        self.assertEqual(result.features.feature_ids, ["APP-20"])

    def test_processor_groups_issue_keys_without_a_jira_dependency(self):
        commits = [
            "abc123 Merge pull request #1 from team/feature/APP-10-title",
            "abc124 Merge pull request #2 from team/epic/APP-20-title",
            "abc125 Merge pull request #3 from team/bugfix/APP-30-title",
        ]

        result = PRProcessor(commits=commits).process()

        self.assertEqual(result.features.feature_ids, ["APP-10"])
        self.assertEqual(result.epics.epic_ids, ["APP-20"])
        self.assertEqual(result.bugs.bug_ids, ["APP-30"])

    def test_empty_commits_return_empty_groups(self):
        result = PRProcessor(commits=[]).process()

        self.assertEqual(result.features.feature_ids, [])
        self.assertEqual(result.epics.epic_ids, [])
        self.assertEqual(result.bugs.bug_ids, [])
        self.assertEqual(result.commits, [])

    def test_unrelated_categories_retain_metadata_without_entering_issue_groups(self):
        commits = [
            "abc123 Merge pull request #1 from team/docs/readme",
            "abc124 Merge pull request #2 from team/chore/APP-99-cleanup",
        ]

        result = PRProcessor(commits=commits).process()

        self.assertEqual(result.features.feature_ids, [])
        self.assertEqual(result.epics.epic_ids, [])
        self.assertEqual(result.bugs.bug_ids, [])
        self.assertEqual([commit.raw for commit in result.commits], commits)
        self.assertEqual(result.commits[0].branch_name, "docs/readme")
        self.assertIsNone(result.commits[0].issue_key)
        self.assertEqual(result.commits[1].issue_key, "APP-99")

    def test_invalid_merge_header_is_rejected(self):
        commits = [
            "not-a-hash Merge pull request #1 from team/feature/APP-10-title",
            "abc123 Merge pull request #invalid from team/feature/APP-10-title",
            "abc123 1 from team/feature/APP-10-title",
            "abc123 Merge pull request #\u0661 from team/feature/APP-10-title",
            "abc123 Merge pull request #1 from team/feature/APP-10 extra",
        ]

        for commit in commits:
            with self.subTest(commit=commit):
                with self.assertRaisesRegex(ValueError, "commit"):
                    PRProcessor(commits=[commit]).process()

    def test_recognized_branch_without_issue_key_is_rejected(self):
        commits = ["abc123 Merge pull request #1 from team/feature/missing"]

        with self.assertRaisesRegex(ValueError, "issue key"):
            PRProcessor(commits=commits).process()


class NotesBuilderTests(unittest.TestCase):
    def test_default_audit_dropdown_is_empty_and_not_populated_without_changes(self):
        source_adf = ConfluenceUtils().get_upcoming_release_template()
        builder = ReleaseNotesBuilder(source_adf)

        result = builder.build()

        self.assertEqual(result, source_adf)
        dropdowns = [node for node in result["content"] if node["type"] == "expand"]
        self.assertEqual(len(dropdowns), 1)
        self.assertEqual(dropdowns[0]["attrs"]["localId"], "audit-trails-container")
        self.assertEqual(dropdowns[0]["content"], [{"type": "paragraph", "content": []}])

    def test_single_audit_dropdown_has_sections_with_metadata_and_matching_row_anchors(self):
        source_adf = ConfluenceUtils().get_upcoming_release_template()
        original = deepcopy(source_adf)
        builder = ReleaseNotesBuilder(source_adf)
        commits = PRProcessor(commits=[
            "abc123 Merge pull request #42 from team/feature/APP-10/notes (author: Alex)",
            "abc124 Merge pull request #43 from team/fix/APP-20/fix",
        ]).process().commits
        for commit in commits:
            change = builder.get_change_rows_data_object(commit, "v2.1")
            builder.add_change_rows(change).add_audit_trail(change)

        result = builder.build()

        table = next(
            node for node in result["content"]
            if node.get("attrs", {}).get("localId") == "change-rows-id"
        )
        dropdown = next(
            node for node in result["content"]
            if node.get("attrs", {}).get("localId") == "audit-trails-container"
        )
        self.assertEqual(dropdown["type"], "expand")
        self.assertEqual(dropdown["attrs"]["localId"], "audit-trails-container")
        self.assertEqual(len([node for node in result["content"] if node["type"] == "expand"]), 1)
        blocks = dropdown["content"][1:]
        self.assertFalse(any(node["type"] == "expand" for node in blocks))
        self.assertEqual(len({blocks[1]["attrs"]["localId"], blocks[9]["attrs"]["localId"]}), 2)
        for index, commit in enumerate(commits):
            anchor = blocks[index * 8]["content"][0]
            heading = blocks[index * 8 + 1]
            fields = blocks[index * 8 + 2:index * 8 + 8]
            audit_link = table["content"][index + 1]["content"][5]["content"][0]["content"][0]
            local_id = heading["attrs"]["localId"]
            self.assertEqual(anchor["type"], "inlineExtension")
            self.assertEqual(anchor["attrs"]["extensionKey"], "anchor")
            self.assertEqual(anchor["attrs"]["parameters"]["macroParams"][""]["value"], local_id)
            self.assertEqual(audit_link["text"], commit.commit_hash)
            self.assertEqual(audit_link["marks"], [
                {"type": "link", "attrs": {"href": f"#{local_id}"}},
            ])
            self.assertEqual(heading["type"], "heading")
            self.assertEqual(heading["attrs"]["level"], 3)
            self.assertIn(f"PR #{commit.pr_number}", heading["content"][0]["text"])
            self.assertEqual([
                "".join(node["text"] for node in paragraph["content"])
                for paragraph in fields
            ], [
                f"Commit: {commit.commit_hash}", f"PR: #{commit.pr_number}",
                f"Branch: {commit.branch_name}", f"Author: {commit.author or 'Not supplied'}",
                f"Jira: {commit.issue_key}", "Release: v2.1",
            ])
            for field_index, url in (
                (1, f"{EREBUS_POLARIS_GITHUB_PR_BASE_URL}{commit.pr_number}"),
                (2, f"{EREBUS_POLARIS_GITHUB_BRANCH_BASE_URL}{commit.branch_name}"),
                (4, f"{EREBUS_JIRA_BOARD_BASE_URL}{commit.issue_key}"),
            ):
                self.assertEqual(fields[field_index]["content"][1]["marks"], [
                    {"type": "link", "attrs": {"href": url}},
                ])
        self.assertFalse(any(
            node.get("attrs", {}).get("localId") == "audit-trail-placeholder"
            for node in result["content"]
        ))
        self.assertEqual(source_adf, original)
        self.assertEqual(builder.build(), result)
        payload = builder.build_audit_trail_payload()
        payload[1]["content"].clear()
        self.assertEqual(builder.build(), result)

    def test_audit_sections_are_appended_without_changing_existing_page_content(self):
        source_adf = ConfluenceUtils().get_upcoming_release_template()
        commit = PRProcessor(commits=[
            "abc123 Merge pull request #42 from team/feature/APP-10/notes",
        ]).process().commits[0]
        first = ReleaseNotesBuilder(source_adf)
        change = first.get_change_rows_data_object(commit, "v1")
        first.add_change_rows(change).add_audit_trail(change)
        first_result = first.build()
        second = ReleaseNotesBuilder(first_result)
        next_change = second.get_change_rows_data_object(commit, "v2")
        second.add_change_rows(next_change).add_audit_trail(next_change)

        result = second.build()

        self.assertNotEqual(change.audit_trail_id, next_change.audit_trail_id)
        dropdowns = [node for node in result["content"] if node["type"] == "expand"]
        self.assertEqual(len(dropdowns), 1)
        for old_block in first.build_audit_trail_payload():
            self.assertIn(old_block, dropdowns[0]["content"])
        self.assertEqual(second._source_adf_json, first_result)
        self.assertEqual(
            len([node for node in dropdowns[0]["content"] if node["type"] == "heading"]), 2,
        )
        expected = deepcopy(first_result)
        for node in expected["content"]:
            local_id = node.get("attrs", {}).get("localId")
            if local_id == "change-rows-id":
                node["content"].extend(second.build_change_rows_payload())
            if local_id == "audit-trails-container":
                node["content"].extend(second.build_audit_trail_payload())
        self.assertEqual(result, expected)

    def test_audit_insertion_requires_one_existing_dropdown_with_the_expected_id(self):
        template = ConfluenceUtils().get_upcoming_release_template()
        dropdown = next(
            node for node in template["content"]
            if node.get("attrs", {}).get("localId") == "audit-trails-container"
        )
        missing = deepcopy(template)
        missing["content"].remove(dropdown)
        duplicate = deepcopy(template)
        duplicate["content"].append(deepcopy(dropdown))
        wrong_type = deepcopy(template)
        wrong_type["content"][template["content"].index(dropdown)]["type"] = "paragraph"
        for source_adf in (missing, duplicate, wrong_type):
            with self.subTest(source_adf=source_adf):
                builder = ReleaseNotesBuilder(source_adf)
                change = ChangeRowData(
                    "v1", "APP-1", "feature/APP-1", "1", "Alex", "abc123",
                )
                builder.add_change_rows(change).add_audit_trail(change)
                with self.assertRaisesRegex(InputValidationError, "audit-trails-container"):
                    builder.build()

    def test_audit_trail_must_belong_to_one_registered_row(self):
        builder = ReleaseNotesBuilder(ConfluenceUtils().get_upcoming_release_template())
        change = ChangeRowData("v1", "APP-1", "feature/APP-1", "1", "Alex", "abc123")
        with self.assertRaisesRegex(InputValidationError, "Add the change row"):
            builder.add_audit_trail(change)
        builder.add_change_rows(change).add_audit_trail(change)
        with self.assertRaisesRegex(InputValidationError, "already has"):
            builder.add_audit_trail(change)

    def test_build_appends_to_nested_changes_table_without_mutating_source(self):
        source_adf = ConfluenceUtils().get_upcoming_release_template()
        index = next(
            index for index, node in enumerate(source_adf["content"])
            if node.get("attrs", {}).get("localId") == "change-rows-id"
        )
        table = source_adf["content"][index]
        old_row = ChangeRowData(
            tag_name="v1", jira_ticket="APP-1", branch="feature/APP-1/old",
            pull_request="1", author="Alex",
        )
        table["content"].append(ReleaseNotesBuilder(source_adf).get_change_rows_object.build(old_row))
        source_adf["content"][index] = {
            "type": "expand", "attrs": {"title": "Changes"}, "content": [table],
        }
        original = deepcopy(source_adf)
        builder = ReleaseNotesBuilder(source_adf)
        for ticket in ("APP-10", "APP-20"):
            builder.add_change_rows(ChangeRowData(
                tag_name="v2", jira_ticket=ticket, branch=f"feature/{ticket}/new",
                pull_request="2", author="Alex",
            ))
        expected = deepcopy(original)
        expected["content"][index]["content"][0]["content"].extend(
            builder.build_change_rows_payload()
        )

        result = builder.build()

        self.assertEqual(result, expected)
        self.assertEqual(source_adf, original)
        self.assertEqual(builder._source_adf_json, original)
        self.assertEqual(builder.build(), expected)
        result["content"].clear()
        self.assertEqual(builder.build(), expected)

    def test_build_rejects_missing_or_duplicate_changes_tables(self):
        table = {
            "type": "table", "attrs": {"localId": "change-rows-id"}, "content": [],
        }
        for content in (
            [],
            [{"type": "paragraph", "attrs": {"localId": "change-rows-id"}}],
            [table, deepcopy(table)],
        ):
            with self.subTest(content=content):
                builder = ReleaseNotesBuilder({
                    "type": "doc", "version": 1, "content": content,
                })
                with self.assertRaisesRegex(InputValidationError, "change-rows-id"):
                    builder.build()

    def test_payload_has_one_six_column_row_per_commit_with_clickable_links(self):
        source_adf = {"version": 1, "type": "doc", "content": []}
        builder = ReleaseNotesBuilder(source_adf)
        commits = PRProcessor(commits=[
            "abc123 Merge pull request #42 from team/feature/APP-10/notes (author: Alex)",
            "abc124 Merge pull request #43 from team/fix/APP-20/fix",
        ]).process().commits
        for commit in commits:
            builder.add_change_rows(builder.get_change_rows_data_object(commit, "v2.1"))

        payload = builder.build_change_rows_payload()

        self.assertEqual(len(payload), 2)
        for row, commit in zip(payload, commits):
            self.assertEqual(row["type"], "tableRow")
            self.assertEqual(len(row["content"]), 6)
            for cell in row["content"]:
                self.assertEqual(cell["type"], "tableCell")
                self.assertEqual(cell["content"][0]["type"], "paragraph")
            text_nodes = [cell["content"][0]["content"][0] for cell in row["content"]]
            self.assertEqual([node["text"] for node in text_nodes], [
                "v2.1", commit.issue_key, commit.branch_name,
                f"#{commit.pr_number}", commit.author or "Not supplied", commit.commit_hash,
            ])
            for index, url in (
                (1, f"{EREBUS_JIRA_BOARD_BASE_URL}{commit.issue_key}"),
                (2, f"{EREBUS_POLARIS_GITHUB_BRANCH_BASE_URL}{commit.branch_name}"),
                (3, f"{EREBUS_POLARIS_GITHUB_PR_BASE_URL}{commit.pr_number}"),
            ):
                self.assertEqual(text_nodes[index]["marks"], [
                    {"type": "link", "attrs": {"href": url}},
                ])
            for index in (0, 4, 5):
                self.assertNotIn("marks", text_nodes[index])

        payload[0]["content"].clear()
        self.assertEqual(len(payload[1]["content"]), 6)
        self.assertEqual(len(builder.build_change_rows_payload()[0]["content"]), 6)
        self.assertEqual(builder._source_adf_json, source_adf)
        self.assertEqual(builder._new_audit_blocks, [])

    def test_branch_link_encodes_special_characters_but_preserves_display_text(self):
        builder = ReleaseNotesBuilder({"version": 1, "type": "doc", "content": []})
        commit = PRProcessor(commits=[
            "abc123 Merge pull request #42 from team/feature/APP-10/notes#1%&",
        ]).process().commits[0]
        builder.add_change_rows(builder.get_change_rows_data_object(commit, "v2.1"))

        row = builder.build_change_rows_payload()[0]
        branch = row["content"][2]["content"][0]["content"][0]

        self.assertEqual(branch["text"], commit.branch_name)
        self.assertEqual(
            branch["marks"][0]["attrs"]["href"],
            f"{EREBUS_POLARIS_GITHUB_BRANCH_BASE_URL}feature/APP-10/notes%231%25%26",
        )

    def test_empty_payload_and_optional_audit_cell_do_not_create_empty_text_nodes(self):
        builder = ReleaseNotesBuilder({"version": 1, "type": "doc", "content": []})
        self.assertEqual(builder.build_change_rows_payload(), [])
        builder.add_change_rows(ChangeRowData(
            tag_name="v1", jira_ticket="APP-10", branch="feature/APP-10/notes",
            pull_request="1", author="Alex",
        ))

        row = builder.build_change_rows_payload()[0]

        self.assertEqual(row["content"][5], {
            "type": "tableCell",
            "content": [{"type": "paragraph", "content": []}],
        })

    def test_parsed_commit_maps_to_row_data_with_urls_added_once(self):
        commit = PRProcessor(commits=[
            "abc123 Merge pull request #42 from team/feature/APP-10/notes "
            "(author: Release Developer)"
        ]).process().commits[0]
        builder = ReleaseNotesBuilder({"version": 1, "type": "doc", "content": []})

        row = builder.get_change_rows_data_object(commit, "v2.1")

        self.assertEqual(asdict(row), {
            "tag_name": "v2.1",
            "jira_ticket": f"{EREBUS_JIRA_BOARD_BASE_URL}APP-10",
            "branch": f"{EREBUS_POLARIS_GITHUB_BRANCH_BASE_URL}feature/APP-10/notes",
            "pull_request": f"{EREBUS_POLARIS_GITHUB_PR_BASE_URL}42",
            "author": "Release Developer",
            "audit_trail": "abc123",
            "audit_trail_id": None,
        })

    def test_orchestrator_publishes_changes_and_audits_together_once(self):
        source_adf = ConfluenceUtils().get_upcoming_release_template()
        builder = ReleaseNotesBuilder(source_adf)
        jira = FakeJira()
        confluence = Mock()
        config = ReleaseOrchestatorInit(
            pr_processor=PRProcessor(commits=[
                "abc123 Merge pull request #1 from team/feature/APP-10/notes",
                "abc124 Merge pull request #2 from team/fix/APP-20/fix (author: Alex)",
            ]),
            jira_service=jira,
            confluence_service=confluence,
            notes_builder=builder,
            current_tag="v2.1",
            confluence_page_id="102",
            version_number=7,
            release_profile=make_release_profile(),
        )

        output = io.StringIO()
        with redirect_stdout(output):
            result = ReleaseOrchestrator(config).execute()

        self.assertEqual(result, builder.build())
        confluence.update_confluence_page_content.assert_called_once_with(
            page_id="102", adf=result, version=7, page_title="Test release",
        )
        self.assertEqual(len(confluence.mock_calls), 1)
        self.assertEqual(
            [row.audit_trail for row in builder._new_change_rows], ["abc123", "abc124"]
        )
        self.assertEqual(
            [row.author for row in builder._new_change_rows], ["Not supplied", "Alex"]
        )
        self.assertEqual(builder._source_adf_json, source_adf)
        self.assertEqual(
            len([node for node in builder.build_audit_trail_payload() if node["type"] == "heading"]),
            2,
        )
        self.assertEqual(jira.updated_issues, [("APP-10", "v2.1"), ("APP-20", "v2.1")])

    def test_missing_jira_key_stops_before_collecting_any_changes(self):
        builder = ReleaseNotesBuilder({"version": 1, "type": "doc", "content": []})
        jira = FakeJira()
        confluence = Mock()
        config = ReleaseOrchestatorInit(
            pr_processor=PRProcessor(commits=[
                "abc123 Merge pull request #1 from team/feature/APP-10/notes",
                "abc124 Merge pull request #2 from team/docs/readme",
            ]),
            jira_service=jira,
            confluence_service=confluence,
            notes_builder=builder,
            current_tag="v2.1",
            confluence_page_id="102",
            version_number=7,
            release_profile=make_release_profile(),
        )

        with self.assertRaises(InputValidationError) as caught:
            ReleaseOrchestrator(config).execute()

        self.assertIn("PR #2", str(caught.exception))
        self.assertIn("missing Jira issue key", str(caught.exception))
        self.assertEqual(builder._new_change_rows, [])
        self.assertEqual(jira.updated_issues, [])
        self.assertEqual(confluence.mock_calls, [])


class OrchestratorTests(unittest.TestCase):
    def setUp(self):
        self.confluence = Mock()
        self.dependencies = {
            "confluence_service": self.confluence,
            "notes_builder": ReleaseNotesBuilder(ConfluenceUtils().get_upcoming_release_template()),
            "confluence_page_id": "102",
            "version_number": 7,
            "release_profile": make_release_profile(),
        }

    def test_invalid_dependencies_have_actionable_errors(self):
        with self.assertRaisesRegex(ValueError, "pr_processor"):
            ReleaseOrchestatorInit(
                pr_processor=None, jira_service=FakeJira(), current_tag="v1", **self.dependencies,
            )
        with self.assertRaisesRegex(ValueError, "jira_service"):
            ReleaseOrchestatorInit(
                pr_processor=PRProcessor(), jira_service=None, current_tag="v1", **self.dependencies,
            )
        with self.assertRaisesRegex(ValueError, "release_orch_params"):
            ReleaseOrchestrator(None)

    def test_commits_reach_jira_with_correct_issue_keys_and_version_end_to_end(self):
        commits = [
            "cac7c2939 Merge pull request #1253 from sky-uk/bug-fix/VP-1200-fix-is-third-party-field-retention",
            "1ae10bb5c Merge pull request #1254 from sky-uk/feature/CPES-2764/observability",
            "1f5fa0c2c Merge pull request #1252 from sky-uk/bugfix/CPES-2759/commercial-fix",
            "f016eea82 Merge pull request #1251 from sky-uk/bugfix/CPES-2758/observability-fix",
            "05127470b Merge pull request #1249 from sky-uk/fix/CPES-2760/fix-manual-qc-in-partner",
            "abc123 Merge pull request #1255 from sky-uk/epic/APP-30-release",
        ]
        jira = FakeJira()
        jira.epic_children["APP-30"] = ["APP-31", "APP-32"]
        config = ReleaseOrchestatorInit(
            pr_processor=PRProcessor(commits=commits),
            jira_service=jira,
            current_tag="v2.17.215",
            **self.dependencies,
        )

        def verify_jira_finished(**kwargs):
            self.assertEqual(len(jira.updated_issues), 8)

        self.confluence.update_confluence_page_content.side_effect = verify_jira_finished
        ReleaseOrchestrator(config).execute()

        self.confluence.update_confluence_page_content.assert_called_once()
        self.assertEqual(jira.requested_epics, ["APP-30"])
        self.assertEqual(
            jira.updated_issues,
            [
                ("CPES-2764", "v2.17.215"),
                ("CPES-2759", "v2.17.215"),
                ("CPES-2758", "v2.17.215"),
                ("CPES-2760", "v2.17.215"),
                ("APP-31", "v2.17.215"),
                ("APP-32", "v2.17.215"),
                ("APP-30", "v2.17.215"),
                ("VP-1200", "v2.17.215"),
            ],
        )

    def test_empty_commits_do_not_call_jira(self):
        jira = FakeJira()
        config = ReleaseOrchestatorInit(
            pr_processor=PRProcessor(commits=[]),
            jira_service=jira,
            current_tag="v2.17.215",
            **self.dependencies,
        )

        ReleaseOrchestrator(config).execute()

        self.assertEqual(jira.updated_issues, [])
        self.assertEqual(jira.requested_epics, [])

    def test_epic_without_children_still_updates_the_epic(self):
        jira = FakeJira()
        jira.epic_children["APP-30"] = []
        commits = ["abc123 Merge pull request #1 from team/epic/APP-30-title"]
        config = ReleaseOrchestatorInit(
            pr_processor=PRProcessor(commits=commits),
            jira_service=jira,
            current_tag="v2.17.215",
            **self.dependencies,
        )

        ReleaseOrchestrator(config).execute()

        self.assertEqual(jira.requested_epics, ["APP-30"])
        self.assertEqual(jira.updated_issues, [("APP-30", "v2.17.215")])

    def test_malformed_commit_fails_before_any_jira_update(self):
        jira = FakeJira()
        commits = [
            "abc123 Merge pull request #1 from team/feature/APP-10-title",
            "not a merge commit",
        ]
        config = ReleaseOrchestatorInit(
            pr_processor=PRProcessor(commits=commits),
            jira_service=jira,
            current_tag="v2.17.215",
            **self.dependencies,
        )

        with self.assertRaisesRegex(ValueError, "commit"):
            ReleaseOrchestrator(config).execute()

        self.assertEqual(jira.updated_issues, [])

    def test_jira_failure_is_not_hidden(self):
        class FailingJira(FakeJira):
            def update_issue_fix_version(self, issue_id, version_name):
                raise RuntimeError("Jira unavailable")

        commits = ["abc123 Merge pull request #1 from team/feature/APP-10-title"]
        config = ReleaseOrchestatorInit(
            pr_processor=PRProcessor(commits=commits),
            jira_service=FailingJira(),
            current_tag="v2.17.215",
            **self.dependencies,
        )

        with self.assertRaisesRegex(RuntimeError, "Jira unavailable"):
            ReleaseOrchestrator(config).execute()
        self.confluence.update_confluence_page_content.assert_not_called()

    def test_creates_missing_version_once_and_skips_duplicate_or_already_updated_issues(self):
        jira = FakeJira()
        jira.project_version_available = False
        jira.issue_versions.add(("APP-20", "v1"))
        config = ReleaseOrchestatorInit(
            pr_processor=PRProcessor(commits=[
                "abc123 Merge pull request #1 from team/feature/APP-10/first",
                "abc124 Merge pull request #2 from team/feature/APP-10/second",
                "abc125 Merge pull request #3 from team/fix/APP-20/fix",
                "abc126 Merge pull request #4 from team/fix/APP-30/fix",
            ]),
            jira_service=jira,
            current_tag="v1",
            **self.dependencies,
        )

        ReleaseOrchestrator(config).execute()

        self.assertEqual(jira.created_versions, [(10001, "v1")])
        self.assertEqual(jira.updated_issues, [("APP-10", "v1"), ("APP-30", "v1")])
        self.confluence.update_confluence_page_content.assert_called_once()

    def test_mixed_projects_each_get_their_own_version_once(self):
        jira = FakeJira()
        jira.project_version_available = False
        jira.epic_children["CPES-30"] = ["VP-20", "CPES-10"]
        config = ReleaseOrchestatorInit(
            pr_processor=PRProcessor(commits=[
                "abc123 Merge pull request #1 from team/feature/CPES-10/first",
                "abc124 Merge pull request #2 from team/epic/CPES-30/release",
                "abc125 Merge pull request #3 from team/fix/VP-20/fix",
            ]),
            jira_service=jira,
            current_tag="Polaris-v1",
            **self.dependencies,
        )

        ReleaseOrchestrator(config).execute()

        self.assertEqual(jira.checked_projects, [(11639, "Polaris-v1"), (10002, "Polaris-v1")])
        self.assertEqual(jira.created_versions, jira.checked_projects)
        self.assertEqual(jira.updated_issues, [
            ("CPES-10", "Polaris-v1"), ("CPES-30", "Polaris-v1"), ("VP-20", "Polaris-v1"),
        ])
        self.confluence.update_confluence_page_content.assert_called_once()

    def test_unconfigured_epic_child_project_stops_all_writes(self):
        jira = FakeJira()
        jira.epic_children["CPES-30"] = ["CPES-10", "VP-20"]
        self.dependencies["release_profile"] = PolarisReleaseProfile()
        config = ReleaseOrchestatorInit(
            pr_processor=PRProcessor(commits=[
                "abc123 Merge pull request #1 from team/epic/CPES-30/release",
            ]),
            jira_service=jira,
            current_tag="Polaris-v1",
            **self.dependencies,
        )

        with self.assertRaisesRegex(KeyError, "VP"):
            ReleaseOrchestrator(config).execute()

        self.assertEqual(jira.checked_projects, [])
        self.assertEqual(jira.created_versions, [])
        self.assertEqual(jira.updated_issues, [])
        self.confluence.update_confluence_page_content.assert_not_called()

    def test_jira_lookup_or_creation_failure_prevents_confluence_update(self):
        for operation in (
            "get_epic_issues", "check_jira_project_fix_version",
            "check_jira_issue_fix_version", "create_jira_fix_version",
        ):
            with self.subTest(operation=operation):
                jira = FakeJira()
                jira.project_version_available = False
                jira.epic_children["APP-30"] = ["APP-31"]
                error = RuntimeError(f"{operation} failed")
                setattr(jira, operation, Mock(side_effect=error))
                config = ReleaseOrchestatorInit(
                    pr_processor=PRProcessor(commits=[
                        "abc123 Merge pull request #1 from team/epic/APP-30/release",
                    ]),
                    jira_service=jira,
                    current_tag="v1",
                    **self.dependencies,
                )

                with self.assertRaises(RuntimeError) as caught:
                    ReleaseOrchestrator(config).execute()

                self.assertIs(caught.exception, error)
                self.assertEqual(jira.updated_issues, [])
                self.confluence.update_confluence_page_content.assert_not_called()

    def test_unsuccessful_version_creation_prevents_issue_and_confluence_updates(self):
        jira = FakeJira()
        jira.project_version_available = False
        jira.create_jira_fix_version = Mock(return_value=False)
        config = ReleaseOrchestatorInit(
            pr_processor=PRProcessor(commits=[
                "abc123 Merge pull request #1 from team/feature/APP-10/release",
            ]),
            jira_service=jira,
            current_tag="v1",
            **self.dependencies,
        )

        with self.assertRaisesRegex(RuntimeError, "Failed to create fix version"):
            ReleaseOrchestrator(config).execute()

        self.assertEqual(jira.updated_issues, [])
        self.confluence.update_confluence_page_content.assert_not_called()
