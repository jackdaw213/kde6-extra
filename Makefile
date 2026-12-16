# Gate for the whole repo. Each project keeps its own gate script; this runs all of them.
.PHONY: check

check:
	pomodoro/scripts/check.sh
	zmk-monitor/scripts/check.sh
