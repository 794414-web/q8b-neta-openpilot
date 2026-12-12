# t1 冻结需求内容身份独立复核

**Mode:** Full Sweep（按 review→test→debt→audit 复核需求/证据，生产修复 0）  
**Scope:** t1 的 25 个冻结文件及其不可变基线输入；t10 仅新增本报告与[身份清单](<requirements-identity.json>)。  
**Reviewer:** review；任务 t10；attempt `02b8042f-f9c5-40dd-b8bf-2868960476bd`。  
**核验结论:** pass（仅限需求/基线身份）；独立 21/21 静态检查通过，无冻结文件漂移。

本次独立重新阅读并绑定 t1 当前字节，不改写原 t1 terminal `completed / pass`。本报告的通过范围仅为“需求/基线版本可追溯、指标和未知边界一致”；不代表生产功能、性能目标、安装、native safety、固件或车辆安全通过。捕获时间使用 UTC ISO 8601，工作区日期上下文为 Asia/Shanghai。

## 验收对应

| t10 验收标准（原顺序） | 逐项复核与结论证据 |
| --- | --- |
| 逐项读 t1 交付的 CONTRACT、BENCHMARK、IMPLEMENTATION_PLAN、DIAGNOSIS、BASELINE 和 t1-validation，核对输入 SHA、范围、兼容面、20/10 目标及 unknown 与任务修订一致，不把现状测试当安全认证。 | 已逐行阅读上述六份及 README、workloads、六个采集/验证脚本；对照 t1 五项原 acceptanceResults 和 t2/t3/t4 正式 revisions。独立复算结果填入身份清单的 `independent_checks`，其性质为静态身份/结构统计，未重新执行工程。 |
| 对当前完整 t1 文档及其证据文件生成内容绑定身份，区分 t1 冻结文件与随后各组新增文件，保留原 t1 terminal verdict 不改；若存在漂移或矛盾给具体文件行号与必要修复。 | `frozen_artifacts` 为原 t1 changedPaths 的 25 项；前 24 项与 t1-validation 自带清单逐字节比对，另显式绑定 t1-validation 自身。`observed_post_t1_artifacts` 单独记录采样时随后新增文件，永不自动加入 t1 集合。本报告哈希保存在 JSON，JSON 最终哈希另写 t10 terminal 证据，避免自引用。 |

## 输入与边界核对

