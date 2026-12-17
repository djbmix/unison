"""Genera build/Unison.iconset (PNG) para convertirlo a .icns con iconutil."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from unison.theme import make_app_image  # noqa: E402

out = os.path.join(os.path.dirname(__file__), "..", "build", "Unison.iconset")
os.makedirs(out, exist_ok=True)
for base in (16, 32, 128, 256, 512):
    make_app_image(base).save(os.path.join(out, f"icon_{base}x{base}.png"))
    make_app_image(base * 2).save(os.path.join(out, f"icon_{base}x{base}@2x.png"))
print("Iconset listo en", os.path.abspath(out))
