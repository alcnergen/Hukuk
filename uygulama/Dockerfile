FROM ubuntu:24.04
RUN apt-get update && apt-get install -y --no-install-recommends \
      python3 python3-venv ca-certificates \
      tesseract-ocr tesseract-ocr-tur ghostscript fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
RUN python3 -m venv /venv
ENV PATH=/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /uygulama
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN ARSIV_GELISTIRME=0 ARSIV_GIZLI_ANAHTAR=yalnizca-derleme ARSIV_DB_SIFRE=yok \
      python manage.py collectstatic --noinput \
    && useradd --uid 10001 arsiv
USER arsiv
# gthread: bir kullanıcının büyük yüklemesi diğerlerini bekletmez.
CMD ["gunicorn", "ayar.wsgi", "-b", "0.0.0.0:8000", "-k", "gthread", "-w", "3", "--threads", "8", "--timeout", "120"]
