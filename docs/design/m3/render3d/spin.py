# Averages each frame with its motion-aligned neighbours, adds in-between frames, encodes a seamless loop.
# Frames are read as needed, so memory stays small.
import cv2, glob, numpy as np, subprocess, imageio_ffmpeg, time
from functools import lru_cache
fs=sorted(glob.glob('out/bowl_*.png')); N=len(fs); K=4; T0=time.time()
raw=lru_cache(12)(lambda i: cv2.imread(fs[i%N]))
soft=lru_cache(12)(lambda i: cv2.bilateralFilter(cv2.GaussianBlur(raw(i%N),(5,5),0),7,30,5))
gray=lru_cache(12)(lambda i: cv2.cvtColor(soft(i%N),cv2.COLOR_BGR2GRAY))
H,W=raw(0).shape[:2]; gy,gx=np.mgrid[0:H,0:W].astype(np.float32)
dis=cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
flow=lru_cache(12)(lambda a,b: dis.calc(gray(a%N),gray(b%N),None))
def warp(im,f,k=1.): return cv2.remap(im,gx+f[...,0]*k,gy+f[...,1]*k,cv2.INTER_CUBIC,borderMode=cv2.BORDER_REPLICATE)
@lru_cache(4)
def clean(i):
    i%=N; acc=raw(i).astype(np.float32); w=np.ones((H,W,1),np.float32); base=soft(i).astype(np.float32)
    for d in(-2,-1,1,2):
        f=flow(i,(i+d)%N); s=warp(soft((i+d)%N),f).astype(np.float32); k=np.exp(-(np.abs(s-base).max(2,keepdims=True)/18)**2)
        acc+=warp(raw((i+d)%N),f)*k; w+=k
    a=cv2.fastNlMeansDenoisingColored((acc/w).clip(0,255).astype(np.uint8),None,3,3,3,9)
    return cv2.addWeighted(a,1.35,cv2.GaussianBlur(a,(0,0),1.3),-.35,0)      # crisp edges
e=subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(),'-y','-loglevel','error','-f','rawvideo','-pix_fmt','bgr24','-s',f'{W}x{H}','-r','30','-i','-','-c:v','libx264','-preset','medium','-crf','23','-g','10','-pix_fmt','yuv420p','-movflags','+faststart','bowl.mp4'],stdin=subprocess.PIPE)
for i in range(N):
    a,b=clean(i),clean((i+1)%N); f,g=flow(i,(i+1)%N),flow((i+1)%N,i); e.stdin.write(a.tobytes())
    if i==5: cv2.imwrite('out/clean.png',a)
    for j in range(1,K):
        t=j/K; m=cv2.addWeighted(warp(a,g,t),1-t,warp(b,f,1-t),t,0); e.stdin.write(m.tobytes())
        if i==5 and j==2: cv2.imwrite('out/mid.png',m)
e.stdin.close(); print('encode',e.wait(),N*K,'frames',round(time.time()-T0),'s')
