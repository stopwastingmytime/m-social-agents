FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-server sudo nginx postgresql postgresql-contrib \
    python3 python3-pip cron curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -s /bin/bash ops \
    && echo "ops ALL=(ALL) NOPASSWD:ALL" > /etc/sudoers.d/ops \
    && chmod 0440 /etc/sudoers.d/ops

COPY sshd_config /etc/ssh/sshd_config
RUN mkdir -p /var/run/sshd /home/ops/.ssh \
    && chmod 700 /home/ops/.ssh

RUN mkdir -p /etc/nginx/ssl \
    && openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
       -keyout /etc/nginx/ssl/self.key -out /etc/nginx/ssl/self.crt \
       -subj "/CN=target.local"
COPY nginx.conf /etc/nginx/sites-available/default
RUN ln -sf /etc/nginx/sites-available/default /etc/nginx/sites-enabled/default

COPY app.py /opt/app/app.py
COPY requirements.txt /opt/app/requirements.txt
RUN pip3 install --break-system-packages -r /opt/app/requirements.txt

COPY seed.sql /opt/app/seed.sql
COPY authorized_keys /authorized_keys

COPY cron_backup /etc/cron.d/backup
RUN chmod 0644 /etc/cron.d/backup

COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 22 80 443
ENTRYPOINT ["/entrypoint.sh"]
