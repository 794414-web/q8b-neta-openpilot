# Q8B / NETA openpilot 设备快照

公开仓库：[794414-web/q8b-neta-openpilot](https://github.com/794414-web/q8b-neta-openpilot)  
本次发布：[`q8b-snapshot-20261211`](https://github.com/794414-web/q8b-neta-openpilot/releases/tag/q8b-snapshot-20261211)  
范围日期：2026-12-11（Asia/Shanghai）。

## 2026-12-12 优化候选（独立分支，尚非 Release）

`optimization/339dc5d-contract-baseline` 基于 `339dc5db481594ba7e08dede8b62255c0f727ffc`。
候选修复模型四路径到真实加载器的传递，优化盲区行检测的局部算法，并补齐离线构建、静态环境诊断和测量失败传播。
完整功能矩阵、30对局部测量、安装/回滚和剩余项见[候选交付说明](<docs/optimization/INTEGRATION.md>)与[集成验收说明](<docs/optimization/INTEGRATION_TESTS.md>)。

**全局20倍代码简化和内存/CPU/存储/下载各10倍目标均未取得达标结论。**
业务Python AST代理增加，局部CPU收益约4.6%至29.6%，RSS/PSS基本不变；W5整机、fresh aarch64安装及冷下载仍unknown。
保留全部模型时，模型333,265,287B已超过固定payload745,828,214B的10%阈值，按该逻辑字节口径磁盘10倍不可达。
安全组仅修构建入口与记录现状：原NETA策略和原test_neta不变，完整原测试失败及七方法6fail/1pass均保留。

候选使用[独立清单](<docs/optimization/candidate-manifest.json>)与[候选验证器](<docs/optimization/verify_candidate.py>)。
下文旧tag的安装/下载说明仍描述已发布快照；其清单不覆盖本候选，旧verify在候选树返回哈希不符是明确保留的失败。
候选包只供审阅，未发布新Release、合并main或部署；系统审计200路径上限和历史stale警告仍未清除。

这是从 Q8B 设备 `zuixin` 取得、单独整理的发布副本。它保留这份设备快照的控车核心、车型协议与 safety 行为，仅在副本中清理隐私、旧远程 shell、FTP 自动上传等发布问题，并补充资产清单、预检和手动安装入口。原设备目录、参数和服务不因本发布而改变。

**这是有已知问题的研究快照。公开发布不表示控车验收通过，也不承诺可在任意电脑、Q8B、Panda 固件或车辆上控车。** 当前 safety 源码不是工作区另一条本地安全修复线；`0x08E` 总线发送、`0x193` 策略/测试、固件身份与运行异常仍需独立处理。先读[已知问题](<KNOWN_ISSUES.md>)。

## 选择正确的下载方式

GitHub 的 **Code → Download ZIP** 和自动生成的 **Source code (zip/tar.gz)** 是源码归档，**不包含模型及本次拆分的 native 运行资产**。普通 ZIP 还可能把 Linux 符号链接解成文本文件，不能凭“解压成功”判断可运行。

| 获取方式 | 内容与用途 |
| --- | --- |
| Release 附件 `q8b-openpilot-20261211-aarch64.tar.gz` | 推荐的完整发布包：经清理源码、内置第三方依赖、该快照的模型及 native 运行资产、发布辅助文件。需另外准备匹配的 Python 虚拟环境和系统驱动。 |
| Git clone 本次 tag + [资产下载器](<release_support/fetch_assets.py>) | 推荐的源码路线。Git 保留依赖源码/头文件和 Linux 链接；下载器按清单补齐所有本次发布模型及 native 资产，验证归档和文件的 SHA-256。 |
| Release 附件 `q8b-runtime-assets-20261211.tar.gz` | 供同一 tag 的源码树离线补齐资产；用下载器的 `--archive` 导入。它不是独立程序，也不含完整 OS、驱动或 `.venv`。 |
| 普通 Code ZIP / 自动 Source code 归档 | 用于阅读源码。缺失的运行资产必须另外补齐，链接结构也须正确；首次安装优先选择前两种方式。 |

第三方依赖已经内置，目录包括 [third_party](<third_party/>)、[opendbc_repo](<opendbc_repo/>)、[panda](<panda/>)、[msgq_repo](<msgq_repo/>)、[rednose_repo](<rednose_repo/>)、[tinygrad_repo](<tinygrad_repo/>) 和 [teleoprtc_repo](<teleoprtc_repo/>)。不需要用上游最新 submodule 覆盖它们。Git 不含模型/native 不等于 Git 缺少全部第三方依赖。

## 快速开始：先做文件预检

在 Linux 原生文件系统中使用完整包，或克隆精确 tag：

```bash
git clone --branch q8b-snapshot-20261211 --single-branch \
  https://github.com/794414-web/q8b-neta-openpilot.git
cd q8b-neta-openpilot
python3 release_support/verify.py --source-only
python3 release_support/fetch_assets.py
```

完整包已经包含该 tag 的资产，不需要再次下载。下载器需要 Python 标准库和网络，或用 `--archive` 指定已下载的资产包；它不安装依赖、不导入运行模块、不启动服务、不接触 Panda。

在已有 **CPython 3.12** 的目标 Q8B 环境准备依赖，然后执行默认预检：

```bash
bash setup_python.sh --python /path/to/python3.12
bash run_q8b.sh
```

把 `/path/to/python3.12` 替换成实际解释器；如果 `python3.12` 已在 PATH 中，可直接运行 `bash setup_python.sh`。**默认运行入口只调用 [verify.py](<release_support/verify.py>) 的 `--environment` 后退出。** 这些命令的检查范围、离线资产导入、Python/系统依赖边界和手动启动说明见[安装说明](<INSTALL.md>)。

安装脚本只在这份发布副本的 `.venv` 中安装 [设备依赖锁定清单](<release_support/requirements-device.txt>) 的精确版本，跳过 `openpilot` 自身元数据。它不执行 `uv sync`，不自动安装 Python、apt 包、udev 规则或 systemd 单元，也不构建、刷写或启动项目。设备的 apt 版本清单是环境证据，不是批量安装配方。

## 记录过的目标环境

| 项目 | 2026-12-11 设备清单/源码事实 |
| --- | --- |
| 板卡/架构 | Radxa Dragon Q8B，Linux aarch64 |
| OS / 内核 | Ubuntu 26.04.1 LTS；Linux `7.0.11-8-qcom` |
| Python | 设备虚拟环境 CPython `3.12.16`；native Python 扩展要求 CPython 3.12 ABI |
| 摄像头 | USB/V4L2 native camerad；服务配置 `ROAD_CAM=4`、`WIDE_CAM=2` |
| IMU | CH347 USB-I²C 连接的传感器路径，manager 包含 `sensord_ch347` |
| 模型/GPU | 模型文件、tinygrad/native 扩展与匹配的 OpenCL ICD/驱动共同组成运行环境 |
| UI | 设备服务使用 `DISABLE_UI=1 USE_WEBCAM=1 USE_USBCAM=1`，默认采用 headless/native USB 摄像头路径 |

Ubuntu 的默认 `python3` 可能为 3.14；不能用它加载这个快照的 CPython 3.12 扩展。同样，aarch64 文件可加载、摄像头节点存在、OpenCL ICD 目录存在，都不能证明模型推理或整条控制链正常。

## 明确的手动启动边界

[run_q8b.sh](<run_q8b.sh>) 只有传入 `--start` 才会在预检之后启动 manager；参数形式与前提见[安装说明](<INSTALL.md>)。该分支会读取摄像头设备节点状态、检查部分本地进程/8889 冲突，然后直接运行原 manager，不安装或启用 systemd。

**manager 会启动 `pandad`；`pandad` 在签名不匹配、bootstub 等条件下可能自动 flash/recover Panda 固件，并可进入 CAN 收发/控车路径。** `--start` 不是只读诊断，也不是“只开页面”。当前发布准备未执行此分支，没有通过新增启动器完成台架、停车或道路验证。不要在原设备仍有 manager/cfif 服务运行时启动第二份。

## 验证结果应如何理解

发布辅助脚本使用标准库：

- `--source-only` 检查清单中源码文件的长度、SHA-256、链接及 Python 语法；允许本次拆分的运行资产尚未下载。
- `--environment` 检查完整清单并增加 Linux/aarch64、Python ABI 前提检查；OpenCL ICD 目录检查只提供有限提示。
- 资产下载器校验数据后写入发布副本，不启动 manager 或其他服务。

本次另在设备上的独立临时发布副本中，使用**原设备已有 CPython 3.12.16 虚拟环境**做了有限离线检查：schema / amapNavi 往返（NETA mode 35）、86 项服务注册、100 个 DBC 解析（NETA 26 条消息 / 389 个信号）、4 个 native 绑定导入和 5 个隐私禁用 guard 通过。检查用 audit hook 拦截硬件、socket 和子进程；这些结果不等于 fresh `.venv` 安装或 manager 启动通过。

从空虚拟环境离线安装设备外部 pins 的探测因缓存缺少 `llvmlite==0.44.0` 失败；联网 wheel 安装补测在连接中断前未返回结果，状态为 **unknown**，不能登记为成功。141 个外部 pins 需要可用网络/包源，部分平台可能还需源码构建。原版 safety C harness 编译因 `putui` 未声明失败，受限离线 safety 导入也被子进程禁令拦截。完整 fresh OS/venv 安装、NETA safety 测试及实际运行仍无通过结论；详见[验证记录](<release_support/validation.json>)和[已知问题](<KNOWN_ISSUES.md>)。

以上局部检查通过、脚本退出 0、Release 上传成功、Panda 连接或报文发送计数，**均不等于摄像头/模型/进程稳定性、安全策略有效性或车辆可控性验收**。本轮没有执行新安装器或 `--start`，没有启动此发布副本的 manager、刷写固件或进行当前动态控车试验。

来源设备并非有已确认 Git HEAD 的工作树；历史 build metadata 不能代替全部设备本地改动。请用本次 tag 与 [文件清单](<release_support/files.json>) 的 SHA-256 绑定身份，保留复现时自己的环境、模型、固件、总线及测试工况记录。问题反馈请移除设备标识、凭证、定位、视频和原始日志中的个人信息。

## 许可证和后续阅读

主项目保留 [LICENSE](<LICENSE>)；内置依赖、模型和二进制应分别保留各自的版权、许可证和来源信息，不能统一视为主项目许可。见[第三方说明](<THIRD_PARTY.md>)、[安装说明](<INSTALL.md>)和[已知问题](<KNOWN_ISSUES.md>)。
