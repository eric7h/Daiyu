#!/usr/bin/env bash
set -euo pipefail
# This is only for a disposable emulator on the hosted runner.
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]] || exit 2
[[ "${GITHUB_REPOSITORY:-}" == eric7h/Daiyu && "${GITHUB_REF:-}" == refs/heads/lab/isolated-dev ]] || exit 2
[[ "$(adb -e get-serialno)" =~ ^emulator-[0-9]+$ ]] || exit 2
[[ "$(adb -e shell getprop ro.kernel.qemu | tr -d '\r')" == 1 || "$(adb -e shell getprop ro.boot.qemu | tr -d '\r')" == 1 ]] || exit 2
[[ "$(adb -e shell getprop ro.build.version.sdk | tr -d '\r')" == 34 ]] || exit 2
id=app.daiyu.android.lab
function describe_lab_failure() {
    adb -e logcat -b crash -d -t 100 || true
    adb -e logcat -b events -d | grep -F "$id" | tail -25 || true
    adb -e shell dumpsys activity activities | grep -E 'topResumedActivity|mResumedActivity|app.daiyu.android.lab' | head -20 || true
}
trap describe_lab_failure ERR
adb -e install -t lab-out/Daiyu-Lab.apk
# Let first-boot package scans finish before measuring a foreground transition.
sleep 8
adb -e shell am start -W -a android.intent.action.MAIN -c android.intent.category.LAUNCHER -p "$id" | tee "$RUNNER_TEMP/launch-lab.txt"
grep -q '^Status: ok' "$RUNNER_TEMP/launch-lab.txt"
first=$(adb -e shell pidof "$id" | tr -d '\r')
[[ "$first" =~ ^[0-9]+$ ]]
sleep 5
[[ "$(adb -e shell pidof "$id" | tr -d '\r')" == "$first" ]]
adb -e shell dumpsys activity activities | grep -E '(topResumedActivity|mResumedActivity).*app\.daiyu\.android\.lab/'
adb -e shell dumpsys meminfo "$first" | grep -F 'TOTAL PSS:'
