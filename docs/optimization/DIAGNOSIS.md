# Brooks-Lint — Full Sweep 基线账本

**Mode:** Full Sweep  
**Scope:** 已发布 SHA `339dc5db481594ba7e08dede8b62255c0f727ffc` 的导航/App、盲区、灯态、模型选择、发布/安装/启动入口及其安全边界；生产源码只读，写入仅本优化目录。此次是 requirements 基线诊断，未授权生产修复。全仓静态 census 不等于逐文件行为审计。

本仓库无 .brooks-lint.yaml，采用默认有限3轮上限。已读取 common、source-coverage、R/T risks、sweep-guide，并按 review→test→debt→audit 读取对应 guide；health-guide用于如实标注覆盖限制。一个原因只用一个稳定ID，测试/债务/架构关联不重复计缺陷。所有严重性限定在本地源码可证影响；没有固件/车辆暴露证据，不作生产安全评分。

## 1. 四维顺序与诊断范围

| pass | 已检查的证据 | 产出与限制 |
| --- | --- | --- |
| review (R1–R6) | 本版README/KNOWN_ISSUES/validation；安装/启动/verify/fetch/CI脚本；amap命令/发现/超时/位图；Carrot桥/灯态；model resolver/main/loader；NETA safety与对应测试 | 保留D01–D05；R1/R2/R3/R5/R6有局部见证；R4候选保留为问题。未全仓逐函数审计，不因函数长度/导入数判缺陷 |
| test (T1–T6) | [既有检查回执](<evidence/baseline/existing-checks.json>)、NETA safety全部7个显式test方法及继承harness边界、modeld两个集成test、发布CI | 已有Windows链接失败与历史native/fresh-venv失败原样记账；D01/D02的测试盲点并入原原因；未运行完整pytest，不能宣称全局零覆盖或绿色 |
| debt | 将上述原因按策略所有者和具体修改传播复核；对照参数、模型路径、命令索引、端口唯一属主 | D02/D03/D04有可见维护义务；未知历史意图/实际开发耗时不编Pain分数；不按重复语法数推断业务冗余 |
| audit | manager process_config→Carrot/Amap/盲区/modeld→消息/参数→controller/safety；构造器、硬编码路径、原pandad/launch副作用 | D04隔离seam被构造副作用穿透；保留端口/回向共享数据边界。没有证明import闭环，不把运行双向共享称作循环导入 |

## 2. Findings（均为未实施的基线原因）

### D01 — R6 安全源码与测试表达不同的控制契约 (Warning)

