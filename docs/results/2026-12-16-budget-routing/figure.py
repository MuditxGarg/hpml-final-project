"""Plot the held-out operating points and descriptive direct-cap control with stdlib."""
from html import escape
import json
from pathlib import Path
import sys

from verify import HERE, direct_caps, labels


def draw():
    arms = json.loads((HERE / 'routing.json').read_text())['selection']['arms']
    ids = json.loads((HERE / 'inputs/split.json').read_text())['selection']
    caps = list(direct_caps(ids, labels('rollouts_nothink_cap')))
    ink, muted, green, orange = '#1b3348', '#485f73', '#076956', '#b64013'
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="1000" height="590" viewBox="0 0 1000 590">',
             '<title>Accuracy and generated cost for 100 held-out questions</title>',
             '<rect width="1000" height="590" fill="white"/>',
             '<g font-family="DejaVu Sans, sans-serif" font-size="15" fill="#1b3348">']

    def label(x, y, text, size=15, color=ink, anchor='start', bold=False):
        weight = 700 if bold else 400
        parts.append(f'<text x="{x}" y="{y}" fill="{color}" font-weight="{weight}" '
                     f'font-size="{size}" text-anchor="{anchor}">{escape(text)}</text>')

    def line(x1, y1, x2, y2, color, w=1):
        parts.append(f'<path d="M{x1},{y1} L{x2},{y2}" stroke="{color}" stroke-width="{w}"/>')

    def xy(tokens, accuracy):
        return 84 + .48 * tokens, 480 - 400 * accuracy

    def point(row, text, tx, ty, color=ink, anchor='start'):
        x, y = xy(row['mean_tokens'], row['accuracy']['value'])
        if abs(ty - y) > 23:
            line(x, y, tx, ty + (6 if ty < y else -16), color)
        parts.append(f'<circle cx="{x}" cy="{y}" r="6.5" fill="{color}" stroke="white" stroke-width="2"/>')
        label(tx, ty, text, color=color, anchor=anchor, bold=True)

    label(84, 37, 'Short thinking budgets cut token use at a cost to accuracy', 24, bold=True)
    label(84, 65, '100 evaluation questions   /   16 samples each   /   Qwen3-1.7B', 16, muted)
    label(84, 103, 'Accuracy', 15, muted, bold=True)
    for pct in range(0, 81, 20):
        y = 480 - 4 * pct
        line(84, y, 948, y, '#d9e3e9')
        label(69, y + 5, f'{pct}%', color=muted, anchor='end')
    for cost in range(0, 1801, 300):
        x, _ = xy(cost, 0)
        line(x, 480, x, 486, muted)
        label(x, 505, f'{cost:,}', color=muted, anchor='middle')
    label(516, 534, 'Mean generated tokens per request', 16, muted, 'middle', True)
    floor = arms['2048']['accuracy']['value'] - .02
    rate = arms['0']['correct_per_1000']['value'] / 1000
    x0, y0 = xy(floor / rate, floor)
    x1, y1 = xy(.9 / rate, .9)
    parts.append(f'<path d="M84,{y1} H{x1} L{x0},{y0} H84 Z" fill="#dcf3e9"/>')
    label(98, 144, 'Meets both point targets', 15, green, bold=True)
    label(98, 165, 'Accuracy and correct answers per token', 13, green)
    curve = ' '.join('%.2f,%.2f' % xy(r['mean_tokens'], r['accuracy']) for r in caps)
    parts.append(f'<polyline points="{curve}" fill="none" stroke="#749bb5" stroke-width="3"/>')
    line(84, 568, 122, 568, '#749bb5', 3)
    label(132, 573, 'Direct answers with caps from 1 to 2,048 tokens. Incomplete answers count as wrong.', 14, muted)
    point(arms['256'], '256', 192, 394, anchor='end')
    point(arms['512'], '512', 356, 326)
    point(arms['1024'], '1,024', 586, 234)
    point(arms['0'], 'Direct', 437, 192)
    point(arms['2048'], 'Full thinking and quality router', 919, 146, green, 'end')
    point(arms['efficiency'], 'Efficiency router', 248, 222, orange, 'end')
    point(arms['efficiency']['matched_random'], 'Same mix at random', 355, 270, muted)
    parts.append('</g></svg>')
    return '\n'.join(parts) + '\n'


if __name__ == '__main__':
    with Path(sys.argv[1]).open('x') as f:
        f.write(draw())
