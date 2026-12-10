import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('batch',Path(__file__).resolve().parents[1]/'tools/analyse_all_lake_imagery.py')
batch=importlib.util.module_from_spec(spec);spec.loader.exec_module(batch)


class BatchRecoveryTests(unittest.TestCase):
    def test_unpublished_and_retryable_failure_prevent_false_completion(self):
        with tempfile.TemporaryDirectory() as directory:
            original=(batch.BATCH,batch.DB,batch.STATUS)
            try:
                batch.BATCH=Path(directory);batch.DB=Path(directory)/'analysis.sqlite3';batch.STATUS=Path(directory)/'progress.json'
                db=batch.connection()
                payload=json.dumps({'lakes':[{'lake':'소양호','cd':'1012110'}]})
                result=json.dumps({'esri':{'status':'failed'},'vworld':{'status':'matched'}})
                db.execute('INSERT INTO regions(tile,ordinal,payload,result,attempts,published) VALUES(?,?,?,?,?,?)',('tile',0,payload,result,1,0));db.commit()
                status=batch.summary(db);self.assertEqual(status['status'],'running');self.assertEqual(status['retryPending'],1);self.assertEqual(status['published'],0)
                db.execute('UPDATE regions SET published=1');db.commit();self.assertEqual(batch.summary(db)['status'],'running')
                db.execute('UPDATE regions SET attempts=3');db.commit();status=batch.summary(db)
                self.assertEqual(status['status'],'complete');self.assertEqual(status['esriFailed'],1);self.assertEqual(status['processed'],1)
                self.assertEqual(json.loads(batch.STATUS.read_text())['status'],'complete');db.close()
            finally:batch.BATCH,batch.DB,batch.STATUS=original


if __name__=='__main__':unittest.main()
