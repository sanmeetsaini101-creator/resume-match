#!/usr/bin/env bash
# Upload the web page to the site bucket and point it at the deployed API.
# usage: scripts/deploy_web.sh [stack-name]   (default: resume-match)
set -euo pipefail

STACK="${1:-resume-match}"
cd "$(dirname "$0")/.."

out() {
  aws cloudformation describe-stacks --stack-name "$STACK" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text
}

API_URL="$(out ApiUrl)"
BUCKET="$(out SiteBucketName)"
DIST="$(out DistributionId)"
SITE="$(out SiteUrl)"

BUILD="$(mktemp -d)"
trap 'rm -rf "$BUILD"' EXIT
cp web/index.html web/app.js web/styles.css "$BUILD/"
printf '{"apiBaseUrl": "%s"}\n' "$API_URL" > "$BUILD/config.json"

aws s3 sync "$BUILD" "s3://$BUCKET" --delete --exclude config.json
aws s3 cp "$BUILD/config.json" "s3://$BUCKET/config.json" --cache-control "no-store" --content-type application/json
aws cloudfront create-invalidation --distribution-id "$DIST" --paths "/*" >/dev/null

echo "Deployed. Open: $SITE  (CloudFront can take a few minutes to update)"
