"""Prepara fundos uniformes para Stories, mantendo a versão original de cada foto."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib, io, json, os, sys, time
import numpy as np
from PIL import Image
from scipy import ndimage

repo=Path(sys.argv[1]).resolve(); cachefile=Path(sys.argv[2]).resolve()
partial='--parcial' in sys.argv
base=repo/'fotos'; out=base/'recortes';out.mkdir(exist_ok=True)
cache=json.loads(cachefile.read_text('utf8')) if cachefile.is_file() else {}
indexfile=base/'indice.json'
if not partial:
    source=json.loads(indexfile.read_text('utf8'))
else:
    source={p.stem:hashlib.sha256(p.read_bytes()).hexdigest()[:16] for p in base.glob('*/*.webp')}
def crop(source_file):
    with Image.open(source_file) as image:
        rgba=np.array(image.convert('RGBA'))
    rgb=rgba[:,:,:3];alpha=rgba[:,:,3]
    edge=np.concatenate((rgba[0],rgba[-1],rgba[:,0],rgba[:,-1]))
    if np.mean(edge[:,3]<10)>.60 and np.mean(alpha<10)>.04:return 'transparente',None
    solid=edge[edge[:,3]>220,:3]
    if len(solid)<8:return 'revisar',None
    background=np.median(solid,axis=0).astype(np.int16)
    dist=np.max(np.abs(solid.astype(np.int16)-background),axis=1)
    if np.mean(dist<=12)<.68:return 'revisar',None
    # A nearly white product keeps much of its edge shading at this conservative threshold.
    tolerance=6 if np.min(background)>225 else 12
    near=np.max(np.abs(rgb.astype(np.int16)-background),axis=2)<=tolerance
    candidate=near|(alpha<8)
    seeds=np.zeros_like(candidate)
    seeds[0]=candidate[0];seeds[-1]=candidate[-1];seeds[:,0]=candidate[:,0];seeds[:,-1]=candidate[:,-1]
    bg=ndimage.binary_propagation(seeds,mask=candidate)
    remaining=(~bg)&(alpha>20)
    if (bg&(alpha>20)).mean()<.015:return 'revisar',None
    if remaining.mean()<.02:
        # Long narrow tools can cover less than 2% of an otherwise white product shot.
        labels,n=ndimage.label(remaining)
        if not n:return 'revisar',None
        sizes=np.bincount(labels.ravel());largest=1+sizes[1:].argmax()
        span=ndimage.find_objects(labels==largest,max_label=1)[0]
        height,width=alpha.shape
        thin_tool=(sizes[largest]>=max(32,alpha.size*.0007)
                   and max((span[0].stop-span[0].start)/height,(span[1].stop-span[1].start)/width)>.50)
        if not thin_tool:return 'revisar',None
    rgba[bg,3]=0
    buffer=io.BytesIO()
    Image.fromarray(rgba).save(buffer,'WEBP',quality=86,method=2)
    return 'recortada',buffer.getvalue()
def process(pair):
    code,identity=pair;dest=out/code[-2:]/(code+'.webp');entry=cache.get(code)
    if entry and entry[0]==identity and (entry[1]=='transparente' or (entry[1]!='revisar' and dest.is_file())):return code,entry
    status,blob=crop(base/code[-2:]/(code+'.webp'))
    if blob is not None:
        dest.parent.mkdir(exist_ok=True)
        tmp=dest.with_suffix('.partial');tmp.write_bytes(blob);tmp.replace(dest)
        status=hashlib.sha256(blob).hexdigest()[:16]
    return code,[identity,status]
start=time.monotonic();updated={}
with ThreadPoolExecutor(max_workers=6) as workers:
    for i,(code,entry) in enumerate(workers.map(process,source.items()),1):
        updated[code]=entry
        if i%1000==0:print(i,'/',len(source),round(time.monotonic()-start),'s',flush=True)
def save(path,doc):
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(doc,separators=(',',':'),sort_keys=True),'utf8');tmp.replace(path)
save(cachefile,updated)
if not partial:
    for f in out.glob('*/*.webp'):
        if f.stem not in updated or updated[f.stem][1] in ['transparente','revisar']:f.unlink()
    save(base/'banco.json',updated)
totals={k:sum(v[1]==k for v in updated.values()) for k in ['transparente','revisar']}
print(len(updated),'produtos;',len(updated)-sum(totals.values()),'recortes;',totals,flush=True)

