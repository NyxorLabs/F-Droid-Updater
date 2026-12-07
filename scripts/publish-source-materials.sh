#!/usr/bin/env bash
# Publish and verify exact corresponding sources BEFORE any binary publication.
set -euo pipefail
umask 077

SOURCE_REPO="NyxorLabs/F-Droid-Updater"
test "${GITHUB_REPOSITORY:-}" = "NyxorLabs/F-Droid-Updater"
test -n "${GH_TOKEN:-}" || { echo "GITHUB_TOKEN is required" >&2; exit 1; }

version=$(cat VERSION)
tag="sources-v$version"
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-(alpha|beta|rc)\.[0-9]+(\.[0-9]+)*)?$ ]]
[[ "$GITHUB_SHA" =~ ^[0-9a-f]{40}$ ]]
identity=$(cat candidate/image-id.txt)
[[ "$identity" =~ ^sha256:[0-9a-f]{64}$ ]]
test "$(cat candidate/source-revision.txt)" = "$GITHUB_SHA"
test "$(cat candidate/version.txt)" = "$version"
(cd candidate && sha256sum --check image.tar.gz.sha256)
image="ghcr.io/nyxorlabs/f-droid-updater:$version"
test "$(docker image inspect "$image" --format '{{.Id}}')" = "$identity"
scan_hash=$(sha256sum candidate/security-scan.json | cut -d ' ' -f1)

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
repo_info=$(gh api "repos/$SOURCE_REPO")
jq -e --arg repo "$SOURCE_REPO" \
  '.full_name == $repo and .private == false and .archived == false and .disabled == false' \
  <<< "$repo_info" >/dev/null

# Verify the release identity, complete asset set and SHA256 metadata.
# The same checks apply to retrying a publication without replacing assets.
validate_metadata() {
  local json=$1 draft=$2
  jq -e --arg sha "$GITHUB_SHA" --arg id "$identity" --arg tag "$tag" \
    --argjson draft "$draft" --arg scan "sha256:$scan_hash" '
    .tag_name == $tag and .draft == $draft and .prerelease == true and
    (.body | contains($sha) and contains($id)) and
    (.assets | length >= 4) and
    ([.assets[].name] | length == (unique | length)) and
    ([.assets[] | select(.name | test("^debian-sources-[0-9]+\\.tar$"))] | length > 0) and
    ([.assets[] | select(.name == "project-source-materials.tar.gz")] | length == 1) and
    ([.assets[] | select(.name == "security-scan.json" and .digest == $scan)] | length == 1) and
    ([.assets[] | select(.name == "SHA256SUMS")] | length == 1) and
    all(.assets[]; .state == "uploaded" and .size > 0 and
      (.digest | type == "string" and test("^sha256:[a-f0-9]{64}$")) and
      (.name | test("^(debian-sources-[0-9]+\\.tar|project-source-materials\\.tar\\.gz|security-scan\\.json|SHA256SUMS)$")))
    ' "$json" >/dev/null
}

validate_manifest() {
  local json=$1 manifest=$2
  local expected
  expected=$(jq -er '.assets[] | select(.name == "SHA256SUMS") | .digest | sub("^sha256:";"")' "$json")
  printf '%s  %s\n' "$expected" "$manifest" | sha256sum --check
  jq -r '.assets[] | select(.name != "SHA256SUMS") | "\(.digest | sub("^sha256:";""))  \(.name)"' "$json" \
    | LC_ALL=C sort > "$work/expected"
  LC_ALL=C sort "$manifest" > "$work/actual"
  cmp "$work/expected" "$work/actual"
}

