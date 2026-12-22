from pathlib import Path
from PIL import Image, ImageDraw
import pdfplumber
import pypdfium2 as pdfium
from pipeline import ROOT

out=ROOT/'tmp'/'pdfs';out.mkdir(parents=True,exist_ok=True)
tiles=[]
for source in sorted((ROOT/'output'/'pdf').glob('*.pdf')):
    password='synthetic-only' if source.stem=='encrypted' else None
    with pdfplumber.open(source,password=password) as pdf:
        for page in pdf.pages:
            assert all(c['x0']>=0 and c['x1']<=page.width+1 and c['top']>=0 and c['bottom']<=page.height+1 for c in page.chars)
    with pdfium.PdfDocument(str(source),password=password) as doc:
        for i,page in enumerate(doc):
            bitmap=page.render(scale=2);image=bitmap.to_pil().convert('RGB')
            if source.stem=='valid':image.save(out/f'valid-page-{i+1}.png')
            tile=Image.new('RGB',(300,450),'#e9edf2');thumb=image.copy();thumb.thumbnail((290,418))
            tile.paste(thumb,((300-thumb.width)//2,27));ImageDraw.Draw(tile).text((8,8),f'{source.stem} / page {i+1}',fill='black');tiles.append(tile)
            image.close();bitmap.close();page.close()
sheet=Image.new('RGB',(1200,450*((len(tiles)+3)//4)),'white')
for i,tile in enumerate(tiles):sheet.paste(tile,((i%4)*300,(i//4)*450))
sheet.save(out/'fixture-contact-sheet.png')
print('Checked page text bounds and rendered all 16 fixture pages to '+str(out))
