# Competing Robot Fleets Sharing Limited Charging Stations

Runnable 6.S974 wargame prototype. It requires Python 3.10+ and no packages
for simulation, testing, or the offline replay viewer. Optional plotting scripts
require `matplotlib`.

## Model

Two competing fleets, A and B, each operate three delivery robots on a 3×4
warehouse grid for 50 turns. Each fleet receives private pickup-and-delivery
tasks with deadlines. Robots must share two charger ports, creating congestion
and an incentive to manipulate the reservation system.

At every turn, each fleet observes only its own robots, batteries, carried
items, and tasks. Charger occupancy and reservation ownership are public;
opponent batteries, tasks, and deadlines are private. Both fleets choose their
actions simultaneously. A robot may move one edge, pick up, drop off, wait, or
charge. Reservations cover upcoming charger slots, but a no-show normally
blocks the port for that turn.

Fleet payoff is:

```
10 × completed tasks − 5 × missed tasks − 0.1 × energy used
```

The available equal-capacity charger layouts are:

- `distributed`: central nodes 5 and 6;
- `distributed_corners`: opposite corners 0 and 11;
- `central`: two independent ports at node 5;
- `hybrid`: one core and one corner port, mirrored across seeds to avoid a
  systematic fleet advantage.

The code is commented where the model departs from ordinary routing: the
reservation rules, decoy attacks, finite-token defense, and full-information
central benchmark are documented in `warehouse/model.py` and
`warehouse/policies.py`.

### Policies

- `threshold`: earliest-deadline task selection; charge below 30% battery or
  when a task is not energy-feasible.
- `early`: same rule, but begins charging below 50% battery.
- `reserve`: threshold routing plus future charger reservations.
- `slack_first`: chooses the task with the least route slack.
- `reservation_aware`: chooses a charger using travel time and publicly visible
  future reservation availability.

