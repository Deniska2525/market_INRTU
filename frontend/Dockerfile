# ЭТАП 1: сборка. npm ci ставит ровно то, что записано в package-lock.json (воспроизводимо),
# в отличие от npm install, который может подтянуть другие версии.
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# Адрес API в сборку НЕ зашивается: фронтенд обращается к /api на том же домене.
# Поэтому один и тот же образ работает на любом сервере без пересборки.
RUN npm run build

# ЭТАП 2: nginx без root. Слушает 8080 (порты ниже 1024 непривилегированному процессу недоступны).
FROM nginxinc/nginx-unprivileged:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY security-headers.conf /etc/nginx/security-headers.conf
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=5 \
  CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
