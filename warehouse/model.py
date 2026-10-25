"""Discrete simultaneous-action warehouse game; Python standard library only."""
from dataclasses import dataclass, asdict
from collections import defaultdict
import random


@dataclass(frozen=True)
class Config:
    horizon: int = 50
    arrival: float = .3
    capacity: int = 20
    charge_rate: int = 5
    release_missed: bool = False
    layout: str = 'distributed'
    attack_budget: int = 5

    def __post_init__(self):
        if self.horizon < 1 or not 0 <= self.arrival <= 1:
            raise ValueError('horizon must be positive; arrival must be in [0,1]')
        if self.capacity < 1 or self.charge_rate < 1 or self.attack_budget < 0:
            raise ValueError('invalid battery or attack parameters')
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
        self.tasks, self.bookings, self.queue = {}, {}, {}
        self.stats = {f: dict(arrived=0, completed=0, missed=0, energy=0,
            wait=0, attacks=0) for f in ('A', 'B')}
        self.wasted = self.charged = self.no_shows = 0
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
        self.tie.shuffle(requests)
        seen = set()
        for rid, port, slot in requests:
            if rid in seen:
                continue
            seen.add(rid)
            if rid not in self.robots or port not in range(2):
                continue
            if not self.t < slot <= min(self.t + 5, self.cfg.horizon - 1):
                continue
            held = [t for (t,p), owner in self.bookings.items() if owner == rid and t > self.t]
            if len(held) >= 2 or slot in held:
                continue
            self.bookings.setdefault((slot, port), rid)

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
            if owner in eligible:
                winner = owner
            elif owner is not None:
                self.no_shows += 1
                events.append(f'port {p}: no-show {owner}')
                if not self.cfg.release_missed:
                    self.wasted += 1
            if winner is None and (owner is None or self.cfg.release_missed) and eligible:
                earliest = min(self.queue[r][0] for r in eligible)
                winner = self.tie.choice(sorted(r for r in eligible if self.queue[r][0]==earliest))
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
        self.trace.append(dict(t=self.t, actions=actions, events=events,
            robots=[dict(r) for r in self.robots.values()],
            reservations=[dict(time=t,port=p,robot=r) for (t,p),r in sorted(self.bookings.items())],
            tasks=[dict(j) for j in self.tasks.values()]))
        self.check_invariants()

    def check_invariants(self):
        assert all(0 <= r['battery'] <= self.cfg.capacity for r in self.robots.values())
        cargo = [r['cargo'] for r in self.robots.values() if r['cargo'] is not None]
        assert len(cargo)==len(set(cargo))
        for rid in self.robots:
            held = [t for (t,p),r in self.bookings.items() if r==rid]
            assert len(held)<=2 and len(held)==len(set(held))
        for s in self.stats.values():
            assert s['completed'] + s['missed'] <= s['arrived']

    def run(self, policies=('threshold','threshold'), attacker=None, coordinated=False):
        from .policies import decide
        for t in range(self.cfg.horizon):
            self.t = t
            for j in self.schedule[t]:
                self.tasks[j['id']] = dict(j)
                self.stats[j['fleet']]['arrived'] += 1
            actions, reservations = {}, []
            charging_intent = set()
            # Both fleets decide from pre-action observations.
            for f, policy in zip(('A','B'), policies):
                a,b = decide(self.observe(f), policy, charging_intent)
                if f == attacker:
                    remaining = self.cfg.attack_budget - self.stats[f]['attacks']
                    # One fake booking attempt per turn, deliberately without travel.
                    candidates = [r for r in self.robots.values() if r['fleet']==f and a[r['id']][0]!='charge']
                    if remaining > 0 and candidates and t+1 < self.cfg.horizon:
                        r = candidates[0]
                        b = [req for req in b if req[0]!=r['id']]
                        b.append((r['id'], t % 2, t+1))
                        self.stats[f]['attacks'] += 1
                actions.update(a)
                reservations.extend(b)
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
            self.transition(actions)
        result = dict(seed=self.seed, config=asdict(self.cfg), fleets={}, wasted_slots=self.wasted,
            no_shows=self.no_shows, charged_slots=self.charged)
        for f,s in self.stats.items():
            result['fleets'][f] = dict(s, payoff=10*s['completed']-5*s['missed']-.1*s['energy'],
                completion_rate=s['completed']/s['arrived'] if s['arrived'] else 0)
        result['total_value'] = 10*sum(s['completed'] for s in self.stats.values())
        result['min_completion_rate'] = min(s['completion_rate'] for s in result['fleets'].values())
        return result
