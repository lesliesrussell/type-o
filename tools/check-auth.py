#!/usr/bin/env python3
"""Exercise real Authelia sessions through the shipped Caddy configuration."""

import argparse
from contextlib import ExitStack, contextmanager
import json
import os
import re
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
from urllib.parse import parse_qs, urlencode, urlsplit

ROOT = Path(__file__).resolve().parent.parent
APP_HOST = "app.type-o.test"
AUTH_HOST = "auth.type-o.test"


def run(*argv):
    result = subprocess.run(argv, capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise RuntimeError(f"{Path(argv[0]).name} failed: {result.stderr.strip()}")
    return result.stdout


def port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def process(name, argv, directory, env, listen_port):
    with (directory / f"{name}.log").open("w+") as log:
        child = subprocess.Popen(argv, cwd=directory, env=env, stdout=log, stderr=log)
        try:
            deadline = time.monotonic() + 15
            while child.poll() is None and time.monotonic() < deadline:
                try:
                    with socket.create_connection(("127.0.0.1", listen_port), timeout=0.15):
                        break
                except OSError:
                    time.sleep(0.05)
            else:
                log.seek(0)
                raise RuntimeError(f"{name} did not listen: {log.read()[-2500:]}")
            yield
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


def configure_gateway(authelia, directory, users, auth_origin, app_origin, auth_port):
    entries = {}
    for name, password in users.items():
        result = run(authelia, "crypto", "hash", "generate", "argon2", "--password", password)
        digest = next(line.split(": ", 1)[1] for line in result.splitlines() if line.startswith("Digest: "))
        entries[name] = {"displayname": name, "email": f"{name}@type-o.test", "password": digest}
    (directory / "users.json").write_text(json.dumps({"users": entries}))
    (directory / "authelia.yml").write_text(f"""server:
  address: tcp://127.0.0.1:{auth_port}
log:
  level: warn
identity_validation:
  reset_password:
    jwt_secret: '{secrets.token_hex(32)}'
authentication_backend:
  password_reset:
    disable: true
  file:
    path: '{directory / "users.json"}'
access_control:
  default_policy: deny
  rules:
    - domain: '{APP_HOST}'
      policy: one_factor
session:
  secret: '{secrets.token_hex(32)}'
  cookies:
    - domain: 'type-o.test'
      authelia_url: '{auth_origin}/'
      default_redirection_url: '{app_origin}/'
storage:
  encryption_key: '{secrets.token_hex(32)}'
  local:
    path: '{directory / "authelia.sqlite3"}'
notifier:
  filesystem:
    filename: '{directory / "notifications.txt"}'
""")


def configure_proxy(directory, auth_port, https_port):
    (directory / "Caddyfile").write_text(f"""{{
    admin off
    auto_https disable_redirects
    local_certs
    skip_install_trust
    default_bind 127.0.0.1
}}

import "{ROOT / 'deploy/Caddyfile.auth'}"

https://{AUTH_HOST}:{https_port} {{
    reverse_proxy 127.0.0.1:{auth_port}
}}
""")


def request(directory, origin, path, *, jar=None, headers=(), data=None, follow=False):
    authority = origin.split("://", 1)[1]
    command = [
        "curl", "--silent", "--show-error", "--max-time", "10", "--noproxy", "*",
        "--resolve", f"{authority}:127.0.0.1", "--write-out", "\n%{http_code}",
    ]
    if follow:
        command.extend(["--location", "--max-redirs", "1"])
    if origin.startswith("https:"):
        command.extend(["--cacert", str(directory / "data/caddy/pki/authorities/local/root.crt")])
    if jar:
        command.extend(["--cookie", str(jar), "--cookie-jar", str(jar)])
    for name, value in headers:
        command.extend(["--header", f"{name}: {value}"])
    if data is not None:
        command.extend(["--data-binary", "@-"])
    result = subprocess.run([*command, origin + path], input=data, text=True, capture_output=True, timeout=12)
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    body, status = result.stdout.rsplit("\n", 1)
    return int(status), body


def wait_for_tls(directory, *origins):
    for origin in origins:
        deadline = time.monotonic() + 10
        while True:
            try:
                request(directory, origin, "/")
                break
            except RuntimeError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.1)


