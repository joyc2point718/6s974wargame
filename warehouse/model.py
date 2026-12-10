"""Discrete simultaneous-action warehouse game; Python standard library only."""
from dataclasses import dataclass, asdict
from collections import defaultdict
import random
import warnings

LAYOUTS = ('distributed', 'distributed_corners', 'central', 'hybrid')

@dataclass(frozen=True)
class Config:
    horizon: int = 50
    arrival: float = .3
    capacity: int = 20
    charge_rate: int = 5
    release_missed: bool = False
    release_tokens: int = 0
    layout: str = 'distributed'
    attack_budget: int = 5
    competition: bool = True

    def __post_init__(self):
        if self.horizon < 1 or not 0 <= self.arrival <= 1:
            raise ValueError('horizon must be positive; arrival must be in [0,1]')
        if (self.capacity < 1 or self.charge_rate < 1 or self.attack_budget < 0
                or self.release_tokens < 0):
            raise ValueError('invalid battery or attack parameters')
        if self.release_missed and self.release_tokens:
            raise ValueError('unlimited release and release tokens are mutually exclusive')
        if self.layout not in LAYOUTS:
            raise ValueError('unknown charger layout')


def distance(a, b):
    return abs(a // 4 - b // 4) + abs(a % 4 - b % 4)


def next_node(a, b):
    if a == b:
        return a
    if a % 4 != b % 4:
        return a + (1 if b % 4 > a % 4 else -1)
    return a + (4 if b > a else -4)


class Game:
    def __init__(self, seed=0, config=None):
        self.seed, self.cfg = seed, config or Config()
        if self.cfg.layout == 'distributed':
            self.ports = [5, 6]
        elif self.cfg.layout == 'distributed_corners':
            self.ports = [0, 11]
        elif self.cfg.layout == 'central':
            self.ports = [5, 5]
        else:
            # Mirrored central-plus-corner variants prevent the hybrid layout
            # from systematically favoring either fleet's initial positions.
            self.ports = [5, 0] if seed % 2 == 0 else [6, 11]
        # Independent randomness keeps arrivals identical across policies/defenses.
        arrivals, initial = random.Random(seed), random.Random(seed + 100000)
        self.tie = random.Random(seed + 200000)
        self.schedule = defaultdict(list)
        k = 0
        for t in range(self.cfg.horizon):
            for fleet in ('A', 'B'):
                if arrivals.random() < self.cfg.arrival:
                    pickup, drop = arrivals.sample(range(12), 2)
                    deadline = min(self.cfg.horizon - 1, t + arrivals.randint(10, 18))
                    if self.cfg.competition or fleet == 'A':
                        self.schedule[t].append(dict(id=k, fleet=fleet, pickup=pickup,
                            drop=drop, deadline=deadline, value=10, status='pending'))
                    k += 1
        self.robots = {f'{f}{i}': dict(id=f'{f}{i}', fleet=f,
            node=(i * 4 if f == 'A' else i * 4 + 3),
            battery=initial.randint(min(10, self.cfg.capacity), self.cfg.capacity), cargo=None)
            for f in ('A', 'B') for i in range(3)}
        self.tasks, self.bookings, self.decoys, self.queue = {}, {}, {}, {}
        self.stats = {f: dict(arrived=0, completed=0, missed=0, energy=0,
            wait=0, attacks=0) for f in ('A', 'B')}
        self.wasted = self.charged = self.no_shows = 0
        self.defense = dict(tokens_remaining=self.cfg.release_tokens, allocated=0,
            interventions=0, protected_slots={}, reservation_history={})
        self.trace = []
        self.t = 0

    def observe(self, fleet):
        """Fresh copies; opponent batteries, cargo, and tasks are not exposed."""
        return dict(t=self.t, horizon=self.cfg.horizon, capacity=self.cfg.capacity,
            ports=list(self.ports), robots=[dict(r) for r in self.robots.values() if r['fleet']==fleet],
            tasks=[dict(j) for j in self.tasks.values() if j['fleet']==fleet and j['status']=='pending'],
            reservations=[dict(time=t, port=p, robot=r) for (t,p),r in sorted(self.bookings.items())],
            occupants={p:[r['id'] for r in self.robots.values() if r['node']==n]
                for p,n in enumerate(self.ports)})

    def reserve(self, requests):
        """One request per robot per turn, max two future slots, five-step window."""
        requests = list(requests)
        priority = [request for request in requests if len(request) == 4 and request[3] == 'priority_decoy']
        ordinary = [request for request in requests if request not in priority]
        self.tie.shuffle(ordinary)
        requests = priority + ordinary
        seen = set()
        for request in requests:
            if len(request) not in (3, 4):
                continue
            rid, port, slot = request[:3]
            decoy = len(request) == 4 and request[3] in ('decoy', 'priority_decoy')
            if rid in seen:
                continue
            seen.add(rid)
            if rid not in self.robots or port not in range(2):
                continue
            if not self.t < slot <= min(self.t + 5, self.cfg.horizon - 1):
                continue
            held = [t for (t,p), owner in self.bookings.items()
                    if owner == rid and t > self.t and (t,p) not in self.decoys]
            if len(held) >= 2 or slot in held:
                continue
            key = (slot, port)
            if key not in self.bookings:
                self.bookings[key] = rid
                if decoy:
                    self.decoys[key] = rid

    def allocate_release_tokens(self, defense_policy='absent_first', defender=None,
                                defender_actions=None):
        """Guard current public bookings with a finite, non-replenishing budget.

        An aligned defender sees public reservations/port occupants and its own
        selected actions, but not opponent batteries, tasks, or actions. It spends
        a token only when an opponent owns the slot and one of its robots is
        charging at that port, so an intervention can benefit its own fleet.
        Passing ``defender=None`` retains a neutral allocator for direct use.
        """
        from .policies import DEFENSE_POLICIES
        if defense_policy not in DEFENSE_POLICIES:
            raise ValueError(f'unknown defense policy: {defense_policy}')
        if not self.defense['tokens_remaining']:
            return []
        occupants = {p: {r['id'] for r in self.robots.values() if r['node'] == node}
                     for p, node in enumerate(self.ports)}
        charging_ports = set()
        if defender is not None and defender_actions is not None:
            for rid, action in defender_actions.items():
                if (action[0] == 'charge' and action[1] in range(2) and rid in self.robots
                        and self.robots[rid]['fleet'] == defender
                        and self.robots[rid]['node'] == self.ports[action[1]]):
                    charging_ports.add(action[1])
        candidates = []
        for (slot, port), owner in self.bookings.items():
            if slot != self.t:
                continue
            if defender is not None and (owner.startswith(defender) or
                                         (defender_actions is not None and port not in charging_ports)):
                continue
            history = self.defense['reservation_history'].get(owner,
                dict(bookings=0, no_shows=0))
            absent = owner not in occupants[port]
            congestion = len(occupants[port])
            if defense_policy == 'absent_first':
                priority = (absent, congestion, history['no_shows'])
            else:
                # Public past no-shows rank ahead of this turn's observable
                # absence; this policy is deliberately less reactive.
                priority = (history['no_shows'],
                    history['no_shows'] / max(1, history['bookings']), absent, congestion)
            candidates.append((priority, port, owner))
        candidates.sort(key=lambda item: (*(-value for value in item[0]), item[1], item[2]))
        protected = []
        for _, port, owner in candidates[:self.defense['tokens_remaining']]:
            key = (self.t, port)
            self.defense['protected_slots'][key] = defender
            self.defense['tokens_remaining'] -= 1
            self.defense['allocated'] += 1
            protected.append((port, owner))
        return protected

    def transition(self, actions):
        """Resolve charging, then local actions. Shared paths have no capacity limits."""
        requests = {rid: action[1] for rid, action in actions.items()
            if action[0]=='charge' and action[1] in range(2)
            and self.robots[rid]['node']==self.ports[action[1]]}
        for rid in list(self.queue):
            if rid not in requests or self.queue[rid][1] != requests[rid]:
                del self.queue[rid]
        for rid,p in requests.items():
            self.queue.setdefault(rid, (self.t,p))
        winners, events = set(), []
        for p in range(2):
            owner = self.bookings.get((self.t,p))
            eligible = [r for r,q in requests.items() if q==p]
            winner = None
            decoy_fleet = None
            if (self.t, p) in self.decoys:
                decoy_fleet = self.robots[self.decoys[(self.t, p)]]['fleet']
            if owner is not None:
                history = self.defense['reservation_history'].setdefault(owner,
                    dict(bookings=0, no_shows=0))
                history['bookings'] += 1
            if owner in eligible:
                winner = owner
            elif owner is not None:
                history['no_shows'] += 1
                self.no_shows += 1
                events.append(f'port {p}: no-show {owner}')
                protected = (self.t, p) in self.defense['protected_slots']
                if protected:
                    self.defense['interventions'] += 1
                    events.append(f'port {p}: release token used')
                same_fleet_requester = any(self.robots[r]['fleet'] == decoy_fleet for r in eligible)
                if not (self.cfg.release_missed or protected or same_fleet_requester):
                    self.wasted += 1
            protected_defender = self.defense['protected_slots'].get((self.t, p))
            protected = protected_defender is not None or (self.t, p) in self.defense['protected_slots']
            contenders = []
            if owner is None or self.cfg.release_missed:
                contenders = eligible
            elif protected:
                contenders = [r for r in eligible if self.robots[r]['fleet'] == protected_defender]
                contenders = contenders or eligible
            elif decoy_fleet is not None:
                # A decoy is a selective reservation-system exploit: it blocks
                # the opponent but its owner's fleet can reclaim the port.
                contenders = [r for r in eligible if self.robots[r]['fleet'] == decoy_fleet]
            if winner is None and contenders:
                earliest = min(self.queue[r][0] for r in contenders)
                winner = self.tie.choice(sorted(r for r in contenders if self.queue[r][0]==earliest))
            if winner:
                winners.add(winner)
                self.charged += 1
                self.robots[winner]['battery'] = min(self.cfg.capacity,
                    self.robots[winner]['battery'] + self.cfg.charge_rate)
                self.queue.pop(winner, None)
                events.append(f'port {p}: charged {winner}')
        for rid,r in self.robots.items():
            kind, target = actions.get(rid, ('wait', None))
            s = self.stats[r['fleet']]
            if kind == 'charge':
                if rid in requests and rid not in winners:
                    s['wait'] += 1
                continue
            if r['battery'] < 1:
                continue
            valid = False
            if kind == 'move' and isinstance(target,int) and 0 <= target < 12 and distance(r['node'],target)==1:
                r['node'], valid = target, True
            elif kind == 'pick' and r['cargo'] is None:
                j = self.tasks.get(target)
                if j and j['fleet']==r['fleet'] and j['status']=='pending' and j['pickup']==r['node'] and not any(x['cargo']==target for x in self.robots.values()):
                    r['cargo'], valid = target, True
            elif kind == 'drop' and r['cargo'] is not None:
                j = self.tasks[r['cargo']]
                if j['drop']==r['node'] and j['status']=='pending':
                    j['status'], r['cargo'], valid = 'completed', None, True
                    s['completed'] += 1
                    events.append(f'{rid}: delivered task {j["id"]}')
            if valid:
                r['battery'] -= 1
                s['energy'] += 1
        # Delivery on the deadline is on time; remaining tasks then expire.
        for j in self.tasks.values():
            if j['status']=='pending' and j['deadline'] <= self.t:
                j['status'] = 'missed'
                self.stats[j['fleet']]['missed'] += 1
                for r in self.robots.values():
                    if r['cargo']==j['id']:
                        r['cargo'] = None
        self.bookings = {k:r for k,r in self.bookings.items() if k[0]>self.t}
        self.decoys = {k:r for k,r in self.decoys.items() if k in self.bookings}
        self.trace.append(dict(t=self.t, actions=actions, events=events,
            robots=[dict(r) for r in self.robots.values()],
            reservations=[dict(time=t,port=p,robot=r,decoy=(t,p) in self.decoys)
                for (t,p),r in sorted(self.bookings.items())],
            tasks=[dict(j) for j in self.tasks.values()],
            defense=dict(tokens_remaining=self.defense['tokens_remaining'],
                allocated=self.defense['allocated'], interventions=self.defense['interventions'],
                protected_slots=[dict(time=slot, port=port)
                    for slot,port in sorted(self.defense['protected_slots']) if slot > self.t])))
        self.defense['protected_slots'] = {key: owner for key, owner in self.defense['protected_slots'].items()
                                           if key[0] > self.t}
        self.check_invariants()

    def check_invariants(self):
        assert all(0 <= r['battery'] <= self.cfg.capacity for r in self.robots.values())
        cargo = [r['cargo'] for r in self.robots.values() if r['cargo'] is not None]
        assert len(cargo)==len(set(cargo))
        for rid in self.robots:
            held = [t for (t,p),r in self.bookings.items() if r==rid and (t,p) not in self.decoys]
            assert len(held)<=2 and len(held)==len(set(held))
        assert all(self.bookings.get(key) == owner for key,owner in self.decoys.items())
        for s in self.stats.values():
            assert s['completed'] + s['missed'] <= s['arrived']

    def central_plan(self):
        """Joint full-information routing and booking benchmark.

        This deliberately has access to *both* fleets' robots, batteries, and
        pending tasks.  It exactly matches each fleet's three robots to its
        current tasks, using estimated travel, charging, and deadline risk;
        then it jointly assigns charger slots to the selected routes.  It
        replans every turn, so unpicked tasks are never locked to a robot.

        This is a reproducible centralized comparison point, not an
        implementable policy under the decentralized information model.
        """
        pending = {job['id']: job for job in self.tasks.values()
                   if job['status'] == 'pending'}

        def route_after(robot, job, start):
            """Action count and energy needed to complete ``job`` from start."""
            if robot['cargo'] == job['id']:
                return distance(start, job['drop']) + 1
            return distance(start, job['pickup']) + distance(job['pickup'], job['drop']) + 2

        def estimate(robot, job):
            """Best no-queue completion estimate and first required charger."""
            direct_steps = route_after(robot, job, robot['node'])
            if robot['battery'] >= direct_steps:
                return dict(steps=direct_steps, port=None, charges=0)
            options = []
            for port, node in enumerate(self.ports):
                travel = distance(robot['node'], node)
                if travel > robot['battery']:
                    continue
                after_arrival = robot['battery'] - travel
                needed = route_after(robot, job, node)
                charges = max(1, (needed - after_arrival + self.cfg.charge_rate - 1) // self.cfg.charge_rate)
                if after_arrival + charges * self.cfg.charge_rate > self.cfg.capacity:
                    continue
                options.append((travel + charges + needed, port, charges))
            if not options:
                return None
            steps, port, charges = min(options)
            return dict(steps=steps, port=port, charges=charges)

        # Enumerate all assignments for each three-robot fleet.  The small
        # action space makes exact matching simpler and more reliable than a
        # greedy pair order.  Carried jobs are fixed; unpicked work is assigned
        # only for this turn and reconsidered next turn.
        selected = {}
        plans = {}
        for fleet in ('A', 'B'):
            robots = [self.robots[f'{fleet}{i}'] for i in range(3)]
            jobs = [job for job in pending.values() if job['fleet'] == fleet]
            options = {}
            for robot in robots:
                if robot['cargo'] is not None:
                    job = pending.get(robot['cargo'])
                    plan = estimate(robot, job) if job else None
                    # A stranded carried task cannot be reassigned, but it
                    # must not make the whole fleet's matching infeasible.
                    options[robot['id']] = [(job, plan)] if plan else [(None, None)]
                    continue
                choices = [(None, None)]
                for job in jobs:
                    plan = estimate(robot, job)
                    if plan and plan['steps'] <= job['deadline'] - self.t + 1:
                        choices.append((job, plan))
                options[robot['id']] = choices

            best = None
            def search(index, used, assignment, score):
                nonlocal best
                if index == len(robots):
                    key = (score, tuple((assignment.get(r['id'], (None,))[0] or
                                         dict(id=10**9))['id'] for r in robots))
                    if best is None or key > best[0]:
                        best = (key, dict(assignment))
                    return
                robot = robots[index]
                for job, plan in options[robot['id']]:
                    if job is not None and job['id'] in used:
                        continue
                    if job is None:
                        search(index + 1, used, assignment, score)
                        continue
                    slack = job['deadline'] - self.t + 1 - plan['steps']
                    # A completed task dominates an unassigned task.  Within
                    # that objective, urgency and shorter routes break ties.
                    value = 10000 + min(200, 20 * (20 - min(slack, 20))) - plan['steps']
                    assignment[robot['id']] = (job, plan)
                    search(index + 1, used | {job['id']}, assignment, score + value)
                    del assignment[robot['id']]
            search(0, set(), {}, 0)
            for rid, pair in best[1].items():
                selected[rid], plans[rid] = pair

        actions, requests = {}, []
        virtual = set(self.bookings)
        held = {rid: sum(owner == rid and (slot, port) not in self.decoys
                         for (slot, port), owner in self.bookings.items())
                for rid in self.robots}
        charging = set()
        charge_candidates = []
        for rid, job in selected.items():
            robot, plan = self.robots[rid], plans[rid]
            own = [(slot, port) for (slot, port), owner in self.bookings.items()
                   if owner == rid and slot >= self.t]
            if plan['port'] is not None or own:
                slack = job['deadline'] - self.t + 1 - plan['steps']
                charge_candidates.append((slack, job['deadline'], rid, own))
        # A booking made by the previous turn's plan is a public commitment.
        # Honor it even if this turn's task matching has no new assignment for
        # that robot; otherwise replanning itself would manufacture no-shows.
        already_charging = {rid for _, _, rid, _ in charge_candidates}
        for rid in self.robots:
            if rid in already_charging:
                continue
            own = [(slot, port) for (slot, port), owner in self.bookings.items()
                   if owner == rid and slot >= self.t]
            if own:
                charge_candidates.append((self.cfg.horizon, self.cfg.horizon, rid, own))

        # Urgent routes select slots first.  Each candidate evaluates both
        # ports against slots already allocated this turn, so competing fleets
        # receive a joint, deterministic charger schedule.
        for _, _, rid, own in sorted(charge_candidates):
            robot, job, plan = self.robots[rid], selected.get(rid), plans.get(rid)
            if own:
                _, port = min(own)
                slot = None
            else:
                choices = []
                for port, node in enumerate(self.ports):
                    travel = distance(robot['node'], node)
                    if travel > robot['battery']:
                        continue
                    after_arrival = robot['battery'] - travel
                    needed = route_after(robot, job, node)
                    charges = max(1, (needed - after_arrival + self.cfg.charge_rate - 1) // self.cfg.charge_rate)
                    if after_arrival + charges * self.cfg.charge_rate > self.cfg.capacity:
                        continue
                    eta = self.t + travel
                    first = next((candidate for candidate in range(max(self.t, eta),
                        min(self.t + 5, self.cfg.horizon - 1) + 1)
                        if (candidate, port) not in virtual), None)
                    if first is not None:
                        finish = (first - self.t) + charges + route_after(robot, job, node)
                        choices.append((finish, travel, port, first))
                if not choices:
                    continue
                _, _, port, slot = min(choices)
                if slot > self.t and held[rid] < 2:
                    requests.append((rid, port, slot))
                    virtual.add((slot, port))
                    held[rid] += 1
            actions[rid] = ('charge', port) if robot['node'] == self.ports[port] else \
                ('move', next_node(robot['node'], self.ports[port]))
            charging.add(rid)

        for robot in self.robots.values():
            rid = robot['id']
            if rid in charging:
                continue
            job = selected.get(rid)
            if job is None:
                actions[rid] = ('wait', None)
                continue
            target = job['drop'] if robot['cargo'] is not None else job['pickup']
            actions[rid] = ('move', next_node(robot['node'], target)) if robot['node'] != target else \
                ('drop' if robot['cargo'] is not None else 'pick', job['id'])
        return actions, requests

    def run(self, policies=('threshold','threshold'), attacker=None, coordinated=False,
            attack_policy='reservation_snipe', defense_policy='absent_first', defender='B'):
        from .policies import DEPRECATED_ATTACK_POLICIES, decide, attack_request
        if defender not in (None, 'A', 'B'):
            raise ValueError('defender must be A, B, or None')
        if attacker is not None and attack_policy in DEPRECATED_ATTACK_POLICIES:
            warnings.warn(f'{attack_policy} is deprecated because it is self-harming; '
                'use opportunistic_hoard or reservation_snipe instead', DeprecationWarning,
                stacklevel=2)
        for t in range(self.cfg.horizon):
            self.t = t
            for j in self.schedule[t]:
                self.tasks[j['id']] = dict(j)
                self.stats[j['fleet']]['arrived'] += 1
            actions, reservations = {}, []
            charging_intent = set()
            attack_observation = attack_actions = None
            if coordinated:
                if attacker is not None:
                    raise ValueError('full-information central planning and attacks cannot be combined')
                actions, reservations = self.central_plan()
            else:
                # Both fleets decide from pre-action observations.
                for f, policy in zip(('A','B'), policies):
                    if not self.cfg.competition and f == 'B':
                        continue
                    observation = self.observe(f)
                    ignored = {(slot, port, robot) for (slot, port), robot in self.decoys.items()
                               if robot.startswith(f) and slot >= self.t}
                    a,b = decide(observation, policy, charging_intent, ignored)
                    if f == attacker:
                        attack_observation, attack_actions = observation, a
                    actions.update(a)
                    reservations.extend(b)
            if attacker is not None:
                remaining = self.cfg.attack_budget - self.stats[attacker]['attacks']
                opponent_requests = [request for request in reservations
                                     if not request[0].startswith(attacker)]
                request = attack_request(attack_observation, attack_actions, attacker,
                    attack_policy, opponent_requests) if remaining > 0 else None
                if request is not None:
                    reservations = [entry for entry in reservations if entry[0] != request[0]]
                    if attack_policy == 'opportunistic_hoard':
                        reservations.append((*request, 'decoy'))
                    elif attack_policy == 'reservation_snipe':
                        reservations.append((*request, 'priority_decoy'))
                    else:
                        reservations.append(request)
                    self.stats[attacker]['attacks'] += 1
            self.reserve(reservations)
            defender_actions = {rid: action for rid, action in actions.items()
                                if defender is not None and self.robots[rid]['fleet'] == defender}
            self.allocate_release_tokens(defense_policy, defender, defender_actions)
            self.transition(actions)
        active_fleets = ('A', 'B') if self.cfg.competition else ('A',)
        result = dict(seed=self.seed, config=asdict(self.cfg), ports=list(self.ports),
            planner='full_information_central_planner' if coordinated else 'decentralized_fleet_policies',
            fleets={}, wasted_slots=self.wasted,
            no_shows=self.no_shows, charged_slots=self.charged,
            defense=dict(tokens_budget=self.cfg.release_tokens,
                tokens_remaining=self.defense['tokens_remaining'],
                tokens_allocated=self.defense['allocated'],
                interventions=self.defense['interventions'], policy=defense_policy,
                aligned_to=defender,
                reservation_history=self.defense['reservation_history']))
        for f,s in self.stats.items():
            result['fleets'][f] = dict(s, payoff=10*s['completed']-5*s['missed']-.1*s['energy'],
                completion_rate=s['completed']/s['arrived'] if s['arrived'] else 0)
        result['total_value'] = 10*sum(s['completed'] for s in self.stats.values())
        result['min_completion_rate'] = min(result['fleets'][f]['completion_rate'] for f in active_fleets)
        return result
