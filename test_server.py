import json
import os
import unittest
from unittest.mock import patch

import httpx
from pydantic import HttpUrl

from server import DEFAULT_MODEL, Calendar, Restaurant, Summary, TabGroup


class OpenAIRequestTest(unittest.IsolatedAsyncioTestCase):
    @patch.dict(os.environ, OPENAI_API_KEY="test", OPENAI_BASE_URL="https://api.openai.com/v1")
    async def test_structured_outputs_use_responses_api(self):
        url = HttpUrl("https://example.org")
        cases = [
            (Summary, (url, "Lunch at noon"), {"title": "Lunch", "summary": "At noon"}),
            (Calendar, (url, "Lunch at noon"), {
                "title": "Lunch", "start": "2026-05-01T12:00", "end": "2026-05-01T13:00",
                "location": "NY", "details": "Meet for lunch",
            }),
            (Restaurant, (url, "Pizza in NY"), {
                "response": [{"name": "Pizza", "location": "NY", "type": "Restaurant"}],
            }),
            (TabGroup, ([{"tabId": 1}, {"tabId": 2}],), {
                "response": [{"group": "food", "tabIds": [1, 2]}],
            }),
        ]

        for schema, args, output in cases:
            with self.subTest(schema=schema.__name__):
                requests = []

                async def respond(transport, request):
                    requests.append(request)
                    body = json.loads(request.content)
                    return httpx.Response(200, json={
                        "id": "resp_test",
                        "object": "response",
                        "created_at": 1,
                        "status": "completed",
                        "model": body["model"],
                        "output": [
                            {"id": "rs_1", "type": "reasoning", "summary": []},
                            {
                                "id": "fc_1",
                                "call_id": "call_1",
                                "type": "function_call",
                                "name": body["tools"][0]["name"],
                                "arguments": json.dumps(output),
                            },
                        ],
                    })

                with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", respond):
                    result = await schema.from_llm(*args)

                self.assertEqual(len(requests), 1)
                self.assertEqual(requests[0].url.path, "/v1/responses")
                body = json.loads(requests[0].content)
                self.assertEqual(body["model"], DEFAULT_MODEL)
                self.assertEqual(body["tools"][0]["type"], "function")
                self.assertIs(body["store"], False)
                for field in ("n", "reasoning_effort", "reasoning"):
                    self.assertNotIn(field, body)
                if "response" in output:
                    self.assertEqual(result.output, [schema(**item) for item in output["response"]])
                else:
                    self.assertEqual(result.output, schema(**output))

    @unittest.skipUnless(os.getenv("RUN_LIVE_OPENAI") == "1", "Opt-in live OpenAI request")
    async def test_live_summary(self):
        result = await Summary.from_llm(HttpUrl("https://example.org"), "Lunch is at noon.")
        self.assertTrue(result.output.title.strip())
        self.assertTrue(result.output.summary.strip())