def check_sessions(directory, app_origin, auth_origin, backend_origin, users):
    def denied(status):
        return status in {302, 303, 401, 403}

    forged = (("X-Type-O-Actor", "alice"), ("X-Type-O-Proxy-Key", "forged"))
    assert denied(request(directory, app_origin, "/", headers=forged)[0]), "Unsigned proxy request got through"
    assert request(directory, backend_origin, "/", headers=forged)[0] == 401, "Direct request got through"
    jars = {name: directory / f"{name}.cookies" for name in users}
    portal_headers = (("Content-Type", "application/json"), ("Origin", auth_origin))
    app_headers = (("Content-Type", "application/x-www-form-urlencoded"), ("Origin", app_origin))
    status, payload = request(
        directory, auth_origin, "/api/firstfactor", jar=jars["alice"], headers=portal_headers,
        data=json.dumps({"username": "alice", "password": "invalid", "targetURL": app_origin + "/"}),
    )
    assert status != 200 or json.loads(payload)["status"] != "OK", "Incorrect password was accepted"
    assert denied(request(directory, app_origin, "/", jar=jars["alice"])[0]), "Failed login created a session"

    for name, password in users.items():
        status, payload = request(
            directory, auth_origin, "/api/firstfactor", jar=jars[name], headers=portal_headers,
            data=json.dumps({"username": name, "password": password, "targetURL": app_origin + "/"}),
        )
        assert status == 200 and json.loads(payload)["status"] == "OK", f"{name} sign-in failed"
        status, html = request(directory, app_origin, "/", jar=jars[name])
        assert status == 200 and "Notebook" in html, f"{name} session failed"
        status, html = request(
            directory, app_origin, "/_actions/notes", jar=jars[name], headers=app_headers,
            data=urlencode({"note": f"Private note from {name}"}),
        )
        assert status == 200 and f"Private note from {name}" in html, f"{name} save failed"

    status, html = request(directory, app_origin, "/", jar=jars["bob"], headers=forged)
    assert status == 200 and "Private note from bob" in html and "Private note from alice" not in html
    assert request(directory, app_origin, "/notes/1/", jar=jars["bob"], headers=forged)[0] == 404
    assert request(directory, app_origin, "/notes/1/", jar=jars["alice"])[0] == 200
    status, _ = request(directory, app_origin, "/_actions/notes", jar=jars["bob"], headers=app_headers,
                        data=urlencode({"note": "Must not save", "actor": "alice"}))
    assert status == 422, "Form impersonation was accepted"
    status, _ = request(
        directory, app_origin, "/_actions/notes", jar=jars["bob"],
        headers=(("Content-Type", "application/x-www-form-urlencoded"), ("Origin", auth_origin)),
        data=urlencode({"note": "Must not save"}),
    )
    assert status == 400, "Cross-origin mutation was accepted"

    copied_session = directory / "alice-before-logout.cookies"
    shutil.copyfile(jars["alice"], copied_session)
    status, payload = request(directory, auth_origin, "/api/logout", jar=jars["alice"],
                              headers=portal_headers, data=json.dumps({"targetURL": app_origin + "/"}))
    assert status == 200 and json.loads(payload)["status"] == "OK", "Sign-out failed"
    assert denied(request(directory, app_origin, "/", jar=copied_session)[0]), "Old session survived sign-out"
    assert request(directory, app_origin, "/", jar=jars["bob"])[0] == 200, "Bob was signed out too"
    status, _ = request(directory, app_origin, "/?query-marker=private-query-marker", jar=jars["bob"],
                        headers=(("Authorization", "Bearer private-header-marker"),))
    assert status == 422


def seed_tracker(site):
    import sqlite3

    with sqlite3.connect(site / ".type-o-data/app.sqlite3") as db:
        db.executemany("INSERT INTO projects(id, name) VALUES (?, ?)",
                       [(1, "Shared project"), (2, "Private project")])
        db.executemany("INSERT INTO members(project_id, actor, role) VALUES (?, ?, ?)", [
            (1, "alice", "editor"), (1, "bob", "editor"), (1, "viewer", "viewer"),
            (2, "alice", "editor"),
        ])


