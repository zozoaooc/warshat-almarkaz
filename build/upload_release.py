#!/usr/bin/env python3
"""Create GitHub release v1.0.0 and upload installer + SHA-256."""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import add_surrogate_to_request, read_json_response

OWNER, REPO, TAG = "zozoaooc", "warshat-almarkaz", "v1.0.2"
API = f"https://api.github.com/repos/{OWNER}/{REPO}"
ROOT = Path(__file__).resolve().parent.parent
ASSETS = [ROOT / "dist" / "WarshatAlMarkaz-Setup-1.0.2.exe",
          ROOT / "dist" / "WarshatAlMarkaz-Setup-1.0.2.exe.sha256"]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused")


def call(method, url, payload=None, raw=None, content_type=None, timeout=300):
    data = raw if raw is not None else (
        json.dumps(payload).encode() if payload is not None else None)
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if content_type:
        req.add_header("Content-Type", content_type)
    elif data is not None:
        req.add_header("Content-Type", "application/json")
    add_surrogate_to_request(
        req, "custom.github",
        allowed_hosts=["api.github.com", "uploads.github.com"])
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as resp:
            return resp.status, read_json_response(resp)
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        if exc.code == 404:
            return 404, {}
        raise RuntimeError(f"GitHub {method} {url} -> HTTP {exc.code}: {body[:600]}")


def main():
    code, release = call("GET", f"{API}/releases/tags/{TAG}")
    if code == 404:
        _, release = call("POST", f"{API}/releases", {
            "tag_name": TAG,
            "name": "ورشة المركز 1.0.2",
            "body": "إصدار أول: إدارة صيانة القطع في أزهار الربيع مول — "
                    "استلام وباركود وطباعة A4 وحرارية ونسخ احتياطي وتحديث آمن.",
            "draft": True,
        })
        print("draft release created:", release["id"])
    else:
        print("release exists:", release["id"], "draft:", release["draft"])
    existing = {a["name"] for a in release.get("assets", [])}
    upload_url = release["upload_url"].split("{")[0]
    for asset in ASSETS:
        if asset.name in existing:
            print("asset exists:", asset.name)
            continue
        print("uploading", asset.name, asset.stat().st_size, "bytes")
        _, body = call("POST", f"{upload_url}?name={asset.name}",
                       raw=asset.read_bytes(),
                       content_type="application/octet-stream", timeout=600)
        print("uploaded:", body["name"], body["size"], body.get("digest"))
    if release["draft"]:
        _, release = call("PATCH", f"{API}/releases/{release['id']}",
                          {"draft": False})
        print("published:", release["html_url"])
    for asset in release.get("assets", []):
        print("asset:", asset["name"], asset["browser_download_url"])


if __name__ == "__main__":
    main()
