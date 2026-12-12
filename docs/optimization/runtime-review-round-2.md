# t12 性能组独立复审（round 2）

**Mode:** Full Sweep（有限候选 review→test→debt→audit；独立审查，不修实现）
**Scope:** 基线 `339dc5db481594ba7e08dede8b62255c0f727ffc` 到当前完整候选工作树；t3 性能算法与消费者、t11 全部修复/回归/隔离runner/新原始证据，以及 t2/t4/t5/t6/t8/t10 的现行证据边界。
**Reviewer:** review；t12 attempt `8f905f43-895a-495b-9f8e-72c8972e5715`。
**Verdict:** **pass，Findings=[]**，限于修复后的性能采集门及本报告列出的当前内容与功能/安全复核。旧 t7 `needs_revision`、t5/t6/t8 历史全局内容绑定失效记录均不改写；本 pass 以本轮重新哈希及实际复跑为准。它不批准集成、发布、部署、安全/车辆验收，也不声称任何全局 20×/10×已达标。

## 六项验收结论

| round2 验收标准（原顺序） | 判定与本轮证据 |
| --- | --- |
| t3/t11 完整改动边界、P2算法语义及其他组消费者保持 | **passed**。与 t3 原生产源码相比，`RadarBlindspot` 的 AST 差异仅 `_is_row`；t11没有生产源码改动。修复差异仅 benchmark采样/worker/CLI回执、采样回归及隔离runner。另把已批准的 t4 四路径模型handoff、只读verifier和t2构建诊断区分列明，未把它们误写为 t11 性能修复。当前P2阈值、顺序、floor、异常/早退均保留。 |
| V-T3-001：合法空字段、必要字段失败、真实后台线程错误传播 | **passed**。新解析器只取VmRSS/VmHWM/Threads；合法空Groups/其他无关空字段正常，所需字段缺失、空、重复、非法值不产0样本而抛错。回归在新解释器中运行真实worker和采样线程，只注入后台读值异常；主线程最终采样可以正常，仍观察到子进程非零退出、空stdout及完整异常因果链。 |
| 原工具同等隔离A/B复测与可复算 | **passed**。t11的新clone用mount/net/PID namespace、chroot、只读/usr、uid/gid65534、setgroups([])、空groups；原benchmark CLI而非t5替代采集器退出0，30对/60 worker成功。t12独立逐一解压重算60原始时延文件SHA、9×10080事件/向量、nearest-rank P95/P99、三项配对CPU/10000次seed339 bootstrap及资源汇总，与JSON/验证单相符。 |
| 旧证据与分母保持 | **passed**。t11 preservation before/after均4484个条目；本轮另逐项重算4484路径现值SHA，集合SHA `663e7da4406e83cc1e8d1f8ec3ff02d1bc1441ff10ce8b014c1ebf2a9e8272d2`完全一致。原benchmark 20951B/SHA `5698d9...`由保留base64解码逐字节再验；t5原失败、t11第一次round-2失败和全部90份旧t3、60份t5历史数据均未覆盖。 |
| 20×/10×和unknown如实区分 | **passed**。局部收益只归于micro；RSS/PSS约1、CPU没有10×；全语言有效逻辑、W5和全局CPU/内存、aarch64安装/冷下载等仍unknown；固定payload保存所有模型时磁盘10×不可达。目标分母/合同未改。 |
| 修后稳定全候选、t2/t4/t5/t6/t8重核及内容身份 | **passed（带未清除的系统警告）**。当前模型8项、诊断/入口/隐私19项、runtime/采样24项本轮复跑；t6与t8只读复核器重新运行成功，t2/t4正式集合、库与资产身份匹配。t1冻结文件25项仍同SHA；额外team contract 快照仅t2/t3已较t10保存值变化，t4相同，原因是之后的正式task revision。该工具层历史警告明确保留，未声称消除。 |

## 当前候选身份与复审边界

基线 HEAD 是 `339dc5db481594ba7e08dede8b62255c0f727ffc`，候选尚为未提交工作树；HEAD不能代表候选。t12在测试前冻结了仓库全树身份：从仓库根递归枚举全部文件及符号链接，排除`.git/**`、所有`__pycache__/**`、`*.pyc`和本报告本身；文件用原始字节SHA-256，链接用UTF-8链接文本SHA-256；按POSIX路径排序，对 `{bytes,kind,path,sha256}` 规范JSON（UTF-8、无空格）求SHA-256。共 **4568**项、**1,016,684,679 B**，集合 SHA-256：

