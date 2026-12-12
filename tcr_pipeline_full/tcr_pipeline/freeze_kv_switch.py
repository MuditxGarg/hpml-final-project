"""Freeze the kv-switch policy of one machine from its calibration alone.

kv-switch: depth (1,2048) while the trailing mean KV usage (load_policy.KV_MEAN_WINDOW_S) is below a limit, (1,0)
otherwise; it never uses width. The limit is the midpoint of the mean KV usage that the machine's own calibration
measured at its light rung and at its contended rung, so it is set before any matched run and from no target data.

    python freeze_kv_switch.py --calibration CAL.json --base-policies BASE.json --output DIR

Writes DIR/policies.json (the base policies, unchanged and in order, then kv-switch) and DIR/freeze.json.
"""
import argparse
import hashlib
import json
from pathlib import Path

from load_policy import KV_MEAN_WINDOW_S, load_policies


def rung_kv_mean(calibration, rate):
    """Mean KV usage that the calibration measured at the rung of this rate."""
    rungs = [r for r in calibration['rungs'] if abs(r['rate_rps'] - rate) <= 1e-9 * max(1., rate)]
    if len(rungs) != 1:
        raise ValueError(f'expected one calibration rung at {rate} req/s, found {len(rungs)}')
    return float(rungs[0]['queue']['kv_cache_mean'])


def switch_limit(calibration):
    if calibration.get('status') != 'complete':
        raise ValueError('calibration is not complete')
    light = rung_kv_mean(calibration, calibration['light_rate_rps'])
    contended = rung_kv_mean(calibration, calibration['contended_rate_rps'])
    if not light < contended:
        raise ValueError(f'light rung KV mean {light} is not below contended {contended}')
    return round((light + contended) / 2, 4), light, contended


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--calibration', required=True)
    p.add_argument('--base-policies', required=True, help='frozen policies to keep beside kv-switch, unchanged')
    p.add_argument('--name', default='kv-switch')
    p.add_argument('--output', required=True)
    args = p.parse_args(argv)
    calibration_bytes = Path(args.calibration).read_bytes()
    limit, light, contended = switch_limit(json.loads(calibration_bytes))
    base_bytes = Path(args.base_policies).read_bytes()
    policy = dict(kind='threshold', name=args.name, fallback='1:0', rules=[dict(action='1:2048', kv_mean_below=limit)])
    policies = json.loads(base_bytes) + [policy]
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=False)
    (out / 'policies.json').write_text(json.dumps(policies, indent=2) + '\n')
    load_policies(out / 'policies.json')  # reject a malformed or duplicate result
    (out / 'freeze.json').write_text(json.dumps(dict(
        rule='kv_mean_below = midpoint of the calibration KV-usage means at the light and the contended rung',
        kv_mean_window_s=KV_MEAN_WINDOW_S, limit=limit, light_rung_kv_mean=light, contended_rung_kv_mean=contended,
        calibration=str(Path(args.calibration).resolve()), calibration_sha256=hashlib.sha256(calibration_bytes).hexdigest(),
        base_policies=str(Path(args.base_policies).resolve()), base_policies_sha256=hashlib.sha256(base_bytes).hexdigest()),
        indent=2) + '\n')
    print(out / 'policies.json', limit)


if __name__ == '__main__':
    main()
