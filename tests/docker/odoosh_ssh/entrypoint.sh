#!/bin/sh
# Starts PostgreSQL and sshd. The public key to accept comes in PUBKEY.
set -e
[ -n "$PUBKEY" ] || { echo "PUBKEY is required" >&2; exit 1; }
service postgresql start
until su postgres -c "psql -c 'select 1'" >/dev/null 2>&1; do sleep 1; done
su postgres -c "psql -c \"CREATE ROLE \\\"12345678\\\" SUPERUSER LOGIN\""
su postgres -c "psql -c 'CREATE DATABASE shop_db OWNER \"12345678\"'"
su postgres -c "psql -d shop_db" <<'SQL'
CREATE TABLE ir_module_module (name text, latest_version text);
INSERT INTO ir_module_module VALUES ('base', '18.0.1.3');
CREATE TABLE note (id serial primary key, body text);
INSERT INTO note (body) VALUES ('one'), ('two');
SQL
mkdir -p /home/12345678/data/filestore/shop_db/ab /home/12345678/.ssh
echo "first" > /home/12345678/data/filestore/shop_db/ab/abcdef0123
printf 'PGDATABASE=shop_db\n' > /home/12345678/.ssh/environment
echo "$PUBKEY" > /home/12345678/.ssh/authorized_keys
chmod 700 /home/12345678/.ssh && chmod 600 /home/12345678/.ssh/*
chown -R 12345678:12345678 /home/12345678
exec /usr/sbin/sshd -D -e