`c39248553d0e3d372d54a0fe375453e5a66371d47cd744d38dfb18d49cc208f6`

复审结束时用同一清单算法再算，必须完全相等。该身份含现存源码、模型/二进制、t1–t11历史报告与证据，不能当作运行时安装占用或需求分母。当前关键生产/工具SHA：blindspot `f82268030c0a4a4efe7efe8f31d95328ec8235ed9e65146a9357539179c25a8b`；modeld `7c2039858e42731eaf003d75326b4a8d1a5cadc5b86f2def25e7ec563a409e10`；benchmark `90da0f9f0e830bfa80e4fddd52cd1e7c420d7e99732a80ed95d8ff2aeffae203`；runner `7090699ce6d473429a56de065505f96e4402d6eaf3544b1cdbb22da189a97f84`；新增采样测试 `ad84664d50c9477f84edfabe543aba793b1914d79b99969006d7a314eb70e7bf`；固定输入 `d47abc4b5659a50f90879bc30773dac9d9bed354e1c98d76aedd84d9ef31153c`。

审查路径覆盖：[P2生产实现](<../../selfdrive/carrot/blindspot_radar_lib.py#L313>)、[模型handoff](<../../selfdrive/modeld/modeld.py#L64>)及实际loader消费者、[t11新解析器/采集器](<../../tools/optimization/benchmark.py#L62>)、[采样失败回归](<../../selfdrive/carrot/tests/test_runtime_proc_sample.py#L25>)、[隔离runner](<../../tools/optimization/run_runtime_repair.py#L76>)，以及两份 t11/t3 结果的完整正文。没有运行旧modeld/manager/车辆链测试或 `--start`；没有重测旧安全库、安装包、读生产参数、接触设备或改源码。

## t3及t11完整变化因果

`t3`唯一车端算法改变仍是`RadarBlindspot._is_row`内局部读取参数与以整数比较连续箱计数。AST对照基线和候选的 `RadarBlindspot`，只差该方法；`_detect_side`、`update`及其余该类方法保持基线。t11没有碰 `selfdrive`/`opendbc`/`system`/`release_support`生产代码，也没有改采样频率、事件计数、模型、参数、队列、worker数、协议或安全策略。

相较被t7复审的benchmark旧字节，t11完整unified diff只包含：新`parse_proc_status`；`proc_sample`改用必要字段解析；`worker`捕获后台采样异常并在`join()`后向主线程失败；`main`仍在worker非零时raise，并为成功worker新加实际argv/cwd/exit/stderr回执。main字段是采集证据增量，不换任务/顺序/输入。线程仍每100ms采RSS/HWM/Threads、每十次采PSS；sample/cause由采样线程写，join后主线程读。2秒join超时、非零/空样本和后台异常均令测量失败，不写成功JSON。回归也不只断言解析器：子进程运行真实benchmark.worker/真实线程，仅根据线程名让采样线程取得非法VmRSS，最终主线程读值正常；断言子进程非零、stdout为空、stderr含原始ValueError及`resource sampler failed`，不能产生`resource_samples`成功JSON。

## V-T3-001复现/修复验收

新解析器对白名单字段按单位解析并检查缺失、空、重复、非ASCII/非十进制、符号、浮点、多余token/错误单位；VmRSS/VmHWM显式0合法但不与缺值混同，Threads须为正。其他字段（包括无token的Groups、NSpgid、Mems_allowed_list及未知字段）不进入解析。PSS不可得沿用unknown；/proc状态读失败不变成低内存值。

实际运行 `selfdrive/carrot/tests -p test_*.py`：24项均OK，本机Windows对“live Linux/proc”按测试合同skip 1；t11在对应Linux隔离中记录同套24项、**无skip**、exit0。Linux隔离实录的`/proc/self/status`为 `Uid/Gid=65534`、`Groups:`空白、Threads为1；`/proc/mounts`只有`/usr`只读bind与proc，设备仅null/random/urandom/zero/shm，`/sys /data /mnt /root`不存在，/proc/net/dev仅loopback零流量。outer argv明确 `unshare --mount --net --pid --fork`；chroot后`os.setgroups([])`再降权。

`repair-round-2b/namespace-command.json` exit0；新原CLI实测argv为：

```text
python3 tools/optimization/benchmark.py --baseline-ref 339dc5db481594ba7e08dede8b62255c0f727ffc --candidate-root . --output docs/optimization/runtime-results.json
```

在 `/work/source` 运行108.095s，exit0，stderr空，stdout记录30轮全完成、60个worker。`identity.json`给定五个生产源A/B SHA、benchmark/runtime_harness/runner/测试工具SHA、seed339、固定输入SHA、30对、每指标10080事件、1000预热及`collector_replacement=false`。`validation.json`含60个raw gzip SHA，每侧/每指标302400条；raw path为clone原路径，证据映射以文件basename映射到独立目录的artifacts。t11报告并经本轮重算的B/A结果：

| 局部函数（每轮10,080事件） | baseline/candidate CPU s中位数 | CPU B/A中位数 [95%配对bootstrap] | baseline/candidate P95 ns | baseline/candidate P99 ns |
| --- | ---: | --- | ---: | ---: |
| row_16 | 0.04689675 / 0.03308520 | 0.7041 [0.6976, 0.7076] | 4600 / 3200 | 6500 / 4400 |
| row_256 | 0.34635735 / 0.28123615 | 0.8084 [0.8012, 0.8182] | 40950 / 28850 | 58050 / 45250 |
| radar_side_256 | 0.64713680 / 0.61139030 | 0.9543 [0.9391, 0.9748] | 77950 / 75349.5 | 118899.5 / 111800 |

t12从60原始压缩数组独立重算SHA、9指标×10080样本、accepted=processed、failed=dropped=0和每轮P95/P99；重算30配对CPU中位数/seed339 10000次bootstrap，与原CI精确相符。原始RSS/PSS和线程共695周期样本核对有效；RSS跨轮基线/候选中位数42,217,472/42,229,760 B，配对B/A 1.00078；PSS 33,287,680/33,350,656 B，1.00049；Threads最大值两侧2、结束后1。未挑慢轮，不把测量器改动主张为业务收益。另独立重算每一轮三项聚合CPU/P95/P99和资源汇总与报告一致。

两个新报告中candidate diff摘要看起来不同：worker结果为`42d49aa0…`，identity为`bb1bfc4b…`。本轮通过原始 `git diff --binary BASE`重算确认前者是原始字节20317B SHA，后者是Python `text=True`换行归一化后20261B SHA；两者采用不同hash字节口径而非源码集合不一致。真正被测源由五个逐文件SHA及输入SHA绑定，且runtime-results与repair identity的五源A/B值一致。

## t2/t4/t5/t6/t8和原有安全失败重核

- t6固定只读复核器本轮重新执行exit0：645个候选构建输入稳定，923个保护路径对应基线；t2 20文件正式交付集合仍为SHA `dfad6d1e5ab5af335f8e3caf46a37327388659170f464d790b4873479bfe3e57`。t2/t5双侧实际未插桩构建库仍149576B、SHA `a90295777f14611dd6572f8d20309e3cc6f92cd39dc9d0d42173ce82dec36b41`；当前安全策略/注册/固件/manager保护源未改变。t2/t5原完整 `test_neta` 两侧仍exit1，具体为导入阶段`No module named 'openpilot'`；既往七个显式原方法回放6 fail/1 pass、exit1未删未覆写。它们绑定的是原策略字节而不是安全认证。本轮未运行旧安全/设备测试。
- t8只读复核器本轮exit0；t4 11文件集合canonical SHA `5e15026a768a5c49efb2c31d6ccc7f90c9c664251513fbeb04304eef674e4782`，122资产、6份冻结配置/清单和t4 owned source hashes逐项命中。modelid=1 baseline负对照打开默认四路径，候选四路径打开`1-dtr`四文件；当前另实跑模型8项exit0、标准库诊断/默认入口/隐私19项exit0。旧Windows与t5 Linux真实发布预检source-only/environment失败exit1/1都保留，不改发布清单。
- t5独立证据和所有t3旧90份/失败记录由t11保留快照逐项查现值SHA；没有把t5补充采样替代原工具，也没有改t5旧JSON、t7旧needs_revision报告或任何老结果。
- t1冻结身份本轮仍25文件、7052681B、SHA `6be713c8339fc3e69a70c09d0964773dcd347d1dbe833800a0b792ba8d226bdd`；t10 JSON仍SHA `b1eaf3970f7e4e298e27a5c777f2309d268ed7d98e6404ca263df774cccfcf0a`。复跑requirements verifier时，前21项冻结内容/资产/基线/原终态核验通过，25文件root及t10报告身份均匹配；最终meta比较因已保存的`t2/t3` formal-contract snapshots与后来正式任务revision不同而exit1，t4 snapshot仍匹配。这是任务记录元数据快照陈旧，不是t1冻结文件漂移；本轮不修改t1/t10历史报告或team状态，t1/t10系统artifact-identity警告仍未清除。基于本轮t2/t4重新校验及全候选身份，不沿用它们旧全局pass作为当前绑定。

## 目标与保留未知

新t11数据仍属Linux x86_64、CPython3.12.3、micro函数体测试；30对并不等于7×1200秒paced/W5或实际服务。业务Python代理基线45125、候选45209，目标阈值2256.25；结构量没有实现20×。局部CPU约6%–30%收益不能外推整机CPU，RSS/PSS接近1且不满足10×。保留模型字节333,265,287B超过冻结payload 745,828,214B的十分之一74,582,821.4B，因此保全部模型时固定payload逻辑磁盘10×不可达。实际安装盘、allocated块、冷下载/W5、全语言有效业务量、aarch64安装、真实native/GPU/model推理/质量、生产安全和实车均保持unknown或未达；旧queue/backpressure、64个新IP非法首包残留及100000项无界FIFO等生命周期风险仍为既有未决项。没有减低任何目标或采样要求。

t5/t6/t8历史terminal保持不可变，但当前完整候选的相应保护域由上述新哈希和本轮行为重跑重新核对。t1/t10报告虽有内容SHA，AgentTeams工具/旧meta仍存在artifact identity警告，不能说警告已清除。全仓健康分/未提供维护史不臆造；本轮无独立Finding， broader full-system/vehicle assurance未测。

## 本轮独立执行结果

- `CPython -B -m unittest discover -s selfdrive/modeld/tests -p test_model_selection.py -v`：8/8，0.737s，exit0。
- `CPython -B -m unittest discover -s release_support/tests -p 'test_*.py' -v`：19/19，1.854s，exit0。
- `CPython -B -m unittest discover -s selfdrive/carrot/tests -p 'test_*.py' -v`：24项OK，13.765s，exit0，skip 1（Windows不具备live Linux `/proc`身份测试）；t11对应Linux记录同24项无skip、exit0。
- 原始性能文件/事件/P95/P99/bootstrap/资源独立复算：exit0；model/safety/feature只读复核器：t8/t6 exit0；历史preservation全4484条目SHA重算一致：exit0。
- t10 verifier现行meta模式exit1，唯一未满足子条件是已保存的`t2/t3` formal-contract snapshots落后于当前正式合同：t2捕获`5f402da15424c5a64829f4c9e13f7ce98675b9aee5c96a621fc425d9bfe8ed95`、当前`5f72b1f3e0379d4f7eab12949365fc38058845f3f075ee9a5fe91e30fcfc551c`；t3捕获`850a469fdc5bb22ed4a1594f621641aee70f7f7313f8953842e25854facee9d8`、当前`9a3b31dc881e11d43c2334b333c18439c0078a10c03e2bcfc35ffda5aa90776c`；t4仍为`581521255af5073620782687f65febafca782a56f4067c7d9629f21c77cf8ac2`。25份冻结文件、t10正文身份及t1 terminal投影都匹配。是任务记录元数据快照陈旧，不是t1冻结文件漂移；本轮不修改t1/t10历史报告或team状态，t1/t10系统artifact-identity警告仍未清除。基于本轮t2/t4重新校验及全候选身份，不沿用它们旧全局pass作为当前绑定。
- 必需 `git -C q8b_publish_20261211/repo diff --check` exit0；报告自身尾随空格及可解析Markdown链接检查也由独立复核器执行、exit0。此次只新增 `docs/optimization/runtime-review-round-2.md`，不修改任何历史报告/测试/生产代码，不提交推送。

## Findings 与流程判断

**Findings=[]**。V-T3-001以真实采样路径、空Groups隔离复测、必要字段sad path和后台异常真实传播回归关闭；因t7旧验证工具内容已变化，本次review针对新SHA/round-2b证据重新独立判定，而非修改旧t7。t1/t10缺少工具原生artifact identity字段以及t10旧合同快照不匹配保留为系统/追溯警告；系统未提供的artifact字段不由本报告声称补全。t2/t4旧保护范围由本轮事实性复核替代，未重写旧t5/t6/t8终态。无车辆安全认证/安装/全局性能结论。

## t12只读复核器

从仓库根用 CPython 3.12 `-I -B` 运行；脚本只读取源码/receipt/压缩样本，创建无持久写入的临时测试目录。除显式排除项外，当前工作树每个文件或symlink都进入候选完整身份。

<!-- t12-round2-verifier-v1 -->
```python
from pathlib import Path
import gzip, hashlib, json, math, re, statistics

ROOT = Path.cwd().resolve()
REPORT = ROOT / "docs/optimization/runtime-review-round-2.md"
E = ROOT / "tools/optimization/evidence/repair-round-2b"
EXPECTED_TREE = "c39248553d0e3d372d54a0fe375453e5a66371d47cd744d38dfb18d49cc208f6"
EXPECTED_PRESERVATION = "663e7da4406e83cc1e8d1f8ec3ff02d1bc1441ff10ce8b014c1ebf2a9e8272d2"
BASE = "339dc5db481594ba7e08dede8b62255c0f727ffc"

def sha(data): return hashlib.sha256(data).hexdigest()
def load(path): return json.loads(path.read_text(encoding="utf-8"))
def percentile(values, q): return sorted(values)[max(0, math.ceil(q*len(values))-1)]
def tree_rows(root):
    rows=[]
    for p in sorted(root.rglob("*"), key=lambda p: p.relative_to(root).as_posix()):
        rel=p.relative_to(root).as_posix()
        if rel==".git" or rel.startswith(".git/") or "__pycache__" in p.parts or p.suffix==".pyc" or p==REPORT:
            continue
        if p.is_symlink():
            b=p.readlink().as_posix().encode("utf-8"); kind="symlink"
        elif p.is_file():
            b=p.read_bytes(); kind="file"
        else:
            continue
        rows.append({"path":rel,"kind":kind,"bytes":len(b),"sha256":sha(b)})
    return rows

# Complete current candidate snapshot (report itself excluded to prevent self-reference).
rows=tree_rows(ROOT)
assert len(rows)==4568 and sum(x["bytes"] for x in rows)==1016684679
canonical=json.dumps([{"bytes":x["bytes"],"kind":x["kind"],"path":x["path"],"sha256":x["sha256"]} for x in rows],ensure_ascii=False,separators=(",",":")).encode("utf-8")
assert sha(canonical)==EXPECTED_TREE
by={x["path"]:x["sha256"] for x in rows}
identity=load(E/"identity.json")
for rel,digest in identity["tool_hashes"].items(): assert by[rel]==digest,rel
assert identity["baseline"]==BASE and identity["candidate_head"]==BASE
assert identity["input_sha256"]=="d47abc4b5659a50f90879bc30773dac9d9bed354e1c98d76aedd84d9ef31153c"
assert identity["pairs"]==30 and identity["events_per_metric_per_run"]==10080 and identity["warmup_calls"]==1000 and identity["seed"]==339 and identity["collector_replacement"] is False

# Preservation: all 4484 original paths match before/after and current bytes.
before=load(E/"preservation-before.json"); after=load(E/"preservation-after.json")
assert len(before["files"])==len(after["files"])==4484 and before["files"]==after["files"] and after["unchanged"] is True
pres_hash=sha(json.dumps(after["files"],sort_keys=True,separators=(",",":")).encode())
assert pres_hash==EXPECTED_PRESERVATION==before["set_sha256"]==after["set_sha256"]
for row in after["files"]:
    p=ROOT/row["path"]
    b=p.readlink().as_posix().encode() if row["kind"]=="symlink" else p.read_bytes()
    assert len(b)==row["bytes"] and sha(b)==row["sha256"],row["path"]
old=before["original_tool"]; old_raw=__import__("base64").b64decode(old["original_tool_bytes_base64"],validate=True)
assert len(old_raw)==20951 and sha(old_raw)==old["sha256"]=="5698d9a526a6512adb1f02ecba0f5a008926a1fd5d1c54d37a86d99cfbbc972c"

# Actual isolated CLI/worker receipts, not the t5 replacement collector.
ns=load(E/"namespace-command.json"); cli=load(E/"linux/benchmark-command.json"); reg=load(E/"linux/regression-command.json")
assert ns["exit_code"]==0 and ns["argv"][:5]==["unshare","--mount","--net","--pid","--fork"]
assert cli["exit_code"]==0 and cli["stderr"]=="" and cli["cwd"]=="/work/source" and "micro round 30/30 complete" in cli["stdout"] and cli["stdout"].rstrip().endswith('"runs": 60}')
assert reg["exit_code"]==0 and "Ran 24 tests" in reg["stderr"] and "skipped" not in reg["stderr"]
iso=load(E/"linux/isolation.json")
assert (iso["uid"],iso["gid"],iso["groups"])==(65534,65534,[])
assert all(iso["absent_paths"].values()) and any(line.startswith("Groups:") and line.partition(":")[2].strip()=="" for line in iso["status"].splitlines())
assert all("/usr" in m and "ro," in m for m in iso["mounts"].splitlines() if m.startswith("/dev/sdd"))

# Recompute all 60 raw compressed traces, all per-event nearest-rank quantiles and counts.
r=load(E/"linux/runtime-results.json"); files=sorted((E/"linux/artifacts").glob("*-latencies.json.gz"))
assert len(files)==len(r["runs"])==60 and r["behavior_equal"] is True
assert r["paired_run_count"]==30 and r["event_count_per_metric_per_round"]==10080 and r["input_sha256"]==identity["input_sha256"]
raw_count=0; resource_count=0
for i,run in enumerate(r["runs"]):
    assert run["command"]["exit_code"]==0 and run["command"]["stderr"]==""
    assert run["source_hashes"]==r["source_hashes"][run["side"]]
    order=("baseline","candidate") if (i//2)%2==0 else ("candidate","baseline")
    assert run["round"]==i//2 and run["side"]==order[i%2]
    p=E/"linux/artifacts"/Path(run["raw_latency_artifact"]["path"]).name
    compressed=p.read_bytes(); assert sha(compressed)==run["raw_latency_artifact"]["sha256"]
    raw=json.loads(gzip.decompress(compressed)); assert len(raw)==9 and set(raw)==set(run["workloads"])
    for name,stamps in raw.items():
        w=run["workloads"][name]
        assert len(stamps)==10080 and w["accepted"]==w["processed"]==10080 and w["failed"]==w["dropped"]==0
        assert percentile(stamps,.95)==w["latency_ns"]["p95"] and percentile(stamps,.99)==w["latency_ns"]["p99"]
    assert run["residual_threads"]==1 and run["resource_samples"]
    resource_count+=len(run["resource_samples"]); raw_count+=1
assert raw_count==60 and resource_count==695

cpu={}
for name in ("row_16","row_256","radar_side_256"):
    pairs=[]
    for j in range(30):
        pair=r["runs"][2*j:2*j+2]
        a=next(x for x in pair if x["side"]=="baseline")["workloads"][name]["cpu_seconds"]
        b=next(x for x in pair if x["side"]=="candidate")["workloads"][name]["cpu_seconds"]
        pairs.append(b/a)
    summary=r["comparison"]["summary"][name]
    assert statistics.median(pairs)==summary["cpu_ratio"]["median"]
    cpu[name]=statistics.median(pairs)

# Immutable P2 source scope and retained t2/t4/current feature evidence.
feature=load(ROOT/"docs/optimization/feature-results.json")
assert len(feature["assets"])==122 and feature["fresh_install"]["status"]=="unknown"
t6=ROOT/"docs/optimization/safety-review.md"; t8=ROOT/"docs/optimization/feature-review.md"
assert sha((ROOT/"opendbc_repo/opendbc/safety/tests/optimization/evidence/candidate/native.json").read_bytes())=="0d644435af45905b605059f3462c0c84e0c6d0edc1cea8e855557010b50e2cf7"
assert sha((ROOT/"docs/optimization/requirements-identity.json").read_bytes())=="b1eaf3970f7e4e298e27a5c777f2309d268ed7d98e6404ca263df774cccfcf0a"

# Report-local hygiene: no trailing whitespace; every relative link resolves.
text=REPORT.read_text(encoding="utf-8")
assert all(line.rstrip()==line for line in text.splitlines())
for target in re.findall(r"\]\(<([^>]+)>\)",text):
    local=target.split("#",1)[0]
    assert not local or "://" in local or (REPORT.parent/local).exists(),target
print(json.dumps({"passed":True,"tree_files":len(rows),"tree_bytes":sum(x["bytes"] for x in rows),"tree_sha256":sha(canonical),"preserved_paths":4484,"preservation_sha256":pres_hash,"raw_files":raw_count,"resource_samples":resource_count,"cpu_B_over_A":cpu,"candidate_diff_sha256_raw":r["candidate_diff_sha256"],"report_bytes":REPORT.stat().st_size,"report_sha256":sha(REPORT.read_bytes())},ensure_ascii=True,indent=2))
```
