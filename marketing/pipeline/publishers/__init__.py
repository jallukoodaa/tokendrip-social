from .meta import Facebook, Instagram
from .tiktok import TikTok
from .x import X

PUBLISHERS = {p.name: p for p in (Instagram(), Facebook(), X(), TikTok())}
