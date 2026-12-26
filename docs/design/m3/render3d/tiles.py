# Joins the 288 real tile frames (72 atile + 216 btile), denoised and lightly sharpened, into tiles.json.
import cv2,base64,json,numpy as np,time
from concurrent.futures import ThreadPoolExecutor as T
cv2.setNumThreads(1); t0=time.time()
def one(i):
    im=cv2.imread(f'out/btile_{i:03d}.png' if i%4 else f'out/atile_{i//4:02d}.png',cv2.IMREAD_UNCHANGED); c=cv2.fastNlMeansDenoisingColored(im[...,:3].copy(),None,2,3,5,11)
    c=cv2.addWeighted(c,1.25,cv2.GaussianBlur(c,(0,0),1.1),-.25,0); ok,b=cv2.imencode('.webp',np.dstack([c,im[...,3:]]),[cv2.IMWRITE_WEBP_QUALITY,84]); return 'data:image/webp;base64,'+base64.b64encode(b).decode()
with T(3) as p: R=list(p.map(one,range(288)))
json.dump(R,open('tiles.json','w')); print(len(R),'frames',sum(map(len,R))*3//4//1024,'KB',round(time.time()-t0),'s')
