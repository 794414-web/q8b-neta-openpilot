# 本轮有限实现与验收清单

本文件给下一阶段任务提供约束，不是开工、部署或车辆试验授权。t1只改[本目录](<README.md>)；后续每组须由captain把其正式 inScope/verify 与这里对齐后调度，不能通过在错误目录放同名占位实现、跳测试或改断言游戏门禁。工作分支为 `optimization/339dc5d-contract-baseline`，基线 `339dc5db481594ba7e08dede8b62255c0f727ffc`。

## 1. 三组交付边界

| 项目 / 组 | 本轮有限工作 | 接口/范围限制 | 必须区分的验收反例与结果 |
| --- | --- | --- | --- |
| S1 安全：native构建证据 | 在独立Linux源码副本重演旧safety harness构建报告；先核对现有fake_stm.h中的putui定义和include/条件编译，再判断错误是否仍成立；只允许不改变hooks语义的最小测试/构建工具修复，若当前已可构建则不强行修 | captain已amend：范围为fake_stm、test libsafety、新增现状测试和optimization；**生产控制/安全策略/原test_neta.py均outOfScope** | 原SHA与candidate各自记录gcc/flags/exit；必须从本次源码新构建，不能加载旧libsafety.so.new/rebuild；原test_neta.py原样执行并保留实际失败，不再强求exit0。现状characterization不能标车辆安全通过 |
| S2 安全：JSON对象边界证据 | 为D05的4210/7705路径建立fake/AST摘录现状characterization，交付“非法输入→接收路径失效”的局部证据；生产非dict拒绝修复保留为待另行需求/合同分配项 | 当前t2不允许改amap_navi；测试只在optimization或正式新增测试范围，不打开socket。不得借测试偷偷改生产解析或增加sender/重放规则 | null/[]/true/数字/字符串/坏UTF8/坏JSON与随后合法getinfo/TURN序列做可区分见证；当前失败如实留存；未来边界修复需保持所有合法dict/端口/映射，并经独立verify/review |
| P1 性能：可复测基座 | 扩展静态计数到全语言已约定业务分类；实现W1–W4同负载fake harness和Linux进程树测量；保留W5 unknown；输出逐文件归属、输入hash、原始样本 | 提案范围：docs/optimization测量工具和专用tests，不启动manager/native硬件，不把基准工具计作业务精简收益 | A/B使用相同输入/配置/版本的load contract；采集器空开销和重复波动报告；fake少发消息/少事件或单侧基准强制少worker必须失败；实现自身去冗余线程只在同功能/顺序证明后计收益；RSS/PSS不能混为一项；无P99样本不得给P99 |
| P2 性能：一个已界定的纯算法候选 | 优先评估[BlindspotRadar._is_row](<../../selfdrive/carrot/blindspot_radar_lib.py#L313>)重复扫描是否可合并为单遍形成min/max/bins；仅在profile/回归证明有收益后实施。若无收益则保留原实现并交反证 | 纯几何返回值、点数/跨度/最长连续箱/异常边界不变，阈值/hold/时钟/输入通道/频率/模型不变；不删min_points或过滤检查 | 空、低于min_points、相等点、负距离、同bin/空洞、边界floor、左右/静止/运动点、默认/自定义合法参数；原允许的异常行为另刻画；全结果逐事件相同，微基准收益不能上升为整机10倍 |
| P3 性能：仅证据支持的局部去重 | 如profile证明导航/App每帧重复字段转换/序列化存在，可最多再选一个私有纯函数提取或同帧只读快照；先列原调用/消费者和共享策略见证 | 提案范围：amap_navi / carrot_man / carrot_serv私有映射与相关tests；不改消息schema、20/10/5Hz、端口唯一属主、队列顺序/丢弃、参数回退、超时 | 心跳不能重发上一命令；所有bit与valid保持；异常不能静默变成功；外移到table/helper的规则仍计入业务分母。没有profile则本项不实施，不为凑数量改代码 |
| F1 功能：模型选择实际handoff | 修D02，把resolver选中的四路径显式交给ModelState/loader，建立fake Params/exists/open/loader测试 | 提案范围：[modeld](<../../selfdrive/modeld/modeld.py>)路径选择/构造参数及tests；不改模型、GPU backend、输出解析/控制行为。默认调用兼容须保留或一次性核对所有调用者 | -1/default、0..8、bytes/str/int/空/None/非法/越界；四文件缺任一个→原默认；assert fake loader收到所选四路径，不能只断言resolver返回；不反序列化真实pickle，不声称推理精度通过 |
| F2 功能：环境诊断可观察 | 扩展标准库只读诊断，清楚分出source-only、文件/ABI前提、缺系统SONAME/ICD提示和未实测项；保留默认run只预检 | 提案范围：release_support/verify及脚本/INSTALL相应注释与测试；不能为候选改旧发布manifest/资产hash来跳过保护；候选文件身份另有独立diff/清单 | 错Python/架构、缺资产、hash错、链接错、缺库/ICD、没有设备权限时给具体失败/unknown；无import运行模块/open硬件/外网探测；默认入口从任意cwd只调用verifier且原样返回码 |
| F3 功能：fresh安装闭环证据 | 在独立Linux aarch64实验环境新建本地CPython3.12 venv，用现有精确141pins执行安装或记录首个阻断，保存pip check输出与包/网络下载总量 | 提案范围：setup脚本和测试/文档；环境由captain安排；不在当前Q8B/原venv安装，不apt/sudo，不改pin版本、不uv sync、不自动启动 | 已有venv不删除、不指向原环境；缺llvmlite/wheel/SONAME/网络必须失败并留下证据；在线未返回不标成功；若缺独立aarch64环境则状态unknown，不能用x86安装冒充 |

本轮明确不实现：车辆0x08E/0x193策略、safety初始物理授权、更换mode/固件、bus2双发/FWD“修正”、队列限流丢命令、strict monotonic index/重连epoch策略、未知arg方向策略、bit4/5扩大消费者、交通灯视觉识别/道路能力、DSP迁移、删车型/模型/依赖、生产服务/参数/固件操作。它们留在[合同未知项](<CONTRACT.md>)，不是从目标中抹去；若需实现先回requirements建立事实。

## 2. 独立verification与review

Verification使用本SHA及每个候选SHA、相同已冻结输入，独立重放所有合法/非法/异常/超时反例，逐组确认代码未靠删功能和质量降标获益。所有实现先跑相关测试再进入review，review不能由实现者自己批准。S1的控制契约冲突不阻挡已界定的无行为变化工具/函数修复，但它阻挡任何车辆安全结论与部署。

基线/候选完整diff、源码/122资产身份、所有原有untracked保留、命令/环境/exit、测试失效及unknown、原始性能样本和20/10目标各自状态都是交付必需。将未达/不可达项保留到草稿PR；如果同负载证据不足，性能结果为unknown，不能改成“达标”。

review按同一去重账本，最多3轮（含初轮及Critical-only），改动影响的文件+直接消费者重扫。三次同因果验证失败即retire交残余，不无限重写。集成阶段才选择已通过项提交/推优化分支/草稿PR；不得合main、改tag、覆盖Release或发布新Release。部署/刷写/上车另需明确授权。

## 3. 执行环境与命令状态

| 环境 | 本轮已证实 | 可以承担 | 不能替代 |
| --- | --- | --- | --- |
| Windows AMD64 / CPython3.12.14 / MSYS Bash | Git身份、122资产hash、Python AST、合成摘录13项、两脚本bash -n；原verifier链接失败 | 静态/标准库测量工具、无副作用AST见证 | Linux symlink/exec位、aarch64 native/GPU或Q8B全局性能 |
| 本机 WSL Ubuntu-24.04 | 只读 `uname -srmo`=Linux6.18.58.1-microsoft-standard-WSL2 x86_64；`python3 --version`=3.12.3，均exit0 | 可建立独立Linux本地文件系统源副本做标准库/纯函数测试；本轮未在其中创建或运行工程 | Linux aarch64模型/固件、fresh Q8B安装；仅发行版存在不证明完整隔离 |
| GitHub Ubuntu CI | [source workflow](<../../.github/workflows/release-integrity.yml>)明确3.12、source-only与bash-n；[bundle workflow](<../../.github/workflows/release-bundle-check.yml>)仅workflow_dispatch | 候选PR上既有只读源码检查；单独获准后手动bundle复验 | CI代码存在不代表本轮已dispatch或通过；bundle会下载并写checkout资产，不能在用户原树运行 |
| 独立Linux aarch64/Q8B兼容实验主机 | unknown（未安排/未连接） | F3与后续获准native局部试验 | 生产Q8B不可用于当前任务；不通过SSH/manager探测获取结论 |

以下是已存在、已读过副作用的**标准库/语法命令**，在新的精确SHA Linux clone、Linux原生文件系统根目录执行。当前Windows对应结果见[existing-checks](<evidence/baseline/existing-checks.json>)，Linux本轮未执行，不写成PASS：

```bash
python3.12 -I -B release_support/verify.py --source-only
bash -n setup_python.sh
bash -n run_q8b.sh
python3.12 -I -B docs/optimization/characterize_excerpts.py
python3.12 -I -B docs/optimization/collect_baseline.py --ref 339dc5db481594ba7e08dede8b62255c0f727ffc --label baseline-linux
```

`collect_baseline.py`当前同时核对全部本地资产；干净clone无资产时会记录missing而不下载。先source-only符合源码路线；若正式验收需要full完整性，必须在独立临时clone导入已哈希的同tag资产后再运行 `python3.12 -I -B release_support/verify.py`。Windows不绕过fetch_assets的Linux限制。

安全harness现存入口为[libsafety_py](<../../opendbc_repo/opendbc/safety/tests/libsafety/libsafety_py.py>)（第61行直接ffi.dlopen旁边的libsafety.so，本文件不会自动重建）和[test_neta](<../../opendbc_repo/opendbc/safety/tests/test_neta.py>)；实际本地构建规则在[libsafety SConscript](<../../opendbc_repo/opendbc/safety/tests/libsafety/SConscript>)，由[opendbc SConstruct](<../../opendbc_repo/SConstruct>)包含。计划在**专用Linux隔离构建副本**、正确PYTHONPATH和安装测试依赖后，先从基线源码构建并记录新libsafety.so路径/哈希/编译argv，再运行 `python3.12 -m unittest opendbc.safety.tests.test_neta`；必须先读完整构建/导入依赖确认不触发设备，再由S1提供精确argv/实际失败。仅import成功不能证明新源码已构建。当前不是可在Windows直接运行的绿色verify合同，不运行全项目`pytest`：[根conftest](<../../conftest.py>)会导入manager、自动调用manager_cleanup，部分fixture还会初始化硬件/改电源模式/杀进程。新纯函数/边界测试路径还未实现，不在这里伪造能成功运行的命令；各组落实文件后由captain把正式verify指向实际路径并记录相关隔离条件。

F3的 `bash setup_python.sh --python /absolute/path/to/python3.12` 是**未来独立aarch64环境的安装命令**，当前没有执行许可，也不保证成功。所有本轮运行性能采样仅fake adapter；F3如触及pip构建子进程必须是无设备、无生产挂载的单独任务，不与“无子进程的协议harness”混写。

## 4. 请求captain的合同修订依据

- t2已由captain正式amend为S1的构建工具/现状characterization，生产控制/安全策略/原test_neta.py均outOfScope，原测试原样执行保留失败且不强求exit0。D05生产JSON边界修复尚未分配到实现合同，仅作characterization与后续提案；车辆TX/RX/FWD/controls_allowed另立需求。
- t3全局20/10目标保留，当前只能在P1/P2/P3范围交局部已验证收益；W5缺失和全部模型下界必须进入未达清单，而不能变更任务标签冒充全局完成。
- t4 fresh安装需要独立Linux aarch64；现有WSL/CI x86不满足native ABI。若无法安排，只能交失败/unknown和可复测步骤，不能将安装成功作为无环境也可自证的强制门。

上述修订是为了令后续质量门对应实际已知行为/路径/环境，不放宽用户20倍/10倍目标或车辆安全要求。
