#!/usr/bin/env python3
"""Push the MuSnake repo to GitHub via the Git Database API.

Uses the stored custom.github credential (classic PAT, repo + workflow scopes)
through the dynamic-credentials surrogate. No secret is read or stored here.

Usage:
    python3 github_push.py check    # harmless read: GET the repo
    python3 github_push.py seed     # first commit via Contents API (empty repo)
    python3 github_push.py push     # blobs + tree + commit + refs/heads/main
    python3 github_push.py verify   # ref + latest workflow runs
"""
import base64
import datetime
import json
import subprocess
import sys
import urllib.error
import urllib.request

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_json_response

API = "https://api.github.com"
OWNER = "ronwelsay"
REPO = "grocery-app"
LOCAL = "/home/hatch/workspace/grocery-app"
CONNECTION = "custom.github"
HOSTS = ["api.github.com"]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused, verify the endpoint")


def call(method, path, payload=None):
    url = API + path
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("X-GitHub-Api-Version", "2022-11-28")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    add_surrogate_to_request(request, CONNECTION, allowed_hosts=HOSTS)
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=60) as response:
            return response.status, read_json_response(response)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        return e.code, {"error": body}


def git_ls_files():
    out = subprocess.run(["git", "-C", LOCAL, "ls-files", "-s"],
                         capture_output=True, text=True, check=True).stdout
    files = []
    for line in out.splitlines():
        meta, path = line.split("\t", 1)
        mode, _sha, _stage = meta.split()
        files.append((mode, path))
    return files


def local_tree_sha():
    out = subprocess.run(["git", "-C", LOCAL, "rev-parse", "HEAD^{tree}"],
                         capture_output=True, text=True, check=True).stdout
    return out.strip()


def check():
    status, body = call("GET", f"/repos/{OWNER}/{REPO}")
    print("GET repo ->", status)
    print(json.dumps(body, indent=2)[:2000])
    return status == 200


def seed():
    """Create one file via the Contents API so the repo has a first commit.

    The Git Database API returns 409 'Git Repository is empty' until the
    repo has at least one commit, so this seeds it with .gitignore first.
    The later push then adds the full tree on top of this commit.
    """
    with open(f"{LOCAL}/.gitignore", "rb") as f:
        content = base64.b64encode(f.read()).decode()
    status, body = call("PUT", f"/repos/{OWNER}/{REPO}/contents/.gitignore",
                        {"message": "Initial commit",
                         "content": content, "branch": "main"})
    print("PUT contents .gitignore ->", status)
    print(json.dumps(body)[:800])
    return status in (200, 201)


def push():
    files = git_ls_files()
    print(f"{len(files)} tracked files")
    blobs = {}
    for mode, path in files:
        with open(f"{LOCAL}/{path}", "rb") as f:
            content = base64.b64encode(f.read()).decode()
        status, body = call("POST", f"/repos/{OWNER}/{REPO}/git/blobs",
                            {"content": content, "encoding": "base64"})
        if status != 201:
            print(f"blob failed for {path}: {status} {body}")
            return False
        blobs[path] = body["sha"]
    print("blobs created:", len(blobs))

    tree = [{"path": path, "mode": mode, "type": "blob", "sha": blobs[path]}
            for mode, path in files]
    status, body = call("POST", f"/repos/{OWNER}/{REPO}/git/trees", {"tree": tree})
    if status != 201:
        print("tree failed:", status, body)
        return False
    tree_sha = body["sha"]
    local_tree = local_tree_sha()
    print("tree:", tree_sha, "| local tree:", local_tree,
          "| match:", tree_sha == local_tree)

    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    who = {"name": "Roni", "email": "roni1234@gmail.com", "date": now}
    parents = []
    status, body = call("GET", f"/repos/{OWNER}/{REPO}/git/refs/heads/main")
    if status == 200 and isinstance(body, dict) and body.get("object"):
        parents = [body["object"]["sha"]]
        print("parent:", parents[0])
    status, body = call("POST", f"/repos/{OWNER}/{REPO}/git/commits",
                        {"message": "Initial commit: Grocery List Capacitor app",
                         "tree": tree_sha, "parents": parents,
                         "author": who, "committer": who})
    if status != 201:
        print("commit failed:", status, body)
        return False
    commit_sha = body["sha"]
    print("commit:", commit_sha)

    status, body = call("POST", f"/repos/{OWNER}/{REPO}/git/refs",
                        {"ref": "refs/heads/main", "sha": commit_sha})
    if status == 422:
        # ref already exists; update it instead
        status, body = call("PATCH", f"/repos/{OWNER}/{REPO}/git/refs/heads/main",
                            {"sha": commit_sha})
    if status not in (200, 201):
        print("ref failed:", status, body)
        return False
    print("ref refs/heads/main ->", commit_sha)
    return True


