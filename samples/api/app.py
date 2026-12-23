"""A small task API on the standard library."""

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

PRIORITIES = ("low", "normal", "high")


class Store:
    def __init__(self):
        self.tasks = {}
        self.next_id = 1

    def add(self, title, priority="normal"):
        if not isinstance(title, str) or not title.strip():
            raise ValueError("title is required")
        if priority not in PRIORITIES:
            raise ValueError("unknown priority")
        task = {"id": self.next_id, "title": title.strip(), "priority": priority, "done": False}
        self.tasks[task["id"]] = task
        self.next_id += 1
        return task

    def list(self, status=None, sort=None):
        found = list(self.tasks.values())
        if status == "open":
            found = [t for t in found if not t["done"]]
        elif status == "done":
            found = [t for t in found if t["done"]]
        if sort == "priority":
            found.sort(key=lambda t: (-PRIORITIES.index(t["priority"]), t["id"]))
        return found

    def finish(self, task_id, done):
        task = self.tasks[task_id]
        task["done"] = bool(done)
        return task

    def remove(self, task_id):
        del self.tasks[task_id]

    def stats(self):
        done = sum(1 for t in self.tasks.values() if t["done"])
        total = len(self.tasks)
        percent = round(100 * done / total) if total else 0
        return {"total": total, "done": done, "open": total - done, "percent": percent}


STORE = Store()


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body=None):
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def payload(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(body, dict):
            raise ValueError("expected an object")
        return body

    def task_id(self):
        parts = urlsplit(self.path).path.strip("/").split("/")
        if len(parts) != 2 or parts[0] != "tasks" or not parts[1].isdigit():
            raise KeyError(self.path)
        return int(parts[1])

    def do_GET(self):
        url = urlsplit(self.path)
        query = {key: values[0] for key, values in parse_qs(url.query).items()}
        if url.path == "/tasks":
            self.reply(200, STORE.list(query.get("status"), query.get("sort")))
        elif url.path == "/stats":
            self.reply(200, STORE.stats())
        else:
            self.reply(404, {"error": "not found"})

    def do_POST(self):
        if urlsplit(self.path).path != "/tasks":
            return self.reply(404, {"error": "not found"})
        try:
            body = self.payload()
            task = STORE.add(body.get("title"), body.get("priority", "normal"))
        except ValueError as e:
            return self.reply(400, {"error": str(e)})
        self.reply(201, task)

    def do_PATCH(self):
        try:
            task = STORE.finish(self.task_id(), self.payload().get("done", True))
        except KeyError:
            return self.reply(404, {"error": "not found"})
        except ValueError as e:
            return self.reply(400, {"error": str(e)})
        self.reply(200, task)

    def do_DELETE(self):
        try:
            STORE.remove(self.task_id())
        except KeyError:
            return self.reply(404, {"error": "not found"})
        self.reply(204)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8765), Handler).serve_forever()
