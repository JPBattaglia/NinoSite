import sys, numpy as np
from PIL import Image, ImageDraw, ImageFont
BGS = {'charcoal':(30,30,32),'slate':(56,58,64),'gray':(104,106,112),'light':(196,196,200),'cream':(244,239,230)}
BONUS = {'charcoal':1.3,'slate':1.1,'gray':0.9,'light':0.3,'cream':0.0}
def lin(c):
    c=np.asarray(c,float)/255; c=np.where(c<=0.03928,c/12.92,((c+0.055)/1.055)**2.4)
    return 0.2126*c[...,0]+0.7152*c[...,1]+0.0722*c[...,2]
def pick(art):
    a=np.asarray(art)
    A=a[...,3]>128
    # weight the silhouette edge: pixels within the outer 6% of each blob
    from PIL import ImageFilter
    er=np.asarray(art.getchannel('A').filter(ImageFilter.MinFilter(9)))>128
    edge=A & ~er
    L_all=lin(a[...,:3][A]); L_edge=lin(a[...,:3][edge]) if edge.sum()>50 else L_all
    best=None
    for k,bg in BGS.items():
        lb=lin(np.array(bg))
        cr=lambda L:(np.maximum(L,lb)+0.05)/(np.minimum(L,lb)+0.05)
        score=0.6*np.median(cr(L_edge))+0.4*np.median(cr(L_all))
        score=min(score,5)+BONUS[k]
        if best is None or score>best[0]: best=(score,k)
    return best[1]
F1=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',34)
F2=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',26)
def render(src,out,force=None):
    art=Image.open(src).convert('RGBA'); art=art.crop(art.getchannel('A').point(lambda v:255 if v>10 else 0).getbbox())
    k=force or pick(art); bg=BGS[k]
    W,H=1000,1500; c=Image.new('RGB',(W,H),bg)
    s=min(820/art.width,1080/art.height); a2=art.resize((round(art.width*s),round(art.height*s)),Image.LANCZOS)
    c.paste(a2,((W-a2.width)//2,130+(1080-a2.height)//2),a2)
    d=ImageDraw.Draw(c); fg=(236,232,224) if lin(np.array(bg))<0.25 else (40,36,32)
    for t,f,y in (('NINO BATTAGLIA',F1,1325),('ninobattaglia.com',F2,1378)): d.text(((W-d.textlength(t,font=f))/2,y),t,font=f,fill=fg)
    c.save(out,quality=88,optimize=True,progressive=True); return k

# Builds artwork-only Pinterest pins: assets/pins/<slug>.jpg + index.json + backgrounds.tsv.
# Each design sits on the background that suits it best (charcoal, light gray or cream).
# Existing pins are kept; only designs without a pin are drawn (from assets/stickers/preview/<design id>.webp).
# Usage: curl -s https://nino-printful-commerce-api.ijpbattaglia.workers.dev/api/products > /tmp/products.json
#        python3 commerce-api/scripts/make_pins.py . /tmp/products.json      (needs Pillow and numpy)
if __name__=='__main__':
    import os, json
    root,prod=sys.argv[1],sys.argv[2]
    c=json.load(open(f'{root}/catalog.json'))['products']
    p=json.load(open(prod))['products']
    m={x['external_id']:x['id'] for x in p if not x['external_id'].startswith('nx-')}
    d=f'{root}/assets/pins'; os.makedirs(d,exist_ok=True)
    tsv=f'{d}/backgrounds.tsv'
    bgs={l.split('\t')[0]:l.rstrip('\n').split('\t')[2] for l in open(tsv)} if os.path.exists(tsv) else {}
    idx=[]; new=0
    for x in c:
        did=m.get(x['id']); art=f"{root}/assets/stickers/preview/{did}.webp"
        if not did or not os.path.exists(art) or not os.path.exists(f"{root}/shirts/{x['slug']}.html"): continue
        out=f"{d}/{x['slug']}.jpg"
        if not os.path.exists(out): bgs[x['slug']]=render(art,out); new+=1
        idx.append({'slug':x['slug'],'title':x['title'],'product_id':x['id'],'design_id':did,'image':f"https://ninobattaglia.com/assets/pins/{x['slug']}.jpg",'page':f"https://ninobattaglia.com/shirts/{x['slug']}.html"})
    with open(tsv,'w') as f:
        for e in idx: f.write(f"{e['slug']}\t{e['design_id']}\t{bgs.get(e['slug'],'')}\n")
    json.dump({'note':'Artwork-only Pinterest pin images (1000x1500), one per design, each on the background that suits it best. Used by the daily Nino Pinterest task.','pins':idx},open(f'{d}/index.json','w'),indent=1)
    print(len(idx),'pins,',new,'new')
