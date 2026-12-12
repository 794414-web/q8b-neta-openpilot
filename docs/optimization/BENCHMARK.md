# 同负载测量与 20 倍 / 10 倍判定协议 v1

本协议在生产代码变更前冻结。基线是 `339dc5db481594ba7e08dede8b62255c0f727ffc`；候选必须记录完整 SHA、diff、输入和测量器 SHA，禁止把配置减少、模型替换、消息降频、画质/精度降低、车型/接口裁剪或局部数据挑选当优化。静态、合成离线、真实录制离线、独立台架、设备/道路结果各自标注，跨层不外推。

## 1. 固定分母与结果视图

| 视图 | 固定文件/过程域 | 当前基线 | 目标判定 |
| --- | --- | --- | --- |
| 全局源码 | 基线 Git tree 所有业务/依赖/生成/测试分类及候选新增文件；链接只计一次 | [Git tree](<evidence/baseline/git-tree.json>)；Python 结构量 336,287；全语言有效业务逻辑量 unknown | 报全仓总量与各分类；不得用第一方/目标模块比例代表此行 |
| 可比较业务逻辑（20 倍主目标） | 第一方 authored 业务逻辑全部语言，含运行/安装/发布必要逻辑；NETA 本地适配纳入第一方；外移/表驱动/生成器携带的业务规则仍归原域 | 业务 Python AST 候选 45,125；多语言语义有效逻辑量 unknown | 最终有效逻辑量 ≤ 固定基线 / 20；只有完整跨语言统计和功能等价证据同时满足才达标 |
| 目标模块 | [采集器 TARGETS](<collect_baseline.py>)16 精确路径以及候选为其新增/提取的代码、表、生成器 | 13 Python 共 6,879 AST 语句；其他语言有效量 unknown | 仅局部报告，不替代主目标 |
| 运行全局 | 相同进程集合、模型、native、参数、消息/图像、采样时长、错误恢复和日志策略 | RSS/PSS/CPU/线程/时延/吞吐全部 unknown | 内存及 CPU 分别 ≤ 基线 / 10，且全功能/质量不退化 |
| 存储 | 源码＋全部资产 payload；另列实际安装树、venv、cache、日志、Git、系统驱动 | payload 745,828,214 B；实际 allocated/install unknown | payload、实际安装磁盘、冷下载分别比较；不得借移到缓存/系统/按需下载隐藏成本 |
| 下载 | 完整包或 clone+全部资产两种安装路线各自记录总接收字节；含必要依赖，缓存命中率单列 | 完整 tar API长度 385,703,083 B，runtime tar 325,586,159 B；端到端冷下载 unknown | 逐路线总冷下载 ≤ 基线 / 10；若某项 unknown 则该项未验证 |

代码简化主指标不是物理行数。Python 先采用 AST stmt（除 docstring）和 token 量作为可复测结构代理；跨语言有效逻辑量需对 C/C++/Cython/Bash/JS/TS/Cap'n Proto/CL 等锁定解析器版本，并审核作者源、生成器及业务数据表归属。现有[逐文件 census](<evidence/baseline/source-metrics.json>)只提供已识别后缀的长度/物理行和 Python AST。完成解析前，全语言主指标仍为 unknown，不能用局部代理替代。不得删除注释、许可证、安全检查或把多句压一行降低指标。

重复决策另记**确认同一策略、同一所有者、需要同步修改的决策数**；语法相同只是检索候选。[条件 AST 候选](<evidence/baseline/duplicate-condition-candidates.json>)保留路径和位置。复杂度按函数报总量、中位数、P95、最大值及超过阈值的函数，不将函数拆分后的 CC 总量变化误作行为简化。Python CC 代理固定在[采集器](<collect_baseline.py>)注释；非 Python 当前 unknown。新增代码必须计入，绝不事后重分类基线分母。

## 2. 负载与输入身份

[workloads](<workloads.json>)是 v1 输入定义，所有运行项均为 **planned / synthetic**。已有[13 traces](<evidence/baseline/contract-witnesses.json>)只刻画隔离 AST 摘录，未测性能。真实同 SHA、同模型、同参数的传感器/车辆日志缺失，不复制生产私有参数或原始日志来补齐。

