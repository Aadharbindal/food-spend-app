import re,runpy
import pathlib
A=str(pathlib.Path(__file__).resolve().parents[1])+'/'
s=open('sample2.src.html',encoding='utf8').read(); p=open('parts.html',encoding='utf8').read()
P=dict(zip(['CSS','A','HOME','B','SH'],re.split(r'<!--(?:CSS|A|HOME|B|SH)-->\n',p)[1:]))
m=re.search(r'(?s)<symbol[^>]*id="g-logo"[^>]*>(.*?)</symbol>',open(A+'v3-kit.js',encoding='utf8').read())
svg='<svg width="20" height="20" aria-hidden="true" viewBox="'+re.search(r'viewBox="([^"]+)"',m.group(0)).group(1)+'">'+m.group(1)+'</svg>'
P['A']=P['A'].replace('__G__',svg)
sec=re.findall(r'(?s)<section>.*?</section>',s); assert len(sec)==3
w,d,h=sec; w=w.replace('<h2>Welcome','<h2>1. Welcome'); d=d.replace('<h2>Upload done','<h2>8. Upload done')
s=s.replace(sec[0],'@@',1).replace(sec[1],'').replace(sec[2],'').replace('@@',w+P['A']+P['HOME']+d+P['B'])
s=s.replace('</style>',P['CSS']+'</style>',1).replace('</script></html>','</script>'+P['SH']+'</html>').replace('Realistic visuals sample','Every screen, new look')
def r(a,b):
    global s
    assert s.count(a)==1,(s.count(a),a); s=s.replace(a,b)
r("steam.u('t',still?3:now/1000);steam.draw();upload(now,dt);chart(now,dt);","if(near($('steam'))){steam.u('t',still?3:now/1000);steam.draw()}if(near($('ts')))upload(now,dt);if(near(ch))chart(now,dt);")
r("setAttribute" if False else "max-width:1180px","max-width:1200px")
r(".card{flex",".hidden,[hidden]{display:none!important}.card{flex")
r('const $=i=>','const near=el=>{const r=el.getBoundingClientRect();return r.bottom>-80&&r.top<innerHeight+80&&r.width>0};\nconst $=i=>')
open('sample3.src.html','w',encoding='utf8').write(s)
k=open('pack2.py',encoding='utf8').read().replace("sample2.src.html","sample3.src.html").replace('realistic-3d-sample.html','all-screens-sample.html').replace("'coffee':","'hero':photo(O+'paneer_curry.jpg',0,.12,1,.88,800),'coffee':")
exec(k)
