# t2 安全组：离线原生构建与现状诊断

结论：本轮解决的是可复现的离线构建工具问题，NETA 生产控制字节保持不变。基线 C/头文件与候选均取得本次编译的原生库，候选两次 `-B` 均实际编译和链接。13 项 characterization 通过只证明所列现状被复现；原完整测试仍失败，车辆安全、固件与物理授权均未获认证。

本轮基线为 `339dc5db481594ba7e08dede8b62255c0f727ffc`，候选仍在独立优化分支、未提交的工作树中。精确输入、编译器、argv、完整 stdout/stderr、退出码、库 SHA、加载路径、观测矩阵与未决项见 [结构化汇总](<safety-results.json>)；原始 [基线回执](<../../opendbc_repo/opendbc/safety/tests/optimization/evidence/baseline/native.json>)、[候选回执](<../../opendbc_repo/opendbc/safety/tests/optimization/evidence/candidate/native.json>) 不以本页摘要替代。

## 复现出来的工具问题与最小改动

1. Linux 的发行包模块名是 `SCons`，原约定的小写 `python -m scons` 返回 `No module named scons`。原生 SCons 4.9.1 同时不认识 make 风格的 `-B`。新增 [测试入口适配器](<../../opendbc_repo/opendbc/safety/tests/libsafety/scons.py>) 仅在约定的 opendbc 根目录调用中，把 `-B` 映射为对象及共享库两个节点的 `AlwaysBuild`，其余参数交给标准 main；PYTHONPATH 由隔离 runner 明确设置。
2. 改用原生大写模块后，精确基线在读取 [构建规则](<../../opendbc_repo/opendbc/safety/tests/libsafety/SConscript>) 第 49 行时因未注册 coverage 选项触发 AttributeError，尚未进入 C 编译。候选只补默认 false 的注册，父构建已注册时保留原值，默认编译/链接 flags 不变。该工具文件统一成 LF，避免新增 CR 被 `git diff --check` 当作尾随空白。
3. 当前 [fake_stm.h](<../../opendbc_repo/opendbc/safety/board/fake_stm.h>) 第 21 行已经定义 `putui(uint32_t)`，基线与候选 SHA 都是 `8e0b42f354fb9400fa490e87bba603c0b8c89a80d3199977e4626ab6c21fdc7f`。本轮没有补重复定义；从现有源码直接 gcc 编译成功，旧 putui 或其他源码快照的编译失败不能迁移为本版结论。

基线的失败 SCons 命令保留原样，未为得到参照库修改基线文件。诊断工具按原规则的 `-Wall -Werror -nostdlib -fno-builtin -std=gnu11 -Wfatal-errors -Wno-pointer-to-int-cast -fPIC` 和相同 include 路径，直接对原 C/头文件编译、链接。候选使用约定的小写命令及新入口完成同样编译；实际命令与两份产物 SHA 可逐项核对。不能把基线 SCons 原命令写成通过。

## 环境、产物与可复测入口

本次使用本地 WSL Ubuntu 24.04 / Linux x86_64、CPython 3.12.3、GCC 13.3.0、SCons 4.9.1。不是 aarch64/Q8B 结果。独立 namespace/chroot 中 `/usr` 只读，构建和测试以 uid/gid 65534 运行，仅有 `null/zero/random/urandom`，没有 `/sys`、`/data`、`/mnt`、生产参数、Panda/CAN 设备或外部网络。依赖准备写入专用临时目录，未安装到生产或既有 venv。

[隔离执行器](<../../opendbc_repo/opendbc/safety/tests/optimization/run_native_diagnosis.py>) 每次从本地 Git 精确 archive 基线，再为候选叠加当前对应源码及新增测试。它逐文件记录 SHA，先确认库与对象不存在，再新建产物；不复制或加载快照里的 `.so.new`、`.so.rebuild` 等历史库。候选额外在已有输出上再次 `-B`，记录 compile/link stdout、mtime 推进和 SHA；CFFI 的加载路径与本轮库 SHA 也单独回执。

