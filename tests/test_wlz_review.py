import copy
import json
import subprocess
import sys
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from wlz_review import apply_review

class ReviewTest(unittest.TestCase):
    def test_scope_and_idempotence(self):
        fc=json.loads((ROOT/'data/wlz_inland.geojson').read_text())
        before=copy.deepcopy(fc)
        self.assertEqual(apply_review(fc),before)
        self.assertEqual(len(fc['features']),42)
        for a,b in zip(fc['features'],before['features']):
            self.assertEqual(a['geometry'],b['geometry'])
            self.assertEqual(a['properties']['geometryStatus'],'approximate')
        for f in fc['features']:
            p=f['properties']
            if p['office'] in ('구리시','하남시','수원시'):
                self.assertEqual(p['craft']['unpowered'],'unknown')

    def test_calendar_and_craft(self):
        js=(ROOT/'index.html').read_text()
        code=js[js.index('function wlzCanoeStatus('):js.index('function _lazyLoadWlz(')]
        code+='''
const assert=require('assert');
const dated={schedule:{kind:'dated',start:'2026-08-01',end:'2029-07-31'}};
assert.equal(wlzPeriodStatus(dated,'2026-08-01'),'현재 지정기간');
assert.equal(wlzPeriodStatus(dated,'2029-07-31'),'현재 지정기간');
assert(wlzPeriodStatus(dated,'2029-08-01').includes('변경 고시'));
const annual={schedule:{kind:'annual',start:'06-01',end:'08-31'}};
assert.equal(wlzPeriodStatus(annual,'2026-06-01'),'현재 금지기간');
assert.equal(wlzPeriodStatus(annual,'2026-08-31'),'현재 금지기간');
assert.equal(wlzPeriodStatus(annual,'2026-12-13'),'계절 금지기간 외');
assert.equal(wlzCraftStatus({target:'동력 금지',craft:{unpowered:'unknown'}}),0);
assert.equal(wlzCraftStatus({craft:{unpowered:'prohibited'}}),1);
assert.equal(wlzCraftStatus({craft:{unpowered:'not-targeted'}}),-1);
'''
        subprocess.run(['node','-e',code],check=True)

if __name__=='__main__':unittest.main()
