import unittest
from warehouse import Config, Game
from warehouse.policies import decide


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

    def test_information_boundary(self):
        g = Game()
        obs = g.observe('A')
        self.assertEqual({r['fleet'] for r in obs['robots']},{'A'})
        obs['robots'][0]['battery']=999
        self.assertNotEqual(g.robots['A0']['battery'],999)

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
            g = Game(config=Config(attack_budget=2))
            result = g.run(('reserve','reserve'),attacker=fleet)
            self.assertEqual(result['fleets'][fleet]['attacks'],2)

    def test_all_scenarios_invariants(self):
        for seed in range(10):
            for release in (False,True):
                for layout in ('central','distributed'):
                    for coord in (False,True):
                        Game(seed,Config(release_missed=release,layout=layout)).run(
                            ('early','reserve'),attacker=None if coord else 'B',coordinated=coord)

    def test_invalid_config(self):
        for kwargs in ({'arrival':2},{'horizon':0},{'capacity':0},{'layout':'bad'}):
            with self.assertRaises(ValueError):
                Config(**kwargs)


if __name__=='__main__':
    unittest.main()
