# 功能组结果与中文复测说明（t4）

基线为 `339dc5db481594ba7e08dede8b62255c0f727ffc`，按 t1 的 F1–F3 和 t4 revision 1 实施。模型四路径 handoff 已修复，标准库预检增加静态 ABI/SONAME/ICD 提示。**离线测试通过，独立 aarch64 全新安装、真实模型推理与车辆结果仍为 `unknown`。** 本文不认证部署、Panda 固件、DSP、盲区/灯色识别或全局 20 倍/10 倍目标。

原始命令、完整 stdout/stderr、被测源码 SHA-256、122 资产逐项核验及安装未知项见[机器证据](<feature-results.json>)；可用[收集器](<../../release_support/tests/collect_feature_results.py>)重放。收集器只运行限定 unittest、Bash 语法、Git diff 和标准库预检，不安装依赖或启动项目。结果属于候选证据，不能替代发布清单。

## F1：四路径实际到达消费者

[modeld](<../../selfdrive/modeld/modeld.py>) 原先把 resolver 结果赋给 `main` 的局部四变量，`ModelState` 仍读取模块默认路径。现在 `main` 将一组四路径显式交给构造器；构造器只使用这组路径打开 vision/policy metadata 与执行 pickle。不传第二参数的旧调用继续使用模块默认模型，未修改 GPU 选择、帧处理、输出解析、控制算法或模型字节。

保持原参数语义：`modelid=-1`、空、`None`、无法解析或越界均使用默认；`0..8` 对应 `0-tr16 / 1-dtr / 2-firehose / 3-gwm / 4-pp / 5-ds / 6-dsv2 / 7-wmi / 8-cd210`。所选目录四个文件任一缺失，四个路径一起回到默认，日志中的 `base` 现在显示实际回退目录。默认资产缺失仍失败；损坏 pickle 或不兼容后端在加载时仍抛原异常，只增加路径和 `DEV` 上下文；错误 metadata 仍按原字段访问失败，不增加格式拒绝规则或静默切换其他模型。

[模型选择测试](<../../selfdrive/modeld/tests/test_model_selection.py>) 共 8 项：全部 9 个 id 和 bytes/str/int/空白表示，默认/非法/空值/越界，四文件分别缺失，默认文件缺失，旧构造调用，metadata/执行 pickle 假加载异常和错误 metadata。测试执行生产 AST 中的真实 `main` 构造前缀、`ModelState` 和队列构造，只替换 Params、数组、帧、上下文和 pickle 等底层依赖；断言 fake loader 打开的四路径、加载顺序、runner 和 metadata 消费者结果，未 mock 掉 handoff。测试文件均为临时合成资产，未反序列化真实发布 pickle。

当前发布资产有默认和 `1-dtr` 模型组；其余 id 的完整合成目录用于验证 resolver 映射，不证明这些模型已随包安装。模型来源仍是原 Q8B 快照，全部资产保留；文件完整性不能认证该 pickle 与 tinygrad/GPU/native 的实际兼容性或推理质量。

## F2：只读兼容性诊断与默认入口

[verifier](<../../release_support/verify.py>) 保留 `--root`、`--source-only`、`--environment` 和原 0/1 返回码。已有 `scope/checked/source_only/passed/errors/warnings` 键保留，只有 `--environment` 时增加 `environment` 明细。

- `--source-only` 继续只核对原清单中的源码长度、哈希、链接、执行位和语法；无需设备参数、标定或项目依赖。
- `--environment` 保留 Linux aarch64/CPython 3.12 前提错误；从原[native 依赖记录](<../../release_support/native-dependencies.json>)读取 NEEDED SONAME、来源 ICD，读取所列 native 的 20 字节 ELF 头，报告 ELF64 little-endian 与 AArch64 machine 183。它不运行 `ldd/readelf/ldconfig`、不 `dlopen`、不 import native、不开设备。
- 静态查找发布副本 acados 目录、绝对 `LD_LIBRARY_PATH` 项及常见 aarch64 系统目录；逐项列出 `libOpenCL.so.1`、Cap'n Proto/KJ、FFmpeg 等 SONAME 的文件是否存在。读取 ICD 文本并查找其库文件。未找到是可读 warning/`unknown`，不引入新的模型后端拒绝策略。
- 名称存在不能证明符号、传递依赖、驱动、loader 搜索顺序或 tinygrad/pickle 兼容。报告始终保留 native 导入/推理、相机帧、CH347/USB、固件与 fresh install 未测试的说明。库缺失应另行准备匹配系统 ABI，不把另一版本 `.so` 改名冒充，也不由脚本自动装包。

[默认启动入口](<../../run_q8b.sh>) 的执行逻辑未改，只补中文注释。测试用临时发布副本和只记录 argv 的假本地解释器，从无关 cwd 运行默认入口，验证它只调用 verifier，并原样返回 0、1、23；含空格的 `--root` 也覆盖。测试未给真实启动器传 `--start`。相机 parser 在假字符设备/权限条件下覆盖数字索引、显式 V4L2 路径、缺节点、缺权限和不执行 shell 字符串；保留原有相机不同设备、flock、进程及 CFIF TCP 8889 的有限冲突预检和 manager 归属。

需要明确授权的手动 `--start` 仍会进入原 manager/pandad，可能写参数、启动网络/硬件、触发 Panda flash/recover 和 CAN 收发；文件预检通过不授权启动。CFIF 检查的进程可见性与端口 bind 存在时序限制，不保证完全独占。`DISABLE_MICD` 在原进程配置中没有独立门控；本轮未改此策略，不据此保证麦克风关闭。旧[安装说明](<../../INSTALL.md>)与[已知问题](<../../KNOWN_ISSUES.md>)的上述边界仍适用。

