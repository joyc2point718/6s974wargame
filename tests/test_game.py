import unittest
from warehouse import Config, Game
from warehouse.policies import ACTIVE_ATTACK_POLICIES, ATTACK_POLICIES, DEFENSE_POLICIES, POLICIES, attack_request, decide


class GameTests(unittest.TestCase):
    def test_reproducible_and_complete(self):
        for seed in range(10):
            g = Game(seed)
            a = g.run(('reserve','threshold'))
            self.assertEqual(a,Game(seed).run(('reserve','threshold')))
            for s in a['fleets'].values():
                self.assertEqual(s['arrived'],s['completed']+s['missed'])
            self.assertLessEqual(a['charged_slots'],100)

    def test_arrivals_paired(self):
        a,b = Game(9),Game(9,Config(release_missed=True,layout='central'))
        a.run(('reserve','reserve'),attacker='A')
        b.run(('early','threshold'))
        self.assertEqual(dict(a.schedule),dict(b.schedule))

    def test_layout_variants_and_solo_mode_preserve_fleet_a_workload(self):
        center = Game(4, Config(layout='distributed'))
        corners = Game(4, Config(layout='distributed_corners'))
        central = Game(4, Config(layout='central'))
        hybrid_even = Game(4, Config(layout='hybrid'))
        hybrid_odd = Game(5, Config(layout='hybrid'))
        self.assertEqual(center.ports, [5, 6])
        self.assertEqual(corners.ports, [0, 11])
        self.assertEqual(central.ports, [5, 5])
        self.assertEqual(hybrid_even.ports, [5, 0])
        self.assertEqual(hybrid_odd.ports, [6, 11])
        competition = Game(4, Config(competition=True))
        solo = Game(4, Config(competition=False))
        a_tasks = lambda game: [task for turn in game.schedule.values() for task in turn
                                if task['fleet'] == 'A']
        self.assertEqual(a_tasks(competition), a_tasks(solo))
        self.assertFalse(any(task['fleet'] == 'B' for turn in solo.schedule.values() for task in turn))

    def test_information_boundary(self):
        g = Game()
        obs = g.observe('A')
        self.assertEqual({r['fleet'] for r in obs['robots']},{'A'})
        obs['robots'][0]['battery']=999
        self.assertNotEqual(g.robots['A0']['battery'],999)

    def test_full_information_central_planner_is_explicit_and_policy_independent(self):
        # The benchmark intentionally supersedes fleet policy choices and is
        # deterministic for a matched seed.
        central = Game(7).run(('early', 'slack_first'), coordinated=True)
        same_central = Game(7).run(('reserve', 'reservation_aware'), coordinated=True)
        self.assertEqual(central, same_central)
        self.assertEqual(central['planner'], 'full_information_central_planner')
        with self.assertRaisesRegex(ValueError, 'cannot be combined'):
            Game(7).run(('reserve', 'reserve'), attacker='A', coordinated=True)

    def test_slack_first_prefers_less_route_slack_over_earlier_deadline(self):
        obs = dict(t=0, horizon=10, capacity=20, ports=[5,6],
            robots=[dict(id='A0',node=0,battery=20,cargo=None)],
            tasks=[dict(id=0,pickup=0,drop=1,deadline=5),
                   dict(id=1,pickup=7,drop=11,deadline=7)],
            reservations=[], occupants={0:[],1:[]})
        actions, _ = decide(obs, 'slack_first')
        self.assertEqual(actions['A0'], ('move',1))
        baseline, _ = decide(obs, 'threshold')
        self.assertEqual(baseline['A0'], ('pick',0))

    def test_reservation_aware_chooses_farther_port_with_a_free_slot(self):
        obs = dict(t=0, horizon=10, capacity=20, ports=[5,6],
            robots=[dict(id='A0',node=0,battery=4,cargo=None)], tasks=[],
            reservations=[dict(time=slot,port=0,robot='B0') for slot in range(2,6)],
            occupants={0:[],1:[]})
        actions, requests = decide(obs, 'reservation_aware')
        self.assertEqual(actions['A0'], ('move',1))
        self.assertEqual(requests, [('A0',1,3)])

    def test_active_attack_policies_form_ten_recommended_attacker_types(self):
        obs = dict(t=0, horizon=10, capacity=20, ports=[5,6],
            robots=[dict(id='A0',node=0,battery=20,cargo=None),
                    dict(id='A1',node=11,battery=20,cargo=None)], tasks=[],
            reservations=[dict(time=1,port=0,robot='B1')],
            occupants={0:[],1:['B0']})
        actions = {'A0':('wait',None), 'A1':('wait',None)}
        self.assertEqual(attack_request(obs, actions, 'A', 'blind_hoard'), ('A0',0,1))
        self.assertEqual(attack_request(obs, actions, 'A', 'targeted_hoard'), ('A0',1,1))
        self.assertEqual(len(POLICIES) * len(ACTIVE_ATTACK_POLICIES), 10)
        self.assertEqual(len(POLICIES) * len(ATTACK_POLICIES), 20)

    def test_opportunistic_hoard_only_uses_idle_robot_at_visible_opportunity(self):
        obs = dict(t=0, horizon=10, capacity=20, ports=[5,6],
            robots=[dict(id='A0',node=0,battery=10,cargo=None)], tasks=[],
            reservations=[], occupants={0:[],1:['B0']})
        actions = {'A0':('wait',None)}
        self.assertEqual(attack_request(obs, actions, 'A', 'opportunistic_hoard'), ('A0',1,1))
        obs['occupants'] = {0:[],1:[]}
        self.assertIsNone(attack_request(obs, actions, 'A', 'opportunistic_hoard'))

    def test_decoy_reservation_does_not_redirect_or_consume_genuine_booking_capacity(self):
        obs = dict(t=0, horizon=10, capacity=20, ports=[5,6],
            robots=[dict(id='A0',node=0,battery=10,cargo=None)], tasks=[],
            reservations=[dict(time=1,port=0,robot='A0')], occupants={0:[],1:[]})
        ordinary, _ = decide(obs, 'threshold')
        decoy, _ = decide(obs, 'threshold', ignore_reservations={(1,0,'A0')})
        self.assertEqual(ordinary['A0'], ('move',1))
        self.assertEqual(decoy['A0'], ('wait',None))
        g = Game()
        g.reserve([('A0',0,1,'decoy')])
        g.reserve([('A0',1,2)])
        self.assertEqual(g.decoys, {(1,0): 'A0'})
        self.assertEqual(g.bookings, {(1,0): 'A0', (2,1): 'A0'})

    def test_decoy_blocks_opponent_but_not_attackers_own_fleet(self):
        g = Game()
        g.robots['A1'].update(node=5, battery=10)
        g.robots['B0'].update(node=5, battery=10)
        g.bookings[(0,0)] = 'A0'
        g.decoys[(0,0)] = 'A0'
        g.transition({'A1':('charge',0), 'B0':('charge',0)})
        self.assertEqual(g.robots['A1']['battery'],15)
        self.assertEqual(g.robots['B0']['battery'],10)

    def test_reservation_snipe_preempts_incoming_opponent_booking_with_a_decoy(self):
        obs = dict(t=0, horizon=10, capacity=20, ports=[5,6],
            robots=[dict(id='A0',node=0,battery=10,cargo=None)], tasks=[],
            reservations=[], occupants={0:[],1:[]})
        request = attack_request(obs, {'A0':('wait',None)}, 'A', 'reservation_snipe',
            [('B0',1,3)])
        self.assertEqual(request, ('A0',1,3))
        g = Game()
        g.reserve([('B0',1,3), ('A0',1,3,'priority_decoy')])
        self.assertEqual(g.bookings[(3,1)], 'A0')
        self.assertEqual(g.decoys[(3,1)], 'A0')

    def test_booking_constraints(self):
        g = Game()
        g.reserve([('A0',0,1),('A0',0,2)])
        self.assertEqual(len(g.bookings),1)
        first = next(iter(g.bookings))[0]
        second = 2 if first == 1 else 1
        g.reserve([('A0',0,second)])
        g.reserve([('A0',0,3),('B0',1,6)])
        self.assertEqual(len(g.bookings),2)
        old = dict(g.bookings)
        g.reserve([('B0',0,1)])
        self.assertEqual(g.bookings,old)

    def test_no_show_defense(self):
        for release,expected in [(False,10),(True,15)]:
            g = Game(config=Config(release_missed=release))
            g.robots['B0'].update(node=5,battery=10)
            g.bookings[(0,0)]='A0'
            g.transition({'B0':('charge',0)})
            self.assertEqual(g.robots['B0']['battery'],expected)
            self.assertEqual(g.no_shows,1)
            self.assertEqual(g.wasted,int(not release))

    def test_finite_release_tokens_protect_and_release_one_slot(self):
        g = Game(config=Config(release_tokens=1))
        g.robots['B0'].update(node=5,battery=10)
        g.bookings[(0,0)] = 'A0'
        self.assertEqual(g.allocate_release_tokens(), [(0,'A0')])
        g.transition({'B0':('charge',0)})
        self.assertEqual(g.robots['B0']['battery'],15)
        self.assertEqual(g.wasted,0)
        self.assertEqual(g.defense['tokens_remaining'],0)
        self.assertEqual(g.defense['allocated'],1)
        self.assertEqual(g.defense['interventions'],1)

    def test_unprotected_no_show_remains_blocked_after_tokens_exhausted(self):
        g = Game(config=Config(release_tokens=1))
        g.robots['B0'].update(node=5,battery=10)
        g.robots['B1'].update(node=6,battery=10)
        g.bookings.update({(0,0): 'A0', (0,1): 'A1'})
        g.allocate_release_tokens()
        g.transition({'B0':('charge',0), 'B1':('charge',1)})
        self.assertEqual(g.robots['B0']['battery'],15)
        self.assertEqual(g.robots['B1']['battery'],10)
        self.assertEqual(g.wasted,1)

    def test_defense_policies_choose_different_public_risk_signals(self):
        def game():
            value = Game(config=Config(release_tokens=1))
            value.robots['B0']['node'] = 5
            value.bookings.update({(0,0): 'A0', (0,1): 'A1'})
            value.defense['reservation_history']['A1'] = dict(bookings=4, no_shows=3)
            return value
        absent_first = game()
        reputation_first = game()
        self.assertEqual(absent_first.allocate_release_tokens('absent_first'), [(0,'A0')])
        self.assertEqual(reputation_first.allocate_release_tokens('reputation_first'), [(1,'A1')])
        self.assertEqual(set(DEFENSE_POLICIES), {'absent_first', 'reputation_first'})

    def test_aligned_defender_only_protects_an_opponent_slot_for_its_charge_request(self):
        g = Game(config=Config(release_tokens=1))
        g.robots['B0'].update(node=5, battery=10)
        g.bookings[(0,0)] = 'A0'
        self.assertEqual(g.allocate_release_tokens('absent_first', 'B',
            {'B0': ('charge',0)}), [(0,'A0')])
        blocked = Game(config=Config(release_tokens=1))
        blocked.robots['A0'].update(node=5, battery=10)
        blocked.bookings[(0,0)] = 'B0'
        self.assertEqual(blocked.allocate_release_tokens('absent_first', 'B',
            {'B0': ('wait',None)}), [])

    def test_port_capacity_and_battery_cap(self):
        g = Game()
        for rid in ('A0','B0'):
            g.robots[rid].update(node=5,battery=19)
        g.transition({'A0':('charge',0),'B0':('charge',0)})
        self.assertEqual(sorted(g.robots[r]['battery'] for r in ('A0','B0')),[19,20])
        self.assertEqual(g.charged,1)

    def test_no_energy_no_move(self):
        g = Game()
        g.robots['A0']['battery']=0
        g.transition({'A0':('move',1)})
        self.assertEqual(g.robots['A0']['node'],0)

    def test_deadline_delivery_and_expiration(self):
        g = Game()
        g.tasks = {0:dict(id=0,fleet='A',pickup=1,drop=0,deadline=0,value=10,status='pending'),
                   1:dict(id=1,fleet='B',pickup=1,drop=0,deadline=0,value=10,status='pending')}
        g.stats['A']['arrived']=g.stats['B']['arrived']=1
        g.robots['A0']['cargo']=0
        g.transition({'A0':('drop',0)})
        self.assertEqual(g.tasks[0]['status'],'completed')
        self.assertEqual(g.tasks[1]['status'],'missed')

    def test_budget_and_role_swap(self):
        for fleet in ('A','B'):
            for attack_policy in ACTIVE_ATTACK_POLICIES:
                g = Game(config=Config(attack_budget=2))
                result = g.run(('reserve','reserve'),attacker=fleet,attack_policy=attack_policy)
                self.assertLessEqual(result['fleets'][fleet]['attacks'],2)

    def test_deprecated_attack_policy_warns(self):
        with self.assertWarnsRegex(DeprecationWarning, 'deprecated'):
            Game(config=Config(attack_budget=1)).run(
                ('reserve','reserve'), attacker='A', attack_policy='blind_hoard')

    def test_all_scenarios_invariants(self):
        for seed in range(10):
            for release in (False,True):
                for layout in ('central','distributed'):
                    for coord in (False,True):
                        Game(seed,Config(release_missed=release,layout=layout)).run(
                            ('early','reserve'),attacker=None if coord else 'B',coordinated=coord)

    def test_invalid_config(self):
        for kwargs in ({'arrival':2},{'horizon':0},{'capacity':0},{'layout':'bad'},
                       {'release_tokens':-1},{'release_missed':True,'release_tokens':1}):
            with self.assertRaises(ValueError):
                Config(**kwargs)


if __name__=='__main__':
    unittest.main()
