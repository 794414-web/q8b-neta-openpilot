# V-T3-001 资源采集器修复与新隔离复测

本轮只修复测量工具：合法空的无关 `/proc/self/status` 字段不再中断必要资源采样；必要字段缺失、空值或非法值与后台采样失败会使本次 worker 失败。业务源码、参数、模型和频率保持被审字节。最终验收仍交独立 t12 review；本报告不批准集成、发布或设备操作。

## 修复与回归

[真实采集器](<../../tools/optimization/benchmark.py>)增加 `parse_proc_status`，仅提取 `VmRSS`、`VmHWM` 和 `Threads`，核验数量、十进制数、单位、重复及缺失字段。无关的空 `Groups:`、其他空字段和未来字段不参与解析。内存单位仍为 Linux kB ×1024，显式内存0与缺失不同；Threads必须为正整数。`smaps_rollup` 无法读取或无Pss时的既定 `unknown` 语义保持。

采样线程独占样本/异常列表，主线程在 `join()` 后读取。任何后台异常保留为主线程 RuntimeError 的 cause，未终止线程或零样本也使测量无效；不会输出含资源结果的成功JSON。原CLI另记录每个worker的实际argv、cwd、exit和stderr，满足逐轮退出码取证。

[新增回归](<../../selfdrive/carrot/tests/test_runtime_proc_sample.py>)调用真实 `proc_sample`/`parse_proc_status`，只替换文件读取输入；覆盖正常字段、空Groups/其他空字段、必要字段缺失/空/非法/重复、错误单位、负数、线程0、状态读取失败和PSS unknown。负例在新解释器执行实际worker与实际采样线程，仅令后台线程读取到非法VmRSS，而主线程最终样本本可成功，要求退出非0、完整cause可见且无有效资源JSON。Linux隔离中的live测试直接读真实/proc并核对uid/gid65534及空补充组。

本机Windows命令 `python -m unittest discover -s selfdrive/carrot/tests -p 'test_*.py'` 最终执行为24 tests、13.282s、exit0，只有live Linux/proc测试skip1；隔离Linux已全部执行，无skip。首轮新测试失败的原因是测试适配使用Windows反斜杠路径且未提供/proc/cpuinfo、meminfo，修正只涉及测试边界，真实生产采集器未引入fake资源。

## 复测与身份

[隔离入口](<../../tools/optimization/run_runtime_repair.py>)创建全新Linux clone，再复制被审候选源码和测量/回归工具，不复制任何旧原始样本或旧结果到可写目的地。与t5使用相同mount/network/PID namespace、chroot、只读/usr、私有HOME/cwd/tmp/参数/日志/缓存和dev/shm，`setgroups([])` 后降权uid/gid65534。只存在null/zero/random/urandom节点和私有shm，无sys/data/mnt/root透传；隔离网络未启用loopback。

新副本内直接执行修后原命令：

```bash
python3 tools/optimization/benchmark.py --baseline-ref 339dc5db481594ba7e08dede8b62255c0f727ffc --candidate-root . --output docs/optimization/runtime-results.json
```

入口没有替换 `benchmark.proc_sample` 或 `benchmark.worker`。精确baseline、候选五个被测模块、seed339输入SHA `d47abc4b5659a50f90879bc30773dac9d9bed354e1c98d76aedd84d9ef31153c`、30对A-B/B-A、每指标每侧每轮10080事件、每函数1000次预热保持。新运行只写[repair证据目录](<../../tools/optimization/evidence/repair-round-2b/identity.json>)；任何已存在输出目录立即拒绝覆盖。

修后原CLI复测已完成：[原CLI实际回执](<../../tools/optimization/evidence/repair-round-2b/linux/benchmark-command.json>)为exit0、108.095s、60轮、stderr空；[namespace实际回执](<../../tools/optimization/evidence/repair-round-2b/namespace-command.json>)与[外层核验](<../../tools/optimization/evidence/repair-round-2b/verification-command.json>)均exit0。外层job `bash-55f140c45367404a` 已collect，exit0。[Linux全部回归](<../../tools/optimization/evidence/repair-round-2b/linux/regression-command.json>)为24 tests、12.612s、OK，无skip；uid/gid65534、`groups=[]`、实际空白Groups、挂载与设备见[隔离原记录](<../../tools/optimization/evidence/repair-round-2b/linux/isolation.json>)。

