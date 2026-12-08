from PIL import Image

SRC = "/Users/hryshutsinamail.ru/.hermes/cache/documents/native-inputs/b3b57c0b6d132468cdffb0f8dcf4c08b6cfd7c9f216af1213632fa30169b7dd3/dashboard_20261208_170121_0b1db1c9_3a0631.png"
DST = "/Users/hryshutsinamail.ru/Documents/kiber-hih-day1/web/logo.png"

image = Image.open(SRC).convert("RGBA")
pixels = list(image.getdata())
result = []
for r, g, b, _a in pixels:
    alpha = 255 - min(r, g, b)
    if alpha <= 6:
        result.append((r, g, b, 0))
    else:
        result.append((r, g, b, min(255, int(alpha * 1.15))))
image.putdata(result)

bbox = image.getbbox()
image = image.crop(bbox)
width, height = image.size
target_h = 128
target_w = round(width * target_h / height)
image = image.resize((target_w, target_h), Image.LANCZOS)
image.save(DST)
print("cropped:", (width, height), "->", image.size)
