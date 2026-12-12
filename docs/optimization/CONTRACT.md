# 功能、安全与兼容行为契约 v1

适用 SHA：`339dc5db481594ba7e08dede8b62255c0f727ffc`。本阶段仅定义可实现、可观察、可复测的范围，生产代码未变。状态分四轴：**实现**（源码有路径）、**缺实现/缺陷**（明确承诺缺失或见证不满足）、**验证**（执行过的具体层级）、**未知**（缺数据/域语义）。功能存在不等于成功验证，历史设备局部导入不等于本轮车辆验收。

## 1. 必须保持的接口和范围

保留既有车型注册/导入、schema ordinal/类型、参数 key/类型/单位/默认/优先级、服务名/端口/消息格式、命令映射、模型/native字节、安装/预检入口和失败码。所有网络契约按当前支持字段和调用链刻画，不增加未知 App 必须配合的新字段，不改变物理授权或 CAN 策略。表驱动重构需要同输入同输出，不通过删除注释、安全检查、失败路径、车型或资产“精简”。

参数值、导航建议、模型输出、软件 `engaged`、Panda `controls_allowed` 与真实物理驾驶员授权分别记录，不能互相替代。`0x193`、`0x08E` 两总线、FWD、safety模式、车辆按键/刹车/油门语义和固件配套均保留已披露的未知；本轮不选一套车辆假设作为新实现。

## 2. 功能矩阵与有限输入/输出

