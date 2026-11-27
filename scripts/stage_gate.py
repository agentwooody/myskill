#!/usr/bin/env python3
"""Read-only v1 compatibility and v2 risk-based delivery gate. No project mutation."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import legacy_v1_gate
import gate_v2


def validate(state, task=None, *, mode='dispatch', actor='', receipt=None):
    version = state.get('schema_version') if isinstance(state, dict) else None
    if type(version) is not int or version not in (1, 2) or version == 1 and mode == 'review':
        return {'allowed': False, 'mode': mode, 'error': True,
                'reasons': [{'code': 'INVALID_INPUT', 'message': '需明确schema_version 1或2；v1不支持新review模式'}]}
    checker = legacy_v1_gate if version == 1 else gate_v2
    return checker.validate(state, task, mode=mode, actor=actor, receipt=receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', required=True)
    parser.add_argument('--task')
    parser.add_argument('--receipt')
    parser.add_argument('--mode', choices=('dispatch', 'execute', 'review', 'release'), required=True)
    parser.add_argument('--actor', required=True)
    args = parser.parse_args()
    evidence_mode = args.mode in ('review', 'release')
    if (evidence_mode and (not args.receipt or args.task)
            or not evidence_mode and (not args.task or args.receipt)):
        parser.error('dispatch/execute仅用--task；review/release仅用--receipt')
    try:
        state = json.loads(Path(args.state).read_text(encoding='utf-8'))
        task = json.loads(Path(args.task).read_text(encoding='utf-8')) if args.task else None
        receipt = json.loads(Path(args.receipt).read_text(encoding='utf-8')) if args.receipt else None
        result = validate(state, task, mode=args.mode, actor=args.actor, receipt=receipt)
        folder = Path(__file__).resolve().parent
        scripts = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (
            folder/'stage_gate.py', folder/'gate_v2.py', folder/'legacy_v1_gate.py')}
        payload = {'state': state, 'task': task, 'receipt': receipt, 'mode': args.mode,
                   'actor': args.actor, 'scripts': scripts}
        result['input_digest'] = hashlib.sha256(json.dumps(
            payload, sort_keys=True, ensure_ascii=False, separators=(',', ':')
        ).encode('utf-8')).hexdigest()
    except (OSError, UnicodeError, ValueError) as exc:
        result = {'allowed': False, 'mode': args.mode, 'error': True,
                  'reasons': [{'code': 'INPUT_READ_ERROR', 'message': str(exc)}]}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result.get('error') else (0 if result['allowed'] else 1)


if __name__ == '__main__':
    sys.exit(main())
