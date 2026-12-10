"""Render token-budget and attack-effect figures from `attack-study` effects.csv."""
import csv
import sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parents[1]
INPUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results' / 'attack_study' / 'effects.csv'
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else INPUT.parent / 'figures'
OUT.mkdir(parents=True, exist_ok=True)
with INPUT.open(newline='', encoding='utf-8') as stream:
    ROWS = list(csv.DictReader(stream))
if not ROWS:
    raise SystemExit('effects.csv contains no rows')

plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 11,
                     'axes.titlesize': 14, 'svg.fonttype': 'none',
                     'savefig.facecolor': 'white'})
ATTACKS = list(dict.fromkeys(row['attack_policy'] for row in ROWS))
DEFENSES = [name for name in dict.fromkeys(row['defense_policy'] for row in ROWS) if name != 'none']
COLORS = {'absent_first': '#176B91', 'reputation_first': '#B96927', 'none': '#70869B'}


def rows_for(attack, defense):
    baseline = [row for row in ROWS if row['attack_policy'] == attack and row['defense_policy'] == 'none']
    defended = [row for row in ROWS if row['attack_policy'] == attack and row['defense_policy'] == defense]
    return sorted(baseline + defended, key=lambda row: int(row['token_budget']))


def plot_metric(metric, title, ylabel, stem):
    figure, axes = plt.subplots(1, len(ATTACKS), figsize=(7 * len(ATTACKS), 5), sharey=True)
    if len(ATTACKS) == 1:
        axes = [axes]
    for axis, attack in zip(axes, ATTACKS):
        for defense in DEFENSES:
            values = rows_for(attack, defense)
            x = [int(row['token_budget']) for row in values]
            y = [float(row[f'mean_{metric}']) for row in values]
            ci = [float(row[f'ci_{metric}']) for row in values]
            axis.errorbar(x, y, yerr=ci, marker='o', capsize=4, lw=2,
                          color=COLORS.get(defense), label=defense.replace('_', ' '))
        axis.axhline(0, color='#70869B', lw=1)
        axis.set(title=attack.replace('_', ' '), xlabel='Release-token budget', xticks=sorted({int(r['token_budget']) for r in ROWS}))
        axis.grid(axis='y', color='#E1E7EC')
    axes[0].set_ylabel(ylabel)
    axes[-1].legend(frameon=False, title='Defense rule')
    figure.suptitle(title, fontsize=18, weight='bold')
    figure.text(.08, .025, 'Points are matched-seed means; whiskers are descriptive 95% intervals. Positive loss means the attack reduced the outcome.', color='#526477')
    figure.tight_layout(rect=(0, .07, 1, .91))
    for suffix in ('png', 'svg'):
        figure.savefig(OUT / f'{stem}.{suffix}', dpi=240 if suffix == 'png' else None)
    plt.close(figure)


plot_metric('defender_payoff_loss', 'Defender payoff loss by token budget', 'Defender payoff loss (points)', '01_defender_loss')
plot_metric('total_payoff_loss', 'Total-payoff loss by token budget', 'Total payoff loss (points)', '02_total_loss')
plot_metric('defender_loss_reduction', 'Defender-loss recovery versus no defense', 'Recovered defender payoff (points)', '03_defender_recovery')

print(f'Saved 3 PNG and SVG attack-study figures in {OUT}')