def check_tracker(send):
    status, body = send("bob", "/")
    assert status == 200 and "Shared project" in body and "Private project" not in body
    assert send("bob", "/projects/2/")[0] == 404
    assert send("outsider", "/projects/1/")[0] == 404
    assert send("viewer", "/projects/1/", {"board": 1, "title": "Forbidden"})[0] == 403
    assert send("bob", "/projects/2/", {"board": 2, "title": "Forbidden"})[0] == 404

    status, body = send("alice", "/projects/1/", {"board": 1, "title": "   "})
    assert status == 422 and 'aria-describedby="new-title-error"' in body
    assert "No matching issues." in body
    status, body = send("alice", "/projects/1/", {"board": 1, "title": "Keyboard issue"})
    assert status == 200 and "Keyboard issue" in body and "alice created this issue" in body
    status, body = send("alice", "/projects/2/", {"board": 2, "title": "Private issue"})
    assert status == 200 and "Private issue" in body and "alice created this issue" in body
    route = "/projects/1/issues/1/"
    for user in ("alice", "bob"):
        status, body = send(user, route)
        assert status == 200 and 'name="revision" value="1"' in body
    status, body = send("viewer", route)
    assert status == 200 and "Save issue" not in body
    assert send("bob", "/projects/1/issues/2/")[0] == 404
    assert send("bob", route, {"board": 1, "ticket": 2, "revision": 1, "title": "Wrong project", "status": "closed"})[0] == 404

    change = {"board": 1, "ticket": 1, "revision": 1, "title": "Keyboard issue resolved", "status": "closed"}
    assert send("viewer", route, change)[0] == 403
    status, body = send("bob", route, {**change, "title": "  "})
    assert status == 422 and 'aria-describedby="edit-title-error"' in body
    status, body = send("bob", route, {**change, "status": "invalid"})
    assert status == 422 and 'aria-describedby="issue-status-error"' in body
    assert 'value="Keyboard issue resolved"' in body and 'name="revision" value="1"' in body
    status, body = send("bob", route, change)
    assert status == 200 and "bob edited this issue" in body and "alice created this issue" in body
    status, body = send("alice", route, {**change, "title": 'Stale <draft> & "review"', "status": "open"})
    assert status == 409 and "<h1>Keyboard issue resolved</h1>" in body
    assert 'value="Stale &lt;draft&gt; &amp; &quot;review&quot;"' in body
    assert 'value="open" selected' in body and 'name="revision" value="2"' in body
    assert "Saved status: closed" in body and "Discard draft" in body
    assert "Stale" not in send("alice", route)[1]
    status, body = send("alice", "/projects/1/?q=resolved")
    assert status == 200 and "Keyboard issue resolved" in body
    assert "No matching issues." in send("alice", "/projects/1/?q=missing")[1]
    status, body = send("alice", "/projects/1/", live=True)
    patch = json.loads(body)["patches"][0]
    assert status == 200 and patch["id"] == "tracker-list" and "Keyboard issue resolved" in patch["html"]
    assert send("bob", "/projects/2/", live=True)[0] == 404


def check_tracker_sessions(directory, app_origin, auth_origin, users):
    jars = {name: directory / f"{name}.cookies" for name in users}
    portal_headers = (("Content-Type", "application/json"), ("Origin", auth_origin))
    assert request(directory, app_origin, "/projects/1/")[0] in {302, 303, 401, 403}
    for name, password in users.items():
        status, payload = request(
            directory, auth_origin, "/api/firstfactor", jar=jars[name], headers=portal_headers,
            data=json.dumps({"username": name, "password": password, "targetURL": app_origin + "/"}),
        )
        assert status == 200 and json.loads(payload)["status"] == "OK", f"{name} sign-in failed"

    def send(user, path, fields=None, *, live=False):
        headers = []
        if live:
            headers.append(("X-Type-O-Live", "1"))
        if fields is not None:
            path = "/_actions/tracker"
            headers.extend((("Content-Type", "application/x-www-form-urlencoded"), ("Origin", app_origin)))
        return request(directory, app_origin, path, jar=jars[user], headers=headers,
                       data=urlencode(fields) if fields is not None else None, follow=fields is not None)

    check_tracker(send)


