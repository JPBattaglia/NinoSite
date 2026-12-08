# Builds artwork-only Pinterest pins: assets/pins/<slug>.jpg (1000x1500) + index.json + backgrounds.tsv.
#
# Art: the design's clean, transparent Printful artwork preview (files.cdn.printful.com/.../<art>_preview.png),
#      so pins show the art itself, without the sticker's white die-cut border. Falls back to the sticker
#      picture (assets/stickers/preview/<design id>.webp) only if Printful's file can't be downloaded.
# Background (Dec 7, 2026): a shade of the design's own main color, deep/dark or pale/light, whichever makes
#      the art stand out most (contrast with the art's outline and body). Art with little color gets a warm neutral.
#      The chosen tone and hex go in backgrounds.tsv.
# Existing pins are kept; only designs without a pin are drawn. Add --rebuild to redraw every pin.
#
# Usage: curl -s https://nino-printful-commerce-api.ijpbattaglia.workers.dev/api/products > /tmp/products.json
#        python3 commerce-api/scripts/make_pins.py . /tmp/products.json [--rebuild]      (needs Pillow and numpy)
import sys, os, io, json, colorsys, urllib.request
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

# (name, HSL lightness, HSL saturation, preference bonus)
TONES = [('deep', 0.11, 0.18, 0.3), ('dark', 0.21, 0.16, 0.25), ('mid', 0.40, 0.26, 0.0),
         ('light', 0.83, 0.22, 0.2), ('pale', 0.93, 0.34, 0.2)]


def lin(c):
    c = np.asarray(c, float) / 255; c = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * c[..., 0] + 0.7152 * c[..., 1] + 0.0722 * c[..., 2]


def main_hue(rgb):
    """Most common hue among the art's colored pixels (weighted by chroma); None if the art is mostly gray."""
    rgb = rgb.astype(float) / 255
    mx, mn = rgb.max(1), rgb.min(1); ch = mx - mn
    keep = ch > 0.15
    if keep.sum() < 0.05 * len(rgb):
        return None
    r, g, b = rgb[keep].T; c = ch[keep]; m = mx[keep]
    h = np.where(m == r, ((g - b) / c) % 6, np.where(m == g, (b - r) / c + 2, (r - g) / c + 4)) / 6
    hist, _ = np.histogram(h, bins=36, range=(0, 1), weights=c)
    hist = hist + np.roll(hist, 1) + np.roll(hist, -1)
    return (np.argmax(hist) + 0.5) / 36


def tone_rgb(hue, l, s):
    if hue is None:
        hue, s = 0.09, 0.06          # warm neutral for black/white/gray art
    return tuple(round(v * 255) for v in colorsys.hls_to_rgb(hue, l, s))


def pick(art):
    a = np.asarray(art); A = a[..., 3] > 128
    er = np.asarray(art.getchannel('A').filter(ImageFilter.MinFilter(9))) > 128
    edge = A & ~er
    L_all = lin(a[..., :3][A]); L_edge = lin(a[..., :3][edge]) if edge.sum() > 50 else L_all
    hue = main_hue(a[..., :3][A])
    best = None
    for k, l, s, bonus in TONES:
        bg = tone_rgb(hue, l, s); lb = lin(np.array(bg))
        cr = lambda L: (np.maximum(L, lb) + 0.05) / (np.minimum(L, lb) + 0.05)
        # Mainly: how little of the art blends into the background (contrast under 1.5:1, outline weighted),
        # then how much only weakly stands out (under 3:1), then overall contrast (capped).
        frac = lambda t: 0.6 * (cr(L_edge) < t).mean() + 0.4 * (cr(L_all) < t).mean()
        score = 0.35 * min(0.6 * np.median(cr(L_edge)) + 0.4 * np.median(cr(L_all)), 7) - 12 * frac(1.5) - 2.5 * frac(3) + bonus
        if best is None or score > best[0]:
            best = (score, k, bg)
    return best[1], best[2]


