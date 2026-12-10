# Competing Robot Fleets Sharing Limited Charging Stations

Runnable Workshop 1 prototype for Joyce Huang's 6.S974 Fall 2026 wargame.
Python 3.10+; no third-party packages, downloads, or API keys required.

## Figures

Slide-ready PNG and editable SVG figures are in `workshop1/figures/`.
Regenerate them from `examples/runs.csv` with `python tools/make_figures.py`
(requires matplotlib). Running the simulator and HTML viewer still requires
only Python's standard library.

## Quick start

Open a terminal inside the `warehouse-wargame` project folder.
On Windows, use `py` instead of `python` if needed.

```sh
python -m warehouse demo --seed 0
python -m warehouse demo --seed 0 --attacker A --release
python -m warehouse demo --seed 0 --policy-a slack_first --attacker A --attack-policy reservation_snipe
python -m warehouse demo --seed 0 --attacker A --attack-policy reservation_snipe
python -m warehouse demo --seed 0 --attacker A --release-tokens 5
python -m warehouse demo --seed 0 --attacker A --release-tokens 5 --defense-policy reputation_first
python -m warehouse demo --seed 0 --centralized
python -m warehouse experiment --seeds 30
python -m warehouse learn --episodes 100 --eval-seeds 30
python -m warehouse learn-defense --episodes 500 --eval-seeds 100
python -m warehouse learn --episodes 500 --opponent-policies threshold early reserve
python -m warehouse matchups --seeds 30
python -m warehouse attack-study --seeds 100 --token-budgets 0 1 2 5 8
python -m warehouse layout-study --seeds 100
python tools/make_matchup_figures.py results/matchups/matrix.csv
python -m warehouse visualize --runs examples/runs.csv
python -m unittest discover -s tests -v
```

The demo prints deliveries and charger events and writes a complete JSON trace
(robots, actions, tasks, and reservations at every turn). Experiments produce
`results/runs.csv`, `results/summary.md`, and `results/metadata.json`.
Committed `examples/` files show a reproducible run and the 30-seed comparison.
Run `python -m warehouse demo --help` for policy, layout, and output options.

`matchups` evaluates every Player 1 × Player 2 gameplay-policy pair on the
same seeds. It writes raw game rows to `results/matchups/runs.csv` and mean/95%
interval summaries to `results/matchups/matrix.csv`. The seven conditions are:
honest play, then each active attack policy with no defense,
`absent_first`, and `reputation_first` token defense. Player 1 is the attacker
in attack conditions. Run `tools/make_matchup_figures.py` after a matchup run to
produce seven figures, each with Player 1 payoff, Player 2 payoff, and total
payoff heatmaps. Figure generation requires matplotlib.

## Three research questions

Run these commands from the project root. They use fixed matched seeds and
write separate output folders under `results/`. Each `summary.md` is the
quickest human-readable result, while the CSV files retain every run and
aggregate used to calculate it.

```sh
# How much do independent fleets lose relative to central planning?
python -m warehouse experiment --seeds 100 --out results/question1

# Which reservation attacks work, and what token budgets/rules recover loss?
python -m warehouse attack-study --seeds 100 --token-budgets 0 1 2 5 8 \
  --attacker-gameplay reserve --defender-gameplay reserve \
  --out results/question2

# Which charger placement is best alone and under fleet competition?
python -m warehouse layout-study --seeds 100 --gameplay-policy reserve \
  --out results/question3
```

Review the resulting files in an editor or file browser:

- `results/question1/summary.md` — decentralized-policy results and the
  `full_information_central` benchmark.
- `results/question2/summary.md` and `effects.csv` — paired attack gains,
  defender/total losses, token use, releases, and recovery by budget.
- `results/question3/summary.md` and `matrix.csv` — center-distributed,
  corner-distributed, centralized, and hybrid layouts under solo and competitive demand.

Generate visual results after the corresponding studies complete (these plotting
scripts require matplotlib):

```sh
python tools/make_attack_study_figures.py results/question2/effects.csv
python tools/make_layout_study_figures.py results/question3/matrix.csv
```

The scripts write PNG and editable SVG files under each study's `figures/`
folder. For a browser-viewable replay plus Question 1 charts, run:

```sh
python -m warehouse demo --seed 0 --policy-a reserve --policy-b reserve \
  --attacker A --attack-policy reservation_snipe --release-tokens 5 \
  --defense-policy absent_first --out results/question2/demo.json
python -m warehouse visualize --trace results/question2/demo.json \
  --runs results/question1/runs.csv --out results/viewer.html
```

