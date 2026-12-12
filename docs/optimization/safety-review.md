# t6 安全组独立审查

**Mode:** Full Sweep（按 review→test→debt→audit 核对有限构建/现状诊断；实现修复 0）  
**Scope:** t2 revision2 / attempt2 的 20 个正式交付文件、相应基线/候选输入及 t5 独立安全重演；本任务仅写本报告。  
**Reviewer:** review；t6 attempt `b08b71cf-ec4a-43f6-97f5-7b25648b1378`。  
**Verdict:** pass，Findings=[]。此判定仅接受无生产行为变化的离线构建工具与现状证据，不认证安全策略正确、Q8B/aarch64 可用、固件匹配或可上车。

## 审查结论及验收对应

| 正式验收标准（原顺序） | 独立证据及判定 |
| --- | --- |
| 审查工具/测试变更及输入 SHA，生产 NETA 控制器、注册、授权、TX/RX/FWD、限幅和固件源码保持精确基线，未借桩绕过决策 | 已读完整 tracked diff、全部新增 authored 文件、原策略和原测试；独立复算基线 637 / 候选 645 文件 manifest，原文件仅 libsafety SConscript 改变，另外 636 输入保持。对 t1 tree 的 opendbc/panda、pandad、manager、schema 等保护域再次逐字节检查；候选本次新库与原 C 同 flags 新库字节一致。passed。 |
| 核对强制重建完整证据，区分既有 putui 与旧失败，不以旧库冒充 | t2 与 t5 各自新隔离副本的构建 argv、环境、完整 stdout/stderr、退出码、库缺失起点、第二次 compile/link、mtime 和加载路径一致。还从 t5 两个 scratch 目录直接读取二进制再哈希，均为下文同 SHA。fake_stm 既有 putui 未改。passed。 |
| 新 characterization 执行当前 C，记录初始化、193、bus0/2、FWD/helpers，仅认证现状 | 9 项 native 测试直接调用未插桩 CFFI 库，另独立编译 observer；observer 继续调用真实 helper、原样返回，关键输入对照未插桩 TX/状态。4 项接收测试为明确 AST/fake transport；原始日志和 t5 复验 13/13。矩阵详见下文。passed。 |
| 原 test_neta 不改并实际执行，失败/未知可追溯，不弱化或选策略使绿 | 原测试 SHA 为 `39dff29f3659bfec2419341af8ea6041d59015a0c31c0fe09a61446875cd34b1`。t2/t5 双方完整命令 exit1（导入阶段）；显式方法额外回放 7 项、6 fail/1 pass、exit1，继承项仍 unknown。没有 xfail/skip/改断言。passed。 |
| 注释、构建边界和中文诊断准确；不可接受缺陷结构化退回，不自修 | 注释解释本地 bus、原始计数/单位、合成时间、observer 与固件区别、原失败和父构建选项保留；运行边界明确。本轮未发现新增不可接受问题；D01/D05 继续作为已披露基线残余，不在本轮擅改。passed。 |