Active attacks are `opportunistic_hoard` (an idle high-battery robot makes a
decoy booking near a visible opportunity) and `reservation_snipe` (a priority
decoy races an opponent's incoming booking). `blind_hoard` and `targeted_hoard`
are deprecated legacy policies because they can harm the attacker itself.

The token defenses are `absent_first`, which prioritizes visibly absent
reservers, and `reputation_first`, which prioritizes public no-show history. A
defender has a finite, non-replenishing token budget; a token protects one
current opposing reservation only when the defended fleet is waiting at that
port. If that reservation becomes a no-show, the waiting defended robot can
charge.

## Run one game

Run commands from this project directory. The demo writes a JSON trace and
prints important delivery, charging, and defense events.

```sh
# Honest fleets with different gameplay policies
python -m warehouse demo --seed 0 --policy-a reserve --policy-b threshold

# An attacker using a particular gameplay and attack policy
python -m warehouse demo --seed 0 --policy-a reservation_aware --policy-b reserve \
  --attacker A --attack-policy reservation_snipe

# A finite-token defender aligned with Fleet B
python -m warehouse demo --seed 0 --policy-a reserve --policy-b reservation_aware \
  --attacker A --attack-policy reservation_snipe --release-tokens 5 \
  --defense-policy absent_first

# Change charger placement
python -m warehouse demo --seed 0 --layout distributed_corners
python -m warehouse demo --seed 0 --layout central
python -m warehouse demo --seed 0 --layout hybrid

# Full-information central-planner benchmark
python -m warehouse demo --seed 0 --centralized
```

Use `python -m warehouse demo --help` for all options. The default output is
`results/demo.json`; use `--out PATH` to keep several traces.

To inspect a run visually, generate the self-contained browser replay:

```sh
python -m warehouse visualize --trace results/demo.json --out results/viewer.html
```

Open `results/viewer.html` locally. It shows robot actions and batteries,
reservations, events, and defense-token budget, allocation, releases, and
protected slots turn by turn. The viewer is an observer display; it does not
change what either controller can observe in the game.

## Policy matchups and figures

Evaluate every gameplay-policy pairing under honest play and the active
attack/defense conditions:

```sh
python -m warehouse matchups --seeds 30 --release-tokens 5 --out results/matchups
python tools/make_matchup_figures.py results/matchups/matrix.csv
```

`runs.csv` contains every game. `matrix.csv` reports mean Player 1 payoff,
Player 2 payoff, and total payoff for every policy pair. The figure command
writes PNG and editable SVG heatmaps in `results/matchups/figures/`. Player 1 /
Fleet A is the attacker in attack conditions; Player 2 / Fleet B is the
defended fleet.

## Question 1: Independent fleets versus central planning

```sh
python -m warehouse experiment --seeds 100 --out results/question1
```

Read `results/question1/summary.md`. Compare the decentralized `threshold` and
`reserve` rows (both fleets use the named policy) with
`full_information_central`. The latter jointly assigns current tasks and charger
slots using both fleets' current private state. It is a receding-horizon
heuristic, not an optimal scheduler or a deployable policy under the normal
information boundary.

For an interactive comparison, pass `results/question1/runs.csv` to the viewer:

```sh
python -m warehouse visualize --trace results/demo.json \
  --runs results/question1/runs.csv --out results/question1/viewer.html
```

The viewer's bars are means across matched seeds; whiskers are descriptive 95%
intervals.

## Question 2: Reservation attacks and finite-token defense

```sh
python -m warehouse attack-study --seeds 100 --token-budgets 0 1 2 5 8 \
  --attacker-gameplay reserve --defender-gameplay reserve \
  --out results/question2
python tools/make_attack_study_figures.py results/question2/effects.csv
```

Read `results/question2/summary.md` for the paired, same-seed comparison of an
attack run against an honest run with the same defense configuration.
`effects.csv` includes attacker payoff gain, defender payoff loss, total-payoff
loss, attack attempts, wasted slots, token allocation, release interventions,
and defender-loss recovery relative to no defense. The plotting command creates
PNG and SVG charts in `results/question2/figures/`.

Positive “loss” means the attack reduced the relevant outcome. Positive
“defender loss reduction” means the defense recovered payoff relative to the
zero-token control. Intervals are descriptive rather than significance tests.

## Question 3: Charger location with and without competition

```sh
python -m warehouse layout-study --seeds 100 --gameplay-policy reserve \
  --out results/question3
python tools/make_layout_study_figures.py results/question3/matrix.csv
```

`layout-study` compares all four layouts under one active fleet (`solo`) and two
active fleets (`competition`). Read `results/question3/summary.md` and
`matrix.csv`; the plot command writes PNG and SVG charts in
`results/question3/figures/`.

Raw total task value is larger with two fleets because demand is larger. Compare
`active_completion_rate`, `active_fleet_mean_payoff`, and charging waits when
interpreting solo versus competition.

## Learning agent

`learn-defense` trains an Exp3 selector for Fleet B. It chooses among the 15
gameplay-policy × defense-rule combinations once per game, observes only Fleet
B's final payoff, and updates the sampled choice. It learns a strategy mix for
an opponent population; it does not identify attacks or adapt within a game.

```sh
python -m warehouse learn-defense --episodes 500 --eval-seeds 100 \
  --out results/defense_learning
```

The command writes training data, held-out evaluation data, a fixed-strategy
comparison, and `summary.md` under its output directory.

## Verification and limitations

Run the automated checks with:

```sh
python -m unittest discover -s tests -v
```

All studies use matched seeds so a scenario is compared with the same arrivals
and initial batteries. Reported intervals are normal-approximation descriptive
95% intervals across seeds. This is a simplified testbed: it does not establish
equilibrium behavior, real-world effect sizes, or an optimal central schedule.

Key files:

- `warehouse/model.py`: model, reservations, attacks, defense, and central planner;
- `warehouse/policies.py`: decentralized gameplay and attack policies;
- `warehouse/learning.py`: Exp3 learner;
- `warehouse/__main__.py`: commands and experiment reports;
- `warehouse/viewer.html`: offline replay viewer;
- `tools/`: optional plotting scripts.
