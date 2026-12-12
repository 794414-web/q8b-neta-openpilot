# Q8B 有限优化候选交付

本候选基于`339dc5db481594ba7e08dede8b62255c0f727ffc`，位于独立分支`optimization/339dc5d-contract-baseline`。
**用户要求的全局20倍简化与内存、CPU、存储/下载各10倍目标没有全部实现；不可测的维度仍为unknown。**
交付内容是有限源码改进、保持原行为的离线诊断和可审阅证据，不是新Release或车辆验收。

## 身份与审查链

需求冻结t1→实施t2/t3/t4→独立取证t5→安全t6/功能t8审查→性能t7退回→t11修复→t12独立复审pass。
V-T3-001的历史exit1未重写，t5补充采样、旧t3样本与修后原工具结果分期保留；本候选采用t12审过的最新工具字节。
不使用旧t7 needs_revision或旧t5/t6/t8全局内容绑定作为当前通过凭据。

- [冻结需求身份](<requirements-identity.json>)：25文件7,052,681B，集合SHA`6be713c8339fc3e69a70c09d0964773dcd347d1dbe833800a0b792ba8d226bdd`。
- [t12复审](<runtime-review-round-2.md>)：4568项1,016,684,679B，集合SHA`c39248553d0e3d372d54a0fe375453e5a66371d47cd744d38dfb18d49cc208f6`；报告另为SHA`18e62285a950ba094406deb49cb87c11bd7263969a4ed5ad40855e96400ba64e`。
- [输入保全清单](<candidate-inputs.json>)保存t12全量逐项身份；五份获授权README/安装/问题/CI更新另保存原始完整base64字节、基线Git依据和完整diff，其余旧项要求原SHA不变。
- [候选清单](<candidate-manifest.json>)涵盖全部源码、依赖、工具、测试、历史成功/失败证据及122资产；只排除`.git`、`__pycache__`和`.pyc`。清单不包含自身哈希，由外部`build.json`与稳定Git提交绑定，避免自引用。
- t1冻结的30个起始未跟踪用户资产是原122个发布资产的子集；保持Git未跟踪、不`git add`，但full包按原哈希纳入全部122个资产。候选source包不带这122项；输入/候选清单与保全回执逐项记录它们，不移动或重写原文件。
- [候选验收入口](<run_integration.py>)、[独立文件验证器](<verify_candidate.py>)与[确定性打包器](<../../release_support/build_optimization_release.py>)不导入manager/模型，不读生产参数或调用设备链。

清单不是“全部平台门通过”的替代品：200路径审计截断、历史stale、t1/t10原生artifact identity缺口及t10旧合同快照exit1仍独立披露。完整逐文件SHA可核对实际字节，系统Delivery gate尚未全部通过。

## 功能、注释与测试矩阵

