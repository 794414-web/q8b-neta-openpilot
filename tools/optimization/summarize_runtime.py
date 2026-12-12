#!/usr/bin/env python3
"""Validate raw A/B samples and write a report without selecting favorable runs."""
from __future__ import annotations

import gzip
import json
from pathlib import Path
import random
import statistics
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from runtime_harness import sha256


def median_ci(values):
  rng = random.Random(339)
  samples = sorted(statistics.median(rng.choices(values, k=len(values))) for _ in range(10000))
  return {'median': statistics.median(values), 'min': min(values), 'max': max(values),
          'paired_bootstrap_95_ci': [samples[249], samples[9749]]}


def main():
  root = HERE.parents[1]
  path = root / 'docs/optimization/runtime-results.json'
  result = json.loads(path.read_text(encoding='utf-8'))
  runs = result['runs']
  if len(runs) != 60 or result['mode'] != 'micro':
    raise AssertionError('expected all 30 paired micro runs')
  count = result['event_count_per_metric_per_round']
  for run in runs:
    artifact = root / run['raw_latency_artifact']['path']
    if sha256(artifact.read_bytes()) != run['raw_latency_artifact']['sha256']:
      raise AssertionError(f'raw hash changed: {artifact}')
    with gzip.open(artifact, 'rt', encoding='utf-8') as stream:
      raw = json.load(stream)
    for name, values in raw.items():
      if len(values) != count or run['workloads'][name]['processed'] != count:
        raise AssertionError('missing latency/event samples')
      if run['workloads'][name]['dropped'] or run['workloads'][name]['failed']:
        raise AssertionError('not a successful comparable run')
  grouped = {side: [run for run in runs if run['side'] == side] for side in ('baseline', 'candidate')}
  def proc_values(run):
    samples = run['resource_samples']
    numeric = lambda name: [sample[name] for sample in samples if isinstance(sample[name], (int, float))]
    return {'rss_median_bytes': statistics.median(numeric('rss_bytes')), 'rss_peak_sampled_bytes': max(numeric('rss_bytes')),
            'pss_median_bytes': statistics.median(numeric('pss_bytes')), 'hwm_bytes': run['final_process']['hwm_bytes'],
            'threads_max': max(numeric('threads')), 'threads_after': run['residual_threads']}
  procs = {side: [proc_values(run) for run in values] for side, values in grouped.items()}
  memory = {}
  for name in procs['baseline'][0]:
    a, b = [run[name] for run in procs['baseline']], [run[name] for run in procs['candidate']]
    memory[name] = {'baseline_median': statistics.median(a), 'candidate_median': statistics.median(b),
                    'B_over_A': median_ci([candidate / baseline for baseline, candidate in zip(a, b)])}
  result['validated_summary'] = {'raw_files_checked': len(runs), 'samples_per_metric_per_side': 30 * count,
                                 'memory_single_worker_including_harness': memory, 'workloads': {}}
  for name in runs[0]['workloads']:
    if name == 'timer_empty':
      continue
    metrics = {}
    for side, data in grouped.items():
      metrics[side] = {
        'cpu_seconds_median': statistics.median(run['workloads'][name]['cpu_seconds'] for run in data),
        'cpu_seconds_minus_empty_median': statistics.median(max(0.0, run['workloads'][name]['cpu_seconds'] - run['workloads']['timer_empty']['cpu_seconds']) for run in data),
        'p95_ns_median': statistics.median(run['workloads'][name]['latency_ns']['p95'] for run in data),
        'p99_ns_median': statistics.median(run['workloads'][name]['latency_ns']['p99'] for run in data),
        'throughput_median': statistics.median(run['workloads'][name]['throughput_events_per_second'] for run in data)}
    metrics['cpu_ratio_B_over_A'] = result['comparison']['summary'][name]
    metrics['p95_ratio_B_over_A'] = median_ci([b['workloads'][name]['latency_ns']['p95'] / a['workloads'][name]['latency_ns']['p95'] for a, b in zip(grouped['baseline'], grouped['candidate'])])
    metrics['p99_ratio_B_over_A'] = median_ci([b['workloads'][name]['latency_ns']['p99'] / a['workloads'][name]['latency_ns']['p99'] for a, b in zip(grouped['baseline'], grouped['candidate'])])
    result['validated_summary']['workloads'][name] = metrics
  result['validation'] = {'raw_latency_hashes_and_counts': True, 'source_current_matches_measured': {},
                          'tests_sha256': sha256((root / 'selfdrive/carrot/tests/test_runtime_characterization.py').read_bytes())}
  for name, digest in result['source_hashes']['candidate'].items():
    match = sha256((root / name).read_bytes()) == digest
    result['validation']['source_current_matches_measured'][name] = match
    if not match:
      raise AssertionError(f'production source changed since measurement: {name}')
  load = json.loads((HERE / 'evidence/load-candidate.json').read_text(encoding='utf-8'))
  if not load['baseline_equal']:
    raise AssertionError('scheduled replay differs')
  result['scheduled_replay'] = load
  # Re-census after the last test/report additions; this is static source
  # accounting, not a second choice of favorable performance samples.
  from benchmark import static_metrics, git
  result['code_metrics'] = static_metrics(root, result['baseline_ref'])
  result['code_metrics']['census_note'] = 'post-measurement static census including final test/report tools; measured production hashes separately verified'
  own = next(row for row in result['code_metrics']['changed_and_added_files'] if row['path'] == 'selfdrive/carrot/blindspot_radar_lib.py')
  result['code_metrics']['t3_production_delta'] = {'path': own['path'], 'baseline_ast': own['baseline_ast'],
                                                 'candidate_ast': own['candidate']['ast_statements_excluding_docstrings']}
  patch = git(root, 'diff', '--binary', result['baseline_ref'], '--', 'selfdrive/carrot/blindspot_radar_lib.py')
  (HERE / 'evidence/candidate/p2-source.patch').write_bytes(patch)
  result['tool_hashes']['summarize_runtime.py'] = sha256(Path(__file__).read_bytes())
  result['evidence'] = {
    'prechange': {'path': 'tools/optimization/evidence/prechange-results.json', 'sha256': sha256((HERE / 'evidence/prechange-results.json').read_bytes())},
    'input_generator': {'path': 'tools/optimization/make_runtime_inputs.py', 'sha256': sha256((HERE / 'make_runtime_inputs.py').read_bytes())},
    'lifecycle_tool': {'path': 'tools/optimization/characterize_load.py', 'sha256': sha256((HERE / 'characterize_load.py').read_bytes())},
    'preprofile': {'path': 'tools/optimization/evidence/p2-experiments.json', 'sha256': sha256((HERE / 'evidence/p2-experiments.json').read_bytes())}}
  path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
  manifest = HERE / 'evidence/candidate/manifest.json'
  data = json.loads(manifest.read_text(encoding='utf-8'))
  data['result_sha256'] = sha256(path.read_bytes())
  data['postprocessor_sha256'] = sha256(Path(__file__).read_bytes())
  manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
  lines = [
    '# t3 导航/App 与盲区局部性能结果', '',
    '基线 `339dc5db481594ba7e08dede8b62255c0f727ffc`；本报告是 **Linux x86_64 synthetic / micro**，不属于整机、车辆、真实 App 或 Q8B 性能验收。', '',
    '生产改动仅为 `RadarBlindspot._is_row` 一处：本次调用读取一次 `long_min/bin_size`，连续箱最大值用整数比较。原 min/max 顺序、分箱 floor、点数/跨度/连续箱阈值、输入通道和异常保留。单遍实验在空输入且 min_points=0 时把 ValueError 改成 IndexError，已拒绝；没有实施 P3。导航/App 序列化已经按帧复用，不重复宣称收益。', '',
    '## 基线与方法', '',
    f'- 固定输入 SHA-256 `{result["input_sha256"]}`；seed=339；生成器身份见 [机器结果](runtime-results.json) 的 evidence。',
    '- 改生产前先运行 11 项真实函数 AST 特征测试、30 次 baseline-only Linux 进程采样，再冻结 1/8/64 客户端的 72,000 个 fake-clock 调度点。基线源码始终来自不可变 Git blob；同时进行的功能组修改不进入基线。',
    '- 正式 A/B 为预定 30 对、A-B/B-A 交替；每侧每轮每指标 10,080 个成功事件，即每指标每侧 302,400 份时延。全部 60 份原始压缩 JSON 已逐一验证数量和 SHA-256。每函数先预热 1,000 次。',
    '- 20Hz/2Hz 命令/2Hz 心跳、10Hz 发布与5Hz 雷达为冻结的虚拟功能时序；每场景1200秒是虚拟时间。micro 的实际持续时间和吞吐逐轮记录，未实施 60s 预热或 7×1200s paced/W5。',
    '- Linux worker 用 fake Params/消息和私有临时目录，不导入工程模块、manager、GPU/native 或设备链，不建 socket、不发送命令。审计钩子拒绝 socket/subprocess 和生产参数/设备 open。',
    '- RSS 每100ms，PSS每1s；每轮保存真实采样时间及最大间隔。单进程 CPU 使用 process_time_ns，user/system另有os.times；P95/P99按nearest-rank。计时器空循环保留，报告原值及扣空循环 CPU，未删除慢样本。',
    '- 内存包含解释器、fixture、harness与时延数组；峰值为单进程 VmHWM，并非进程树/cgroup峰。采样线程计入线程数。cgroup/rusage、温度、governor、频率控制和背景负载不可得项为unknown，采样误差/CV和paired bootstrap(seed339,10000次)逐指标留存。',
    '- 运行环境为 WSL2 Ubuntu-24.04 / Python 3.12.3 / Intel i9-10900KF；没有 aarch64/GPU/真实模型输入，不能外推。', '',
    '## 全部局部指标', '',
    'CPU单位为完成10,080事件的进程秒；时延单位ns。B/A越低表示该指标降低，区间是30对paired bootstrap的CPU比值95%区间。吞吐为非paced函数调用吞吐。', '',
    '| 函数负载 | 基线CPU s | 候选CPU s | CPU B/A [95% CI] | 基线/候选 P95 ns | 基线/候选 P99 ns | 基线/候选 吞吐 event/s |',
    '| --- | ---: | ---: | --- | ---: | ---: | ---: |']
  for name, values in result['validated_summary']['workloads'].items():
    a, b = values['baseline'], values['candidate']
    stats = values['cpu_ratio_B_over_A']
    ci = stats['paired_bootstrap_95_ci']
    ratio = stats['cpu_ratio']['median']
    lines.append(f'| {name} | {a["cpu_seconds_median"]:.6f} | {b["cpu_seconds_median"]:.6f} | {ratio:.3f} [{ci[0]:.3f},{ci[1]:.3f}] | {a["p95_ns_median"]:g}/{b["p95_ns_median"]:g} | {a["p99_ns_median"]:g}/{b["p99_ns_median"]:g} | {a["throughput_median"]:.0f}/{b["throughput_median"]:.0f} |')
  lines += ['', 'row_16、row_256及radar_side_256的CPU配对区间低于1，支持该局部候选收益；其他未改函数的波动不算优化成果。row_0的CPU比值区间跨1，P95相同，P99中位数200→200.5ns，属于此次采样未能判定的微小差异，保留全部样本。没有调低任何发布/处理节拍来换CPU。', '', '## 内存、线程与代码', '',
            '| 单进程含harness指标 | 基线中位数 | 候选中位数 | 配对B/A中位数 |', '| --- | ---: | ---: | ---: |']
  for name, values in memory.items():
    lines.append(f'| {name} | {values["baseline_median"]:g} | {values["candidate_median"]:g} | {values["B_over_A"]["median"]:.3f} |')
  code = result['code_metrics']
  lines += ['', f't3唯一生产模块的AST代理：{own["baseline_ast"]} → {own["candidate"]["ast_statements_excluding_docstrings"]}；本次改动改善运行成本，未实现逻辑量减少。', '', f'Python结构代理：全源码 AST {code["baseline"]["all_python"]} → {code["candidate"]["all_python"]}；第一方业务候选 {code["baseline"]["business_python"]} → {code["candidate"]["business_python"]}；t1目标模块 {code["baseline"]["target_python"]} → {code["candidate"]["target_python"]}。候选包含同时存在的其他组改动，逐文件分类/哈希留在JSON。新增测试/测量工具在全源码视图计入，不算业务精简收益；只改变分支/查找开销并未实现20倍结构缩减。全语言有效业务逻辑仍为unknown。', '',
    '## 行为与残余', '',
    '- 真实源函数的命令、位图/valid、距离None/0、SR age0.6s、距离1s/盲区2s边界、TBT未知类型、负值/重复点/空洞、signed zero、NaN/inf/异常、原错误部分更新路径逐项前后相同。原函数保留ValueError/TypeError与早退差异。',
    '- 72,000调度点的全量输出按时间逐事件摘要一致。1/8/64客户端是fake-source/transport参数，不是实际UDP/全服务并发容量证明。W3覆盖全部配置枚举/边界、隔离读写、body/CSRF/旧GET首键、power spy、短写/fsync错误见证；W4只比较路径resolver，不反序列化或证明模型质量/handoff（后者属t4）。',
    '- 接收/解析/清理真实方法+fake调度复现64个新IP首包[]后clients=0、64个队列/active标记仍保留；该见证是生命周期残余，不称已修复，也不据此裁定业务安全语义。慢消费者100,000条FIFO无丢弃积压，maxsize=0。',
    '- 正常已登记客户端经过三轮四worker重连/超时清理，可退出且FIFO完整；它不能抵消非法首包、IP切换、持续繁忙队列与新IP无界增长风险。',
    '- W3短写见证保留了原先未核验os.write返回长度的行为；fsync失败抛异常但文件已写入，同样未修复。完整页面渲染、Linux符号链接/权限和并发读写的全矩阵仍待独立验收，不把这些未改路径标为全API通过。',
    '- 本轮不改队列容量、丢弃、回压、worker数量、共享锁、清理周期、参数优先级或wall-clock语义。命令不可任意丢弃，状态可覆盖性、上限和溢出协议仍待需求确认。',
    '- SR缓存原有latest-frame覆盖，amap广播原有每帧序列化缓存；未改变其生命周期。持久后台任务仍为进程生命周期daemon，未自行增加停止接口。',
    '- 先期工具试验的SR断言把实际4.3写成4.300000000000001，已按原函数修正；一次prechange检查因并行功能组改了modeld工作树而拒绝，随后改为baseline-only读取精确Git。两次退出1均为工具建立过程，不宣称原代码通过全服务验证。Windows预profile CPU有15.625ms量化，仅作候选诊断；Linux30对结果是最终局部数值。', '',
    '## 20倍/10倍目标状态', '',
    '| 用户目标 | 状态 | 依据 |', '| --- | --- | --- |',
    '| 全语言有效业务逻辑 ≤基线1/20 | unknown / 未验证 | 多语言语义分母未完成；Python代理未接近阈值 |',
    '| 全局内存 ≤基线1/10 | unknown | 无W5；局部RSS/PSS没有10倍下降 |',
    '| 全局CPU ≤基线1/10 | unknown | 无W5；局部结果不能代替整机 |',
    '| 固定完整payload逻辑磁盘 ≤基线1/10 | not achieved / 固定约束下不可达 | 保留模型333,265,287B >745,828,214B/10；122资产未改 |',
    '| 实际安装磁盘/冷下载 ≤基线1/10 | unknown | 未安装/冷下载测量；没有通过缓存外移隐藏成本 |', '',
    '## 复现入口与原始证据', '',
    '```bash',
    'python -m unittest discover -s selfdrive/carrot/tests -p "test_*.py"',
    'python tools/optimization/benchmark.py --baseline-ref 339dc5db481594ba7e08dede8b62255c0f727ffc --candidate-root . --output docs/optimization/runtime-results.json',
    'python tools/optimization/characterize_load.py',
    'python tools/optimization/summarize_runtime.py',
    'git diff --check', '```', '',
    '- [机器结果及每轮环境/计数](runtime-results.json)',
    '- [改前30轮结果](../../tools/optimization/evidence/prechange-results.json)',
    '- [改前原样本清单](../../tools/optimization/evidence/prechange/manifest.json)；每轮原始latencies路径和hash在结果JSON的runs内。',
    '- [A/B原样本清单](../../tools/optimization/evidence/candidate/manifest.json)；全60份压缩JSON在同目录，结果JSON逐个关联。',
    '- [固定输入](../../tools/optimization/fixtures/runtime-inputs.json) / [生成器](../../tools/optimization/make_runtime_inputs.py)',
    '- [改前调度与生命周期见证](../../tools/optimization/evidence/load-baseline.json) / [候选同输入对比](../../tools/optimization/evidence/load-candidate.json)',
    '- [P2候选profile与拒绝反例](../../tools/optimization/evidence/p2-experiments.json)',
    '', '本报告供独立verification/review继续审查；没有自行批准实施或合并。']
  (root / 'docs/optimization/runtime-results.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
  print(json.dumps({'raw_files_checked': len(runs), 'samples_per_metric_per_side': count * 30,
                    'local_cpu_ratios': {name: data['cpu_ratio_B_over_A']['cpu_ratio']['median'] for name, data in result['validated_summary']['workloads'].items()},
                    'memory': memory}, ensure_ascii=False))


if __name__ == '__main__':
  main()
