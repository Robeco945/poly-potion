"""Local fake opencode HTTP server for driver and session-policy tests."""

from __future__ import annotations

import base64
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse


class FakeOpenCode:
    def __init__(self, password: str | None = "test-password"):
        self.password = password
        self.sessions: dict[str, dict] = {}
        self.created: list[dict] = []
        self.prompts: list[dict] = []
        self.auth_headers: list[str | None] = []
        self.reply_fn = None
        self.stale_once = False
        self.fail_info = False
        self.fail_prompt_status: int | None = None
        self.fail_wait_status: int | None = None
        self.wait_delay = 0.0
        self.empty_reply = False
        self.error_reply: dict | None = None
        self._next_session = 1
        self._next_message = 1
        self._stale_pending = False
        self._lock = threading.RLock()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def url(self) -> str:
        assert self._server is not None
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def add_session(self, session_id: str, title: str = "") -> None:
        self.sessions[session_id] = {
            "id": session_id,
            "title": title,
            "messages": [],
        }

    def delete_session(self, session_id: str) -> None:
        self.sessions.pop(session_id, None)

    def start(self) -> "FakeOpenCode":
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, fmt, *args):
                return

            def _send(self, status: int, payload=None) -> None:
                body = b"" if payload is None else json.dumps(payload).encode("utf-8")
                self.send_response(status)
                if payload is not None:
                    self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def _read_json(self) -> dict:
                length = int(self.headers.get("Content-Length") or 0)
                if length <= 0:
                    return {}
                raw = self.rfile.read(length)
                if not raw:
                    return {}
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except ValueError:
                    return {}
                return parsed if isinstance(parsed, dict) else {}

            def _authorized(self) -> bool:
                auth = self.headers.get("Authorization")
                with fake._lock:
                    fake.auth_headers.append(auth)
                if fake.password is None:
                    return True
                expected = "Basic " + base64.b64encode(
                    f"opencode:{fake.password}".encode("utf-8")
                ).decode("ascii")
                return auth == expected

            def _new_message_id(self, kind: str) -> str:
                with fake._lock:
                    value = fake._next_message
                    fake._next_message += 1
                return f"msg_{kind}_{value}"

            def do_GET(self):
                self._dispatch("GET")

            def do_POST(self):
                self._dispatch("POST")

            def do_DELETE(self):
                self._dispatch("DELETE")

            def _dispatch(self, method: str):
                path = urlparse(self.path).path.rstrip("/")
                path_parts = [part for part in path.split("/") if part]
                if not self._authorized():
                    self._send(401, {"error": "unauthorized"})
                    return

                if method == "GET" and path_parts == ["api", "info"]:
                    if fake.fail_info:
                        self._send(503, {"error": "unavailable"})
                    else:
                        self._send(200, {"version": "test", "id": "fake"})
                    return

                if method == "POST" and path_parts == ["api", "session"]:
                    body = self._read_json()
                    with fake._lock:
                        session_id = f"ses_{fake._next_session}"
                        fake._next_session += 1
                        record = {
                            "id": session_id,
                            "title": body.get("title"),
                            "agent": body.get("agent"),
                            "model": body.get("model"),
                            "location": body.get("location"),
                            "messages": [],
                        }
                        fake.sessions[session_id] = record
                        fake.created.append(
                            {
                                "id": session_id,
                                "title": body.get("title"),
                                "agent": body.get("agent"),
                                "model": body.get("model"),
                                "location": body.get("location"),
                                "payload": dict(body),
                            }
                        )
                    self._send(200, {"data": {"id": session_id, "title": body.get("title")}})
                    return

                if method == "GET" and path_parts == ["api", "session"]:
                    self._send(200, {"data": list(fake.sessions.values())})
                    return

                if len(path_parts) == 3 and path_parts[:2] == ["api", "session"]:
                    session_id = path_parts[2]
                    if method == "DELETE":
                        with fake._lock:
                            fake.sessions.pop(session_id, None)
                        self._send(200, {})
                        return
                    if method == "GET":
                        session = fake.sessions.get(session_id)
                        if session is None:
                            self._send(404, {"error": "session_not_found"})
                        else:
                            self._send(200, {"data": {"id": session_id, "title": session.get("title")}})
                        return

                if (
                    method == "GET"
                    and len(path_parts) == 4
                    and path_parts[:2] == ["api", "session"]
                    and path_parts[3] == "message"
                ):
                    session_id = path_parts[2]
                    with fake._lock:
                        session = fake.sessions.get(session_id)
                        if session is None:
                            self._send(404, {"error": "session_not_found"})
                            return
                        messages = [dict(item) for item in session["messages"]]
                        if fake._stale_pending:
                            fake._stale_pending = False
                            for index in range(len(messages) - 1, -1, -1):
                                if messages[index].get("type") == "assistant":
                                    messages.pop(index)
                                    break
                    self._send(200, {"data": messages})
                    return

                if (
                    method == "POST"
                    and len(path_parts) == 4
                    and path_parts[:2] == ["api", "session"]
                    and path_parts[3] == "prompt"
                ):
                    session_id = path_parts[2]
                    body = self._read_json()
                    text = body.get("text", "")
                    with fake._lock:
                        session = fake.sessions.get(session_id)
                        if session is None:
                            self._send(404, {"error": "session_not_found"})
                            return
                        if fake.fail_prompt_status is not None:
                            self._send(fake.fail_prompt_status, {"error": "prompt_failed"})
                            return
                        user_id = self._new_message_id("u")
                        session["messages"].append(
                            {
                                "id": user_id,
                                "type": "user",
                                "text": text,
                                "time": {"created": int(time.time() * 1000)},
                            }
                        )
                        assistant_id = self._new_message_id("a")
                        if fake.error_reply is not None:
                            assistant = {
                                "id": assistant_id,
                                "type": "assistant",
                                "time": {"created": int(time.time() * 1000)},
                                "content": [],
                                "error": dict(fake.error_reply),
                            }
                        elif fake.empty_reply:
                            assistant = {
                                "id": assistant_id,
                                "type": "assistant",
                                "time": {"created": int(time.time() * 1000)},
                                "content": [],
                                "finish": "stop",
                            }
                        else:
                            if fake.reply_fn is not None:
                                reply = fake.reply_fn(text, session_id, session)
                            else:
                                reply = f"reply to: {text}"
                            assistant = {
                                "id": assistant_id,
                                "type": "assistant",
                                "time": {"created": int(time.time() * 1000)},
                                "content": [{"type": "text", "text": reply}],
                                "finish": "stop",
                            }
                        session["messages"].append(assistant)
                        if fake.stale_once:
                            fake._stale_pending = True
                        fake.prompts.append(
                            {"session_id": session_id, "text": text, "body": body}
                        )
                    self._send(
                        200,
                        {
                            "data": {
                                "id": user_id,
                                "sessionID": session_id,
                                "type": "user",
                            }
                        },
                    )
                    return

                if (
                    method == "POST"
                    and len(path_parts) == 5
                    and path_parts[:2] == ["api", "experimental"]
                    and path_parts[2] == "session"
                    and path_parts[4] == "wait"
                ):
                    session_id = path_parts[3]
                    with fake._lock:
                        session = fake.sessions.get(session_id)
                    if session is None:
                        self._send(404, {"error": "session_not_found"})
                        return
                    if fake.fail_wait_status is not None:
                        self._send(fake.fail_wait_status, {"error": "wait_failed"})
                        return
                    if fake.wait_delay:
                        time.sleep(fake.wait_delay)
                    self._send(204, None)
                    return

                self._send(404, {"error": "not_found"})

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def __enter__(self) -> "FakeOpenCode":
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()
