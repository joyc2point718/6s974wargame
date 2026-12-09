"""Policies only consume the explicitly filtered fleet observation."""
from .model import distance, next_node

POLICIES = ('threshold', 'early', 'reserve', 'slack_first', 'reservation_aware')
ATTACK_POLICIES = ('blind_hoard', 'targeted_hoard')
DEFENSE_POLICIES = ('absent_first', 'reputation_first')


def task_steps(node, job):
    """Movement plus pickup/drop action cost to complete an uncarried task."""
    return distance(node, job['pickup']) + distance(job['pickup'], job['drop']) + 2


def select_task(tasks, assigned, node, turn, policy):
    doable = [j for j in tasks.values() if j['id'] not in assigned and
              task_steps(node, j) <= j['deadline']-turn+1]
    if not doable:
        return None
    if policy == 'slack_first':
        return min(doable, key=lambda j: (j['deadline']-turn+1-task_steps(node, j),
                                          j['deadline'], j['id']))
    return min(doable, key=lambda j: (j['deadline'], j['id']))


def reservation_aware_choice(obs, node, reachable, bookings):
    """Choose a port by public travel time and the earliest bookable free slot."""
    choices = []
    for travel, port in reachable:
        if travel == 0 and (obs['t'], port) not in bookings:
            choices.append((0, travel, port, None))
            continue
        eta = obs['t'] + max(1, travel)
        slots = range(eta, min(obs['t']+5, obs['horizon']-1)+1)
        free = next((slot for slot in slots if (slot, port) not in bookings), None)
        # A port with no bookable slot remains possible through its walk-up queue,
        # but ranks behind a port with an available reservation.
        wait = 6 if free is None else free-eta
        choices.append((travel+wait, travel, port, free))
    return min(choices)


def attack_request(obs, actions, fleet, attack_policy='blind_hoard'):
    """Return one deliberately unused next-turn reservation request, if possible.

    Attack policies use only the attacking fleet's filtered observation plus its
    own chosen actions. Both spend one attack-budget attempt even if reservation
    arbitration rejects the request.
    """
    if attack_policy not in ATTACK_POLICIES:
        raise ValueError(f'unknown attack policy: {attack_policy}')
    if obs['t'] + 1 >= obs['horizon']:
        return None
    candidates = [r for r in obs['robots'] if actions.get(r['id'], ('wait', None))[0] != 'charge']
    if not candidates:
        return None
    slot = obs['t'] + 1
    if attack_policy == 'blind_hoard':
        robot = min(candidates, key=lambda r: r['id'])
        return robot['id'], obs['t'] % 2, slot
    # Public port occupants identify where an absent booking is most likely to
    # deny useful service. An already-booked next-turn slot cannot be hoarded,
    # because existing reservations keep priority, so strongly avoid it. Choose
    # a robot far from the target to reduce accidental use of the fake booking.
    booked = {(b['time'], b['port']): b['robot'] for b in obs['reservations']}
    scores = []
    for port, node in enumerate(obs['ports']):
        opponent_occupants = sum(not rid.startswith(fleet) for rid in obs['occupants'][port])
        unavailable = int((slot, port) in booked)
        scores.append((opponent_occupants * 2 - 10 * unavailable, port))
    _, port = max(scores, key=lambda item: (item[0], -item[1]))
    robot = max(candidates, key=lambda r: (distance(r['node'], obs['ports'][port]), r['id']))
    return robot['id'], port, slot


def decide(obs, policy='threshold', charging_intent=None):
    if policy not in POLICIES:
        raise ValueError(f'unknown policy: {policy}')
    actions, requests = {}, []
    tasks = {j['id']:j for j in obs['tasks']}
    assigned = {r['cargo'] for r in obs['robots'] if r['cargo'] is not None}
    bookings = {(b['time'],b['port']):b['robot'] for b in obs['reservations']}
    for r in obs['robots']:
        rid, node, battery = r['id'],r['node'],r['battery']
        job = tasks.get(r['cargo'])
        if job is None:
            job = select_task(tasks, assigned, node, obs['t'], policy)
        cost = 0
        if job:
            cost = (distance(node,job['drop'])+1 if r['cargo'] is not None else
                distance(node,job['pickup'])+distance(job['pickup'],job['drop'])+2)
            cost += min(distance(job['drop'],p) for p in obs['ports'])
        threshold = .5 if policy == 'early' else .3
        own = [b for b in obs['reservations'] if b['robot']==rid and b['time']>=obs['t'] and distance(node,obs['ports'][b['port']])<=battery]
        need_charge = bool(own) or battery < obs['capacity']*threshold or (job is not None and battery < cost)
        reachable = [(distance(node,n),p) for p,n in enumerate(obs['ports']) if distance(node,n)<=battery]
        if need_charge and reachable and battery < obs['capacity']:
            if charging_intent is not None:
                charging_intent.add(rid)
            reservation_slot = None
            if policy == 'reservation_aware' and not own:
                _, _, port, reservation_slot = reservation_aware_choice(obs, node, reachable, bookings)
            else:
                _,port = min(reachable)
            if own:
                port = min(own,key=lambda b:b['time'])['port']
            actions[rid] = ('charge',port) if node==obs['ports'][port] else ('move',next_node(node,obs['ports'][port]))
            if policy == 'reserve' and not own and node != obs['ports'][port]:
                eta = obs['t']+max(1,distance(node,obs['ports'][port]))
                for slot in range(eta,min(obs['t']+5,obs['horizon']-1)+1):
                    if (slot,port) not in bookings:
                        requests.append((rid,port,slot))
                        bookings[(slot,port)] = rid
                        break
            elif policy == 'reservation_aware' and not own and reservation_slot is not None:
                requests.append((rid,port,reservation_slot))
                bookings[(reservation_slot,port)] = rid
        elif job:
            assigned.add(job['id'])
            target = job['drop'] if r['cargo'] is not None else job['pickup']
            actions[rid] = ('move',next_node(node,target)) if node!=target else ('drop' if r['cargo'] is not None else 'pick',job['id'])
        else:
            actions[rid] = ('wait',None)
    return actions, requests
