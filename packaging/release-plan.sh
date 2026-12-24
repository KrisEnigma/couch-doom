#!/usr/bin/env bash
# Decides what a run of release.yml has to do, and writes it to $GITHUB_OUTPUT:
#   name   the version in the package names (v1.2.3, or dev-<commit> for a manual run)
#   build  true when this run builds the packages
#   run    the earlier run whose packages the tag publishes, empty when there is none
#
# A push to main with a version that has no tag yet builds its packages right away. Tagging that commit then
# publishes those same packages, instead of waiting for GitHub to have a Mac free.
set -euo pipefail

TARGETS=5  # packages a complete run leaves behind, one per target
POLL_SECONDS="${POLL_SECONDS:-20}"
version="v$(sed -n 's/^__version__ = "\(.*\)".*/\1/p' src/couch_doom/__init__.py)"
name="$version" build=true run=""

if [ "$GITHUB_REF_TYPE" = tag ]; then
  if [ "$GITHUB_REF_NAME" != "$version" ]; then
    echo "The tag is $GITHUB_REF_NAME but the app says $version" >&2
    exit 1
  fi
  # Only pushes to main count: a pull request must never provide what gets published.
  find="repos/$GITHUB_REPOSITORY/actions/workflows/release.yml/runs?head_sha=$GITHUB_SHA&event=push&branch=main&per_page=1"
  while true; do
    read -r id status conclusion < <(gh api "$find" --jq '.workflow_runs[0] // {} | "\(.id // "-") \(.status // "-") \(.conclusion // "-")"')
    if [ "$id" = - ] || [ "$status" = completed ]; then break; fi
    echo "Run $id is still building this commit"
    sleep "$POLL_SECONDS"
  done
  if [ "$conclusion" = success ]; then
    ready=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$id/artifacts" --jq '[.artifacts[] | select(.expired | not)] | length')
    if [ "$ready" = "$TARGETS" ]; then run="$id" build=false; fi
  fi
elif [ "$GITHUB_EVENT_NAME" = push ]; then
  if [ -n "$(git ls-remote --tags origin "refs/tags/$version")" ]; then build=false; fi  # already released
else
  name="dev-${GITHUB_SHA::7}"
fi

printf 'name=%s\nbuild=%s\nrun=%s\n' "$name" "$build" "$run" | tee -a "$GITHUB_OUTPUT"