| 功能域 | 本候选实际改变/保持 | 执行证据与边界 |
| --- | --- | --- |
| 模型选择MODEL-1 | 四路径从resolver经main显式传给真实ModelState；缺任一所选文件整组默认；旧一参调用兼容；异常加路径note后原样抛出 | [功能审查](<feature-review.md>)8测试及基线负对照：modelid1旧打开默认、候选打开1-dtr四文件。pickle/数组/GPU为叶替身；真实推理与质量unknown |
| 盲区BSD-3 | 仅`RadarBlindspot._is_row`参数局部化和连续箱整数比较；其余阈值/输出/顺序/异常保持 | [性能复审](<runtime-review-round-2.md>)、24 runtime/采样测试。固定输入seed339，合法/异常/边界、单侧检测、原生资源采样均有见证 |
| 导航、App、灯态、BSD-1/2 | 协议、频率、队列、客户端、位图和消费者不改 | [独立取证](<verification.md>)8192位图、72000fake-clock调度点、1/8/64客户端输出全等；1200秒为虚拟时间，非W5 |
| 环境诊断DIST-1 | 标准库静态读ELF20字节/SONAME文件/ICD文本，缺项可见warning/unknown | 19入口/诊断/隐私测试；不执行ldd/native/GPU，静态前提不是运行可用 |
| 安装DIST-2 | 精确141外部pins、no-deps、pip check调用序列与默认入口逻辑保持；脚本只加说明 | 无独立aarch64 fresh安装；pip install/check/实收下载量均unknown。默认入口仍读旧manifest并返回不匹配，不偷偷切验证器 |
| Safety构建SAFETY-1 | 仅SCons小写适配器、强制重编和coverage默认选项；所有生产策略、控制器、注册、固件及原test_neta字节不变 | [安全审查](<safety-review.md>)新双侧库149576B/SHA`a90295777f14611dd6572f8d20309e3cc6f92cd39dc9d0d42173ce82dec36b41`；13现状测试通过只证明可重演 |
| 原NETA契约 | mode35初始true、RX检查表空、193允许、helper返回被丢弃等原事实保持 | t2/t5完整原测试exit1（导入openpilot缺失）；原七显式方法6fail/1pass、exit1；完整继承测试与车辆策略未认证 |
| 测量V-T3-001 | 仅解析必要VmRSS/VmHWM/Threads；合法空Groups无关；必要字段坏值/后台线程失败使真实worker非零 | [修复证据](<runtime-repair-results.md>)及t12：相同namespace/chroot/uid65534/groups=[]下修后原CLI30对、60worker exit0，695周期资源样本 |
| 隐私/默认预检 | 既有禁用7710、FTP、第三方心跳哨兵及manager入口不改 | 19测试与保护域SHA；未新启服务、网络监听、manager、Panda、相机、CAN或模型 |

源码注释说明物理单位与raw count、bus为harness本地索引、四路径整组回退、静态ABI局限、PSS unknown和线程异常传播。测试成功、完整性、安装、台架和车辆验收分别记录。

## 目标、倍率与成本

阈值固定为B/A≤0.05（20倍）或≤0.1（10倍），不降低；CPU列使用配对B/A中位数，不能拿两个中位数相除冒充配对统计。

| 指标 | 基线 | 候选 | 比例/达标判断 |
| --- | ---: | ---: | --- |
| 全语言业务有效逻辑 | unknown | unknown | 不可测；尚无全语言语义归属，不能用压行/生成文件替代 |
| 业务Python AST代理 | 45125 | 45209 | B/A=1.0018615；目标2256.25，未达。单雷达模块447→449 |
| 局部row16 CPU s/10080事件 | 0.04689675 | 0.03308520 | 配对B/A0.7041，95%CI[0.6976,0.7076]，约1.42倍，未达10倍 |
| 局部row256 CPU s/10080事件 | 0.34635735 | 0.28123615 | B/A0.8084，[0.8012,0.8182]，约1.24倍，未达 |
| 局部完整单侧256 CPU s | 0.64713680 | 0.61139030 | B/A0.9543，[0.9391,0.9748]，约1.05倍，未达 |
| 局部worker RSS B | 42217472 | 42229760 | 配对B/A1.00078，未达；含解释器/fixture/harness/时延数组 |
| 局部worker PSS B | 33287680 | 33350656 | B/A1.00049，未达；最大线程2→2，结束1→1 |
| 全局CPU/内存W5 | unknown | unknown | 不可测；没有整树/cgroup、设备负载或7×1200秒paced数据 |
| 冻结payload常规逻辑字节 | 745828214 | 原路径候选745836162 | B/A1.0000107，未达10倍；未含新增工具/证据 |
| 保留全部模型下界B | 333265287 | 333265287 | 已占固定payload44.684%；>目标74582821.4B，最大缩减倍率≤2.2379，固定口径10倍不可达 |
| 含全部新增证据/工具的完整候选 | t5采样1005812124B；t12采样1016684679B（排其报告） | 当前值由最终清单/外部build重新求和 | 必须计成本，未计为节省；不冒充安装树分配块 |
| 实际安装盘/venv/驱动/allocated | unknown | unknown | 不可测，没有同环境fresh完整安装 |
| 全功能端到端冷下载 | unknown | unknown | 不可测；旧包385703083B/325586159B只为历史声明，非候选fresh下载 |

