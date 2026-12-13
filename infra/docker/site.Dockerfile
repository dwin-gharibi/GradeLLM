FROM node:22-bookworm-slim AS build
WORKDIR /app
ENV NEXT_TELEMETRY_DISABLED=1 NEXT_PUBLIC_SITE_ONLY=1
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/next.config.mjs frontend/postcss.config.mjs frontend/tsconfig.json frontend/tailwind.config.ts frontend/eslint.config.mjs ./
COPY frontend/scripts/brands.mjs ./scripts/
COPY frontend/public ./public
COPY frontend/src/lib ./src/lib
COPY frontend/src/components ./src/components
COPY frontend/src/middleware.ts ./src/
COPY frontend/src/app/*.tsx frontend/src/app/*.css frontend/src/app/fonts.ts ./src/app/
COPY frontend/src/app/docs ./src/app/docs
COPY frontend/src/app/runs/types.ts ./src/app/runs/
COPY frontend/src/app/exports/download.ts frontend/src/app/exports/datasets.ts ./src/app/exports/
RUN npm run build

FROM node:22-bookworm-slim
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
COPY --from=build --chown=node:node /app/public ./public
USER node
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 CMD node -e "fetch('http://127.0.0.1:3000/docs').then(r => process.exit(r.ok ? 0 : 1))"
CMD ["node","server.js"]
