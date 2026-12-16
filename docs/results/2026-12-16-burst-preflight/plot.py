"""Draw the per-interval transfer comparison from the checked-in CSV."""
import csv
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parent
INK, SUB = '#112e41', '#496175'
CURVES = [('p95', 'Measured', INK), ('backlog_p95', 'Backlog', '#008778'),
          ('peak10_p95', '10-second peak', '#b25624'), ('rate50_p95', '50-second rate', '#7566af')]


def render():
    with (ROOT / 'intervals.csv').open() as f:
        rows = [r for r in csv.DictReader(f) if r['panel'] == 'transfer' and r['excerpt'] == '4']
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="500" viewBox="0 0 1080 500">',
             '<title>Background latency on the fourth transfer excerpt</title>',
             '<desc>The 50-second rate misses the sharp interval 10 peak at all three loads. '
             'Backlog and ten-second peaks show the spike.</desc>',
             '<rect width="1080" height="500" fill="white"/><g font-family="DejaVu Sans, sans-serif">']

    def text(x, y, msg, size=15, anchor='start', color=INK, bold=400):
        parts.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{color}" text-anchor="{anchor}" '
                     f'font-weight="{bold}">{msg}</text>')

    def line(x1, y1, x2, y2, color, width=1, dash=''):
        parts.append(f'<path d="M{x1:.1f} {y1:.1f} L{x2:.1f} {y2:.1f}" fill="none" stroke="{color}" '
                     f'stroke-width="{width}" {dash}/>')

    def y(value):
        return 406 - 4.15 * value

    text(26, 38, 'The 50-second average hides the burst in interval 10', 25, bold=700)
    text(26, 68, 'Fourth transfer excerpt on one L40S · Background p95 in seconds · Mean across exact repeats', 17, color=SUB)
    for position, (_, label, color) in zip([36, 222, 394, 632], CURVES):
        line(position, 99, position+32, 99, color, 3.5)
        text(position+42, 104, label, 16)
    line(856, 99, 888, 99, SUB, 2, 'stroke-dasharray="5 4"')
    text(896, 104, '24.75 s deadline', 16)
    for j, rate in enumerate((5., 5.5, 6.)):
        group = sorted((r for r in rows if float(r['reference']) == rate), key=lambda r: int(r['phase']))
        assert len(group) == 12
        left = 56 + j * 346
        right = left + 295

        def x(i):
            return left + i * (right - left) / 11

        text(left+147, 141, f'{rate:.2f} reference requests/s', 16, 'middle', bold=700)
        for v in range(0, 61, 10):
            line(left, y(v), right, y(v), '#dfe8ed')
            text(left-8, y(v)+5, str(v), 13, 'end', SUB)
        line(left, y(24.745878), right, y(24.745878), SUB, 1.6, 'stroke-dasharray="5 4"')
        for k in (0, 2, 4, 6, 8, 9, 11):
            text(x(k), 428, str(k+1), 13, 'middle', SUB, 700 if k == 9 else 400)
        for key, _, color in reversed(CURVES):
            curve = ' '.join(f'{x(i):.1f},{y(float(r[key])):.1f}' for i, r in enumerate(group))
            width = 3.2 if key == 'p95' else 2.1
            parts.append(f'<polyline points="{curve}" fill="none" stroke="{color}" stroke-width="{width}" '
                         'stroke-linecap="round" stroke-linejoin="round"/>')
        top = float(group[9]['p95'])
        parts.append(f'<circle cx="{x(9):.1f}" cy="{y(top):.1f}" r="4.5" fill="{INK}"/>')
        text(x(9)-10, y(top)-6, f'{top:.1f}', 15, 'end', bold=700)
    text(540, 471, 'Consecutive 50-second intervals in each 10-minute replay', 16, 'middle', SUB)
    return '\n'.join([*parts, '</g></svg>', ''])


if __name__ == '__main__':
    with Path(sys.argv[1]).open('x') as f:
        f.write(render())
