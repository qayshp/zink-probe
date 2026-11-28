#!/bin/bash
set -euo pipefail

app=$1
share_name=$2
archive=$3
app_name=$(basename "$app" .app)
share="$app/PlugIns/$share_name.appex"

test -f "$app/Info.plist"
test -x "$app/$app_name"
test -f "$share/Info.plist"
test -x "$share/$share_name"

mkdir -p "$(dirname "$archive")"
# Keep the .app directory and executable permissions inside the downloadable artifact.
ditto -c -k --keepParent "$app" "$archive"
unzip -tq "$archive"
