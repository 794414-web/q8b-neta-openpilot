# t7 性能组独立审查

**Mode:** Full Sweep（review→test→debt→audit；本轮仅报告，不修实现）  
**Scope:** t3 最新正式交付、唯一生产算法改动及消费者、t3/t5 原始基准与 t1 固定口径。  
**Reviewer:** review，t7 attempt `cc049891-1699-4baf-b387-6f5866ff97ba`。  
**Verdict:** **needs_revision**，阻断项 **V-T3-001（high）**。局部纯算法的行为与收益证据可保留，但当前原采集器在正式隔离条件下失败，不能进入集成放行。

## Findings

**V-T3-001 — R1 Linux 采集器把合法空状态字段当作必有 token（Warning；任务严重性 high）**

Symptom: [benchmark:62](<../../tools/optimization/benchmark.py#L62>)的 `proc_sample` 遍历 `/proc/self/status` 所有冒号行，在[70](<../../tools/optimization/benchmark.py#L70>)无条件执行 `value.strip().split()[0]`。无补充组的进程可合法输出空 `Groups:`。t5 隔离降权 `setgroups([])` 后，原工具的采样线程在[158](<../../tools/optimization/benchmark.py#L158>)和主路径最终采样在[193](<../../tools/optimization/benchmark.py#L193>)均因 IndexError 失败。精确被审工具 SHA 是 `5698d9a526a6512adb1f02ecba0f5a008926a1fd5d1c54d37a86d99cfbbc972c`。

Source: *Code Complete* — Defensive Programming / error-handling discipline；*The Art of Unit Testing* — completeness of boundary tests。义务来自[t1 独立 Linux 隔离/测量契约](<BENCHMARK.md#L35>)与 t3 P1 的可复测测量基座：合法 `/proc` 状态应能采集所需资源，采集失败必须可见，不能记成低内存/零资源。

Consequence: 第一轮 baseline worker exit1，stdout 为空，没有生成原工具本次可比较的资源样本；原工具 P1 的独立复现门没有通过。该后果是完整的隔离测量路线被阻断，而非车辆代码失败或已证数据安全事件，Brooks 校准为 Warning；任务采用 high 以阻止该候选测量工具直接集成。旧环境的 30 对样本仍有其局部适用范围，本失败不能反向伪造成旧样本未执行；t5 用另一采集器取得的成功也不能抵销原工具失败。

Remedy / requiredFix: 原实现组修正真实 `proc_sample`，容忍无关字段的合法空值（可只解析需要字段），同时对 VmRSS/VmHWM/Threads 等必要字段缺失/非法值给明确可见失败；不能把缺失资源默认记0或静默丢样。加入会执行真实解析路径的空 Groups、其他无关空字段、必要字段缺失/非法值回归，确认 sampler 异常不会被误记为有效结果。随后在与 t5 相同 mount/net/PID namespace、chroot、uid/gid65534、setgroups([]) 前提下重跑**原工具** A/B，记录新工具/source/input SHA、退出码、计数和资源样本。保留全部旧30对/改前30轮/失败日志/补充采样，修复复测写新目录；不得改分母、配置、事件数或用 t5 替身令原门变绿。修复由自动 repair/review 流程分配，review 未改实现。

Witness（已有实测）：[t5 原 worker 完整失败回执](<../../tools/optimization/independent_tests/evidence/run-20261212-t5a/linux/00-baseline-failure.json>) SHA `42b885b0400491227a0cb5f2ebaec9aec6d87c3d6bd9b2a29bb1d0d8860b6185`，exit1，两个原行号 traceback；[外层 namespace 非零回执](<../../tools/optimization/independent_tests/evidence/run-20261212-t5a/namespace-command.json>)保留；[t5 报告](<verification.md#L17>)未掩盖失败。本报告末尾的独立 AST 见证执行原函数本体，以完全相同 VmRSS/VmHWM/Threads/Pss，分别输入 `Groups: 65534` 与 `Groups:`；前者返回正常资源字典，后者 IndexError（include_pss True/False 均失败）。这是只替换文件读取边界的诊断，不以 fake 结果冒充实际 Linux 资源。

## 验收对应

| 正式标准（原顺序） | 判定与证据 |
| --- | --- |
| 完整 diff/消费者限于 P1/P2/最多一个 P3；合法输出/异常/时间顺序保持；未冻结生命周期规则保留残余 | **passed**。唯一生产 diff 为 RadarBlindspot._is_row 两个局部读取和整数比较；原阈值、顺序、floor、异常/早退保留；没有 P3。读全部测量/测试文件和 _detect_side/update/参数写入消费者。t3/t5 特征与72k fake-clock结果支持行为等价，队列/线程/cap/drop未改。 |
| 固定分母/输入/多轮可复算，micro/paced/W5分开、unknown和20/10不降 | **failed**。历史原样本可复算、全局unknown和阈值诚实；但 V-T3-001 阻断当前原测量器按规定隔离环境复现。补充采集不可替代原门。 |
| 无删功能、降频、降质量、增延迟、混淆、外移逻辑/配置作弊；无收益则原实现 | **passed**。局部 profile 和原/独立30对均支持16/256点及完整单侧检测的CPU收益；不据未改函数波动认领优化。拒绝过单遍异常变化，模型/依赖/协议未删，雷达AST447→449没有假报简化。 |
| 注释与测试保护单位/边界/所有权/失败语义，结构化退回缺陷、不自修 | **failed**。生产注释及行为测试合适；测量器未保护合法空字段、在正式隔离域失败，须按 V-T3-001 修复。此次只写本报告并结构化提交finding。 |

## 改动及行为因果核对

已完整阅读[真实生产 diff 对应方法](<../../selfdrive/carrot/blindspot_radar_lib.py#L313>)、[全部15项测试](<../../selfdrive/carrot/tests/test_runtime_characterization.py>)、[AST/fake seam](<../../tools/optimization/runtime_harness.py>)、[输入生成器](<../../tools/optimization/make_runtime_inputs.py>)、[原采集器](<../../tools/optimization/benchmark.py>)、[profile/候选实验](<../../tools/optimization/profile_runtime.py>)、[负载/生命周期见证](<../../tools/optimization/characterize_load.py>)、[原汇总器](<../../tools/optimization/summarize_runtime.py>)及[t3 正文](<runtime-results.md>)。对 t5 的[自有补充采集器](<../../tools/optimization/independent_tests/run_micro.py#L53>)检查了真实 /proc 字段限定与两侧一致替换，明确其性质仍是补充。

生产调用链是 `_is_row`→被[_detect_side](<../../selfdrive/carrot/blindspot_radar_lib.py#L339>)分别用于静止/运动距离→[update](<../../selfdrive/carrot/blindspot_radar_lib.py#L542>)左右检测/保持/发布。参数字典由同更新线程持有；运行时[_sync_ui_params](<../../selfdrive/carrot/blindspot_radar_lib.py#L481>)在检测前运行，相关CLI赋值在循环前，SR后台只写自身帧，未发现另一个线程并发改 long_min/bin_size 的本仓库调用。局部读取不跨帧缓存；不把任意自定义 dict/元素副作用当已支持协议域。普通实际距离/合法参数的 max/min 求值顺序、floor和提前返回未改变；整数 cur/best 由同一初值递推，比较替代 max 的结果一致。

原 tests 对同一精确 baseline/candidate 函数体做穷举、负箱宽/零箱宽、阈值、空/重复/有洞/顺序、None/NaN/inf、SR开关/超时、命令/位图和异常部分更新；没有 mock `_is_row`。t5 另对3000组随机合法参数、完整消费者/时序/8192位图再次取证。单遍候选 `ds[0]` 在空输入/min_points0时把原 ValueError 变 IndexError，已在[原实验回执](<../../tools/optimization/evidence/p2-experiments.json>)拒绝；最终仍保留 min/max 分箱前顺序。

对样本数量、原始时延以及源身份的本次检查可用下方只读复核器重复：原60份A/B加30份改前压缩时延，补充60份，共150份，均重算SHA/数量/P95/P99/成功事件。没有重跑长时性能、生产服务/网络/设备，未调用会覆盖旧日志的原汇总器或原CLI。修复前不修改原JSON结论；本报告负责明确新增失败与旧结果范围。

## 资源证据的适用范围

本次独立复核器已执行 exit0：150份压缩原时延逐一SHA/计数/P95/P99匹配；3项局部CPU每批30对的中位数与10000次seed339 bootstrap均与原记录精确一致；72000点解压全量trace逐字节相同。对原解析函数的对照调用正常，空Groups两次均IndexError，与t5实际exit1因果一致。此“复核器成功”表示审查结论可重复，不能记为原采集器修复通过。

审过的t3正式112文件按POSIX路径排序，以`{path,bytes,sha256}`数组的`json.dumps(rows,sort_keys=True,ensure_ascii=False,separators=(",",":"))` UTF-8字节（无末尾换行）绑定，集合SHA-256为`1b3c64ad1fa082e18526c8532a3b87b8ee962a734e63d15aad44c06af5f3a3b7`。报告自身最终SHA单独记录t7 terminal。该身份包括旧样本，不吸纳后续repair产物；t1/t10系统artifact identity工具警告仍保留，外部SHA不表示警告已消除。

固定输入 seed339，SHA `d47abc4b5659a50f90879bc30773dac9d9bed354e1c98d76aedd84d9ef31153c`。改前捕获只有baseline30轮；原A/B30对与t5补充30对每侧各30轮，均为同输入、每工作负载10080事件、每侧每指标302400时延、1000调用预热，两批各自按A-B/B-A交替。原时延全量保留，计时空循环原值与扣除值分列，RSS/PSS来自/proc而非分配计数。采样线程和时延数组计入CPU/峰值；VmHWM只是单进程 lifetime，高位峰/树PSS/cgroup/温度/频率等未测部分没有伪造。

| 局部 CPU B/A 中位数 | t3 原30对 | t5 独立补充30对 | 判断 |
| --- | ---: | ---: | --- |
| row16 | 约0.7065 | 约0.7034 | 支持约29%局部CPU节省，无10倍 |
| row256 | 约0.8056 | 约0.8082 | 支持约19%局部CPU节省，无10倍 |
| radar_side256 | 约0.9373 | 约0.9342 | 支持约6%局部CPU节省，无10倍 |
| RSS/PSS/线程 | 约1/1/1 | 约1/1/1 | 没有10倍下降；不以CPU收益冒充内存收益 |

两批环境各自同机配对、均为WSL x86_64；并未将跨批机器/采集器差异做倍率。原30对在其已执行成功的环境范围仍有效，t5空Groups失败证明的是其**兼容/复现缺口**。t5新采集器只换/proc叶、保留原worker/jobs与事件/配置，对局部收益提供独立支持；不使原工具自动合格。未改函数的微小CPU或P99波动不算成果，row0区间跨1，全部样本保留，不能挑最快一次。

1/8/64客户端×24000点共72000是假时间功能回放；每场景2400命令、2400心跳、12000发布、6000雷达、0丢弃，不能当真实1200秒运行或UDP并发容量。默认micro不是[t1的7×1200s paced](<BENCHMARK.md#L41>)，W5缺同版真实输入、完整无设备环境，始终unknown。

## 固定分母与残余

Python结构代理基线全仓336287、业务45125、目标6879。t3候选静态快照全仓338390、业务45209、目标6963；t5加入后续工具又有更大的全源码总量，快照时间与工具纳入范围不同已分列。单独生产雷达447→449，业务阈值2256.25，明显未达到20倍；全语言业务语义量仍unknown。新增工具/fixture不算业务节约，外移规则仍须归原业务范围；本轮没有外移生产规则。

固定payload仍745828214B、122资产599228061B、全部.pkl/.onnx模型333265287B；模型>payload/10=74582821.4B，保留全部模型时该逻辑磁盘10倍不可达。实际安装、allocated、venv/驱动/缓存与完整冷下载仍unknown；压缩包声明长度不能当端到端实收字节或压缩熵证明。全局内存/CPU≤B/10仍unknown而未达验证门，不自降目标。

生命周期残余不因本轮优化消失：[非法首包64新IP](<../../tools/optimization/evidence/load-candidate.json>)后clients0但队列/active64；慢消费者100000条FIFO积压/maxsize0；正常已登记4worker三轮清理成功不能抵消新IP无界增长。strict index/epoch、丢弃/回压规则未获合同；本轮未改队列、worker、缓存生命周期、锁、超时/时钟、参数优先级、模型/native或采样/发布频率。W3短写/fsync写后失败、旧GET可写等现状继续保留，不能当参数事务安全认证。

review/test/debt/audit均仅限上述源码与证据：发现一个测量失败原因，不重复登记成另一“缺测试”finding；没有把全仓未审维度填满评分。Composite unavailable。现轮1，fix applied0；交自动repair loop修V-T3-001后须新的独立review，不以本报告的局部认可越过测量门。

## 只读复核与独立反例

以下标准库代码从仓库根运行；对proc_sample的调用仅用fake读取，不访问参数/网络/设备，不加载模型或导入工程。它执行被审源函数本体来证明缺陷，并复算全部原样本；最终输出的 `witness_original_collector_failed=true` 是预期复现，不是测量通过。脚本通过只说明此审查证据成立，t7 verdict仍needs_revision。

<!-- t7-readonly-verifier-v1 -->
```python
from pathlib import Path
from types import SimpleNamespace
import ast
import copy
import gzip
import hashlib
import json
import math
import random
import statistics
import subprocess

ROOT = Path.cwd().resolve()
BASE = "339dc5db481594ba7e08dede8b62255c0f727ffc"
TOOL = ROOT / "tools/optimization/benchmark.py"
TOOL_SHA = "5698d9a526a6512adb1f02ecba0f5a008926a1fd5d1c54d37a86d99cfbbc972c"

def h(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def load(path):
    return json.loads(path.read_text(encoding="utf-8"))

def percent(values, q):
    return sorted(values)[math.ceil(len(values) * q) - 1]

assert h(TOOL) == TOOL_SHA
node = next(n for n in ast.parse(TOOL.read_bytes()).body if isinstance(n, ast.FunctionDef) and n.name == "proc_sample")
readings = {"/proc/self/status": "Name:\tpython3\nGroups:\t65534\nVmRSS:\t123 kB\nVmHWM:\t456 kB\nThreads:\t2\n",
            "/proc/self/smaps_rollup": "Pss:\t99 kB\n"}
class FakePath:
    def __init__(self, name):
        self.name = name
    def read_text(self):
        return readings[self.name]
ns = {"Path": FakePath, "sys": SimpleNamespace(platform="linux"), "UNKNOWN": "unknown"}
exec(compile(ast.Module(body=[node], type_ignores=[]), str(TOOL), "exec"), ns)
assert ns["proc_sample"]() == {"rss_bytes": 123*1024, "pss_bytes": 99*1024, "hwm_bytes": 456*1024, "threads": 2}
readings["/proc/self/status"] = readings["/proc/self/status"].replace("Groups:\t65534", "Groups:\t")
exceptions = []
for include_pss in (False, True):
    try:
        ns["proc_sample"](include_pss)
    except IndexError as error:
        exceptions.append(type(error).__name__)
    else:
        raise AssertionError("expected original collector empty-Groups failure")
assert exceptions == ["IndexError", "IndexError"]
failure_path = ROOT / "tools/optimization/independent_tests/evidence/run-20261212-t5a/linux/00-baseline-failure.json"
failure = load(failure_path)
assert h(failure_path) == "42b885b0400491227a0cb5f2ebaec9aec6d87c3d6bd9b2a29bb1d0d8860b6185"
assert failure["exit_code"] == 1 and failure["stdout"] == ""
assert failure["stderr"].count("IndexError: list index out of range") == 2

# Only one original production method changed; every other module AST node is equal.
RADAR = "selfdrive/carrot/blindspot_radar_lib.py"
base_raw = subprocess.check_output(["git", "-C", str(ROOT), "show", BASE + ":" + RADAR])
base_tree, candidate_tree = ast.parse(base_raw), ast.parse((ROOT / RADAR).read_bytes())
base_class = next(n for n in base_tree.body if isinstance(n, ast.ClassDef) and n.name == "RadarBlindspot")
candidate_class = next(n for n in candidate_tree.body if isinstance(n, ast.ClassDef) and n.name == "RadarBlindspot")
old = next(n for n in base_class.body if isinstance(n, ast.FunctionDef) and n.name == "_is_row")
new = next(n for n in candidate_class.body if isinstance(n, ast.FunctionDef) and n.name == "_is_row")
rest = copy.deepcopy(candidate_tree)
rest_class = next(n for n in rest.body if isinstance(n, ast.ClassDef) and n.name == "RadarBlindspot")
rest_class.body = [copy.deepcopy(old) if isinstance(n, ast.FunctionDef) and n.name == "_is_row" else n for n in rest_class.body]
assert ast.dump(base_tree, include_attributes=False) == ast.dump(rest, include_attributes=False)
functions = []
for function in (old, new):
    namespace = {}
    exec(compile(ast.Module(body=[function], type_ignores=[]), RADAR, "exec"), namespace)
    functions.append(namespace["_is_row"])
fixture_path = ROOT / "tools/optimization/fixtures/runtime-inputs.json"
fixture = load(fixture_path)
assert h(fixture_path) == "d47abc4b5659a50f90879bc30773dac9d9bed354e1c98d76aedd84d9ef31153c"
init = next(n for n in base_class.body if isinstance(n, ast.FunctionDef) and n.name == "__init__")
defs = next(n.value for n in ast.walk(init) if isinstance(n, ast.Assign) and any(isinstance(t, ast.Attribute) and t.attr == "detect_params" for t in n.targets))
keys = {"min_points", "long_min", "bin_size", "min_span", "use_continuous_bins", "min_continuous_bins"}
params = {ast.literal_eval(k): ast.literal_eval(v) for k, v in zip(defs.keys, defs.values) if ast.literal_eval(k) in keys}
def outcome(function, distances, config):
    try:
        return ("value", function(SimpleNamespace(detect_params=config), distances))
    except Exception as error:
        return ("error", type(error).__name__, str(error))
for row in fixture["rows"]:
    p = {**params, **row["params"]}
    assert outcome(functions[0], row["distances"], p) == outcome(functions[1], row["distances"], p)

original = load(ROOT / "docs/optimization/runtime-results.json")
pre = load(ROOT / "tools/optimization/evidence/prechange-results.json")
micro_root = ROOT / "tools/optimization/independent_tests/evidence/run-20261212-t5b-micro/linux"
independent = load(micro_root / "micro.json")
assert original["input_sha256"] == pre["input_sha256"] == independent["input_sha256"] == h(fixture_path)
assert original["source_hashes"] == independent["source_hashes"]
for side, files in original["source_hashes"].items():
    for name, sha in files.items():
        raw = subprocess.check_output(["git", "-C", str(ROOT), "show", BASE + ":" + name]) if side == "baseline" else (ROOT / name).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == sha, name
for name, sha in original["tool_hashes"].items():
    assert h(ROOT / "tools/optimization" / name) == sha
for row in original["evidence"].values():
    assert h(ROOT / row["path"]) == row["sha256"]
for name, sha in independent["tool_hashes"].items():
    path = ROOT / "tools/optimization" / name if name != "run_micro.py" else ROOT / "tools/optimization/independent_tests" / name
    assert h(path) == sha

raw_count = 0
recomputed = {}
resource_recomputed = {}
for label, data in (("t3_prechange", pre), ("t3_original", original), ("t5_supplement", independent)):
    runs = data["runs"]
    assert len(runs) == (30 if label == "t3_prechange" else 60)
    for run in runs:
        artifact = run["raw_latency_artifact"]
        path = micro_root / artifact["path"] if label == "t5_supplement" else ROOT / artifact["path"]
        assert h(path) == artifact["sha256"]
        raw = json.loads(gzip.decompress(path.read_bytes()))
        assert set(raw) == set(run["workloads"])
        for name, stamps in raw.items():
            metric = run["workloads"][name]
            assert len(stamps) == metric["accepted"] == metric["processed"] == 10080
            assert metric["failed"] == metric["dropped"] == 0
            assert metric["latency_ns"]["p95"] == percent(stamps, .95)
            assert metric["latency_ns"]["p99"] == percent(stamps, .99)
        raw_count += 1
    if label == "t3_prechange":
        assert all(run["side"] == "baseline" for run in runs)
        continue
    pairs = []
    for index in range(30):
        chunk = runs[index*2:index*2+2]
        assert [r["side"] for r in chunk] == (["baseline", "candidate"] if index % 2 == 0 else ["candidate", "baseline"])
        pair = {r["side"]: r for r in chunk}
        assert pair["baseline"]["behavior_sha256"] == pair["candidate"]["behavior_sha256"]
        assert pair["baseline"]["environment"] == pair["candidate"]["environment"]
        pairs.append(pair)
    ratios = {}
    for name in ("row_16", "row_256", "radar_side_256"):
        values = [pair["candidate"]["workloads"][name]["cpu_seconds"] / pair["baseline"]["workloads"][name]["cpu_seconds"] for pair in pairs]
        rng = random.Random(339)
        boot = sorted(statistics.median(rng.choices(values, k=30)) for _ in range(10000))
        expect = data["comparison"]["summary"][name]
        assert statistics.median(values) == expect["cpu_ratio"]["median"]
        assert [boot[249], boot[9749]] == expect["paired_bootstrap_95_ci"]
        ratios[name] = {"median_B_over_A": statistics.median(values), "ci95": [boot[249], boot[9749]]}
    recomputed[label] = ratios
    def proc_values(run):
        samples = run["resource_samples"]
        values = lambda key: [row[key] for row in samples if isinstance(row[key], (int, float))]
        return {"rss_median_bytes": statistics.median(values("rss_bytes")),
                "pss_median_bytes": statistics.median(values("pss_bytes")),
                "threads_max": max(values("threads")), "threads_after": run["residual_threads"]}
    resources = {}
    for name in ("rss_median_bytes", "pss_median_bytes", "threads_max", "threads_after"):
        a = [proc_values(pair["baseline"])[name] for pair in pairs]
        b = [proc_values(pair["candidate"])[name] for pair in pairs]
        ratio = statistics.median(y / x for x, y in zip(a, b))
        resources[name] = {"baseline_median": statistics.median(a), "candidate_median": statistics.median(b), "B_over_A": ratio}
        if label == "t3_original":
            expected = original["validated_summary"]["memory_single_worker_including_harness"][name]
            assert expected["baseline_median"] == statistics.median(a)
            assert expected["candidate_median"] == statistics.median(b)
            assert expected["B_over_A"]["median"] == ratio
    resource_recomputed[label] = resources
load_a = load(ROOT / "tools/optimization/evidence/load-baseline.json")
load_b = load(ROOT / "tools/optimization/evidence/load-candidate.json")
assert load_b["baseline_equal"] and load_a["load"] == load_b["load"]
assert load_a["lifecycle"] == load_b["lifecycle"]
assert sum(c["counts"]["ticks"] for c in load_b["load"]) == 72000
for data in (load_a, load_b):
    artifact = ROOT / data["raw_trace"]["path"]
    assert h(artifact) == data["raw_trace"]["sha256"]
assert gzip.decompress((ROOT / load_a["raw_trace"]["path"]).read_bytes()) == gzip.decompress((ROOT / load_b["raw_trace"]["path"]).read_bytes())
team = load(ROOT.parents[1] / ".agent-teams/q8b-repository-optimization/team.json")
task = next(t for t in team["tasks"] if t["id"] == "t3")
rows = []
for name in sorted(p.removeprefix("q8b_publish_20261211/repo/") for p in task["changedPaths"]):
    path = ROOT / name
    rows.append({"path": name, "bytes": path.stat().st_size, "sha256": h(path)})
assert len(rows) == 112
set_sha = hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
assert set_sha == "1b3c64ad1fa082e18526c8532a3b87b8ee962a734e63d15aad44c06af5f3a3b7"
print(json.dumps({"review_evidence_checks_passed": True, "raw_files_checked": raw_count,
                  "witness_original_collector_failed": True, "witness_exceptions": exceptions,
                  "recomputed_cpu": recomputed, "resources": resource_recomputed,
                  "load_ticks": 72000, "t3_delivery_files": len(rows), "t3_delivery_sha256": set_sha,
                  "benchmark_sha256": h(TOOL), "runtime_result_sha256": h(ROOT / "docs/optimization/runtime-results.json"),
                  "independent_micro_sha256": h(micro_root / "micro.json"),
                  "verdict": "needs_revision", "files_written": False}, ensure_ascii=True, indent=2))
```
