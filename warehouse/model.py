"""Discrete simultaneous-action warehouse game; Python standard library only."""
from dataclasses import dataclass, asdict
from collections import defaultdict
import random
import warnings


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

    def __post_init__(self):
        if self.horizon < 1 or not 0 <= self.arrival <= 1:
            raise ValueError('horizon must be positive; arrival must be in [0,1]')
        if (self.capacity < 1 or self.charge_rate < 1 or self.attack_budget < 0
                or self.release_tokens < 0):
            raise ValueError('invalid battery or attack parameters')
        if self.release_missed and self.release_tokens:
            raise ValueError('unlimited release and release tokens are mutually exclusive')
        if self.layout not in ('distributed', 'central'):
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
        self.ports = [5, 6] if self.cfg.layout == 'distributed' else [5, 5]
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
            # Both fleets decide from pre-action observations.
            for f, policy in zip(('A','B'), policies):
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
            if coordinated:
                # Neutral joint heuristic sees both batteries and allocates free future
                # slots in lowest-battery order, without access to future arrivals.
                reservations = []
                virtual = set(self.bookings)
                for r in sorted(self.robots.values(),key=lambda r:(r['battery'],r['id'])):
                    if any(owner==r['id'] for owner in self.bookings.values()):
                        continue
                    kind,target = actions[r['id']]
                    # Coordinate only robots already traveling toward a charger;
                    # do not divert task-serving robots or book after charging now.
                    seeking = kind=='move' and r['id'] in charging_intent
                    if not seeking or r['battery']>=self.cfg.capacity*.5:
                        continue
                    choices = [(t+max(1,distance(r['node'],n)),p) for p,n in enumerate(self.ports)
                        if distance(r['node'],n)<=r['battery']]
                    free = [(slot,p) for eta,p in choices for slot in range(eta,min(t+5,self.cfg.horizon-1)+1) if (slot,p) not in virtual]
                    if free:
                        slot,p = min(free)
                        virtual.add((slot,p))
                        reservations.append((r['id'],p,slot))
                        actions[r['id']] = ('charge',p) if r['node']==self.ports[p] else ('move',next_node(r['node'],self.ports[p]))
            self.reserve(reservations)
            defender_actions = {rid: action for rid, action in actions.items()
                                if defender is not None and self.robots[rid]['fleet'] == defender}
            self.allocate_release_tokens(defense_policy, defender, defender_actions)
            self.transition(actions)
        result = dict(seed=self.seed, config=asdict(self.cfg), fleets={}, wasted_slots=self.wasted,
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
        result['min_completion_rate'] = min(s['completion_rate'] for s in result['fleets'].values())
        return result
