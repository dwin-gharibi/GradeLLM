#!/bin/sh
set -eu
test -s .next/standalone/server.js && test -s .next/BUILD_ID &&
  test -d .next/static && cmp -s .next/BUILD_ID .next/standalone/.next/BUILD_ID || {
  echo "Missing or mismatched Next.js build. Run npm run build before packaging." >&2
  exit 1
}
mkdir -p dist
stage=$(mktemp -d dist/preview.XXXXXX)
trap 'rm -rf "$stage"' EXIT
mkdir "$stage/.next" "$stage/node_modules"
cp .next/standalone/server.js package.json package-lock.json "$stage/"
cp -R .next/standalone/.next/. "$stage/.next/"
cp -R public "$stage/public"
rm -rf "$stage/.next/static" "$stage/.next/cache"
mkdir "$stage/.next/cache"
cp -R .next/static "$stage/.next/static"

tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner --mode='u=rwX,go=rX' \
  -I 'gzip -n' -cf "$stage/preview.tar.gz" -C "$stage" \
  server.js package.json package-lock.json .next public node_modules
mv -fT "$stage/preview.tar.gz" dist/preview.tar.gz
sha256sum dist/preview.tar.gz
