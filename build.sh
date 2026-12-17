#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
rm -rf "$ROOT/build"
mkdir -p "$ROOT/build/classes"
find "$ROOT/src" -name '*.java' -print0 | xargs -0 javac --release 21 -encoding UTF-8 -d "$ROOT/build/classes"
jar --create --file "$ROOT/build/uopp.jar" -C "$ROOT/build/classes" .
echo "Built $ROOT/build/uopp.jar"
