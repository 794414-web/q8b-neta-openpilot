# 已知问题与验证范围

## 2026-12-12 候选状态补记

原发布的历史记录保留在下文；优化候选的当前结论见[交付说明](<docs/optimization/INTEGRATION.md>)及[稳定残余清单](<docs/optimization/RESIDUAL_ITEMS.json>)。
模型四路径handoff的D02已用真实AST消费者/基线负对照关闭，真实native/GPU推理与质量仍unknown。
原SCons调用/coverage入口问题已在离线隔离构建中修复，基线原C同flags与候选新库SHA一致；没有改`putui`、安全策略或原test_neta。
原完整测试的导入失败、七显式方法6fail/1pass、193/授权/限幅返回冲突均保留，13项现状测试通过不表示安全认证。
V-T3-001空Groups采集失败已由t11修复并经t12独立复审；t5原exit1与失败repair记录未重写。
全局20倍/10倍、W5、fresh aarch64安装、冷下载和车辆验收未完成；D01/D03/D04/D05、无界FIFO和非法首包生命周期等残余保持开放。
平台200路径审计上限、t5/t6/t8历史全局stale、t1/t10原生内容身份缺口和t10旧合同快照exit1独立保留，不声称平台Delivery gate全部通过。

适用版本：[`q8b-snapshot-20261211`](https://github.com/794414-web/q8b-neta-openpilot/releases/tag/q8b-snapshot-20261211)，2026-12-11（Asia/Shanghai）。本清单基于发布副本的实际源码、设备只读环境/库存清单及既有设备观测；不表示本次重新完成了运行或车辆测试。

**这次保留设备 `zuixin` 控车核心，未将工作区另一条本地修复线合入。** 问题披露不等于修复或可接受风险的证明。发布文件完整、进程存在、退出码 0 或发送 CAN 成功，都不能单独代表车辆可控、安全或获得正确执行。

## 1. Safety 仍是设备版 vendor-parity 行为

实际 [safety_neta.h](<opendbc_repo/opendbc/safety/safety/safety_neta.h>) 保留如下行为：

- `neta_init` 将 `controls_allowed` 设为 `true`，不能当作已有物理授权的证据。
- `rx_checks_len = 0`，没有通过 RX 检查表验证报文 checksum、counter、freshness/频率。
- `0x08E` 分支调用转角和纵向 helper，但丢弃其返回值；不能仅凭源码出现 helper 名称就宣称不合法请求会被拒发。
- TX 表包含 bus0 与 bus2 的 `0x08E` 以及 bus0 的 `0x193`；`0x193` 分支允许发送。FWD 规则还包含编译开关和特定方向屏蔽。

这些事实与更严格的本地安全修复版不同。本发布不承诺任何特定的安全模式、固件与 schema 可互换，也没有对该快照完成成功的原生重建、完整 safety 测试与目标 Panda 台架验证。其他目录、其他 SHA 下的 PASS 不能迁移到本 tag。

本次在独立临时副本尝试用 GCC 编译原版 `safety.c`，失败位置为 [safety_hyundai_canfd.h](<opendbc_repo/opendbc/safety/safety/safety_hyundai_canfd.h>) 第 404 行 `putui` 隐式声明，不能登记为已取得可用 libsafety。另一条受 audit hook 约束的离线检查在导入 safety 测试时触发 `subprocess.Popen`，被主动拦截，NETA safety 用例没有完成。没有为通过测试而改控车核心或绕过限制。

## 2. `0x08E` 在 bus0 / bus2 双发

主 [neta CarController](<opendbc_repo/opendbc/car/neta/carcontroller.py>) 初始化 `_yj_08e_bus2 = True`，在生成 ECAN 帧后，可把同一 `0x08E` 负载追加到 CAM 总线。当前源码还有参数/临时文件控制路径；实际行为取决于运行参数及对应 bus 映射。Safety TX 表也同时允许 bus0/2 的 `0x08E`。

这会影响原车发送源、counter、仲裁、转发与控制接收端之间的关系，不能仅凭“双发帧数正常”宣布两个接收端都按预期执行。[neta_l 下的另一份 controller](<opendbc_repo/opendbc/car/neta_l/carcontroller.py>) 存在仅 bus0 的实现/注释，不应把它当作主 [neta interface](<opendbc_repo/opendbc/car/neta/interface.py>) 导入的 controller 已消除双发的证据。须绑定实际车型注册、加载模块、固件和 bus 接线验证。

## 3. `0x193` 请求策略与测试期望冲突

设备版 [neta controller](<opendbc_repo/opendbc/car/neta/carcontroller.py>) 存在 `0x193` 请求/模板与开关路径，safety 也允许 `0x193`。同快照 [test_neta.py](<opendbc_repo/opendbc/safety/tests/test_neta.py>) 则写明“不得由 openpilot 发送”，`test_193_is_never_transmitted` 断言拒发，TX 期望仅列 bus0 `0x08E`。

因此源码策略与测试契约尚未一致。源码中的历史实车文字和逐字节对齐声明不代替本 tag 的测试结果；本轮未运行这些测试，也没有靠修改断言、切换发送开关或合入另一套策略来消除冲突。`0x193` 状态字段也不能脱离版本直接当作通用纵向使能或域控健康信号。

## 4. Panda 固件身份出现 `unknown`

既有设备观测包含 firmware=`unknown`。本次文件发布没有新增读取固件、签名对照、重刷或版本确认，不能证明发布的 safety 源码等于设备当时实际加载的固件。归档中存在固件文件或安全模式号也不能补齐这一身份缺口。

尤其是 [pandad](<selfdrive/pandad/pandad.py>) 在 bootstub/固件签名不匹配等条件下会调用 `flash()`，并有 recover 路径。`run_q8b.sh --start` 将运行该原 manager 链，**可能自动刷 Panda**。默认预检和资产下载器均不会触发此链。

## 5. Bus2 错误计数增长

既有设备观测存在 bus2 错误增长；本发布没有确认或消除其根因，也没有证明与 `0x08E` 双发、`0x193`、FWD 或特定硬件之间的因果关系。可能的协议、接线、终端、时序和固件因素必须在匹配版本的受控条件下区分，不能用“仍能收/发帧”排除问题。

本次未产生新的错误计数、台架或道路数据。不要把旧记录中的某段稳定时间、传输成功或发送计数外推为当前发布控制链稳定。

## 6. 部分进程退出/重启，尚无全链稳定性结论

既有设备观测有部分进程退出/重启。设备清单中 manager 的 systemd 服务为 active，只能证明采样时服务单元状态，不能证明 modeld、传感器、位置估计、控制、摄像头和其他子进程都持续正常。本发布没有重新启动副本、复现每个退出原因或给出持续运行时长的验收。

原 manager 的错误处理、清理或退出 0 也不是全体子进程成功的汇总。模型加载、GPU、native ABI、相机帧率与时间同步、CH347、雷达/车辆信号及权限仍需单独验证。

## 7. `modelid` 选择的作用域疑点

[modeld.py](<selfdrive/modeld/modeld.py>) 的 `get_model_paths()` 按参数选择模型，`main()` 对 `VISION_PKL_PATH`、`POLICY_PKL_PATH` 和 metadata 路径赋值；`ModelState` 的方法又按模块全局名称读取这些路径。`main()` 内没有相应 `global` 声明，这存在选择结果停留在函数局部、实际仍用模块默认路径的作用域疑点。

本轮只记录静态疑点，没有导入/运行 modeld，也未验证各 `modelid`、回退和模型输出。界面显示选择成功或全部资产下载齐全，不证明目标模型实际被加载。该控车/模型核心未在本发布中修复。

## 8. `cfif` 重复服务与端口竞争

设备清单包含独立 cfif 服务，且 [process_config.py](<system/manager/process_config.py>) 也由 manager 管理 `cfif`。两路可能争用 TCP 8889；多个 manager 或副本还可能竞争相机、USB、消息总线和共享参数/日志路径。

[手动启动器](<run_q8b.sh>) 对本目录加本地锁，并检查可见相关进程及 8889 可绑定性；发现冲突会退出，不停原有服务、不释放端口、不安装 systemd。这是有限的启动前检查，不能保证所有跨副本/启动时序冲突都被发现。默认预检不会启动或停止任何服务。

## 9. 环境、路径与分包限制

- native 资产来自 Linux aarch64、CPython 3.12 的设备快照。x86_64、Windows/macOS、其他 Python ABI、其他动态库或 OpenCL 驱动组合均未验证。完整包不是系统镜像。
- road=4、wide=2 是该设备配置；USB 重新枚举后编号可能变化。字符设备存在和权限可用不证明两路图像、视场、标定、帧率及同步正确。CH347 与 OpenCL 同样需要真实数据验证。
- 设备 [Python 库存](<release_support/python-packages.json>) 记录 142 个分发包；[安装清单](<release_support/requirements-device.txt>) 已排除项目自身，含 141 个外部 pins。空虚拟环境离线安装探测失败：缓存缺少 `llvmlite==0.44.0`；联网 wheel 安装补测未收到结果，状态为 **unknown**，不能标为依赖安装通过。安装需要可用网络/包源，部分包可能需要源码构建；完整 fresh OS/venv 尚未验收。新安装器本次仅做 Bash 语法检查，旧 [uv.lock](<uv.lock>) 不作为该设备环境的自动同步依据。
- [native 动态依赖清单](<release_support/native-dependencies.json>) 显示 `commonmodel_pyx`、pandad、camerad、ch347t 等依赖 Cap'n Proto / KJ 1.1；camerad 还需要 FFmpeg `libavcodec.so.62`、`libavformat.so.62`、`libavutil.so.60`、`libswscale.so.9` 等。旧 OS 只有其他 SONAME 时，Python 依赖装好也不能运行。
- 部分 native ELF 的 RUNPATH 写死来源设备路径。[run_q8b.sh](<run_q8b.sh>) 只在 `--start` 分支把当前发布副本的 `third_party/acados/aarch64/lib` 加入 `LD_LIBRARY_PATH`；未重写原二进制，也未证明其他全部外部库可迁移。快照缺少 UI 可执行文件，默认 headless 设置不意味着 Qt UI 已验证。
- [apt 版本清单](<release_support/apt-package-versions.txt>) 是实机库存，含内核/固件/桌面等包，不能全量批装。
- 普通 Code ZIP/Source code 归档缺模型/native，链接与执行权限还可能在解压中丢失。优先选完整 Release tar 包或 Linux clone + 资产下载器。
- 设备源码没有已确认 Git HEAD；旧 build metadata 是来源线索，不能代表全部本地改动。以本 tag 和 [发布清单](<release_support/files.json>) 绑定文件身份。
- 原运行代码仍包含 `/data`、`/tmp`、用户目录等共享路径与参数/标定依赖；新目录和新 `.venv` 不等于运行时完全隔离。发布不包含设备私有参数、凭证、定位、视频或原始行车日志，后续不应为图省事复制原设备全部用户数据。

## 10. 隐私清理范围与保留的网络能力

发布副本禁用旧远程 shell、FTP 自动上传和特定设备/IP 自动心跳等已识别路径，清理设备专属隐私配置。控车核心按设备版保留。此范围不是“全项目没有网络行为”或“所有接口均可暴露公网”的证明；原有配置页、导航、视频流、注册、日志及其他网络功能须按其实际配置理解。

本次没有做新的全面渗透/运行安全测试。不要把 cfif 等开发接口直接暴露给不可信网络；反馈问题或再分发前保留必要许可证，并移除新增日志中的个人信息。

## 本次可公布的结论

只读库存/环境采样、必要源码阅读、发布文件哈希/长度/链接/语法检查各有明确作用域。安装脚本的 `bash -n` 仅检查 Bash 语法；标准库 verifier 不执行 native 或完整项目。

本次独立临时发布副本的有限离线检查使用原设备已有 CPython 3.12.16 venv，通过的项目为：schema/amapNavi 往返（NETA safety enum 35）、86 项服务注册、100 个 DBC 解析（NETA 26 条消息、389 个信号）、4 个 native 绑定导入、5 个隐私禁用 guard。audit hook 禁止硬件、socket 与子进程，尝试导入 safety 测试时的 `subprocess.Popen` 被拦截。原版 safety harness 的独立 GCC 编译失败；fresh venv 离线安装失败，联网补测结果 unknown。详见[验证记录](<release_support/validation.json>)。

**新 Bash 入口本次没有执行安装或 `--start`，未启动发布副本 manager；没有新增模型推理、相机/CH347 数据链、Panda 刷写、safety 台架、停车或道路动态测试。** 原设备 venv 下的局部导入通过不等于 fresh OS/venv 可复现。尚待验证的运行步骤见[安装说明](<INSTALL.md>)。后续结果须说明准确文件、环境、固件、车辆与工况，并分别标注静态、离线、台架、停车或动态范围；不以退出码、PASS 标签、上传成功或传输帧数宣称可控车。