Open `results/viewer.html` locally in a browser. The replay includes the token
budget, remaining and allocated tokens, release interventions, and future
protected slots for every turn. It is illustrative; the Markdown summaries and
CSV aggregates are the evidence for the three questions.

`learn-defense` trains Player 2's Exp3 learner over all 15 combinations of five
gameplay policies and `none`, `absent_first`, or `reputation_first` token
defense. Each episode samples a Player 1 gameplay policy and then an honest or
active-attacker mode from a seeded random opponent sequence. Its held-out
evaluation reuses one identical opponent sequence for the sampled Exp3 strategy
and every fixed strategy, writing a direct average-payoff comparison to
`results/defense_learning/strategy_comparison.csv`.

## Visualization

On Windows, double-click `view.cmd` in the project folder. It generates the
viewer and opens it in your default browser. Alternatively run
`python -m warehouse visualize --runs examples/runs.csv --open`.

Run `python -m warehouse visualize --runs examples/runs.csv`, then open
`results/viewer.html` in a browser. The viewer is a self-contained offline HTML
file with no installation or web server required. It includes a playable 3-by-4
warehouse replay, a turn slider, robot batteries and actions, future charger
reservations, turn events, and task progress. Fleet colors distinguish robots
even when several share a node. The replay is an observer view of both fleets;
it does not change the information available to either controller.

The experiment charts show task value, the lower fleet completion rate, and
wasted reservations, with descriptive 95% intervals across seeds. The paired
attack table uses same-seed honest baselines under the same defense, as in
`summary.md`. The replay and experiment charts are separate evidence: a single
recorded game is not the aggregate experiment.

To visualize new runs:

```sh
python -m warehouse demo --seed 0 --attacker A --release --out results/demo.json
python -m warehouse experiment --seeds 30 --out results
python -m warehouse visualize --trace results/demo.json --runs results/runs.csv
```

Omit `--runs` for a replay alone. Use `--out` to choose the HTML output path.
Regenerate the viewer after changing inputs; the HTML embeds a snapshot of them.

## Model and sequence of play

Nodes 0–11 form a 3-row × 4-column grid, numbered row-major. Horizontal and
vertical neighbors are connected; moving across a row boundary is forbidden.
There are three robots per fleet and 50 turns, numbered 0–49. Each robot carries
one item. Fleets have independent tasks, maximize their own payoff, and do not
collide or obstruct paths. The capacity-matched layouts each have two independent
one-robot-per-turn ports: center-distributed (nodes 5 and 6), corner-distributed
(nodes 0 and 11), centralized (two ports at node 5), and hybrid (a core port and
a corner port, mirrored across seeds). Port IDs are 0 and 1.

1. Each fleet independently receives a task with probability 0.3.
2. Each controller observes its own robots/batteries and pending tasks, plus
   public port occupants and reservation ownership. Opponent tasks, deadlines,
   and batteries are hidden. Both controllers decide before either acts.
3. New booking requests are randomly ordered to break simultaneous ties.
   Existing reservations keep priority. Each robot may request one new slot
   per turn and hold at most two future slots within the next five turns;
   it cannot reserve both ports for the same turn.
4. Each robot moves one edge, picks, drops, waits, or requests charging at its
   current port. A reserved owner has priority. Otherwise the earliest
   continuously waiting charge requester wins, with random ties. A missed
   reservation blocks the port unless automatic release is enabled; then a
   waiting robot can charge immediately. Robots may share a node, but only one
   can charge at each port each turn.
5. Drop-offs on the deadline count as on time. Remaining due tasks expire;
   expired carried goods are removed. Current reservations expire.

Capacity is 20, initial battery is uniform integer 10–20, charge adds 5 up to
capacity, and moving/picking/dropping each costs 1. Waiting/charging cost 0.
Invalid or unaffordable actions do nothing. Fleet payoff is
`10 * completed - 5 * missed - 0.1 * energy`.

Implementation assumptions filling gaps in Deliverable 1: pickup and drop are
uniform distinct grid nodes; deadline slack is uniform integer 10–18 and is
capped at turn 49; initial robot positions are nodes 0/4/8 and 3/7/11. Thus all
created tasks are due within the game, and very late arrivals may be impossible.
Fleet labels represent incoming/outgoing operations abstractly: distinct dock
and storage zones are not modeled. Zero-battery robots away from chargers
remain stranded. An arrival to a port cannot charge until a later turn.
These choices should be varied before treating results as substantive evidence.

