FROM node:24.19.0-bookworm-slim@sha256:a9f5f7c91a432850b2a8a7797adf5eadb6c733ceed61167806cee7ea7fbc29df AS build
WORKDIR /srv
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY index.html tsconfig.json vite.config.ts ./
COPY src src
COPY public public
ARG VITE_HEALTH_URL=./health.json
RUN npm run build

FROM nginx:stable-alpine-slim@sha256:2192246648c6f5e77d39051cc572201eca0eb006a4bad0347eeab4768415b682
# This base predates the patched BusyBox release in Alpine 3.24.
RUN apk add --no-cache 'busybox=1.37.0-r32' 'busybox-binsh=1.37.0-r32' 'ssl_client=1.37.0-r32' \
    && sed -i -e '/^user /d' -e 's@/run/nginx.pid@/tmp/nginx.pid@' /etc/nginx/nginx.conf \
    && chown nginx:nginx /var/cache/nginx
ARG NGINX_CONFIG=nginx.conf
COPY ${NGINX_CONFIG} /etc/nginx/conf.d/default.conf
COPY --from=build /srv/dist /usr/share/nginx/html
USER nginx
EXPOSE 8080
