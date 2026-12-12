# NETA 离线现状诊断（不是车辆安全认证）

本目录只刻画 `339dc5db481594ba7e08dede8b62255c0f727ffc` 与当前候选的实际行为。NETA 授权、TX/RX/FWD、限幅、车型、固件、原始测试均不在修改范围。通过现状测试只表示复现了现状，不能声明策略正确或可上车。

## 复现条件

需要可创建 mount/network/PID namespace 和 chroot 的独立 Linux 实验环境；本次使用 WSL Ubuntu 24.04 x86_64、CPython 3.12.3、GCC 13.3。父进程需要本机 namespace/mount 权限；测试子进程降权为 uid/gid 65534，`/usr` 只读，只有 `null/zero/random/urandom`，没有 `/sys`、`/data`、`/mnt`、生产参数目录及外部网络。不会实例化 Panda、运行 manager/pandad、打开 CAN 或执行刷写。未在 Q8B/aarch64 或车辆上运行。

在 Linux 中运行以下命令，替换 `REPO` 为仓库绝对路径，`DEPS` 为新建的专用依赖目录。`--prepare-deps` 只用于独立下载准备阶段，写入 DEPS，不写系统 Python 或既有 venv；准备完成后所有构建、导入和测试在断网 namespace 内运行。当前外部基础环境已有 cffi 2.1.1、numpy 2.5.4、pycapnp；实际完整版本记录在 native.json。

```bash
REPO=/absolute/path/to/repo
DEPS=/var/tmp/neta-private-test-deps
RUNNER="$REPO/opendbc_repo/opendbc/safety/tests/optimization/run_native_diagnosis.py"
python3 "$RUNNER" --source "$REPO" --label baseline --deps "$DEPS" --prepare-deps
python3 "$RUNNER" --source "$REPO" --label candidate --deps "$DEPS"
```

`/var/tmp` 用于跨 WSL 停止保留隔离副本；本次 `/tmp` 曾随 WSL 重启消失，首次失败记录仍保存。脚本会为每次执行新建目录，不覆盖既有工作树或旧 `.so`。没有自动清理原始证据。新结果写入 evidence/baseline 或 evidence/candidate；重复执行会保留 previous-* 记录。

原生重建命令是 `python -m scons -B opendbc/safety/tests/libsafety/libsafety.so`。Linux 的 SCons 实际模块名为 `SCons`，且原生 SCons 不支持 make 风格的 `-B`。测试目录新增的小写适配器将 `-B` 映射为对象和共享库两个节点的 `AlwaysBuild`，其余 argv 交给标准 main；需要将 libsafety 目录和 SCons 依赖目录置于 PYTHONPATH，runner 已设置。原 SConscript 另存在未注册 coverage 选项的解析错误；候选仅补默认 false 的注册，并保留父构建已注册的值。默认编译器选项不变。基线的原命令失败完整保留，未改基线 C/头文件，另按原 SConscript 的相同 flags 直接 gcc 编译/链接取得源码匹配的参照产物。

## 结果边界

- `test_neta_characterization.py`：本次新构建的、未经插桩的 libsafety，以及独立 observer 副本。observer 原样 include 生产 NETA 头文件，只将两个 helper 调用名接到计数/返回值观察函数；观察函数继续执行真实 helper 并原样返回，不是 firmware。测试比较两份库在同一输入下的输出及状态。
- 角度单位来自本版 C：0.1 度/count、bias 7200；加速度只使用偏移 1023 的原始整数和本版 [-350, 200] 检查边界。原测试的 0.01 m/s²/count 没有在本轮物理标定，不能据此认定真实加速度。bus 是本地 harness 索引，不认证线束。2,000,001 µs 是合成计时器，RX 表为空时的现状不等于有消息新鲜度保护。
- `test_receive_characterization.py`：只编译本版 Amap 两个接收方法的原始 AST；socket、时间及容器均为 fake。非对象 JSON 导致 AttributeError 且后续有效包未处理，是当前缺陷的证据；坏 UTF8/坏 JSON 后有效包仍处理。没有打开真实 socket 或调用服务构造器。
- 原 `python -m unittest -v opendbc.safety.tests.test_neta` 始终单独运行，保留真实失败。当前最先阻断于 CANPacker → Hyundai → openpilot.common.params 导入依赖；未借 fake Params 声称原套件通过。
- `replay_original_assertions.py` 额外执行原类七个显式方法的原始 AST，保留真实非零退出码和原始断言，不带 PandaSafetyTest 继承项。它用于把源码/测试冲突逐项动态化，不能替代上条原始套件。两者在报告中分开。

每次编译前确保 `.so` 和对象不存在，再执行构建。候选额外在已有产物上连续 `-B`，记录实际 compile/link stdout、mtime 和 SHA，证明不是复用旧库。测试的 manifest 检查绑定加载路径和本次构建 SHA；脱离 runner 使用旧快照库不能生成可接受结果。

这些仍是阻断项：物理驾驶员授权来源、0x193 同车型同固件真实语义、总线/线束身份、mode35 与实际板端固件、RX 新鲜度/校验策略、继承测试的完整原生执行、真实车辆响应。必须由独立需求确认和后续验证解决。