## Policies, attacks, defenses

- `threshold`: earliest-deadline feasible task selection; seek a reachable
  charger below 30% battery or if battery cannot cover a task and return to a
  charger. Robots reselect unpicked tasks each turn; carried tasks stay assigned.
- `early`: the same rule with a 50% threshold.
- `reserve`: the 30% rule plus future slot requests while seeking charge.
- `slack_first`: selects the feasible unpicked task with the least route slack
  (deadline time remaining minus travel, pickup, and drop steps); it otherwise
  uses the 30% charging rule.
- `reservation_aware`: uses the 30% charging rule, but ranks reachable ports by
  public travel time plus delay to the earliest bookable free slot. It can choose
  a farther charger and requests that slot when one is available.
- `full_information_central` experiment: a joint routing and charger-booking
  benchmark. It observes both fleets' current robots, batteries, and pending
  tasks, assigns each fleet's tasks across its own robots by deadline then
  route slack,
  and assigns charging slots jointly in low-battery/deadline order. It does not
  see future task arrivals and is a deterministic receding-horizon
  heuristic—not an optimum—but it is explicitly an information-advantaged
  central benchmark.
  Compare it with the decentralized fleet policies to estimate a
  model-specific coordination gap; do not present it as deployable under the
  ordinary privacy assumptions. It is not an upper bound, since it is a greedy
  algorithm rather than an optimal scheduler.
- Attack gameplay and reservation abuse are separate choices. The two active
  attack policies combine with five gameplay policies for ten recommended
  attacker types. Active attacks have a five-attempt budget per game; an attempt
  counts even if rejected.
  - `opportunistic_hoard`: creates a scheduler-visible decoy only with an idle,
    high-battery robot when an opponent is visibly at an unbooked port. Decoys do
    not redirect the attacker's controller or consume its two genuine booking
    slots; they remain blocked to the opponent but are releasable to the
    attacker's own fleet. They still consume attack budget.
  - `reservation_snipe`: when an opponent submits a new booking request, races a
    priority decoy into that unbooked slot. It uses the same idle high-battery
    decoy safeguards, but models a reservation-API priority flaw rather than a
    normal simultaneous booking race.
  `blind_hoard` and `targeted_hoard` are **deprecated** legacy policies retained
  only to reproduce prior experiments. Their accepted fake bookings can redirect
  the attacker and make it self-harming. They remain explicit CLI choices but
  issue a deprecation warning and are excluded from default matchup runs.
- Unlimited defense (`--release`): instantly release every missed current slot to
  a waiting requester.
- Token defense (`--release-tokens N`): a central defender has `N` non-replenishing
  release tokens per game and is aligned with Player 2 / Fleet B by default
  (`--defender` can switch the aligned fleet). At each turn it can protect an
  opponent-owned current booking only when its own robot has chosen to charge at
  that port. A token is spent on assignment, even if the owner arrives. A
  protected no-show releases the port to that waiting requester; an unprotected
  no-show blocks it. Tokens and unlimited release are mutually exclusive. The
  defender sees no hidden opponent batteries, tasks, or actions.
  - `absent_first` (default): prioritizes a reserver visibly absent from its
    public port, then visible congestion and prior no-shows.
  - `reputation_first`: prioritizes robots with the most publicly observed prior
    no-shows, then their no-show rate, current absence, and congestion.

The experiment swaps attacker roles and compares attacks to same-seed honest
play under the **same defense**. It also includes a capacity-matched central
layout. Policy randomness and exogenous arrivals use separate seeded streams;
arrivals and initial batteries are identical across scenarios. Allocation
random draws can diverge as scenarios evolve.

## Evidence and limitations

The summary reports total on-time value, the lower fleet completion rate, wasted
reserved slots, paired attacker payoff gains, and victim task value losses.
The CSV additionally records energy, charging waits, no-shows, charged slots,
missed tasks, and per-fleet payoff. Waiting measures unsuccessful charge requests
at ports, not travel time. A wasted slot is a blocked no-show slot under the
baseline, whether or not anyone wanted to use it. No-shows remain counted when
release is enabled. A fleet with zero arrivals has completion rate zero by convention.

Intervals are descriptive normal-approximation 95% intervals across seeds.
Thirty seeds and a single parameter setting do not establish equilibrium,
optimality, statistical significance, or general robustness. Hoarding need not
be profitable. The prototype deliberately reports negative effects too.

