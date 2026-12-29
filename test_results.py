import csv, unittest
from pathlib import Path
def rows(name):
    with Path(__file__).with_name(name+'.csv').open() as f:
        return list(csv.DictReader(f))
class Results(unittest.TestCase):
    def test_cases(self):
        rs=rows('experiments')
        self.assertEqual(len(rs),1020)
        groups={}
        for r in rs:
            key=(r['scenario'],r['base'],r['deadline'])
            groups.setdefault(key,{})[r['policy']]=int(r['on_time'])
            a,b,c=[int(r[k]) for k in ('Delta','Nile','Cairo')]
            self.assertTrue(0<=a<=(0 if key[0]=='Delta outage' else 65) and 0<=b<=40 and 0<=c<=45)
            self.assertEqual(a+b+c+int(r['unfilled']),int(r['requested']))
            self.assertEqual(a+b+c,int(r['on_time'])+int(r['late']))
            self.assertEqual(8*a+10*b+13*c,int(r['cost']))
        self.assertEqual(len(groups),340)
        for g in groups.values():
            self.assertEqual(len(g),3)
            self.assertEqual(g['Deadline first'],max(g.values()))
    def test_forecast(self):
        rs=rows('forecasts')
        self.assertEqual([int(r['day']) for r in rs],list(range(57,85)))
        for k,v in zip(['last_week','mean7','regression'],[3.36,4.89,2.53]):
            self.assertEqual(round(sum(abs(float(r[k])-int(r['actual'])) for r in rs)/28,2),v)
