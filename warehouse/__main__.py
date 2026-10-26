"""Run a trace or paired-seed experiments: python -m warehouse --help."""
import argparse
import csv
import json
from pathlib import Path
from statistics import mean, stdev
from .model import Config, Game
from .policies import POLICIES


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2)+'\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    demo = sub.add_parser('demo', help='one complete game and readable event trace')
    demo.add_argument('--seed', type=int, default=0)
    demo.add_argument('--policy-a', choices=POLICIES, default='reserve')
    demo.add_argument('--policy-b', choices=POLICIES, default='threshold')
    demo.add_argument('--attacker', choices=('A','B'))
    demo.add_argument('--release', action='store_true')
    demo.add_argument('--layout', choices=('distributed','central'), default='distributed')
    demo.add_argument('--out', type=Path, default=Path('results/demo.json'))
    exp = sub.add_parser('experiment', help='matched-seed policy, attack, defense, layout comparison')
    exp.add_argument('--seeds', type=int, default=30)
    exp.add_argument('--start-seed', type=int, default=0)
    exp.add_argument('--out', type=Path, default=Path('results'))
    viz = sub.add_parser('visualize', help='build an offline HTML replay and experiment charts')
    viz.add_argument('--trace', type=Path, default=Path('examples/demo.json'))
    viz.add_argument('--runs', type=Path, help='optional experiment runs.csv')
    viz.add_argument('--out', type=Path, default=Path('results/viewer.html'))
    viz.add_argument('--open', action='store_true', help='open the generated file in your default browser')
    args = parser.parse_args()
    if args.command == 'visualize':
        from .visualization import write_visualization
        try:
            path = write_visualization(args.trace, args.runs, args.out)
        except (OSError, ValueError) as error:
            parser.error(str(error))
        print(f'Open in your browser: {path.resolve()}')
        if args.open:
            import webbrowser
            webbrowser.open(path.resolve().as_uri())
        return
    if args.command=='demo':
        game = Game(args.seed,Config(release_missed=args.release,layout=args.layout))
        result = game.run((args.policy_a,args.policy_b),attacker=args.attacker)
        save_json(args.out, dict(result=result,trace=game.trace))
        for step in game.trace:
            if step['events']:
                print(f"t={step['t']:02d}: " + '; '.join(step['events']))
        print(json.dumps(result,indent=2))
        print(f'Saved trace: {args.out}')
        return
    if args.seeds < 2:
        parser.error('--seeds must be at least 2 for uncertainty estimates')
    scenarios = [
        ('threshold',('threshold','threshold'),None,False,False,'distributed'),
        ('early',('early','early'),None,False,False,'distributed'),
        ('reserve',('reserve','reserve'),None,False,False,'distributed'),
        ('coordinated',('early','early'),None,False,True,'distributed'),
        ('honest_release',('reserve','reserve'),None,True,False,'distributed'),
        ('attack_A',('reserve','reserve'),'A',False,False,'distributed'),
        ('attack_B',('reserve','reserve'),'B',False,False,'distributed'),
        ('release_A',('reserve','reserve'),'A',True,False,'distributed'),
        ('release_B',('reserve','reserve'),'B',True,False,'distributed'),
        ('central',('reserve','reserve'),None,False,False,'central')]
    rows, by_key = [], {}
    for label, policies, attacker, release, coord, layout in scenarios:
        for seed in range(args.start_seed,args.start_seed+args.seeds):
            result = Game(seed,Config(release_missed=release,layout=layout)).run(policies,attacker,coord)
            row = dict(scenario=label,seed=seed,total_value=result['total_value'],
                min_completion_rate=result['min_completion_rate'],wasted_slots=result['wasted_slots'],
                no_shows=result['no_shows'],charged_slots=result['charged_slots'])
            for f,s in result['fleets'].items():
                row.update({f'{f}_{k}':v for k,v in s.items()})
            rows.append(row)
            by_key[label,seed] = row
    args.out.mkdir(parents=True,exist_ok=True)
    with (args.out/'runs.csv').open('w',newline='') as stream:
        writer = csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = ['# Preliminary results','',f'{args.seeds} matched seeds, starting at {args.start_seed}.',
        'Intervals are mean ± 1.96 × sample standard error (normal approximation).',
        'These are heuristic comparisons, not equilibrium or optimality claims.','',
        '| Scenario | Total task value | Minimum fleet completion rate | Wasted slots |',
        '|---|---:|---:|---:|']
    def estimate(values):
        return f'{mean(values):.2f} ± {1.96*stdev(values)/len(values)**.5:.2f}'
    for label,*_ in scenarios:
        selected = [r for r in rows if r['scenario']==label]
        summary.append('| '+label+' | '+' | '.join(estimate([r[k] for r in selected])
            for k in ('total_value','min_completion_rate','wasted_slots'))+' |')
    summary.extend(['','## Paired attack effects','',
        'Payoff gain = attacker payoff minus its same-seed honest payoff. Victim loss = honest task value minus attacked task value. Negative values are possible.','',
        '| Scenario | Attacker payoff gain | Victim task value loss |','|---|---:|---:|'])
    for label,attacker,baseline in [('attack_A','A','reserve'),('attack_B','B','reserve'),
                                    ('release_A','A','honest_release'),('release_B','B','honest_release')]:
        victim = 'B' if attacker=='A' else 'A'
        gains, losses = [], []
        for seed in range(args.start_seed,args.start_seed+args.seeds):
            attacked, honest = by_key[label,seed],by_key[baseline,seed]
            gains.append(attacked[f'{attacker}_payoff']-honest[f'{attacker}_payoff'])
            losses.append(10*(honest[f'{victim}_completed']-attacked[f'{victim}_completed']))
        summary.append(f'| {label} | {estimate(gains)} | {estimate(losses)} |')
    (args.out/'summary.md').write_text('\n'.join(summary)+'\n', encoding='utf-8')
    save_json(args.out/'metadata.json',dict(seeds=args.seeds,start_seed=args.start_seed,
        config=Config().__dict__,scenario_names=[s[0] for s in scenarios]))
    print('\n'.join(summary))


if __name__=='__main__':
    main()
