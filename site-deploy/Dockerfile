FROM caddy:2.11-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0

# Port 80 is allowed by the container sysctl; file capabilities conflict with cap_drop ALL.
RUN setcap -r /usr/bin/caddy

COPY site-deploy/Caddyfile /etc/caddy/Caddyfile
# The IndexNow key is a server-only read-only mount, never a public image layer.
COPY site/ /srv
