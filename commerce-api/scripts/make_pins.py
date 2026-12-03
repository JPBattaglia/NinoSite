# Builds artwork-only Pinterest pin images: assets/pins/<slug>.jpg + assets/pins/index.json.
# Usage: curl -s https://nino-printful-commerce-api.ijpbattaglia.workers.dev/api/products > /tmp/products.json
#        python3 commerce-api/scripts/make_pins.py . /tmp/products.json
import json,os,sys
from PIL import Image,ImageDraw,ImageFont
root=sys.argv[1]; prod=sys.argv[2]
c=json.load(open(f'{root}/catalog.json'))['products']
p=json.load(open(prod))['products']
m={x['external_id']:x['id'] for x in p if not x['external_id'].startswith('nx-')}
os.makedirs(f'{root}/assets/pins',exist_ok=True)
B=ImageFont.truetype('/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',34)
R=ImageFont.truetype('/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',26)
idx=[]
for x in c:
    d=m.get(x['id']); src=f'{root}/assets/stickers/preview/{d}.webp'
    if not d or not os.path.exists(src) or not os.path.exists(f"{root}/shirts/{x['slug']}.html"): continue
    W,H=1000,1500; can=Image.new('RGB',(W,H),'#f4efe6')
    a=Image.open(src).convert('RGBA'); s=min(820/a.width,1080/a.height)
    a=a.resize((round(a.width*s),round(a.height*s)),Image.LANCZOS)
    can.paste(a,((W-a.width)//2,130+(1080-a.height)//2),a)
    g=ImageDraw.Draw(can)
    g.text((W/2,1360),'NINO BATTAGLIA',font=B,fill='#282420',anchor='ms')
    g.text((W/2,1405),'ninobattaglia.com',font=R,fill='#282420',anchor='ms')
    can.save(f"{root}/assets/pins/{x['slug']}.jpg",'JPEG',quality=88,optimize=True,progressive=True)
    idx.append({'slug':x['slug'],'title':x['title'],'product_id':x['id'],'design_id':d,'image':f"https://ninobattaglia.com/assets/pins/{x['slug']}.jpg",'page':f"https://ninobattaglia.com/shirts/{x['slug']}.html"})
json.dump({'note':'Artwork-only Pinterest pin images (1000x1500), built by the daily Nino Pinterest task. One per design.','pins':idx},open(f'{root}/assets/pins/index.json','w'),indent=1)
print(len(idx))
