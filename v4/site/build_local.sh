#!/bin/bash
# Build the whole site (docs + app) like the deploy workflow does, into _site at the repo root. Needs Docker.
set -e
cd "$(dirname "$0")/../.." && (cd v4/site && ./sync_docs.sh) && mkdir -p ~/.cache/type-elements-bundle
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -e BUNDLE_PATH=/bundle -e JEKYLL_ENV=production \
  -v "$PWD":/w -v ~/.cache/type-elements-bundle:/bundle -w /w/v4/site ruby:3.3.5 \
  sh -c 'bundle install --quiet && bundle exec jekyll build --destination ../../_site'
python3 v4/site/prefix_paths.py _site /Type-Elements
mkdir -p _site/app && cp -r v5/ui/. _site/app/ && rm -rf _site/app/_engine
python3 v5/browser/make_bundle.py _site/app/_engine && python3 v5/browser/stamp_version.py _site/app "local$(date +%s)"
echo "view: python3 -m http.server -d _site 8772"