本次两份未插桩原生库均为 149,576 字节，SHA-256 相同：

```text
a90295777f14611dd6572f8d20309e3cc6f92cd39dc9d0d42173ce82dec36b41
```

工具修复未改变这两份库的字节。独立 observer 是另一份只供离线观察的测试构建，不能替换这两份库或用于 firmware。完整复现步骤、依赖和边界见 [测试说明](<../../opendbc_repo/opendbc/safety/tests/optimization/README.md>)。旧 `/tmp` 曾随 WSL 重启消失；现使用 `/var/tmp`，初次失败和后续每次回执均在 previous-* 中保留，没有抹掉重试记录。

## 当前行为：13 项现状测试

[NETA 现状测试](<../../opendbc_repo/opendbc/safety/tests/optimization/test_neta_characterization.py>) 9 项覆盖未插桩库与真实 helper 观察副本；[接收循环现状测试](<../../opendbc_repo/opendbc/safety/tests/optimization/test_receive_characterization.py>) 4 项只编译原方法 AST 并使用 fake socket/时间/容器。测试发现的问题保持为问题。

| 观测域 | 本版实际行为 | 证据边界 |
| --- | --- | --- |
| 初始授权 | param 0/1 都在设置 mode35 后 controls_allowed=true | 软件布尔量，不代表物理驾驶员授权 |
| 0x193 / TX | bus0、64 字节返回 true；bus2 或错误长度拒绝；未调用两个 08E helper | 不裁决 193 真实语义或接收方是否采纳 |
| 0x08E / TX | bus0/2、16 字节均允许；bus1/错误长度拒绝 | 保留现有 11 项 TX 表，未扩展 allOutput |
| FWD | 默认编译宏下 bus0→2；bus2→0 除 08E/193 返回 -1；bus1 返回 -1；relay fault 时均阻断 | 仅本次默认宏，未验证其他宏档、线束或板端 |
| helper 调用/返回传播 | 08E 的角度/加速度 helper 各调用一次；原始加速度 -351/201 或零速转角 ±52 count 触发 helper violation，最终 TX 仍 true | observer 调用真实 helper 并原样返回；未插桩库同输入的 TX/状态与其一致。返回值被丢弃是现状，不是正确性结论 |
| 授权副作用 | controls=false 时非零加速度原始计数使其变 true；零计数仍 false；bus0 的 B2 ready 位只置真，随后清位不撤销，bus2 不触发 | 单个字段来源/可信度、物理授权及失效策略未确认 |
| RX / 新鲜度 | rx_checks_len=0，safety_config_valid=false；合成计时器 2,000,001 µs 后没有撤销 controls | 空表不提供 checksum/counter/freshness 保证，未声称有效 RX 校验 |
| 速度阈值 | C5 bus0 的 raw15/16/17，按本版 /32 km/h，只有 raw17 标记 moving；bus2 不更新 | 本地帧解析边界，不是传感器标定或真实车速证明 |
| D05 JSON | null/[]/true/数字/字符串使两循环 AttributeError 退出，后面的有效包仍未取出；坏 UTF8/坏 JSON 被捕获后有效包继续处理；合法命令白名单与发现 index/回包去重保持现状 | 没有真实 socket、构造器、Params 或网络发布；生产接收循环未修复 |

角度字段单位来自被测 C：0.1 度/count、偏置 7200。加速度测试只使用偏置 1023 的原始整数及 [-350,200] 边界；原 Python 测试中的 0.01 m/s²/count 不是本轮已确认的物理标定。报文均为内存中的合成帧，bus 是本地索引，时间是合成微秒计数。

## 原测试失败与源码冲突

