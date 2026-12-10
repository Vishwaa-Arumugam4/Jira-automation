"""Verify Jira update responses without sending HTTP requests."""

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

import requests

from app.constants import JIRA_BASE
from infra_layer.adapters.atlassian.api_client import ApiClient
from infra_layer.adapters.atlassian.jira import JiraAadpter
from infra_layer.adapters.atlassian.utils import JiraUtils


class ApiClientTests(unittest.TestCase):
    @patch("infra_layer.adapters.atlassian.api_client.requests.request")
    def test_returns_response_without_decoding_empty_json(self, request):
        response = request.return_value
        response.status_code = 204
        response.json.side_effect = ValueError("No JSON in a 204 response")

        result = ApiClient().request(
            method="PUT",
            url="https://example.test/issues/APP-10",
            headers={"Accept": "application/json"},
            payload={"update": {"fixVersions": [{"add": {"name": "v2.1.1"}}]}},
        )

        self.assertIs(result, response)
        response.raise_for_status.assert_called_once()
        response.json.assert_not_called()
        self.assertEqual(request.call_args.kwargs["timeout"], 60)

    @patch("infra_layer.adapters.atlassian.api_client.requests.request")
    def test_connection_failure_is_not_hidden(self, request):
        error = requests.ConnectionError("Connection unavailable")
        request.side_effect = error

        with self.assertRaises(requests.ConnectionError) as caught:
            ApiClient().request(
                method="GET", url="https://example.test/issues/APP-10", headers={}
            )

        self.assertIs(caught.exception, error)