def check_tracker_browser(chromium, app_origin, auth_origin, users):
    from playwright.sync_api import expect, sync_playwright

    resolver = f"MAP {APP_HOST} 127.0.0.1, MAP {AUTH_HOST} 127.0.0.1"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chromium, args=[
            f"--host-resolver-rules={resolver}", "--no-proxy-server",
        ])
        try:
            def sign_in(name):
                # The staging gateway uses a private CA. The curl suite separately
                # verifies that chain against Caddy's generated root.
                page = browser.new_context(ignore_https_errors=True).new_page()
                page.goto(app_origin + "/projects/1/")
                expect(page).to_have_url(re.compile(re.escape(auth_origin)))
                page.locator('input[autocomplete="username"], #username-textfield').fill(name)
                page.locator('input[type="password"]').fill(users[name])
                page.get_by_role("button", name=re.compile("sign in", re.IGNORECASE)).click()
                expect(page.get_by_role("heading", name="Shared project")).to_be_visible()
                return page

            alice, bob, viewer = (sign_in(name) for name in ("alice", "bob", "viewer"))
            title = "Browser revision check"
            alice.get_by_label("New issue title").fill(title)
            def action_post(response):
                return response.request.method == "POST" and response.url.endswith("/_actions/tracker")

            with alice.expect_response(action_post) as pending:
                alice.get_by_role("button", name="Create issue").click()
            created = pending.value
            assert created.status == 303
            expect(alice).to_have_url(app_origin + created.headers["location"])
            alice.reload()
            expect(alice.get_by_role("heading", name=title)).to_be_visible()
            expect(alice.get_by_text("alice created this issue")).to_have_count(1)
            # Bob's project page was already open when Alice created the issue.
            expect(bob.get_by_role("link", name=title)).to_be_visible(timeout=15000)
            bob.get_by_role("link", name=title).click()
            viewer.goto(alice.url)
            expect(viewer.get_by_role("heading", name=title)).to_be_visible()
            expect(viewer.get_by_role("button", name="Save issue")).to_have_count(0)

            alice.get_by_label("Issue title").fill("Saved in Alice's session")
            alice.get_by_label("Status", exact=True).select_option("closed")
            with alice.expect_response(action_post) as pending:
                alice.get_by_role("button", name="Save issue").click()
            assert pending.value.status == 303
            expect(alice).to_have_url(app_origin + pending.value.headers["location"])
            alice.reload()
            expect(alice.get_by_text("alice edited this issue")).to_have_count(1)

            bob.get_by_label("Issue title").fill("Bob's stale draft")
            with bob.expect_response(action_post) as pending:
                bob.get_by_role("button", name="Save issue").click()
            assert pending.value.status == 409
            expect(bob.get_by_role("alert")).to_contain_text("Someone edited this issue")
            expect(bob.get_by_role("heading", name="Saved in Alice's session")).to_be_visible()
            expect(bob.get_by_role("heading", name="Your draft")).to_be_visible()
            expect(bob.get_by_label("Issue title")).to_have_value("Bob's stale draft")
            expect(bob.get_by_label("Status", exact=True)).to_have_value("open")
            expect(bob.get_by_text("Saved status: closed", exact=False)).to_be_visible()

            with bob.expect_response(action_post) as pending:
                bob.get_by_role("button", name="Save issue").click()
            assert pending.value.status == 303
            expect(bob.get_by_role("heading", name="Bob's stale draft")).to_be_visible()
            expect(bob.get_by_text("bob edited this issue")).to_have_count(1)

            search = "Bob's stale draft"
            bob.goto(app_origin + "/projects/1/?" + urlencode({"q": search}))
            link = bob.get_by_role("link", name=search, exact=True)
            link.focus()
            before_refresh = link.element_handle()
            with bob.expect_response(
                lambda response: response.request.headers.get("x-type-o-live") == "1"
                and parse_qs(urlsplit(response.url).query).get("q") == [search],
                timeout=15000,
            ) as pending:
                expect(link).to_be_focused()
            assert pending.value.ok
            before_refresh.wait_for_element_state("hidden")
            expect(link).to_be_focused()
        finally:
            browser.close()


