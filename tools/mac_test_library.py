"""tools/mac_test_library.py <playlist to write> <video address>: an invented library that plays as Tavuro opens.

For check_mac_app.sh. The login is stored unencrypted, so the app has to encrypt it itself.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tavuro import db, rtl, sources, vault

vault.backend = None
playlist, address = Path(sys.argv[1]), sys.argv[2]
playlist.write_text(f'#EXTM3U\n#EXTINF:-1 group-title="News",Meridian News\n{address}\n', encoding="utf-8")
library = db.Library()
source = library.add_source("Home", "m3u", str(playlist), username="someone", password="made-up")
print(sources.refresh_source(library.conn, source, lambda _m: None))
settings = rtl.app_settings()
settings.setValue("channel", "Meridian News")
settings.sync()
