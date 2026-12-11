"""Check initialization and command-line wiring without real authentication."""

import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import requests

from infra_layer.adapters.atlassian.client import JiraClient
from app.release_orchestrator import main
from app.create_release_page import main as create_release_page
from app.models.release_profile import PolarisReleaseProfile, PartnerAPIReleaseProfile, TransformersReleaseProfile
from app.constants import POLARIS_RELEASE_PAGE_PARENT_ID, DEFAULT_POLARIS_PAGE_TITLE
from app.release_notes_builder.notes_builder import ReleaseNotesBuilder
from app.validation import InputValidationError
from infra_layer.adapters.atlassian.utils import ConfluenceUtils


class InitializationTests(unittest.TestCase):
    def test_profiles_select_the_same_title_for_creation_and_release_updates(self):
        for tag, profile_class in (
            ("Polaris-v1", PolarisReleaseProfile),
            ("PAPI-v1", PartnerAPIReleaseProfile),
            ("Transformers-v1", TransformersReleaseProfile),
        ):
            with self.subTest(tag=tag), patch(
                "app.create_release_page.ConfluenceClient"
            ), patch(
                "app.release_orchestrator.ConfluenceClient"
            ), patch(
                "app.release_orchestrator.JiraClient"
            ), patch(
                "app.release_orchestrator.JiraAadpter"
            ) as jira, patch(
                "infra_layer.adapters.atlassian.api_client.requests.request"
            ) as request:
                profile = profile_class()
                source_adf = ConfluenceUtils().get_upcoming_release_template()
                request.return_value.json.side_effect = [
                    {"id": "102"},
                    {"results": [{"id": "102", "title": profile.confluence_page_name}]},
                    {"body": {"atlas_doc_format": {"value": json.dumps(source_adf)}}},
                    {"version": {"number": 7}},
                ]
                jira.return_value.check_jira_issue_fix_version.return_value = False
                jira.return_value.check_jira_project_fix_version.return_value = True

                with redirect_stdout(io.StringIO()):
                    self.assertEqual(create_release_page(tag), 0)
                    self.assertEqual(main(
                        ["abc123 Merge pull request #1 from team/feature/CPES-10"],
                        tag,
                    ), 0)

                self.assertEqual(
                    [item.kwargs["method"] for item in request.call_args_list],
                    ["POST", "GET", "GET", "GET", "PUT"],
                )
                created_payload = request.call_args_list[0].kwargs["json"]
                updated_payload = request.call_args_list[-1].kwargs["json"]
                self.assertEqual(created_payload["title"], profile.confluence_page_name)
                self.assertEqual(updated_payload["title"], profile.confluence_page_name)
                self.assertEqual(
                    json.loads(created_payload["body"]["value"]), source_adf
                )
                jira.return_value.check_jira_project_fix_version.assert_called_once_with(
                    project_id=11639, version_name=tag,
                )

    @patch("app.create_release_page.ConfluenceClient")
    @patch("app.release_orchestrator.ConfluenceClient")
    @patch("app.release_orchestrator.JiraClient")
    def test_invalid_profile_routing_fails_before_authentication(
        self, jira, confluence, creation_client
    ):
        for commits, tag, error_type in (
            ([], "Unknown-v1", InputValidationError),
            ([], "Polaris", InputValidationError),
            (["abc123 Merge pull request #1 from team/feature/VP-10"], "Polaris-v1", KeyError),
            (["abc123 Merge pull request #1 from team/feature/VP-10"], "PAPI-v1", InputValidationError),
        ):
            with self.subTest(tag=tag, commits=commits):
                with self.assertRaises(error_type):
                    main(commits, tag)
        with self.assertRaises(InputValidationError):
            create_release_page("Unknown-v1")
        jira.assert_not_called()
        confluence.assert_not_called()
        creation_client.assert_not_called()

    @patch("app.release_orchestrator.ConfluenceAdapter")
    @patch("app.release_orchestrator.ReleaseOrchestrator")
    @patch("app.release_orchestrator.ConfluenceClient")
    @patch("app.release_orchestrator.JiraClient")
    def test_fetched_release_adf_is_passed_to_notes_builder(
        self, jira_client, confluence_client, orchestrator, confluence_adapter
    ):
        expected = {
            "type": "doc", "version": 1,
            "content": [{"type": "paragraph", "content": [
                {"type": "text", "text": "Existing release page content"},
            ]}],
        }
        service = confluence_adapter.return_value
        service.get_child_page.return_value = "102"
        service.get_page_atlas_doc_format_content.return_value = expected

        with patch(
            "app.release_orchestrator.ReleaseNotesBuilder", wraps=ReleaseNotesBuilder
        ) as builder:
            status = main([], "Polaris-v1")

        self.assertEqual(status, 0)
        service.get_child_page.assert_called_once_with(
            POLARIS_RELEASE_PAGE_PARENT_ID,
            page_title=PolarisReleaseProfile().confluence_page_name,
        )
        service.get_page_atlas_doc_format_content.assert_called_once_with("102")
        builder.assert_called_once_with(source_adf=expected)
        config = orchestrator.call_args.args[0]
        self.assertIs(config.confluence_service, service)
        self.assertIsInstance(config.release_profile, PolarisReleaseProfile)
        self.assertIsInstance(config.notes_builder, ReleaseNotesBuilder)
        self.assertEqual(config.notes_builder._source_adf_json, expected)
        self.assertEqual(config.notes_builder._source_adf_json["type"], "doc")
        self.assertIsInstance(config.notes_builder._source_adf_json["content"], list)
        orchestrator.return_value.execute.assert_called_once_with()

    @patch("infra_layer.adapters.atlassian.auth.requests.post")
    def test_credentials_are_sent_without_local_text_validation(self, post):
        error = requests.HTTPError("Unauthorized")
        post.return_value.raise_for_status.side_effect = error

        with self.assertRaises(requests.HTTPError) as caught:
            JiraClient(client_id="", client_secret=" ")

        self.assertIs(caught.exception, error)
        post.assert_called_once()
        self.assertEqual(post.call_args.kwargs["auth"], ("", " "))
        post.return_value.json.assert_not_called()

    def test_orchestrator_can_run_as_package_module(self):
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                """
import runpy
from unittest.mock import call, patch
from infra_layer.adapters.atlassian.utils import ConfluenceUtils

with patch("requests.sessions.Session.request", side_effect=AssertionError("Unexpected HTTP request")), patch("infra_layer.adapters.atlassian.client.ConfluenceClient"), patch("infra_layer.adapters.atlassian.confluence.ConfluenceAdapter") as confluence:
    confluence.return_value.get_page_atlas_doc_format_content.return_value = ConfluenceUtils().get_upcoming_release_template()
    confluence.return_value.get_page_version.return_value = 1
    with patch("infra_layer.adapters.atlassian.client.JiraClient") as client_class:
        with patch("infra_layer.adapters.atlassian.jira.JiraAadpter") as adapter_class:
            adapter_class.return_value.check_jira_issue_fix_version.return_value = False
            try:
                runpy.run_module("app.release_orchestrator", run_name="__main__")
            except SystemExit as exit:
                assert exit.code == 0

client_class.assert_called_once_with()
adapter = adapter_class.return_value
assert adapter.update_issue_fix_version.call_args_list == [
    call(issue_id="CPES-2764", version_name="Polaris-v2.17.211"),
    call(issue_id="CPES-2759", version_name="Polaris-v2.17.211"),
    call(issue_id="CPES-2758", version_name="Polaris-v2.17.211"),
]
""",
            ],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_importing_components_does_not_authenticate(self):
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                """
from unittest.mock import patch
with patch("requests.post", side_effect=AssertionError("Unexpected authentication")):
    import app.version_control.pr_processor
    import app.release_orchestrator
""",
            ],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")

    @patch("infra_layer.adapters.atlassian.auth.requests.post")
    def test_explicit_client_creation_authenticates_and_builds_headers(self, post):
        post.return_value.json.return_value = {"access_token": "test-token"}

        client = JiraClient(client_id="test-client", client_secret="test-secret")

        post.assert_called_once()
        post.return_value.raise_for_status.assert_called_once()
        self.assertEqual(client.headers["Authorization"], "Bearer test-token")
        self.assertEqual(post.call_args.kwargs["timeout"], 60)

    @patch("infra_layer.adapters.atlassian.auth.requests.post")
    def test_authentication_failure_is_not_hidden(self, post):
        post.return_value.raise_for_status.side_effect = requests.HTTPError("Unauthorized")

        with self.assertRaisesRegex(requests.HTTPError, "Unauthorized"):
            JiraClient(client_id="test-client", client_secret="test-secret")

        post.return_value.json.assert_not_called()


