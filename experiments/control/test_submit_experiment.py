import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent))
from submit_experiment import check_capacity


def policy(*statuses, limit=32):
    return {'authorized_by_user': True, 'status': 'active',
            'additional_paid_run_limit': limit, 'max_concurrent_runs': 2,
            'additional_paid_runs': [{'status': s} for s in statuses]}


def test_slots_release_only_after_analysis():
    check_capacity(policy(*(['analyzed'] * 12), 'started'))
    with pytest.raises(RuntimeError, match='slots'):
        check_capacity(policy('started', 'started'))
    with pytest.raises(RuntimeError, match='slots'):
        check_capacity(policy('completed', 'started'))
    check_capacity(policy('analyzed', 'started'))


def test_limit_and_ambiguous_write_block():
    with pytest.raises(RuntimeError, match='limit'):
        check_capacity(policy(*(['analyzed'] * 32)))
    with pytest.raises(RuntimeError, match='intent'):
        check_capacity(policy('intent'))
    p = policy(); p['authorized_by_user'] = False
    with pytest.raises(RuntimeError, match='authorized'):
        check_capacity(p)
