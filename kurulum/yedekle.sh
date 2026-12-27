#!/bin/sh
# Veritabanını yerel yedek klasörüne alır. Belgeleri ve şirket dışı kopyayı KAPSAMAZ.
# Kullanım: yedekle.sh [klasör]
set -eu
cd "$(dirname "$0")"
hedef=${1:-/srv/yedek/postgres}
umask 027
mkdir -p "$hedef"
ad="$hedef/arsiv-$(date +%Y%m%d-%H%M%S)"
trap 'rm -f "$ad.yarim"' EXIT
docker compose exec -T db pg_dump -U arsiv -Fc arsiv > "$ad.yarim"
# Yarım kalmış yedek .dump adını almaz; okunabildiği de denetlenir.
docker compose exec -T db pg_restore --list < "$ad.yarim" > /dev/null
mv "$ad.yarim" "$ad.dump"
find "$hedef" -maxdepth 1 -name 'arsiv-*.dump' -mtime +14 -delete
echo "$ad.dump"
