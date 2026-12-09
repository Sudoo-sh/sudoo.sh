# A fake Odoo.sh build for tests/test_odoosh_ssh_container.py: sshd, PostgreSQL with a small Odoo-like database and a
# filestore, a user named like a build number. Test only: it holds no real data and no real key.
FROM debian:12-slim
RUN apt-get update && apt-get install -y --no-install-recommends openssh-server postgresql postgresql-client \
    && rm -rf /var/lib/apt/lists/* && mkdir -p /run/sshd
RUN useradd -m -s /bin/bash 12345678
RUN printf 'PermitUserEnvironment yes\nPasswordAuthentication no\nPubkeyAuthentication yes\n' >> /etc/ssh/sshd_config
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
EXPOSE 22
ENTRYPOINT ["/entrypoint.sh"]
