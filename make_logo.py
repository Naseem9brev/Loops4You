"""Generate the Loops4You logo as a JPEG.

The logo represents the product: guardrails for agent /loop commands. It shows
two interlocked circular arrows (a loop) inside a shield outline, with a small
"stop" notch suggesting the circuit-breaker. Pure PIL, no external assets.
"""
from PIL import Image, ImageDraw, ImageFont
import math

W, H = 512, 512
img = Image.new("RGB", (W, H), (15, 23, 42))  # deep navy background
d = ImageDraw.Draw(img)

cx, cy = W // 2, H // 2

# --- Shield outline (guardrail) ---
shield = [
    (cx, 40),
    (W - 40, 110),
    (W - 40, 300),
    (cx, H - 40),
    (40, 300),
    (40, 110),
]
d.polygon(shield, outline=(56, 189, 248), width=6)  # sky-blue shield

# --- Two interlocked loop arrows (the "loop") ---
def draw_loop_arrow(center, radius, start_deg, color, width=10):
    """Draw a circular arc with an arrowhead, representing a loop."""
    cx0, cy0 = center
    # Arc: PIL angles go 0=right, counter-clockwise positive in some versions;
    # use start/end in degrees.
    bbox = [cx0 - radius, cy0 - radius, cx0 + radius, cy0 + radius]
    d.arc(bbox, start=start_deg, end=start_deg + 300, fill=color, width=width)
    # Arrowhead at the end of the arc
    end_rad = math.radians(start_deg + 300)
    ex = cx0 + radius * math.cos(end_rad)
    ey = cy0 - radius * math.sin(end_rad)
    # tangent direction
    tx = -math.sin(end_rad)
    ty = -math.cos(end_rad)
    # arrowhead points
    ah = 22
    px = -ty
    py = tx
    p1 = (ex + ah * tx, ey + ah * ty)
    p2 = (ex + ah * px * 0.6, ey + ah * py * 0.6)
    p3 = (ex - ah * px * 0.6, ey - ah * py * 0.6)
    d.polygon([p1, p2, p3], fill=color)

# Left loop (green = running)
draw_loop_arrow((cx - 70, cy - 10), 90, 30, (34, 197, 94), width=12)
# Right loop (amber = guarded/watched)
draw_loop_arrow((cx + 70, cy - 10), 90, 150, (251, 191, 36), width=12)

# --- A small "stop bar" through the loops (circuit-breaker) ---
d.line(
    [(cx - 130, cy + 120), (cx + 130, cy + 120)],
    fill=(239, 68, 68),
    width=8,
)

# --- Wordmark ---
try:
    font = ImageFont.truetype(
        "/System/Library/Fonts/Supplemental/Avenir Next Bold.ttf", 56
    )
except Exception:
    try:
        font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 56)
    except Exception:
        font = ImageFont.load_default()

text = "Loops4You"
tb = d.textbbox((0, 0), text, font=font)
tw = tb[2] - tb[0]
d.text(((W - tw) // 2, H - 90), text, fill=(226, 232, 240), font=font)

img.save("/Users/avi/Loops4You/loop-guardrails/docs/logo.jpg", "JPEG", quality=92)
print("saved logo.jpg")