Symptom: [safety_neta](<../../opendbc_repo/opendbc/safety/safety/safety_neta.h#L43>)丢弃0x08E helper返回值，允许0x193；[初始化](<../../opendbc_repo/opendbc/safety/safety/safety_neta.h#L178>)直接controls_allowed=true、RX检查数0且TX允许0x08E bus0/2。[test_neta](<../../opendbc_repo/opendbc/safety/tests/test_neta.py#L20>)只列0x08E bus0，并在test_193_is_never_transmitted断言拒发，其他用例期望初始未授权及超限拒发。

Source: *Domain-Driven Design* — Ubiquitous Language / invariant ownership；*Software Engineering at Google* — compatibility；*Working Effectively with Legacy Code* — Characterization Tests。

Consequence: 输入0x193 bus0 64字节时，源码允许而测试第60行要求False；极端0x08E请求也不能仅凭helper出现而认定拒发。这是已发布局部策略不一致，会使安全修复/性能重构无法用现有测试定义等价性。具体车辆可控性、实际固件和生产reach unknown，故不凭“安全”标签升为已证实事故风险。历史harness编译失败也不能当测试通过。

Remedy: 安全组固定本版原始行为/测试矛盾和精确失败，不修改断言使绿、不引入其他CP策略。另立获批车辆安全合同，绑定固件/接线/物理授权后才改TX/RX/FWD。本轮只允许离线编译/测试诊断入口和证据完善。

见证状态：静态预测，原发布native compile failed；本轮未执行C hook。Fix-Class=Residual（未知车辆语义/本轮禁改核心）。owner=review；related=test/audit；status=open。

### D02 — R2 模型路径选择未到达加载器 (Warning)

Symptom: [main第293行](<../../selfdrive/modeld/modeld.py#L289>)把get_model_paths返回值赋给函数局部四变量；[ModelState](<../../selfdrive/modeld/modeld.py#L208>)按模块全局四名称open/pickle.load。函数没有global声明。

Source: *Code Complete* — variable scope；*Software Engineering at Google* — observable compatibility；*Working Effectively with Legacy Code* — sensing seam。

Consequence: 在选中非默认四文件的允许输入下，选择局部路径变化而loader仍看到默认全局路径；用户看到modelid设置不代表实际加载变化。[精确赋值摘录](<evidence/baseline/contract-witnesses.json>)已用selected/default sentinel证明绑定机制，尚未执行GPU/native/pickle。modeld现有[两项集成测试](<../../selfdrive/modeld/tests/test_modeld.py#L61>)断言frameId/timestamp/drop，不检查modelid或loader路径；把resolver结果忽略的变化仍可通过这些断言（静态预测），该保护问题并入D02，未另记T5扣分。

Remedy: 功能组用显式四路径记录传入ModelState，或有同等可测作用域修复；先建立fake Params/exists/loader测试，覆盖默认、0..8、表示类型、缺任一文件、回退，确保默认无行为改变。无需真实模型运行即可证明路径handoff；推理质量保留unknown。

见证状态：绑定摘录已执行；整模型加载unknown。Fix-Class=Residual到功能组建立合适测试后再实施；owner=review；related=test/debt；status=open。

### D03 — R3 参数目录决策分散造成离线/自定义目录不一致 (Warning)

Symptom: [cfif](<../../selfdrive/carrot/cfif.py#L40>)支持CFIF_PARAM_DIR；[UnifiedParams未注册读取](<../../selfdrive/carrot/config.py#L185>)固定/data/params/d然后home；[雷达参数](<../../selfdrive/carrot/blindspot_radar_lib.py#L107>)固定home；native Params又支持PARAMS_ROOT/prefix。

Source: *The Pragmatic Programmer* — DRY / Orthogonality；*A Philosophy of Software Design* — Information Leakage。

Consequence: 具体修改“把独立实验参数根切到临时A”只改变cfif时，未注册键消费者仍可从/data或home读取旧值。离线基准会既测错参数又有读生产路径的机会，无法满足本任务独立参数目录义务。已知职责覆盖配置服务、导航、盲区三处；实际历史变更频率/耗时unknown，不虚构债务优先级。

Remedy: 先给隔离harness注入明确文件/Params adapter并禁止默认路径；任何生产目录统一先冻结优先级、已注册/未注册键回退与默认语义，不能以DRY为由偷偷调整优先级。该原因不重复登记成多个目录漏洞。

见证状态：静态路径追踪，未实际读生产目录；Fix-Class=Residual（多消费者行为契约），owner=debt；related=review/audit；status=open。

### D04 — R5 “禁网络构造”边界没有隔离消息/网络初始化 (Warning)

Symptom: [AmapNaviServ](<../../selfdrive/carrot/amap_navi.py#L196>)说明start_net=False是纯容器且不建socket/不发布，但在判断net_enabled前无条件构造UnifiedParams、SubMaster/PubMaster和navi_get_broadcast_address；该地址函数走socket/ioctl。现[CarrotMan](<../../selfdrive/carrot/carrot_man.py#L199>)实际唯一端口属主用默认True，process_config停用独立amap进程；两处注释的False/True说明也冲突。

Source: *Clean Architecture* — policy/detail boundary；*Working Effectively with Legacy Code* — Seam Model；*A Philosophy of Software Design* — interface complexity。

Consequence: 要测试命令纯映射时，直接构造AmapNaviServ(False)仍可能碰参数/消息和socket，不能满足任务无共享消息目录/无网络的隔离假设。把它拆成独立进程还会断开lat_a/max_curve/roadcate反向共享字段（schema未携带），所以简单切False/启两个进程会改变功能。这是可追踪的测试替换障碍，不是因import数量多而指责composition root。

Remedy: 提取少量无副作用的纯解析/路径函数或注入依赖，保留CarrotMan唯一端口属主及反向共享。新测试不调用现构造器；若要改变构造器边界，逐项characterization后独立审查。先修清晰注释，不做进程/架构大迁移。

见证状态：静态调用链；本轮AST摘录刻意避开构造器。Fix-Class=Residual，owner=audit；related=review/test/debt；status=open。

### D05 — R1 接收循环遗漏 JSON 顶层类型的异常边界 (Warning)

Symptom: [7705命令接收](<../../selfdrive/carrot/amap_navi.py#L643>)和[4210发现](<../../selfdrive/carrot/amap_navi.py#L677>)的try只覆盖decode/json.loads；后续`.get`在该异常处理外。`[]`、null、数字都是可解码的JSON却不是支持的协议对象。

Source: *Code Complete* — Defensive Programming / error-handling discipline；*The Art of Unit Testing* — completeness of edge paths。

Consequence: 对不符合协议域的UDP输入，应拒绝并继续下一条；当前向上述处理逻辑交付`[]`将走AttributeError退出对应daemon接收线程（静态预测）。影响限该接收路径持久失去功能，不声称已发生实网攻击或车辆事故。端口未授权身份来源也需单独保留，不用此局部修复宣称网络认证完成。

Remedy: 后续获分配的边界修复在解析处显式拒绝非dict并用fake receive循环验证“非法输入→有效输入仍处理”，保持所有合法dict/getinfo/命令映射不变。captain已将当前t2限定为构建工具及现状characterization，amap生产修复尚未分配；本轮只建立可复测摘录。字段收紧、index重放和sender授权需单独协议合同，本修复不包办。

见证状态：静态预测；无真实socket包。Fix-Class=Residual到安全组建立边界测试后实施；owner=review；related=test；status=open。

## 3. 未评分问题与支持的权衡

- `index`仅比较不等；old index可覆盖、缺index合成last+1，[合成见证](<evidence/baseline/contract-witnesses.json>)已执行。多源/重启epoch/乱序允许域unknown，不能把新设严格递增当安全cleanup；先补App协议。
- `arg=BOGUS`被保留，下游非LEFT可能当RIGHT；有效App枚举的拒绝/兼容域应由安全/功能组先冻结。普通TURN的KEEP不更新，但OVERTAKE先改LEFT；不能写一条泛化断言掩盖差异。
- amap输出bit4/bit5，desire只掩码0x07/0x08。前/后障碍是否另由radar/SideState覆盖、该扩展位预期unknown；暂不扩大掩码或声称已漏防护。
- lane超时是socket超时，持续无效帧会保持旧lane_online；blinker控制超时靠后续包驱动；wall-clock回拨也可能改变age。更换时钟/失效策略是行为变化，必须先补测试/契约，不能靠“优化定时器”引入。
- 每个IP无界queue和daemon worker、raw packet日志、频繁参数/地址查询是候选热点；当前正常/压力输入域、backpressure/drop语义、全局CPU/内存都unknown。不得凭阅读承诺10倍或直接加cap/drop。
- cfif保留旧GET写参数和电源操作，POST比较Cookie/Header token；这不是全接口鉴权。兼容义务已知，收紧默认行为需正式需求修订。参数写入使用O_TRUNC/单次write，原子性、短写/故障回滚保护是待测事项，不能假称现有原子保障。
- 安装锁/端口探测为有限防冲突，TOCTOU仍在；不是并发完全保证。Windows链接文本是平台边界，不能认定为源码功能缺陷。
- NETA/neta_l不同控制器不是可随意合并的重复业务；源码大小、全仓重复AST条件、CC最大值只是信号，尚无必然同所有者/同策略结论。
- 电源操作、非PC Carrot更新的时区/时间写入和pandad flash/recover均使直接导入/服务启动不适合本阶段；现有兼容功能要保留，测试只fake/spy。

## 4. Test Suite Map 与执行基线

| 范围 | 已读到的保护 | 实际执行 | 缺口 |
| --- | --- | --- | --- |
| 发布文件/入口 | verify、source integrity CI、手动bundle check（包括坏archive拒绝） | Windows source/full各失败1；bash -n两项通过 | Linux链接/模式、fresh安装、bundle本轮unknown |
| NETA safety | 7个显式unittest方法+PandaSafetyTest继承约束 | 本轮未跑；历史编译/导入失败 | 与当前策略不一致，不能变更断言获取PASS；D01 |
| modeld | 2个native/GPU/消息集成用例 | 未跑（构造消息、写Params、启动modeld） | modelid handoff不在其断言域；D02 |
| 导航/App/BSD/灯态 | 本次路径发现未见carrot内test文件；并非全仓无测试证明 | [AST摘录13项](<evidence/baseline/contract-witnesses.json>)通过 | 端到端、超时、sender/index策略、并发性能全部待测；不计伪覆盖率 |

T1/T2/T3/T4没有足够独立见证宣称全局问题；T5局部疑点并入相关原因；T6仅记录隔离入口义务。没有运行mutation runner，任何“现有测试会通过”均标为静态预测而非回执。

## 5. Debt Summary

| 原因 | Pain | Spread | priority | intent | 下一步 |
| --- | --- | --- | --- | --- | --- |
| D01 | unknown | safety/测试/controller三个边界已知 | unknown | vendor-parity是明确保留选择，后续修复意图unknown | 固件/车辆合同先决，不在本轮改控制 |
| D02 | unknown | resolver/main/loader同模块，UI跨边界调用 | unknown | unknown | 功能组fake loader见证+显式handoff |
| D03 | unknown | 配置/导航/盲区至少三消费者 | unknown | unknown | 临时目录adapter与越界拦截 |
| D04 | unknown | CarrotMan/Amap/消息/参数 | unknown | 当前单属主为显式选择 | 保留单属主，开纯函数测试seam |
| D05 | unknown | 两接收循环 | unknown | unknown | 先边界测试，再局部类型拒绝 |

缺少历史开发耗时与变更频率，Pain×Spread不强制填数，不能由文件数生成优先级。实现顺序由明确依赖决定：隔离测试基座→D05/D02局部修复→同负载测量→有证据的性能候选；D01车辆契约阻塞核心修复。

## 6. Module Dependency Graph

```mermaid
graph TD
    Entry[run_q8b 显式start] -->|exec| Manager[manager / process_config]
    Manager -->|配置启动| CM[CarrotMan 唯一Amap端口属主]
    Manager -->|配置启动| BS[blindspot_radar]
    Manager -->|配置启动| MD[modeld]
    Manager -->|配置启动| CF[cfif]
    Manager -->|配置启动| PD[pandad 未执行]
    CM -->|构造/调用| AN[AmapNaviServ]
    CM -->|构造/调用| CS[CarrotServ]
    AN -->|消息/参数/地址查询| Infra[Params / cereal / UDP]
    BS -->|UDP4211| AN
    MD -->|调用| DH[DesireHelper]
    DH -->|读取amapNavi/Carrot消息| Infra
    CF -->|文件写入| FS[参数目录]
    AN -->|UnifiedParams/未注册回退| FS
    BS -->|独立回退| FS
    PD -->|可能flash/recover| HW[Panda固件与CAN 未知/禁触碰]
```

图为已读调用/消息边，非全仓导入图；CM↔AN的运行共享反向数据不等于import cycle。缺口是注入边界和协议所有者，不对composition root的正常fan-out扣分。Conway/team历史归属unknown，不造组织诊断。

## 7. 轮次、修复与健康限制

Round 1：需求诊断完成，5个去重原因；生产修复0；新增需求/证据文件。当前停止为 **no progress（本阶段无生产修改授权；下一阶段依有限清单实施）**，不是“零缺陷收敛”。最多3轮包括初轮；每个相同因果问题跨移动行号累计3次验证失败即retire并记录，不无限重试。只有修改的文件及直接消费者进入下一轮，不重复跑全仓来稀释失败。

Final Health Dashboard：PR代码维度skipped（本轮无生产diff）；Architecture/Debt/Test全仓维度unassessed（只有上述边界抽样，车辆协议及测试执行缺失），**Composite unavailable**。未执行评分finalizer，未给任何数字健康分。本报告满足的是需求基线门，不是整仓安全/质量评级。

Residual Items：D01–D05全部保留；本阶段未应用、未回滚任何生产修复；退役问题0。诊断新增文档不改变上述源快照；后续每个实现必须独立测试、verification、review后方可integration，不能自审自己的实现。