依据为[冻结合同](<CONTRACT.md#L28>)、[有限 S1/S2 分配](<IMPLEMENTATION_PLAN.md#L9>)及 t2/t6 正式修订。t2 最新合同展开为 20 个具体文件，原失败没有通过更名/改断言排除。t5 的 [V-T3-001](<verification.md#L17>)属于性能采集器，由后续 t7 独立裁决，本审查不替其放行。

## 完整改动与消费者

已读 [SConscript](<../../opendbc_repo/opendbc/safety/tests/libsafety/SConscript>)、[scons 适配器](<../../opendbc_repo/opendbc/safety/tests/libsafety/scons.py>)、[runner](<../../opendbc_repo/opendbc/safety/tests/optimization/run_native_diagnosis.py>)、[observer](<../../opendbc_repo/opendbc/safety/tests/optimization/neta_observer.c>)、[native characterization](<../../opendbc_repo/opendbc/safety/tests/optimization/test_neta_characterization.py>)、[接收 characterization](<../../opendbc_repo/opendbc/safety/tests/optimization/test_receive_characterization.py>)、[原断言回放](<../../opendbc_repo/opendbc/safety/tests/optimization/replay_original_assertions.py>)、[汇总器](<../../opendbc_repo/opendbc/safety/tests/optimization/summarize_native.py>)和[复现说明](<../../opendbc_repo/opendbc/safety/tests/optimization/README.md>)全部正文。检查消费者包括 opendbc 的 [SConstruct](<../../opendbc_repo/SConstruct>) / [SConscript](<../../opendbc_repo/SConscript>)、原 [libsafety C 入口](<../../opendbc_repo/opendbc/safety/tests/libsafety/safety.c>)、[CFFI 加载器](<../../opendbc_repo/opendbc/safety/tests/libsafety/libsafety_py.py#L61>)、[测试 helper](<../../opendbc_repo/opendbc/safety/tests/libsafety/safety_helpers.h>)、[safety 注册/公共 helper](<../../opendbc_repo/opendbc/safety/safety.h>)、[NETA policy](<../../opendbc_repo/opendbc/safety/safety/safety_neta.h>)及[原 test_neta](<../../opendbc_repo/opendbc/safety/tests/test_neta.py>)。

生产代码中实际执行行为不变。唯一原有文件改动是给 standalone SCons 注册默认 false 的 coverage 选项，以及该文件 CRLF→LF；其余 flags/目标不变。若父工程已注册 coverage，try/GetOption 成功后保留原值。新增小写适配器只在 opendbc 根目录且明确 PYTHONPATH 包含 libsafety/私有 SCons 时提供 `python -m scons -B`，把两个节点设为 AlwaysBuild；不宣称任意 cwd、纯净 PYTHONPATH 都能同样运行。coverage/ubsan/mutation/Darwin 分支本轮没有独立执行样本，不能从默认 Linux 构建推导它们通过。

```mermaid
graph TD
  R[隔离 runner] -->|执行| A[scons 适配器]
  A -->|调度| S[标准 SCons / 原默认 flags]
  S -->|编译| C[原 safety.c 与生产头文件]
  T[现状测试] -->|CFFI 加载| L[本次新建未插桩 libsafety]
  C --> L
  T -->|独立编译/对照| O[observer 测试库]
  O -->|原样返回| H[真实公共 helper]
  F[原完整 unittest] -->|独立记录失败| U[导入阻断 / 继承项 unknown]
```

`run_native_diagnosis` 外层 exit0 是“构建/现状诊断必要步骤成功”，并非原策略测试通过。它在[143](<../../opendbc_repo/opendbc/safety/tests/optimization/run_native_diagnosis.py#L143>)明确将原完整套件和原断言回放非零结果独立保留；正文、JSON 和 t5 均没有把该外层成功转成安全通过。默认构建异常不被 stub；原测试导入缺口没有用 fake Params 绕过后称全套件通过。

## 本次重建证据及独立交叉核验

最终只读复核通过：923 个生产保护路径均保持基线，645 个候选输入无漂移。20 项 t2 正式交付的 `{path,bytes,sha256}` 以 POSIX 路径排序后，用 `json.dumps(rows,sort_keys=True,ensure_ascii=False,separators=(",",":"))` UTF-8（无末尾换行）求得集合 SHA-256 `dfad6d1e5ab5af335f8e3caf46a37327388659170f464d790b4873479bfe3e57`，可供集成绑定本次审过的确切字节。报告本身 SHA 记录于 t6 terminal，避免自引用。t1/t10 仍有工具层 artifact identity 警告；外部 hash 不等于该警告已消除，本任务不重建需求门。

审查自身只读检查的两次初始错误也保留：一次 Windows 默认 GBK 读取中文 JSON 失败，改成显式 UTF-8 后通过；一次重建 review diff 时按字符串排序，与原 WindowsPath 大小写排序不同而触发断言，改为原汇总记录的路径顺序后逐字节通过。这两次均未写被审文件或执行工程，不是实现者构建/测试失败；正文中的候选回执 SHA 也已用实际汇总值校正后再核验。

基线 commit 固定 `339dc5db481594ba7e08dede8b62255c0f727ffc`，候选是未提交工作树，HEAD 自身不表示候选内容。基线输入集合 SHA 为 `f5508e40f9938163576c931e916916922cac7ef02c6a1f14ad9f611c54846885`；候选为 `003ca8e6acf9dceb7fab2055bbfd321b194eb70a1e9bb9a1dc18a9f91c0490ab`；runner 为 `3fe16c50263e89ebdf145c55cd69b3d902c3ee1b70f7fbf735b88ce538f86e9b`。t2/t5 的这两个 manifest 完全相同，当前 645 输入 SHA 全匹配；原 637 文件中仅获准 SConscript 不同。

[基线 t2 原回执](<../../opendbc_repo/opendbc/safety/tests/optimization/evidence/baseline/native.json>) SHA `3bf3544ee00052923e820b62018cdc482435308129ca46f75f54d08073050a81`；[候选 t2 原回执](<../../opendbc_repo/opendbc/safety/tests/optimization/evidence/candidate/native.json>) SHA `0d644435af45905b605059f3462c0c84e0c6d0edc1cea8e855557010b50e2cf7`（下方复核器再按汇总保存的 SHA 校验）。[t5 基线回执](<../../tools/optimization/independent_tests/evidence/run-20261212-t5a/native-baseline.json>) SHA `3d9c3ecb701433e18df8d1d048b407865a8f958f064bca3f5a9cca99f1964fd9`；[t5 候选回执](<../../tools/optimization/independent_tests/evidence/run-20261212-t5a/native-candidate.json>) SHA `d0d19eeb888958f8e027278504c9a8e818b5843464d56c093c7a824096d57f42`。previous-* 初期失败回执保留，未覆盖删除。

| 路线 | 实际 argv / 结果 | 解释 |
| --- | --- | --- |
| 精确基线小写命令 | `python -m scons -B .../libsafety.so` → exit1，No module named scons | Linux 模块名区分大小写，原命令确实失败 |
| 精确基线大写命令 | `python -m SCons -B .../libsafety.so` → exit2，coverage AttributeError | 解析构建规则时失败，尚未 C 编译。不能把它写成 C/putui 编译失败 |
| 基线参考库 | 原 SConscript flags / include，`gcc -c safety.c` 再 `gcc -shared safety.os` → 0/0 | 原 C/头字节未改；单列直接 gcc 参考路径，不称原 SCons 已通过 |
| 候选原命令两次 | 小写适配器下每次 stdout 都含 gcc `-c` 和 `-shared`，均 exit0，mtime 前进 | 首次库/对象缺失；第二次已有产物仍实际编译、链接 |
| 实际加载 | CFFI 指向该 scratch `/work/source/.../libsafety.so`，SHA 与新库一致 | 不加载旧 `.so.new`、`.so.rebuild` 或快照库 |

四份未插桩参考/候选库（t2 与 t5）均为 **149576 B，SHA `a90295777f14611dd6572f8d20309e3cc6f92cd39dc9d0d42173ce82dec36b41`**。本审查还直接读取 t5 两个 WSL scratch 文件，重哈希再次相同。t2 原 5 份快照库与 t1 资产逐项匹配，没有以重编产物覆盖它们。当前 [fake_stm:21](<../../opendbc_repo/opendbc/safety/board/fake_stm.h#L21>)本来已有 putui，SHA `8e0b42f354fb9400fa490e87bba603c0b8c89a80d3199977e4626ab6c21fdc7f`，基线/候选一致。

环境是 WSL Ubuntu24.04、Linux x86_64、CPython3.12.3/GCC13.3.0/SCons4.9.1。runner 的 namespace/chroot 代码与原回执匹配：/usr 只读、uid65534、setgroups([])、独立 mount/net/PID，四个无害字符设备，无 /sys、/data、/mnt、/root；网卡仅隔离 loopback，不能据 `/proc/net` 文件名列表推断真实接口数。依赖准备是明确单列的私有目录步骤，本审查未重新下载/安装、启动 manager/pandad、打开设备或运行原 runner 写回证据。复现先决条件及端口/硬件边界见[原说明](<../../opendbc_repo/opendbc/safety/tests/optimization/README.md#L5>)，不把本机 x86 结果迁移为 Q8B。

## 测试实际行为及局限

| 现状域 | 真实调用/结果及保护区别 |
| --- | --- |
| mode35 初始化 | param0/1 都 true，原 RX checks=0、TX=11、config_valid=false；调用 set_safety_hooks，非手写初始化替身 |
| 193 / 08E | 原未插桩库逐项测 bus/DLC：193 bus0/64 true，bus2/错长度 false；08E bus0/2/16 true，bus1/错长度 false；relay fault 拒绝，未切 allOutput |
| helper 返回值 | observer 仅重绑定两个调用名到计数器，内部仍调用真实 helper。raw accel -351/201 和 angle±52 使 helper violation，但 hook true；同输入未插桩库 TX/controls/desired_angle 等一致。将返回传播改成拒发会令这些现状断言失败，证明没有 mock 掉被观察决策 |
| 授权副作用 | 显式清 false 后非零加速度使 true，零保持 false；EPS B2 只置真不撤销、bus2 不更新。此为原软件状态，物理授权未知 |
| FWD | 原未插桩库：bus0→2，bus2→0 除08E/193，bus1与relay fault→-1；只覆盖默认编译宏 |
| RX/time/speed | 原 C 空 RX 表经 2000001µs tick 仍不撤销；C5 raw15/16/17 仅 bus0 raw17 moving。无 checksum/counter/freshness 或传感器真值认证 |
| D05 JSON | 两个原方法 AST：非对象合法 JSON 抛 AttributeError，随后合法包尚未取出；坏UTF8/坏JSON后仍消费合法包。fake socket 仅替换传输，保留原处理路径；当前生产缺陷仍在 |

角度 0.1度/count+bias7200 源自 C；加速度用原始整数+bias1023 和 [-350,200]，没有声称 Python 原测试的0.01系数获得物理标定。Packet 是内存字节，bus 是 harness 本地索引，时间是合成微秒。observer 的临时测试库与 firmware 分开，测试没有向车辆发送帧。

[t2 原 test_neta 命令](<../../opendbc_repo/opendbc/safety/tests/optimization/evidence/candidate/native.json>)与[t5 同命令](<../../tools/optimization/independent_tests/evidence/run-20261212-t5a/native-candidate.json>)均在 common→CANPacker→Hyundai 导入 openpilot.common.params 时终止，最后报 `ModuleNotFoundError: No module named openpilot`。unittest 的“Ran 1 test / errors=1”是 loader 的失败占位，不能称执行了一个安全断言。额外 AST 回放保留原七个显式方法及 helper：原[50](<../../opendbc_repo/opendbc/safety/tests/test_neta.py#L50>)/[58](<../../opendbc_repo/opendbc/safety/tests/test_neta.py#L58>)/[62](<../../opendbc_repo/opendbc/safety/tests/test_neta.py#L62>)/[72](<../../opendbc_repo/opendbc/safety/tests/test_neta.py#L72>)/[76](<../../opendbc_repo/opendbc/safety/tests/test_neta.py#L76>)/[90](<../../opendbc_repo/opendbc/safety/tests/test_neta.py#L90>)要求与当前 C 冲突，6 fail；after_engage 一项 pass。回放未包含 PandaSafetyTest 继承方法。两类执行如实分开，未以新 characterization 的绿色抵销原测试失败。

## Findings、残余与流程判断

本 t2 有限候选无新增阻断 finding；D01（授权/193/限幅返回/FWD 与原测试冲突）和 D05（非法顶层 JSON 终止接收路径）已在[冻结账本](<DIAGNOSIS.md#L19>)保留，本轮没有选一侧语义或宣称修复。它们继续阻断车辆安全和部署结论；原完整继承套件导入/执行、真实固件签名/mode35、同车版本193、线束总线映射、物理授权来源与RX目标策略、aarch64/台架/车辆响应全部未决。保留这些问题是正式收窄合同的要求，不是将原策略认证为合格。

review 读全部 authored diff 与直接消费者；test 追踪断言→CFFI→真实 C，并核对 executed/predicted 范围及原失败；debt 对照同一安全语义的账本/报告，未造优先级；audit 核对工具→原库→observer 与真实 firmware 边界。1轮，无实现改动、无自动修复、无自审。整仓健康和长期维护未知，不给全仓数值健康分（Composite unavailable）。最终仅通过本任务的构建/诊断门，不代表业务逻辑20倍或任何全局10倍达标。

## 可重复只读复核器

下方代码从仓库根用 CPython3.12 `-I -B` 执行，只读取源码、Git blob、冻结日志和二进制；不导入工程，不写回原报告/证据，不重复构建。它独立核验当前20项交付的hash、完整diff归属、645输入及基线保护域、t2/t5新库和失败回执，并输出身份摘要。Git diff --check 另独立执行，exit0；新增未跟踪文件也按显式列表进行语法/文本检查，不能靠 Git 忽略它们。

<!-- t6-readonly-verifier-v1 -->
```python
from pathlib import Path
import ast
import difflib
import hashlib
import json
import re
import subprocess

ROOT = Path.cwd().resolve()
BASE = "339dc5db481594ba7e08dede8b62255c0f727ffc"
OPT = ROOT / "opendbc_repo/opendbc/safety/tests/optimization"
SUMMARY_PATH = ROOT / "docs/optimization/safety-results.json"
LIBSHA = "a90295777f14611dd6572f8d20309e3cc6f92cd39dc9d0d42173ce82dec36b41"
SCONS = "opendbc_repo/opendbc/safety/tests/libsafety/SConscript"

def h(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def load(path):
    return json.loads(path.read_text(encoding="utf-8"))

def canon(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()

def git(*argv):
    return subprocess.check_output(["git", "-C", str(ROOT), *argv])

summary = load(SUMMARY_PATH)
t2 = {side: load(OPT / "evidence" / side / "native.json") for side in ("baseline", "candidate")}
t5dir = ROOT / "tools/optimization/independent_tests/evidence/run-20261212-t5a"
t5 = {side: load(t5dir / ("native-" + side + ".json")) for side in ("baseline", "candidate")}
for side, report in t2.items():
    assert h(ROOT / summary["reports"][side]["path"]) == summary["reports"][side]["sha256"]
    assert hashlib.sha256(json.dumps(report["source_files"], sort_keys=True).encode()).hexdigest() == report["source_manifest_sha256"]
    assert t5[side]["source_files"] == report["source_files"]
    assert t5[side]["source_manifest_sha256"] == report["source_manifest_sha256"]
for path, sha in t2["candidate"]["source_files"].items():
    assert h(ROOT / path) == sha, path
assert len(t2["baseline"]["source_files"]) == 637
assert len(t2["candidate"]["source_files"]) == 645
assert [p for p, sha in t2["baseline"]["source_files"].items() if t2["candidate"]["source_files"].get(p) != sha] == [SCONS]
assert len(summary["protected_inputs"]) == 636 and all(r["match"] for r in summary["protected_inputs"])

# Reconstruct the FULL normalized authored diff, including added files.
patch = []
# Preserve the generator's recorded path order (WindowsPath sorting is case-insensitive).
for name in summary["source_changes"]:
    path = ROOT / name
    assert h(path) == summary["source_changes"][name]["current_sha256"]
    old = subprocess.run(["git", "-C", str(ROOT), "show", BASE + ":" + name], capture_output=True)
    old_text = old.stdout.decode().splitlines(keepends=True) if old.returncode == 0 else []
    old_text = [s.replace("\r\n", "\n") for s in old_text]
    patch.extend(difflib.unified_diff(old_text, path.read_text(encoding="utf-8").splitlines(keepends=True),
                                    fromfile="a/" + name if old_text else "/dev/null", tofile="b/" + name))
    if path.suffix == ".py":
        ast.parse(path.read_bytes(), filename=name)
assert "".join(patch).encode() == (ROOT / summary["source_diff"]).read_bytes()
assert h(ROOT / summary["source_diff"]) == summary["source_diff_sha256"]

# No baseline NETA, shared safety, registration or firmware source can be replaced.
tree = load(ROOT / "docs/optimization/evidence/baseline/git-tree.json")
protected = []
for row in tree:
    name = row["path"]
    if name != SCONS and (name.startswith(("opendbc_repo/", "panda/", "selfdrive/pandad/", "system/manager/"))
                          or name in ("cereal/custom.capnp", "cereal/services.py")):
        p = ROOT / name
        if row["mode"] == "120000":
            value = p.readlink().as_posix() if p.is_symlink() else p.read_text(encoding="utf-8")
            assert value == row["link_text"], name
        else:
            assert p.is_file() and not p.is_symlink() and h(p) == row["sha256"], name
        protected.append(name)
lookup = {row["path"]: row["sha256"] for row in tree}
assert all(lookup[p] == sha for p, sha in t2["baseline"]["source_files"].items())
for row in summary["preserved_snapshot_libraries"]:
    assert h(ROOT / row["path"]) == row["baseline_sha256"] == row["current_sha256"]
assert len(summary["preserved_snapshot_libraries"]) == 5

# Execute no code from these receipts: inspect every command/exit and raw output.
for group in (t2, t5):
    for side, report in group.items():
        assert report["library_absent_before_build"] and report["built_library"]["sha256"] == LIBSHA
        assert report["built_library"]["size"] == 149576 and report["environment"]["uid"] == 65534
        assert report["environment"]["device_entries"] == ["null", "random", "urandom", "zero"]
        assert all(report["environment"]["absent_paths"].values())
        assert " ro," in report["environment"]["mounts"]
        full = next(c for c in report["commands"] if c["argv"] == ["python", "-m", "unittest", "-v", "opendbc.safety.tests.test_neta"])
        assert full["exit_code"] == 1 and "No module named 'openpilot'" in full["stderr"]
        if side == "baseline":
            assert [c["exit_code"] for c in report["commands"][:4]] == [1, 2, 0, 0]
            assert "coverage" in report["commands"][1]["stderr"]
        else:
            assert all(c["exit_code"] == 0 and " -c " in c["stdout"] and " -shared " in c["stdout"] for c in report["commands"][:2])
            force = report["force_rebuild_probe"]
            assert force["compile_and_link_seen"] and force["after"]["mtime_ns"] > force["before"]["mtime_ns"]
            discovery = next(c for c in report["commands"] if "discover" in c["argv"])
            assert discovery["exit_code"] == 0 and "Ran 13 tests" in discovery["stderr"]
            replay = next(c for c in report["commands"] if any("replay_original_assertions.py" in s for s in c["argv"]))
            assert replay["exit_code"] == 1 and "Ran 7 tests" in replay["stderr"] and "FAILED (failures=6)" in replay["stderr"]
            observed = {r["name"]: r["value"] for r in report["observations"]}
            assert observed["identity"]["native_sha256"] == LIBSHA
            assert observed["identity"]["source_manifest_sha256"] == report["source_manifest_sha256"]
            assert observed["observer_build"]["exit_code"] == 0
        loaded = json.loads(report["commands"][-1]["stdout"])
        assert loaded["sha256"] == LIBSHA and loaded["loaded_path"].endswith("/libsafety/libsafety.so")

# The independent scratch artifacts still exist; hash them directly, without loading.
for report in t5.values():
    lib = Path("//wsl.localhost/Ubuntu-24.04") / report["scratch"].lstrip("/") / "root/work/source/opendbc_repo/opendbc/safety/tests/libsafety/libsafety.so"
    assert lib.stat().st_size == 149576 and h(lib) == LIBSHA
team = load(ROOT.parents[1] / ".agent-teams/q8b-repository-optimization/team.json")
task = next(t for t in team["tasks"] if t["id"] == "t2")
paths = sorted(p.removeprefix("q8b_publish_20261211/repo/") for p in task["changedPaths"])
assert task["status"] == "completed" and task["attempt"] == 2 and len(paths) == 20
identities = [{"path": p, "bytes": (ROOT / p).stat().st_size, "sha256": h(ROOT / p)} for p in paths]
assert hashlib.sha256(canon(identities)).hexdigest() == "dfad6d1e5ab5af335f8e3caf46a37327388659170f464d790b4873479bfe3e57"
for name in summary["source_changes"]:
    assert all(line.rstrip() == line for line in (ROOT / name).read_text(encoding="utf-8").splitlines()), name
report_path = ROOT / "docs/optimization/safety-review.md"
for target in re.findall(r"\]\(<([^>]+)>\)", report_path.read_text(encoding="utf-8")):
    name = target.split("#", 1)[0]
    assert not name or "://" in name or (report_path.parent / name).exists(), target
print(json.dumps({"passed": True, "baseline_inputs": 637, "candidate_inputs": 645,
                  "production_protected_paths": len(protected), "t2_deliverables": identities,
                  "t2_deliverables_canonical_sha256": hashlib.sha256(canon(identities)).hexdigest(),
                  "t2_t5_libraries_sha256": LIBSHA,
                  "t5_evidence": [{"path": str((t5dir / ("native-" + s + ".json")).relative_to(ROOT)),
                                   "sha256": h(t5dir / ("native-" + s + ".json"))} for s in ("baseline", "candidate")],
                  "original_full_exits": [1, 1], "candidate_characterization": "13 passed",
                  "candidate_original_explicit_replay": "6 failures / 1 pass, exit1",
                  "project_imported": False, "files_written": False}, ensure_ascii=True, indent=2))
```
