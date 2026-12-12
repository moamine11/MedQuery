"""Frozen-source NLME geometry benchmark; optional bounded crop OCR."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import os
import cv2
import numpy as np
import pymupdf
from ingestion.extraction.raster_grid import grid


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def run(args):
    cv2.setNumThreads(1)
    spec=json.loads(args.benchmark.read_text())
    samples=[s for s in spec['samples'] if s['test_group']=='pharmaceutical_ocr_table']
    if not samples: raise ValueError('No pharmaceutical benchmark pages')
    args.output.mkdir(parents=True,exist_ok=False)
    totals=Counter();summaries=[]
    with (args.output/'grid_candidates.jsonl').open('x',encoding='utf8') as out:
        for s in samples:
            root=args.raw_root.resolve();path=(root/s['source_path']).resolve()
            if not path.is_relative_to(root) or sha(path)!=s['asset_sha256']:
                raise ValueError('Source hash/path mismatch: '+str(path))
            with pymupdf.open(path) as pdf:
                page=pdf[s['physical_page']-1]
                if page.rotation!=0: raise ValueError('Rotated source requires separate routing')
                pix=page.get_pixmap(dpi=144,colorspace=pymupdf.csRGB,alpha=False)
                rgb=np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width,3).copy()
                g=grid(rgb)
                g.update({k:s[k] for k in ('asset_key','asset_sha256','source_path','physical_page')})
                name=f"{path.stem}_{s['physical_page']:02d}"
                w,h=g['image_size'];matrix=np.array(g['matrix'])
                # Original raster, deskewed. Stamps remain visible in OCR crops.
                aligned=cv2.warpAffine(rgb,matrix,(w,h),borderValue=(255,255,255))
                overlay=aligned.copy();counts=Counter(); budget=args.ocr_cells
                # Cache native word evidence once. A transformed word must fit
                # completely inside a candidate cell; crossing words are not assigned.
                native=[]
                for x0,y0,x1,y1,text,*_ in page.get_text('words'):
                    pts=np.array([[x0,y0],[x1,y0],[x1,y1],[x0,y1]],dtype=float)
                    pts*=np.array([w/page.rect.width,h/page.rect.height])
                    corrected=pts@matrix[:,:2].T+matrix[:,2]
                    native.append((corrected.min(axis=0),corrected.max(axis=0),
                        {'text':text,'bbox':[x0/page.rect.width,y0/page.rect.height,x1/page.rect.width,y1/page.rect.height]}))
                if budget:
                    hp=page.get_pixmap(dpi=288,colorspace=pymupdf.csRGB,alpha=False)
                    high=np.frombuffer(hp.samples,np.uint8).reshape(hp.height,hp.width,3)
                    sx,sy=hp.width/w,hp.height/h
                    scale=np.diag([sx,sy,1.]);affine=np.vstack([matrix,[0,0,1]])
                    hi_aligned=cv2.warpAffine(high,(scale@affine@np.linalg.inv(scale))[:2],(hp.width,hp.height),borderValue=(255,255,255))
                for row in g['rows']:
                    for cell in row['cells']:
                        counts[cell['status']]+=1
                        l,t,r,b=cell['aligned_box_px']
                        color=(0,155,0) if cell['status']=='four_edge_candidate' else (225,150,0)
                        cv2.rectangle(overlay,(l,t),(r,b),color,1)
                        # Native hidden OCR is retained as evidence only, never used as truth.
                        cell['native_word_evidence']=[word for lo,hi,word in native if l<=lo[0] and t<=lo[1] and hi[0]<=r and hi[1]<=b] if cell['status']=='four_edge_candidate' else []
                        if budget and cell['status']=='four_edge_candidate' and cell['col'] in (2,3,4):
                            # PSM 6 retains multi-line cell contents. Original red stamps retained.
                            crop=hi_aligned[round((t+3)*sy):round((b-3)*sy),round((l+3)*sx):round((r-3)*sx)]
                            crop=cv2.copyMakeBorder(crop,12,12,12,12,cv2.BORDER_CONSTANT,value=(255,255,255))
                            ok,png=cv2.imencode('.png',cv2.cvtColor(crop,cv2.COLOR_RGB2BGR))
                            if not ok:raise ValueError('Cannot encode crop')
                            cmd=[args.tesseract,'stdin','stdout','-l','fra+eng','--psm','6','--dpi','288']
                            if args.tessdata:cmd+=['--tessdata-dir',str(args.tessdata)]
                            proc=subprocess.run(cmd,input=png.tobytes(),capture_output=True,timeout=45,check=True,env={**os.environ,'OMP_THREAD_LIMIT':'1'})
                            cell['crop_ocr_candidate']=proc.stdout.decode('utf8').strip()
                            (args.output/f"{name}_r{cell['row']:03d}_c{cell['col']}.png").write_bytes(png.tobytes())
                            counts['crop_ocr_attempts']+=1;budget-=1
                cv2.imwrite(str(args.output/f'{name}_overlay.png'),cv2.cvtColor(overlay,cv2.COLOR_RGB2BGR))
                g['counts']=dict(counts);out.write(json.dumps(g,ensure_ascii=False,allow_nan=False)+'\n')
                totals.update(counts);summaries.append({'page':name,'status':g['status'],'reason':g['reason'],'deskew_degrees':g['deskew_degrees'],'row_bands':len(g['rows']),'counts':dict(counts)})
    summary={'purpose':'Review-only geometry and crop OCR; no row accuracy or retrieval approval','pages':len(samples),'counts':dict(totals),'per_page':summaries,'opencv':cv2.__version__}
    (args.output/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf8');print(json.dumps(summary,indent=2))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--benchmark',required=True,type=Path);p.add_argument('--raw-root',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    p.add_argument('--ocr-cells',type=int,default=0,help='Maximum cells OCRed per page; zero disables OCR')
    p.add_argument('--tesseract',default='tesseract');p.add_argument('--tessdata',type=Path)
    a=p.parse_args();
    if not 0<=a.ocr_cells<=300:p.error('--ocr-cells must be 0..300')
    run(a)

if __name__=='__main__':main()
