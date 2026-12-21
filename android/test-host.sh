#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
set -euo pipefail
cd "$(dirname "$0")"
jdk="${JAVA_HOME:+$JAVA_HOME/bin/}"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
"${jdk}javac" -d "$work" src/org/roomcaptions/reader/{Invite,ReaderClient}.java test/ReaderTest.java
"${jdk}java" -cp "$work" org.roomcaptions.reader.ReaderTest
