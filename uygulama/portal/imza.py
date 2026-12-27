"""Ana sistem ile portal arasındaki isteklerin imzası. İki taraf da bu dosyayı kullanır."""
import hashlib
import hmac
import time

SURE = 300  # saniye; eski bir istek yeniden oynatılamasın


def _hesapla(anahtar, yontem, yol, zaman, ozet):
    return hmac.new(anahtar.encode(), "\n".join([yontem, yol, zaman, ozet]).encode(), hashlib.sha256).hexdigest()


def imzala(anahtar, yontem, yol, ozet):
    zaman = str(int(time.time()))
    return {"X-Zaman": zaman, "X-Ozet": ozet, "X-Imza": _hesapla(anahtar, yontem, yol, zaman, ozet)}


def gecerli(anahtar, istek):
    """İmza doğruysa istekte bildirilen gövde özetini, değilse None döndürür. Gövdeyi çağıran doğrular."""
    zaman, ozet, imza = (istek.headers.get(b, "") for b in ("X-Zaman", "X-Ozet", "X-Imza"))
    if not (anahtar and zaman.isascii() and zaman.isdigit() and imza.isascii()):
        return None
    if abs(time.time() - int(zaman)) > SURE:
        return None
    return ozet if hmac.compare_digest(imza, _hesapla(anahtar, istek.method, istek.path, zaman, ozet)) else None
