import json
from pathlib import Path
import tempfile
import unittest
from pipeline import Pipeline, ROOT

class StatementTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='statement-test-');self.p=Pipeline(self.tmp.name)
        for path in (ROOT/'output'/'pdf').glob('*.pdf'):self.p.register(path.stem,path)
    def tearDown(self):self.p.close();self.tmp.cleanup()
    def test_exact_rows_and_source_evidence(self):
        self.p.extract_statement('valid');s=self.p.statements['valid']
        truth=json.loads((ROOT/'fixture-truth.json').read_text())
        self.assertEqual(len(s['transactions']),10)
        for row,want in zip(s['transactions'],truth['rows']):
            for key in ('reference','description','kind','amount','direction'):self.assertEqual(row[key],want[key])
            self.assertIn(row['source']['page'],(1,2));self.assertTrue(row['source']['bboxes']);self.assertEqual(len(row['source']['sha256']),64)
        self.assertEqual(len(s['transactions'][2]['source']['bboxes']),2)
    def test_exact_decimal_controls(self):
        v=self.p.validate_statement('valid');self.assertTrue(v['validated'])
        self.assertEqual(v['currency'],'INR');self.assertEqual(self.p.summary('valid')['currency'],'INR')
        self.assertEqual(v['calculated'],{'debits':'2617.21','credits':'1620.00','closing':'1997.21'})
    def test_refund_and_repayment_remain_distinct(self):
        self.assertEqual(self.p.get_transaction_context('valid','R005')['kind'],'refund')
        self.assertEqual(self.p.get_transaction_context('valid','R006')['kind'],'payment')
        self.assertEqual(self.p.get_transaction_context('valid','R006')['direction'],'CR')
    def test_similar_purchases_not_collapsed(self):
        a=self.p.get_transaction_context('valid','R003');b=self.p.get_transaction_context('valid','R004')
        self.assertEqual(a['amount'],b['amount']);self.assertNotEqual(a['id'],b['id'])
    def test_duplicate_import_is_idempotent(self):
        self.assertEqual(self.p.import_statement('valid')['new_transactions'],10)
        self.assertEqual(self.p.import_statement('valid')['new_transactions'],0)
        self.assertEqual(self.p.import_statement('duplicate')['new_transactions'],0)
        self.assertEqual(self.p.db.execute('SELECT count(*) FROM transactions').fetchone()[0],10)
    def test_conflicting_statement_identity_blocked(self):
        self.p.import_statement('valid');self.p.extract_statement('duplicate')
        rows=self.p.statements['duplicate']['transactions'];rows[0]['amount']='1234.55';rows[-1]['amount']='100.00'
        self.assertTrue(self.p.validate_statement('duplicate')['validated'])
        self.assertIn('statement_identity_content_conflict',self.p.import_statement('duplicate')['issues'])
        self.assertEqual(self.p.db.execute('SELECT count(*) FROM transactions').fetchone()[0],10)
    def test_incorrect_total_blocks_import(self):
        self.assertIn('closing_balance_mismatch',self.p.validate_statement('wrong-total')['issues'])
        self.assertFalse(self.p.import_statement('wrong-total')['imported'])
        self.assertEqual(self.p.db.execute('SELECT count(*) FROM transactions').fetchone()[0],0)
    def test_missing_row_blocks_import(self):
        v=self.p.validate_statement('missing-row');self.assertFalse(v['checks']['transaction_count'])
        self.assertFalse(self.p.import_statement('missing-row')['imported'])
    def test_malformed_row_not_silently_dropped(self):
        v=self.p.validate_statement('malformed-row');self.assertTrue(any(s.startswith('unparsed_table_line:') for s in v['issues']))
        self.assertFalse(self.p.import_statement('malformed-row')['imported'])
    def test_unknown_layout_and_document_ids_rejected(self):
        with self.assertRaisesRegex(ValueError,'Unsupported layout'):self.p.extract_statement('unsupported')
        with self.assertRaisesRegex(ValueError,'Unknown document'):self.p.inspect_document('../../private')
    def test_password_required_and_wrong_password(self):
        self.assertEqual(self.p.inspect_document('encrypted')['status'],'password_required')
        self.p.register('encrypted',ROOT/'output/pdf/encrypted.pdf','incorrect')
        self.assertEqual(self.p.inspect_document('encrypted')['status'],'password_required')
        with self.assertRaisesRegex(ValueError,'Password required'):self.p.extract_statement('encrypted')
    def test_encrypted_extraction_with_host_password(self):
        self.p.register('encrypted',ROOT/'output/pdf/encrypted.pdf','synthetic-only')
        self.assertTrue(self.p.validate_statement('encrypted')['validated'])
        self.assertNotIn('synthetic-only',json.dumps(self.p.extracted['encrypted']))
    def test_local_ocr_routing_and_review_gate(self):
        self.assertEqual(self.p.inspect_document('scanned')['page_routes'],['local_ocr','local_ocr'])
        self.p.extract_statement('scanned');v=self.p.validate_statement('scanned')
        self.assertTrue(v['ocr_review_required']);self.assertFalse(v['validated'])
        self.assertIn('ocr_requires_human_review',v['issues']);self.assertFalse(self.p.import_statement('scanned')['imported'])
        # Recovered OCR rows are still reviewed rather than treated as ground truth.
        self.assertGreater(len(self.p.statements['scanned']['transactions']),0)
    def test_categories_cannot_change_canonical_amounts(self):
        before=self.p.get_transaction_context('valid','R001')['amount']
        self.assertEqual(self.p.suggest_category('valid','R001','groceries')['status'],'unreviewed_model_suggestion')
        self.assertEqual(self.p.get_transaction_context('valid','R001')['amount'],before)
        with self.assertRaisesRegex(ValueError,'Unsupported category'):self.p.suggest_category('valid','R001','invented')

if __name__=='__main__':unittest.main(verbosity=2)
