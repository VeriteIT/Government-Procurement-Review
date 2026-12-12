"""A stand-in for an OpenAI-style chat service, so the AI reading can be tested without a real model.

``answer`` is called with the request body and returns the dict the "model" replies with.
Every request is kept in ``requests`` for the test to inspect.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeLLM:
    def __init__(self, answer):
        self.answer = answer
        self.requests: list[dict] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append({"path": self.path, "headers": dict(self.headers), "body": body})
                reply = {
                    "choices": [{"message": {"role": "assistant", "content": "```json\n" + json.dumps(fake.answer(body)) + "\n```"}}],
                    "usage": {"prompt_tokens": 1000, "completion_tokens": 200},
                }
                data = json.dumps(reply).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"

    def close(self):
        self.server.shutdown()


def texts_sent(body: dict) -> str:
    return "\n".join(part.get("text", "") for part in body["messages"][1]["content"] if part.get("type") == "text")


def images_sent(body: dict) -> int:
    return sum(1 for part in body["messages"][1]["content"] if part.get("type") == "image_url")
