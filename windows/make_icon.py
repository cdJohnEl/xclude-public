"""Writes windows/nsfw_ban.ico (the exe and installer icon) from the tray shield."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from nsfw_ban_app import make_icon_image  # noqa: E402

out = os.path.join(HERE, "nsfw_ban.ico")
make_icon_image("on", 256).save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("wrote", out)
