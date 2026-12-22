"""Generate fictional statements, including known failure cases. No real data."""
from pathlib import Path
import json
import shutil
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.lib.utils import ImageReader
from pypdf import PdfReader, PdfWriter
import pypdfium2 as pdfium

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'output'/'pdf'
ROWS=[
 ('01/10/2026','R001','GROVE GROCERY MARKET','PURCHASE','1,234.56','DR'),
 ('02/10/2026','R002','METRO RAIL','PURCHASE','75.00','DR'),
 ('03/10/2026','R003','READ MORE BOOKSHOP ONLINE|ORDER 4821','PURCHASE','480.25','DR'),
 ('03/10/2026','R004','READ MORE BOOKSHOP ONLINE|ORDER 4822','PURCHASE','480.25','DR'),
 ('04/10/2026','R005','READ MORE REFUND','REFUND','120.00','CR'),
 ('05/10/2026','R006','PAYMENT RECEIVED','PAYMENT','1,500.00','CR'),
 ('06/10/2026','R007','ANNUAL CARD FEE','FEE','199.00','DR'),
 ('06/10/2026','R008','TAX ON CARD FEE','TAX','35.82','DR'),
 ('07/10/2026','R009','INTEREST CHARGE','INTEREST','12.34','DR'),
 ('08/10/2026','R010','NX*8172','PURCHASE','99.99','DR'),
]

def statement(name,rows=None,closing='1,997.21',layout='POC-CARD-v1'):
    rows=ROWS if rows is None else rows
    c=canvas.Canvas(str(OUT/(name+'.pdf')),pagesize=A4,invariant=1)
    c.setTitle('Fictional credit card statement - '+name)
    width,height=A4
    for page,subset in enumerate((rows[:6],rows[6:]),1):
        c.setFillColor(HexColor('#132b43'));c.rect(0,height-112,width,112,fill=1,stroke=0)
        c.setFillColorRGB(1,1,1);c.setFont('Helvetica-Bold',20);c.drawString(38,height-44,'FixtureBank | Credit Card')
        c.setFont('Helvetica',10);c.drawString(38,height-67,'SYNTHETIC TEST DATA - NOT A REAL ACCOUNT')
        c.setFillColor(HexColor('#132b43'));c.setFont('Helvetica',9)
        for i,text in enumerate([f'Layout: {layout}','Account: TEST-0000','Period: 2026-10-01 to 2026-10-31','Currency: INR']):c.drawString(38,height-143-i*17,text)
        if page==1:
            for i,text in enumerate(['Opening balance: 1,000.00','Total debits: 2,617.21','Total credits: 1,620.00',f'Closing balance: {closing}','Transaction count: 10']):c.drawString(330,height-143-i*17,text)
        top=height-255
        c.setFillColor(HexColor('#e6edf3'));c.rect(34,top-5,width-68,23,fill=1,stroke=0)
        c.setFillColor(HexColor('#132b43'));c.setFont('Helvetica-Bold',8)
        for x,text in [(38,'Date'),(101,'Ref'),(143,'Description'),(372,'Kind'),(468,'Amount'),(535,'D/C')]:c.drawString(x,top+3,text)
        y=top-28
        for row in subset:
            date,ref,desc,kind,amount,direction=row
            c.setFont('Helvetica',8)
            for x,text in [(38,date),(101,ref),(143,desc.split('|')[0]),(372,kind),(535,direction)]:c.drawString(x,y,text)
            c.drawRightString(520,y,amount)
            if '|' in desc:
                c.setFillColor(HexColor('#405972'));c.drawString(143,y-13,desc.split('|')[1]);c.setFillColor(HexColor('#132b43'))
            y-=40 if '|' in desc else 30
            c.setStrokeColor(HexColor('#dfe6ec'));c.line(34,y+12,width-34,y+12)
        c.setFont('Helvetica',8);c.setFillColor(HexColor('#405972'))
        c.drawString(38,47,'Fictional amounts. Every row has a reference; repeated purchases are intentional.')
        c.drawRightString(width-38,30,f'Page {page} of 2')
        c.showPage()
    c.save()

def generate():
    OUT.mkdir(parents=True,exist_ok=True)
    statement('valid')
    statement('wrong-total',closing='1,998.21')
    statement('missing-row',rows=ROWS[:-1])
    broken=list(ROWS);broken[-1]=(*broken[-1][:4],'99.O9','DR');statement('malformed-row',rows=broken)
    statement('unsupported',layout='OTHER-LAYOUT')
    # Same document content in another filename: import must be idempotent.
    shutil.copyfile(OUT/'valid.pdf',OUT/'duplicate.pdf')
    writer=PdfWriter(clone_from=PdfReader(OUT/'valid.pdf'))
    writer.encrypt('synthetic-only',algorithm='AES-256-R5');writer.write(OUT/'encrypted.pdf')
    scan=canvas.Canvas(str(OUT/'scanned.pdf'),pagesize=A4,invariant=1)
    with pdfium.PdfDocument(str(OUT/'valid.pdf')) as pdf:
        for page in pdf:
            bitmap=page.render(scale=3)
            image=bitmap.to_pil()
            scan.drawImage(ImageReader(image),0,0,width=A4[0],height=A4[1]);scan.showPage()
            image.close();bitmap.close();page.close()
    scan.save()
    (ROOT/'fixture-truth.json').write_text(json.dumps({'count':10,'opening':'1000.00','debits':'2617.21','credits':'1620.00','closing':'1997.21',
        'rows':[{'date':r[0],'reference':r[1],'description':r[2].replace('|',' '),'kind':r[3].lower(),'amount':r[4].replace(',',''),'direction':r[5]} for r in ROWS]},indent=2))
    print('Created 8 fictional PDF fixtures in '+str(OUT))

if __name__=='__main__':generate()
