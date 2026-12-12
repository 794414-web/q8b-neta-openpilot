# 精确版本、资产与起始基线

本文件固定 2026-12-12（Asia/Shanghai）的 t1 现场。原始证据来自[不可变 Git 源码采集器](<collect_baseline.py>)，汇总见[summary](<evidence/baseline/summary.json>)。采样主机为 Windows 11 build 26300 / AMD64，CPython 3.12.14；设备发行记录的 Linux aarch64 / CPython 3.12.16 仅为历史环境，二者分别记账。

## 1. 版本与保留状态

| 项目 | 已核对事实 | 证据 |
| --- | --- | --- |
| 起始 HEAD / main | `339dc5db481594ba7e08dede8b62255c0f727ffc`；提交时间 2026-12-12 00:28:13 +08:00；标题 Preserve recorded symlink text during safe release extraction | [summary](<evidence/baseline/summary.json>) |
| 优化分支 | `optimization/339dc5d-contract-baseline`，由该 SHA 新建，main 未移动 | [summary](<evidence/baseline/summary.json>) |
| origin | `https://github.com/794414-web/q8b-neta-openpilot.git`，fetch/push 配置一致 | [summary](<evidence/baseline/summary.json>) |
| 远端 main 与 tag | 公开 HTTPS GET 返回 200；两者均为上述 commit；本地没有 tag ref，未 fetch/pull 或创建/移动 tag | [remote-public](<evidence/baseline/remote-public.json>) |
| Release | id `478476688`，draft=false，prerelease=true，target_commitish=基线 SHA，4 个附件 | [remote-public](<evidence/baseline/remote-public.json>) |
| tracked | 4,035 个 Git tree 条目；起始 staged / unstaged diff 均为空 | [git-tree](<evidence/baseline/git-tree.json>)、[起始 diff](<evidence/baseline/starting-tracked.patch>) |
| untracked | 起始非本任务文件 30 个，逐项均为清单中 asset=true 的文件；全部原样保留 | [untracked-preserved](<evidence/baseline/untracked-preserved.json>) |
| 运行资产 | 122 个，122 个本地长度与 SHA-256 相符；无运行加载验证 | [assets](<evidence/baseline/assets.json>) |
| 源码清单 | 原发布 manifest 4,156 条，SHA-256 `b2b4b3bd35e35b53185d43b37676b57abd9ae328029dbd6de0b95d8c2a8a3590` | [files](<../../release_support/files.json>) |
| .brooks-lint.yaml | 本仓库不存在；默认 balanced、无忽略、全部 R/T 类、诊断/修复最多 3 轮 | [诊断账本](<DIAGNOSIS.md>) |

Git 的 `ls-remote` 使用既有本机代理时曾返回 128（127.0.0.1 代理拒连）。随后用普通 Python urllib 公共 API 完成身份核对，没有改全局 proxy/TLS 或访问凭证。API 元数据证明采样时的公开状态；未重新下载附件，附件内容的本轮独立哈希仍为 unknown。

本仓库没有根目录 AGENTS；继承工作区[AGENTS](<../../../../AGENTS.md>)，其其他 CP 树结论不充当本仓库修复证据。运行语义依据本 SHA 的[README](<../../README.md>)、[KNOWN_ISSUES](<../../KNOWN_ISSUES.md>)、[validation](<../../release_support/validation.json>)和实际源码。未读取或合入其他源码树的补丁。

## 2. 分发与磁盘身份

| 指标 | 字节 | 范围与限制 |
| --- | ---: | --- |
| Git tree 常规文件逻辑长度总和 | 146,600,153 | 不含 Git 存储、symlink 目标文本、未跟踪资产、venv、系统驱动 |
| 122 资产逻辑长度 | 599,228,061 | 含模型、native、测试固件、不同架构文件；保留全部功能范围，不能按目录名删 |
| 资产中 .pkl/.onnx 长度 | 333,265,287 | 按文件扩展名分类；没有执行 pickle 或推理；含全部已发布模型路线 |
| 源码＋全部资产逻辑长度 | 745,828,214 | 上面两项之和；只是固定清单 payload，非实际分配块数/装完 venv 的占用 |
| 运行资产 tar.gz | 325,586,159 | 清单及 API 一致，SHA-256 `0e8d253b936b66c86bfc722271d4086d5ba369232c36da9f2bfc121c8b1ec89b` |
| 完整发布 tar.gz | 385,703,083 | API metadata，SHA-256 `9be7258ea6527ee01eccde86ff1022ef73c2515b2eba27491fcf98096b930410`；本轮未下载 |
| Git 实际 object 存储 | 单独保留原始 count-objects 回执 | 不混入 runtime payload 的分母 |
| 实际 allocated disk / venv / OS、驱动、日志缓存 | unknown | 需隔离 Linux 同文件系统、同依赖及保留策略实测 |

完整的 122 个路径、期望/实测 SHA、长度和是否 tracked 都在[资产账本](<evidence/baseline/assets.json>)。30 个 untracked 并非多余垃圾；其余资产被原忽略规则覆盖。23 个 Git `120000` 项在 Windows 工作树中为目标文本占位；真正的 symlink 语义、执行位和 Linux 解压验证必须在 Linux 原生文件系统完成。

## 3. 源码结构量（本轮实际采集）