局部环境为WSL Ubuntu24.04、Linux6.18.58.1、x86_64、CPython3.12.3、GCC13.3；30对A-B/B-A交替，每指标每侧302400原时延，1000调用预热，seed339 bootstrap10000次。RSS每100ms/PSS约每1s；频率、温度、governor、背景负载未知。row0区间跨1、未改函数波动也完整保留，不认领收益。更多P95/P99与全部样本见原报告。

## 候选获取、预检与回滚

先克隆独立优化分支到Linux本地新目录，记录准确HEAD；源码包包含本候选的全部源码/证据，full包另包含原122资产。原tag的资产下载器仍按未改的旧files/assets核对122资产，可在新候选目录补资产；没有运行安装器或读取生产挂载。

```bash
git clone --branch optimization/339dc5d-contract-baseline --single-branch https://github.com/794414-web/q8b-neta-openpilot.git q8b-candidate-review
cd q8b-candidate-review
git rev-parse HEAD
python3.12 -B docs/optimization/verify_candidate.py --source-only
# 如需完整静态清单：人工补齐相同122资产后，再执行不带source-only的候选验证器。
python3.12 -B docs/optimization/verify_candidate.py
```

上述第二条完整检查在未补资产时应失败。`bash run_q8b.sh`仍校验旧发布清单，候选树预期exit1；不应修改旧manifest让它变绿。不得由候选文件通过推断`--start`获授权。真实安装需要独立无生产挂载aarch64、全新3.12 venv、原141pins/pip check、实收字节与native/GPU结果，当前未完成。

回滚是保留候选目录及全部证据，另克隆精确原tag并用原资产/清单复核；不在用户工作树reset/clean/stash，不删除本地运行资产，不移动tag。候选提交的parent仍可用Git查看原baseline，生产设备从未更新，无设备回滚命令要执行。

## 可重复打包与外部回执

稳定source commit提交后，两个全新round4-build-a/round4-build-b目录分别运行[打包器](<../../release_support/build_optimization_release.py>)。源码成员必须与HEAD全Git blobs/modes匹配；普通源码权限由Git强制规范为0644/0755，历史设备mode差异保存在候选清单的`observed_original_mode`，原资产逐文件SHA和mode不变；仅当所有未跟踪路径都是122个发布资产之一时允许保留在Git外，其余未跟踪路径都会阻止打包。PAX路径排序、uid/gid/mtime为0，gzip时间0/空文件名/level6。同类两包必须字节SHA一致。
外部`optimization_output/round4-build-a/build.json`绑定准确source_commit、tree、manifest SHA、最新包长与SHA；这些本地新包字节不是网络实收下载。包不包含`.git`/OS/venv。首试isolated-tests.json的runner路径越界exit1、build-a缺import gzip的NameError及零字节半成品保留，first-attempt-checks.json记录首试身份；第二轮独立5测试缺输出目录和两包写回执时Git tree参数失败exit1保留于isolated-tests-final.json、final-build-a/b及second-attempt-checks.json，不复用为成功证据。第三轮native/回归通过但archive权限核验发现164项0664历史mode与Git644不符，原双包/临时树及错误回执冻结；第四轮先准备私有输出目录、source布局verify和5项原始observations，native隔离完整通过后才运行新打包。
独立Linux临时目录安全解包，全清单、链接文本（含尾斜杠）与权限、Git blob/mode和适用回归记录于外部archive-check.json；`--verify-only`对回执中仍存在的临时树重新执行真实候选验证，不回放旧成功。
外部回执避免在源码内写自己的commit/hash；打包后若源码文档变化，必须新提交、新输出目录重包和重验，不能复用旧build-a/b成功。

## 后续路线与授权边界

完整[残余账本](<RESIDUAL_ITEMS.json>)与[最终健康快照](<health-final.md>)保留D01/D03/D04/D05、生命周期/参数写入、aarch64/W5和平台追溯缺口。Brooks最多3轮，本次用了初轮及一次性能采集修复，集成未再改业务。
下一步先补协议/授权与参数所有权契约，建立独立aarch64 fresh与W5环境，再根据真实热点提优化；保全模型造成的逻辑磁盘下界须保持可见。主分支合并、新Release、部署、固件刷写和车辆试验仍需另行明确授权。