F1 = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 34)
F2 = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 26)


def render(art, out):
    art = art.convert('RGBA'); art = art.crop(art.getchannel('A').point(lambda v: 255 if v > 10 else 0).getbbox())
    k, bg = pick(art)
    W, H = 1000, 1500; c = Image.new('RGB', (W, H), bg)
    s = min(820 / art.width, 1080 / art.height); a2 = art.resize((round(art.width * s), round(art.height * s)), Image.LANCZOS)
    c.paste(a2, ((W - a2.width) // 2, 130 + (1080 - a2.height) // 2), a2)
    d = ImageDraw.Draw(c); fg = (236, 232, 224) if lin(np.array(bg)) < 0.25 else (40, 36, 32)
    for t, f, y in (('NINO BATTAGLIA', F1, 1325), ('ninobattaglia.com', F2, 1378)):
        d.text(((W - d.textlength(t, font=f)) / 2, y), t, font=f, fill=fg)
    c.save(out, quality=88, optimize=True, progressive=True)
    return '%s #%02x%02x%02x' % (k, *bg)


def load_art(art_hash, sticker):
    if art_hash:
        try:
            url = f'https://files.cdn.printful.com/files/{art_hash[:3]}/{art_hash}_preview.png'
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'nino-pins'}), timeout=60) as r:
                return Image.open(io.BytesIO(r.read())).convert('RGBA'), 'printful'
        except Exception as e:
            print(f'printful art unavailable ({e}); using sticker picture')
    if os.path.exists(sticker):
        return Image.open(sticker).convert('RGBA'), 'sticker'
    return None, None


if __name__ == '__main__':
    root, prod = sys.argv[1], sys.argv[2]; rebuild = '--rebuild' in sys.argv
    c = json.load(open(f'{root}/catalog.json'))['products']
    p = [x for x in json.load(open(prod))['products'] if not x['external_id'].startswith('nx-')]
    # Catalog ids are usually the Printful external_id, but products made in the Printful dashboard get a hash
    # external_id and the catalog uses their Printful product id instead, so match on either.
    m = {x['external_id']: x['id'] for x in p}; arts = {x['external_id']: x.get('art') for x in p}
    for x in p:
        m.setdefault(str(x['id']), x['id']); arts.setdefault(str(x['id']), x.get('art'))
    d = f'{root}/assets/pins'; os.makedirs(d, exist_ok=True)
    tsv = f'{d}/backgrounds.tsv'
    bgs = {l.split('\t')[0]: l.rstrip('\n').split('\t')[2] for l in open(tsv)} if os.path.exists(tsv) else {}
    idx = []; new = 0
    for x in c:
        did = m.get(x['id'])
        if not did or not os.path.exists(f"{root}/shirts/{x['slug']}.html"):
            continue
        out = f"{d}/{x['slug']}.jpg"
        if rebuild or not os.path.exists(out):
            art, src = load_art(arts.get(x['id']), f"{root}/assets/stickers/preview/{did}.webp")
            if art is None:
                continue
            bgs[x['slug']] = render(art, out) + ' ' + src; new += 1
        idx.append({'slug': x['slug'], 'title': x['title'], 'product_id': x['id'], 'design_id': did,
                    'image': f"https://ninobattaglia.com/assets/pins/{x['slug']}.jpg", 'page': f"https://ninobattaglia.com/shirts/{x['slug']}.html"})
    with open(tsv, 'w') as f:
        for e in idx:
            f.write(f"{e['slug']}\t{e['design_id']}\t{bgs.get(e['slug'], '')}\n")
    json.dump({'note': 'Artwork-only Pinterest pin images (1000x1500), one per design: the clean artwork on a shade of its own main color. Used by the daily Nino Pinterest task.',
               'pins': idx}, open(f'{d}/index.json', 'w'), indent=1)
    print(len(idx), 'pins,', new, 'drawn')
