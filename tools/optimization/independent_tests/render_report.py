#!/usr/bin/env python3
"""Render the t5 evidence report; never changes another team's evidence."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DOC = ROOT / 'docs/optimization/verification.md'
M = json.loads((ROOT / 'docs/optimization/independent-metrics.json').read_text())
P = M['static']['payload']
A = '../../tools/optimization/independent_tests/evidence/run-20261212-t5a/'
B = '../../tools/optimization/independent_tests/evidence/run-20261212-t5b-micro/'
C = '../../tools/optimization/independent_tests/evidence/run-20261212-t5c-boundaries/'


def link(label, path):
  return f'[{label}](<{path}>)'


def number(n, decimals=6):
  return f'{n:.{decimals}g}'


lines = [
'# t5 独立回归与性能验收', '',
'独立取证已完成；候选原性能采集器在规定隔离条件下有可复现失败，记为 **V-T3-001 / high / 未解决**，交 t7 正式审查。功能、现状诊断和独立补充采样的成功不能抵消该失败，也不构成合并、分发或车辆安全批准。全局 20 倍 / 10 倍目标没有获得达标结论。', '',
'## 版本与隔离', '',
f"基线与候选 HEAD 均为 `{M['baseline_commit']}`，分支 `optimization/339dc5d-contract-baseline`；候选尚未提交，HEAD 不能单独代表候选。实测快照集合 SHA-256 为 `{M['candidate_source_set_sha256']}`，每个被测源码、fixture、采集器、库和原始输出的 SHA 见 {link('独立机器结果', 'independent-metrics.json')}。快照当前复核无漂移。新增独立采样器和时序探针另有执行 SHA，未借用旧 .so 或未绑定的候选字节。", '',
f"需求 25 文件集合 `{M['requirements_frozen_set_sha256']}` 逐项一致；122 资产和 30 个起始 untracked 文件全部复核一致。{link('快照及原证据前后指纹', A + 'snapshot.json')}记录 S/P/F 现有报告、原始样本和日志未被改写；原生产安全源码、原测试、schema、参数/依赖 pins、固件及既有发布清单保持原字节。系统工具仍有未公开 artifact identity 字段的警告；这里提供外部 SHA 绑定，不声称消除该工具层限制。", '',
'执行环境为独立 WSL Ubuntu 24.04 / Linux 6.18.58.1 / x86_64、CPython 3.12.3、GCC 13.3.0，native 私有依赖含 SCons 4.9.1。每次测试使用新的 mount/network/PID namespace 与 chroot，以 uid/gid 65534 执行，/usr 只读；无 /sys、/data、/mnt、/root、生产参数或硬件透传。仅有 null/zero/random/urandom 与本次私有 shm 目录，网络仅隔离且未启用的 loopback。HOME、cwd、日志、参数、缓存均私有；消息、Params、socket、数组/GPU/pickle 叶依赖使用明确替身。', '',
f"{link('功能隔离回执', A + 'linux/isolation.json')}与{link('独立性能隔离及每轮环境', B + 'linux/micro.json')}保留实际挂载、设备、接口和环境。没有 manager/pandad、真实 CAN、相机、车辆、生产 Q8B、安装/刷写/外传、主分支合并、tag/Release 操作；没有运行根 pytest 或旧启动链。", '',
'## 必须交回的新增失败', '',
f"**V-T3-001**：{link('benchmark.py:70', '../../tools/optimization/benchmark.py#L70')} 当前 SHA `5698d9a526a6512adb1f02ecba0f5a008926a1fd5d1c54d37a86d99cfbbc972c` 对 /proc/self/status 的每个冒号字段执行 `value.strip().split()[0]`。隔离降权 `setgroups([])` 后合法 `Groups:` 字段没有 token，采样线程和最终样本两处均抛出 IndexError。首个 baseline worker exit 1，没有可用原工具 A/B 资源样本；{link('完整失败日志', A + 'linux/00-baseline-failure.json')}与{link('外层非零退出', A + 'namespace-command.json')}保留。", '',
'所需修复：由原实现组使 /proc 解析容忍合法空字段，明确缺失必要资源字段的可见失败，并加入无补充组/空字段回归；在同样 namespace/chroot 下重跑原采集器。t5 未修改该文件，未删断言、跳过门或重新标记原命令为成功。', '',
f"本轮另外运行{link('自有字段限定采样器', '../../tools/optimization/independent_tests/run_micro.py')}，它只提取 VmRSS/VmHWM/Threads/Pss，在 A/B 两侧采用完全相同实现；真实资源来自 /proc，不是分配计数。该采样是独立补充，执行 SHA 在机器结果 micro.tool_hashes / {link('身份回执', B + 'identity.json')} 中，**不能替代原工具通过**。", '',
'## 安全组独立重演', '',
f"{link('基线原始回执', A + 'native-baseline.json')}与{link('候选原始回执', A + 'native-candidate.json')}均来自新隔离源副本。精确 baseline archive 的原小写构建命令 exit 1，大写入口 exit 2，错误日志保留；随后对未修改的基线 C/头文件按原规则 flags 直接 gcc 编译/链接 exit 0。候选在 opendbc 根目录执行小写 `python -m scons -B opendbc/safety/tests/libsafety/libsafety.so` 两次均实际 compile/link，exit 0，mtime 前进。", '',
'候选构建的必要前提为 PYTHONPATH 显式包含 `/work/source/opendbc_repo/opendbc/safety/tests/libsafety:/work/deps:/work/source/opendbc_repo:/work/source`，其中测试目录提供 scons 适配器；不能在任意 cwd/纯净 PYTHONPATH 宣称同一命令已通过。两侧库均在构建前缺失；新库大小均 149,576 B，SHA-256 均为 `a90295777f14611dd6572f8d20309e3cc6f92cd39dc9d0d42173ce82dec36b41`，CFFI 实际加载路径与本轮 SHA 已核对。fake_stm 原有 putui 未变。', '',
'13 项现状测试 exit 0，证明观察到的行为能重演：mode35 初始 controls_allowed=true；193 bus0/64 允许，bus2/错长度拒绝；08E bus0/2 允许、bus1/错长度拒绝；relay fault 阻断；08E 真实 helper 会报告越界但最终 TX 仍允许；RX 检查表为空，合成时钟超过 2,000,001µs 不撤销 controls。observer 是独立测试库，调用真实 helper 并保留其返回，未替换 firmware。上述行为不证明物理授权、限幅或车辆安全正确。', '',
'原完整 `python -m unittest -v opendbc.safety.tests.test_neta` 在基线、候选均 exit 1：common→CANPacker→Hyundai 导入 `openpilot.common.params`，实际最末错误为 `ModuleNotFoundError: No module named openpilot`。未执行到的完整继承断言仍 unknown。另一次候选七个原显式方法 AST 回放保持原行号和断言，6 fail / 1 pass、exit 1（原 50/58/62/72/76/90 行冲突）；它不包括继承项，不能代替原完整套件。', '',
'D05 两接收循环的 null/[]/true/数字/字符串使 AttributeError 终止，随后合法包未取出；坏 UTF8/坏 JSON 后合法包继续。此为生产未修缺陷的现状证据，未虚报无效输入已安全拒绝。固件身份、线束、物理授权、193 语义与真实 RX 新鲜度策略继续 unknown。', '',
'## 功能矩阵、失败路径与消费者', '',
'| 冻结项 | 本次独立结果 | 验证边界 / 保留项 |',
'| --- | --- | --- |',
'| NAV-1 | 真实 TBT 函数、已知/未知映射与原始负值/异常输出前后等值 | 真实路线与 App 准确率 unknown |',
'| APP-1 / APP-2 | 发现 getinfo/index/回包去重、命令白名单、TURN/OVERTAKE、心跳/KEEP/重复/乱序/缺 index、FIFO 重放一致 | 仅 fake transport；未知方向、旧 index 覆盖与多源/epoch 残余未改 |',
'| BSD-1 | NETA CarState 与消费者源码保持基线 | 原车信号/实车信任语义与动态结果 unknown |',
'| BSD-2 | 位图左/右各0..63 × lineValid两值，每版本共8192组输入，真实 amap_side_flags 与固定掩码一致；None/0、1s/2s边界通过 | bit4/5 未扩展到消费者；物理失效策略 unknown |',
'| BSD-3 | 真实行检测/单侧检测、穷举与新增 seed339 的3000组合法参数、负数/NaN/inf/异常、独立开关、SR0.599/0.6/0.601s前后相同 | 无传感器真值或误检/漏检质量结论 |',
'| LIGHT-1 | 真实控制方法2秒边界及客户端超时状态一致 | 静默期间没有主动控制灯超时保证；无硬件执行 |',
'| LIGHT-2 | 源码及消费路径保持基线 | 本次没有新灯色检测准确率或真实纵向结果 |',
'| MODEL-1 | 原8测试通过；真实 main→ModelState→四文件 loader/metadata消费者，新增基线负对照显示 modelid1 旧代码读默认，候选读取1-dtr四文件 | fake pickle/数组/GPU叶；真实推理与精度 unknown |',
'| CFG-1 | 全配置值/枚举/边界、body/CSRF、旧GET首键/power spy、真实完整HTML与CSP响应、Linux权限/链接/FD及并发验证 | 旧GET可写/电源副作用；读可跟随链接；非原子读写/短写残余保留 |',
'| CFG-2 | 生产参数读取优先级与硬编码路径未变，测试全部独立adapter/目录 | 设置 CFIF_PARAM_DIR 不能证明全服务隔离 |',
'| DIST-1 | 全122资产、旧清单不变；候选Linux source-only exit1、environment exit1保留 | 旧发布清单6处候选哈希不符，环境另非aarch64；未改清单绕过 |',
'| DIST-2 | 默认入口/任意cwd/空格路径/返回码、相机假节点/parser、隐私哨兵、141pins过滤与pip check调用序列的19项测试通过；Bash语法通过 | 没有独立aarch64，fresh install/pip check/下载量 unknown；真实--start未运行 |',
'| SAFETY-1 | 仅构建/加载身份及现状重演、生产控制字节不变 | 原完整测试失败，安全认证/实车 unknown |', '',
f"具体日志：{link('模型8项', A + 'linux/model-tests-command.json')}、{link('功能/入口/隐私19项', A + 'linux/feature-tests-command.json')}、{link('原runtime15项', A + 'linux/runtime-tests-command.json')}、{link('独立5项', A + 'linux/independent-tests-command.json')}均 exit 0；{link('补充时序及位图探针', C + 'command.json')} exit 0。{link('独立文件/模型消费者观测', A + 'linux/independent-observations.jsonl')}保留原值。", '',
'并发与清理的成功范围：三轮四个真实 worker 排空 FIFO 后退出；独立每侧4写线程共400次、4读线程共1200次结束，无残留线程。读取空值出现基线84次/候选82次，说明现有截断写并不提供并发原子一致性；次数是调度相关观察，不是性能配对。符号链接写以 errno40拒绝且目标不变，权限不足可见；200次正常写读后 FD 4→4。读 helper 仍可跟随私有链接；注入短写12仅落1而未报错，fsync错误在数据已写后抛出，均原行为，未认证事务安全。', '',
'时序补充：客户端 last_seen age0.999s存活、1.0/1.001s失活；blinker control在1.999/2.0s保留，2.001s且调用后续包处理才清除。lane真实接收方法设置3秒socket timeout，合成无效包持续到5.998s仍保留0s有效帧；8.998s注入socket timeout后清两侧。测试不把socket超时错写成“3秒无有效帧必失效”。', '',
f"{link('72000调度点与生命周期', A + 'linux/schedule.json')}按1/8/64客户端各24000个fake-clock tick重放，每场景2400命令、2400心跳、12000发布、6000雷达更新、0丢弃，前后全量输出摘要一致。这里的1200秒是虚拟时间，不能替代W5或实时时长。64个新IP首包[]后clients=0但64个queue/active仍留；100000条慢消费者FIFO全积压，maxsize=0。它们是原残余，不被正常已登记客户端的清理成功抵消。", '',
'## 独立补充性能结果', '',
'以下全部为同机同输入的30对、A-B/B-A交替、每函数每侧每轮10080事件、每轮先1000调用预热；每指标每侧302400条原时延。全部60份压缩原数组已逐项核对SHA、计数、P95/P99与失败/丢弃计数，没有挑最快样本。CPU取真实进程时间；空循环原值与扣除值同时留存，资源采样线程计入线程/CPU。配对bootstrap种子339、10000次，区间为CPU B/A比值95%区间。', '',
'| 局部负载 | 基线/候选CPU秒中位数 | CPU B/A中位数 [95% CI] | 基线/候选P95 ns | 基线/候选P99 ns | 基线/候选吞吐 event/s |',
'| --- | ---: | --- | ---: | ---: | ---: |',
]
for name, row in M['micro']['workloads'].items():
  if name == 'timer_empty':
    continue
  ci = row['cpu_ratio_paired_bootstrap95']
  lines.append(f"| {name} | {number(row['baseline_cpu_seconds']['median'])} / {number(row['candidate_cpu_seconds']['median'])} | {row['cpu_ratio_B_over_A']['median']:.4f} [{ci[0]:.4f},{ci[1]:.4f}] | {number(row['baseline_p95_ns']['median'])} / {number(row['candidate_p95_ns']['median'])} | {number(row['baseline_p99_ns']['median'])} / {number(row['candidate_p99_ns']['median'])} | {number(row['baseline_throughput']['median'])} / {number(row['candidate_throughput']['median'])} |")
lines += ['', 'row16、row256和radar_side256复现局部CPU收益；未改函数的波动不认领为优化。没有任一局部CPU项目达到10倍阈值，局部收益也不能外推整机。', '',
'| 单worker含harness资源 | 基线中位数 | 候选中位数 | 配对B/A中位数 |',
'| --- | ---: | ---: | ---: |']
for name, row in M['micro']['resources'].items():
  lines.append(f"| {name} | {number(row['baseline']['median'], 9)} | {number(row['candidate']['median'], 9)} | {row['paired_ratio']['median']:.5f} |")
lines += ['', f"RSS每100ms/PSS每1s，实测最大采样间隔 {M['micro']['sampling']['max_gap_seconds']:.6f}s；采样周期、逐轮样本、CPU与时延CV、min/max及bootstrap都在机器结果中。RSS/PSS没有10倍下降；VmHWM是单进程解释器/fixture/harness/时延数组峰值，不是全树/cgroup峰。没有温度/频率/governor控制、冷缓存或aarch64/GPU，真实W5、全树峰值与正式7×1200s paced运行仍unknown。", '',
'## 固定分母、代码和目标差距', '',
f"独立重新解析精确Git的1525个Python文件，AST代理基线全仓336287、业务45125、目标6879。当前业务45209、目标6963；单独雷达模块447→449。含非docs测试/测量新增的全仓代理 {M['static']['candidate_proxy_frozen_scope_plus_nondoc_additions']['all_python']}；再含docs测量工具为 {M['static']['candidate_all_python_including_doc_measurement_additions']}。逐文件归属及SHA已保存，新增工具计入源码总量，不当作业务节约。业务Python代理阈值2256.25，当前约阈值20.04倍；多语言语义业务量仍unknown。", '',
f"按冻结的常规文件范围重新求和为 {P['baseline_source_bytes']:,} B，加全部资产 {P['assets_bytes']:,} B = **{P['baseline_fixed_payload_bytes']:,} B**；23个链接目标文本386 B按既定口径另外记录，未更改分母。原路径候选为 {P['candidate_same_original_paths_bytes']:,} B；全部可见新增文件（含实验输入/日志和工具）的采集时快照为 {P['candidate_with_all_visible_additions_bytes']:,} B，单列到逐路径长度，不把测试证据成本藏到别处。该新增总量会随后续报告/集成变化，不冒充实际安装树或分配块。", '',
f".pkl/.onnx全部路径下界重新求和为 **{P['model_bytes']:,} B**，不是仅modeld目录；固定payload的10%仍为 **{P['target_10pct_bytes']:,.1f} B**。仅保留模型已占基线{100 * P['model_only_lower_bound_ratio']:.3f}%，最大可达缩减倍率≤{P['max_possible_ratio_reduction_from_model_lower_bound']:.4f}。因此保留全部资产且按该逻辑字节口径的磁盘10倍不可达。安装树、venv、系统驱动、allocated块和端到端冷下载没有同环境实测，仍unknown；既有完整包385703083 B、runtime包325586159 B仅声明长度，本轮没有重新下载或重包。", '',
'本次t5静态汇总器初版误把386B链接文本加入常规文件分母，并只取modeld目录作模型分组；已在自有工具内修正为冻结口径并加assert，原首版与原因完整保留在schema_scope_correction关联文件。未改需求文档、三组原文证据、输入或原始性能样本。', '',
'| 用户目标 | 本次判定 | 差距 / 缺口 |',
'| --- | --- | --- |',
'| 全语言业务有效逻辑≤基线1/20 | unknown / 未验证；Python代理未达 | 45209>2256.25；跨语言语义/归属未完成 |',
'| 全局内存≤基线1/10 | unknown | W5缺失；局部RSS/PSS/HWM未达 |',
'| 全局CPU≤基线1/10 | unknown | W5缺失；独立局部收益约6.6%～29.7%，原采集器另有失败 |',
'| 固定payload逻辑磁盘≤基线1/10 | not achieved / 保全部模型时不可达 | 模型333265287 B>74582821.4 B |',
'| 实际安装磁盘≤基线1/10 | unknown | 无独立安装树/allocated/venv/驱动同负载对照 |',
'| 全功能端到端冷下载≤基线1/10 | unknown | 无fresh路线实收字节；声明包长度不能替代 |', '',
'## 可复测入口与交接', '',
'本目录的run_isolated.py、run_micro.py、probe_timeouts.py均要求Linux namespace/chroot权限；从新建专属输出目录执行，绝不指向其他组的证据目录。具体argv、cwd、环境和exit均在上述原始JSON，依赖目录只读复制；没有安装到系统/既有venv。summarize_independent.py可从压缩原时延复算结果，render_report.py只写本报告。', '',
'```bash',
'python3 tools/optimization/independent_tests/run_isolated.py --source "$REPO" --deps "$PRIVATE_DEPS" --out "$NEW_T5A"',
'# 上条本次exit1是原采集器失败，不应改成成功。',
'python3 tools/optimization/independent_tests/run_micro.py --source "$REPO" --out "$NEW_T5B"',
'python3 tools/optimization/independent_tests/probe_timeouts.py --scratch-root "$T5A_SCRATCH/root" --out "$NEW_T5C"',
'python3 tools/optimization/independent_tests/summarize_independent.py --root "$REPO" --evidence "$T5A" --micro-evidence "$T5B"',
'git diff --check',
'```', '',
'交接结论：t5交付的是完整独立证据与真实失败清单，V-T3-001必须由t7按正式review裁决；原工具未通过、旧清单候选hash失败、原完整safety失败、fresh aarch64与W5未知均保留。t2无生产行为变化的构建诊断与t4真实handoff可继续独立审查；任何全局20/10达标、Q8B可用、车辆安全或发布可用的宣传均不受本报告支持。', '',
]
DOC.write_text('\n'.join(lines), encoding='utf-8')
print(json.dumps({'report': str(DOC), 'bytes': DOC.stat().st_size}))
