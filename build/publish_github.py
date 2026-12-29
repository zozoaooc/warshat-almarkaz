#!/usr/bin/env python3
"""Create zozoaooc/warshat-almarkaz, push the source, tag v1.0.0.

Uses the registered custom.github credential (surrogate exchange);
the token never appears here. Touches only this one repository.
Commands: publish | status
"""
import base64
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_json_response

OWNER, REPO = "zozoaooc", "warshat-almarkaz"
API = f"https://api.github.com/repos/{OWNER}/{REPO}"
ROOT = Path(__file__).resolve().parent.parent
TAG = "v1.0.5"
EXCLUDE_DIRS = {"screenshots", "__pycache__", "dist", ".venv", ".git", ".github", "pyi-work", "pyi-work-installer"}
EXCLUDE_FILES = {"design_mockups.py", "payload.zip"}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused")


def call(method, url, payload=None, timeout=60, ok404=False):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    add_surrogate_to_request(req, "custom.github", allowed_hosts=["api.github.com"])
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as resp:
            return resp.status, read_json_response(resp)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        if ok404 and exc.code in (404, 409):
            return 404, {}
        raise RuntimeError(f"GitHub {method} {url} -> HTTP {exc.code}: {body[:600]}")


def source_files():
    files = []
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(ROOT)
        if any(part in EXCLUDE_DIRS for part in rel.parts):
            continue
        if rel.name in EXCLUDE_FILES:
            continue
        files.append(rel)
    return files


def publish():
    status, repo = call("GET", API, ok404=True)
    if status == 404:
        print("creating public repo", f"{OWNER}/{REPO}")
        _, repo = call("POST", "https://api.github.com/user/repos", {
            "name": REPO,
            "description": "ورشة المركز — إدارة صيانة القطع في أزهار الربيع مول (Windows, PySide6, SQLite)",
            "private": False,
            "auto_init": False,
        })
    print("repo:", repo["full_name"], "private:", repo["private"], repo["html_url"])

    # current main, if any
    parent_sha = None
    base_tree = None
    status, ref = call("GET", f"{API}/git/ref/heads/main", ok404=True)
    if status == 200:
        parent_sha = ref["object"]["sha"]
        _, commit = call("GET", f"{API}/git/commits/{parent_sha}")
        base_tree = commit["tree"]["sha"]
        print("existing main:", parent_sha)

    if not parent_sha:
        # Empty repos reject the Git Data API; seed main via Contents API first.
        readme = (ROOT / "README_AR.md").read_bytes()
        call("PUT", f"{API}/contents/README_AR.md", {
            "message": "ورشة المركز 1.0.5",
            "content": base64.b64encode(readme).decode(),
            "branch": "main",
        }, timeout=120)
        _, ref = call("GET", f"{API}/git/ref/heads/main")
        parent_sha = ref["object"]["sha"]
        _, commit0 = call("GET", f"{API}/git/commits/{parent_sha}")
        base_tree = commit0["tree"]["sha"]
        print("seeded main:", parent_sha)

    tree_items = []
    for rel in source_files():
        raw = (ROOT / rel).read_bytes()
        _, blob = call("POST", f"{API}/git/blobs", {
            "content": base64.b64encode(raw).decode(),
            "encoding": "base64",
        }, timeout=120)
        tree_items.append({"path": rel.as_posix(), "mode": "100644",
                           "type": "blob", "sha": blob["sha"]})
        print("blob", rel.as_posix(), len(raw))
    payload = {"tree": tree_items}
    if base_tree:
        payload["base_tree"] = base_tree
    _, tree = call("POST", f"{API}/git/trees", payload, timeout=120)

    commit_payload = {"message": "ورشة المركز 1.0.5 — أزهار الربيع مول",
                      "tree": tree["sha"]}
    if parent_sha:
        commit_payload["parents"] = [parent_sha]
    _, commit = call("POST", f"{API}/git/commits", commit_payload)
    commit_sha = commit["sha"]
    print("commit:", commit_sha)

    if parent_sha:
        call("PATCH", f"{API}/git/refs/heads/main",
             {"sha": commit_sha, "force": False})
    else:
        call("POST", f"{API}/git/refs",
             {"ref": "refs/heads/main", "sha": commit_sha})
    print("main updated")

    status, tag_ref = call("GET", f"{API}/git/ref/tags/{TAG}", ok404=True)
    if status == 200:
        print("tag exists:", TAG, tag_ref["object"]["sha"])
    else:
        call("POST", f"{API}/git/refs",
             {"ref": f"refs/tags/{TAG}", "sha": commit_sha})
        print("tag created:", TAG, "-> Actions build should start")


def status_cmd():
    code, repo = call("GET", API, ok404=True)
    if code == 404:
        print("repo does not exist yet")
        return
    print("repo:", repo["full_name"], repo["html_url"])
    _, runs = call("GET", f"{API}/actions/runs?per_page=5")
    for run in runs.get("workflow_runs", []):
        print("run:", run["id"], run["name"], run["status"],
              run.get("conclusion"), run["html_url"])
    code, release = call("GET", f"{API}/releases/tags/{TAG}", ok404=True)
    if code == 404:
        print("release: not published yet")
    else:
        print("release:", release["tag_name"], release["html_url"])
        for asset in release.get("assets", []):
            print("asset:", asset["name"], asset["size"],
                  asset["browser_download_url"])


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "publish"
    {"publish": publish, "status": status_cmd}[cmd]()