class JiraAdapterTests(unittest.TestCase):
    @patch("infra_layer.adapters.atlassian.api_client.requests.request")
    def test_issue_put_uses_the_existing_api_base_and_surfaces_failures(self, request):
        adapter = JiraAadpter(jira_client=Mock(), jira_utils=JiraUtils())
        response = request.return_value
        response.status_code = 204
        response.json.side_effect = ValueError("Empty response")

        adapter.update_issue_fix_version("APP-10", "v1")

        self.assertEqual(request.call_args.kwargs["url"], f"{JIRA_BASE.rstrip('/')}/issue/APP-10")
        self.assertEqual(request.call_args.kwargs["method"], "PUT")
        self.assertEqual(request.call_args.kwargs["json"], {
            "update": {"fixVersions": [{"add": {"name": "v1"}}]},
        })
        response.json.assert_not_called()
        response.status_code = 400
        response.text = "Unknown fix version"
        response.raise_for_status.side_effect = requests.HTTPError("Bad request", response=response)
        with self.assertRaisesRegex(requests.HTTPError, "Unknown fix version"):
            adapter.update_issue_fix_version("APP-10", "v1")

    @patch("infra_layer.adapters.atlassian.api_client.requests.request")
    def test_epic_children_are_returned_as_issue_keys_across_pages(self, request):
        first, second = Mock(), Mock()
        first.json.return_value = {
            "issues": [{"key": "APP-31"}], "nextPageToken": "next-page",
        }
        second.json.return_value = {"issues": [{"key": "APP-32"}], "isLast": True}
        request.side_effect = [first, second]
        adapter = JiraAadpter(jira_client=Mock(), jira_utils=JiraUtils())

        self.assertEqual(adapter.get_epic_issues("APP-30"), ["APP-31", "APP-32"])

        self.assertEqual(request.call_count, 2)
        first_call, second_call = request.call_args_list
        self.assertNotIn("nextPageToken", first_call.kwargs["json"])
        self.assertEqual(second_call.kwargs["json"]["nextPageToken"], "next-page")
        self.assertEqual(second_call.kwargs["url"], f"{JIRA_BASE.rstrip('/')}/search/jql")

    @patch("infra_layer.adapters.atlassian.api_client.requests.request")
    def test_invalid_issue_and_epic_ids_fail_before_http(self, request):
        adapter = JiraAadpter(jira_client=Mock(), jira_utils=JiraUtils())
        for issue_id in (None, 1, "", "app-1", "APP-0", "APP-1/path", 'APP-1" OR 1=1'):
            for operation in (
                adapter.get_epic_issues,
                lambda value: adapter.update_issue_fix_version(value, "v1"),
                JiraUtils().get_epic_payload,
            ):
                with self.subTest(issue_id=issue_id, operation=operation):
                    with self.assertRaisesRegex(ValueError, "issue|epic"):
                        operation(issue_id)
        request.assert_not_called()

    @patch("infra_layer.adapters.atlassian.api_client.requests.request")
    def test_invalid_versions_fail_before_lookup(self, request):
        adapter = JiraAadpter(jira_client=Mock(), jira_utils=JiraUtils())
        for version in (None, 1, "", " ", " v1", "v1 ", "v1\n", "v1\x00"):
            with self.subTest(version=version):
                with self.assertRaisesRegex(ValueError, "version_name"):
                    adapter.update_issue_fix_version("APP-10", version)
                with self.assertRaisesRegex(ValueError, "version_name"):
                    JiraUtils().get_issue_update_payload(version)
        request.assert_not_called()

    @patch("infra_layer.adapters.atlassian.api_client.requests.request")
    def test_existing_fix_version_skips_update(self, request):
        client = Mock()
        client.get_headers.return_value = {"Authorization": "Bearer test-token"}
        request.return_value.json.return_value = {
            "fields": {
                "fixVersions": [
                    {"name": "Polaris-v2.17.212"},
                    {"name": "Polaris-v2.17.213"},
                ]
            }
        }
        adapter = JiraAadpter(jira_client=client, jira_utils=JiraUtils())

        adapter.update_issue_fix_version("APP-10", "Polaris-v2.17.213")

        request.assert_called_once_with(
            method="GET",
            url=f"{JIRA_BASE}/rest/api/3/issue/APP-10",
            params={"fields": "fixVersions"},
            headers=client.get_headers.return_value,
            json=None,
            timeout=60,
        )
        request.return_value.raise_for_status.assert_called_once()

    @patch("infra_layer.adapters.atlassian.api_client.requests.request")
    def test_failed_version_lookup_prevents_update(self, request):
        response = request.return_value
        response.status_code = 403
        response.text = '{"errorMessages": ["Issue access denied"]}'
        response.raise_for_status.side_effect = requests.HTTPError(
            "403 Forbidden", response=response
        )
        adapter = JiraAadpter(jira_client=Mock(), jira_utils=JiraUtils())

        with self.assertRaisesRegex(requests.HTTPError, "Issue access denied"):
            adapter.update_issue_fix_version("APP-10", "Polaris-v2.17.213")

        response.json.assert_not_called()
        request.assert_called_once()
        self.assertEqual(request.call_args.kwargs["method"], "GET")

    @patch("infra_layer.adapters.atlassian.api_client.requests.request")
    def test_missing_fix_versions_field_does_not_trigger_update(self, request):
        request.return_value.json.return_value = {"fields": {}}
        adapter = JiraAadpter(jira_client=Mock(), jira_utils=JiraUtils())

        with self.assertRaises(KeyError):
            adapter.update_issue_fix_version("APP-10", "Polaris-v2.17.213")

        request.assert_called_once()
        self.assertEqual(request.call_args.kwargs["method"], "GET")

    @patch("infra_layer.adapters.atlassian.api_client.requests.request")
    def test_update_adds_version_instead_of_replacing_existing_versions(self, request):
        lookup_response = Mock()
        lookup_response.json.return_value = {
            "fields": {"fixVersions": [{"name": "Polaris-v2.17.212"}]}
        }
        request.side_effect = [lookup_response, Mock()]
        adapter = JiraAadpter(jira_client=Mock(), jira_utils=JiraUtils())

        adapter.update_issue_fix_version("APP-10", "Polaris-v2.17.213")

        self.assertEqual(
            [call.kwargs["method"] for call in request.call_args_list],
            ["GET", "PUT"],
        )
        self.assertEqual(
            request.call_args.kwargs["json"],
            {
                "update": {
                    "fixVersions": [
                        {"add": {"name": "Polaris-v2.17.213"}}
                    ]
                }
            },
        )

    @patch("infra_layer.adapters.atlassian.api_client.requests.request")
    def test_successful_update_does_not_parse_empty_body_or_print_headers(self, request):
        lookup_response = Mock()
        lookup_response.json.return_value = {"fields": {"fixVersions": []}}
        client = Mock()
        client.get_headers.return_value = {"Authorization": "Bearer test-token"}
        response = Mock()
        response.status_code = 204
        response.json.side_effect = ValueError("No JSON in a 204 response")
        request.side_effect = [lookup_response, response]
        adapter = JiraAadpter(jira_client=client, jira_utils=JiraUtils())
        output = io.StringIO()

        with redirect_stdout(output):
            adapter.update_issue_fix_version("APP-10", "v2.1.1")

        response.raise_for_status.assert_called_once()
        response.json.assert_not_called()
        self.assertEqual(output.getvalue(), "")

    @patch("infra_layer.adapters.atlassian.api_client.requests.request")
    def test_failed_update_includes_jira_error_body(self, request):
        lookup_response = Mock()
        lookup_response.json.return_value = {"fields": {"fixVersions": []}}
        client = Mock()
        client.get_headers.return_value = {"Authorization": "Bearer test-token"}
        response = Mock()
        response.status_code = 400
        response.text = '{"errors": {"fixVersions": "Unknown version"}}'
        response.raise_for_status.side_effect = requests.HTTPError(
            "400 Bad Request", response=response
        )
        request.side_effect = [lookup_response, response]
        adapter = JiraAadpter(jira_client=client, jira_utils=JiraUtils())

        with self.assertRaisesRegex(requests.HTTPError, "Unknown version") as caught:
            adapter.update_issue_fix_version("APP-10", "v2.1.1")

        self.assertIs(caught.exception.response, response)
        self.assertNotIn("test-token", str(caught.exception))
        response.json.assert_not_called()

    @patch("infra_layer.adapters.atlassian.api_client.requests.request")
    def test_epic_lookup_sends_post_through_api_client(self, request):
        client = Mock()
        client.get_headers.return_value = {"Authorization": "Bearer test-token"}
        utils = JiraUtils()
        adapter = JiraAadpter(jira_client=client, jira_utils=utils)
        request.return_value.json.return_value = {"issues": []}

        self.assertEqual(adapter.get_epic_issues("APP-30"), [])

        request.assert_called_once_with(
            method="POST",
            url=f"{JIRA_BASE.rstrip('/')}/search/jql",
            headers=client.get_headers.return_value,
            json=utils.get_epic_payload("APP-30"),
            params=None,
            timeout=60,
        )
        request.return_value.raise_for_status.assert_called_once()
        request.return_value.json.assert_called_once()
