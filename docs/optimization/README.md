# Q8B 优化需求与基线冻结（t1）

本轮基线为 `339dc5db481594ba7e08dede8b62255c0f727ffc`，优化分支为 `optimization/339dc5d-contract-baseline`。2026-12-12（Asia/Shanghai）的只读 GitHub API 采样显示远端 main、发布 tag 均指向该 SHA，Release 仍为公开 prerelease。122/122 运行资产的本地长度及 SHA-256 与发布清单一致。当前阶段只新增本目录的需求、测量程序和证据，未修改运行源码、资产、参数或固件。

此冻结允许进入后续**隔离实现质量流程**，不表示功能、全局优化目标或车辆安全已验收。20 倍代码简化和内存、CPU、磁盘/下载各 10 倍目标原样保留；本次没有整机性能样本，结果是 `unknown`。多语言业务有效逻辑量也尚无完整语义统计，Python AST 数不能代替全局分母。

- [功能、安全与兼容契约](<CONTRACT.md>)：输入域、输出、顺序、新鲜度、失败策略、已知与未知状态。
- [版本和静态基线](<BASELINE.md>)：精确版本、122 资产、起始用户文件、静态统计、已有失败与回滚说明。
- [同负载测量协议](<BENCHMARK.md>)：固定分母、工作负载、环境、重复次数、误差、10 倍/20 倍判定及下界。
- [诊断账本](<DIAGNOSIS.md>)：Full Sweep，review→test→debt→audit 去重结果，无无依据评分。
- [有限实现清单](<IMPLEMENTATION_PLAN.md>)：安全、功能、性能组的明确范围、验收反例和隔离 Linux/CI 命令。
- [机器可读工作负载](<workloads.json>)：W0静态census已执行，W1–W4标记为planned/synthetic；真实同版本道路/设备输入仍是unknown。
- [基线摘要](<evidence/baseline/summary.json>)、[Git 文件身份](<evidence/baseline/git-tree.json>)、[运行资产逐项身份](<evidence/baseline/assets.json>)、[原有未跟踪资产](<evidence/baseline/untracked-preserved.json>)、[公开远端快照](<evidence/baseline/remote-public.json>)。
- [现有预检实际结果](<evidence/baseline/existing-checks.json>)、[13 项合成摘录见证](<evidence/baseline/contract-witnesses.json>)与[兼容面快照](<evidence/baseline/compatibility-surfaces.json>)（255参数定义、9模型目录、15个amapNavi字段、86服务名）。见证仅执行挑选的AST方法；兼容面仅做文字/AST提取，均不导入工程、不建立socket、不运行模型或manager。

本任务没有运行安装器、下载运行包、CI 工作流、Panda harness、manager、native 模型推理或任何设备命令。两个原预检在 Windows 因 23 个链接文本占位而返回 1；该失败被保留，不能通过改清单或把文本文件宣称为 Linux symlink 消除。Linux 复测方式见[实现清单](<IMPLEMENTATION_PLAN.md>)。
