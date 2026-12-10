"""Verify release-page reads without authenticating or sending HTTP requests."""

import json
import unittest
from unittest.mock import Mock, call

from app.constants import CONFLUENCE_BASE, DEFAULT_POLARIS_PAGE_TITLE
from app.validation import InputValidationError
from infra_layer.adapters.atlassian.confluence import ConfluenceAdapter
from infra_layer.adapters.atlassian.utils import ConfluenceUtils


class ConfluenceAdapterTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.get_headers.return_value = {"Authorization": "Bearer test-token"}
        self.api = Mock()
        self.adapter = ConfluenceAdapter(self.client, ConfluenceUtils(), self.api)

    def test_selects_release_child_and_returns_its_decoded_adf(self):
        children = Mock()
        children.json.return_value = {"results": [
            {"id": "101", "title": "Another release"},
            {"id": "102", "title": DEFAULT_POLARIS_PAGE_TITLE},
        ]}
        page = Mock()
        adf = {"type": "doc", "version": 1, "content": []}
        page.json.return_value = {
            "body": {"atlas_doc_format": {"value": json.dumps(adf)}},
        }
        self.api.request.side_effect = [children, page]

        page_id = self.adapter.get_child_page("100")
        result = self.adapter.get_page_atlas_doc_format_content(page_id)

        self.assertEqual(page_id, "102")
        self.assertEqual(result, adf)
        self.assertEqual(self.api.request.call_args_list, [
            call(
                method="GET", url=f"{CONFLUENCE_BASE}/pages/100/children",
                headers=self.client.get_headers.return_value,
            ),
            call(
                method="GET",
                url=f"{CONFLUENCE_BASE}/pages/102?body-format=atlas_doc_format",
                headers=self.client.get_headers.return_value,
            ),
        ])

    def test_missing_release_child_raises_an_actionable_error(self):
        self.api.request.return_value.json.return_value = {
            "results": [{"id": "101", "title": "Another release"}],
        }

        with self.assertRaisesRegex(InputValidationError, DEFAULT_POLARIS_PAGE_TITLE):
            self.adapter.get_child_page("100")

    def test_invalid_adf_json_is_not_hidden(self):
        self.api.request.return_value.json.return_value = {
            "body": {"atlas_doc_format": {"value": "invalid JSON"}},
        }

        with self.assertRaises(json.JSONDecodeError):
            self.adapter.get_page_atlas_doc_format_content("102")