新工具SHA-256为：benchmark `90da0f9f0e830bfa80e4fddd52cd1e7c420d7e99732a80ed95d8ff2aeffae203`；runner `7090699ce6d473429a56de065505f96e4402d6eaf3544b1cdbb22da189a97f84`；新增回归 `ad84664d50c9477f84edfabe543aba793b1914d79b99969006d7a314eb70e7bf`。未改harness SHA `199b8c02894b7765fbf667944564075d44d6ee66ee88d5b36b47a2b9eba6874c`；完整源码与工具SHA见[身份](<../../tools/optimization/evidence/repair-round-2b/identity.json>)。实测后逐项重哈希当前工具/输入，与该身份一致；五个生产源码A/B集合与被审原数据完全相同。

[新机器结果](<../../tools/optimization/evidence/repair-round-2b/linux/runtime-results.json>)保留每worker的exit0/stderr空、真实资源样本、环境、功能输出SHA和全部指标；[全量校验](<../../tools/optimization/evidence/repair-round-2b/linux/validation.json>)确认60份原时延SHA、9指标×每份10080事件、每指标每侧302400条、accepted=processed、failed=dropped=0、行为前后相同。另一次只读重算60份压缩数组的SHA/长度/nearest-rank P95/P99均exit0。没有筛除慢轮或合并其他批次。

原JSON的 `raw_latency_artifact.path` 与manifest内result路径保留新clone的相对路径，没有改写实测JSON。复制后解析方法为以basename映射到[新原时延目录的manifest](<../../tools/optimization/evidence/repair-round-2b/linux/artifacts/manifest.json>)所在目录；原source副本路径在身份中保留。由此保留复制前结果字节/SHA，避免误指宿主旧candidate目录。

| 局部micro负载 | 基线/候选CPU s（每10080事件中位数） | CPU B/A配对中位数 [95% CI] | 基线/候选P95 ns | 基线/候选P99 ns | 基线/候选吞吐 event/s |
| --- | ---: | --- | ---: | ---: | ---: |
| timer_empty | 0.00162295 / 0.00162385 | 1.0027 [0.9861,1.0230] | 100 / 100 | 100 / 100 | 6234946 / 6235714 |
| row_0 | 0.00294170 / 0.00314240 | 1.0478 [0.9869,1.1097] | 200 / 200 | 200 / 200 | 3460312 / 3392127 |
| row_16 | 0.04689675 / 0.03308520 | 0.7041 [0.6976,0.7076] | 4600 / 3200 | 6500 / 4400 | 215217 / 305369 |
| row_256 | 0.34635735 / 0.28123615 | 0.8084 [0.8012,0.8182] | 40950 / 28850 | 58050 / 45250 | 29117 / 35804 |
| radar_side_256 | 0.64713680 / 0.61139030 | 0.9543 [0.9391,0.9748] | 77950 / 75349.5 | 118899.5 / 111800 | 15591 / 16494 |
| app_command | 0.00715695 / 0.00708905 | 0.9894 [0.9735,1.0023] | 600 / 600 | 700 / 700 | 1409479 / 1426597 |
| app_json | 0.06370735 / 0.06421645 | 1.0035 [0.9961,1.0134] | 6300 / 6300 | 11100 / 12000 | 158263 / 157409 |
| navigation_tbt | 0.02395035 / 0.02399980 | 1.0052 [0.9963,1.0104] | 2300 / 2300 | 3150 / 3000 | 421057 / 420737 |
| cfif_normalize | 0.00808200 / 0.00805070 | 0.9952 [0.9887,1.0028] | 700 / 700 | 1000 / 900 | 1247150 / 1252115 |

