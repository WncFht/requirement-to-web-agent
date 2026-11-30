"""Collect completed artifacts, then resume the authorized exploration session."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from codex_wakeup import deliver


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--thread', required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    subprocess.run([sys.executable, str(Path(__file__).with_name('collect_run.py')),
                    '--run', args.run, '--out', str(args.out)], check=True)
    request = (
        f'完成事件回调：ARC-Bench run {args.run} 已结束，终态和归档位于 {args.out}。'
        '用户已明确授权独立分支探索及正式付费测试。请继续同一任务：先读 '
        f'{root / "experiments/control/exploration-policy.json"} 和 '
        f'{root / "experiments/control/EXPLORATION.md"}，分析刚完成轨迹并与历史对照；'
        '按总次数限制决定下个分支实验，修改验证后可直接上传付费。'
        '用户最新要求完成事件立即hook，且有20分钟兜底检查；用watch_run.py，运行期间不额外查询日志或轨迹。'
        '上传后启动同样的完成回调并结束等待；完成后再次继续，最终选出证据最好的版本。'
        '不要重复上传已有 run，不要代发消息给别人，不要把诊断副本成绩当正式成绩。'
    )
    result = deliver(args.thread, request, args.out)
    (args.out / 'exploration-resume.json').write_text(json.dumps({
        'thread': args.thread, 'run': args.run, 'status': result['status'],
        'turn_id': result.get('turn_id'), 'transport': 'existing-app-server',
    }, indent=2) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
