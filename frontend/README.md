# GradeLLM web console

[Project](../README.md) · [Documentation](../docs/README.md) · [Docker preview](../docs/preview.md) · [Product tour](../docs/tour.md)

Next.js serves the grading workspace and public guides. Start the Docker preview to open the [console](http://localhost:3000) and [guides](http://localhost:3000/docs). The frontend image serves the built application and proxies API requests to [Django](../backend/README.md). Keep the [MinIO overlay](../docs/minio.md) on every start if your workspace uses it.

## Publish the landing page and guides

Use [site.Dockerfile](../infra/docker/site.Dockerfile) for a public site. The build sets `NEXT_PUBLIC_SITE_ONLY=1` and copies only the public routes and their dependencies. It needs no workspace credentials, database or API server. The grading API, sign-in and console pages return 404. Changing this setting requires a rebuild.

In Coolify, select the Dockerfile build pack, use the repository root as the build context, set the Dockerfile path to `/infra/docker/site.Dockerfile` and expose port `3000`. Check `/docs` for readiness. To run the same image locally, use the following commands from the repository root.

```sh
docker build -f infra/docker/site.Dockerfile -t gradellm-site .
docker run --rm -p 127.0.0.1:3101:3000 gradellm-site
```

With the site running and Playwright installed, run the public-route checks from this directory.

```sh
NEXT_PUBLIC_SITE_ONLY=1 E2E_BASE_URL=http://127.0.0.1:3101 npx playwright test public-site.spec.ts
```

## Where to make a change

| Area | Files |
| --- | --- |
| Pages and layouts | [App Router](src/app/) and [public guides](src/app/docs/) |
| Shared controls and illustrations | [Components](src/components/), [static assets](public/) and [generators](scripts/) |
| Data and navigation | [API client and types](src/lib/api.ts), [navigation](src/lib/navigation.ts) and [configuration](src/lib/) |
| Tests | [Vitest components](src/__tests__/) and [Playwright workflows](e2e/) |

## Check a change in Docker

From the repository root, open a disposable Node 22 shell with a read-only checkout.

```sh
docker run --rm -it --name gradellm-web-checks --shm-size=1g -w /work \
  -v "$PWD/frontend:/source:ro" node:22-bookworm bash
```

Inside the container, copy the current source and run the [project scripts](package.json).

```sh
cp -R /source/{src,public,scripts,e2e,package*.json,*.config.*,tsconfig.json,.prettier*} .
npm ci --no-audit --no-fund
npm run lint
npx prettier --check "src/**/*.{ts,tsx,css}"
npm run typecheck
npm test
npm run build
```

For the full browser suite, install Chromium with `npx playwright install --with-deps chromium`, set `E2E_BASE_URL` to a disposable test deployment reachable from the container and run `npm run e2e`. See [CI](../.github/workflows/ci.yml) for the API, workers and sample data. To repeat the illustration checks in Firefox, run

```sh
npx playwright install --with-deps firefox
GRADELLM_E2E_FIREFOX=1 npm run e2e -- --project=firefox illustrations.spec.ts
```

To publish local changes to the [running console](../docs/preview.md#update-or-pause-the-stack), rebuild the frontend image and recreate the frontend service from the repository root. Keep the Compose project name and any overlays used at startup.

```sh
docker compose -f docker-compose.yml build frontend
docker compose -f docker-compose.yml up -d --no-build --no-deps frontend
```

## Update a guide

The console guides live in [src/app/docs](src/app/docs/). Use [GuidePage](src/app/docs/guide-page.tsx), register the route in sidebar order in [guides.ts](src/app/docs/guides.ts) and select a [guide icon](src/app/docs/guide-icons.ts). Give each article `h2` a stable, unique ID so saved links survive edits.

After building, regenerate the search index and verify the [mobile outline](e2e/documentation.spec.ts) in the same Docker shell. With `E2E_BASE_URL` unset, Playwright starts the local build.

```sh
unset E2E_BASE_URL
npx playwright install --with-deps chromium &&
  UPDATE_DOCS_INDEX=1 npm run e2e -- documentation.spec.ts -g "all guide pages" &&
  npm run e2e -- documentation.spec.ts -g "all guide pages"
```

After both checks pass, copy the [index](src/app/docs/sections.json) from a second terminal at the repository root, then review its diff alongside the edited guides.

```sh
docker cp gradellm-web-checks:/work/src/app/docs/sections.json frontend/src/app/docs/sections.json
```

## Add a connector icon

- Map Simple Icons in [brands.json](src/lib/brands.json). The dev and build hooks run [brands.mjs](scripts/brands.mjs) to generate `public/brand-icons/`.
- For local artwork, include [source attribution](public/connectors/README.md) and register the SVG basename or full PNG filename in [connector-marks.json](src/lib/connector-marks.json).
- If no approved mark exists, add a [connector symbol](src/components/connector-symbol.tsx). Cover every new connector ID in the [registry test](src/__tests__/connector-icons.test.ts).
