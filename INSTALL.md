# 安装、预检与手动入口

> 2026-12-12优化候选使用[独立交付与回滚步骤](<docs/optimization/INTEGRATION.md>)。
> 本文下述tag/Release路径仍属于2026-12-11原发布身份；候选勿将旧verify成功或旧包声明长度当候选安装/下载验收。
> 候选先在独立Linux目录执行`python3 docs/optimization/verify_candidate.py --source-only`；补齐原122资产后执行同命令不带`--source-only`。
> 默认`bash run_q8b.sh`仍使用旧发布manifest并会在候选树报告不匹配；不改入口绕过，也未授权`--start`。
> 无独立aarch64 fresh venv、pip check、模型推理或驱动运行结果；这些项目仍为unknown。

适用版本：[`q8b-snapshot-20261211`](https://github.com/794414-web/q8b-neta-openpilot/releases/tag/q8b-snapshot-20261211)。先阅读[已知问题](<KNOWN_ISSUES.md>)；此文档中的运行步骤是供后续人工复现的入口。**两个新 Bash 入口本次仅做语法检查，未执行安装脚本或 `--start`；独立环境探测和有限离线导入结果不等于该发布副本的运行验收。**

## 1. 保留独立副本与设备边界

目标环境来自 Q8B `zuixin` 的只读清单：Ubuntu 26.04.1 LTS、aarch64、Linux `7.0.11-8-qcom`、CPython 3.12.16、road=4/wide=2、CH347 和 OpenCL。版本清单不表示任意同型号设备可直接工作；USB 枚举、内核接口、动态库、GPU ICD、Panda 固件与车辆接线都可能不同。

在新的空目录准备发布副本，不覆盖设备原有工程、虚拟环境、参数、标定、日志或服务。Linux tar 包/clone 要位于支持 Unix 符号链接和可执行位的本地文件系统。不要先在 Windows 文件系统解压后，假设链接和权限仍完整。

本发布的两个脚本不会安装/启用 systemd、写 udev、设置开机自启、刷写系统镜像或自动处理原有服务。未来手动启动 manager 后，原 manager 及其子进程仍有自己的参数写入、日志、网络、硬件和固件副作用；独立源码目录不保证这些运行时路径完全隔离。

## 2. 获取源码与运行资产

发布页：[q8b-snapshot-20261211](https://github.com/794414-web/q8b-neta-openpilot/releases/tag/q8b-snapshot-20261211)。完整包和运行资产包须来自同一 tag，不混用其他快照的模型、native 或固件。

### 方式 A：完整 Release 包（推荐）

下载 Release 附件 `q8b-openpilot-20261211-aarch64.tar.gz`，并按 Release 给出的 SHA-256 校验附件。在 Linux 中先查看包内路径，再解压到新的空目录，进入同时包含 [pyproject.toml](<pyproject.toml>) 和 [release_support](<release_support/>) 的发布根目录。

```bash
tar -tzf q8b-openpilot-20261211-aarch64.tar.gz
mkdir q8b-release-20261211
tar -xzf q8b-openpilot-20261211-aarch64.tar.gz -C q8b-release-20261211
```

该完整包内直接是发布根文件，解压后执行 `cd q8b-release-20261211`。完整包已含本次模型和 native 资产，不需重复下载；它不含设备完整 OS 或可移植的 `.venv`。

### 方式 B：clone 精确 tag，再补齐所有本次资产

```bash
git clone --branch q8b-snapshot-20261211 --single-branch \
  https://github.com/794414-web/q8b-neta-openpilot.git
cd q8b-neta-openpilot
python3 release_support/verify.py --source-only
python3 release_support/fetch_assets.py
```

[fetch_assets.py](<release_support/fetch_assets.py>) 读取 [assets.json](<release_support/assets.json>) 的精确 URL、长度和 SHA-256，下载 `q8b-runtime-assets-20261211.tar.gz`，再按 [files.json](<release_support/files.json>) 核对每个资产文件和安全路径，补齐该 tag 列出的模型/native。它只使用标准库，不启动服务、不导入运行模型或访问 Panda。

离线导入同一资产包：

```bash
python3 release_support/fetch_assets.py \
  --archive /absolute/path/q8b-runtime-assets-20261211.tar.gz
```

已有文件不一致时，优先用干净的同 tag 副本检查来源。下载器支持显式 `--replace`，它会替换不一致的资产；不要用它掩盖版本混用或覆盖待保存的本地改动。

Code ZIP / 自动 Source code 归档不包含模型和 native 运行资产，且 ZIP 的链接还原依赖解压工具。`git lfs pull` 或更新上游 submodule 不能代替本发布的资产清单；内置 third-party 依赖应保留这份快照版本。

## 3. 标准库预检，不启动项目

在发布根目录：

```bash
python3 release_support/verify.py --source-only
```

此模式核对清单中非资产文件的长度、SHA-256、符号链接、可执行位和 Python 语法；不需要安装项目依赖，不启动进程。它适合先检查 Git 源码，但其他 Python 版本的语法解析能力可能不同；以 CPython 3.12 的检查结果为目标基线。

补齐资产后，在目标 Linux aarch64 的 CPython 3.12 下：

```bash
python3.12 release_support/verify.py --environment
```

也可直接使用[默认入口](<run_q8b.sh>)：

```bash
bash run_q8b.sh
```

默认入口优先使用本目录 `.venv/bin/python`，否则尝试 PATH 中 `python3.12` / `python3`，仅执行标准库 verifier 的 `--environment` 并原样返回状态。错误 Python、缺失资产、哈希不符、权限或链接错误都应先处理；不要为“通过”修改清单或忽略错误。

`--environment` 增加 Linux/aarch64、Python 3.12 ABI 前提检查和有限的 OpenCL ICD 目录提示。它不加载 native 动态库、打开摄像头、运行模型、验证 CH347、连接 Panda、检查真实 safety 行为或证明 CAN 正常。不存在 `/etc/OpenCL/vendors` 的警告不应当作已满足 GPU 前提；目录存在也不证明驱动可用。

## 4. 仅准备本目录的 Python 虚拟环境

[setup_python.sh](<setup_python.sh>) 要求已有 CPython **3.12** 和对应 `venv`/`ensurepip` 能力，不负责下载或编译 Python。实机是 3.12.16；Ubuntu 26.04 系统默认 Python 可能为 3.14，二者不能互换。其他 3.12 补丁版本仅满足基础 ABI 前提，本次没有逐个实测。

```bash
bash setup_python.sh --python /absolute/path/to/python3.12
```

若 PATH 已有 `python3.12`：

```bash
bash setup_python.sh
```

脚本以自身所在目录作为发布根，在其中创建/复用 `.venv`，不取决于调用者当前目录；它不会删除已有虚拟环境。已有环境须为本地、隔离的 CPython 3.12 venv，不能是指向原设备虚拟环境的目录链接。环境不完整或版本错误时会停止，让使用者自行保留并处理旧环境。

依赖以 [python-packages.json](<release_support/python-packages.json>) 中设备虚拟环境的 **142 个分发包及精确版本**为来源；安装用的 [requirements-device.txt](<release_support/requirements-device.txt>) 已排除项目自身 `openpilot`，保留 141 个外部 pins。脚本仍会防御性过滤可能出现的 `openpilot` 行，只安装精确 `name==version` 项，使用 `--no-deps` 避免额外解析一套未锁定依赖，再运行 `pip check`。项目源码由启动器的 PYTHONPATH 使用，不从 PyPI 安装另一个同名 openpilot。

该清单是设备快照，不是全平台可安装性保证，也未附带所有 wheel 和构建依赖。aarch64 wheel 缺失、旧包不可下载、C/C++ 头文件缺失、SSL/网络或包间元数据冲突都会令安装失败；失败时应保存输出并针对实际缺失项处理。脚本不通过切换版本、系统 Python 或旧 [uv.lock](<uv.lock>) 自动“修复”环境。即使清单中包含 `uv` 分发包，也不会执行 `uv sync`。

安装的包、临时过滤清单和安装临时目录位于这份发布副本的 `.venv`，pip 缓存被关闭；不使用 sudo、系统级 pip、apt、udev、systemd 或项目构建命令。网络下载的包可能需要执行其自身构建逻辑；新 Bash 安装器本次没有执行。独立 fresh venv 探测中，离线安装因缓存缺少 `llvmlite==0.44.0` 失败；联网 wheel 安装补测未返回结果，状态为 unknown。不能据此宣称 141 个外部 pins 已完整装好或 fresh OS/venv 已验收。

[apt-package-versions.txt](<release_support/apt-package-versions.txt>) 是**实机全部 apt 包的版本清单**，含桌面、内核、固件、驱动和无关工具，不能直接转换为全量安装命令。已有目标系统还需要匹配的 OpenCL/Adreno ICD、libusb、V4L2/媒体、音频和 native 依赖库；不要凭清单把另一台系统升级或降级成设备镜像。Python 脚本不处理这些系统前提，也不赋予 USB/视频设备权限。

## 5. 明确要求后才手动启动 manager

**以下是供后续受控实验使用的启动说明，本次未运行。** 预检通过之后，仍应先解决 [已知问题](<KNOWN_ISSUES.md>) 中的固件身份、safety 与总线问题，确认没有另一份 manager、cfif 或硬件进程竞争，设备节点/驱动可用，且参数、标定和测试条件与目标硬件匹配。

```bash
bash run_q8b.sh --start
```

显式指定摄像头与发布目录：

```bash
bash /path/to/release/run_q8b.sh --root /path/to/release \
  --start --road-cam 4 --wide-cam 2
```

`--road-cam` / `--wide-cam` 接受 `/dev/videoN` 的数字索引，或 `/dev/videoN`、`/dev/v4l/by-id/...`、`/dev/v4l/by-path/...` 形式的绝对 V4L2 路径。参数通过数组/引用传递，不作为 shell 命令求值。原生 USB camerad 的路径变量是 `ROAD_CAM_PATH` 和 **`WIDE_ROAD_CAM_PATH`**，不是 `WIDE_CAM_PATH`；相机 CLI 参数优先于环境变量，环境中的显式路径优先于数字，默认 road=4/wide=2。使用相机 CLI 参数时必须同时给出 `--start`。

启动器按设备服务配置设置 `DISABLE_UI=1 USE_WEBCAM=1 USE_USBCAM=1 ROAD_CAM=4 WIDE_CAM=2` 的默认行为，以及 `DISABLE_MICD=1 PYTHONUNBUFFERED=1`。其中前几个开关在当前 process_config 中按“变量是否存在”判断，设为 `0` 仍会启用相应路径；`DISABLE_MICD` 在当前 process_config 的 micd 条件中没有独立门控，不能保证它关闭麦克风。

启动分支会先执行完整 `--environment`，要求本目录 CPython 3.12 `.venv` 和必要 native 可执行文件，检查两路相机为不同的可读写字符设备；它不打开或校验实际图像。随后持有 `.venv` 内的 `flock` 锁，并对可见进程和 TCP 8889 做有限冲突检查。检测到已有进程/端口会退出，不停止现有设备服务，也没有自动绕过冲突的参数。检查存在时序和可见性限制，不能替代人工确认全部设备和端口的独占状态。

[native 依赖记录](<release_support/native-dependencies.json>) 显示 Cap'n Proto / KJ 1.1、`libzmq.so.5`、`libOpenCL.so.1` 等是具体 ABI 前提；camerad 还需要 `libavcodec.so.62`、`libavformat.so.62`、`libavutil.so.60`、`libswscale.so.9`。现有系统库版本不匹配时，不能靠 pip 或把其他版本 `.so` 改名来满足它们。

启动器设置可移动 PYTHONPATH，并在 `--start` 分支将当前发布副本 `third_party/acados/aarch64/lib` 前置到 `LD_LIBRARY_PATH`，缓解原 ELF RUNPATH 固定来源路径的问题；不重写原 native，也不能解决全部系统 ABI 差异。然后进入 [manager 所在目录](<system/manager/>) 直接 `exec` 模块，不调用旧启动链或自动构建。源码根路径包含冒号/换行时会拒绝运行，避免路径歧义。控制台前台运行，可发送 Ctrl-C 让 manager 尝试清理子进程；仍需独立核实子进程与硬件状态，不以 manager 退出 0 判断实验安全完成。

**`pandad` 会比较/加载固件，可能自动调用 flash 或 recover；`--start` 可触发 CAN 收发与原控制链。** 启动器保留该设备版行为，没有把它变成只读模式，也不提供已确认安全的 Panda 固件替换方案。旧 [launch_chffrplus.sh](<launch_chffrplus.sh>) 另含 `/data`、权限、pip、构建及特定硬件升级等副作用，本发布入口不通过它启动；不要用其他旧安装/部署脚本替代上述步骤来绕过检查。

## 6. 结果记录

本次没有完成 fresh OS/venv 完整安装、成功的 libsafety 重编译或 manager 启动验收，也没有新增模型推理、传感器同步、台架安全、停车或动态道路测试；有限离线检查及失败/unknown 项见[验证记录](<release_support/validation.json>)和[已知问题](<KNOWN_ISSUES.md>)。后续实验须记录准确 tag/文件 SHA、完整环境、模型、Panda 固件签名和模式、车辆/接线、总线映射、工况与时间；把文件完整性、进程启动、台架与车辆验收分别记录。

出现进程退出、bus 错误增长、设备 firmware=`unknown` 或模型选择异常时，先保留现场日志并停止扩大实验范围。`pip check`、校验通过、上传成功、发送帧数和退出码只能说明各自的局部结果，不能单独宣称可控车。对外反馈前移除日志中的设备标识、凭证、定位和个人数据。
