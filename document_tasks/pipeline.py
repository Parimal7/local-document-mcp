"""Local statement tools. One explicit fictional layout; exact decimal arithmetic."""
import csv
from decimal import Decimal
from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile

import pdfplumber
import pypdfium2 as pdfium
from pypdf import PdfReader

ROOT=Path(__file__).resolve().parent
MONEY=r'[0-9][0-9,]*\.[0-9]{2}'
ROW=re.compile(r'^(\d{2}/\d{2}/\d{4})\s+(R\d{3})\s+(.+?)\s+(PURCHASE|REFUND|PAYMENT|FEE|TAX|INTEREST)\s+('+MONEY+r')\s+(DR|CR)$')
CONTROLS={'opening':'Opening balance','debits':'Total debits','credits':'Total credits','closing':'Closing balance'}

def money(text):return Decimal(text.replace(',','')).quantize(Decimal('0.01'))
def digest(value):return hashlib.sha256(value).hexdigest()

class Pipeline:
    def __init__(self,output):
        self.output=Path(output);self.output.mkdir(parents=True,exist_ok=True)
        self.registry={};self.extracted={};self.statements={};self.suggestions=[]
        self.db=sqlite3.connect(self.output/'ledger.sqlite')
        self.db.execute('CREATE TABLE IF NOT EXISTS statements (id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS transactions (id TEXT PRIMARY KEY, statement_id TEXT NOT NULL, data TEXT NOT NULL)')
    def register(self,name,path,password=None):
        # Host registers paths; model-facing tools accept opaque IDs only.
        self.registry[name]=(Path(path).resolve(),password)
    def _document(self,name):
        if name not in self.registry:raise ValueError('Unknown document ID')
        path,password=self.registry[name]
        if path.stat().st_size>20*1024*1024:raise ValueError('POC document size limit exceeded')
        return path,password
    def inspect_document(self,document_id):
        path,password=self._document(document_id);reader=PdfReader(path)
        encrypted=reader.is_encrypted
        if encrypted and (not password or not reader.decrypt(password)):
            return {'document_id':document_id,'encrypted':True,'status':'password_required','ready':False}
        if len(reader.pages)>20:raise ValueError('POC page limit exceeded')
        counts=[len((p.extract_text() or '').strip()) for p in reader.pages]
        return {'document_id':document_id,'encrypted':encrypted,'pages':len(counts),'page_routes':['text' if n>=40 else 'local_ocr' for n in counts],
                'status':'ready','ready':True,'sha256':digest(path.read_bytes())}
    def _ocr(self,path,page_index,password):
        with pdfium.PdfDocument(str(path),password=password) as doc:
            page=doc[page_index];bitmap=page.render(scale=3);image=bitmap.to_pil()
            with tempfile.TemporaryDirectory(prefix='local-statement-ocr-') as tmp:
                source=Path(tmp)/'page.png';image.save(source)
                process=subprocess.run(['tesseract',str(source),'stdout','--psm','6','tsv'],capture_output=True,text=True,timeout=40)
            image.close();bitmap.close();page.close()
        if process.returncode:raise ValueError('Local OCR failed')
        groups={}
        for word in csv.DictReader(io.StringIO(process.stdout),delimiter='\t'):
            if word['level']!='5' or not word['text'].strip():continue
            groups.setdefault((word['block_num'],word['par_num'],word['line_num']),[]).append(word)
        lines=[]
        for words in groups.values():
            x=min(int(w['left']) for w in words);y=min(int(w['top']) for w in words)
            right=max(int(w['left'])+int(w['width']) for w in words);bottom=max(int(w['top'])+int(w['height']) for w in words)
            lines.append({'text':' '.join(w['text'] for w in words),'bbox':[round(v/3,2) for v in (x,y,right,bottom)],'ocr_confidence':min(float(w['conf']) for w in words)})
        return sorted(lines,key=lambda line:line['bbox'][1])
    def extract_pdf_text(self,document_id):
        if document_id in self.extracted:return self.extracted[document_id]
        status=self.inspect_document(document_id)
        if not status['ready']:raise ValueError('Password required; provide it through the local host, never the model')
        path,password=self._document(document_id);pages=[]
        with pdfplumber.open(path,password=password) as pdf:
            for i,page in enumerate(pdf.pages):
                route=status['page_routes'][i]
                if route=='local_ocr':lines=self._ocr(path,i,password)
                else:lines=[{'text':line['text'],'bbox':[round(line[k],2) for k in ('x0','top','x1','bottom')]} for line in page.extract_text_lines(return_chars=False)]
                pages.append({'page':i+1,'route':route,'lines':lines})
        result={**status,'pages_data':pages,'ocr_used':any(p['route']=='local_ocr' for p in pages)}
        self.extracted[document_id]=result
        # Only explicit local artifacts contain full text. Tool receipts omit it.
        (self.output/(document_id+'.extraction.json')).write_text(json.dumps(result,indent=2))
        return result
    def extract_statement(self,document_id):
        if document_id in self.statements:return self.summary(document_id)
        extracted=self.extract_pdf_text(document_id)
        lines=[line['text'] for page in extracted['pages_data'] for line in page['lines']]
        text='\n'.join(lines)
        if 'Layout: POC-CARD-v1' not in text:raise ValueError('Unsupported layout: this POC only supports the fictional POC-CARD-v1 format')
        controls={};errors=[]
        for key,label in CONTROLS.items():
            found=re.findall(re.escape(label)+r':\s*('+MONEY+r')',text)
            if len(found)!=1:errors.append('missing_or_duplicate_control:'+key)
            else:controls[key]=str(money(found[0]))
        count=re.search(r'Transaction count:\s*(\d+)',text)
        identity=re.search(r'Account:\s*(\S+)',text);period=re.search(r'Period:\s*(\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2})',text)
        if not count or not identity or not period or 'Currency: INR' not in text:errors.append('missing_identity_or_currency_or_count')
        statement_id='stmt-'+digest(('FixtureBank|'+(identity[1] if identity else '')+'|'+(period[0] if period else '')).encode())[:20]
        rows=[];seen=set()
        for page in extracted['pages_data']:
            in_table=False;previous=None
            for line in page['lines']:
                value=line['text']
                if value.startswith('Date ') and 'Description' in value:in_table=True;continue
                if value.startswith('Fictional amounts.') or value.startswith('Page '):in_table=False;previous=None;continue
                if not in_table:continue
                found=ROW.fullmatch(value)
                if found:
                    date,ref,desc,kind,amount,direction=found.groups()
                    try:date=datetime.strptime(date,'%d/%m/%Y').date().isoformat()
                    except ValueError:errors.append('invalid_date:'+ref);continue
                    if ref in seen:errors.append('duplicate_reference:'+ref)
                    seen.add(ref)
                    if (kind in ('REFUND','PAYMENT'))!=(direction=='CR'):errors.append('kind_direction_mismatch:'+ref)
                    row={'id':'tx-'+digest((statement_id+'|'+ref).encode())[:24],'reference':ref,'date':date,'description':desc,'kind':kind.lower(),
                         'amount':str(money(amount)),'direction':direction,'currency':'INR',
                         'source':{'document_id':document_id,'sha256':extracted['sha256'],'page':page['page'],'bboxes':[line['bbox']],'route':page['route']}}
                    rows.append(row);previous=row
                elif value.startswith('ORDER ') and previous:
                    previous['description']+=' '+value;previous['source']['bboxes'].append(line['bbox'])
                else:
                    errors.append('unparsed_table_line:'+str(page['page'])+':'+value);previous=None
        statement={'statement_id':statement_id,'document_id':document_id,'source_sha256':extracted['sha256'],'controls':controls,'expected_count':int(count[1]) if count else None,
                   'transactions':rows,'parse_errors':errors,'ocr_review_required':extracted['ocr_used']}
        self.statements[document_id]=statement
        (self.output/(document_id+'.statement.json')).write_text(json.dumps(statement,indent=2))
        return self.summary(document_id)
    def summary(self,document_id):
        s=self.statements[document_id]
        return {'document_id':document_id,'statement_id':s['statement_id'],'transaction_count':len(s['transactions']),
                'currency':'INR','parse_error_count':len(s['parse_errors']),'ocr_review_required':s['ocr_review_required'],'next_tool':'validate_statement'}
    def validate_statement(self,document_id):
        if document_id not in self.statements:self.extract_statement(document_id)
        s=self.statements[document_id];rows=s['transactions'];issues=list(s['parse_errors'])
        debits=sum((money(r['amount']) for r in rows if r['direction']=='DR'),Decimal('0.00'))
        credits=sum((money(r['amount']) for r in rows if r['direction']=='CR'),Decimal('0.00'))
        c=s['controls'];checks={}
        checks['transaction_count']=len(rows)==s['expected_count']
        checks['debit_total']='debits' in c and debits==money(c['debits'])
        checks['credit_total']='credits' in c and credits==money(c['credits'])
        checks['closing_balance']=all(k in c for k in ('opening','closing')) and money(c['opening'])+debits-credits==money(c['closing'])
        if s['ocr_review_required']:issues.append('ocr_requires_human_review')
        issues.extend(k+'_mismatch' for k,v in checks.items() if not v)
        result={'document_id':document_id,'currency':'INR','validated':not issues,'checks':checks,'issues':issues,
                'calculated':{'debits':str(debits),'credits':str(credits),'closing':str(money(c['opening'])+debits-credits) if 'opening' in c else None},
                'ocr_review_required':s['ocr_review_required']}
        (self.output/(document_id+'.validation.json')).write_text(json.dumps(result,indent=2))
        return result
    def import_statement(self,document_id):
        validation=self.validate_statement(document_id)
        if not validation['validated']:return {'imported':False,'blocked':True,'issues':validation['issues']}
        s=self.statements[document_id]
        canonical={'controls':s['controls'],'rows':[{k:r[k] for k in ('reference','date','description','kind','amount','direction','currency')} for r in s['transactions']]}
        fingerprint=digest(json.dumps(canonical,sort_keys=True).encode())
        old=self.db.execute('SELECT fingerprint FROM statements WHERE id=?',(s['statement_id'],)).fetchone()
        if old:
            if old[0]!=fingerprint:return {'imported':False,'blocked':True,'issues':['statement_identity_content_conflict']}
            return {'imported':True,'already_imported':True,'new_transactions':0,'transaction_count':len(s['transactions'])}
        with self.db:
            self.db.execute('INSERT INTO statements VALUES (?,?)',(s['statement_id'],fingerprint))
            for row in s['transactions']:self.db.execute('INSERT INTO transactions VALUES (?,?,?)',(row['id'],s['statement_id'],json.dumps(row)))
        return {'imported':True,'already_imported':False,'new_transactions':len(s['transactions'])}
    def get_transaction_context(self,document_id,reference):
        if document_id not in self.statements:self.extract_statement(document_id)
        found=[r for r in self.statements[document_id]['transactions'] if r['reference']==reference]
        if len(found)!=1:raise ValueError('Transaction reference is missing or ambiguous')
        return found[0]
    def suggest_category(self,document_id,reference,category):
        allowed={'groceries','transport','books','fees','tax','interest','repayment','refund','unknown'}
        if category not in allowed:raise ValueError('Unsupported category')
        row=self.get_transaction_context(document_id,reference)
        suggestion={'transaction_id':row['id'],'reference':reference,'category':category,'status':'unreviewed_model_suggestion'}
        self.suggestions.append(suggestion);(self.output/'category-suggestions.json').write_text(json.dumps(self.suggestions,indent=2))
        return suggestion
    def close(self):self.db.close()
