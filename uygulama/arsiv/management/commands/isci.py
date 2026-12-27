import signal
import socket
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

from arsiv.isle import bir_is
from arsiv.models import IsciNabzi


class Command(BaseCommand):
    help = "Bekleyen yüklemeleri ve OCR işlerini yapar."

    def add_arguments(self, p):
        p.add_argument("--bitir", action="store_true", help="sıra boşalınca çık")

    def handle(self, *args, bitir, **_):
        self.dur = False
        for s in (signal.SIGTERM, signal.SIGINT):
            signal.signal(s, lambda *_: setattr(self, "dur", True))
        while not self.dur:
            close_old_connections()
            IsciNabzi.objects.update_or_create(ad=socket.gethostname(), defaults={"zaman": timezone.now()})
            if not bir_is():
                if bitir:
                    return
                time.sleep(3)
