# Builds the self-contained sample page from the bowl video, tile frames and photos.
import cv2, base64, glob, json, os
import pathlib
A=str(pathlib.Path(__file__).resolve().parents[4])+'/'; D='../dl/'; O='../out/src/'
def uri(b,m): return f"data:{m};base64,"+base64.b64encode(b).decode()
def webp(im,q=88): return uri(cv2.imencode('.webp',im,[cv2.IMWRITE_WEBP_QUALITY,q])[1].tobytes(),'image/webp')
tile=json.load(open('tiles.json')) # made by tweens.py
def photo(p,x,y,w,h,W=420):
    im=cv2.imread(p); H,V=im.shape[:2]; c=im[int(y*H):int((y+h)*H),int(x*V):int((x+w)*V)]; return webp(cv2.resize(c,(W,int(W*c.shape[0]/c.shape[1])),interpolation=cv2.INTER_AREA if c.shape[1]>W else cv2.INTER_CUBIC),86)
P={'biryani':photo(D+'biryani/1705174299330-939dd03cc864.jpg',.20,.27,.80,.52),'paneer':photo(O+'paneer_curry.jpg',0,.30,1,.70),'coffee':photo(O+'coffee_cold.jpg',.05,.03,.9,.80),'samosa':photo(O+'samosa.jpg',.22,.05,.6,1),'naan':photo(O+'naan.jpg',.2,.02,.62,.98)}
font=lambda w: uri(open(A+f'app/assets/fonts/Geist-{w}.ttf','rb').read(),'font/ttf')
h=open('sample2.src.html',encoding='utf8').read()
for k,v in {'__VIDEO__':uri(open('bowl.mp4','rb').read(),'video/mp4'),'__TILE__':json.dumps(tile),'__P__':json.dumps(P),'__F5__':font('Medium'),'__F7__':font('Bold')}.items(): h=h.replace(k,v)
open(A+'docs/design/m3/realistic-3d-sample.html','w',encoding='utf8').write(h); open('sample.html','w',encoding='utf8').write(h)
print('page KB',len(h)//1024,'video KB',os.path.getsize('bowl.mp4')//1024,'tiles',len(tile),sum(map(len,tile))*3//4//1024)
