import logging
import signal
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from arsiv.paylasim import esitle

log = logging.getLogger("arsiv.portal")


class Command(BaseCommand):
    help = "Müşteriyle paylaşılan belgeleri portala gönderir, erişim kayıtlarını alır."

    def add_arguments(self, p):
        p.add_argument("--bir-kez", action="store_true")

    def handle(self, *args, bir_kez, **_):
        self.dur = False
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, lambda *_: setattr(self, "dur", True))
        while not self.dur:
            close_old_connections()
            try:
                n = esitle()
                if bir_kez:
                    self.stdout.write(f"{n} müşteri gönderildi")
            except Exception:
                if bir_kez:
                    raise
                log.exception("portal eşitlemesi başarısız")
            if bir_kez:
                return
            for _ in range(20):
                if self.dur:
                    return
                time.sleep(1)