# Existing releases may only be reused if they belong to the same exact image.
if ! gh release view "$tag" --repo "$SOURCE_REPO" --json databaseId,isDraft > "$work/view.json" 2>/dev/null; then
  mkdir -p source-materials/project
  docker run --rm --user 0:0 --entrypoint python3 \
    -v "$PWD/scripts/release-sources.py:/collect.py:ro" \
    -v "$PWD/source-materials:/out" "$image" /collect.py /out
  sudo chown -R "$(id -u):$(id -g)" source-materials
  git archive "$GITHUB_SHA" | tar -xf - -C source-materials/project
  docker run --rm --network none --entrypoint tar "$image" \
    -c -C /usr/share doc > source-materials/installed-notices.tar
  cp candidate/image-id.txt source-materials/
  printf '%s\n' "$GITHUB_SHA" > source-materials/source-revision.txt
  tar -czf source-materials/project-source-materials.tar.gz -C source-materials \
    project installed-notices.tar installed-packages.tsv image-id.txt source-revision.txt
  cp candidate/security-scan.json source-materials/
  (cd source-materials && sha256sum debian-sources-*.tar project-source-materials.tar.gz security-scan.json > SHA256SUMS)
  printf 'Corresponding sources and notices for F-Droid Updater %s\n\nTested source revision: %s\nTested image ID: %s\n\nBinary: %s\nProject: https://github.com/NyxorLabs/F-Droid-Updater/tree/%s\n\nDownload all numbered Debian archives and project-source-materials.tar.gz for corresponding sources, build scripts and installed notices. security-scan.json records dependency findings for this image. SHA256SUMS verifies the assets. Materials are available without authentication or charge.\n' \
    "$version" "$GITHUB_SHA" "$identity" "$image" "$GITHUB_SHA" > "$work/notes.md"
  # Technical releases never qualify as the latest stable application release.
  flags=(--draft --prerelease --latest=false)
  gh release create "$tag" --repo "$SOURCE_REPO" --target "$GITHUB_SHA" \
    --title "Source materials — F-Droid Updater $version" --notes-file "$work/notes.md" \
    "${flags[@]}" source-materials/debian-sources-*.tar source-materials/project-source-materials.tar.gz \
    source-materials/security-scan.json source-materials/SHA256SUMS
  gh release view "$tag" --repo "$SOURCE_REPO" --json databaseId,isDraft > "$work/view.json"
fi

release_id=$(jq -er '.databaseId | numbers' "$work/view.json")
draft=$(jq -er '.isDraft | tostring' "$work/view.json")
gh api "repos/$SOURCE_REPO/releases/$release_id" > "$work/release.json"
validate_metadata "$work/release.json" "$draft"
# Incomplete or mismatching drafts fail closed; never clobber an existing asset.
gh release download "$tag" --repo "$SOURCE_REPO" --pattern SHA256SUMS --dir "$work"
validate_manifest "$work/release.json" "$work/SHA256SUMS"
if [[ "$draft" == true ]]; then
  gh release edit "$tag" --repo "$SOURCE_REPO" --draft=false --prerelease --latest=false
fi

# Authenticate release metadata separately from proof of anonymous asset access.
# Shared runners can be blocked by the anonymous REST API (observed HTTP 403).
# Never bypass actual public download checks or relax the identity/digest gates.
gh api "repos/$SOURCE_REPO/releases/$release_id" > "$work/public.json"
validate_metadata "$work/public.json" false
gh api "repos/$SOURCE_REPO" | jq -e --arg repo "$SOURCE_REPO" \
  '.full_name == $repo and .private == false and .archived == false and .disabled == false' >/dev/null
test "$(gh api "repos/$SOURCE_REPO/commits/$tag" --jq .sha)" = "$GITHUB_SHA"
curl --disable -fsSL --retry 3 --retry-all-errors --connect-timeout 15 --max-time 60 \
  "https://github.com/$SOURCE_REPO/releases/download/$tag/SHA256SUMS" -o "$work/public-sums"
validate_manifest "$work/public.json" "$work/public-sums"
# Independently verify that every public asset is downloadable without credentials.
# A one-byte GET checks availability and total size without downloading gigabytes.
python3 scripts/check-public-source-assets.py "$work/public.json" "$tag"
printf 'Verified public source release: https://github.com/%s/releases/tag/%s\n' "$SOURCE_REPO" "$tag"
