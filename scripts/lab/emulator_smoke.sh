#!/usr/bin/env bash
set -euo pipefail
# This is only for a disposable emulator on the hosted runner.
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]] || exit 2
[[ "${GITHUB_REPOSITORY:-}" == eric7h/Daiyu && "${GITHUB_REF:-}" == refs/heads/lab/isolated-dev ]] || exit 2
[[ "$(adb -e get-serialno)" =~ ^emulator-[0-9]+$ ]] || exit 2
[[ "$(adb -e shell getprop ro.kernel.qemu | tr -d '\r')" == 1 ]] || exit 2
id=app.daiyu.android.lab
adb -e install -t lab-out/Daiyu-Lab.apk
adb -e shell am start -W -n "$id/app.daiyu.android.MainActivity" | tee "$RUNNER_TEMP/launch-lab.txt"
grep -q '^Status: ok' "$RUNNER_TEMP/launch-lab.txt"
first=$(adb -e shell pidof "$id" | tr -d '\r')
[[ "$first" =~ ^[0-9]+$ ]]
sleep 5
[[ "$(adb -e shell pidof "$id" | tr -d '\r')" == "$first" ]]
