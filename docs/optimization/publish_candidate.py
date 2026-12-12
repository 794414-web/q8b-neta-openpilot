#!/usr/bin/env python3
"""Push only the dedicated optimization branch and open an idempotent draft PR.

Reuses the existing authorized Git credential helper in memory. Secrets and raw
credential subprocess output are never printed or saved. Does not alter any tag,
main, Release, asset or production device. Public state is checked before writes.
"""
from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

BRANCH = "optimization/339dc5d-contract-baseline"
BASE = "339dc5db481594ba7e08dede8b62255c0f727ffc"
API = "https://api.github.com/repos/794414-web/q8b-neta-openpilot"
URL = "https://github.com/794414-web/q8b-neta-openpilot.git"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    root, out = args.root.resolve(), args.out.resolve()
    if out.exists():
        parser.error("exclusive new publication receipt required")
    git = lambda *argv: subprocess.check_output(["git", "-C", str(root), *argv]).decode().strip()
    assert git("branch", "--show-current") == BRANCH
    assert not git("diff", "--name-only", "HEAD")
    head = git("rev-parse", "HEAD")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "q8b-optimization-candidate"}
    def api(path, method="GET", data=None):
        request = urllib.request.Request(API + path, data=json.dumps(data).encode() if data is not None else None,
                                         method=method, headers={**headers, "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    def snapshot():
        main = api("/commits/main")["sha"]
        tag = api("/git/ref/tags/q8b-snapshot-20261211")
        release = api("/releases/tags/q8b-snapshot-20261211")
        return {"main": main, "tag": tag["object"], "release_id": release["id"], "release_tag": release["tag_name"],
                "release_updated_at": release["updated_at"], "assets": [{k: a.get(k) for k in ("id", "name", "size", "digest", "updated_at")} for a in release["assets"]]}
    receipt = {"branch": BRANCH, "source_commit": head, "before": snapshot(), "execute": args.execute,
               "system_delivery_gate": "not fully passed: audit cap/stale/identity warnings retained"}
    assert receipt["before"]["main"] == BASE and receipt["before"]["tag"]["sha"] == BASE
    prs = api("/pulls?state=all&head=" + urllib.parse.quote("794414-web:" + BRANCH, safe="") + "&per_page=100")
    receipt["prior_prs"] = [{"number": p["number"], "state": p["state"], "draft": p["draft"], "url": p["html_url"], "head": p["head"]["sha"]} for p in prs]
    if args.execute:
        probe = subprocess.run(["git", "-c", "credential.interactive=false", "credential", "fill"],
                    input="protocol=https\nhost=github.com\n\n", capture_output=True, text=True, timeout=15,
                    env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
        fields = dict(line.split("=", 1) for line in probe.stdout.splitlines() if "=" in line)
        if probe.returncode or not fields.get("password"):
            receipt["authenticated"] = False
            receipt["limitation"] = "existing noninteractive credential unavailable; no external write attempted"
        else:
            headers["Authorization"] = "Bearer " + fields["password"]
            receipt["authenticated"] = True
            # Existing publication transport uses Python HTTPS with certificate
            # validation because this host's Git schannel cannot acquire credentials.
            transport = root.parent / "transport_deps"
            sys.path.insert(0, str(transport))
            import certifi
            import urllib3
            from dulwich import porcelain
            from dulwich.client import get_transport_and_path
            from dulwich.repo import Repo
            pool = urllib3.PoolManager(cert_reqs="CERT_REQUIRED", ca_certs=certifi.where(), timeout=urllib3.Timeout(connect=20, read=600))
            client, path = get_transport_and_path(URL, operation="push", username=fields.get("username", "x-access-token"), password=fields["password"], pool_manager=pool)
            refs = client.get_refs(path).refs
            ref = ("refs/heads/" + BRANCH).encode()
            remote = refs.get(ref)
            if remote and remote.decode() != head:
                subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", remote.decode(), head], check=True, capture_output=True)
            before_refs = {k: v for k, v in refs.items() if k == b"refs/heads/main" or k.startswith(b"refs/tags/")}
            if remote != head.encode():
                result = porcelain.push(str(root), URL, refspecs=[ref + b":" + ref], outstream=io.BytesIO(), errstream=io.BytesIO(),
                          username=fields.get("username", "x-access-token"), password=fields["password"], pool_manager=pool)
                assert all(v is None for v in result.ref_status.values())
            after_refs = client.get_refs(path).refs
            assert after_refs.get(ref) == head.encode()
            assert before_refs == {k: v for k, v in after_refs.items() if k == b"refs/heads/main" or k.startswith(b"refs/tags/")}
            receipt["pushed_branch"] = {"sha": head, "url": "https://github.com/794414-web/q8b-neta-openpilot/tree/" + urllib.parse.quote(BRANCH, safe="")}
            existing = next((p for p in prs if p["state"] == "open"), None)
            if existing:
                assert existing["draft"], "existing open PR is not draft; refusing state change"
                pr = api("/pulls/" + str(existing["number"]))
            else:
                pr = api("/pulls", "POST", {"title": "有限优化候选：模型路径、盲区局部CPU与可复现离线证据", "head": BRANCH, "base": "main", "draft": True,
                          "body": (root / "docs/optimization/PR_BODY.md").read_text(encoding="utf-8")})
            assert pr["draft"] and pr["head"]["sha"] == head
            receipt["draft_pr"] = {"number": pr["number"], "url": pr["html_url"], "draft": pr["draft"], "head": pr["head"]["sha"]}
            receipt["ci_url"] = "https://github.com/794414-web/q8b-neta-openpilot/actions?query=branch%3A" + urllib.parse.quote(BRANCH, safe="")
    receipt["after"] = snapshot()
    assert receipt["before"] == receipt["after"], "historical publication changed during candidate upload"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(receipt, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
