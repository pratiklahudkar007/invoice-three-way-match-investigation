import tempfile,unittest
from pathlib import Path
from fastapi.testclient import TestClient
from engine import PO,Invoice,evaluate,fixture,benchmark
from app import create_app

def inv(id,qty=10,price=100,supplier='V',ref=None,po='P',day=1):
    return Invoice(id,po,supplier,ref or id,qty,price,day,'synthetic')
class Rules(unittest.TestCase):
    def setUp(self): self.po=PO('P','V','X',10,100,10)
    def test_split(self):
        rows=evaluate([self.po],[inv('A',4),inv('B',6,day=2)])
        self.assertEqual([r['reasons'] for r in rows],[[],[]]);self.assertEqual(rows[1]['prior_reserved'],4)
    def test_over_order(self):
        r=evaluate([self.po],[inv('A',11)])[0];self.assertIn('ORDER_QUANTITY_EXCEEDED',r['reasons'])
    def test_receipt(self):
        p=PO('P','V','X',10,100,5);r=evaluate([p],[inv('A')])[0]
        self.assertEqual(r['reasons'],['RECEIPT_QUANTITY_EXCEEDED'])
    def test_duplicate(self):
        rows=evaluate([self.po],[inv('A',4,ref='ABC-12'),inv('B',4,ref='abc12',day=2)])
        self.assertIn('DUPLICATE_REFERENCE',rows[1]['reasons']);self.assertEqual(rows[1]['duplicate_of'],'A')
    def test_supplier(self):
        self.assertIn('SUPPLIER_MISMATCH',evaluate([self.po],[inv('A',supplier='Z')])[0]['reasons'])
    def test_unknown(self):
        self.assertEqual(evaluate([self.po],[inv('A',po='X')])[0]['reasons'],['UNKNOWN_PO'])
    def test_tolerance(self):
        self.assertEqual(evaluate([self.po],[inv('A',price=101)],100)[0]['reasons'],[])
        self.assertIn('UNIT_PRICE_VARIANCE',evaluate([self.po],[inv('A',price=102)],100)[0]['reasons'])
    def test_flagged_does_not_reserve(self):
        r=evaluate([self.po],[inv('A',10,price=200),inv('B',10,day=2)])
        self.assertEqual(r[1]['prior_reserved'],0);self.assertEqual(r[1]['reasons'],[])
    def test_tolerance_bounds(self):
        with self.assertRaises(ValueError):evaluate([self.po],[],501)
    def test_fixture(self):
        p,i=fixture();b=benchmark(p,i);self.assertEqual(b,benchmark(*fixture()));self.assertEqual(b['invoices'],543);self.assertEqual(b['match']['tp']+b['match']['fn'],b['injected_positive']);self.assertNotIn('label',evaluate(p,i)[0])
class API(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.path=Path(self.temp.name)/'test.db';self.client=TestClient(create_app(self.path))
        self.case=self.client.get('/api/queue').json()['rows'][0]['invoice_id'];self.url='/api/cases/'+self.case
    def tearDown(self):self.client.close();self.temp.cleanup()
    def test_assets(self):
        for path in ('/','/ui.js','/style.css'):self.assertEqual(self.client.get(path).status_code,200)
    def test_queue_filter(self):
        r=self.client.get('/api/queue?reason=DUPLICATE_REFERENCE&limit=2').json()
        self.assertGreater(r['total'],0);self.assertTrue(all('DUPLICATE_REFERENCE' in x['reasons'] for x in r['rows']));self.assertEqual(len(r['rows']),2)
    def test_bounds(self):self.assertEqual(self.client.get('/api/evaluation?tolerance_bps=-1').status_code,422)
    def test_unknown(self):self.assertEqual(self.client.get('/api/cases/UNKNOWN').status_code,404)
    def test_decisions_and_history(self):
        result=self.client.post(self.url+'/decision',json={'version':0,'status':'Needs evidence','note':'Request receipt proof'})
        self.assertEqual(result.status_code,200);self.assertEqual(result.json()['version'],1);self.assertEqual(len(result.json()['history']),1)
        self.assertEqual(self.client.post(self.url+'/decision',json={'version':0,'status':'Escalated','note':'Incorrect stale request'}).status_code,409)
        self.assertEqual(self.client.post(self.url+'/decision',json={'version':1,'status':'Resolved','note':'Reviewed receipt evidence'}).status_code,200)
        self.assertEqual(len(self.client.get(self.url).json()['history']),2)
        self.assertEqual(self.client.post(self.url+'/decision',json={'version':2,'status':'Escalated','note':'Closed case cannot reopen'}).status_code,409)
        with TestClient(create_app(self.path)) as reopened:self.assertEqual(reopened.get(self.url).json()['status'],'Resolved')
    def test_note_validation(self):
        self.assertEqual(self.client.post(self.url+'/decision',json={'version':0,'status':'Escalated','note':'        '}).status_code,422)
    def test_summary_and_resolve(self):
        before=self.client.get('/api/summary').json()['open']
        self.client.post(self.url+'/decision',json={'version':0,'status':'Resolved','note':'Reviewed supporting documents'})
        self.assertEqual(self.client.get('/api/summary').json()['open'],before-1)
        self.assertEqual(self.client.get('/api/queue?status=Resolved').json()['total'],1)
if __name__=='__main__':unittest.main()
