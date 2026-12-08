from PIL import Image

SRC = "/Users/hryshutsinamail.ru/Documents/kiber-hih-day1/web/logo.png"
OUT = "/Users/hryshutsinamail.ru/Documents/kiber-hih-day1/web/"


def square(size, name, pad_ratio):
    logo = Image.open(SRC).convert("RGBA")
    width, height = logo.size
    inner = int(size * (1 - pad_ratio * 2))
    scale = min(inner / width, inner / height)
    resized = logo.resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.paste(resized, ((size - resized.width) // 2, (size - resized.height) // 2), resized)
    canvas.save(OUT + name)
    print(name, canvas.size)


square(64, "favicon.png", 0.1)
square(180, "apple-touch-icon.png", 0.08)
