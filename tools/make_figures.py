"""Export slide-ready figures from examples/runs.csv (requires matplotlib)."""
import csv
from pathlib import Path
from statistics import mean, stdev
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Circle

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'workshop1' / 'figures'
OUT.mkdir(parents=True, exist_ok=True)
with (ROOT / 'examples/runs.csv').open(newline='', encoding='utf-8') as stream:
    rows = list(csv.DictReader(stream))
groups = {k: [r for r in rows if r['scenario'] == k] for k in dict.fromkeys(r['scenario'] for r in rows)}
BLUE, ORANGE, GREEN = '#176B91', '#B96927', '#26856E'
plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 15,
                     'axes.titlesize': 21, 'axes.labelsize': 16,
                     'axes.spines.top': False, 'axes.spines.right': False,
                     'svg.fonttype': 'none', 'savefig.facecolor': 'white'})


def estimate(values):
    values = list(values)
    return mean(values), 1.96 * stdev(values) / len(values)**.5


def metric(label, key):
    return estimate(float(r[key]) for r in groups[label])


def save(fig, name, note):
    fig.text(.07, .025, note, fontsize=11, color='#526477', va='bottom')
    fig.savefig(OUT / f'{name}.png', dpi=240)
    fig.savefig(OUT / f'{name}.svg')
    plt.close(fig)


fig, axes = plt.subplots(1, 2, figsize=(14, 6))
fig.subplots_adjust(left=.06, right=.96, top=.84, bottom=.15, wspace=.2)
for ax, title, ports in zip(axes, ['Distributed chargers', 'Centralized chargers'], [{5: 'P0', 6: 'P1'}, {5: 'P0 + P1'}]):
    for n in range(12):
        x, y = n % 4, 2 - n // 4
        if n % 4 < 3:
            ax.plot([x, x+1], [y, y], color='#BDCAD5', lw=3, zorder=0)
        if n < 8:
            ax.plot([x, x], [y, y-1], color='#BDCAD5', lw=3, zorder=0)
        ax.add_patch(Circle((x, y), .19, facecolor='#D8EDE5' if n in ports else '#EDF2F6', edgecolor=GREEN if n in ports else '#70869B', lw=2))
        ax.text(x, y, str(n), ha='center', va='center', fontsize=15)
        if n in ports:
            ax.text(x, y-.33, ports[n], ha='center', va='top', color=GREEN, weight='bold', fontsize=16)
    ax.set(xlim=(-.4, 3.4), ylim=(-.5, 2.5), aspect='equal', title=title)
    ax.axis('off')
fig.suptitle('Two charger layouts with equal total capacity', fontsize=24, weight='bold')
save(fig, '01_charger_layouts', '12 nodes · 6 robots · 2 ports · 1 robot per port per turn. Robots may share nodes and edges.')

planner_label = 'full_information_central' if 'full_information_central' in groups else 'coordinated'
labels = ['threshold', 'early', 'reserve', planner_label, 'central']
names = ['Threshold', 'Early', 'Reserve',
         'Full-info planner' if planner_label == 'full_information_central' else 'Legacy coordination',
         'Central layout']
# Older committed evidence used the prior `coordinated` heuristic.  Preserve
# figure regeneration for that historical CSV while new experiments use the
# clearer full-information planner label.
stats = [metric(l, 'total_value') for l in labels]
fig, ax = plt.subplots(figsize=(12, 7))
fig.subplots_adjust(left=.11, right=.97, top=.86, bottom=.2)
ax.bar(names, [v[0] for v in stats], yerr=[v[1] for v in stats], color=BLUE, capsize=7, width=.65)
for i, (m, ci) in enumerate(stats):
    ax.text(i, m+ci+5, f'{m:.1f}', ha='center', fontsize=16, weight='bold')
ax.set(title='On-time task value by policy and layout', ylabel='Total task value (points)', ylim=(0, 260))
ax.yaxis.grid(True, color='#E1E7EC'); ax.set_axisbelow(True)
note = ('The full-information planner jointly routes and books chargers using private fleet state; it is a greedy comparator, not an optimum.'
        if planner_label == 'full_information_central' else
        'This historical CSV uses the retired coordination heuristic; rerun the experiment for the full-information planner.')
