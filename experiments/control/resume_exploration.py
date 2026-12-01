"""Collect completed artifacts, then resume the authorized exploration session."""

import argparse
import json
from pathlib import Path

from codex_wakeup import deliver
from collect_run import collect


def resume(run_id, out, thread_id):
    out = Path(out)
    root = Path(__file__).resolve().parents[2]
    collect(run_id, out)
    request = (
        f'完成事件回调：ARC-Bench run {run_id} 已结束，终态和归档位于 {out}。'
        f'请读取 {root / "experiments/control/exploration-policy.json"} 和 '
        f'{root / "experiments/control/EXPLORATION.md"}，继续同一任务，分析轨迹并与历史对照。'
        '仅在策略仍有剩余授权且任务未完成时决定下一实验；已完成则汇报，不创建新运行。'
        '运行期间只用托管 watcher 的事件和二十分钟兜底，不额外查询日志或轨迹。'
        '不得重复上传、代发消息或把诊断副本当正式成绩。'
    )
    result = deliver(thread_id, request, out)
    (out / 'exploration-resume.json').write_text(json.dumps({
        'thread': thread_id, 'run': run_id, 'status': result['status'],
        'turn_id': result.get('turn_id'), 'transport': 'existing-app-server',
    }, indent=2) + '\n')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--thread', required=True)
    args = parser.parse_args()
    return resume(args.run, args.out, args.thread)


if __name__ == '__main__':
    raise SystemExit(main())
