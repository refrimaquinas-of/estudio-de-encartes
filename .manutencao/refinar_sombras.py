"""Remove sombras neutras contínuas com o fundo branco de estúdio."""
import numpy as np
from numba import njit

@njit(cache=True,nogil=True)
def clear_studio_shadow(rgba):
    h,w=rgba.shape[:2]
    mask=np.zeros((h,w),np.uint8)
    q=np.empty(h*w,np.int32)
    start=end=0
    for y in range(h):
        for x in range(w):
            if rgba[y,x,3]==0:
                mask[y,x]=1
                # Start only along the existing contour, including confirmed openings.
                if ((y>0 and rgba[y-1,x,3]) or (y<h-1 and rgba[y+1,x,3]) or
                    (x>0 and rgba[y,x-1,3]) or (x<w-1 and rgba[y,x+1,3])):
                    q[end]=y*w+x;end+=1
    while start<end:
        i=q[start];start+=1
        y,x=divmod(i,w)
        for dy,dx in ((-1,0),(1,0),(0,-1),(0,1)):
            a,b=y+dy,x+dx
            if a<0 or a>=h or b<0 or b>=w or mask[a,b]:continue
            red,green,blue=int(rgba[a,b,0]),int(rgba[a,b,1]),int(rgba[a,b,2])
            if min(red,green,blue)<143 or max(red,green,blue)-min(red,green,blue)>16:continue
            if rgba[y,x,3]==0:
                # Hidden source RGB varies in existing transparent files.
                delta=255-min(red,green,blue)
                limit=14
            else:
                delta=max(abs(red-np.int32(rgba[y,x,0])),abs(green-np.int32(rgba[y,x,1])),abs(blue-np.int32(rgba[y,x,2])))
                limit=6
            if delta>limit:continue
            q[end]=a*w+b;end+=1;mask[a,b]=1
    removed=0;foreground=0
    for y in range(h):
        for x in range(w):
            if rgba[y,x,3]>0:
                foreground+=1
                if mask[y,x]:removed+=1
    if removed<=foreground*.23:
        for y in range(h):
            for x in range(w):
                if mask[y,x]:rgba[y,x,3]=0