源输入指纹为 `a7334ec5783c0199a527688ff6d6ed37634fd5a243fee610729edfc9fb0fca38`，由按路径排序的源码路径与 SHA-256 组成。统计读取基线 Git blob，不读取链接展开副本、未跟踪资产或本任务文档。算法及文件分类固定于[采集器](<collect_baseline.py>)，逐文件结果见[source-metrics](<evidence/baseline/source-metrics.json>)。

| 固定视图 | Python 文件 | AST 语句（排除 docstring） | 函数 | CC 代理总和 / 最大 | 相同条件 AST 组 / 额外出现 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 全仓所有 tracked Python（含依赖/测试） | 1,525 | 336,287 | 19,364 | 51,956 / 203 | 2,673 / 6,762 |
| 第一方所有 Python（含测试/生成候选） | 570 | 54,042 | 3,510 | 16,410 / 148 | 1,011 / 2,199 |
| 第一方 authored business 候选 Python | 444 | 45,125 | 2,675 | 14,089 / 148 | 840 / 1,848 |
| 目标模块 Python | 13 | 6,879 | 271 | 2,455 / 148 | 135 / 230 |

以上四视图不能互相替代；特别是第一方业务候选数仍未经过完整作者/生成器归属审定。Python 解析失败为 0；第三方模板出现 invalid escape SyntaxWarning，未修改依赖。AST 语句是结构量，不等同业务有效逻辑行，不能通过把代码移入表/字符串/生成文件/第三方或换语言降低它后宣称 20 倍。

第一方候选规则固定为 common、cereal、selfdrive、system、tools、release_support、根目录源码，以及 NETA 两条 car 目录与匹配 NETA safety/test；其他内置依赖仍纳入全仓视图。测试/示例与 autogen/generated/c_generated_code/moc 候选单列。`TARGETS` 是[采集器](<collect_baseline.py>)中的 16 个精确路径（13 Python、2 Bash、1 C header），后续新增实现文件必须加入同一比较范围，基线旧文件被删除也不能丢出分母。

兼容面另由[freeze_surfaces](<freeze_surfaces.py>)静态提取，冻结[255个合并参数定义、9模型目录、15个amapNavi schema字段、86服务名](<evidence/baseline/compatibility-surfaces.json>)，不执行项目模块。

相同条件 AST 仅是候选检索，不是已认定的重复业务决策；重复决策语义总数为 **unknown**。已证实的路径选择知识分散等只在[诊断账本](<DIAGNOSIS.md>)按一个原因登记。非 Python 多语言有效逻辑量、复杂度及语义重复为 **unknown**，须用锁定解析器和归属清单补齐后，才允许全局达标判定。模型/依赖下界见[测量协议](<BENCHMARK.md>)。

## 4. 现有检查与历史失败

本轮[检查回执](<evidence/baseline/existing-checks.json>)记录实际 argv、主机、退出码及完整输出：

| 检查 | 实际结果 | 解释 |
| --- | --- | --- |
| CPython 3.12.14 `verify.py --source-only` | failed，exit 1，checked=4,034 | 23 项 expected Linux symlink；无内容哈希/长度错误 |
| 同解释器 `verify.py` | failed，exit 1，checked=4,156 | 同样 23 个 symlink 问题；122 资产匹配，不能叫全预检通过 |
| `bash -n setup_python.sh` | passed，exit 0 | 仅语法；未安装 |
| `bash -n run_q8b.sh` | passed，exit 0 | 仅语法；未启动 |
| [characterize_excerpts](<characterize_excerpts.py>) | passed，exit 0，13 traces | 合成 AST 摘录隔离见证；命令映射/保留缺陷及模型作用域机制；非整模块测试 |
| 全项目 pytest、NETA native harness、modeld 测试、CI | unknown / not run | 当前 Windows/占位链接/native ABI 不满足；现有 modeld 测试会写 Params、启动 modeld，不能直接运行 |

原发布[validation](<../../release_support/validation.json>)另记录：Linux 原 venv 的 schema/amapNavi、86 服务、100 DBC（NETA 26 消息/389 信号）、4 绑定导入、5 隐私 guard 通过；fresh venv 离线失败（llvmlite 0.44.0 缺缓存），联网 unknown；native safety 编译失败（putui 未声明），受限 safety 导入被 subprocess 禁令拦截。这些为历史局部记录，本轮没有重演，也没有取得 safety PASS。

## 5. 可回滚差异与后置保护

起始 tracked 差异为[空 patch](<evidence/baseline/starting-tracked.patch>)，所有基线文件 mode/Git oid/SHA-256 在[git-tree](<evidence/baseline/git-tree.json>)；起始非文档 untracked 另有[完整哈希](<evidence/baseline/untracked-preserved.json>)。本任务只新建本目录文件。后续提交/PR由集成阶段复核文件清单和完整 diff；本任务没有隐式 commit 或 push。

可在**新的空审查目录**用精确 SHA 导出原始源码进行比较；不要在用户当前工作树执行 reset、clean、stash、整文件 checkout 或删除 untracked。回滚本阶段只需撤销本阶段独立文档提交，或在逐项比对本目录新增文件清单后移走本阶段文件；不触碰任何原有文件。生产实现必须使用独立提交保留 diff，Git 二进制/模型不变作为门禁。原 tag/Release 只 GET，生产 Q8B、参数、固件、设备文件均没有写入。
