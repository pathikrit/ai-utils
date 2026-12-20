import json
import os
import unittest
from unittest.mock import patch

import httpx
from pydantic import HttpUrl

from server import DEFAULT_MODEL, Summary


class OpenAIRequestTest(unittest.IsolatedAsyncioTestCase):
    @patch.dict(os.environ, OPENAI_API_KEY="test")
    async def test_summary_uses_astra_compatible_function_tools(self):
        requests = []

        async def respond(transport, request):
            body = json.loads(request.content)
            requests.append(body)
            tool_call = {
                "id": "call_1",
                "type": "function",
                "function": {
                    "name": body["tools"][0]["function"]["name"],
                    "arguments": json.dumps({"title": "Lunch", "summary": "At noon"}),
                },
            }
            return httpx.Response(200, json={
                "id": "chatcmpl-test",
                "object": "chat.completion",
                "created": 1,
                "model": body["model"],
                "choices": [{
                    "index": 0,
                    "finish_reason": "tool_calls",
                    "message": {"role": "assistant", "tool_calls": [tool_call]},
                }],
            })

        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", respond):
            result = await Summary.from_llm(HttpUrl("https://example.org"), "Lunch at noon")

        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]["model"], DEFAULT_MODEL)
        self.assertNotIn("n", requests[0])
        self.assertEqual(requests[0]["tools"][0]["type"], "function")
        self.assertEqual(requests[0].get("reasoning_effort"), "none")
        self.assertEqual(result.output.title, "Lunch")
