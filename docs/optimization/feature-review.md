# t8 功能组独立审查

**Mode:** Full Sweep（review→test→debt→audit；仅独立报告）  
**Scope:** t4 最新 F1–F3 的 11 个正式交付文件、相关模型/预检/安装消费者及 t5 独立证据。  
**Reviewer:** review；t8 attempt `ae1bfb0c-2fd1-4e48-b18b-c7388e518b4e`。  
**Verdict:** **pass，Findings=[]**。只接受四路径 handoff 修复、有限只读诊断及真实安装缺口披露；不认证 fresh 安装、GPU/模型质量、Q8B可用、部署或车辆安全。

## 验收对应

| 正式标准（原顺序） | 独立判断与证据 |
| --- | --- |
| F1 四路径到实际 loader、缺一整组默认、旧调用兼容；能区分原作用域缺陷 | **passed**。读完整生产diff/ModelState消费者，独立重跑8项真实AST构造测试；已核对 t5 精确baseline负对照。modelid1 在旧main/真实构造读默认四文件，候选读1-dtr四文件；省略第二参数仍默认，缺任一个所选文件整组回默认；错误metadata/加载异常保持原失败策略。 |
| F2文件/架构/Python/native/ICD前提与未测运行分开；默认仅预检/原码；CFIF/启动/隐私保持 | **passed**。独立19项预检/入口/隐私测试通过。ELF仅20字节，NEEDED来自既有inventory，ICD文本查文件，不运行native/ldd/设备。默认入口的真实shell逻辑与基线相同，exit0/1/23透传、cwd/空格路径覆盖；manager及既有隐私入口未改。 |
| F3独立aarch64或真实缺口；不借旧venv/x86；141pins/模型/backend/参数保持 | **passed（缺口如实保留）**。当前无独立aarch64环境，未执行安装；pip install/check/下载量为null/unknown。141外部pins、native/模型、GPU后端和六份冻结清单/配置保持基线，不新加无契约metadata/backend拒绝或回退。 |
| API/注释/文档准确描述边界/unknown，无数据不宣称完成或平台支持；不自修自审 | **passed**。报告区分合成AST、静态ABI、实际模型/系统；原Windows及Linux旧manifest预检失败均保留，候选分发身份交integration。此次只新增本报告，未修生产或更改原证据。 |