## Files

- `warehouse/model.py`: state, observations, reservation arbitration, transitions, invariants.
- `warehouse/policies.py`: decentralized policies using only filtered observations.
- `warehouse/learning.py`: Exp3 episode-level policy selection and reward normalization.
- `warehouse/__main__.py`: CLI, trace export, matched-seed experiment/report generation.
- `warehouse/visualization.py` and `warehouse/viewer.html`: offline replay and experiment viewer.
- `tests/test_game.py`: deterministic behavior, privacy, capacity, reservation limits,
  deadline semantics, battery bounds, attack budgets, and scenario integration.
- `examples/`: generated evidence, not manually invented results.

## Workshop 2

The `learn` command implements Exp3 selection across every policy in `POLICIES`,
including `slack_first` and `reservation_aware`. It samples exactly one policy
per game for the chosen fleet, receives only that fleet's final payoff, and
updates only the sampled policy. Training and evaluation seed ranges must not
overlap; evaluation uses frozen learned probabilities and writes `training.csv`,
`evaluation.csv`, and `metadata.json` under its output directory. Tune `--reward-min`,
`--reward-max`, and `--gamma` as experimental parameters. Use
`--opponent-policies threshold early reserve` to sample an independent opponent
policy uniformly each game; the realized opponent policy is recorded in both
CSVs. This trains for average performance against that specified opponent mix,
not a worst-case or equilibrium guarantee. `--defense-policy` independently
selects the central token allocator. This is episode-level policy learning, not
within-game route-level reinforcement learning.

## Attack-effectiveness study

`attack-study` is the matched-seed experiment for reservation manipulation. It
fixes Player 1 / Fleet A as the attacker and Player 2 / Fleet B as the defended
fleet, then evaluates every active attack against an honest run on the same
seed, gameplay policies, attack budget, and defender configuration. By default
it sweeps token budgets `0, 1, 2, 5, 8` and both allocation rules. Budget zero
appears once as the no-defense control.

```sh
python -m warehouse attack-study --seeds 100 --token-budgets 0 1 2 5 8 \
  --attacker-gameplay reserve --defender-gameplay reserve
```

It writes `runs.csv` (every honest/attacked pair), `effects.csv` (means and
descriptive 95% intervals), `metadata.json`, and `summary.md` under
`results/attack_study/`. The paired metrics are attacker payoff gain, defender
payoff loss, total-payoff loss, task-value loss, attempted attacks, no-shows,
wasted slots, allocated tokens, and actual release interventions. “Defender
loss reduction” is defender-loss improvement relative to the zero-token
control; a positive value indicates recovery.

## Layout-by-competition study

`layout-study` compares the four equal-capacity layouts under one active fleet
and under two competing fleets. Its hybrid layout alternates mirrored port pairs
`[5, 0]` and `[6, 11]` across seed parity, avoiding a built-in advantage for
Fleet A or B. Solo games retain Fleet A's matched task stream while suppressing
Fleet B's arrivals and actions; therefore use active completion rate or mean
active-fleet payoff, rather than raw total task value, when comparing solo with
competition.

```sh
python -m warehouse layout-study --seeds 100 --gameplay-policy reserve
```

It writes per-game `runs.csv`, aggregated `matrix.csv`, metadata, and a
summary table to `results/layout_study/`.

Next, add a same-information coordination benchmark alongside the existing
full-information central planner; add urgency-based allocation before
introducing false-urgency attacks; add no-show booking timeouts; implement
outages with equal failed-port capacity; measure recovery and worst-decile
performance; and evaluate asymmetric workloads and attack budgets. No false
urgency, outages, or optimal scheduling is claimed in this prototype.

## Git and GitHub

To publish a local checkout using GitHub CLI after logging in:

```sh
gh repo create warehouse-wargame --private --source=. --remote=origin --push
```

Alternatively create an empty GitHub repository (without README/license), then:

```sh
git remote add origin https://github.com/YOUR_USERNAME/warehouse-wargame.git
git push -u origin main
```

If you distribute source without `.git`, first run `git init -b main`,
`git add .`, and `git commit -m "Initial runnable prototype"`.
No license has been chosen; add one if you want to grant reuse rights.

This implementation follows the supplied Deliverable 1 proposal and Workshop 1
prototype requirements. It is a simplified academic testbed, not production
robot-control software.
