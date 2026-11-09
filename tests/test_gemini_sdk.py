"""Runs the real google-genai SDK against a local stand-in for the Gemini API.

The other tests replace the SDK with a fake. This one checks the actual request
the SDK sends (endpoint, API key, conversation roles, instructions) and that
the reply is read correctly. No real key or network access is needed.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from backend import ai


@pytest.fixture
def stand_in_gemini(monkeypatch):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append({"path": self.path, "key": self.headers.get("x-goog-api-key"),
                             "body": body})
            out = json.dumps({"candidates": [{"content": {
                "role": "model", "parts": [{"text": "Stand-in reply"}]}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    yield requests
    server.shutdown()


def test_real_sdk_request_and_reply(stand_in_gemini):
    messages = [{"role": "user", "content": "Am I on track?"},
                {"role": "assistant", "content": "Not yet."},
                {"role": "user", "content": "What should I change first?"}]
    reply = ai.chat_reply(messages, {"current_age": 30}, {"final_balance": 1, "yearly": []},
                          premium=True)
    assert reply == {"reply": "Stand-in reply", "source": "gemini", "notice": None}

    sent = stand_in_gemini[0]
    assert sent["path"].endswith(f"models/{ai.DEFAULT_MODEL}:generateContent")
    assert sent["key"] == "test-key"
    assert [c["role"] for c in sent["body"]["contents"]] == ["user", "model", "user"]
    assert "RetireWise assistant" in json.dumps(sent["body"]["systemInstruction"])