| ID / 能力 | 实现与输入 → 可观察输出 | 验证/缺实现/未知 | 本轮必须保留的反例与边界 |
| --- | --- | --- | --- |
| NAV-1 导航/TBT/限速 | [CarrotServ.update](<../../selfdrive/carrot/carrot_serv.py#L1183>) 接收 carrotIndex、nRoadLimitSpeed、nSdi*、nTBTDist/TurnType/Next、道路文本/roadcate；[TBT映射](<../../selfdrive/carrot/carrot_serv.py#L337>) → navType/modifier、xTurnInfo、距离及 carrotMan/navInstructionCarrot | 源码已实现；发布只验证schema，不是导航行为/路线准确率；本轮未运行完整服务。外部App实际字段域/单位的全面协议证明unknown | 未知turn type映射invalid/-1；保持所有已知表项及120→115等现存处理，不擅改道路限速语义；路口/匝道能力不由字段存在推出 |
| APP-1 发现与回推 | [Amap发现](<../../selfdrive/carrot/amap_navi.py#L677>) 4210 UDP JSON getinfo/index/ip/port → 回显index、设备描述和端口7706；[状态回推](<../../selfdrive/carrot/amap_navi.py#L1750>) navi/overtake客户端→7705；心跳报port与推送端口不同 | 已实现、未本轮网络验证；同/跨网段双目标回包有现存路径，实际App互操作unknown；未声明公网身份认证 | 固定保留源/声称地址选择、getinfo应答键、7705去重发送、启动0.0.0.0回退；不把客户端getinfo当物理授权；非法顶层JSON不能被当有效命令 |
| APP-2 变道请求 | [命令解析](<../../selfdrive/carrot/amap_navi.py#L1116>) TURN/OVERTAKE/LANECHANGE+arg+index，经[桥](<../../selfdrive/carrot/carrot_man.py#L245>)→carrotServ.carrotCmdIndex/Cmd/Arg→[DesireHelper](<../../selfdrive/controls/lib/desire_helper.py#L146>)意图 | 映射已实现；合成AST摘录已执行；整条消息/车辆执行unknown。乱序、重连epoch、多客户端序号契约unknown | TURN→LANECHANGE；LEFT_TURN/RIGHT_TURN归一；普通TURN的KEEP/空方向不更新；OVERTAKE无明确RIGHT时先映成LEFT（不能误写为KEEP总被忽略）。心跳不更改命令索引；仅连续相同index不会被下游当新命令。旧index仍覆盖是现状，不能假称已防重放 |
| BSD-1 原车盲区 | [NETA CarState](<../../opendbc_repo/opendbc/car/neta/carstate.py#L410>) ADCS8 LCA左右WarnSt∈{1,2} → leftBlindspot/rightBlindspot，经状态、App/desire使用 | 源码已实现；车辆信号语义、频率/接线/可信状态均unknown；不采用其他CP树结果 | 原车位与外挂/模型信息分开；不能删除某通道以减耗；缺失/超时不能声称“道路无障碍” |
| BSD-2 外挂雷达/相机/车道 | [Amap输入/超时](<../../selfdrive/carrot/amap_navi.py#L1168>) resp/device/detect_side、左右blind/距离，4213 lane → [amapNavi位图](<../../selfdrive/carrot/amap_navi.py#L293>) / client status /四象限距离valid | 实现存在；schema历史往返通过，完整行为未验证；None/False/失效的物理含义仍须保留差异 | bit0雷达、bit1相机、bit2车身侧面、bit3实线、bit4前、bit5后；距离内部mm、输出round(mm/100)，必须与valid同看；消费者0x07/0x08不含bit4/5，不擅自拓宽 |
| BSD-3 雷达点/SR | [blindspot_radar](<../../selfdrive/carrot/blindspot_radar_lib.py#L1>) liveTracks.points(m,m/s)+8892 sr_data dynamic_objects → 左右bool/最近距离，5Hz回环4211 | 成排/包围盒算法已实现；没有当前真实误检漏检数据或传感器标定证明；SR typeclass不保证所有对象识别 | 左y正、右负，SR x偏移3.7m，类型4/5/6/7/9，独立Radar/SR开关；SR>0.6s失效并回退；参数0关闭语义保持；不凭默认车框宣称碰撞安全 |
| LIGHT-1 外挂/原车转向灯 | [blinker/control](<../../selfdrive/carrot/amap_navi.py#L1061>) left/stockleft/right/stockright/ctrl state→ext_blinker与blinker_ctrl状态，回推及意图 | 已实现，未硬件执行；外接拨杆/原车授权unknown | NONE=0/LEFT=1/RIGHT=2/BOTH=3常量保持；无更新、超时、未知字符串路径做刻画；不发送测试CAN |
| LIGHT-2 交通灯态接入/显示 | [DETECT处理](<../../selfdrive/carrot/carrot_serv.py#L238>) 从Carrot JSON carrotCmd/Arg进入color,x,y,confidence历史融合→trafficState=0/1/2/3；[App显示](<../../selfdrive/carrot/amap_navi.py#L338>)来自longitudinalPlan | 有灯态接入/状态机/界面字段；没有本仓库已验证视觉红绿灯检测准确率。amap命令白名单本身不接受DETECT；真正输入在另一条Carrot更新路径 | Red/Yellow、Green、Left turn处理和计时保持；不能将界面trafficState当新识别能力；停止/启动真实纵向行为需另授权与同版本数据 |
| MODEL-1 模型选择 | [get_model_paths](<../../selfdrive/modeld/modeld.py#L64>) Params modelid(bytes/str/int/None)→四文件路径，-1/default及0..8目录；缺任一文件回默认 | resolver已实现；[main局部赋值](<../../selfdrive/modeld/modeld.py#L289>)与[ModelState全局读取](<../../selfdrive/modeld/modeld.py#L208>)不一致；绑定摘录已复现，真实加载/模型输出unknown | 四文件必须同一选择原子传递；每个id/非法/空/越界、缺任一文件都测；默认模型不改，所有原资产保留。不运行pickle证明路径；不承诺DSP或所有模型性能 |
| CFG-1 8889参数/App页面 | [cfif](<../../selfdrive/carrot/cfif.py#L1>) GET旧API、POST新API、CONFIG_DEFS枚举/范围、CFIF_PARAM_DIR → 页面/JSON和参数文本 | 已实现；原发布并非全接口渗透测试。本轮未开HTTP服务器；新旧接口完全行为需characterization | key regex/白名单、值64、body32KiB、读256、HTML/CSP/nonce、POST Cookie+header CSRF保留；GET兼容有写入/电源副作用，不假称全接口CSRF/鉴权。单次请求当前仅处理第一个query键，不擅改为batch |
| CFG-2 参数读取一致性 | [UnifiedParams](<../../selfdrive/carrot/config.py#L185>) registered Params→未注册直读→nav默认；[雷达读取](<../../selfdrive/carrot/blindspot_radar_lib.py#L107>)另有硬编码home路径 | 多路径实现，临时CFIF目录与消费者不统一；隔离性未验证。不能仅设置CFIF_PARAM_DIR就承诺全服务隔离 | 保留现有生产优先级；新离线测试需fake Params/文件adapter，生产路径统一变更需显式契约和回归 |
| DIST-1 预检/下载 | [verify](<../../release_support/verify.py#L21>)清单→hash/size/link/语法/env JSON和0/1；[fetch_assets](<../../release_support/fetch_assets.py#L23>)同tag archive→122 staged校验再写目标 | 哈希本轮122通过；Windows全预检失败仅链接占位；资产下载/解压本轮未运行 | 普通ZIP无资产；保留归档/成员hash、成员白名单、绝对/..路径/重复/link拒绝、全部校验在覆盖前、显式replace；完整包不等于OS/venv |
| DIST-2 安装/手动启动 | [setup](<../../setup_python.sh#L18>)→本地3.12 venv+141外部精确pins+pip check；[run](<../../run_q8b.sh#L21>)默认→verify --environment，--start→检查再exec manager | 本轮bash -n通过；安装、--start均未执行；fresh venv历史失败/unknown | 参数数组、不eval；camera CLI需--start；CPython/venv/不同相机/权限/flock/进程/8889检查保留；默认绝不启动manager；不把DISABLE_MICD当已生效门控 |
| SAFETY-1 控制/固件链 | [process_config](<../../system/manager/process_config.py#L92>)→manager→pandad/card/controlsd→车型controller→Panda hooks | 源码存在；native safety历史编译失败；模型/进程稳定性/firmware身份unknown；0x193源码与测试冲突 | 禁止本轮跑manager/pandad/flash/CAN；固件签名、mode35、schema、总线、控制策略不能互换或迁移PASS；不把软件状态升级为物理授权 |

## 3. 命令顺序、时间与失败策略冻结

1. 安装路线必须是精确源码身份→source-only文件检查→同tag资产验证（或完整包）→独立3.12环境→environment检查。预检只证明文件/ABI前提；任何必要检查失败都停止该路线，不能靠改manifest通过。安装本身不是自动启动授权。
2. 默认运行入口只执行 verifier。`--start` 还会进入manager/pandad，可刷写/收发CAN；本轮禁止。旧[launch链](<../../launch_chffrplus.sh#L1>)有安装、权限、/data写入、构建和AGNOS升级副作用，本轮不调用。
3. 4211数据路径顺序为 blinker→command→control→sensors；后续局部步骤异常可能留下前面状态更新，现状不等同事务。7705命令路径只处理白名单，不登记sensor客户端。优化不得重排成心跳重新激发上一条命令。
4. `index`现状是一个共享标量，桥以不等判断新命令，不是严格递增/带epoch。缺或不可解析index在当前实现合成last+1；它与多客户端/重连的安全策略尚未确定。有限本轮只保留和刻画这些行为，跨epoch防重放改动需补协议事实并修订需求。
5. 现存时间边界：[SR](<../../selfdrive/carrot/blindspot_radar_lib.py#L392>)默认 age>0.6s作废（monotonic）；[雷达距离](<../../selfdrive/carrot/amap_navi.py#L1633>)>1s置None，[相机/盲区](<../../selfdrive/carrot/amap_navi.py#L1618>)>2s置False，[客户清理](<../../selfdrive/carrot/amap_navi.py#L1679>)last_seen<1s存活且0.2s扫描（wall time）；[lane](<../../selfdrive/carrot/amap_navi.py#L915>)连续socket 3s超时清两侧并lineValid=false。lane的无效数据若持续到达可推迟socket超时，这是现状，不能登记为“3s无有效帧必失效”。ctrl blinker >2s检查在后续packet处理内触发，静默期间不保证准点清除。全部测 t−ε/t/t+ε，不能把调用周期当实际新鲜度保证。
6. 转速/距离输入None与0不同；[RadarSpeedEstimator](<../../selfdrive/carrot/amap_navi.py#L29>)首帧None，丢距<500ms保留速度、达到阈值重置，dt<=0保留上一速度。不能以“减少分支”合并失效与零值。
7. 现状软件失效策略经常为清False/返回None、旧状态保留或异常仅日志；这些都不证明物理安全。`amap_side_flags(None)`全False，lineValid=false只屏蔽实线bit3；[桥异常](<../../selfdrive/carrot/carrot_man.py#L284>)清部分盲区。是否应保守阻止/停用某功能是待车辆语义确认项，本轮不自行改成继续/停车/刹车。
8. **本轮只有S1构建工具/现状测试和已分配F/P项可实施；下述D05拒绝行为是目标提案，生产修改尚待正式合同分配。**网络/文件无效输入的拒绝不得产生新车辆命令或调用电源/系统命令；服务应可继续处理后续有效输入是边界目标。具体顶层类型/字段范围需先刻画当前行为，任何收紧合法协议域的改动回需求门。权限不足、磁盘满、短写、symlink等注入仅在临时目录/fake OS执行，失败必须可见、不得回显成功后留下坏参数。

## 4. 质量与未知项

消息名、序列化格式、HTTP状态/JSON键、旧GET兼容、模型回退、time边界、参数默认/范围和正常输出都需要前后同输入对比。纯映射/序列化要求精确等值；浮点模型/控制输出本轮不变；若未来需数值容差，必须先以同版输入定义误差与质量界限，unknown时不允许放宽质量。

待补：真实App版本和抓包协议、index重启/多源语义、bit4/5消费者预期、freshness失效的车辆级策略、Panda固件签名与实际safety映射、bus2错误原因、车型/刹车/ACC授权语义、模型真实加载及输出质量、Q8B全链稳定性。公开材料不含这些证据，本轮不从工作区记忆迁移结论。

需求门只冻结可安全离线处理的缺陷、测试与测量范围；功能拉满在本轮被落实为上表逐项输入/输出和可验证边界，不扩展为新车型、DSP、红绿灯识别准确率或道路自动驾驶承诺。
