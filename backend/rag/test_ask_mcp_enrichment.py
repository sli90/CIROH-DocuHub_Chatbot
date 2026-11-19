import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from backend.rag import ask


def response(text, output=None):
    return SimpleNamespace(
        output_text=text,
        output=output or [],
        usage=SimpleNamespace(input_tokens=20, output_tokens=10),
    )


class FakeResponses:
    def __init__(self, result):
        self.result = result
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.result


class MCPEnrichmentTests(unittest.TestCase):
    def test_non_repository_sources_keep_original_answer_call(self):
        fake_responses = FakeResponses(response("Stored CIROH answer."))
        fake_client = SimpleNamespace(responses=fake_responses)
        sources = [
            {
                "id": 1,
                "title": "CIROH publication",
                "url": "https://hub.ciroh.org/publications/example",
                "type": "Publication",
            }
        ]

        with patch.object(ask, "client", fake_client):
            answer, metadata = ask.get_rag_answer(
                "What does this publication conclude?",
                ["Publication context"],
                sources=sources,
            )

        self.assertEqual("Stored CIROH answer.", answer)
        self.assertEqual("not_applicable", metadata["status"])
        self.assertEqual([], metadata["repository_candidates"])
        self.assertNotIn("tools", fake_responses.calls[0])

    def test_repository_source_adds_both_mcps_to_same_answer_call(self):
        output = [
            SimpleNamespace(
                type="mcp_call",
                server_label=ask.GITHUB_SERVER_LABEL,
                output=(
                    "https://github.com/CIROH-UA/nwmurl/blob/main/"
                    "src/nwmurl/urls.py"
                ),
            ),
            SimpleNamespace(
                type="mcp_call",
                server_label=ask.CONTEXT7_SERVER_LABEL,
                output="Library documentation evidence",
            ),
        ]
        fake_responses = FakeResponses(response("Combined answer.", output))
        fake_client = SimpleNamespace(responses=fake_responses)
        sources = [
            {
                "id": 2,
                "title": "GitHub repositories > nwmurl > README",
                "url": "https://github.com/CIROH-UA/nwmurl/blob/main/README.md",
                "type": "GitHub Repository",
            }
        ]
        environment = {
            "GITHUB_MCP_TOKEN": "github_pat_test",
            "CONTEXT7_API_KEY": "context7_test",
            "GITHUB_MCP_ALLOWED_REPOSITORIES": "",
            "GITHUB_MCP_ALLOWED_ORGANIZATIONS": "CIROH-UA",
        }

        with patch.dict(os.environ, environment, clear=False), patch.object(
            ask, "client", fake_client
        ):
            answer, metadata = ask.get_rag_answer(
                "Where are NWM URLs constructed?",
                ["Repository documentation context"],
                sources=sources,
            )

        self.assertEqual("Combined answer.", answer)
        self.assertEqual(1, len(fake_responses.calls))
        request = fake_responses.calls[0]
        self.assertEqual(
            [ask.GITHUB_SERVER_LABEL, ask.CONTEXT7_SERVER_LABEL],
            [tool["server_label"] for tool in request["tools"]],
        )
        self.assertEqual("auto", request["tool_choice"])
        self.assertIn("CIROH-UA/nwmurl", request["input"][0]["content"])
        self.assertEqual("used", metadata["status"])
        self.assertEqual(["CIROH-UA/nwmurl"], metadata["repository_candidates"])
        self.assertEqual(1, metadata["github_mcp_calls"])
        self.assertEqual(1, metadata["context7_mcp_calls"])

    def test_repository_outside_configured_org_is_not_exposed(self):
        sources = [
            {
                "id": 3,
                "title": "Unrelated repository",
                "url": "https://github.com/example/other/blob/main/README.md",
                "type": "GitHub Repository",
            }
        ]
        environment = {
            "GITHUB_MCP_ALLOWED_REPOSITORIES": "",
            "GITHUB_MCP_ALLOWED_ORGANIZATIONS": "CIROH-UA",
        }
        with patch.dict(os.environ, environment, clear=False):
            candidates = ask._repository_candidates("Explain this repo", sources)

        self.assertEqual([], candidates)


if __name__ == "__main__":
    unittest.main()
