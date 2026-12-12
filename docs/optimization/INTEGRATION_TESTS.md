# 候选集成验收口径

本文件描述稳定候选提交所适用的命令和真实结果来源。完整测试范围不受AgentTeams 200路径快照上限代替；系统工具警告单独保留。

1. 旧`release_support/verify.py --source-only`仍真实exit1：当前11份获审/获授权文件相对旧manifest变更，加Windows23链接占位。`legacy-check`外层exit0只确认这种预期失败已原样保存，绝不称原检查通过。
2. 本次Windows CPython3.12三组原回归：runtime/采样24 tests、exit0、skip1（live Linux/proc）；模型8、exit0；入口/诊断/隐私19、exit0。外部tests.json保留完整stdout/stderr与耗时。
3. 新`isolated-tests`使用当前稳定提交git archive，复制既有私有测试依赖至新目录并只读挂载，mount/net/PID namespace、chroot、uid/gid65534、groups=[]、私有HOME/参数/日志/缓存，仅null/zero/random/urandom/shm，无sys/data/mnt/root。内部三组回归、独立5测试、Bash语法分别留实际退出；fresh C编译后核对并实际加载libsafety，再执行13现状、原完整test_neta、原七显式方法。
4. 原完整测试的本次实际导入/断言结果单列于isolated-tests-round3.json，不强行锁定历史稀疏源码树的导入末尾。原七方法仍按原断言执行，应6fail/1pass、exit1；13现状通过不代替安全通过。旧t2/t5失败字节完全保留。首次isolated-tests.json在内部参数默认路径求值时exit1，未构建或加载库；首包build-a在gzip未导入时exit1，零字节文件不删除或复用。first-attempt-checks.json记录错误与产物。第二轮isolated-tests-final.json的新库/13现状/三组测试通过，但5项独立测试写/work/output缺父目录而exit1；final-build-a/b写build回执时HEAD tree参数在宿主解析失败exit1，两个完整包及second-attempt-checks.json保留。第三轮在降权前准备私有/work/output，保存5项原observations，用新commit和新输出执行。
5. candidate-manifest只列候选清单，旧files/assets/source-identity/validation/publication-changes一字节不动。source-only允许资产暂缺；full要求全部122资产和无断链。解包必须Linux真实symlink/mode；宿主Windows占位只可用于工作树保全，不可用于Linux安装通过。
6. round4-build-a/b从同一修正后稳定commit构建，先确认Git source_commit/tree且native隔离完整成功，再拒绝覆盖已有目录构建，同类tar.gz SHA相同；普通Git源码清单严格使用0644/0755，历史release inventory的差异设备mode仅记为`observed_original_mode`，122资产mode保持原记录，23个symlink保留Git link text。source布局在native前先真实运行`verify_candidate.py --source-only`并把argv/退出/stdout/stderr写入同一isolated-tests-round4.json；失败禁止打包。archives用显式`--build-a/--build-b`指定它们，archive-check逐项保存实际lstat类型/模式、symlink原始readlink文本（含尾斜杠）与预期对照，保留全Git blobs/modes比对、每个解包文件的SHA及全新适用离线回归。`archives --verify-only source-only|full`对已记录临时树真实重跑验证；缺树则失败，不能静默重建。
7. 全量保全门核对t12的4568原条目和报告、25需求、122资产、30起始untracked。五份授权文档/CI保存原字节和diff，其余旧项不变；原NETA生产控制、安全策略与test_neta仍SHA等于baseline。Git显式逐路径stage源码/测试/证据，不stage122个资产。30个用户untracked资产属于这些122项，保留文件状态但全包按原SHA纳入。

集成时完整staged tree的默认`git diff --cached --check`实际exit2：628,403条CRLF末尾空白诊断，主要在冻结raw样本/证据；`.gitattributes`对所有路径设`-text`，这些字节正是要保留的原始证据。用一次性的`git -c core.whitespace=cr-at-eol diff --cached --check`区分后仍有17处历史尾随空白，分别只在DIAGNOSIS.md、feature-review.md、requirements-identity-review.md、runtime-review.md、safety-review.md、t2 source-changes.patch和t3 p2-source.patch；均属冻结旧路径/报告，未改动。针对本次新增/授权修改文件的同设置复核另行记录。此诊断不能写成完整默认diff-check通过，也不据此去除或改写原报告/样本。

外部永久回执位于同级`optimization_output`，源码内候选manifest以内容而非自己的commit自引用。稳定提交、两次新包SHA/大小、临时目录位置、实跑退出、分支/草稿PR/Actions链接及原发布前后快照分别记在build.json、archive-check.json、isolated-tests-round4.json、publication.json、git-after.json；round3权限失败另存专用failure receipt，不覆盖其原文。
公开CI只做候选source-only/三组离线回归/Bash语法，fetch-depth:0并先核基线commit存在，确保真实AST基线对照有Git blobs；没有旧tag下载或aarch64/native/模型/车辆结果认领。完整本地包和隔离native门另有外部receipt。

系统追溯限制：t5/t6/t8旧全局绑定stale未修改；t1/t10没有工具原生artifact identity；t10复核冻结内容匹配，但旧t2/t3正式合同快照落后导致其meta模式exit1；当前平台workspace audit stopped at200-path cap，部分后段原样本/runner显示not in current snapshot。t12完整外部4568项SHA与集成全manifest是事实证据，不能写成平台Delivery gate全绿。不删样本、不移动证据、不缩审核集合、不改团队内部状态/插件配置来规避。

本候选未执行fresh aarch64安装、真实GPU/native模型推理、manager、Panda/CAN、相机、参数/固件操作、台架或道路动态试验。全局20倍/10倍与未知项按[交付说明](<INTEGRATION.md>)原阈值报告。
