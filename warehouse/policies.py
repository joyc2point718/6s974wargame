"""Policies only consume the explicitly filtered fleet observation."""
from .model import distance, next_node

POLICIES = ('threshold', 'early', 'reserve')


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
            doable = [j for j in tasks.values() if j['id'] not in assigned and
                distance(node,j['pickup']) + distance(j['pickup'],j['drop']) + 2 <= j['deadline']-obs['t']+1]
            job = min(doable,key=lambda j:(j['deadline'],j['id'])) if doable else None
        cost = 0
        if job:
            cost = (distance(node,job['drop'])+1 if r['cargo'] is not None else
                distance(node,job['pickup'])+distance(job['pickup'],job['drop'])+2)
            cost += min(distance(job['drop'],p) for p in obs['ports'])
        threshold = .5 if policy=='early' else .3
        own = [b for b in obs['reservations'] if b['robot']==rid and b['time']>=obs['t'] and distance(node,obs['ports'][b['port']])<=battery]
        need_charge = bool(own) or battery < obs['capacity']*threshold or (job is not None and battery < cost)
        reachable = [(distance(node,n),p) for p,n in enumerate(obs['ports']) if distance(node,n)<=battery]
        if need_charge and reachable and battery < obs['capacity']:
            if charging_intent is not None:
                charging_intent.add(rid)
            _,port = min(reachable)
            if own:
                port = min(own,key=lambda b:b['time'])['port']
            actions[rid] = ('charge',port) if node==obs['ports'][port] else ('move',next_node(node,obs['ports'][port]))
            if policy=='reserve' and not own and node != obs['ports'][port]:
                eta = obs['t']+max(1,distance(node,obs['ports'][port]))
                for slot in range(eta,min(obs['t']+5,obs['horizon']-1)+1):
                    if (slot,port) not in bookings:
                        requests.append((rid,port,slot))
                        bookings[(slot,port)] = rid
                        break
        elif job:
            assigned.add(job['id'])
            target = job['drop'] if r['cargo'] is not None else job['pickup']
            actions[rid] = ('move',next_node(node,target)) if node!=target else ('drop' if r['cargo'] is not None else 'pick',job['id'])
        else:
            actions[rid] = ('wait',None)
    return actions, requests