save(fig, '02_policy_and_layout_results', '30 matched seeds. Error bars: mean ± 1.96 × sample standard error.\n' + note)

scenarios = [('attack_A', 'A', 'reserve'), ('attack_B', 'B', 'reserve'),
             ('release_A', 'A', 'honest_release'), ('release_B', 'B', 'honest_release')]
effects = []
for label, attacker, base in scenarios:
    honest = {r['seed']: r for r in groups[base]}
    victim = 'B' if attacker == 'A' else 'A'
    gain = estimate(float(r[f'{attacker}_payoff'])-float(honest[r['seed']][f'{attacker}_payoff']) for r in groups[label])
    loss = estimate(10*(float(honest[r['seed']][f'{victim}_completed'])-float(r[f'{victim}_completed'])) for r in groups[label])
    effects.append((gain, loss))
fig, axes = plt.subplots(1, 2, figsize=(15, 7), sharey=True)
fig.subplots_adjust(left=.17, right=.96, top=.84, bottom=.2, wspace=.25)
for col, (ax, title, color) in enumerate(zip(axes, ['Attacker payoff gain', 'Victim task value loss'], [BLUE, ORANGE])):
    ms = [e[col][0] for e in effects]; cis = [e[col][1] for e in effects]
    ax.errorbar(ms, range(4), xerr=cis, fmt='o', color=color, markersize=9, capsize=6, lw=2)
    ax.axvline(0, color='#748392', lw=1, linestyle='--')
    ax.set(yticks=range(4), yticklabels=['A attacks\nNo release', 'B attacks\nNo release', 'A attacks\nWith release', 'B attacks\nWith release'], xlabel='Points', title=title, ylim=(3.6, -.6))
    ax.xaxis.grid(True, color='#E1E7EC'); ax.set_axisbelow(True)
fig.suptitle('Paired attack effects', fontsize=24, weight='bold')
save(fig, '03_paired_attack_effects', '30 matched seeds. Each attack is compared with honest play under the same defense.\nError bars: mean ± 1.96 × sample standard error. Negative gains and losses are possible.')

fig, axes = plt.subplots(1, 2, figsize=(15, 7))
fig.subplots_adjust(left=.08, right=.97, top=.81, bottom=.23, wspace=.3)
for ax, key, title, ylim in zip(axes, ['wasted_slots', 'total_value'], ['Blocked no-show slots per game', 'On-time task value (points)'], [(0, 6.1), (0, 250)]):
    for offset, suffix, caption, color in [(-.19, 'attack', 'No release', ORANGE), (.19, 'release', 'Automatic release', GREEN)]:
        stats = [metric(f'{suffix}_{f}', key) for f in ['A', 'B']]
        xs = [i+offset for i in range(2)]
        ax.bar(xs, [s[0] for s in stats], .36, yerr=[s[1] for s in stats], capsize=5, color=color, label=caption)
        for x, (m, ci) in zip(xs, stats):
            ax.text(x, m+ci+(ylim[1]*.025), f'{m:.2f}' if key=='wasted_slots' else f'{m:.1f}', ha='center', fontsize=13, weight='bold')
    ax.set(xticks=[0, 1], xticklabels=['A attacks', 'B attacks'], title=title, ylim=ylim)
    ax.yaxis.grid(True, color='#E1E7EC'); ax.set_axisbelow(True)
handles, captions = axes[0].get_legend_handles_labels()
fig.legend(handles, captions, loc='lower center', bbox_to_anchor=(.5, .105), ncol=2, frameon=False)
fig.suptitle('Automatic release changes blocked slots and delivery outcomes differently', fontsize=21, weight='bold')
save(fig, '04_automatic_release_results', '30 matched seeds. Error bars: mean ± 1.96 × sample standard error.\nBlocked slots count absent reservation owners even when nobody else requests service. Release sets that metric to zero.')
print(f'Saved four figures as PNG and editable SVG in {OUT}')
