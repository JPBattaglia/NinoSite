# Builds artwork-only Pinterest pins: assets/pins/<slug>.jpg (1000x1500) + index.json + backgrounds.tsv.
#
# Art: the design's clean, transparent Printful artwork preview (files.cdn.printful.com/.../<art>_preview.png),
#      so pins show the art itself, without the sticker's white die-cut border. Falls back to the sticker
#      picture (assets/stickers/preview/<design id>.webp) only if Printful's file can't be downloaded.
# Background (owner, Dec 11, 2026: "each image has the optimal contrast background every time"): every candidate
#      from black to white in the art's own hue, its complement and neutral gray is scored on how well the art's
#      outline and body stand out (WCAG contrast); the highest-contrast one wins. The footer text is black or white,
#      whichever contrasts more. The chosen hue family and hex go in backgrounds.tsv.
# Existing pins are kept; only designs without a pin are drawn. Add --rebuild to redraw every pin.
#
# Usage: curl -s https://nino-printful-commerce-api.ijpbattaglia.workers.dev/api/products > /tmp/products.json
#        python3 commerce-api/scripts/make_pins.py . /tmp/products.json [--rebuild]      (needs Pillow and numpy)
import sys, os, io, json, colorsys, urllib.request
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

# Candidate backgrounds: the art's own main hue (soft and richer), its complement, and neutral grays, each at
# lightness 3%..97%. The winner is decided by contrast alone (see pick); hue only breaks near-ties.
LIGHTS = np.round(np.arange(0.03, 0.971, 0.02), 3)
SATS = (0.12, 0.3)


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


def lab(rgb):
    """sRGB 0..255 (..., 3) -> CIELAB (..., 3)."""
    c = np.asarray(rgb, float) / 255; c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    xyz = c @ np.array([[0.4124, 0.2126, 0.0193], [0.3576, 0.7152, 0.1192], [0.1805, 0.0722, 0.9505]])
    xyz = xyz / np.array([0.9505, 1.0, 1.089])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def candidates(hue):
    out = []
    hues = [('neutral', 0.0, (0.0,))]
    if hue is not None:
        hues += [('own', hue, SATS), ('complement', (hue + 0.5) % 1, SATS)]
    for name, h, sats in hues:
        for s in sats:
            for l in LIGHTS:
                out.append((name, tuple(round(v * 255) for v in colorsys.hls_to_rgb(h, l, s))))
    return out


def pick(art):
    """The background that gives the art the most contrast (Dec 11, 2026: optimal contrast for every pin).
    Score = how visible the art is against the background: each pixel's WCAG contrast ratio, on a log scale
    capped at 7:1, averaged over the outline (60%) and the whole art (40%), with a heavy penalty for any part that
    nearly disappears (under 1.5:1) or only weakly stands out (under 3:1). Color difference (CIELAB) only breaks ties."""
    a = np.asarray(art); A = a[..., 3] > 128
    er = np.asarray(art.getchannel('A').filter(ImageFilter.MinFilter(9))) > 128
    edge = A & ~er
    rng = np.random.default_rng(0)
    def sample(mask, n=40000):
        px = a[..., :3][mask]
        return px[rng.choice(len(px), n, replace=False)] if len(px) > n else px
    P_all = sample(A); P_edge = sample(edge) if edge.sum() > 50 else P_all
    L_all, L_edge = lin(P_all), lin(P_edge)
    lab_all, lab_edge = lab(P_all), lab(P_edge)
    hue = main_hue(P_all)
    best = None
    for k, bg in candidates(hue):
        lb = lin(np.array(bg)); bl = lab(np.array(bg))
        def vis(L):
            cr = (np.maximum(L, lb) + 0.05) / (np.minimum(L, lb) + 0.05)
            return np.minimum(np.log(cr) / np.log(7), 1).mean(), (cr < 1.5).mean(), (cr < 3).mean()
        ve, fe1, fe3 = vis(L_edge); va, fa1, fa3 = vis(L_all)
        de = 0.6 * np.minimum(np.linalg.norm(lab_edge - bl, axis=1), 60).mean() + 0.4 * np.minimum(np.linalg.norm(lab_all - bl, axis=1), 60).mean()
        score = (0.6 * ve + 0.4 * va) - 3 * (0.6 * fe1 + 0.4 * fa1) - 0.6 * (0.6 * fe3 + 0.4 * fa3) + 0.0015 * de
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
    d = ImageDraw.Draw(c); lb = lin(np.array(bg)); fg = max(((245, 242, 236), (24, 22, 20)), key=lambda t: (max(lin(np.array(t)), lb) + 0.05) / (min(lin(np.array(t)), lb) + 0.05))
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
    json.dump({'note': 'Artwork-only Pinterest pin images (1000x1500), one per design: the clean artwork on the background that gives it the most contrast. Used by the daily Nino Pinterest task.',
               'pins': idx}, open(f'{d}/index.json', 'w'), indent=1)
    print(len(idx), 'pins,', new, 'drawn')
