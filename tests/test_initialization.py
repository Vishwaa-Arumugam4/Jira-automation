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
from infra_layer.adapters.atlassian.auth import AuthUtils
from app.release_orchestrator import main
from app.constants import POLARIS_RELEASE_PAGE_PARENT_ID, DEFAULT_POLARIS_PAGE_TITLE
from app.release_notes_builder.notes_builder import ReleaseNotesBuilder
from app.validation import InputValidationError
from infra_layer.adapters.atlassian.utils import ConfluenceUtils


class InitializationTests(unittest.TestCase):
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
            status = main([], "v1")

        self.assertEqual(status, 0)
        service.get_child_page.assert_called_once_with(POLARIS_RELEASE_PAGE_PARENT_ID)
        service.get_page_atlas_doc_format_content.assert_called_once_with("102")
        builder.assert_called_once_with(source_adf=expected)
        config = orchestrator.call_args.args[0]
        self.assertIs(config.confluence_service, service)
        self.assertIsInstance(config.notes_builder, ReleaseNotesBuilder)
        self.assertEqual(config.notes_builder._source_adf_json, expected)
        self.assertEqual(config.notes_builder._source_adf_json["type"], "doc")
        self.assertIsInstance(config.notes_builder._source_adf_json["content"], list)
        orchestrator.return_value.execute.assert_called_once_with()

    @patch("infra_layer.adapters.atlassian.auth.requests.post")
    def test_invalid_credentials_fail_before_authentication_without_echoing_values(self, post):
        for field in ("client_id", "client_secret"):
            for value in (None, 1, "", " ", "private-value\n", " private-value"):
                with self.subTest(field=field, value=value):
                    credentials = {"client_id": "client", "client_secret": "secret"}
                    credentials[field] = value
                    with self.assertRaisesRegex(ValueError, field) as caught:
                        JiraClient(**credentials)
                    self.assertNotIn("private-value", str(caught.exception))
        post.assert_not_called()

    def test_invalid_tokens_cannot_be_used_in_headers(self):
        for token in (None, 1, "", " ", "token\r\nInjected: value"):
            with self.subTest(token=token):
                with self.assertRaisesRegex(ValueError, "access_token"):
                    AuthUtils().get_auth_headers(token)

    def test_orchestrator_can_run_as_package_module(self):
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                """
import runpy
from unittest.mock import call, patch

with patch("requests.sessions.Session.request", side_effect=AssertionError("Unexpected HTTP request")):
    with patch("infra_layer.adapters.atlassian.client.JiraClient") as client_class:
        with patch("infra_layer.adapters.atlassian.jira.JiraAadpter") as adapter_class:
            try:
                runpy.run_module("app.release_orchestrator", run_name="__main__")
            except SystemExit as exit:
                assert exit.code == 0

client_class.assert_called_once_with()
adapter = adapter_class.return_value
assert adapter.update_issue_fix_version.call_args_list == [
    call("CPES-2764", "v2.1.1"),
    call("CPES-2759", "v2.1.1"),
    call("CPES-2758", "v2.1.1"),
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
            ([valid], None, "current_tag"),
            ([valid], "", "current_tag"),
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
                        main([], "v1")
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
                    issue_id="APP-10", version_name="Release 1",
                )
            return request.return_value

        request.side_effect = verify_jira_update
        source_adf = ConfluenceUtils().get_upcoming_release_template()
        source_adf["content"].append({
            "type": "paragraph", "content": [{"type": "text", "text": "Live page note"}],
        })
        request.return_value.json.side_effect = [
            {"results": [{"id": "102", "title": DEFAULT_POLARIS_PAGE_TITLE}]},
            {"body": {"atlas_doc_format": {"value": json.dumps(source_adf)}}},
            {"version": {"number": 7}},
        ]
        output = io.StringIO()
        error_output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(error_output):
            status = main(
                ["abc123 Merge pull request #1 from team/feature/APP-10"],
                "Release 1",
            )
        self.assertEqual(status, 0)
        self.assertEqual(error_output.getvalue(), "")
        updates = [
            call for call in request.call_args_list if call.kwargs["method"] == "PUT"
        ]
        self.assertEqual(len(updates), 1)
        payload = updates[0].kwargs["json"]
        self.assertEqual(payload["version"]["number"], 8)
        result = json.loads(payload["body"]["value"])
        table = next(
            node for node in result["content"]
            if node.get("attrs", {}).get("localId") == "change-rows-id"
        )
        self.assertEqual(len(table["content"]), 2)
        self.assertEqual(
            table["content"][1]["content"][1]["content"][0]["content"][0]["text"],
            "APP-10",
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
            issue_id="APP-10", version_name="Release 1",
        )

    def test_module_exits_nonzero_with_original_traceback_for_bad_credentials(self):
        result = subprocess.run(
            [
                sys.executable, "-B", "-c",
                """
import runpy
from unittest.mock import patch
from app.validation import InputValidationError

with patch("infra_layer.adapters.atlassian.client.JiraClient",
           side_effect=InputValidationError("client_secret must be a non-empty string.")):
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
            "InputValidationError: client_secret must be a non-empty string.",
            result.stderr,
        )
        self.assertIn("Traceback (most recent call last)", result.stderr)
        self.assertEqual(result.stdout, "")

