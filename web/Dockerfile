# syntax=docker/dockerfile:1.7
# Qurylys web (Next.js standalone, non-root).
#   docker build -f web/Dockerfile -t qurylys-web web --build-arg NEXT_PUBLIC_API_URL=
# NEXT_PUBLIC_* values are inlined into the browser bundle at BUILD time (empty API URL = same
# origin, i.e. /api/v1/... through the Caddy proxy). Never put a secret into a NEXT_PUBLIC_* value.
ARG NODE_VERSION=24

FROM node:${NODE_VERSION}-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
# postinstall copies the pdf.js worker into public/; do that in the build stage where public/ exists.
RUN --mount=type=cache,target=/root/.npm npm ci --ignore-scripts

FROM node:${NODE_VERSION}-alpine AS build
WORKDIR /app
ARG NEXT_PUBLIC_API_URL=""
ARG NEXT_PUBLIC_USE_MOCKS="false"
ENV NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL} NEXT_PUBLIC_USE_MOCKS=${NEXT_PUBLIC_USE_MOCKS} \
    NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN node scripts/copy-pdf-worker.mjs
# The standalone bundle is what this image runs. If next.config.ts does not set it yet, enable it
# here so the web code stays untouched (follow-up: set `output: "standalone"` in next.config.ts).
RUN grep -q 'standalone' next.config.ts || sed -i 's/poweredByHeader: false,/poweredByHeader: false,\n  output: "standalone",/' next.config.ts
RUN grep -q 'standalone' next.config.ts && npm run build

FROM node:${NODE_VERSION}-alpine AS runtime
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
RUN addgroup -S -g 10001 qurylys && adduser -S -u 10001 -G qurylys qurylys
COPY --from=build --chown=qurylys:qurylys /app/.next/standalone ./
COPY --from=build --chown=qurylys:qurylys /app/.next/static ./.next/static
COPY --from=build --chown=qurylys:qurylys /app/public ./public
USER qurylys
EXPOSE 3000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
  CMD wget -q -O /dev/null http://127.0.0.1:3000/ || exit 1
CMD ["node", "server.js"]
