"""A made-up jobs portal for the tests: a small web server on this computer that speaks MCP like the real one.

Only the link is replaced. Our code, the MCP library and the network are real, and every connection is counted.
"""

import json
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

TOKEN = "made-up-portal-token"  # a part of the made-up link, so nobody may ever see it


class Portal(ThreadingHTTPServer):
    def __init__(self, behaviours):
        super().__init__(("127.0.0.1", 0), Page)
        self.link = f"http://127.0.0.1:{self.server_port}/mcp/{TOKEN}"
        self.behaviours = list(behaviours)
        self.connections = 0
        self.asked = []  # the method of every request
        self.calls = []  # the name and the inputs of every tool call

    def get_request(self):
        self.connections += 1
        return super().get_request()

    def handle_error(self, request, client_address):
        """Our client hangs up when the time is over. That is what the tests want, so it is not worth a message."""

    def behaviour(self, method):
        """Each try of the client begins with server/discover and gets the next behaviour. The last one stays."""
        if method == "server/discover" and self.asked.count(method) > 1 and len(self.behaviours) > 1:
            self.behaviours.pop(0)
        return self.behaviours[0]


class Page(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *arguments):
        pass

    def do_POST(self):
        ask = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.server.asked.append(ask["method"])
        if ask["method"] == "tools/call":
            self.server.calls.append((ask["params"]["name"], ask["params"]["arguments"]))
        if self.server.behaviour(ask["method"])(self, ask):
            return
        if ask["method"] == "initialize":
            server = {"name": "made-up-jobs", "version": "1.0.0"}
            self.result(ask, {"protocolVersion": "2024-11-05", "capabilities": {"tools": {}}, "serverInfo": server})
        elif ask["method"].startswith("notifications/"):
            self.send(202, "")
        else:
            self.error(ask, "Method not found")

    def send(self, status, text, kind="application/json", **headers):
        self.send_response(status)
        for name, value in {"content-type": kind, "content-length": str(len(text.encode())), **headers}.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(text.encode())

    def result(self, ask, result):
        self.send(200, json.dumps({"jsonrpc": "2.0", "id": ask["id"], "result": result}))

    def error(self, ask, words):
        self.send(200, json.dumps({"jsonrpc": "2.0", "id": ask["id"], "error": {"code": -32601, "message": words}}))


def start(test, *behaviours):
    """Run the portal until the test ends, and put its link where our code looks for it."""
    portal = Portal(behaviours)
    threading.Thread(target=portal.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    setting = mock.patch.dict(os.environ, {"ALUMNX_MCP_URL": portal.link})
    setting.start()
    for clean_up in (portal.server_close, portal.shutdown, setting.stop):
        test.addCleanup(clean_up)
    return portal


# The behaviours. Each gets the page and the request, and returns True when it has dealt with it.


def says(text, is_error=False):
    """The tool answers with this text, or with the text that "text" makes from the inputs."""
    def behave(page, ask):
        if ask["method"] != "tools/call":
            return False
        words = text(ask["params"]["arguments"]) if callable(text) else text
        page.result(ask, {"content": [{"type": "text", "text": words}], "isError": is_error})
        return True
    return behave


def says_as_a_stream(text):
    """The same answer as an event stream, which newer MCP servers like to send."""
    def behave(page, ask):
        if ask["method"] != "tools/call":
            return False
        reply = {"jsonrpc": "2.0", "id": ask["id"], "result": {"content": [{"type": "text", "text": text}]}}
        page.send(200, f"event: message\ndata: {json.dumps(reply)}\n\n", "text/event-stream")
        return True
    return behave


def silent(page, ask):
    """The tool never answers. (It hangs up after 5 seconds, so that no test can hang.)"""
    if ask["method"] == "tools/call":
        time.sleep(5)
        page.close_connection = True
    return ask["method"] == "tools/call"


def dripping(page, ask):
    """The answer comes in tiny pieces for 5 seconds. So something always arrives, but it is never complete."""
    if ask["method"] != "tools/call":
        return False
    page.send_response(200)
    page.send_header("content-type", "application/json")
    page.send_header("content-length", "1000")
    page.end_headers()
    for _ in range(50):
        page.wfile.write(b" ")
        time.sleep(0.1)
    page.close_connection = True
    return True


def hangs_up(page, ask):
    """The connection breaks in the middle of the tool call."""
    if ask["method"] == "tools/call":
        page.close_connection = True
        page.connection.shutdown(socket.SHUT_RDWR)
    return ask["method"] == "tools/call"


def busy(page, ask):
    page.send(503, "busy", "text/plain")
    return True


def moved(page, ask):
    """It sends us to another address, and that address holds the secret too."""
    page.send(302, "", location=f"https://login.invalid/{TOKEN}")
    return True


def refuses(page, ask):
    """It refuses the call and repeats in its words what we sent."""
    if ask["method"] == "tools/call":
        page.error(ask, f"Not allowed for {TOKEN}: {ask['params']['arguments']}")
    return ask["method"] == "tools/call"


def talks_nonsense(page, ask):
    """The reply is no JSON. The library quotes its first words in a log message, so the secret stands there."""
    page.send(200, f"{TOKEN} {ask}")
    return True
