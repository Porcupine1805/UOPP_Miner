#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
"$ROOT/build.sh"
java -ea -cp "$ROOT/build/classes" org.uopp.test.SelfTest

java -ea -cp "$ROOT/build/classes" org.uopp.test.RegressionTest

java -ea -cp "$ROOT/build/classes" org.uopp.test.WindowBaselineTest
java -ea -cp "$ROOT/build/classes" org.uopp.test.BoundaryTest
