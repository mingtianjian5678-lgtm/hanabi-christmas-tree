from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


ROOT = Path(__file__).resolve().parent
DRAFT_FILE = ROOT / "shared-draft.json"
MAX_DRAFT_BYTES = 20 * 1024 * 1024
DRAFT_KEY = "hanabi-developer-draft-v1"
DRAFT_LOCK = threading.Lock()
PUBLISH_LOCK = threading.Lock()
PUBLIC_SHARE_URL = (
    "https://mingtianjian5678-lgtm.github.io/"
    "hanabi-christmas-tree/share.html"
)
ALLOWED_ORIGIN = "https://mingtianjian5678-lgtm.github.io"
GITHUB_OWNER = "mingtianjian5678-lgtm"
GITHUB_REPO = "hanabi-christmas-tree"
GITHUB_BRANCH = "share-data"
GITHUB_TOKEN = os.environ.get("HANABI_GH_TOKEN", "").strip()
SAVE_ID_PATTERN = re.compile(r"^[a-z0-9-]{8,48}$")


def read_shared_draft() -> dict | None:
    try:
        value = json.loads(DRAFT_FILE.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def github_json(url: str, method: str = "GET", payload: dict | None = None) -> dict:
    if not GITHUB_TOKEN:
        raise RuntimeError("HANABI_GH_TOKEN is not configured")
    body = None
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "User-Agent": "HanabiSnapshot/1.0",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    request = Request(url, data=body, headers=headers, method=method)
    with urlopen(request, timeout=45) as response:
        return json.loads(response.read())


def publish_snapshot(save_id: str, draft: dict) -> str:
    if not SAVE_ID_PATTERN.fullmatch(save_id):
        raise ValueError("Invalid save id")
    encoded = base64.b64encode(
        json.dumps(draft, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).decode("ascii")
    endpoint = (
        f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}"
        f"/contents/snapshots/{save_id}.json"
    )
    payload = {
        "message": f"Publish Hanabi snapshot {save_id}",
        "content": encoded,
        "branch": GITHUB_BRANCH,
    }
    last_error = None
    with PUBLISH_LOCK:
        for attempt in range(3):
            try:
                github_json(endpoint, method="PUT", payload=payload)
                return f"{PUBLIC_SHARE_URL}?id={save_id}"
            except (HTTPError, URLError, TimeoutError, ValueError, RuntimeError) as error:
                last_error = error
                if attempt < 2:
                    time.sleep(1 + attempt)
    raise RuntimeError(f"Snapshot upload failed: {last_error}")


def sync_script() -> bytes:
    return f"""
<script>
(() => {{
  window.HANABI_SHARE_URL = "https://mingtianjian5678-lgtm.github.io/hanabi-christmas-tree/share.html";
  window.HANABI_SAVE_API = location.origin + "/api/draft";
  window.HANABI_FRESH_START = true;
  window.HANABI_LOCAL_GESTURE_ASSETS = true;
  const key = {json.dumps(DRAFT_KEY)};
  const originalSetItem = Storage.prototype.setItem;
  Storage.prototype.setItem = function(name, value) {{
    originalSetItem.call(this, name, value);
    if (name === key) {{
      fetch("./api/draft", {{
        method: "POST",
        headers: {{ "Content-Type": "application/json" }},
        body: value
      }}).catch(() => {{}});
    }}
  }};
  document.addEventListener("DOMContentLoaded", () => {{
    const saveButton = document.querySelector("#export");
    if (saveButton) {{
      saveButton.textContent = "保存并复制链接";
      saveButton.title = "同步保存并把欣赏网址复制到剪贴板";
    }}
  }});
}})();
</script>
""".encode("utf-8")


class ShareHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self) -> None:
        origin = self.headers.get("Origin", "")
        if origin == ALLOWED_ORIGIN:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def do_OPTIONS(self) -> None:
        if urlparse(self.path).path != "/api/draft":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "600")
        self.end_headers()

    def do_GET(self) -> None:
        path = unquote(urlparse(self.path).path)
        if path == "/api/draft":
            draft = read_shared_draft()
            if draft is None:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            body = json.dumps(draft, ensure_ascii=False).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/developer.html":
            file_path = ROOT / "developer.html"
            try:
                body = file_path.read_bytes()
            except OSError:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            injection = sync_script()
            if injection:
                marker = b"</head>"
                body = body.replace(marker, injection + marker, 1)
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        super().do_GET()

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/draft":
            self.send_error(HTTPStatus.NOT_FOUND)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_error(HTTPStatus.BAD_REQUEST)
            return
        if length <= 0 or length > MAX_DRAFT_BYTES:
            self.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return

        try:
            payload = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeDecodeError):
            self.send_error(HTTPStatus.BAD_REQUEST)
            return
        save_id = payload.get("id") if isinstance(payload, dict) else None
        draft = payload.get("draft") if isinstance(payload, dict) and "draft" in payload else payload
        if not isinstance(draft, dict):
            self.send_error(HTTPStatus.BAD_REQUEST)
            return
        photos = draft.get("photos")
        if photos is not None and (not isinstance(photos, list) or len(photos) > 12):
            self.send_error(HTTPStatus.BAD_REQUEST)
            return

        if save_id is not None:
            if not isinstance(save_id, str) or not SAVE_ID_PATTERN.fullmatch(save_id):
                self.send_error(HTTPStatus.BAD_REQUEST)
                return
            try:
                share_url = publish_snapshot(save_id, draft)
            except RuntimeError as error:
                print(f"Snapshot publish failed: {error}", flush=True)
                self.send_error(HTTPStatus.BAD_GATEWAY)
                return
            body = json.dumps(
                {"ok": True, "id": save_id, "shareUrl": share_url},
                ensure_ascii=False,
            ).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        temporary = DRAFT_FILE.with_suffix(".tmp")
        with DRAFT_LOCK:
            temporary.write_text(
                json.dumps(draft, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8",
            )
            os.replace(temporary, DRAFT_FILE)

        body = b'{"ok":true}'
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 4182), ShareHandler)
    print("Hanabi share server: http://127.0.0.1:4182", flush=True)
    server.serve_forever()