class CommandLineValidationTests(unittest.TestCase):
    @patch("app.release_orchestrator.JiraClient")
    def test_bad_input_raises_before_authentication(self, client):
        valid = "abc123 Merge pull request #1 from team/feature/APP-10"
        cases = [
            (None, "v1", "commits"),
            ([valid, None], "v1", "commit 2"),
            ([valid, "invalid"], "v1", "commit 2"),
            ([valid], "", "release tag"),
        ]
        for commits, tag, expected in cases:
            with self.subTest(commits=commits, tag=tag):
                error_output = io.StringIO()
                output = io.StringIO()
                with redirect_stderr(error_output), redirect_stdout(output):
                    with self.assertRaisesRegex(InputValidationError, expected):
                        main(commits, tag)
                self.assertEqual(error_output.getvalue(), "")
                self.assertEqual(output.getvalue(), "")
        client.assert_not_called()

    @patch("app.release_orchestrator.JiraClient")
    def test_request_failures_propagate_unchanged(self, client):
        errors = [
            requests.Timeout("Read timed out after 60 seconds"),
            requests.ConnectionError("Connection refused"),
            requests.RequestException("Request failed"),
        ]
        for status in (400, 401, 403, 404, 429, 503):
            response = requests.Response()
            response.status_code = status
            errors.append(requests.HTTPError(f"HTTP {status}: API error details", response=response))

        for error in errors:
            with self.subTest(error=error):
                client.side_effect = error
                output = io.StringIO()
                with redirect_stderr(output):
                    with self.assertRaises(type(error)) as caught:
                        main([], "Polaris-v1")
                self.assertIs(caught.exception, error)
                self.assertEqual(output.getvalue(), "")

    @patch("infra_layer.adapters.atlassian.api_client.requests.request")
    @patch("app.release_orchestrator.ConfluenceClient")
    @patch("app.release_orchestrator.JiraClient")
    @patch("app.release_orchestrator.JiraAadpter")
    def test_valid_input_updates_jira_before_publishing_confluence(
        self, adapter, client, confluence_client, request
    ):
        adapter.return_value.check_jira_project_fix_version.return_value = True
        adapter.return_value.check_jira_issue_fix_version.return_value = False
        def verify_jira_update(**kwargs):
            if kwargs["method"] == "PUT":
                adapter.return_value.update_issue_fix_version.assert_called_once_with(
                    issue_id="CPES-10", version_name="Polaris-v1",
                )
            return request.return_value

        request.side_effect = verify_jira_update
        source_adf = ConfluenceUtils().get_upcoming_release_template()
        source_adf["content"].append({
            "type": "paragraph", "content": [{"type": "text", "text": "Live page note"}],
        })
        request.return_value.json.side_effect = [
            {"results": [{"id": "102", "title": PolarisReleaseProfile().confluence_page_name}]},
            {"body": {"atlas_doc_format": {"value": json.dumps(source_adf)}}},
            {"version": {"number": 7}},
        ]
        output = io.StringIO()
        error_output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(error_output):
            status = main(
                ["abc123 Merge pull request #1 from team/feature/CPES-10"],
                "Polaris-v1",
            )
        self.assertEqual(status, 0)
        self.assertEqual(error_output.getvalue(), "")
        updates = [
            call for call in request.call_args_list if call.kwargs["method"] == "PUT"
        ]
        self.assertEqual(len(updates), 1)
        payload = updates[0].kwargs["json"]
        self.assertEqual(payload["title"], PolarisReleaseProfile().confluence_page_name)
        self.assertEqual(payload["version"]["number"], 8)
        result = json.loads(payload["body"]["value"])
        table = next(
            node for node in result["content"]
            if node.get("attrs", {}).get("localId") == "change-rows-id"
        )
        self.assertEqual(len(table["content"]), 2)
        self.assertEqual(
            table["content"][1]["content"][1]["content"][0]["content"][0]["text"],
            "CPES-10",
        )
        self.assertEqual(result["content"][-1], source_adf["content"][-1])
        dropdowns = [node for node in result["content"] if node["type"] == "expand"]
        self.assertEqual(len(dropdowns), 1)
        audit_link = table["content"][1]["content"][5]["content"][0]["content"][0]
        section = next(node for node in dropdowns[0]["content"] if node["type"] == "heading")
        self.assertEqual(
            audit_link["marks"][0]["attrs"]["href"],
            f'#{section["attrs"]["localId"]}',
        )
        self.assertEqual(
            [call.kwargs["method"] for call in request.call_args_list],
            ["GET", "GET", "GET", "PUT"],
        )
        adapter.return_value.get_epic_issues.assert_not_called()
        adapter.return_value.update_issue_fix_version.assert_called_once_with(
            issue_id="CPES-10", version_name="Polaris-v1",
        )

    def test_module_exits_nonzero_with_original_traceback_for_authentication_failure(self):
        result = subprocess.run(
            [
                sys.executable, "-B", "-c",
                """
import runpy
from unittest.mock import patch
from requests import HTTPError

with patch("infra_layer.adapters.atlassian.client.JiraClient",
           side_effect=HTTPError("Unauthorized")):
    runpy.run_module("app.release_orchestrator", run_name="__main__")
""",
            ],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(
            "requests.exceptions.HTTPError: Unauthorized",
            result.stderr,
        )
        self.assertIn("Traceback (most recent call last)", result.stderr)
        self.assertEqual(result.stdout, "")

