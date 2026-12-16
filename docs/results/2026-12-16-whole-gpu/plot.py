"""Render a deterministic forest plot of complete multi-seed changing-load contrasts."""
import csv
from html import escape
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
LABELS = {
    ('4080-changing', 'square', 'kv-ladder'): '4080   Square wave',
    ('4080-changing', 'step', 'kv-ladder'): '4080   Step',
    ('4080-long', 'square', 'kv-ladder'): '4080   Longer phases',
    ('A6000-changing', 'lc', 'kv-ladder'): 'A6000   Light first',
    ('A6000-changing', 'cl', 'kv-ladder'): 'A6000   Busy first',
    ('A6000-absolute', 'square', 'kv-ladder'): 'A6000   Absolute ladder',
    ('A6000-absolute', 'square', 'two-action-kv'): 'A6000   Two actions',
    ('A100-changing', 'square', 'kv-ladder'): 'A100   Ladder',
    ('A100-changing', 'square', 'kv-switch'): 'A100   Switch',
}
INK, MUTED, TEAL, CLAY = '#152f40', '#4a6474', '#006c71', '#a34e2b'


def render():
    with (HERE / 'comparisons.csv').open() as f:
        rows = {(r['study'], r['load'], r['arm']): r for r in csv.DictReader(f)
                if int(r['seeds']) > 1 and r['load'] in ('step', 'square', 'lc', 'cl')}
    if rows.keys() != LABELS.keys():
        raise ValueError('Unexpected comparison set')
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="616" viewBox="0 0 1080 616">',
             '<title>Changing load on three GPU models</title>',
             '<desc>Two of nine point estimates favor an adaptive policy. All lower limits are below zero.</desc>',
             '<rect width="1080" height="616" fill="#ffffff"/>',
             '<g font-family="DejaVu Sans, sans-serif">']

    def label(x, y, s, size=16, color=INK, anchor='start', weight=400):
        parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" '
                     f'fill="{color}" text-anchor="{anchor}">{escape(s)}</text>')

    def line(x1, x2, y1, y2, color, width=1):
        parts.append(f'<path d="M{x1:.1f} {y1} L{x2:.1f} {y2}" stroke="{color}" stroke-width="{width}"/>')

    def x(v):
        return 594 + v * 14.5

    label(26, 38, 'No consistent throughput gain under changing load', 25, weight=700)
    label(26, 70, 'Timely correct targets per 1,000 whole GPU-seconds above or below the best fixed action', 18, MUTED)
    for pos, text, side in [(26, 'Replay', 'start'), (x(-10), 'Favors fixed', 'middle'),
                            (x(6), 'Favors adaptive', 'middle'), (905, 'Rate change', 'end'), (1050, 'Seeds won', 'end')]:
        label(pos, 114, text, 15, MUTED, side, 700)
    for k in (3, 7):
        line(26, 1054, 128 + k*44, 128 + k*44, '#dce6eb')
    for tick in range(-20, 11, 5):
        line(x(tick), x(tick), 128, 524, '#59737e' if tick == 0 else '#dce6eb', 2 if tick == 0 else 1)
        label(x(tick), 548, str(tick).replace('-', '−'), 15, MUTED, 'middle')
    for j, (key, title) in enumerate(LABELS.items()):
        v = rows[key]
        color = TEAL if float(v['delta']) > 0 else CLAY
        pos, lo, hi = [x(1000 * float(v[k])) for k in ('delta', 'boot_low', 'boot_high')]
        y = 150 + j * 44
        label(26, y+6, title, 17)
        line(lo, hi, y, y, color, 3)
        for end in (lo, hi):
            line(end, end, y-5, y+5, color, 2)
        parts.append(f'<circle cx="{pos:.1f}" cy="{y}" r="6" fill="{color}"/>')
        label(905, y+6, f"{float(v['relative']):+.2%}".replace('-', '−'), 17, color, 'end', 700)
        label(1050, y+6, f"{v['seed_wins']} / {v['seeds']}", 17, INK, 'end')
    label(26, 585, 'Lines show the middle 95% of seed resamples. Each resample selects the strongest fixed action again.', 16, MUTED)
    parts.append('</g></svg>')
    return '\n'.join(parts) + '\n'


if __name__ == '__main__':
    with Path(sys.argv[1]).open('x') as out:
        out.write(render())