原 [test_neta.py](<../../opendbc_repo/opendbc/safety/tests/test_neta.py>) SHA 保持 `39dff29f3659bfec2419341af8ea6041d59015a0c31c0fe09a61446875cd34b1`。基线和候选均执行 `python -m unittest -v opendbc.safety.tests.test_neta`，均 exit 1：导入 common→CANPacker→Hyundai 时要求 `openpilot.common.params`，隔离源包没有该模块。完整 traceback 保留。没有 fake Params、弱化断言、删除测试、xfail 或把错误写成 skip/pass；原完整套件及继承测试未执行到断言的部分仍为 unknown。

为把静态矛盾与原断言联系起来，[补充显式方法回放](<../../opendbc_repo/opendbc/safety/tests/optimization/replay_original_assertions.py>) 只编译原类七个方法及 helper 的原始 AST，以独立 unittest.TestCase 执行，保留真正非零退出和原行号。实测 7 项中 6 项失败、1 项通过，退出码 1。它不包含 PandaSafetyTest 的继承项，也不能替代上面的完整套件；其结果在 JSON 和原回执中单列。

| 原测试要求 | 当前源码/现状测试 | 处理 |
| --- | --- | --- |
| test_controls_allowed_rises_with_accel 第 50 行先要求 false | neta_init 初始 true；该测试尚未到加速度发送就冲突 | 保留原断言；另测显式清 false 后的真实 helper 副作用 |
| test_zero_accel_keeps_controls_disallowed 第 58 行 false | 初始化已经 true，零加速度不清除它 | 保留矛盾 |
| test_193_is_never_transmitted 第 62 行 false | TX 表列有 bus0/64，hook 返回 true | 193 语义等待独立需求确认 |
| test_fwd_hook 第 72 行要求若干未列地址不转发 | 默认源码 bus0 对未列地址仍返回 2 | 不擅选转发策略 |
| test_steer_without_controls_allowed_rejected 第 76 行先要求 false | 初始化 true；另行显式清 false 后现状 TX 仍允许 | 物理授权与返回传播待需求门裁决 |
| test_extreme_accel_rejected 第 90 行要求 false | helper 会报 violation，NETA hook 丢弃其返回值并继续 true | 不通过改限幅或改原断言取得绿色 |
| test_steer_allowed_after_engage | 当前对应发送路径可返回 true | 单用例通过不能升级为控制链安全通过 |
| TX_MSGS 只列 08E bus0 / 继承初始授权等约束 | 当前 TX 另有 bus2 08E、193 及 relay 项，初始化 true | 继承测试完整动态执行仍有导入阻断，不能虚报其通过 |

## 差异、验证与未决项

源码差异只有离线构建规则/入口和新增测试工具；[完整源码差异](<../../opendbc_repo/opendbc/safety/tests/optimization/evidence/source-changes.patch>) 包含新增文件，行尾归一仅用于可读的 review patch，原始 SHA 另外保存。[汇总生成器](<../../opendbc_repo/opendbc/safety/tests/optimization/summarize_native.py>) 对基线 archive 的输入逐字节比较候选及当前树，排除唯一获准修改的 SConscript；同时核对原有快照库的 t1 资产 SHA、实际重建 mtime 和全树 `git diff --check`。其他组的并发改动仍由各自任务及 integration 审阅，本组不据此认领其结果。

本轮没有修改生产授权、TX/RX/FWD、限幅、车型注册、报文协议、firmware、参数、发布清单或既有 tag/Release；未运行设备/车辆/刷写/部署、manager/pandad 或全仓 pytest。此组没有测量或声明业务逻辑 20 倍、整机 CPU/内存/磁盘/下载 10 倍达标；测试工具增量不会计成业务精简收益。

阻断项继续保留：实际固件/mode35/签名、真实总线与线束、物理驾驶员授权来源、0x193 的同车型同软件语义、RX 校验/新鲜度目标策略、原完整继承套件导入与执行、D05 生产修复的独立合同、Q8B/aarch64 与台架/车辆验证。它们阻断安全认证或上车结论；本轮仅可交给独立 verification/review 评估无生产行为变化的工具修复与现状证据。