def logs(job_id):
    """Download a job's log zip and print the failing step's output."""
    import os
    import zipfile

    class CaptureRedirect(urllib.request.HTTPRedirectHandler):
        # Return the 302 response itself instead of following it.
        def http_error_302(self, req, fp, code, msg, headers):
            return fp
        http_error_301 = http_error_302
        http_error_303 = http_error_302
        http_error_307 = http_error_302
        http_error_308 = http_error_302

    request = urllib.request.Request(
        f"{API}/repos/{OWNER}/{REPO}/actions/jobs/{job_id}/logs")
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("X-GitHub-Api-Version", "2022-11-28")
    add_surrogate_to_request(request, CONNECTION, allowed_hosts=HOSTS)
    opener = urllib.request.build_opener(CaptureRedirect())
    with opener.open(request, timeout=60) as response:
        location = response.headers.get("Location")
        print("logs redirect ->", response.status, location)
        if not location:
            print("no redirect; body:", response.read()[:500])
            return False
    log_path = "/tmp/grocery-job-logs.txt"
    with urllib.request.urlopen(location, timeout=120) as response:
        with open(log_path, "wb") as f:
            f.write(response.read())
    print("downloaded", os.path.getsize(log_path), "bytes")
    text = open(log_path, encoding="utf-8", errors="replace").read()
    marker = "Build Debug APK"
    idx = text.rfind(marker)
    print("=" * 20, "Build Debug APK step", "=" * 20)
    print(text[idx:idx + 6000] if idx >= 0 else text[-6000:])
    return True


def artifact(run_id):
    """Download the grocery-debug artifact for a run and unpack the APK."""
    import os
    import zipfile

    status, body = call("GET", f"/repos/{OWNER}/{REPO}/actions/runs/{run_id}/artifacts")
    print("GET artifacts ->", status)
    artifacts = body.get("artifacts", []) if isinstance(body, dict) else []
    for a in artifacts:
        print(" ", a.get("id"), a.get("name"), a.get("size_in_bytes"),
              "expired:", a.get("expired"))
    if not artifacts:
        return False
    art = artifacts[0]

    class CaptureRedirect(urllib.request.HTTPRedirectHandler):
        def http_error_302(self, req, fp, code, msg, headers):
            return fp
        http_error_301 = http_error_302
        http_error_303 = http_error_302
        http_error_307 = http_error_302
        http_error_308 = http_error_302

    request = urllib.request.Request(
        f"{API}/repos/{OWNER}/{REPO}/actions/artifacts/{art['id']}/zip")
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("X-GitHub-Api-Version", "2022-11-28")
    add_surrogate_to_request(request, CONNECTION, allowed_hosts=HOSTS)
    opener = urllib.request.build_opener(CaptureRedirect())
    with opener.open(request, timeout=60) as response:
        location = response.headers.get("Location")
        print("artifact redirect ->", response.status, bool(location))
        if not location:
            print("no redirect; body:", response.read()[:500])
            return False
    zip_path = "/tmp/grocery-debug.zip"
    with urllib.request.urlopen(location, timeout=180) as response:
        with open(zip_path, "wb") as f:
            f.write(response.read())
    print("downloaded", os.path.getsize(zip_path), "bytes")
    out_dir = "/home/hatch/workspace/grocery-app/grocery-debug"
    os.makedirs(out_dir, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        print("files:", z.namelist())
        z.extractall(out_dir)
    apk = os.path.join(out_dir, "app-debug.apk")
    print("apk:", apk, os.path.getsize(apk), "bytes")
    return True


def get(path):
    status, body = call("GET", path)
    print("GET", path, "->", status)
    print(json.dumps(body, indent=2)[:6000])
    return status == 200


def verify():
    status, body = call("GET", f"/repos/{OWNER}/{REPO}/git/refs/heads/main")
    print("GET ref ->", status, json.dumps(body)[:500])
    status, body = call("GET", f"/repos/{OWNER}/{REPO}/actions/runs?per_page=5")
    print("GET runs ->", status)
    runs = body.get("workflow_runs", []) if isinstance(body, dict) else []
    for r in runs:
        print(" ", r.get("name"), r.get("status"), r.get("conclusion"),
              r.get("html_url"))
    return True


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "get":
        ok = get(sys.argv[2])
    elif cmd == "logs":
        ok = logs(sys.argv[2])
    elif cmd == "artifact":
        ok = artifact(sys.argv[2])
    else:
        ok = {"check": check, "seed": seed, "push": push, "verify": verify}[cmd]()
    sys.exit(0 if ok else 1)