依据为[冻结F1–F3](<IMPLEMENTATION_PLAN.md#L14>)和[模型/安装功能合同](<CONTRACT.md#L23>)，没有扩展成未知metadata校验、DSP迁移、车型/参数行为改动或真实启动授权。t7 的 V-T3-001 及其repair另有门禁，本功能审查不代其通过。

## 完整改动及消费者

已读[modeld](<../../selfdrive/modeld/modeld.py>)、[四路径测试](<../../selfdrive/modeld/tests/test_model_selection.py>)、[verify](<../../release_support/verify.py>)、[预检测试](<../../release_support/tests/test_verify.py>)、[默认/安装测试](<../../release_support/tests/test_entrypoints.py>)、[隐私哨兵](<../../release_support/tests/test_privacy_contract.py>)、[收集器](<../../release_support/tests/collect_feature_results.py>)、[两份原功能结果](<feature-results.md>)与[JSON](<feature-results.json>)全文，读了[默认入口](<../../run_q8b.sh>)、[安装器](<../../setup_python.sh>)的全部执行路径、模型InputQueues/构造及run消费者。完整 tracked diff 限modeld/verify/两脚本（脚本只新增注释）；所有新增tests亦纳入，不因未跟踪而遗漏。

[main:308](<../../selfdrive/modeld/modeld.py#L308>)一次保存 resolver 四元组，在[322](<../../selfdrive/modeld/modeld.py#L322>)显式传入 `ModelState`；构造器[222](<../../selfdrive/modeld/modeld.py#L222>)的可选参数保持旧一参调用，tuple后一次解包，metadata和执行pickle都使用这四个局部路径。没有写全局变量或逐文件混选。`run`、输出切片、帧队列算法和GPU/DEV选择的原AST保持基线。`dmonitoringmodeld` 的同名ModelState是另一定义，不将其调用误归入本构造器。源码搜索覆盖模型模块，未把其他CP树作为调用或修复依据。

[load_model_pickle](<../../selfdrive/modeld/modeld.py#L110>)只抽取原open/pickle操作，在原异常对象上加path/DEV note后bare raise；默认缺文件仍FileNotFoundError，合成pickle损坏仍原ValueError/后端错误仍原RuntimeError，没有silent fallback。metadata字段访问保持原KeyError，不发明格式校验或后端替换策略。只在 resolver 检测所选四文件缺失时整组回默认；新增base_path赋值使日志反映实际默认目录，不改变返回路径规则。

```mermaid
graph TD
  P[Params modelid] --> R[原resolver 映射与整组回退]
  R -->|四路径| M[main]
  M -->|显式参数| C[真实 ModelState 构造]
  C -->|metadata与执行路径| L[load_model_pickle]
  L -->|原失败策略| U[缺失/损坏/后端异常原样抛出]
  V[标准库 verifier] -->|静态读取| F[清单/ELF头/SONAME文件/ICD文本]
  E[默认 run_q8b] -->|exec verifier 原退出码| V
  S[手动start 原行为] --> H[manager/pandad 未执行]
```

测试没有 mock 被测handoff：`offline_namespace`保留生产main到真实ModelState构造完成的全部前缀，真实构造消费metadata、建立FakeArray队列、调用假pickle叶，断言实际open顺序为vision metadata→policy metadata→vision runner→policy runner和消费者属性。若恢复旧作用域绑定，非默认模型测试不能通过。[t5独立负对照源码](<../../tools/optimization/independent_tests/test_independent.py#L177>)和[原观测](<../../tools/optimization/independent_tests/evidence/run-20261212-t5a/linux/independent-observations.jsonl#L4>)明确原默认/候选1-dtr不同。本报告末尾也在同一组临时合成文件上重演该负对照，不反序列化真实pickle或建GPU上下文。

默认/非法/空/越界及0..8 bytes/str/int/空白表示、所选四文件逐一缺失、默认缺失、旧构造调用、错误metadata/后端异常都由8项测试中的子案例覆盖。合成其他模型目录只证明映射，不证明9组资产实际发布：原资产现有默认和1-dtr组，其余可能回退；没有宣称所有模型已安装或质量合格。

## 只读诊断、入口及安装边界

[environment_report](<../../release_support/verify.py#L42>)先核对Linux aarch64/arm64、CPython3.12；缺SONAME/ICD或ELF头不符是可读warning/unknown，不新增模型拒绝。`host.compatible`仅表达架构/Python前提，不包含驱动/库真实可用性，报告始终`prerequisites only; runtime unknown`。绝对库路径/SONAME的静态文件存在不等于loader搜索、符号、ABI、传递依赖或tinygrad兼容，代码/注释/测试都保留该区别。读取缺失inventory同样警告，不装包、不运行readelf/ldd/ldconfig或native import。

原文件长度/hash/symlink/权限/语法检查循环逐AST未弱化；source-only不需要资产或生产参数。默认run在[67](<../../run_q8b.sh#L67>)直接exec verifier并透传退出；真实shell语义与基线逐行去注释比较一致。相机参数必须带显式start，原设备节点/权限/不同camera、flock、进程/CFIF8889有限冲突检查保留。测试只在临时副本用假本地解释器截获argv和退出，不运行真实start；相机测试只替换节点条件、安装测试只执行原过滤器并spy pip调用，没有打开设备或安装包。

manager/process_config保持基线，cfif归属未改；7710、终端采集/FTP/外部心跳禁用哨兵仍是原literal-return/无调用AST。哨兵只保护命名入口，不能推断全仓无网络。DISABLE_MICD原无独立门控、GET写入/电源副作用、端口/进程TOCTOU等原边界均未被文档漂白。手动start仍可能启动设备/CAN/自动Panda flash，文件检查通过不授权执行。

F3无独立无生产挂载的aarch64/3.12环境；[机器证据fresh_install](<feature-results.json>)为attempted=false、venv_reused=false、pip_install/check/download/wire全null。安装器只增注释；原141pins、no-deps、pip check、保留旧venv/不删除/不改系统配置保持。假安装器的141pins提取和pip check argv测试不等于下载/安装。原离线llvmlite缓存缺失/联网unknown和真实推理、native导入、GPU、相机、Q8B稳定性均保留unknown。后续安装复测仍须独立aarch64、新venv不存在、候选身份已由integration生成、同tag已哈希资产、原始exit/包表/pip check/实收下载量；当前没有认证完成。

## 独立验证与身份

本次直接执行（非复用旧PASS）：

- CPython标准库 `-B -m unittest discover -s selfdrive/modeld/tests -p test_model_selection.py -v`：8/8、0.778s、exit0。
- `-B -m unittest discover -s release_support/tests -p 'test_*.py' -v`：19/19、1.872s、exit0。
- 本报告中的只读/临时合成负对照复核器：验证确切源码、122资产、冻结配置/清单及原失败，且重演实际加载器的baseline/default与candidate/1-dtr区别。
- 合同 `git -C q8b_publish_20261211/repo diff --check`，两脚本 `bash -n`另跑；只表示格式/语法，不代替安装或模型运行。

[t5模型8项](<../../tools/optimization/independent_tests/evidence/run-20261212-t5a/linux/model-tests-command.json>) SHA `97f149dc5b07c5614a72a87d30fc04c5a2e46576d58bdb89f45b6d1af03f8b08`、[功能19项](<../../tools/optimization/independent_tests/evidence/run-20261212-t5a/linux/feature-tests-command.json>) SHA `a4ed2823b709f185bce20066a2fd02957c33129197ee0704c403eff2d8f8f51b`也均exit0；t5的namespace/chroot/uid65534无设备条件另在其报告记录，本次Windows离线复跑没有冒充Linux/aarch64安装。

原功能结果JSON SHA `606a86f8052bfded4f0c89add0228dfe0007aa9223baefbb202e5fde60c3414b`、正文SHA `befd01e7f0c4c90fbba42fdc889ae013dbf19dff4b5feb996fe04caa9a190a39`仍冻结。正式11文件（10个记录在owned_source_hashes，另加结果JSON）按POSIX路径排序的`{path,bytes,sha256}`数组，用`json.dumps(rows,sort_keys=True,ensure_ascii=False,separators=(",",":"))`的UTF-8字节/无末尾换行，集合SHA `5e15026a768a5c49efb2c31d6ccc7f90c9c664251513fbeb04304eef674e4782`。本报告SHA另记t8 terminal。t1/t10工具层artifact identity警告仍保留，外部SHA绑定不代表系统警告已清除。

原[Windows预检](<feature-results.json#L69>)source/environment exit1/1：23个Linux链接文本占位、六个候选相对旧manifest的变化，environment另非Linux aarch64；[t5 Linux source](<../../tools/optimization/independent_tests/evidence/run-20261212-t5a/linux/candidate-source-only-command.json>) / [environment](<../../tools/optimization/independent_tests/evidence/run-20261212-t5a/linux/candidate-environment-command.json>)同样exit1保留旧manifest候选hash/架构差异。未改旧files/assets/source-identity/validation来绕过。这些失败不被局部8+19通过抵销；最终候选清单/打包/适用CI是integration的独立职责。

## Findings 与残余

无新增不可接受finding。D02在所述路径handoff层关闭，真实选定模型的native加载/输出质量与稳定性未认证。F3缺环境是正式合同允许且有证据的unknown，不将它伪装成功，也不发明无环境可测的强制门。D01/D05安全/协议残余和t7性能采集失败均不受本pass影响。review/test/debt/audit只评估有限交付及其直接消费者；没有整仓质量/健康评分，Composite unavailable。1轮、实现修复0，review与实现者独立；本任务仅新增此报告，未重写t4/t5证据、提交、推送或操作设备。

## 复核器（无工程导入）

以下代码从仓库根以CPython3.12 `-I -B`运行；持久文件只读，仅创建并自动清理少量临时合成模型文件用于真实AST消费者负对照。它不导入modeld/manager、创建GPU/Params或真实pickle，子进程只有只读Git。

<!-- t8-review-verifier-v1 -->
```python
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import ast
import hashlib
import io
import json
import re
import runpy
import subprocess
import tempfile

ROOT = Path.cwd().resolve()
BASE = "339dc5db481594ba7e08dede8b62255c0f727ffc"
REPORT = ROOT / "docs/optimization/feature-review.md"

def h(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def load(path):
    return json.loads(path.read_text(encoding="utf-8"))

def blob(name):
    return subprocess.check_output(["git", "-C", str(ROOT), "show", BASE + ":" + name])

feature = load(ROOT / "docs/optimization/feature-results.json")
assert h(ROOT / "docs/optimization/feature-results.json") == "606a86f8052bfded4f0c89add0228dfe0007aa9223baefbb202e5fde60c3414b"
assert feature["owned_source_stable_during_checks"] and feature["passed_offline_scope"]
assert len(feature["owned_source_hashes"]) == 10
for name, sha in feature["owned_source_hashes"].items():
    assert h(ROOT / name) == sha, name
for row in feature["frozen_files"]:
    assert h(ROOT / row["path"]) == row["sha256"] == hashlib.sha256(blob(row["path"])).hexdigest()
assert len(feature["frozen_files"]) == 6
assert h(ROOT / "release_support/native-dependencies.json") == hashlib.sha256(blob("release_support/native-dependencies.json")).hexdigest()
for row in feature["assets"]:
    assert row["matches_baseline"] and h(ROOT / row["path"]) == row["sha256"]
assert len(feature["assets"]) == 122
assert [p["exit_code"] for p in feature["real_tree_preflights"]] == [1, 1]
assert all(not json.loads(p["stdout"])["passed"] for p in feature["real_tree_preflights"])
assert feature["fresh_install"]["status"] == "unknown" and not feature["fresh_install"]["attempted"]
assert all(feature["fresh_install"][k] is None for k in ("pip_install", "pip_check", "download_payload_bytes", "wire_bytes"))

# Preserve the entire executable shell bodies, not just selected test markers.
for name in ("run_q8b.sh", "setup_python.sh"):
    def noncomment(raw):
        return [line for line in raw.decode().splitlines() if not line.lstrip().startswith("#")]
    assert noncomment(blob(name)) == noncomment((ROOT / name).read_bytes()), name
# The integrity loop and model inference/queue methods are unchanged.
old_verify, new_verify = ast.parse(blob("release_support/verify.py")), ast.parse((ROOT / "release_support/verify.py").read_bytes())
def function(tree, name):
    return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
for tree in (old_verify, new_verify):
    main = function(tree, "main")
    loop = next(n for n in main.body if isinstance(n, ast.For))
    if tree is old_verify:
        original_loop = ast.dump(loop, include_attributes=False)
    else:
        assert original_loop == ast.dump(loop, include_attributes=False)
name = "selfdrive/modeld/modeld.py"
old_model, new_model = ast.parse(blob(name)), ast.parse((ROOT / name).read_bytes())
for class_name, methods in (("InputQueues", None), ("ModelState", ("run", "slice_outputs"))):
    classes = [next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name) for tree in (old_model, new_model)]
    if methods is None:
        assert ast.dump(classes[0], include_attributes=False) == ast.dump(classes[1], include_attributes=False)
    else:
        for method in methods:
            a, b = [function(c, method) for c in classes]
            assert ast.dump(a, include_attributes=False) == ast.dump(b, include_attributes=False)

# Execute real main->ModelState AST against fake dependency leaves, for BOTH bytes.
helper = runpy.run_path(str(ROOT / "selfdrive/modeld/tests/test_model_selection.py"), run_name="t8_offline_test_helper")
offline = helper["offline_namespace"]
names = helper["NAMES"]
class ByteSource:
    def __init__(self, raw, label):
        self.raw, self.label = raw, label
    def read_bytes(self):
        return self.raw
    def __str__(self):
        return self.label
observed = {}
with tempfile.TemporaryDirectory(prefix="t8-handoff-only-") as area:
    models = Path(area) / "models"
    for directory in (models, models / "1-dtr"):
        directory.mkdir(parents=True)
        for filename in names:
            (directory / filename).write_bytes(b"synthetic never unpickled")
    for side, raw in (("baseline", blob(name)), ("candidate", (ROOT / name).read_bytes())):
        with patch.dict(offline.__globals__, SOURCE=ByteSource(raw, side + "-modeld.py")):
            ns = offline(models, 1)
        opened = []
        def fake_load(stream):
            path = Path(stream.name)
            opened.append(path)
            if path.name == names[2]:
                return helper["metadata"](path.parent.name)
            if path.name == names[3]:
                return helper["metadata"](path.parent.name, policy=True)
            return "runner:" + path.name
        ns["pickle"] = SimpleNamespace(load=fake_load)
        with redirect_stdout(io.StringIO()):
            model = ns["main"]()
        expected = models if side == "baseline" else models / "1-dtr"
        assert opened == [expected / names[index] for index in (2, 3, 0, 1)]
        assert model.vision_input_names == [expected.name]
        observed[side] = [p.relative_to(models).as_posix() for p in opened]
assert observed["baseline"] != observed["candidate"]

EV = ROOT / "tools/optimization/independent_tests/evidence/run-20261212-t5a/linux"
for receipt, count, sha in (("model-tests-command.json", 8, "97f149dc5b07c5614a72a87d30fc04c5a2e46576d58bdb89f45b6d1af03f8b08"),
                            ("feature-tests-command.json", 19, "a4ed2823b709f185bce20066a2fd02957c33129197ee0704c403eff2d8f8f51b")):
    path = EV / receipt
    value = load(path)
    assert h(path) == sha and value["exit_code"] == 0 and ("Ran " + str(count) + " tests") in value["stderr"]
for receipt in ("candidate-source-only-command.json", "candidate-environment-command.json"):
    value = load(EV / receipt)
    assert value["exit_code"] == 1 and not json.loads(value["stdout"])["passed"]

team = load(ROOT.parents[1] / ".agent-teams/q8b-repository-optimization/team.json")
task = next(t for t in team["tasks"] if t["id"] == "t4")
paths = sorted(p.removeprefix("q8b_publish_20261211/repo/") for p in task["changedPaths"])
rows = [{"path": p, "bytes": (ROOT / p).stat().st_size, "sha256": h(ROOT / p)} for p in paths]
set_sha = hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
assert len(rows) == 11 and set_sha == "5e15026a768a5c49efb2c31d6ccc7f90c9c664251513fbeb04304eef674e4782"
for target in re.findall(r"\]\(<([^>]+)>\)", REPORT.read_text(encoding="utf-8")):
    path = target.split("#", 1)[0]
    assert not path or "://" in path or (REPORT.parent / path).exists(), target
print(json.dumps({"passed": True, "t4_files": 11, "t4_content_sha256": set_sha,
                  "owned_source_hashes_matched": 10, "assets": 122, "frozen_files": 6,
                  "negative_control_modelid1": observed, "real_pickle_loaded": False,
                  "original_windows_preflight_exits": [1, 1], "t5_linux_preflight_exits": [1, 1],
                  "fresh_install": "unknown, not attempted", "production_logic_modified": False}, ensure_ascii=True, indent=2))
```
