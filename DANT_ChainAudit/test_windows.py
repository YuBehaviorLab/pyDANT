"""Independent reference calculations for the 38-site view and label guard."""
import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
from waveform_windows import Windows
from psth_guard import matched_psth, guard


def library():
    rng=np.random.default_rng(111)
    n=64
    a=rng.normal(size=(n,64)).astype(np.float32)
    b=np.roll(a,1,axis=1)
    a[3]*=6
    b[56]*=7
    b[:10]+=rng.normal(size=(10,64))*1.8
    w=Windows.__new__(Windows)
    w.grid=np.c_[np.zeros(n),np.arange(n)*20,np.ones(n)]
    w.arrays=(np.stack([a,b]),np.stack([a,b]))
    w.site_ids={1:np.arange(n)}
    w.order=np.array([0,1])
    w.sh=np.ones(2)
    w._neighborhood={}
    w._windows={}
    return w


class WindowTests(unittest.TestCase):
    def test_correlation(self):
        w=library()
        q=w.pair(0,1)
        other=w.pair(1,0)
        a,b=w.arrays[0]
        scores=[]
        for s in w.sites([0,1]):
            scores.append([np.corrcoef(a[s,2:-2].ravel(),b[s,k:k+60].ravel())[0,1] for k in range(5)])
        best=np.mean(scores,axis=0).argmax()
        self.assertNotAlmostEqual(q["a"],q["b"])
        self.assertAlmostEqual(q["w"],np.mean(scores,axis=0)[best])
        self.assertAlmostEqual(q["a"],scores[0][best])
        self.assertAlmostEqual(q["b"],other["a"])
        self.assertEqual(q["shiftB"],-1)
        self.assertEqual(other["shiftB"],1)
        self.assertEqual(w.pair(0,1,'40')['counts'],[40,40])
        self.assertEqual(w.pair(0,1,'strong14')['counts'],[14,14])
        self.assertEqual(list(map(len,w.view([0,1]))),[64,64])

    def test_coverage(self):
        w=library()
        w.arrays[0][0,40:]=np.nan
        q=w.pair(0,1)
        self.assertIsNotNone(q['a'])
        self.assertIsNone(q['b'])
        self.assertIsNone(q['w'])
        self.assertLess(q['energy'][1],0.5)
        self.assertEqual(list(map(len,w.view([0,1],full=True))),[40,64])

    def test_psth_guard(self):
        selected,counts=guard(np.array([1,1,1,1,0],bool),np.array([1,1,1,0,0],bool),np.array([.5,.499,np.nan]))
        np.testing.assert_array_equal(selected,[1,0,0,1,0])
        self.assertEqual([counts[k] for k in ('kept','low','missing','controls')],[1,1,1,1])

    def test_conditions(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'data'
            p.mkdir()
            c=dict(units=[],sessions={},settings={'psth_sigma_ms':25},mid=list(range(-295,500,10)))
            for idx,name in enumerate(['X','Y','Z']):
                day=str(idx)
                c['units'].append(dict(name=name,date=day,row=0))
                cond=[dict(key=['SRT','SRT','Tone',750 if idx<2 else 1500,'none',-1],n=12),
                      dict(key=None,n=60)]
                c['sessions'][day]=dict(ids=[idx],conditions=cond)
                rate=np.broadcast_to(np.arange(80),(2,3,80)).astype('<f4')
                rate[0,1]=0
                if idx==1:
                    rate[1]*=-1
                payload=dict(rates=base64.b64encode(rate.tobytes()).decode())
                (p/('session_'+day+'.js')).write_text('window.s='+json.dumps(payload)+';')
            (p/'catalog.js').write_text('window.catalog='+json.dumps(c)+';')
            r=matched_psth(d,['Z','Y','X'],np.array([1,2]),np.array([2,0]))
            self.assertAlmostEqual(r[0],1)
            self.assertTrue(np.isnan(r[1]))
