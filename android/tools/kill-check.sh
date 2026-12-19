#!/bin/sh
# Runs on the CI emulator after the device tests: switches the guard on, kills the app's
# process the way a phone's memory or battery manager does, and checks that the guard came
# back, ran in the foreground, logged why it was killed, and that the background check runs.
P=app.xclude
C=$P/app.xclude.guard.GuardService
# The test run ends with a force stop, which switches the guard off. Start from a clean state.
sleep 5
adb shell am force-stop $P
sleep 3
adb shell settings put secure enabled_accessibility_services null
sleep 2
adb shell settings put secure enabled_accessibility_services $C
adb shell settings put secure accessibility_enabled 1
for i in $(seq 1 30); do adb shell pidof $P >/dev/null 2>&1 && break; sleep 1; done
sleep 8
echo "--- services before"; adb shell dumpsys activity services $P | grep -E "ServiceRecord|isForeground|foregroundId|foregroundServiceType" | head -20
adb shell dumpsys activity services $P | grep -q "isForeground=true" && fg=yes || fg=no
echo "--- accessibility"; adb shell dumpsys accessibility | grep -iE "Bound services|Crashed services|Binding services" | head
pid=$(adb shell pidof $P | tr -d '\r')
echo "pid before: $pid"
adb shell run-as $P kill -9 "$pid"
for i in $(seq 1 30); do sleep 1; n=$(adb shell pidof $P | tr -d '\r'); [ -n "$n" ] && [ "$n" != "$pid" ] && break; done
sleep 8
newpid=$(adb shell pidof $P | tr -d '\r')
echo "pid after: $newpid"
echo "--- accessibility after"; adb shell dumpsys accessibility | grep -iE "Bound services|Crashed services|Binding services" | head
adb shell cmd jobscheduler run -f $P 7201
sleep 30
echo "--- diagnostics.txt"; adb shell run-as $P cat files/diagnostics.txt | tee diag.txt
echo "--- prefs"; adb shell run-as $P cat shared_prefs/diag.xml | tee prefs.txt
ok=1
[ "$fg" = yes ] || { echo "::error::guard wasn't in the foreground"; ok=0; }
[ -n "$newpid" ] && [ "$newpid" != "$pid" ] || { echo "::error::guard didn't come back after the kill"; ok=0; }
[ "$(grep -c 'guard started' diag.txt)" -ge 2 ] || { echo "::error::guard didn't start again"; ok=0; }
grep -q "previous run ended: .*killed (signal 9)" diag.txt || { echo "::error::exit reason not logged"; ok=0; }
grep -q watchdogAt prefs.txt || { echo "::error::background check didn't run"; ok=0; }
[ $ok = 1 ] && echo ok > kill-passed
