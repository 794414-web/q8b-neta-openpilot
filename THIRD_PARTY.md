# 第三方组件、来源与许可说明

适用发布：[`q8b-snapshot-20261211`](https://github.com/794414-web/q8b-neta-openpilot/releases/tag/q8b-snapshot-20261211)，2026-12-11（Asia/Shanghai）。本发布是设备 `zuixin` 的独立副本，保留原有上游及派生代码的署名和版权；不代表 comma.ai、车辆厂商、板卡或依赖作者对本项目作出认证或背书。

根 [LICENSE](<LICENSE>) 保留 openpilot 的 MIT 许可。**该许可不能自动覆盖每个内置依赖、Python 分发包、模型、固件、驱动或 native 二进制。** 分发源码及二进制时，应同时保留对应版权、许可、免责声明、通知和适用的源码/重链接等义务。本文件提供已能从快照核对的阅读入口，不是完成逐个二进制来源与许可审查的声明。

## 主项目和内置依赖

Git 源码树已经内置本次快照所需的第三方源码、头文件及相关依赖目录。运行模型和 native 构建产物单独放入 Release 资产；“Git 不含运行模型/native”不表示第三方依赖全部需要重新下载。不要运行上游更新命令，把这些目录默默换成最新版本。

| 组件/位置 | 快照中可核对的许可或声明 | 说明 |
| --- | --- | --- |
| openpilot 派生源码，根 [LICENSE](<LICENSE>) | MIT；Copyright 2018 Comma.ai, Inc. | 保留各文件原有贡献者署名，设备本地改动不等于上游正式版本。 |
| [opendbc_repo/LICENSE](<opendbc_repo/LICENSE>) | MIT；Copyright 2020 Comma.ai, Inc. | 含车型/DBC/safety 框架及设备 NETA 改动；许可不证明协议或 safety 正确。 |
| [panda/LICENSE](<panda/LICENSE>) | MIT；Copyright 2016 Comma.ai, Inc. | 源码许可与“设备当前运行哪份固件”的身份问题分别核实。 |
| [rednose_repo/LICENSE](<rednose_repo/LICENSE>) | MIT；Copyright 2020 comma.ai | 估计器/生成代码相关依赖；保留生成文件中的附加声明。 |
| [tinygrad_repo/LICENSE](<tinygrad_repo/LICENSE>) | MIT；Copyright 2024 the tiny corp | 推理运行时；模型权重/序列化对象并不自动获得相同许可。 |
| [teleoprtc_repo/LICENSE](<teleoprtc_repo/LICENSE>) | MIT；Copyright 2023 Comma.ai, Inc. | WebRTC 相关代码；其 Python 及系统依赖另按各自许可。 |
| [msgq_repo](<msgq_repo/>) | 保留各源文件版权及上游通知 | 内置消息队列/IPC 实现；不能仅从主项目许可证推导所有附带文件的许可。 |
| [third_party/libyuv/LICENSE](<third_party/libyuv/LICENSE>) | BSD 3-Clause；LibYuv Project Authors | 二进制分发也须附版权、条件和免责声明，且不得借权利人名义背书。 |
| [json11 头文件](<third_party/json11/json11.hpp>) | 内嵌 MIT；Copyright 2013 Dropbox, Inc. | 保留头文件与实现中的完整声明。 |
| [acados 接口头文件](<third_party/acados/include/acados_c/ocp_nlp_interface.h>) | 内嵌 BSD 2-Clause；acados authors | acados 组合中包含独立求解器，不能整体只标 BSD。 |
| [qpOASES_e/Types.h](<third_party/acados/include/qpOASES_e/Types.h>) | LGPL 2.1 或更高；Hans Joachim Ferreau、Andreas Potschka、Christian Kirches 等 | header 声明版本为 3.1embedded；库文件的分发须同时考虑 LGPL 对应源码、修改及重链接等适用义务。 |
| [NanoVG 头文件](<third_party/nanovg/nanovg.h>) | 内嵌 zlib 风格许可；Mikko Mononen | 不得误述来源；修改版须标明；源码分发不得删除该通知。附带字体/图像等仍按其自身条款。 |
| [QR Code 头文件](<third_party/qrcode/QrCode.hpp>) | 内嵌 MIT；Project Nayuki | 保留作者及许可声明。 |
| [OpenCL 头文件](<third_party/opencl/include/CL/cl.h>) | Khronos 许可声明及规范修改提示 | 头文件授权不涵盖设备上的 GPU ICD/驱动。 |
| [MapLibre Qt 头文件](<third_party/maplibre-native-qt/include/map.hpp>) | `SPDX-License-Identifier: BSD-2-Clause`；MapLibre/Mapbox contributors | 头文件标识不代替 native 库内每个打包组件的许可说明；Qt 另有条款。 |
| [third_party/linux](<third_party/linux/>)、[third_party/qt5](<third_party/qt5/>)、[third_party/raylib](<third_party/raylib/>)、[third_party/catch2](<third_party/catch2/>)、[third_party/bootstrap](<third_party/bootstrap/>) | 按各文件/组件实际声明及对应版本条款 | 包含平台接口、UI/测试等不同用途材料；不能统一改标 MIT。目录名或构建脚本不能证明对应二进制已由当前发布重建。 |

上游追溯入口包括 [commaai/openpilot](https://github.com/commaai/openpilot)、[commaai/opendbc](https://github.com/commaai/opendbc)、[commaai/panda](https://github.com/commaai/panda)、[commaai/msgq](https://github.com/commaai/msgq)、[commaai/rednose](https://github.com/commaai/rednose)、[tinygrad/tinygrad](https://github.com/tinygrad/tinygrad)、[commaai/teleoprtc](https://github.com/commaai/teleoprtc)、[acados/acados](https://github.com/acados/acados)、[coin-or/qpOASES](https://github.com/coin-or/qpOASES)、[libyuv](https://chromium.googlesource.com/libyuv/libyuv/) 和 [MapLibre Native Qt](https://github.com/maplibre/maplibre-native-qt)。这些是项目入口，不能据此把设备快照认作上游最新版本或推断精确构建来源。

例如 [acados 构建脚本](<third_party/acados/build.sh>) 记录了一个上游 commit 线索；这是脚本内容的证据，**不是本次运行过构建、也不是所有现有库都匹配该 commit 的证明**。未知或未单独追溯的源码/二进制版本应继续如实登记，不能凭 SHA-256 相同推导其全部授权与可复现性。

## Python 与系统环境清单

[python-packages.json](<release_support/python-packages.json>) 记录设备 CPython 3.12.16 虚拟环境的 142 个分发包及精确版本；[requirements-device.txt](<release_support/requirements-device.txt>) 是据此生成的 141 个外部依赖 pins，已去掉 `openpilot` 自身元数据。[setup_python.sh](<setup_python.sh>) 仍防御性跳过该项并安装精确 pins，不从索引另装同名项目，不自动同步旧 [uv.lock](<uv.lock>)。

这些包的许可证并不相同。例如设备元数据中的 CasADi 为 LGPLv3+、libusb1 为 LGPLv2.1+，NumPy/数值包还可能附带 BLAS 与运行库通知；每个实际 wheel/sdist 的 `LICENSE`、`NOTICE`、`COPYING`、`dist-info` 及内嵌库声明应一并保留。元数据为空或写 `UNKNOWN` 不等于无版权、公共领域或已授权采用 MIT。安装器下载的 wheel/sdist 也不是这两个 Release tar 包内预装的完整 Python 环境。

[apt-package-versions.txt](<release_support/apt-package-versions.txt>) 是实机 OS 包清单，包含内核、桌面、Qualcomm/Radxa 驱动/固件及其他工具；它不是最小依赖列表，也不是整机二进制的再分发授权。系统组件的许可及源码信息应查询对应发行版包的 copyright/source 材料。本项目不通过批量 apt 安装来克隆整台设备系统，也不把第三方 GPU/USB 驱动的授权归入主项目 MIT。

## 模型、native 与固件资产

完整附件 `q8b-openpilot-20261211-aarch64.tar.gz` 包含发布源码和对应运行资产；`q8b-runtime-assets-20261211.tar.gz` 用于同 tag 源码树补齐模型与 native。范围以 [files.json](<release_support/files.json>) 的资产标记和 [assets.json](<release_support/assets.json>) 的归档记录为准。Git 的普通源码 ZIP 不包含这些资产。

[资产下载器](<release_support/fetch_assets.py>) 验证归档长度/SHA-256、成员路径及每个文件的 SHA-256。哈希只能绑定内容与版本，不能证明二进制由当前源码重建、没有缺陷、适配所有 aarch64 设备、模型可安全使用或分发授权完备。序列化模型也不应从不可信来源替换后直接加载。

模型、预编译扩展、第三方共享库和 Panda 固件分别保留各自来源与权利人信息，不统一重新许可。本发布不复制私有设备参数、个人日志、凭证或商业加密运行环境来掩盖缺失依赖。任何未明确记录来源或授权范围的资产，应在进一步再分发或商业使用前补齐对应证据；公开下载的可达性本身不是授权文件。

本轮没有重建全部 native 或 Panda 固件，没有建立完整的源码→构建环境→二进制可复现链。当前固件身份、模型选择及控制链问题见[已知问题](<KNOWN_ISSUES.md>)。后续发布新的模型、库、固件或 wheel 时，应同时更新文件清单、来源、版本和相应版权/许可通知，不能只替换归档后沿用旧 SHA。
