# Brooks-Lint Health Dashboard — final snapshot

**Mode:** Health Dashboard
**Scope:** 当前优化分支完整候选的证据归一；整仓健康维度保持未评估，已有有限review不扩大成全局保证。
**Composite unavailable:** required dimensions are unassessed.

| Dimension | Score | Deduction | Retained findings |
|-----------|-------|-----------|-------------------|
| Code Quality | Unassessed | — | — |
| Architecture | Unassessed | — | — |
| Tech Debt | Unassessed | — | — |
| Test Quality | Unassessed | — | — |

Preset: `balanced`.
Missing assessments: Code Quality, Architecture, Tech Debt, Test Quality. No weights were redistributed for these dimensions.

## Evidence map

| 维度 | 已检材料与义务 | 状态/剩余阻断 |
| --- | --- | --- |
| PR/review | t6/t8/t12独立报告、完整有限diff与消费者、t7退回及t11修复因果 | unassessed整仓；集成交付工具不由integration自批review |
| Architecture/audit | DIAGNOSIS局部manager→Carrot/Amap/modeld→消息/参数→Panda边界，独立隔离runner/原C/observer区别 | unassessed整仓；没有完整模块职责/循环/所有权inventory |
| Debt | D01-D05同原因去重，D02handoff关闭、V-T3-001关闭，其余稳定残余 | unassessed整仓；局部已证传播不因未知历史而抹去，也不编全局债务数字 |
| Test | 24 runtime/采样、8模型、19诊断入口隐私、5独立；13安全现状；负对照与原失败 | unassessed整仓；继承安全、native/GPU/fresh安装/W5未完成，不能用用例数或PASS代覆盖 |

## Module Dependency Graph

```mermaid
graph TD
  E[默认入口仅旧manifest预检] --> V[标准库静态verifier]
  M[显式start manager 未执行] --> C[CarrotMan 唯一网络属主]
  C --> A[Amap消息/参数边界]
  M --> D[modeld main四路径]
  D --> L[真实ModelState/loader fake叶测试]
  M --> P[pandad 未执行]
  P --> H[固件/CAN 未知]
  T[离线测试runner] --> N[新namespace/chroot]
  N --> S[原C新编libsafety]
  N --> O[独立observer]
  B[候选打包器] --> I[完整manifest/原122资产]
```

图仅归一已审局部边界，不能当整仓导入图或无循环证明；composition root正常fan-out不扣分。

## Findings used in scoring

无数值评分finding，因为四维整仓范围未完成评估。下列局部已证缺陷保持原稳定ID且不重复计扣。

## Additional observations

**D01 / R6 — 控制契约冲突 (Warning)**
Symptom: 原NETA初始授权、193允许、08E helper返回被丢弃，与原test_neta拒发断言不同。
Source: Domain-Driven Design — invariant ownership；Working Effectively with Legacy Code — Characterization Tests。
Consequence: 同版193 bus0/64的真实C返回true而原断言要求false；七显式方法6fail/1pass，无法以现测试认证等价安全；车辆reach未知。
Remedy: 独立获批固件/接线/物理授权合同后再改生产策略，本轮保留原字节及失败。

**D03 / R3 — 参数根决策分散 (Warning)**
Symptom: CFIF_PARAM_DIR、UnifiedParams未注册回退及雷达参数根不同。
Source: The Pragmatic Programmer — Orthogonality / DRY。
Consequence: 改实验参数目录不能隔离所有读者；本次必须私有adapter/chroot，不能由单环境变量宣称全服务隔离。
Remedy: 先冻结优先级和所有权，再做独立生产统一。

**D04 / R5 — 禁网络构造的边界泄漏 (Warning)**
Symptom: start_net=False仍初始化消息/参数及地址查询叶。
Source: Clean Architecture — policy/detail boundary。
Consequence: 直接构造不满足离线隔离，拆进程还会改变反向共享数据；本次避开构造/保持唯一属主。
Remedy: 单独设计和审查注入seam，不在优化后改架构。

**D05 / R1 — JSON顶层类型异常边界 (Warning)**
Symptom: 合法非对象JSON在decode后对.get抛AttributeError。
Source: Code Complete — error handling；The Art of Unit Testing — edge paths。
Consequence: fake transport真实循环收到[]后退出，后续有效包未处理；限本地接收路径，非实网事故结论。
Remedy: 单独授权reject-and-continue合同与回归，再改生产。

D02仅路径handoff关闭；实际模型质量unknown。V-T3-001由真实parser、后台线程失败非零与同隔离30对原CLI关闭，旧失败保留。生命周期、CFIF写入、安装/资源/目标和平台追溯见RESIDUAL_ITEMS.json。

Test Suite Map：单元/AST及fake依赖边界为24+8+19+5；native现状9加接收4；原七方法回放单列；真实系统E2E/车辆本轮无执行。用例数量不是覆盖率，也不相加成质量分。原完整test_neta导入失败不算成功运行一个安全断言。

轮次上限3，已用初轮及一次V-T3-001修复，共2轮；集成无业务修复，残余不无限重试。200路径上限、stale、缺原生artifact identity和t10旧合同快照exit1保留。评分helper只验证状态/算术/最终报告字节，不验证源码诊断或替代独立review。

## Recommendation

先绑定安全/协议与参数所有权契约，随后在独立aarch64和W5建立真实安装/进程树/冷下载数据，再选择热点优化；保持现有阈值及全模型下界，保留所有原始成功/失败证据。整仓四维缺口补齐之前不提供总健康分。