配对bootstrap沿用seed339、10000次，CI是进程CPU原值B/A；P95/P99列为30轮各自分位值的中位数。row16/256与完整单侧检测再次支持原局部算法收益，未改函数不认领优化。row0区间跨1，时延分位相同，未能认定收益或退化；全部样本保留，不以它的微小绝对值隐藏不确定性。

按每轮扣除同轮timer_empty后的CPU另列如下，原值和原始空循环均未删；扣除值只是一种harness开销估计，不是新配对置信区间。

| 局部负载 | 基线/候选扣空CPU s中位数 | 配对扣空B/A中位数 |
| --- | ---: | ---: |
| row_0 | 0.00131990 / 0.00151390 | 1.1313 |
| row_16 | 0.04521885 / 0.03141460 | 0.6934 |
| row_256 | 0.34471015 / 0.27965200 | 0.8074 |
| radar_side_256 | 0.64551035 / 0.60976735 | 0.9543 |
| app_command | 0.00555620 / 0.00542995 | 0.9923 |
| app_json | 0.06208825 / 0.06259490 | 1.0031 |
| navigation_tbt | 0.02230550 / 0.02235735 | 1.0068 |
| cfif_normalize | 0.00642910 / 0.00642285 | 0.9974 |

真实资源共695个周期样本，每worker10至13个；RSS周期100ms，PSS每10个RSS样本一次，实测最大间隔0.157840s。按每worker的周期样本中位数再跨30轮取中位数：RSS基线42217472B、候选42229760B，配对B/A=1.00078；PSS基线33287680B、候选33350656B，B/A=1.00049。最终采样的VmHWM中位数基线42344448B、候选42356736B。最大线程两侧均2，结束后均1。RSS/PSS/线程基本不变，没有10倍下降；资源变化不能归因于本次采样器修复或跨批比较。

## 三条正式verify

1. `cd q8b_publish_20261211/repo && python -m unittest discover -s selfdrive/carrot/tests -p 'test_*.py'`：Windows最终执行24 tests、13.282s、OK、skip1，exit0；隔离Linux为24 tests、12.612s、OK、无skip，exit0。
2. `wsl.exe -d Ubuntu-24.04 --exec python3 '/mnt/e/Downloads/OP (1)/q8b_publish_20261211/repo/tools/optimization/run_runtime_repair.py' --source '/mnt/e/Downloads/OP (1)/q8b_publish_20261211/repo' --out '/mnt/e/Downloads/OP (1)/q8b_publish_20261211/repo/tools/optimization/evidence/repair-round-2b'`：真实执行并collect，exit0；内部是修后原CLI30对，不是t5替身。
3. `git -C q8b_publish_20261211/repo diff --check`：已真实执行，exit0、无输出；无业务修改或旧证据覆盖。

历史4484个路径的前后清单完全相同，集合SHA `663e7da4406e83cc1e8d1f8ec3ff02d1bc1441ff10ce8b014c1ebf2a9e8272d2`；其中包含已失败round-2全部7文件。旧工具20951字节从base64解码后重哈希精确等于被审SHA。单次只读核验脚本首次用Windows默认GBK解码含非ASCII路径的清单失败，改显式UTF-8后exit0；该失败没有写入任何结果或重跑测量。

本轮工具增加计入测量/测试源码成本；新clone仅携带执行所需新增工具，它的静态小计不能取代全工作树全源码盘点，也不用于声称有效业务逻辑减少。固定业务/目标分母仍使用t1冻结值。

## 历史保留与启动失败

[保留前清单](<../../tools/optimization/evidence/repair-round-2b/preservation-before.json>)与[保留后清单](<../../tools/optimization/evidence/repair-round-2b/preservation-after.json>)涵盖旧t3改前30轮、旧A/B60轮、t5独立60轮、原失败日志、既有需求/报告、Git跟踪文件、122资产和30初始untracked。被授权修改的benchmark单独保存原始完整字节base64，原路径/字节数/SHA `5698d9a526a6512adb1f02ecba0f5a008926a1fd5d1c54d37a86d99cfbbc972c`，解码逐字节重哈希确认；旧报告工具hash不回写。

