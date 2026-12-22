"""Manual local entry point. No network, LLM, or real-data output to cloud."""
import argparse
import getpass
import json
from pathlib import Path
from pipeline import Pipeline

def main():
    parser=argparse.ArgumentParser(description='Local PDF POC; transaction parsing supports fictional POC-CARD-v1 only.')
    parser.add_argument('operation',choices=['inspect','text','extract','validate','import'])
    parser.add_argument('pdf',type=Path);parser.add_argument('--output',type=Path,default=Path('results/manual'))
    parser.add_argument('--ask-password',action='store_true')
    args=parser.parse_args()
    password=getpass.getpass('PDF password (not saved): ') if args.ask_password else None
    p=Pipeline(args.output);p.register('document',args.pdf,password)
    try:
        if args.operation=='inspect':result=p.inspect_document('document')
        elif args.operation=='text':
            extracted=p.extract_pdf_text('document')
            result={'document_id':'document','pages':extracted['pages'],'page_routes':extracted['page_routes'],'ocr_used':extracted['ocr_used'],
                    'text_saved_locally':str(args.output/'document.extraction.json')}
        elif args.operation=='extract':result=p.extract_statement('document')
        elif args.operation=='validate':
            result=p.validate_statement('document');result.pop('calculated',None)
        else:result=p.import_statement('document')
        print(json.dumps(result,indent=2))
    except Exception as e:parser.exit(1,type(e).__name__+': '+str(e)+'\n')
    finally:p.close()

if __name__=='__main__':main()
