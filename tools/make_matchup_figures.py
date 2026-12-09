"""Render policy-pair payoff heatmaps from `warehouse matchups` output."""
import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
INPUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results' / 'matchups' / 'matrix.csv'
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else INPUT.parent / 'figures'
OUT.mkdir(parents=True, exist_ok=True)
with INPUT.open(newline='', encoding='utf-8') as stream:
    rows = list(csv.DictReader(stream))
if not rows:
    raise SystemExit('matrix.csv contains no rows')

POLICIES = list(dict.fromkeys(row['player_one_policy'] for row in rows))
SCENARIOS = list(dict.fromkeys(row['scenario'] for row in rows))
METRICS = [('mean_player_one_payoff', 'Player 1 payoff'),
           ('mean_player_two_payoff', 'Player 2 payoff'),
           ('mean_total_payoff', 'Total payoff')]

plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 11,
                     'axes.titlesize': 14, 'svg.fonttype': 'none',
                     'savefig.facecolor': 'white'})


def display(policy):
    return policy.replace('_', '\n')


def matrix(scenario, metric):
    values = {(r['player_one_policy'], r['player_two_policy']): float(r[metric])
              for r in rows if r['scenario'] == scenario}
    return np.array([[values[(one, two)] for two in POLICIES] for one in POLICIES])


payoff_values = [float(row[metric]) for row in rows
                 for metric in ('mean_player_one_payoff', 'mean_player_two_payoff')]
total_values = [float(row['mean_total_payoff']) for row in rows]
ranges = [(min(payoff_values), max(payoff_values)),
          (min(payoff_values), max(payoff_values)),
          (min(total_values), max(total_values))]

for index, scenario in enumerate(SCENARIOS, start=1):
    condition = next(row['condition'] for row in rows if row['scenario'] == scenario)
    fig, axes = plt.subplots(1, 3, figsize=(17, 6))
    fig.subplots_adjust(left=.08, right=.94, top=.82, bottom=.2, wspace=.38)
    for axis, (metric, title), (low, high) in zip(axes, METRICS, ranges):
        image = axis.imshow(matrix(scenario, metric), cmap='YlGnBu', vmin=low, vmax=high,
                            aspect='auto')
        axis.set(title=title, xticks=range(len(POLICIES)), yticks=range(len(POLICIES)),
                 xticklabels=[display(policy) for policy in POLICIES],
                 yticklabels=[display(policy) for policy in POLICIES],
                 xlabel='Player 2 gameplay policy')
        axis.tick_params(axis='x', labelrotation=0)
        if axis is axes[0]:
            axis.set_ylabel('Player 1 gameplay policy')
        values = matrix(scenario, metric)
        midpoint = (low + high) / 2
        for row_index in range(len(POLICIES)):
            for col_index in range(len(POLICIES)):
                value = values[row_index, col_index]
                axis.text(col_index, row_index, f'{value:.1f}', ha='center', va='center',
                          color='white' if value > midpoint else '#10202e', fontsize=9)
        colorbar = fig.colorbar(image, ax=axis, fraction=.046, pad=.04)
        colorbar.set_label('Mean points')
    fig.suptitle(condition, fontsize=20, weight='bold')
    fig.text(.08, .055, 'Cells are means over matched random seeds. Player 1 is the attacker in attack conditions; '
             'total payoff is Player 1 payoff + Player 2 payoff.', color='#526477')
    stem = f'{index:02d}_{scenario}'
    fig.savefig(OUT / f'{stem}.png', dpi=240)
    fig.savefig(OUT / f'{stem}.svg')
    plt.close(fig)

print(f'Saved {len(SCENARIOS)} PNG and SVG matchup figures in {OUT}')