启动首试完整记录如下；该次尚未到namespace、clone或测量阶段，未写出任何证据文件，只有空输出目录。以glob确认空目录后仅用rmdir移除，随后改用Git NUL分隔路径，未改全局core.quotePath或重命名文件。job `bash-fe4ccfd027bc4acd` 已collect，exit1；新复测job独立，不覆盖任何已产生样本。

```text
argv: wsl.exe -d Ubuntu-24.04 --exec python3 '/mnt/e/Downloads/OP (1)/q8b_publish_20261211/repo/tools/optimization/run_runtime_repair.py' --source '/mnt/e/Downloads/OP (1)/q8b_publish_20261211/repo' --out '/mnt/e/Downloads/OP (1)/q8b_publish_20261211/repo/tools/optimization/evidence/repair-round-2'
exit: 1
stdout: (empty)
stderr:
Traceback (most recent call last):
  File "/mnt/e/Downloads/OP (1)/q8b_publish_20261211/repo/tools/optimization/run_runtime_repair.py", line 326, in <module>
    raise SystemExit(main())
                     ^^^^^^
  File "/mnt/e/Downloads/OP (1)/q8b_publish_20261211/repo/tools/optimization/run_runtime_repair.py", line 305, in main
    scratch, source, before = prepare(original, out)
                              ^^^^^^^^^^^^^^^^^^^^^^
  File "/mnt/e/Downloads/OP (1)/q8b_publish_20261211/repo/tools/optimization/run_runtime_repair.py", line 133, in prepare
    before = rows_for(original, names)
             ^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/mnt/e/Downloads/OP (1)/q8b_publish_20261211/repo/tools/optimization/run_runtime_repair.py", line 86, in rows_for
    raise RuntimeError(f"preserved file missing: {name}")
RuntimeError: preserved file missing: "apps/\354\231\270\353\266\200\353\204\244\353\271\204\354\202\254\354\232\251\354\213\234.txt"
```

第二次启动（job `bash-8aa311c8d5dc47c1`，已collect，exit1）已完成clone与真实namespace，但在回归门停止，未调用A/B。24项测试中23项通过，live Linux测试错误地只接受字面量 `Groups:\\t\\n`，实际/proc为 `Groups:\\t \\n`。真实proc_sample在该测试中已正常返回正的RSS/HWM/Threads；失败是测试空白断言过窄，已改为Groups冒号后的值 `strip()==''`，仍要求uid/gid65534和 `os.getgroups()==[]`。[完整失败回执](<../../tools/optimization/evidence/repair-round-2/linux/regression-command.json>)和[namespace非零回执](<../../tools/optimization/evidence/repair-round-2/namespace-command.json>)保持字节不变，[该轮前后保留比对](<../../tools/optimization/evidence/repair-round-2/preservation-after.json>)为true。后续修后原CLI重跑写全新repair-round-2b，纳入这一失败目录的全量SHA，拒绝覆盖任何已有目录。

## 数据分期与目标边界

旧环境下t3的30对有效结果保留其局部适用范围；t5的原工具空Groups实际exit1仍保留；t5独立采样器的60轮属于补充；本次修后原工具在同隔离条件的结果单列，不跨批混算倍率，也不以补充采样替代原门。

本轮仍是local synthetic micro：不是正式60秒预热/7×1200秒paced，也不是W5、真实服务/车辆、aarch64安装或安全认证。RSS/PSS包含解释器、fixture、harness和时延数组，VmHWM是单进程lifetime峰；采样线程计入CPU和线程。温度、频率、governor、背景负载、cgroup/进程树峰未知。全语言业务量及全局CPU/内存1/10仍unknown，Python结构代理未到1/20；保留模型333265287B超过固定payload745828214B/10，固定逻辑磁盘1/10在该约束下不可达。安装磁盘与端到端冷下载1/10仍unknown。原队列、非法首包生命周期和W3写入残余保持原报告结论。
