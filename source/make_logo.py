"""Draw the Shoreline logo: grass, a sandy beach, the sea, and a soft line of white surf along the
waterline. Writes logo.svg and logo.ico (build.py puts them in the page and the .exe).

    python make_logo.py
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
GRASS, TUFT, SAND, FOAM = "#3fab41", "#2e8a31", "#f2d856", "#ffffff"
SHALLOW, SEA = "#3fb2d1", "#2f7fa3"  # turquoise near the beach, deeper blue further out


def bezier(p0, p1, p2, p3, t):
    u = 1 - t
    return tuple(u ** 3 * a + 3 * u * u * t * b + 3 * u * t * t * c + t ** 3 * d
                 for a, b, c, d in zip(p0, p1, p2, p3, strict=True))


def curve(y0, y1, y2, y3):
    return (0, y0), (85, y1), (170, y2), (256, y3)


def edge(c):
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = c
    return f"M{x0} {y0} C{x1} {y1} {x2} {y2} {x3} {y3}"


def svg():
    sand = curve(100, 76, 138, 94)     # where the grass meets the beach
    water = curve(152, 128, 190, 146)  # where the beach meets the sea
    deep = curve(190, 172, 214, 184)   # where the shallows turn into deeper water
    # little wave squiggles out at sea (the classic cartoon way to say "water")
    waves = "".join(f'<path d="M{x} {y} q8 -10 16 0 t16 0 t16 0"/>' for x, y in ((38, 222), (136, 236), (178, 206)))
    # foam: a soft white band along the waterline whose lower edge rolls gently, like surf
    import math
    pts = [bezier(*water, i / 60) for i in range(61)]
    top = [(x, y - 4) for x, y in pts]
    bottom = [(x, y + 8 + 4 * math.sin(i / 60 * math.tau * 3.5)) for i, (x, y) in enumerate(pts)]
    foam = "M" + " L".join(f"{x:.1f} {y:.1f}" for x, y in top + bottom[::-1]) + "Z"
    # grass tufts, like the little ones in the page's background: three blades each
    tufts = "".join(
        f'<ellipse cx="{x + dx}" cy="{y - h}" rx="3.2" ry="{h}" transform="rotate({r} {x + dx} {y})"/>'
        for x, y in ((52, 52), (150, 34), (204, 70), (100, 80))
        for dx, h, r in ((-6, 9, -18), (0, 12, 0), (6, 9, 18)))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
<clipPath id="r"><rect width="256" height="256" rx="56"/></clipPath>
<g clip-path="url(#r)">
<rect width="256" height="256" fill="{GRASS}"/>
<g fill="{TUFT}">{tufts}</g>
<path d="{edge(sand)} L256 256 L0 256Z" fill="{SAND}"/>
<path d="{edge(water)} L256 256 L0 256Z" fill="{SHALLOW}"/>
<path d="{edge(deep)} L256 256 L0 256Z" fill="{SEA}"/>
<path d="{foam}" fill="{FOAM}"/>
<g fill="none" stroke="{FOAM}" stroke-width="6" stroke-linecap="round" stroke-linejoin="round" opacity=".85">{waves}</g>
</g>
</svg>
'''


def make_ico():
    """logo.ico for the .exe and its window, drawn from logo.svg by Edge (which comes with Windows)."""
    import subprocess
    import tempfile
    from PIL import Image
    edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    with tempfile.TemporaryDirectory() as tmp:
        page, png = os.path.join(tmp, "logo.html"), os.path.join(tmp, "logo.png")
        with open(page, "w", encoding="utf-8") as f:
            f.write(f'<html><body style="margin:0">{svg().replace("<svg ", "<svg width=256 height=256 ", 1)}</body></html>')
        # its own throwaway profile, so it never attaches to an Edge window you have open
        subprocess.run([edge, "--headless", "--disable-gpu", "--hide-scrollbars", "--default-background-color=00000000",
                        f"--user-data-dir={os.path.join(tmp, 'profile')}", f"--screenshot={png}",
                        "--window-size=256,256", "file:///" + page.replace("\\", "/")],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        Image.open(png).convert("RGBA").save(os.path.join(HERE, "logo.ico"),
                                             sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


if __name__ == "__main__":
    with open(os.path.join(HERE, "logo.svg"), "w", encoding="utf-8") as f:
        f.write(svg())
    make_ico()
    print("wrote logo.svg and logo.ico")
