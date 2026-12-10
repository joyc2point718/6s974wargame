"""Run a trace or paired-seed experiments: python -m warehouse --help."""
import argparse
import csv
import json
from pathlib import Path
import random
from statistics import mean, stdev
from .model import Config, Game, LAYOUTS
from .policies import ACTIVE_ATTACK_POLICIES, POLICIES, ATTACK_POLICIES, DEFENSE_POLICIES
from .learning import Exp3, normalize_reward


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
    demo.add_argument('--attack-policy', choices=ATTACK_POLICIES, default='reservation_snipe',
        help='reservation_snipe and opportunistic_hoard are active; blind/targeted hoard are deprecated')
    defense = demo.add_mutually_exclusive_group()
    defense.add_argument('--release', action='store_true', help='release every missed reservation')
    defense.add_argument('--release-tokens', type=int, default=0,
        help='finite defender tokens for releasing protected missed reservations')
    demo.add_argument('--defense-policy', choices=DEFENSE_POLICIES, default='absent_first')
    demo.add_argument('--defender', choices=('A', 'B'), default='B',
        help='fleet aligned with finite token defense')
    demo.add_argument('--layout', choices=LAYOUTS, default='distributed')
    demo.add_argument('--centralized', action='store_true',
        help='use the full-information central-planner benchmark (ignores fleet policies)')
    demo.add_argument('--out', type=Path, default=Path('results/demo.json'))
    exp = sub.add_parser('experiment', help='matched-seed policy, attack, defense, layout comparison')
    exp.add_argument('--seeds', type=int, default=30)
    exp.add_argument('--start-seed', type=int, default=0)
    exp.add_argument('--out', type=Path, default=Path('results'))
    exp.add_argument('--attack-policy', choices=ATTACK_POLICIES, default='reservation_snipe',
        help='reservation attack used in attack scenarios')
    exp.add_argument('--defense-policy', choices=DEFENSE_POLICIES, default='absent_first',
        help='token allocation policy used in defense scenarios')
    exp.add_argument('--defender', choices=('A', 'B'), default='B')
    matchups = sub.add_parser('matchups', help='policy-pair payoff matrices across attack and defense conditions')
    matchups.add_argument('--seeds', type=int, default=30)
    matchups.add_argument('--start-seed', type=int, default=0)
    matchups.add_argument('--release-tokens', type=int, default=5,
        help='finite token budget in defended attack conditions')
    matchups.add_argument('--out', type=Path, default=Path('results/matchups'))
    study = sub.add_parser('attack-study',
        help='matched token-budget sweep and paired attack-effectiveness report')
    study.add_argument('--seeds', type=int, default=100)
    study.add_argument('--start-seed', type=int, default=0)
    study.add_argument('--attacker-gameplay', choices=POLICIES, default='reserve')
    study.add_argument('--defender-gameplay', choices=POLICIES, default='reserve')
    study.add_argument('--attack-policies', nargs='+', choices=ACTIVE_ATTACK_POLICIES,
        default=ACTIVE_ATTACK_POLICIES)
    study.add_argument('--defense-policies', nargs='+', choices=DEFENSE_POLICIES,
        default=DEFENSE_POLICIES)
    study.add_argument('--token-budgets', nargs='+', type=int, default=(0, 1, 2, 5, 8),
        help='non-negative release-token budgets; zero is the no-defense control')
    study.add_argument('--attack-budget', type=int, default=5)
    study.add_argument('--out', type=Path, default=Path('results/attack_study'))
    layouts = sub.add_parser('layout-study',
        help='matched layout-by-competition comparison')
    layouts.add_argument('--seeds', type=int, default=100)
    layouts.add_argument('--start-seed', type=int, default=0)
    layouts.add_argument('--gameplay-policy', choices=POLICIES, default='reserve')
    layouts.add_argument('--layouts', nargs='+',
        choices=('distributed_center', 'distributed_corners', 'centralized', 'hybrid'),
        default=('distributed_center', 'distributed_corners', 'centralized', 'hybrid'))
    layouts.add_argument('--out', type=Path, default=Path('results/layout_study'))
    learn = sub.add_parser('learn', help='train and freeze an Exp3 policy selector')
    learn.add_argument('--episodes', type=int, default=100)
    learn.add_argument('--train-start-seed', type=int, default=0)
    learn.add_argument('--eval-seeds', type=int, default=30)
    learn.add_argument('--eval-start-seed', type=int, default=10000)
    learn.add_argument('--learner', choices=('A', 'B'), default='A')
    opponents = learn.add_mutually_exclusive_group()
    opponents.add_argument('--opponent-policy', choices=POLICIES, default='reserve',
        help='one fixed policy for the non-learning fleet')
    opponents.add_argument('--opponent-policies', nargs='+', choices=POLICIES,
        help='sample one of these policies uniformly for the non-learning fleet each game')
    learn.add_argument('--attacker', choices=('A', 'B'))
    learn.add_argument('--attack-policy', choices=ATTACK_POLICIES, default='reservation_snipe')
    learn.add_argument('--release-tokens', type=int, default=0)
    learn.add_argument('--defense-policy', choices=DEFENSE_POLICIES, default='absent_first')
    learn.add_argument('--defender', choices=('A', 'B'), default='B')
    learn.add_argument('--gamma', type=float, default=.07)
    learn.add_argument('--reward-min', type=float, default=-250)
    learn.add_argument('--reward-max', type=float, default=500)
    learn.add_argument('--seed', type=int, default=0, help='Exp3 sampling seed')
    learn.add_argument('--out', type=Path, default=Path('results/learning'))
    defender_learn = sub.add_parser('learn-defense',
        help='train Exp3 Player 2 gameplay-plus-defense choices against random opponents')
    defender_learn.add_argument('--episodes', type=int, default=500)
    defender_learn.add_argument('--train-start-seed', type=int, default=0)
    defender_learn.add_argument('--eval-seeds', type=int, default=100)
    defender_learn.add_argument('--eval-start-seed', type=int, default=10000)
    defender_learn.add_argument('--opponent-policies', nargs='+', choices=POLICIES,
        default=POLICIES, help='Player 1 gameplay policies sampled uniformly each game')
    defender_learn.add_argument('--attack-policies', nargs='+', choices=ACTIVE_ATTACK_POLICIES,
        default=ACTIVE_ATTACK_POLICIES, help='Player 1 attack policies sampled when it attacks')
    defender_learn.add_argument('--attack-probability', type=float, default=2/3,
        help='probability a random Player 1 opponent attacks; otherwise it is honest')
    defender_learn.add_argument('--release-tokens', type=int, default=5)
    defender_learn.add_argument('--gamma', type=float, default=.07)
    defender_learn.add_argument('--reward-min', type=float, default=-250)
    defender_learn.add_argument('--reward-max', type=float, default=500)
    defender_learn.add_argument('--seed', type=int, default=0, help='Exp3 and opponent-mix seed')
    defender_learn.add_argument('--out', type=Path, default=Path('results/defense_learning'))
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
    if args.command == 'matchups':
        if args.seeds < 2:
            parser.error('--seeds must be at least 2 for uncertainty estimates')
        scenarios = [
            ('honest', 'No attacker or defender', None, None, 0, 'absent_first'),
            ('opportunistic_none', 'Opportunistic hoard · no defense', 'opportunistic_hoard', 'none', 0, 'absent_first'),
            ('opportunistic_absent', 'Opportunistic hoard · absent-first defense', 'opportunistic_hoard', 'absent_first', args.release_tokens, 'absent_first'),
            ('opportunistic_reputation', 'Opportunistic hoard · reputation-first defense', 'opportunistic_hoard', 'reputation_first', args.release_tokens, 'reputation_first'),
            ('snipe_none', 'Reservation snipe · no defense', 'reservation_snipe', 'none', 0, 'absent_first'),
            ('snipe_absent', 'Reservation snipe · absent-first defense', 'reservation_snipe', 'absent_first', args.release_tokens, 'absent_first'),
            ('snipe_reputation', 'Reservation snipe · reputation-first defense', 'reservation_snipe', 'reputation_first', args.release_tokens, 'reputation_first')]
        rows = []
        for key, label, attack_policy, defense, tokens, defense_policy in scenarios:
            for seed in range(args.start_seed, args.start_seed + args.seeds):
                for player_one in POLICIES:
                    for player_two in POLICIES:
                        result = Game(seed, Config(release_tokens=tokens)).run(
                            (player_one, player_two), attacker='A' if attack_policy else None,
                            attack_policy=attack_policy or 'reservation_snipe', defense_policy=defense_policy,
                            defender='B')
                        a, b = result['fleets']['A'], result['fleets']['B']
                        rows.append(dict(scenario=key, condition=label, seed=seed,
                            player_one_policy=player_one, player_two_policy=player_two,
                            attack_policy=attack_policy or 'none', defense_policy=defense,
                            release_tokens=tokens, player_one_payoff=a['payoff'],
                            player_two_payoff=b['payoff'], total_payoff=a['payoff']+b['payoff'],
                            total_task_value=result['total_value'], wasted_slots=result['wasted_slots']))
        metric_names = ('player_one_payoff', 'player_two_payoff', 'total_payoff')
        matrix_rows = []
        for key, label, attack_policy, defense, tokens, defense_policy in scenarios:
            for player_one in POLICIES:
                for player_two in POLICIES:
                    selected = [r for r in rows if r['scenario'] == key and
                        r['player_one_policy'] == player_one and r['player_two_policy'] == player_two]
                    aggregate = dict(scenario=key, condition=label, player_one_policy=player_one,
                        player_two_policy=player_two, attack_policy=attack_policy or 'none',
                        defense_policy=defense, release_tokens=tokens, seeds=len(selected))
                    for metric in metric_names:
                        values = [r[metric] for r in selected]
                        aggregate[f'mean_{metric}'] = mean(values)
                        aggregate[f'ci_{metric}'] = 1.96 * stdev(values) / len(values)**.5
                    matrix_rows.append(aggregate)
        args.out.mkdir(parents=True, exist_ok=True)
        for name, values in [('runs.csv', rows), ('matrix.csv', matrix_rows)]:
            with (args.out/name).open('w', newline='', encoding='utf-8') as stream:
                writer = csv.DictWriter(stream, fieldnames=list(values[0]))
                writer.writeheader()
                writer.writerows(values)
        save_json(args.out/'metadata.json', dict(seeds=args.seeds, start_seed=args.start_seed,
            attacker='A', release_tokens=args.release_tokens,
            defender='B',
            scenarios=[dict(key=key, condition=label, attack_policy=attack or 'none',
                defense_policy=defense) for key, label, attack, defense, _, _ in scenarios],
            policies=list(POLICIES)))
        print(f'Saved {len(rows)} matched games and {len(matrix_rows)} policy-pair summaries to {args.out}')
        return
    if args.command == 'layout-study':
        if args.seeds < 2:
            parser.error('--seeds must be at least 2 for uncertainty estimates')
        layout_configs = dict(distributed_center='distributed',
            distributed_corners='distributed_corners', centralized='central', hybrid='hybrid')
        rows = []
        for layout_label in args.layouts:
            for competition in (False, True):
                for seed in range(args.start_seed, args.start_seed + args.seeds):
                    result = Game(seed, Config(layout=layout_configs[layout_label],
                        competition=competition)).run((args.gameplay_policy, args.gameplay_policy))
                    active = ('A', 'B') if competition else ('A',)
                    fleets = [result['fleets'][fleet] for fleet in active]
                    arrived = sum(fleet['arrived'] for fleet in fleets)
                    completed = sum(fleet['completed'] for fleet in fleets)
                    total_payoff = sum(fleet['payoff'] for fleet in fleets)
                    rows.append(dict(seed=seed, layout=layout_label,
                        configured_layout=layout_configs[layout_label],
                        ports='-'.join(map(str, result['ports'])),
                        competition='competition' if competition else 'solo',
                        active_fleets=len(active), gameplay_policy=args.gameplay_policy,
                        total_task_value=result['total_value'], total_payoff=total_payoff,
                        active_fleet_mean_payoff=total_payoff / len(active),
                        arrived_tasks=arrived, completed_tasks=completed,
                        active_completion_rate=completed / arrived if arrived else 0,
                        min_active_completion_rate=min(fleet['completion_rate'] for fleet in fleets),
                        charging_waits=sum(fleet['wait'] for fleet in fleets),
                        energy=sum(fleet['energy'] for fleet in fleets),
                        charged_slots=result['charged_slots']))
        metric_names = ('total_task_value', 'total_payoff', 'active_fleet_mean_payoff',
            'active_completion_rate', 'min_active_completion_rate', 'charging_waits', 'energy')
        matrix_rows = []
        for layout_label in args.layouts:
            for competition_label in ('solo', 'competition'):
                selected = [row for row in rows if row['layout'] == layout_label and
                            row['competition'] == competition_label]
                aggregate = dict(layout=layout_label, competition=competition_label,
                    gameplay_policy=args.gameplay_policy, seeds=len(selected))
                for metric in metric_names:
                    values = [row[metric] for row in selected]
                    aggregate[f'mean_{metric}'] = mean(values)
                    aggregate[f'ci_{metric}'] = 1.96 * stdev(values) / len(values)**.5
                matrix_rows.append(aggregate)
        args.out.mkdir(parents=True, exist_ok=True)
        for name, values in [('runs.csv', rows), ('matrix.csv', matrix_rows)]:
            with (args.out / name).open('w', newline='', encoding='utf-8') as stream:
                writer = csv.DictWriter(stream, fieldnames=list(values[0]))
                writer.writeheader()
                writer.writerows(values)
        save_json(args.out / 'metadata.json', dict(seeds=args.seeds, start_seed=args.start_seed,
            gameplay_policy=args.gameplay_policy, layouts=list(args.layouts),
            layout_definitions=dict(distributed_center='ports at central nodes 5 and 6',
                distributed_corners='ports at opposite corners 0 and 11',
                centralized='two independent ports co-located at node 5',
                hybrid='mirrored center-plus-corner ports: [5,0] on even seeds, [6,11] on odd seeds'),
            competition_conditions=['solo: Fleet A only', 'competition: Fleets A and B']))
        summary = ['# Layout-by-competition study', '',
            f'{args.seeds} matched seeds with `{args.gameplay_policy}` gameplay policy.',
            'All layouts have two one-robot-per-turn ports. Solo runs suppress Fleet B task arrivals and actions; '
            'use completion rates or mean active-fleet payoff—not raw total value—to compare demand levels.', '',
            '| Layout | Competition | Total task value | Mean active-fleet payoff | Active completion rate | '
            'Minimum active completion | Charging waits | Energy |',
            '|---|---|---:|---:|---:|---:|---:|---:|']
        for row in matrix_rows:
            cell = lambda metric: f"{row[f'mean_{metric}']:.3f} ± {row[f'ci_{metric}']:.3f}"
            summary.append('| {layout} | {competition} | {value} | {payoff} | {completion} | {minimum} | {waits} | {energy} |'.format(
                **row, value=cell('total_task_value'), payoff=cell('active_fleet_mean_payoff'),
                completion=cell('active_completion_rate'), minimum=cell('min_active_completion_rate'),
                waits=cell('charging_waits'), energy=cell('energy')))
        (args.out / 'summary.md').write_text('\n'.join(summary) + '\n', encoding='utf-8')
        print(f'Saved {len(rows)} matched runs and {len(matrix_rows)} layout-condition summaries to {args.out}')
        return
    if args.command == 'attack-study':
        if args.seeds < 2:
            parser.error('--seeds must be at least 2 for uncertainty estimates')
        if args.attack_budget < 0 or any(budget < 0 for budget in args.token_budgets):
            parser.error('--attack-budget and --token-budgets must be non-negative')
        budgets = tuple(sorted({0, *args.token_budgets}))
        # A zero budget has no allocation policy, so include it once rather
        # than duplicating identical absent/reputation rows.
        conditions = [(0, 'none')] + [(budget, defense)
            for budget in budgets if budget > 0 for defense in args.defense_policies]
        estimate = lambda values: (mean(values), 1.96 * stdev(values) / len(values)**.5)
        raw_rows = []
        paired = {}
        for attack_policy in args.attack_policies:
            for tokens, defense_policy in conditions:
                for seed in range(args.start_seed, args.start_seed + args.seeds):
                    config = Config(release_tokens=tokens, attack_budget=args.attack_budget)
                    common = dict(seed=seed, attack_policy=attack_policy,
                        defense_policy=defense_policy, token_budget=tokens,
                        attacker_gameplay=args.attacker_gameplay,
                        defender_gameplay=args.defender_gameplay,
                        attack_budget=args.attack_budget)
                    for mode in ('honest', 'attack'):
                        result = Game(seed, config).run(
                            (args.attacker_gameplay, args.defender_gameplay),
                            attacker='A' if mode == 'attack' else None,
                            attack_policy=attack_policy, defense_policy=(defense_policy
                                if defense_policy != 'none' else 'absent_first'), defender='B')
                        attacker, defender = result['fleets']['A'], result['fleets']['B']
                        row = dict(**common, mode=mode,
                            attacker_payoff=attacker['payoff'], defender_payoff=defender['payoff'],
                            total_payoff=attacker['payoff'] + defender['payoff'],
                            total_task_value=result['total_value'],
                            attack_attempts=attacker['attacks'], no_shows=result['no_shows'],
                            wasted_slots=result['wasted_slots'], charged_slots=result['charged_slots'],
                            tokens_allocated=result['defense']['tokens_allocated'],
                            defense_interventions=result['defense']['interventions'])
                        raw_rows.append(row)
                        paired[attack_policy, defense_policy, tokens, seed, mode] = row

        effect_rows = []
        for attack_policy in args.attack_policies:
            no_defense_losses = {}
            for seed in range(args.start_seed, args.start_seed + args.seeds):
                honest = paired[attack_policy, 'none', 0, seed, 'honest']
                attacked = paired[attack_policy, 'none', 0, seed, 'attack']
                no_defense_losses[seed] = honest['defender_payoff'] - attacked['defender_payoff']
            for tokens, defense_policy in conditions:
                paired_rows = [(paired[attack_policy, defense_policy, tokens, seed, 'honest'],
                                paired[attack_policy, defense_policy, tokens, seed, 'attack'])
                               for seed in range(args.start_seed, args.start_seed + args.seeds)]
                def paired_metric(function):
                    return [function(honest, attacked) for honest, attacked in paired_rows]
                metrics = {
                    'attacker_payoff_gain': paired_metric(lambda h, a: a['attacker_payoff'] - h['attacker_payoff']),
                    'defender_payoff_loss': paired_metric(lambda h, a: h['defender_payoff'] - a['defender_payoff']),
                    'total_payoff_loss': paired_metric(lambda h, a: h['total_payoff'] - a['total_payoff']),
                    'task_value_loss': paired_metric(lambda h, a: h['total_task_value'] - a['total_task_value']),
                    'attacks_attempted': [attacked['attack_attempts'] for _, attacked in paired_rows],
                    'no_shows': [attacked['no_shows'] for _, attacked in paired_rows],
                    'wasted_slots': [attacked['wasted_slots'] for _, attacked in paired_rows],
                    'tokens_allocated': [attacked['tokens_allocated'] for _, attacked in paired_rows],
                    'defense_interventions': [attacked['defense_interventions'] for _, attacked in paired_rows],
                    'defender_loss_reduction': [no_defense_losses[seed] - (honest['defender_payoff'] - attacked['defender_payoff'])
                        for seed, (honest, attacked) in zip(range(args.start_seed, args.start_seed + args.seeds), paired_rows)]}
                row = dict(attack_policy=attack_policy, defense_policy=defense_policy,
                    token_budget=tokens, seeds=args.seeds)
                for name, values in metrics.items():
                    row[f'mean_{name}'], row[f'ci_{name}'] = estimate(values)
                effect_rows.append(row)

        args.out.mkdir(parents=True, exist_ok=True)
        for name, rows in [('runs.csv', raw_rows), ('effects.csv', effect_rows)]:
            with (args.out / name).open('w', newline='', encoding='utf-8') as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
        save_json(args.out / 'metadata.json', dict(seeds=args.seeds, start_seed=args.start_seed,
            attacker='A', defender='B', attacker_gameplay=args.attacker_gameplay,
            defender_gameplay=args.defender_gameplay, attack_policies=list(args.attack_policies),
            defense_policies=list(args.defense_policies), token_budgets=list(budgets),
            attack_budget=args.attack_budget,
            conditions=[dict(token_budget=tokens, defense_policy=policy)
                for tokens, policy in conditions]))
        summary = ['# Attack-effectiveness and token-budget sweep', '',
            f'{args.seeds} matched seeds, Player 1 / Fleet A attacks and Player 2 / Fleet B is defended.',
            'Every attack run is paired with an honest run on the same seed, attack budget, '
            'and defender configuration. Positive loss means the attack reduced that outcome.', '',
            '| Attack | Defense | Tokens | Attacker payoff gain | Defender payoff loss | Total payoff loss | '
            'Defender loss reduction vs no defense | Attacks | Wasted slots | Tokens used | Releases |',
            '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
        for row in effect_rows:
            cell = lambda name: f"{row[f'mean_{name}']:.2f} ± {row[f'ci_{name}']:.2f}"
            summary.append('| {attack_policy} | {defense_policy} | {token_budget} | {gain} | {loss} | {total} | '
                '{recovery} | {attempts} | {wasted} | {allocated} | {interventions} |'.format(
                    **row, gain=cell('attacker_payoff_gain'), loss=cell('defender_payoff_loss'),
                    total=cell('total_payoff_loss'), recovery=cell('defender_loss_reduction'),
                    attempts=cell('attacks_attempted'), wasted=cell('wasted_slots'),
                    allocated=cell('tokens_allocated'), interventions=cell('defense_interventions')))
        (args.out / 'summary.md').write_text('\n'.join(summary) + '\n', encoding='utf-8')
        print(f'Saved {len(raw_rows)} matched runs and {len(effect_rows)} attack-effect summaries to {args.out}')
        return
    if args.command == 'learn-defense':
        if args.episodes < 1 or args.eval_seeds < 2:
            parser.error('--episodes must be positive and --eval-seeds must be at least 2')
        if not 0 <= args.attack_probability <= 1:
            parser.error('--attack-probability must be in [0, 1]')
        train_seeds = range(args.train_start_seed, args.train_start_seed + args.episodes)
        evaluation_seeds = range(args.eval_start_seed, args.eval_start_seed + args.eval_seeds)
        if set(train_seeds).intersection(evaluation_seeds):
            parser.error('training and evaluation seed ranges must not overlap')
        defense_choices = ('none',) + DEFENSE_POLICIES
        arms = tuple(f'{policy}|{defense}' for policy in POLICIES for defense in defense_choices)
        try:
            learner = Exp3(arms, gamma=args.gamma, seed=args.seed)
            normalize_reward(0, args.reward_min, args.reward_max)
            Config(release_tokens=args.release_tokens)
        except ValueError as error:
            parser.error(str(error))

        def split_arm(arm):
            return arm.split('|', 1)

        def environment(seed, rng):
            opponent_policy = rng.choice(args.opponent_policies)
            attack_policy = rng.choice(args.attack_policies) if rng.random() < args.attack_probability else 'none'
            return dict(seed=seed, opponent_policy=opponent_policy, attack_policy=attack_policy)

        def play(arm, env):
            policy, defense = split_arm(arm)
            tokens = args.release_tokens if defense != 'none' else 0
            result = Game(env['seed'], Config(release_tokens=tokens)).run(
                (env['opponent_policy'], policy),
                attacker='A' if env['attack_policy'] != 'none' else None,
                attack_policy=env['attack_policy'] if env['attack_policy'] != 'none' else 'reservation_snipe',
                defense_policy=defense if defense != 'none' else 'absent_first', defender='B')
            return result['fleets']['B']['payoff'], result

        args.out.mkdir(parents=True, exist_ok=True)
        train_rng = random.Random(args.seed + 400000)
        train_rows = []
        for episode, seed in enumerate(train_seeds):
            env = environment(seed, train_rng)
            arm, probability = learner.choose()
            payoff, _ = play(arm, env)
            reward = normalize_reward(payoff, args.reward_min, args.reward_max)
            learner.update(arm, probability, reward)
            policy, defense = split_arm(arm)
            train_rows.append(dict(episode=episode, **env, gameplay_policy=policy,
                defense_policy=defense, selection_probability=probability,
                payoff=payoff, reward=reward))
        frozen = learner.snapshot()
        evaluation_rng = random.Random(args.seed + 500000)
        environments = [environment(seed, evaluation_rng) for seed in evaluation_seeds]
        evaluation_rows = []
        for episode, env in enumerate(environments):
            arm, probability = learner.choose()
            payoff, result = play(arm, env)
            policy, defense = split_arm(arm)
            evaluation_rows.append(dict(episode=episode, **env, gameplay_policy=policy,
                defense_policy=defense, frozen_probability=probability, payoff=payoff,
                total_payoff=result['fleets']['A']['payoff'] + payoff,
                completion_rate=result['fleets']['B']['completion_rate']))
        baseline_rows = []
        for arm in arms:
            policy, defense = split_arm(arm)
            for episode, env in enumerate(environments):
                payoff, result = play(arm, env)
                baseline_rows.append(dict(strategy=arm, episode=episode, **env,
                    gameplay_policy=policy, defense_policy=defense, payoff=payoff,
                    total_payoff=result['fleets']['A']['payoff'] + payoff,
                    completion_rate=result['fleets']['B']['completion_rate']))
        comparison_rows = []
        for strategy, values in [('exp3_sampled', evaluation_rows)] + [
                (arm, [row for row in baseline_rows if row['strategy'] == arm]) for arm in arms]:
            payoffs = [row['payoff'] for row in values]
            totals = [row['total_payoff'] for row in values]
            comparison_rows.append(dict(strategy=strategy, games=len(values),
                mean_payoff=mean(payoffs), ci_payoff=1.96*stdev(payoffs)/len(payoffs)**.5,
                mean_total_payoff=mean(totals), ci_total_payoff=1.96*stdev(totals)/len(totals)**.5))
        for name, values in [('training.csv', train_rows), ('evaluation.csv', evaluation_rows),
                             ('baseline_runs.csv', baseline_rows), ('strategy_comparison.csv', comparison_rows)]:
            with (args.out/name).open('w', newline='', encoding='utf-8') as stream:
                writer = csv.DictWriter(stream, fieldnames=list(values[0]))
                writer.writeheader()
                writer.writerows(values)
        save_json(args.out/'metadata.json', dict(learner_fleet='B', arms=list(arms),
            opponent_policies=list(args.opponent_policies), attack_policies=list(args.attack_policies),
            attack_probability=args.attack_probability, release_tokens=args.release_tokens,
            train_seeds=[args.train_start_seed, args.train_start_seed+args.episodes-1],
            evaluation_seeds=[args.eval_start_seed, args.eval_start_seed+args.eval_seeds-1],
            reward_range=[args.reward_min, args.reward_max], frozen=frozen))
        ranking = sorted(comparison_rows, key=lambda row: row['mean_payoff'], reverse=True)
        summary = ['# Defender-learning comparison', '',
            f'{args.eval_seeds} held-out games against one shared seeded random-opponent sequence.',
            'Each fixed strategy is evaluated on every opponent/seed pair; Exp3 is evaluated by sampling its frozen policy.', '',
            '| Strategy | Player 2 payoff | Total payoff |', '|---|---:|---:|']
        for row in ranking:
            summary.append(f"| {row['strategy']} | {row['mean_payoff']:.2f} ± {row['ci_payoff']:.2f} | "
                f"{row['mean_total_payoff']:.2f} ± {row['ci_total_payoff']:.2f} |")
        (args.out/'summary.md').write_text('\n'.join(summary)+'\n', encoding='utf-8')
        print('Frozen Exp3 top arms: ' + ', '.join(
            f'{arm}={frozen["probabilities"][arm]:.3f}'
            for arm in sorted(arms, key=lambda arm: frozen['probabilities'][arm], reverse=True)[:3]))
        print(f'Player 2 evaluation mean payoff: {mean(row["payoff"] for row in evaluation_rows):.2f}')
        print(f'Saved defender-learning evidence: {args.out}')
        return
    if args.command == 'learn':
        if args.episodes < 1 or args.eval_seeds < 1:
            parser.error('--episodes and --eval-seeds must be positive')
        train_seeds = range(args.train_start_seed, args.train_start_seed + args.episodes)
        evaluation_seeds = range(args.eval_start_seed, args.eval_start_seed + args.eval_seeds)
        if set(train_seeds).intersection(evaluation_seeds):
            parser.error('training and evaluation seed ranges must not overlap')
        try:
            learner = Exp3(POLICIES, gamma=args.gamma, seed=args.seed)
            normalize_reward(0, args.reward_min, args.reward_max)
            config = Config(release_tokens=args.release_tokens)
        except ValueError as error:
            parser.error(str(error))
        opponent_choices = tuple(args.opponent_policies or (args.opponent_policy,))
        opponent_rng = random.Random(args.seed + 300000)
        args.out.mkdir(parents=True, exist_ok=True)
        train_rows = []
        for episode, seed in enumerate(train_seeds):
            policy, probability = learner.choose()
            opponent_policy = opponent_rng.choice(opponent_choices)
            policies = (policy, opponent_policy) if args.learner == 'A' else (opponent_policy, policy)
            result = Game(seed, config).run(policies, attacker=args.attacker,
                attack_policy=args.attack_policy, defense_policy=args.defense_policy,
                defender=args.defender)
            payoff = result['fleets'][args.learner]['payoff']
            reward = normalize_reward(payoff, args.reward_min, args.reward_max)
            learner.update(policy, probability, reward)
            train_rows.append(dict(episode=episode, seed=seed, policy=policy,
                opponent_policy=opponent_policy,
                selection_probability=probability, payoff=payoff, reward=reward,
                **{f'weight_{arm}': learner.weights[arm] for arm in POLICIES}))
        frozen = learner.snapshot()
        evaluation_rows = []
        for episode, seed in enumerate(evaluation_seeds):
            policy, probability = learner.choose()
            opponent_policy = opponent_rng.choice(opponent_choices)
            policies = (policy, opponent_policy) if args.learner == 'A' else (opponent_policy, policy)
            result = Game(seed, config).run(policies, attacker=args.attacker,
                attack_policy=args.attack_policy, defense_policy=args.defense_policy,
                defender=args.defender)
            evaluation_rows.append(dict(episode=episode, seed=seed, policy=policy,
                opponent_policy=opponent_policy,
                frozen_probability=probability, payoff=result['fleets'][args.learner]['payoff'],
                total_value=result['total_value'], completion_rate=result['fleets'][args.learner]['completion_rate'],
                **{f'probability_{arm}': frozen['probabilities'][arm] for arm in POLICIES}))
        for name, rows in [('training.csv', train_rows), ('evaluation.csv', evaluation_rows)]:
            with (args.out/name).open('w', newline='', encoding='utf-8') as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
        save_json(args.out/'metadata.json', dict(learner_fleet=args.learner,
            opponent_policies=list(opponent_choices),
            opponent_selection='uniform_random_each_episode' if args.opponent_policies else 'fixed',
            attacker=args.attacker, attack_policy=args.attack_policy,
            defense_policy=args.defense_policy, defender=args.defender,
            train_seeds=[args.train_start_seed, args.train_start_seed+args.episodes-1],
            evaluation_seeds=[args.eval_start_seed, args.eval_start_seed+args.eval_seeds-1],
            reward_range=[args.reward_min, args.reward_max], release_tokens=args.release_tokens,
            frozen=frozen))
        print('Frozen Exp3 probabilities: ' + ', '.join(
            f'{arm}={frozen["probabilities"][arm]:.3f}' for arm in POLICIES))
        print(f'Evaluation mean payoff ({args.learner}): {mean(r["payoff"] for r in evaluation_rows):.2f}')
        print(f'Saved learning evidence: {args.out}')
        return
    if args.command=='demo':
        game = Game(args.seed,Config(release_missed=args.release,
            release_tokens=args.release_tokens, layout=args.layout))
        if args.centralized and args.attacker:
            parser.error('--centralized cannot be combined with --attacker')
        result = game.run((args.policy_a,args.policy_b),attacker=args.attacker, coordinated=args.centralized,
            attack_policy=args.attack_policy, defense_policy=args.defense_policy,
            defender=args.defender)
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
        ('threshold',('threshold','threshold'),None,False,0,False,'distributed'),
        ('early',('early','early'),None,False,0,False,'distributed'),
        ('reserve',('reserve','reserve'),None,False,0,False,'distributed'),
        ('full_information_central',('threshold','threshold'),None,False,0,True,'distributed'),
        ('honest_release',('reserve','reserve'),None,True,0,False,'distributed'),
        ('attack_A',('reserve','reserve'),'A',False,0,False,'distributed'),
        ('attack_B',('reserve','reserve'),'B',False,0,False,'distributed'),
        ('tokens_A',('reserve','reserve'),'A',False,5,False,'distributed'),
        ('tokens_B',('reserve','reserve'),'B',False,5,False,'distributed'),
        ('release_A',('reserve','reserve'),'A',True,0,False,'distributed'),
        ('release_B',('reserve','reserve'),'B',True,0,False,'distributed'),
        ('central',('reserve','reserve'),None,False,0,False,'central')]
    rows, by_key = [], {}
    for label, policies, attacker, release, tokens, coord, layout in scenarios:
        for seed in range(args.start_seed,args.start_seed+args.seeds):
            result = Game(seed,Config(release_missed=release,release_tokens=tokens,
                layout=layout)).run(policies,attacker,coord,args.attack_policy,args.defense_policy,
                args.defender)
            row = dict(scenario=label, planner=result['planner'], seed=seed,total_value=result['total_value'],
                min_completion_rate=result['min_completion_rate'],wasted_slots=result['wasted_slots'],
                no_shows=result['no_shows'],charged_slots=result['charged_slots'],
                defense_tokens_allocated=result['defense']['tokens_allocated'],
                defense_interventions=result['defense']['interventions'])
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
        ('full_information_central jointly routes both fleets and allocates charger bookings using their '
         'private tasks and batteries; it is an information-advantaged receding-horizon heuristic, not a decentralized policy or an optimum.'),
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
                                    ('tokens_A','A','reserve'),('tokens_B','B','reserve'),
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
        config=Config().__dict__,attack_policy=args.attack_policy,
        defense_policy=args.defense_policy,defender=args.defender,
        scenario_names=[s[0] for s in scenarios]))
    print('\n'.join(summary))


if __name__=='__main__':
    main()
