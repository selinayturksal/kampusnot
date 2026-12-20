#!/usr/bin/env bash
# KampüsNot — IaaS kurulum betiği (AWS EC2, Ubuntu 24.04 LTS)
# Kullanım (sunucuda, proje klasörünün içinden):
#   sudo bash iaas/setup.sh /dev/nvme1n1
# Parametre: EC2'ye eklenen ek EBS diskinin aygıt adı (lsblk ile bakılır).
set -euo pipefail

VOLUME_DEV="${1:-/dev/nvme1n1}"
APP_DIR=/opt/kampusnot
DATA_MNT=/data
APP_USER=kampusnot
SRC_DIR="$(cd "$(dirname "$0")/.." && pwd)"

echo "==> 1/7 Ek depolama diski ($VOLUME_DEV) /data'ya bağlanıyor"
if ! blkid "$VOLUME_DEV" >/dev/null 2>&1; then
  mkfs.ext4 -L kampusnot-data "$VOLUME_DEV"          # yalnızca boş diskse biçimlendir
fi
mkdir -p "$DATA_MNT"
UUID=$(blkid -s UUID -o value "$VOLUME_DEV")
grep -q "$UUID" /etc/fstab || echo "UUID=$UUID $DATA_MNT ext4 defaults,nofail 0 2" >> /etc/fstab
mountpoint -q "$DATA_MNT" || mount "$DATA_MNT"

echo "==> 2/7 Yazılım yığını kuruluyor (Python, Nginx, PostgreSQL)"
apt-get update -y
DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv python3-pip nginx postgresql rsync curl

echo "==> 3/7 PostgreSQL veri dizini ek diske taşınıyor"
PG_VER=$(ls /etc/postgresql | sort -V | tail -1)
PG_CONF=/etc/postgresql/$PG_VER/main/postgresql.conf
if ! grep -q "^data_directory = '$DATA_MNT/postgresql" "$PG_CONF"; then
  systemctl stop postgresql
  mkdir -p "$DATA_MNT/postgresql"
  rsync -a /var/lib/postgresql/ "$DATA_MNT/postgresql/"
  chown -R postgres:postgres "$DATA_MNT/postgresql"
  sed -i "s|^data_directory = .*|data_directory = '$DATA_MNT/postgresql/$PG_VER/main'|" "$PG_CONF"
  systemctl start postgresql
fi

echo "==> 4/7 Veri tabanı ve kullanıcı oluşturuluyor"
if [ ! -f /etc/kampusnot.env ]; then
  DB_PASS=$(openssl rand -hex 16)
  sudo -u postgres psql -v ON_ERROR_STOP=1 <<SQL
CREATE USER kampusnot WITH PASSWORD '$DB_PASS';
CREATE DATABASE kampusnot OWNER kampusnot;
SQL
  cat > /etc/kampusnot.env <<ENV
DATABASE_URL=postgresql://kampusnot:$DB_PASS@127.0.0.1:5432/kampusnot
DEPLOY_ENV=IaaS - AWS EC2
UPLOAD_DIR=$DATA_MNT/uploads
ENV
  chmod 600 /etc/kampusnot.env
fi
# Oturum çerezlerini imzalayan gizli anahtar (kullanıcı girişi için)
grep -q '^SECRET_KEY=' /etc/kampusnot.env || echo "SECRET_KEY=$(openssl rand -hex 32)" >> /etc/kampusnot.env

echo "==> 5/7 Uygulama $APP_DIR klasörüne kuruluyor, PDF klasörü /data/uploads"
id "$APP_USER" >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin "$APP_USER"
mkdir -p "$APP_DIR"
rsync -a --delete --exclude .venv --exclude .git --exclude data "$SRC_DIR/" "$APP_DIR/"
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"
chown -R "$APP_USER:$APP_USER" "$APP_DIR"
mkdir -p "$DATA_MNT/uploads"                       # PDF'ler EBS diskinde
chown "$APP_USER:$APP_USER" "$DATA_MNT/uploads"
chmod 750 "$DATA_MNT/uploads"

echo "==> 6/7 Gunicorn systemd servisi"
cp "$SRC_DIR/iaas/kampusnot.service" /etc/systemd/system/kampusnot.service
systemctl daemon-reload
systemctl enable --now kampusnot
systemctl restart kampusnot

echo "==> 7/7 Nginx ters vekil sunucu (80 -> 127.0.0.1:8000)"
cp "$SRC_DIR/iaas/nginx-kampusnot.conf" /etc/nginx/sites-available/kampusnot
ln -sf /etc/nginx/sites-available/kampusnot /etc/nginx/sites-enabled/kampusnot
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx

sleep 2
PUBLIC_IP=$(curl -s -H "X-aws-ec2-metadata-token: $(curl -s -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')" http://169.254.169.254/latest/meta-data/public-ipv4 || true)
echo
echo "Kurulum tamam. Yerel kontrol:"
curl -s http://127.0.0.1/api/health; echo
echo "Erişim adresi: http://${PUBLIC_IP:-<SUNUCU-IP>}/"
