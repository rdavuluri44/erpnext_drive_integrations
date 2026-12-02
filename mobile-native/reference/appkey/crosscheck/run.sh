#!/bin/sh
# The app-key reference's tests and its cross-check with the sign-in service's own checker (P82).
#
#   crosscheck/run.sh [--checker PATH/app_keys.py] [--webauthn auto|required|off]
#
# 1. the JVM unit tests (CBOR, authenticator data, counter rule, flows against a pretend service, sign-up calls);
# 2. CrossCheckVectors writes registrations and sign-ins made by the reference, with a fake root made for this run,
#    into a temporary folder outside the repository;
# 3. cross_check.py feeds them to app_keys.py (default: integrations/authentik/app-keys/app_keys.py of this
#    checkout; on main before P82 and P173 are merged, pass --checker with a copy from their branch);
# 4. the temporary folder (and with it the fake root) is deleted.
#
# With Gradle on the PATH it uses Gradle. Without it, set KOTLIN_HOME (a Kotlin 2.2.10 compiler) and JUNIT_CP (the
# junit-4.13.2 and hamcrest-core-1.3 jars, joined with the platform's path separator).
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
python=${PYTHON:-python3}
command -v "$python" >/dev/null 2>&1 || python=python
vectors=$(mktemp -d "${TMPDIR:-/tmp}/appkey-vectors.XXXXXX")
trap 'rm -rf "$vectors"' EXIT INT TERM

if command -v gradle >/dev/null 2>&1; then
    gradle -q -p "$here" :core:test
    gradle -q -p "$here" :core:crossCheckVectors -PvectorsDir="$vectors"
else
    : "${KOTLIN_HOME:?no Gradle: set KOTLIN_HOME to a Kotlin 2.2.10 compiler}"
    : "${JUNIT_CP:?no Gradle: set JUNIT_CP to the junit 4.13.2 and hamcrest-core 1.3 jars}"
    out=$(mktemp -d "${TMPDIR:-/tmp}/appkey-build.XXXXXX")
    trap 'rm -rf "$vectors" "$out"' EXIT INT TERM
    sep=':'; case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) sep=';' ;; esac
    path() { case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*) cygpath -w "$1" ;; *) printf '%s' "$1" ;; esac; }
    kotlinc="$KOTLIN_HOME/bin/kotlinc"
    "$kotlinc" -Werror -jvm-target 17 "$here/core/src/main/kotlin" -d "$out/main"
    "$kotlinc" -Werror -jvm-target 17 -cp "$JUNIT_CP$sep$(path "$out/main")" -Xfriend-paths="$(path "$out/main")" \
        "$here/core/src/test/kotlin" -d "$out/test"
    cp="$JUNIT_CP$sep$(path "$out/main")$sep$(path "$out/test")$sep$(path "$KOTLIN_HOME/lib/kotlin-stdlib.jar")"
    tests=$(cd "$here/core/src/test/kotlin" && grep -rhoE '^class [A-Za-z]+Test\b' . | sed 's/^class /com.example.erp.appkey./')
    # shellcheck disable=SC2086
    java -cp "$cp" org.junit.runner.JUnitCore $tests
    java -cp "$cp" com.example.erp.appkey.CrossCheckVectors "$(path "$vectors")"
fi

PYTHONUTF8=1 "$python" "$here/crosscheck/cross_check.py" "$vectors/vectors.json" "$@"