[预检测试](<../../release_support/tests/test_verify.py>)、[惰性入口/安装过滤测试](<../../release_support/tests/test_entrypoints.py>)和[隐私哨兵](<../../release_support/tests/test_privacy_contract.py>)共 19 项。隐私测试只读 AST，锁定既有 7710、自动终端采集、FTP 上传及外部设备/IP 心跳禁用函数，不导入这些服务；不等同全仓网络审计。

## F3：全新安装的真实缺口

本次执行主机为 Windows AMD64 / CPython 3.12.0 / Bash 5.3.20。t1 已记录本机 WSL 为 Linux x86_64 / Python 3.12.3，不能承担 aarch64 native 安装验收。没有分配独立、无生产挂载的 Linux aarch64 实验环境，**本次没有执行安装、创建或复用项目 venv、连接原 Q8B、访问生产参数或安装系统包**。`pip install`、`pip check`、包下载 payload/wire bytes 均为 `unknown/null`，不是 0 或成功。

[安装器](<../../setup_python.sh>)只补说明，不改 141 个外部精确 pins、`--no-deps`、`pip check`、旧 venv 保留或运行行为。[依赖清单](<../../release_support/requirements-device.txt>)及[进程配置](<../../system/manager/process_config.py>)的 SHA-256 与基线一致。临时假安装器验证原嵌入式 Python 过滤出 141 pins、排除项目元数据、生成独立行清单并调用 `pip check`；没有解析/下载/安装包，不能算 fresh install。旧发布的离线缺 `llvmlite==0.44.0` 和联网补测未知仍保留，未改 pins 掩盖它们。

后续精确复测前置条件：另行提供独立 Linux aarch64/CPython 3.12（来源补丁版本 3.12.16，其他补丁未实测），无生产磁盘、设备、服务、参数/日志/标定挂载；从已审 candidate SHA 建立新的 Linux 本地文件系统副本，保留链接/执行位；按同 tag 导入哈希已核对的全部资产；起始 `.venv` 必须不存在，证据目录另建并保留。缺编译工具、wheel、SONAME、头文件或网络时保留首个失败，不通过 apt、改版本或旧 venv 绕过。

仅在上述隔离条件安排后执行以下步骤；当前未执行：

```bash
# 在独立 Bash 会话的新候选副本根执行；EVIDENCE 先设为副本外全新证据目录。
set -euo pipefail
: "${EVIDENCE:?先指定全新的隔离证据目录绝对路径}"
test -d "$EVIDENCE"
# .venv 预先不存在，禁止指向原设备环境。
test ! -e .venv
test ! -L .venv
python3.12 -I -B release_support/verify.py --source-only
# 同 tag 资产已离线导入且核对后，先运行完整文件检查。
python3.12 -I -B release_support/verify.py
# PIP_LOG 指向证据目录；失败也保留完整输出和退出码。
if PIP_LOG="$EVIDENCE/pip.log" bash setup_python.sh --python /absolute/path/to/python3.12 \
    > "$EVIDENCE/install.stdout" 2> "$EVIDENCE/install.stderr"; then
  install_status=0
else
  install_status=$?
fi
printf '%s\n' "$install_status" > "$EVIDENCE/install.exit"
(( install_status == 0 )) || exit "$install_status"
.venv/bin/python -I -B -m pip check > "$EVIDENCE/pip-check.stdout" 2> "$EVIDENCE/pip-check.stderr"
.venv/bin/python -I -B -m pip list --format=json > "$EVIDENCE/packages.json"
python3.12 -I -B release_support/verify.py --environment
```

复测记录新副本 SHA、OS/架构/解释器、venv 起始不存在和 `include-system-site-packages=false`、依赖清单哈希、完整安装输出/退出码、安装后包表与独立 `pip check`；若有本次专用下载目录，记录逐文件 SHA/字节和总 payload（含构建依赖），wire 传输字节单独计量。pip 显示的四舍五入 MB、缓存命中、版本在 PyPI 存在和已有环境的 `pip check` 都不能替代真实下载量或新环境安装结果；缺计量时继续写 `unknown`。此流程不启动 manager，不能认证 GPU 或车辆运行。

## 实测与未通过项

```bash
python -m unittest discover -s selfdrive/modeld/tests -p 'test_model_selection.py'
python -m unittest discover -s release_support/tests -p 'test_*.py'
bash -n setup_python.sh && bash -n run_q8b.sh
git diff --check
# 重放上述限定检查、122资产hash以及真实目录预检，输出候选证据：
python -B release_support/tests/collect_feature_results.py
```

本次 8+19 项离线测试、两脚本语法及 diff whitespace 均返回 0，122/122 资产长度/哈希和六个冻结配置/清单文件与基线一致。真实目录的 `--source-only` 与 `--environment` 均返回 1，完整失败输出保留：原 Windows 23 个链接文本占位、候选源码相对旧发布清单的六项哈希差异（含并行组改动），环境模式另有非 Linux aarch64 错误。不能把这些失败改成已通过；候选身份应由 integration 在独立评审后生成，不改旧 tag/Release 清单绕过。

全仓性能/有效业务逻辑量、aarch64 全新安装及实际模型/车辆行为仍待独立 verification/review，不能将本组局部缺陷修复或临时替身测试表述为全局优化达标。