- W0：静态 Git tree / manifest / 122 资产，不启动任何工程。读取不可变 Git blob，主机 Windows 的链接占位不参与源码计数。
- W1：导航/App 命令和状态转发。固定源 IP 为文档保留地址 192.0.2.0/24，1/8/64 客户端，20 Hz 调度、命令 2 Hz、心跳 2 Hz；合法字段逐项覆盖，重复、乱序、KEEP/空方向、断流/重连、无 index 和未知命令另作反例。只能用 fake transport/scheduler，不能向真实端口发包。时序结果按毫秒级 fake monotonic 时间戳冻结。
- W2：盲区/车道/SR。目标点数量 0/16/256，四象限、相同距离、丢帧、0.6/1/2/3 秒边界、各独立开关及 lineValid 失效。使用明确 m/mm、m/s 和版本字段；没有车辆真值，不推断碰撞安全。
- W3：cfif 参数/页面。固定 CONFIG_DEFS 清单，空文件、有效所有枚举/边界、非法 key、控制字符、符号链接、写入失败/短写、并发读写；使用临时参数目录与 fake request/response，power action 仅 spy，禁止子进程和监听服务器。
- W4：模型选择。modelid `-1`、`0..8`、bytes/str/int/None/空/非法/越界；每模型四文件齐全与缺任一文件。只测路径选择及传入加载器的四元组，fake loader 不反序列化 pickle、不创建 GPU 上下文。
- W5：全局真实运行负载。当前 **blocked/unknown**：缺同版本脱敏输入、独立匹配 Q8B/GPU 环境及获准的无设备执行入口；不通过启动 manager 获得。需要后续独立任务及授权，W1–W4 的结果不能替代它。

在开始正式 A/B 前，将固定规范生成的字节流与参数快照保存为审查输入，记录 SHA-256、seed=339、事件数、原始字段/顺序/节拍。新增 fixture 必须先补基线再跑候选，不能只给优化后有利输入。输入哈希的当前值为：规范文件可由后置验收算出；W1–W4 完整展开流与真实 W5 均 **unknown（未生成/未运行）**。

## 3. 同机同环境设计

正式性能实验用独立 Linux 主机/VM/container，无 USB/Panda/摄像头/串口设备透传，无 CAN socket/接口，无生产挂载；禁止 manager、pandad、flash/recover、安装/升级 OS。进程白名单只允许审过的 isolated harness。不能仅凭 `start_net=False` 或设置 prefix 宣称隔离：现构造器仍建立消息对象并查询网络，且参数存在硬编码回退。

固定并记录：CPU型号/核心/内存、架构、kernel、OS、文件系统/块大小/压缩/去重、容器镜像 digest、Python及每依赖版本、编译器/flags、CPU affinity/governor/频率/温度、GPU/驱动/ICD、模型哈希、线程限制、业务参数与环境变量、输入/测量器 SHA、是否冷缓存。aarch64 native 必须在匹配 ABI 环境测；x86 CI 不能给 Q8B 性能结论。机器/CPU/GPU/编译参数不同的样本不得做优化倍率。

参数、HOME、LOG_ROOT、PARAMS_ROOT、CFIF_PARAM_DIR、XDG缓存、COMMA_CACHE、OPENPILOT_PREFIX、消息共享内存、临时目录和 cwd 必须全部独立。prefix 只覆盖部分路径，硬编码 `/data/params/d`、`/dev/shm/params`、`~/.comma/params/d` 与 `/tmp` 需在私有 mount namespace 中落到临时目录，或替换为 fake adapter；用 audit hook 加 OS namespace 拦截越界 open/socket/subprocess。任何越界事件使样本失败，不统计为低资源结果。

默认 1 次预热（60 s），7 组 paired runs（每次测量 1,200 s；相同输入至少 24,000 个 20 Hz 调度点），按 A-B/B-A 交替顺序；先固定输入后才测。冷启动另做 7 次全新进程，缓存冷/热分开。短函数 microbench 以相同事件量至少重复 30 次并扣除单独测的计时器空循环开销，标签始终为局部 synthetic。任何改变业务节拍/事件数/模型文件/错误输出，或在两侧用不同参数强制worker数的试验均不可比；实现自身在同功能约束下减少冗余worker可作为优化，线程结果必须如实报告。

## 4. 每一项指标的测法

