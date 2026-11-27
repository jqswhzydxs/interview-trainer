"""Offline regression: an unreachable model host must use the configured proxy."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from backend.ai.provider import LLMSettings, OpenAICompatibleProvider


def test_model_request_uses_environment_proxy(monkeypatch):
    received = []

    class Proxy(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            received.append(
                (
                    self.path,
                    json.loads(self.rfile.read(int(self.headers["Content-Length"]))),
                )
            )
            body = json.dumps(
                {"choices": [{"message": {"content": '{"ok":true}'}}]}
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Proxy)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    proxy = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setenv("HTTP_PROXY", proxy)
    monkeypatch.setenv("HTTPS_PROXY", proxy)
    monkeypatch.setenv("ALL_PROXY", proxy)
    monkeypatch.setenv("NO_PROXY", "")
    thread.start()
    try:
        # .invalid cannot resolve directly; only the fake local proxy can answer.
        provider = OpenAICompatibleProvider(
            LLMSettings(
                "offline-test-key", "http://model.invalid/v1", "offline-model", 2
            )
        )
        assert provider.test_connection()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)
    assert len(received) == 1
    assert received[0][0] == "http://model.invalid/v1/chat/completions"
    assert received[0][1]["model"] == "offline-model"
    assert received[0][1]["response_format"] == {"type": "json_object"}
    assert "tools" not in received[0][1]