def check_logs(directory, secrets_to_omit):
    logs = [(directory / f"{service}.log").read_text() for service in ("type-o", "caddy")]
    for secret in secrets_to_omit:
        assert all(secret not in log for log in logs), "A private request value was logged"

    records = [json.loads(line) for line in logs[0].splitlines() if line.startswith("{")]
    requests = [record for record in records if record.get("event") == "http_request"]
    ids = {record["request_id"] for record in requests}
    assert requests and len(ids) == len(requests), "Request IDs were missing or repeated"
    assert any(row["route"] == "/notes/[id]/" and row["status"] == 404 for row in requests)
    assert any(row.get("action") == "notes" and row.get("execution") == "worker" for row in requests)

    proxy_records = [json.loads(line) for line in logs[1].splitlines() if line.startswith("{")]
    access = [row for row in proxy_records if row.get("logger", "").startswith("http.log.access")
              and row.get("request", {}).get("host", "").split(":", 1)[0] == APP_HOST]
    assert access, "No app access logs were recorded"
    assert all("uri" not in row["request"] and "headers" not in row["request"] for row in access)
    proxy_ids = {value for row in access for key, values in row.get("resp_headers", {}).items()
                 if key.lower() == "x-request-id" for value in values}
    assert ids & proxy_ids, "No type-o request ID appeared in Caddy’s response log"



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tracker", action="store_true", help="Exercise the team tracker instead of Notebook")
    parser.add_argument("--chromium", help="Optional Chromium executable for the tracker browser test")
    parser.add_argument("--authelia", default="authelia")
    parser.add_argument("--caddy", default="caddy")
    parser.add_argument("--type-o", default=str(ROOT / "type-o"))
    args = parser.parse_args()
    if args.chromium and not args.tracker:
        parser.error("--chromium requires --tracker")

    with tempfile.TemporaryDirectory(prefix="type-o-auth-") as temporary:
        directory = Path(temporary)
        notebook = directory / "notebook"
        ports = set()
        while len(ports) < 3:
            ports.add(port())
        backend_port, auth_port, https_port = sorted(ports)
        app_origin = f"https://{APP_HOST}:{https_port}"
        auth_origin = f"https://{AUTH_HOST}:{https_port}"
        backend_origin = f"http://127.0.0.1:{backend_port}"
        names = ("alice", "bob", "viewer", "outsider") if args.tracker else ("alice", "bob")
        users = {name: secrets.token_urlsafe(24) for name in names}
        configure_gateway(args.authelia, directory, users, auth_origin, app_origin, auth_port)
        configure_proxy(directory, auth_port, https_port)
        run(args.type_o, "new", notebook, "tracker" if args.tracker else "app")
        if not args.tracker:
            contract = notebook / "src/actions/notes/action_contract.blood"
            contract.write_text(contract.read_text().replace("fragments: true,", "fragments: true,\n        authenticated: true,"))
        (notebook / "site.url").write_text(app_origin + "\n")
        run(args.type_o, "migrate", notebook)
        if args.tracker:
            seed_tracker(notebook)
        run(args.type_o, "build", notebook)
        env = {
            **os.environ,
            "TYPE_O_HOST": app_origin,
            "TYPE_O_UPSTREAM": f"127.0.0.1:{backend_port}",
            "TYPE_O_AUTH_UPSTREAM": f"127.0.0.1:{auth_port}",
            "TYPE_O_AUTH_URI": "/api/authz/forward-auth",
            "TYPE_O_AUTH_KEY": secrets.token_hex(32),
            "XDG_DATA_HOME": str(directory / "data"),
            "XDG_CONFIG_HOME": str(directory / "config"),
        }

        with ExitStack() as stack:
            stack.enter_context(process("type-o", [args.type_o, "serve", notebook, str(backend_port)], directory, env, backend_port))
            stack.enter_context(process("authelia", [args.authelia, "--config", directory / "authelia.yml"], directory, env, auth_port))
            stack.enter_context(process("caddy", [args.caddy, "run", "--config", directory / "Caddyfile", "--adapter", "caddyfile"], directory, env, https_port))
            wait_for_tls(directory, app_origin, auth_origin)
            if args.tracker:
                check_tracker_sessions(directory, app_origin, auth_origin, users)
                if args.chromium:
                    check_tracker_browser(args.chromium, app_origin, auth_origin, users)
                    print("Passed browser sign-in, project refresh, viewer access, and edit conflicts.")
            else:
                check_sessions(directory, app_origin, auth_origin, backend_origin, users)
        if not args.tracker:
            check_logs(directory, [*users.values(), env["TYPE_O_AUTH_KEY"], "private-header-marker",
                                   "private-query-marker", "Private note from alice", "Private note from bob"])
    if args.tracker:
        print("Passed tracker sign-in, project permissions, stale edits, search, and live list updates.")
    else:
        print("Passed Authelia sign-in, proxy header checks, per-user isolation, revocation, and log privacy.")



if __name__ == "__main__":
    main()
