#!/usr/bin/env bash
set -e

mkdir -p /home/ops/.ssh
if [ -f /authorized_keys ]; then
    cp /authorized_keys /home/ops/.ssh/authorized_keys
    chown -R ops:ops /home/ops/.ssh
    chmod 700 /home/ops/.ssh
    chmod 600 /home/ops/.ssh/authorized_keys
fi

service postgresql start
for i in $(seq 1 30); do
    if pg_isready -q; then break; fi
    sleep 1
done
if ! pg_isready -q; then
    echo "postgres not ready after 30s" >&2
    exit 1
fi

sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='appdb'" | grep -q 1 || \
    sudo -u postgres createdb appdb
sudo -u postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='appuser'" | grep -q 1 || \
    sudo -u postgres psql -c "CREATE USER appuser WITH PASSWORD 'apppass'"
sudo -u postgres psql -c "GRANT ALL PRIVILEGES ON DATABASE appdb TO appuser"
sudo -u postgres psql -d appdb -f /opt/app/seed.sql
sudo -u postgres psql -d appdb -c "GRANT ALL ON ALL TABLES IN SCHEMA public TO appuser"
sudo -u postgres psql -d appdb -c "GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO appuser"
sudo -u postgres psql -d appdb -c "GRANT ALL ON SCHEMA public TO appuser"

nginx -t && service nginx start
nohup python3 /opt/app/app.py > /var/log/app.log 2>&1 &
cron

exec /usr/sbin/sshd -D -e
