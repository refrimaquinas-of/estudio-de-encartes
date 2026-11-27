"""Prepara fundos uniformes para Stories, mantendo a versão original de cada foto."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib, io, json, os, sys, time
import numpy as np
from PIL import Image
from scipy import ndimage
from refinar_sombras import clear_studio_shadow

repo=Path(sys.argv[1]).resolve(); cachefile=Path(sys.argv[2]).resolve()
partial='--parcial' in sys.argv
base=repo/'fotos'; out=base/'recortes';out.mkdir(exist_ok=True)
cache=json.loads(cachefile.read_text('utf8')) if cachefile.is_file() else {}
indexfile=base/'indice.json'
if not partial:
    source=json.loads(indexfile.read_text('utf8'))
else:
    source={p.stem:hashlib.sha256(p.read_bytes()).hexdigest()[:16] for p in base.glob('*/*.webp')}
def clear_white_openings(rgba):
    # A studio-white opening typically has a broad, nearly flat interior, unlike
    # a white housing with shaded surfaces or a printed label with text.
    pixels=rgba[:,:,:3]
    white=(pixels.min(axis=2)>=248)&(rgba[:,:,3]>=230)
    labels,count=ndimage.label(white)
    if not count:return False
    counts=np.bincount(labels.ravel())
    objects=ndimage.find_objects(labels)
    minimum=max(90,rgba.shape[0]*rgba.shape[1]*.0018)
    changed=False
    for label in np.flatnonzero(counts[1:]>=minimum)+1:
        rows,cols=objects[label-1]
        area=counts[label]
        if min(rows.stop-rows.start,cols.stop-cols.start)<8:continue
        roi=(slice(max(0,rows.start-8),min(rgba.shape[0],rows.stop+8)),slice(max(0,cols.start-8),min(rgba.shape[1],cols.stop+8)))
        mask=labels[roi]==label
        rgb=pixels[roi]
        if np.mean(rgb[mask].min(axis=1)>=253)<.93:continue
        # Reject printed faces: dark islands inside the putative opening.
        filled=ndimage.binary_fill_holes(mask)
        if np.count_nonzero(filled & ~mask)>area*.012:continue
        ring=ndimage.binary_dilation(mask,iterations=6)&~mask
        ink=rgb[ring & (rgba[roi][:,:,3]>180)]
        if not len(ink) or np.mean(ink.min(axis=1)<182)<.52:continue
        # Only soften the antialiased rim immediately adjoining the opening.
        rim=ndimage.binary_dilation(mask)&~mask
        alpha=rgba[roi][:,:,3]
        alpha[mask]=0
        pale=rim & (rgb.min(axis=2)>210)
        alpha[pale]=np.minimum(alpha[pale],((255-rgb.min(axis=2)[pale]).astype(float)*5).clip(0,255).astype(np.uint8))
        changed=True
    return changed

def encode(rgba):
    buffer=io.BytesIO()
    Image.fromarray(rgba).save(buffer,'WEBP',quality=93,method=3)
    return buffer.getvalue()

# Pontos de fundo conferidos nas fotos originais; a identidade protege futuras trocas de foto.
OPENINGS={
    '90420e716de8c510':[(.49,.72),(.5083,.4521),(.4719,.45)],
    'b6a9d0248e714de3':[(.36,.23),(.67,.36),(.73,.54),(.81,.63),(.63,.70),(.71,.22),(.71,.80),(.8028,.3146),(.6306,.8188),(.7347,.2198)]
}
def checked_openings(rgba,identity):
    if identity not in OPENINGS:return
    rgb=rgba[:,:,:3]
    bright=(rgb.min(axis=2)>205)&(rgb.max(axis=2).astype(int)-rgb.min(axis=2)<34)&(rgba[:,:,3]>0)
    seeds=np.zeros_like(bright)
    h,w=bright.shape
    for x,y in OPENINGS[identity]:
        row,col=int(h*y),int(w*x)
        if bright[row,col]:seeds[row,col]=True
    rgba[ndimage.binary_propagation(seeds,mask=bright),3]=0

def soften_edges(rgba):
    # Limit white-matte removal to two pixels touching the existing cut.
    # A white surface with no darker adjacent material keeps its opacity.
    alpha=rgba[:,:,3]
    solid=alpha>8
    row,col=np.nonzero(solid & ~ndimage.binary_erosion(solid,structure=np.ones((5,5),bool),border_value=1))
    rgb=rgba[:,:,:3]
    if not len(row):return
    light=rgb[row,col].min(axis=1)
    take=light>145
    row,col,light=row[take],col[take],light[take].astype(float)
    if not len(row):return
    dark=255-light
    nearby=dark.copy()
    for dy,dx in [(-2,0),(2,0),(0,-2),(0,2),(-1,-1),(-1,1),(1,-1),(1,1)]:
        y=(row+dy).clip(0,alpha.shape[0]-1);x=(col+dx).clip(0,alpha.shape[1]-1)
        nearby=np.maximum(nearby,np.where(alpha[y,x]>200,255-rgb[y,x].min(axis=1),0))
    eligible=(nearby>=76)&(nearby>dark+24)
    if not eligible.any():return
    row,col=row[eligible],col[eligible]
    coverage=(dark[eligible]/nearby[eligible]).clip(.06,1)
    rgb[row,col]=(255-(255-rgb[row,col].astype(float))/coverage[:,None]).clip(0,255).round().astype(np.uint8)
    alpha[row,col]=(alpha[row,col]*coverage).round().astype(np.uint8)

def crop(source_file,identity=None):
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
    clear_white_openings(rgba)
    checked_openings(rgba,identity)
    if np.min(background)>=245:
        clear_studio_shadow(rgba)
        soften_edges(rgba)
    return 'recortada',encode(rgba)
def process(pair):
    code,identity=pair;dest=out/code[-2:]/(code+'.webp');entry=cache.get(code)
    if entry and entry[0]==identity and (entry[1]=='transparente' or (entry[1]!='revisar' and dest.is_file())):
        if len(entry)>2 and entry[2]==(6 if identity in OPENINGS else 5):return code,entry
        if entry[1]=='transparente':return code,[*entry[:2],5]
    status,blob=crop(base/code[-2:]/(code+'.webp'),identity)
    if blob is not None:
        dest.parent.mkdir(exist_ok=True)
        tmp=dest.with_suffix('.partial');tmp.write_bytes(blob);tmp.replace(dest)
        status=hashlib.sha256(blob).hexdigest()[:16]
    return code,[identity,status,6 if identity in OPENINGS else 5]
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
    save(base/'banco.json',{k:v[:2] for k,v in updated.items()})
totals={k:sum(v[1]==k for v in updated.values()) for k in ['transparente','revisar']}
print(len(updated),'produtos;',len(updated)-sum(totals.values()),'recortes;',totals,flush=True)

