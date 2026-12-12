本候选修复非默认modelid四路径未到达真实加载器的问题，优化盲区行检测的局部连续箱比较，并补齐静态环境诊断、离线原生构建和测量失败传播。默认模型、回退、异常、协议、控制/安全策略、参数/固件与122运行资产保持对应基线契约。

这是供审阅的有限优化分支。全局20倍代码简化与CPU/内存/存储/下载各10倍目标没有达成证明：业务Python AST45125→45209；新原CLI同机30对局部CPU B/A为0.7041/0.8084/0.9543，RSS/PSS约1；W5、fresh aarch64安装和冷下载仍unknown。保留模型333265287B已超过固定payload745828214B的10%阈值，逻辑磁盘10倍在此约束下不可达。

验证包括模型8、诊断入口隐私19、runtime/采样24测试，安全13项现状与原失败分列，完整逐文件manifest/保全和同一稳定commit两次确定性打包。安全组只修构建与记录现状；原test_neta字节不变，历史完整套件exit1、七显式方法6fail/1pass不被新测试抵销。t5原采集器exit1及repair失败样本保留，V-T3-001由t11修复/t12独立复审关闭。

候选说明见[INTEGRATION.md](docs/optimization/INTEGRATION.md)、[INTEGRATION_TESTS.md](docs/optimization/INTEGRATION_TESTS.md)、[candidate-manifest.json](docs/optimization/candidate-manifest.json)和[残余账本](docs/optimization/RESIDUAL_ITEMS.json)。原q8b-snapshot-20261211 tag、Release及附件不变，不合并main、不发布新Release、不部署或刷写。

平台200路径审计上限、历史stale、t1/t10原生身份缺口和t10旧合同快照exit1仍开放；全量外部SHA与实际回归不代表系统Delivery gate全部通过。此PR保持draft供人工审阅。
