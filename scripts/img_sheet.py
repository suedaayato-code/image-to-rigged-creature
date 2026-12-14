"""Put candidate pictures side by side with big numbers, so the user can pick one.
usage: python img_sheet.py <out.png> <img1> <img2> ... [--cols N]
The sheet goes into the project (Saved/DinoPreview/<Name>/) so it opens in the app's file pane.
Number k on the sheet is the k-th image given (README, "Pick, then redraw")."""
import sys
from PIL import Image, ImageDraw, ImageFont

args = sys.argv[1:]
cols = 4
if "--cols" in args:
    i = args.index("--cols"); cols = int(args[i + 1]); del args[i:i + 2]
out, files = args[0], args[1:]
cell = 512
rows = (len(files) + cols - 1) // cols
sheet = Image.new("RGB", (cols * cell, rows * cell), (40, 40, 40))
try:
    font = ImageFont.truetype("arialbd.ttf", 72)
except OSError:
    font = ImageFont.load_default()
d = ImageDraw.Draw(sheet)
for k, f in enumerate(files):
    im = Image.open(f).convert("RGB"); im.thumbnail((cell, cell))
    x, y = (k % cols) * cell, (k // cols) * cell
    sheet.paste(im, (x + (cell - im.width) // 2, y + (cell - im.height) // 2))
    d.rectangle([x + 8, y + 8, x + 100, y + 96], fill=(0, 0, 0))
    d.text((x + 22, y + 12), str(k + 1), fill=(255, 220, 80), font=font)
    print("%d = %s" % (k + 1, f))
sheet.save(out)
print("sheet", out)