1. 版本以完整 Git commit `339dc5db481594ba7e08dede8b62255c0f727ffc` 为准，[BASELINE:9](<BASELINE.md#L9>)与[工作负载:4](<workloads.json#L4>)一致。t1 的公开 API 记录只说明其采样时 main/tag/Release 状态，本任务不重新请求外网，也不把 API 声明的附件 digest 当成独立下载校验。不可变 Git tree 与全部冻结证据的输入 SHA 由下方复核器重算。
2. [CONTRACT:7](<CONTRACT.md#L7>)保留 schema、服务/端口/消息、参数 key/单位/默认/优先级、模型/native、车型与失败码；[功能矩阵](<CONTRACT.md#L13>)分别列实现、缺陷、执行层级与 unknown。[时序/失败策略](<CONTRACT.md#L30>)保留顺序、不等 index、None/0、0.6/1/2/3 秒边界及 wall/monotonic 差异，没有把软件 engaged 或 controls_allowed 升格成物理授权。兼容面证据为 255 参数、9 模型目录、15 ordinal/type 字段和 86 服务；下方以基线 blob 再提取字面量逐值比较。
3. [BENCHMARK:7](<BENCHMARK.md#L7>)区分全仓、第一方业务、目标模块、运行、磁盘与下载分母；Python AST 336287/54042/45125/6879 仅为结构代理，[BASELINE:50](<BASELINE.md#L50>)明确其限度。第一方业务规则、表、生成器和候选新增代码不能外移漏计；全语言语义业务量、语义重复决策、W5 及全局 RSS/PSS/CPU/时延等仍为 unknown。
4. [BENCHMARK:62](<BENCHMARK.md#L62>)和[workloads:109](<workloads.json#L109>)保持业务量 ≤B/20，以及内存、CPU、磁盘、下载各 ≤B/10。固定 payload 745828214 B、122 资产 599228061 B、全部模型 333265287 B；模型已超过 payload/10=74582821.4 B，保留全部字节时该逻辑磁盘目标不可达。实际 allocated disk、完整安装和压缩下载另立口径，不据未压缩下界推断压缩熵。W1–W4 为 planned synthetic，完整展开流未知；[BENCHMARK:31](<BENCHMARK.md#L31>)规定新增 fixture 先固定哈希并补基线后才比较候选。
5. [IMPLEMENTATION_PLAN:9](<IMPLEMENTATION_PLAN.md#L9>)及[55](<IMPLEMENTATION_PLAN.md#L55>)与 captain 的 t2 revision（epoch ms `1797072363619`）一致：仅隔离构建工具和现状 characterization，生产授权/TX/RX/FWD、原 test_neta 均不改；原测试必须执行并保留失败，不能要求修改策略或断言使其变绿。D05 非 dict 拒绝是后续提案，本轮 S2 只刻画现状。[DIAGNOSIS:75](<DIAGNOSIS.md#L75>)同样保留该边界；其[112](<DIAGNOSIS.md#L112>)的修复依赖顺序须结合[正式分配限制](<IMPLEMENTATION_PLAN.md#L3>)阅读，不构成生产 JSON 修复授权。
6. t3 revision（`1797073091703`）与[有限 P1–P3](<IMPLEMENTATION_PLAN.md#L11>)一致：测量基座、证据支持的纯几何候选及最多一个私有映射/同帧快照；队列容量、丢弃/回压、worker 策略没有新协议，不在本轮改动。t4 revision（`1797073137699`）与[F1–F3](<IMPLEMENTATION_PLAN.md#L14>)一致：显式四路径 handoff、只读诊断、独立 aarch64 fresh 安装或真实缺口；不得新增未知 backend/metadata 的不兼容拒绝/回退，不能用 x86/原 venv 认证安装成功。
7. [t1-validation](<evidence/baseline/t1-validation.json#L9>)的 21 项 passed 是当时需求文件、身份与语法终检；[existing-checks](<evidence/baseline/existing-checks.json#L8>)的退出码 `[1,1,0,0]` 和两个 23 项 Windows 链接失败完整保留。[13 个 AST traces](<evidence/baseline/contract-witnesses.json#L8>)未导入工程/打开 socket/模型；[DIAGNOSIS:29](<DIAGNOSIS.md#L29>)将 native hook 见证标为静态预测，[BASELINE:71](<BASELINE.md#L71>)将历史编译失败单列。D01–D05 仍为残余，没有安全认证或部署许可。

## 内容身份与集成使用

`frozen_set_sha256 = 6be713c8339fc3e69a70c09d0964773dcd347d1dbe833800a0b792ba8d226bdd`，共 25 个文件、7052681 B。独立检查读取了全部 4035 个不可变 Git blob（含 23 个链接文本）、2833 个源码计量输入，重新解析 1525 个 Python 文件的 AST 语句代理，重算四视图汇总、固定 payload 与模型下界，并重新哈希 122 资产和 30 个原未跟踪文件。CC 数仅核对冻结逐函数证据的汇总，未另行重算复杂度算法；兼容面则从原始 blob 再提取并逐值匹配。原 t1 terminal 投影 SHA-256 为 `734f862280782d03955ff97628acdd5bcf445be166bac5af94d91e6f909be27d`。

集合哈希的输入是按 POSIX 仓库相对路径排序的 25 条 `{path,bytes,sha256}`，使用 `json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":"))` 的 UTF-8 字节；不加末尾换行。每文件 SHA-256 直接针对磁盘原始字节，不转换 CRLF/BOM，不依赖 mtime。终检文件自身固定为 `ee484498b0eab6361669b897e15e551227bdf42b1c62f150243cb59d51b68e9e`，它避免“先改文件、再重写旧清单”被静默接受。

集成时从[身份清单](<requirements-identity.json>)读取固定集合并逐项复算；任一缺失/类型变化/长度或 SHA 不符即使该需求身份失效，须另立内容复核。随后各组的结果、工具、测试以及 t10 两份报告均不属于 t1 冻结集合；不能重跑会覆盖证据或递归吸纳新文件的[validate_t1](<validate_t1.py#L124>)来更新原终检。t1 原记录保持原样，本任务以独立 terminal 绑定新报告；没有尝试修改原任务或凭猜测补 changedPaths。

## 四维复核与 Findings

| 维度 | 本轮证据与范围 | 处置 |
| --- | --- | --- |
| review | 六份正文、README/workloads、源/证据 SHA、正式合同修订、兼容域和指标分母 | 无生产变更；不把功能存在解释成效果/安全通过 |
| test | 逐项阅读原终检、采集/验证器、AST 见证与原检查回执；独立核对固定身份及可重算结构量 | 不运行会写回旧证据的采集器；旧失败与未测项保留 |
| debt | 检查同一指标/边界在合同、计划、账本、JSON 间是否分叉，未知历史维护成本保留 | 不按语法重复或文件大小发明收益/优先级 |
| audit | 跟踪“基线 Git/blob→采集器→证据→正文→后续正式合同”的依赖与所有者 | 固定 t1 集合，后续新增文件独立归属，不能回写分母 |

本轮需求身份范围内未发现阻断漂移或矛盾，Findings=[]。独立初检 21/21 通过；最终只读 verify 另加“已捕获集合/报告/原 terminal 一致”检查，共 22 项。D01–D05 是 t1 已披露残余，不在本次修复或重新认证范围。原任务 deliverables 中的早期建议文件名不作为遗漏判据；当前交付映射为 requirements→[CONTRACT](<CONTRACT.md>)、baseline→[BASELINE](<BASELINE.md>)/[summary](<evidence/baseline/summary.json>)、feature-matrix→[CONTRACT 矩阵](<CONTRACT.md#L13>)、findings→[DIAGNOSIS](<DIAGNOSIS.md>)，本任务严格按显式指定的六份文件及 t1 实际 changedPaths 复核。

Final Health Dashboard：本次是需求身份复核，无生产 PR diff；PR skipped，整仓 Architecture/Debt/Test unassessed。**Composite unavailable**，未运行数值评分或创建额外 history 文件。上述局部需求门可以独立完成，不从未评估的整仓维度发明安全结论。

## 可重复的独立核验

在仓库根目录使用 CPython 3.12 标准库运行下方代码。它只读取固定 t1 文件、Git 对象和普通资产；子进程仅为只读 Git，不导入工程、不连接设备/网络、不调用安装器或原采集器。`inspect` 仅输出观察；`capture` 仅写本任务 JSON；默认 `verify` 只读验证已捕获身份。脚本的断言仅服务本需求身份门，不能替代行为测试或安全验收。读取的 `.agent-teams` 状态仅作任务归属/修订证据，不写回。

本次实际执行命令、exit、捕获时刻与检查明细记入 JSON 的 `capture_command` / `independent_checks` 和 t10 terminal。未来脱离本工作区重跑时可不提供 team 目录：保存的合同快照仍可审阅，但应由集成者核对当前正式合同；源码、冻结文件和证据的检查仍必须全部通过。

<!-- identity-verifier-v1 -->
```python
import ast
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import warnings

ROOT = Path.cwd().resolve()
HERE = ROOT / "docs/optimization"
EV = HERE / "evidence/baseline"
BASE = "339dc5db481594ba7e08dede8b62255c0f727ffc"
VALIDATION_SHA = "ee484498b0eab6361669b897e15e551227bdf42b1c62f150243cb59d51b68e9e"
REPORT = HERE / "requirements-identity-review.md"
IDENTITY = HERE / "requirements-identity.json"
MODE = globals().get("identity_mode", "verify")
assert MODE in {"inspect", "capture", "verify"}
checks = []


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def checked_path(name):
    p = Path(name)
    assert not p.is_absolute() and ".." not in p.parts
    path = ROOT / p
    assert path.is_file() and not path.is_symlink(), name
    assert path.resolve().is_relative_to(ROOT), name
    return path


def identity(name):
    raw = checked_path(name).read_bytes()
    return {"path": name, "bytes": len(raw), "sha256": digest(raw)}


def check(name, condition, evidence):
    checks.append({"criterion": name, "status": "passed" if condition else "failed",
                   "evidence": evidence})
    assert condition, (name, evidence)


def git(*argv):
    result = subprocess.run(["git", "-C", str(ROOT), *argv],
                            capture_output=True, check=True)
    return result.stdout


validation_path = "docs/optimization/evidence/baseline/t1-validation.json"
validation_bytes = checked_path(validation_path).read_bytes()
check("t1 validation bytes independently pinned", digest(validation_bytes) == VALIDATION_SHA,
      {"sha256": digest(validation_bytes), "bytes": len(validation_bytes)})
validation = json.loads(validation_bytes)
expected = sorted(validation["new_file_manifest"], key=lambda r: r["path"])
assert len(expected) == 24 and len({r["path"] for r in expected}) == 24
assert all(r["path"].startswith("docs/optimization/") for r in expected)
actual = [identity(r["path"]) for r in expected]
check("all 24 manifest entries retain exact bytes", actual == expected,
      {"count": len(actual), "drift": [a["path"] for a, b in zip(actual, expected) if a != b]})
frozen = sorted(actual + [identity(validation_path)], key=lambda r: r["path"])
frozen_names = {r["path"] for r in frozen}
frozen_root = digest(canonical(frozen))
check("25-file frozen set complete", len(frozen) == 25,
      {"count": len(frozen), "bytes": sum(r["bytes"] for r in frozen),
       "frozen_set_sha256": frozen_root})
check("original terminal check receipt remains 21 passed",
      validation["passed"] is True and len(validation["checks"]) == 21
      and all(c["status"] == "passed" for c in validation["checks"]),
      {"count": len(validation["checks"]), "meaning": "historical requirements check, not safety sign-off"})
for row in frozen:
    path = checked_path(row["path"])
    if path.suffix == ".json":
        load(path)
    elif path.suffix == ".py":
        ast.parse(path.read_bytes(), filename=row["path"])
check("all frozen JSON parses and authored Python syntax parses", True,
      {"json": sum(r["path"].endswith(".json") for r in frozen),
       "python": sum(r["path"].endswith(".py") for r in frozen)})

summary = load(EV / "summary.json")
entries = load(EV / "git-tree.json")
metrics = load(EV / "source-metrics.json")
assets = load(EV / "assets.json")
untracked = load(EV / "untracked-preserved.json")
surfaces = load(EV / "compatibility-surfaces.json")
witnesses = load(EV / "contract-witnesses.json")
workload = load(HERE / "workloads.json")
check("immutable baseline commit matches all specifications",
      git("rev-parse", BASE).decode().strip() == BASE == summary["ref"] == workload["baseline_sha"], BASE)
raw_tree = git("ls-tree", "-rz", BASE)
listed = {}
for raw in raw_tree.split(bytes([0])):
    if raw:
        metadata, name = raw.split(bytes([9]), 1)
        mode, kind, oid = metadata.decode().split()
        listed[name.decode("utf-8")] = (mode, kind, oid)
check("git tree paths modes and oids match frozen ledger",
      len(entries) == len(listed) == 4035
      and all(listed.get(e["path"]) == (e["mode"], e["kind"], e["git_oid"]) for e in entries),
      {"entries": len(entries)})

# The batch pipe verifies the full immutable tree without touching candidate source.
process = subprocess.Popen(["git", "-C", str(ROOT), "cat-file", "--batch"],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE)
blobs = {}
try:
    for entry in entries:
        assert entry["kind"] == "blob"
        process.stdin.write((entry["git_oid"] + chr(10)).encode("ascii"))
        process.stdin.flush()
        header = process.stdout.readline().decode("ascii").split()
        assert len(header) == 3 and header[0] == entry["git_oid"] and header[1] == "blob"
        raw = process.stdout.read(int(header[2]))
        assert len(raw) == int(header[2]) and process.stdout.read(1) == bytes([10])
        assert len(raw) == entry["bytes"] and digest(raw) == entry["sha256"], entry["path"]
        if entry["mode"] == "120000":
            assert raw.decode("utf-8") == entry["link_text"]
        blobs[entry["path"]] = raw
finally:
    process.stdin.close()
    returncode = process.wait(timeout=30)
    process.stdout.close()
assert returncode == 0
check("all immutable baseline blobs match frozen sha256 and sizes", True,
      {"blobs": len(blobs), "symlinks": sum(e["mode"] == "120000" for e in entries)})
source_input = digest("".join(sorted(r["path"] + chr(0) + r["sha256"] + chr(10) for r in metrics)).encode())
check("source input fingerprint matches immutable metric inputs",
      source_input == summary["source_input_sha256"] == workload["workloads"][0]["input_sha256"]
      and all(digest(blobs[r["path"]]) == r["sha256"] and len(blobs[r["path"]]) == r["bytes"] for r in metrics),
      {"source_files": len(metrics), "sha256": source_input})
check("collector and release manifest input hashes match",
      summary["script_sha256"] == digest((HERE / "collect_baseline.py").read_bytes())
      and summary["manifest_sha256"] == digest(blobs["release_support/files.json"]),
      {"collector_sha256": summary["script_sha256"], "manifest_sha256": summary["manifest_sha256"]})

pyrows = [r for r in metrics if r["path"].endswith(".py")]
with warnings.catch_warnings():
    warnings.simplefilter("ignore", SyntaxWarning)
    for row in pyrows:
        raw = blobs[row["path"]]
        if b"future_fstrings" in raw[:200]:
            raw = raw.replace(b"coding: future_fstrings", b"coding: utf-8", 1).replace(b"coding=future_fstrings", b"coding=utf-8", 1)
        tree = ast.parse(raw, filename=row["path"])
        docs = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
                first = node.body[0]
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                    docs.add(id(first))
        count = sum(isinstance(n, ast.stmt) and id(n) not in docs for n in ast.walk(tree))
        assert count == row["ast_statements_excluding_docstrings"], row["path"]
views = {}
for key, predicate in {
    "global_all_tracked_python": lambda r: True,
    "first_party_all_python": lambda r: r["first_party_by_frozen_rule"],
    "first_party_authored_business_candidate_python": lambda r: r["category"] == "authored_business_candidate",
    "target_all_python": lambda r: r["target"],
}.items():
    rows = [r for r in pyrows if predicate(r)]
    functions = [f for r in rows for f in r["functions"]]
    views[key] = {"files": len(rows), "ast_statements_excluding_docstrings": sum(r["ast_statements_excluding_docstrings"] for r in rows),
                  "functions": len(functions), "cc_proxy_sum": sum(f["cc_proxy"] for f in functions),
                  "cc_proxy_max": max(f["cc_proxy"] for f in functions)}
    assert all(summary["scopes"][key][k] == v for k, v in views[key].items())
check("Python statement proxy independently reparsed and four views consistent", True,
      {"views": views, "cc_note": "CC is aggregated from pinned per-function evidence, not independently recomputed",
       "multi_language_semantics": "unknown"})

manifest = json.loads(blobs["release_support/files.json"])
original_assets = {a["path"]: a for a in manifest["files"] if a.get("asset")}
assert len(manifest["files"]) == summary["manifest_entries"] == 4156
assert len(original_assets) == len(assets) == 122
for asset in assets:
    original = original_assets[asset["path"]]
    assert all(asset[k] == v for k, v in original.items())
    observed = identity(asset["path"])
    assert observed["bytes"] == asset["size"] == asset["observed_size"]
    assert observed["sha256"] == asset["sha256"] == asset["observed_sha256"]
    assert asset["match"] and not asset["tracked_at_ref"]
check("122 retained runtime assets independently rehashed", True,
      {"assets": len(assets), "bytes": sum(a["size"] for a in assets)})
for row in untracked:
    observed = identity(row["path"])
    assert observed["bytes"] == row["bytes"] and observed["sha256"] == row["sha256"] and row["listed_asset"]
check("30 original untracked identities retained", len(untracked) == 30,
      {"count": len(untracked), "new_candidate_files": "excluded from original-file equality test"})
regular = sum(e["bytes"] for e in entries if e["mode"] != "120000")
asset_bytes = sum(a["size"] for a in assets)
models = sum(a["size"] for a in assets if a["path"].endswith((".pkl", ".onnx")))
payload = regular + asset_bytes
check("fixed logical payload and preserved-model lower bound recomputed",
      regular == 146600153 and asset_bytes == 599228061 and models == 333265287
      and payload == 745828214 and models > payload / 10,
      {"regular_bytes": regular, "asset_bytes": asset_bytes, "model_bytes": models,
       "payload_bytes": payload, "disk_target_bytes": payload / 10,
       "maximum_model_floor_factor": payload / models,
       "actual_install_allocated_disk_and_cold_download": "unknown"})

# Re-extract literals from immutable blobs; never execute a project module.
def literal(path, name):
    tree = ast.parse(blobs[path], filename=path)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == name:
            return ast.literal_eval(node.value)
    raise AssertionError((path, name))

for key in (surfaces["source_sha256"], witnesses["inputs_sha256"]):
    assert all(digest(blobs[p]) == sha for p, sha in key.items())
base_defs = literal("selfdrive/carrot/cfif.py", "CONFIG_DEFS")
extra_defs = literal("selfdrive/carrot/cfif.py", "APILOT_DEFS")
assert {**base_defs, **extra_defs} == surfaces["cfif"]["definitions"]
assert literal("selfdrive/modeld/modeld.py", "MODEL_NAMES") == surfaces["model_names"]
services_tree = ast.parse(blobs["cereal/services.py"])
registry = next(n for n in services_tree.body if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.target.id == "_services")
assert [ast.literal_eval(k) for k in registry.value.keys] == surfaces["service_names"]
body = re.search(r"struct AmapNavi\s+(@0x[0-9a-f]+)\s*\{([^}]+)\}", blobs["cereal/custom.capnp"].decode(), re.S)
fields = [{"name": n, "ordinal": int(o), "type": t} for n, o, t in re.findall(r"(\w+)\s+@(\d+)\s*:\s*(\w+);", body[2])]
assert body[1] == surfaces["amap_navi"]["schema_id"] and fields == surfaces["amap_navi"]["fields"]
check("compatibility and witness input hashes bind exact baseline literals",
      len({**base_defs, **extra_defs}) == 255 and len(surfaces["model_names"]) == 9
      and len(fields) == 15 and len(surfaces["service_names"]) == 86,
      {"parameters": 255, "model_directories": 9, "fields": 15, "services": 86})
existing = load(EV / "existing-checks.json")
exits = [r["exit_code"] for r in existing["checks"]]
errors = [json.loads(r["stdout"])["errors"] for r in existing["checks"][:2]]
check("existing Windows failure receipts remain failures",
      exits == [1, 1, 0, 0] and all(len(e) == 23 and all("expected Linux symlink" in x for x in e) for e in errors),
      {"exit_codes": exits, "error_counts": list(map(len, errors)), "rerun": False})
check("AST witnesses remain explicitly synthetic and limited",
      witnesses["passed"] and len(witnesses["traces"]) == 13
      and not any(witnesses[k] for k in ("project_imported", "hardware_opened", "socket_opened")),
      {"traces": 13, "meaning": "historical excerpts only; not native, integration or safety certification"})
remote = load(EV / "remote-public.json")
requests = remote["requests"]
release = requests[2]["data"]
check("historical public GET snapshot matches baseline without new network calls",
      not remote["credential_used"] and len(requests) == 3
      and all(r["method"] == "GET" and r["http_status"] == 200 for r in requests)
      and all(r["data"]["object"]["sha"] == BASE for r in requests[:2])
      and release["target_commitish"] == BASE and release["id"] == 478476688
      and release["draft"] is False and release["prerelease"] is True,
      {"captured_at_utc": remote["captured_at_utc"], "release_id": release["id"], "new_network_calls": 0})
check("20/10 targets and unknown runtime results remain frozen",
      workload["target_ratios"] == {"business_effective_logic": .05, "memory": .1, "cpu": .1, "disk": .1, "download": .1}
      and not workload["quality_regression_allowed"] and workload["global_runtime_result"] == "unknown"
      and all(w["status"] == "planned" and "unknown" in w["expanded_input_sha256"] for w in workload["workloads"][1:5])
      and workload["workloads"][5]["status"] == "blocked"
      and all("unknown" in v for v in summary["runtime_metrics"].values()),
      {"ratios": workload["target_ratios"], "W1_W4": "planned synthetic", "W5": "blocked/unknown"})

# An immutable task projection avoids treating other agents' progress as document drift.
team_path = ROOT.parents[1] / ".agent-teams/q8b-repository-optimization/team.json"
source_terminal = None
contract_snapshots = []
if team_path.is_file():
    tasks = {t["id"]: t for t in load(team_path)["tasks"]}
    original = tasks["t1"]
    source_terminal = {k: original[k] for k in ("id", "status", "verdict", "attempt", "attemptId", "updatedAt", "changedPaths", "acceptanceResults", "commandsRun", "output")}
    check("original t1 terminal pass and exact 25-path ownership preserved",
          original["status"] == "completed" and original["verdict"] == "pass"
          and set(p.removeprefix("q8b_publish_20261211/repo/") for p in original["changedPaths"]) == frozen_names
          and len(original["acceptanceResults"]) == len(original["acceptance"]) == 5
          and all(r["criterion"] == c and r["status"] == "passed" for r, c in zip(original["acceptanceResults"], original["acceptance"])),
          {"attempt_id": original["attemptId"], "original_verdict": original["verdict"], "acceptance_results": 5,
           "canonical_terminal_sha256": digest(canonical(source_terminal)), "task_state_written": False})
    for task_id, at in (("t2", 1797072363619), ("t3", 1797073091703), ("t4", 1797073137699)):
        task = tasks[task_id]
        assert any(r["by"] == "captain" and r["at"] == at for r in task["revisions"])
        projection = {k: task[k] for k in ("id", "objective", "inScope", "outOfScope", "acceptance", "verify", "revisions")}
        contract_snapshots.append({"task_id": task_id, "canonical_sha256": digest(canonical(projection)), "contract": projection})
    check("formal t2/t3/t4 revision provenance captured", True,
          [{"task_id": s["task_id"], "sha256": s["canonical_sha256"]} for s in contract_snapshots])
else:
    assert MODE == "verify", "capture requires read-only access to the original task record"

# Exact freeze membership is independent of new files written by parallel groups.
self_names = {"docs/optimization/requirements-identity-review.md", "docs/optimization/requirements-identity.json"}
subsequent = []
for path in sorted(HERE.rglob("*")):
    if path.is_file() and not path.is_symlink():
        name = path.relative_to(ROOT).as_posix()
        if name not in frozen_names | self_names:
            subsequent.append(identity(name))
report_identity = identity("docs/optimization/requirements-identity-review.md")
observation = {
    "schema": "q8b-t1-requirements-content-identity-v1",
    "captured_at_utc": datetime.now(timezone.utc).isoformat(),
    "review_task": "t10", "reviewer": "review",
    "review_attempt_id": "02b8042f-f9c5-40dd-b8bf-2868960476bd",
    "review_verdict": "pass",
    "acceptanceResults": [
        {"criterion": "逐项读t1交付的CONTRACT、BENCHMARK、IMPLEMENTATION_PLAN、DIAGNOSIS、BASELINE和t1-validation，核对输入SHA、范围、兼容面、20/10目标及unknown与任务修订一致，不把现状测试当安全认证。",
         "status": "passed",
         "evidence": "六份指定文件及README/workloads/采集器已逐项阅读；独立核对Git输入、兼容字面量、固定分母、20/10与unknown；t2/t3/t4正式修订已快照。本结论不认证安全或性能。"},
        {"criterion": "对当前完整t1文档及其证据文件生成内容绑定身份，区分t1冻结文件与随后各组新增文件，保留原t1 terminal verdict不改；若存在漂移或矛盾给具体文件行号与必要修复。",
         "status": "passed",
         "evidence": "原24项清单逐字节匹配并绑定终检自身，共25项；哈希见frozen_artifacts/frozen_set_sha256；随后文件分离；原t1 terminal投影保持completed/pass。本范围未发现需修复的漂移/矛盾。"},
    ],
    "findings": [],
    "baseline_commit": BASE, "source_input_sha256": source_input,
    "repository_observation": {
        "head": git("rev-parse", "HEAD").decode().strip(),
        "main": git("rev-parse", "main").decode().strip(),
        "branch": git("branch", "--show-current").decode().strip(),
        "meaning": "current refs are observation only; frozen inputs are always the exact baseline commit",
    },
    "verdict_scope": "requirements content identity and frozen boundaries only; no production or safety sign-off",
    "frozen_set_sha256": frozen_root,
    "hash_algorithm": "SHA-256 of raw file bytes; canonical sorted manifest as documented in Markdown",
    "frozen_artifacts": frozen,
    "source_terminal": source_terminal,
    "formal_contract_snapshots": contract_snapshots,
    "review_report": report_identity,
    "observed_post_t1_artifacts": subsequent,
    "post_t1_policy": "observation only; never added to t1 freeze or denominator; later group verdicts remain separate",
    "t10_artifact_paths": sorted(self_names),
    "independent_checks": checks,
    "production_logic_executed": False, "project_imported": False,
    "network_or_device_calls": 0, "t1_artifacts_written": False, "team_state_written": False,
}
if MODE == "capture":
    observation["capture_command"] = "CPython -I -B: extract identity-verifier-v1 Python block from requirements-identity-review.md; identity_mode=capture; cwd=repository root"
    IDENTITY.write_text(json.dumps(observation, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8", newline="\n")
elif MODE == "verify":
    captured = load(IDENTITY)
    check("captured frozen set, report and original terminal still match",
          captured["frozen_artifacts"] == frozen and captured["frozen_set_sha256"] == frozen_root
          and captured["review_report"] == report_identity
          and (source_terminal is None or captured["source_terminal"] == source_terminal)
          and (not contract_snapshots or captured["formal_contract_snapshots"] == contract_snapshots)
          and len(captured["acceptanceResults"]) == 2
          and all(r["status"] == "passed" for r in captured["acceptanceResults"]),
          {"identity_json_sha256": digest(IDENTITY.read_bytes()), "frozen_set_sha256": frozen_root,
           "report_sha256": report_identity["sha256"]})
print(json.dumps({"mode": MODE, "passed": True, "checks": len(checks), "frozen_files": len(frozen),
                  "frozen_set_sha256": frozen_root, "report_sha256": report_identity["sha256"],
                  "subsequent_files_seen": len(subsequent),
                  "checks_detail": checks}, ensure_ascii=True, indent=2))
```
