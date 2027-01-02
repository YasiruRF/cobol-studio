# COBOL Studio web UI (Next.js). Build from the repo root:
#   docker build -f docker/web/Dockerfile --build-arg API_URL=http://backend:8000 -t cobolstudio/web .
# API_URL is the backend the /api/* rewrite proxies to. Next.js resolves rewrites at build time,
# so it is a build argument (set it again at runtime only for documentation; it is not re-read).
FROM node:22-slim AS build
# Default targets the Roar AI-hosted backend (Roar passes no build args); compose overrides it.
ARG API_URL=https://cobol-studio-api-5989.roarai.app
ENV API_URL=$API_URL NEXT_TELEMETRY_DISABLED=1
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
# The web app imports ../contracts/examples and reads ../samples (lib/samples.ts).
COPY contracts /app/contracts
COPY samples /app/samples
COPY web ./
RUN npm run build && npm prune --omit=dev

FROM node:22-slim
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
WORKDIR /app/web
COPY --from=build /app/contracts /app/contracts
COPY --from=build /app/samples /app/samples
COPY --from=build /app/web /app/web
USER node
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:'+process.env.PORT+'/').then(r=>process.exit(r.ok?0:1),()=>process.exit(1))"
CMD ["sh", "-c", "exec npx next start -H 0.0.0.0 -p ${PORT}"]
