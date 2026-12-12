#!/usr/bin/env python3
"""Read public GitHub metadata only. Does not fetch Git objects or alter refs/releases."""
from datetime import datetime, timezone
import json
from pathlib import Path
import urllib.error
import urllib.request

root = Path(__file__).resolve().parent
base = "https://api.github.com/repos/794414-web/q8b-neta-openpilot"
result = {"captured_at_utc": datetime.now(timezone.utc).isoformat(), "credential_used": False, "requests": []}
for suffix in ("/git/ref/heads/main", "/git/ref/tags/q8b-snapshot-20261211", "/releases/tags/q8b-snapshot-20261211"):
    receipt = {"url": base + suffix, "method": "GET"}
    try:
        req = urllib.request.Request(base + suffix, headers={"User-Agent": "q8b-optimization-read-only", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=30) as response:
            data = json.load(response)
            receipt["http_status"] = response.status
            receipt["etag"] = response.headers.get("ETag")
        if "/releases/" in suffix:
            receipt["data"] = {k: data.get(k) for k in ("id", "html_url", "tag_name", "target_commitish", "draft", "prerelease", "published_at", "updated_at")}
            receipt["data"]["assets"] = [{k: asset.get(k) for k in ("id", "name", "size", "digest", "browser_download_url", "created_at", "updated_at")} for asset in data.get("assets", [])]
        else:
            receipt["data"] = {k: data.get(k) for k in ("ref", "object")}
        receipt["status"] = "passed"
    except (OSError, ValueError, urllib.error.URLError) as exc:
        receipt.update(status="unknown", error=str(exc))
    result["requests"].append(receipt)
out = root / "evidence" / "baseline" / "remote-public.json"
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(result, ensure_ascii=False, indent=2))
