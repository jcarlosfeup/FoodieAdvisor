# syntax=docker/dockerfile:1
# Web app image: Vite build, served by unprivileged nginx (port 8080), which also forwards /api and
# /health to the API so the browser talks to one origin (no CORS).

FROM node:24.24.0-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.29.8-alpine
# Rendered at start-up by the image's envsubst step (only ${API_UPSTREAM} is substituted).
ENV API_UPSTREAM=http://api:8000 \
    NGINX_ENVSUBST_FILTER=^API_UPSTREAM$
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
