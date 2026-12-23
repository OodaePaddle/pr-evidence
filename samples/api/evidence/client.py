import json
import sys
import urllib.error
import urllib.request


def call(method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request("http://127.0.0.1:8765" + path, data=data, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            print(method, path, response.status, response.read().decode())
    except urllib.error.HTTPError as e:
        print(method, path, e.code, e.read().decode())


def create():
    call("POST", "/tasks", {"title": " write docs ", "priority": "high"})
    call("POST", "/tasks", {"title": "tidy"})
    call("GET", "/tasks")


def finish():
    call("PATCH", "/tasks/2", {"done": True})
    call("GET", "/tasks?status=open")
    call("GET", "/tasks?status=done")
    call("GET", "/stats")


def order():
    call("POST", "/tasks", {"title": "later", "priority": "low"})
    call("GET", "/tasks?sort=priority")


def errors():
    call("POST", "/tasks", {"title": ""})
    call("POST", "/tasks", {"title": "x", "priority": "urgent"})
    call("PATCH", "/tasks/99", {"done": True})
    call("GET", "/nope")


def delete():
    call("DELETE", "/tasks/1")
    call("DELETE", "/tasks/1")
    call("GET", "/stats")


{"create": create, "finish": finish, "order": order, "errors": errors, "delete": delete}[sys.argv[1]]()
