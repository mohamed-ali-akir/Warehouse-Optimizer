# syntax=docker/dockerfile:1.7
# Front image: build the Vue app with Node, serve it with an unprivileged nginx (port 8080)
# that also proxies /api to the API (target set at runtime with API_UPSTREAM).

# ---- build stage -------------------------------------------------------------
FROM node:25-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY . .
RUN npm run build

# ---- runtime stage -----------------------------------------------------------
FROM nginxinc/nginx-unprivileged:1.31-alpine AS runtime
# The official entrypoint renders /etc/nginx/templates/*.template with envsubst at startup.
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
ENV API_UPSTREAM=http://api:8000
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
    CMD wget -qO- http://127.0.0.1:8080/healthz >/dev/null || exit 1