| 指标 | 固定测法 | 报告方式/误差 |
| --- | --- | --- |
| RSS | 每 100 ms 采 `/proc/<pid>/status` VmRSS 或 smaps_rollup Rss；含进程树、子进程清单 | 单进程与全树分开；树 RSS 会重复计算共享页，须注明；给 median/P95/peak |
| PSS | 每 1 s 采每进程 smaps_rollup Pss 后求和；同权限/采样周期 | 是全树内存主指标，RSS另报；采样可能漏短峰，不能用PSS低值掩盖峰值 |
| 峰值 | VmHWM、wait4 rusage、cgroup v2 memory.peak 各自单列 | ru_maxrss最大子进程不能冒充树峰；cgroup含cache与否说明；工具不可用记unknown |
| CPU时间 | `/proc/<pid>/stat` utime+stime（除以 CLK_TCK），含已退出子进程wait4；cgroup cpu.stat交叉核对 | user/system/total秒；每个成功输入事件 CPU秒；采样损失/后台负载报告 |
| CPU占用 | `100 × tree_CPU_seconds / wall_seconds`，100%=一个核心，另列按核数归一化值 | 不混用两种百分比分母；与CPU时间/吞吐一起看 |
| 线程/进程 | 每100 ms `/proc/<pid>/task` 和 cgroup进程表 | steady/max/退出后残留；不能减少功能worker却标性能提升 |
| 吞吐 | 相同输入已接收/有效/处理/丢弃/输出事件计数，成功完成量/秒 | 满足规定20/10/5Hz节拍；丢包/排队长度/失败恢复全列 |
| 时延 | `monotonic_ns` 接收到完整输出，保存逐事件原始样本；队列等待与计算分开 | nearest-rank P95/P99、max；至少10k有效事件；丢弃/超时算失败，不能排除后再算 |
| 磁盘 | 固定清单逻辑字节、`du` allocated block总量、venv、cache、日志、Git和OS分别计 | 不依赖Windows压缩/稀疏/重复链接；去重和reflink节省另列，不当业务优化 |
| 下载 | 空cache全新安装路线接收总字节，源码/资产/外部wheel分别累加；重试流量另列 | API size是声明大小；实际网络总量须实测。热缓存/按需第一次与全功能累计成本分列 |

每对 A/B 给原始数、ratio=B/A、节省 `1-ratio`、7 对中位数与 min/max，并按 paired bootstrap（seed=339，10,000次）给95%区间。报告采样间隔、计时分辨率、空采集器开销、run-to-run CV、温度/频率漂移。若误差区间跨阈值则结论 unknown/未达可验证门，不能靠挑最快一次过线。不得仅以平均值掩盖 P99、峰值、丢帧或异常路径退化。

## 5. 目标、下界与可行性

用户目标保持：可比较业务有效逻辑量 ≤ B/20；全局内存、CPU、磁盘和下载分别 ≤ B/10。第一方 Python AST 候选 45,125 对应代理阈值 2,256.25，但这**不是**跨语言业务目标阈值；跨语言 B 目前 unknown。全仓 Python代理336,287对应16,814.35、目标模块6,879对应343.95只作补充视图，不能择小分母或只交某一模块达标。

保持现有全部模型字节不变时，模型文件本身 333,265,287 B，大于固定 payload 745,828,214/10=74,582,821.4 B；全部122资产599,228,061 B更大。因此**在保留全部发布资产、按逻辑字节统计的此固定范围内，磁盘10倍目标不可达**，仅模型下界已使最大倍率≤约2.238。硬链接、压缩文件系统或延迟下载不能降低该逻辑成本；实际安装、物理分配块和冷下载的其他分母独立保留。

完整包声明长度的10%为38,570,308.3 B，而当前runtime tar为325,586,159 B；若继续复用相同runtime压缩包则这一下载路线无法10倍。若重新打包而保持每文件哈希，压缩可行性须实测，不能从未压缩下界推断压缩熵下界。既有tag/Release不重包、不覆盖；任何新分发只在后续授权范围处理。

CPU至少必须处理固定事件/图像和模型运算；内存至少要容纳相同模型权重、工作缓冲和消息窗口。模型内存布局、驻留权重、运算量和第三方/native开销下界尚为unknown，不能给未经测量的10倍可行性承诺。DSP后端可用性、所有车型、红绿灯识别准确率或道路能力均非本轮可承诺输入。第三方/模型/固件不删改，必要依赖费用不能移出报表。

最终交付必须逐目标列 achieved / not achieved / unknown 与完整证据。不达20倍/10倍不降低阈值；可交已验证局部优化并清楚标为局部，但全局目标仍留在未达清单。
