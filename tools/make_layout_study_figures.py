"""Render layout-by-competition figures from `layout-study` matrix.csv."""
import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[1]
INPUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results' / 'layout_study' / 'matrix.csv'
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else INPUT.parent / 'figures'
OUT.mkdir(parents=True, exist_ok=True)
with INPUT.open(newline='', encoding='utf-8') as stream:
    ROWS = list(csv.DictReader(stream))
if not ROWS:
    raise SystemExit('matrix.csv contains no rows')

plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 11,
                     'axes.titlesize': 14, 'svg.fonttype': 'none',
                     'savefig.facecolor': 'white'})
LAYOUTS = list(dict.fromkeys(row['layout'] for row in ROWS))
CONDITIONS = ('solo', 'competition')
COLORS = {'solo': '#69A7C7', 'competition': '#B96927'}


def label(layout):
    return {'distributed_center': 'Center\ndistributed',
            'distributed_corners': 'Corner\ndistributed',
            'centralized': 'Centralized', 'hybrid': 'Hybrid'}[layout]


def value(layout, condition, metric):
    row = next(row for row in ROWS if row['layout'] == layout and row['competition'] == condition)
    return float(row[f'mean_{metric}']), float(row[f'ci_{metric}'])


figure, axes = plt.subplots(1, 2, figsize=(14, 6))
x = list(range(len(LAYOUTS)))
width = .36
for axis, metric, title, ylabel in zip(
        axes,
        ('active_completion_rate', 'charging_waits'),
        ('Completion rate by layout and demand', 'Charging waits by layout and demand'),
        ('Active-fleet completion rate', 'Unsuccessful charge requests')):
    for offset, condition in [(-width / 2, 'solo'), (width / 2, 'competition')]:
        values = [value(layout, condition, metric) for layout in LAYOUTS]
        axis.bar([point + offset for point in x], [entry[0] for entry in values], width,
                 yerr=[entry[1] for entry in values], capsize=4, color=COLORS[condition], label=condition.title())
    axis.set(title=title, ylabel=ylabel, xticks=x, xticklabels=[label(layout) for layout in LAYOUTS])
    axis.grid(axis='y', color='#E1E7EC')
    axis.set_axisbelow(True)
axes[0].legend(frameon=False)
figure.suptitle('Charger location under solo and competitive demand', fontsize=18, weight='bold')
figure.text(.08, .025, 'All layouts have two one-robot-per-turn ports. Error bars are descriptive 95% intervals across matched seeds.', color='#526477')
figure.tight_layout(rect=(0, .07, 1, .91))
for suffix in ('png', 'svg'):
    figure.savefig(OUT / f'layout_competition.{suffix}', dpi=240 if suffix == 'png' else None)
plt.close(figure)

print(f'Saved PNG and SVG layout-study figure in {OUT}')
