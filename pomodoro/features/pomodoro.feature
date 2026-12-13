Feature: Pomodoro panel widget
  Enforced work/rest cycles from a Plasma 6 panel widget.

  Background:
    Given the widget is enabled

  Scenario: Starting the default preset
    Given the widget is idle
    When I click a preset in the popup
    Then a Work Block of that preset's work length starts
    And the panel icon shows the remaining time

  Scenario: Work block expiry blows the screen
    Given a Work Block is running
    When the wall-clock deadline passes
    Then the Break overlay covers the entire screen
    And the break deadline is the expiry instant plus the preset's break length
    And all MPRIS media is paused
    And a chime plays

  Scenario: Continue is locked until the break ends
    Given the Break overlay is up
    Then the Continue button is disabled and grayed out
    When the break deadline passes
    Then the Continue button becomes enabled and stays enabled indefinitely

  Scenario: Taking a longer break naturally
    Given the break timer has finished and the overlay still waits
    When I press Continue at any later moment
    Then a fresh Work Block of the current preset starts immediately

  Scenario: Skipping a break in flow
    Given the Break overlay is up and the break timer is still running
    When I press Skip and confirm
    Then the overlay closes and a fresh Work Block starts immediately
    And the cycle advances as if the break had run fully

  Scenario: Delaying a break
    Given the Break overlay is up
    When I press "Delay break 5 minutes"
    Then the overlay closes, the break is not counted, and work resumes with the deadline extended 5 minutes
    And pressing it again extends by 5 more minutes

  Scenario: Cutting a delayed period short
    Given a Delay Break is active with time remaining
    When I choose "Start break now" in the panel popup
    Then the pending break starts immediately

  Scenario: Large break on cadence
    Given the cycle counts every Work Block whose break actually started
    When the 4th Work Block's break starts
    Then it is a Large Break
    And its length is the preset's explicit large-break value if set
    And otherwise derived: break ≤6 min gives 20, 7–12 gives 30, ≥13 gives 40

  Scenario: The Cycle restarts each Work Day (SPEC-008: at 06:00)
    Given the Cycle counted three Breaks in yesterday's Work Day
    When a Work Block's Break starts after 06:00 today
    Then it is the first Break of a fresh Cycle
    And it is never a Large Break

  Scenario: Skipped break keeps cadence honest
    Given a work block whose break was skipped
    When the next work block completes
    Then the cycle has advanced by two

  Scenario: Disable for a meeting
    Given any state
    When I choose "Disable for now"
    Then all timing, overlay, and media-pause behavior is suspended
    And the Desk Clock keeps running
    And re-enabling starts a fresh Work Block of the Default Preset

  Scenario: Reboot mid-phase
    Given a Work Block or Break with a wall-clock deadline was running
    When the session restarts before that deadline
    Then the phase resumes with its original deadline intact

  Scenario: Deadline long past at restore
    Given a Work Block deadline passed while the session was away
    When the machine ticks after restart
    Then the break deadline is anchored to the original expiry instant, not the restart time

  # Superseded (removed with the Custom row in the card overhaul): the Custom
  # one-off editor is gone — user presets cover arbitrary (work, break) pairs,
  # and the machine still starts any preset payload (restored snapshots).

  # Superseded by SPEC-006: exactly three presets, all editable; no add or delete.

  Feature extension: presets, Desk Clock and chime (SPEC-006)

  Scenario: Three presets in one row
    Given the widget is idle
    When I open the popup
    Then the three presets appear in one row: 55/5, 25/5 and 45/15
    And the Default Preset carries the star

  Scenario: Clicking a preset starts it
    Given the widget is idle
    When I click a preset in the row
    Then a Work Block of that preset's work length starts immediately

  Scenario: Default preset is chosen, not positional
    Given the popup card is open
    When I set the Default Preset marker on any of the three presets
    Then that preset is starred
    And re-enabling after "Disable for now" starts that preset

  Scenario: Editing the three presets
    Given the popup card is open
    When I change a preset's Work, Break or Large minutes in the settings page
    Then the change is immediate and the row reflects it
    And no control adds or deletes a preset

  Scenario: Preset labels derive from the minutes
    Given the popup card is open
    When I set a preset to 40 work minutes and 6 break minutes
    Then it is labeled "40/6" in the row and the star picker
    And no control offers a custom preset name

  Scenario: A garbage stored preset is re-seeded
    Given the stored preset at slot 3 is not a valid preset
    When the widget loads
    Then slot 3 shows its seed, 45/15

  Scenario: Per-preset Large break, 0 means automatic
    Given the popup card is open
    When I set a preset's Large break to 0
    Then its scheduled Large Break length is derived automatically: break ≤6 min gives 20, 7–12 gives 30, ≥13 gives 40
    When I set the preset's Large break to 45
    Then its scheduled Large Break lasts 45 minutes

  Scenario: No presets page in Configure
    Given I open the widget's Configure dialog
    Then there is no Presets page

  Scenario: The Desk Clock sits for 40 minutes, then asks to stand
    Given the Desk Clock is on with the default 40 minute sit period
    When 40 minutes pass while the computer is in use
    Then the overlay asks "Time to stand up"
    And a chime plays
    When I press "Done — I switched"
    Then the overlay goes away
    And the Desk Clock starts a 20 minute stand period

  Scenario: The Desk Clock asks to sit down after standing
    Given the Desk Clock is standing
    When its stand period ends
    Then the overlay asks "Time to sit down"
    And the overlay says "Change your desk height."

  Scenario: The Desk Clock runs while Disabled or Idle
    Given the widget is disabled or idle
    When the computer is in use for 10 minutes
    Then the Desk Clock has counted those 10 minutes

  Scenario: The Desk Clock freezes during a Break and resumes after it
    Given the Desk Clock has 10 minutes left in its sit period
    When a Break runs and the finished-break wait follows
    Then the Desk Clock is frozen during both
    When I continue to work
    Then the Desk Clock resumes with 10 minutes left

  Scenario: A prompt due at the start of a Break shows after it
    Given the Desk prompt is due when a Break begins
    Then the Break overlay stays up
    When the Break ends and I continue to work
    Then the "Time to stand up" prompt appears

  Scenario: Pause desk clock for a meeting
    Given the Desk Clock has 15 minutes left in its sit period
    When I press "Pause desk clock" in the popup
    Then the popup shows "Desk clock paused"
    And the Pomodoro keeps running
    When I press "Resume desk clock" 30 minutes later
    Then the Desk Clock resumes with 15 minutes left

  Scenario: A lock resets the Desk Clock to sitting
    Given the Desk Clock is standing with 5 minutes left
    When the session locks and unlocks
    Then the Desk Clock starts a full 40 minute sit period

  Scenario: The panel never shows Desk Clock time
    Given the Desk Clock is running
    Then the panel icon shows only the Work Block time, or the idle icon

  Scenario: Switching the Desk Clock off
    Given the Desk Clock is on in the card
    When I switch it off
    Then no Desk Clock prompt ever appears
    And the popup shows no Desk Clock line

  Scenario: The Desk Clock restarts as sitting after a restart
    Given the Desk Clock is standing with 5 minutes left
    When plasmashell restarts
    Then the Desk Clock starts a fresh 40 minute sit period
    And a Desk Clock pause that was on before the restart is still on

  Scenario: Cycle caption counts within the Cycle
    Given four Breaks have started today with a Cycle length of 4
    When I open the popup
    Then the caption reads "Block 1 of 4"

  Scenario: Cycle caption during a Break
    Given the fourth Break of the day is running
    Then the caption reads "Break after block 4 of 4"

  Scenario: Pleasant short chime
    Given a Break starts or a Desk Clock prompt appears
    Then a bundled soft piano-style chime plays once, lasting roughly 2 to 3 seconds

  Feature extension: Presence-driven auto-start and lock-paused Work Blocks (SPEC-003)

  Scenario: Auto-start after the Presence window
    Given the widget is idle and auto-start is on with a 5 minute window
    When the session stays unlocked for 5 minutes
    Then a Work Block of the Default Preset starts
    And one desktop notification names the started preset
    And no chime plays

  Scenario: Presence window resets on lock
    Given the widget is idle and 3 minutes of the Presence window have elapsed
    When the session locks
    Then the Presence window is reset
    And no Work Block starts

  Scenario: Auto-start respects a manual Disable
    Given I chose "Disable for now" for a meeting
    When the session stays unlocked for 30 minutes
    Then no Work Block starts

  Scenario: Auto-start re-arms after a lock
    Given I chose "Disable for now" and the session has since locked once
    When the session stays unlocked for 5 minutes after that lock
    Then a Work Block of the Default Preset starts

  Scenario: Auto-start never interrupts timing
    Given a Work Block, a Break, or the finished-break wait is active
    When the session stays unlocked for longer than the Presence window
    Then no auto-start occurs

  Scenario: Auto-start uses the Default Preset
    Given auto-start is on and the star marks the 25/5 preset
    When the Presence window elapses
    Then a 25/5 Work Block starts

  Scenario: Missing star falls back
    Given auto-start is on and the star is missing or invalid
    When the Presence window elapses
    Then a 55/5 Work Block starts

  Scenario: Lock pauses the Work Block
    Given a Work Block with 20 minutes remaining
    When the session locks
    Then the Work Block remaining time freezes at 20 minutes
    And the Desk Clock resets to sitting

  Scenario: Unlock resumes the Work Block
    Given a Paused Work Block with 20 minutes remaining
    When the session unlocks 30 minutes later
    Then the Work Block resumes with 20 minutes remaining
    And the Desk Clock starts a full sit period

  Scenario: A delayed break survives the pause
    Given a delayed Work Block with a pending Break
    When the session locks and unlocks
    Then the pending Break is still pending

  Scenario: A Delay intent on a paused block extends the frozen time
    Given a paused Work Block with 4 minutes remaining and a pending Break
    When a Delay intent reaches it while it is paused
    Then the frozen remaining time becomes 9 minutes
    And unlocking resumes the Work Block with that longer remaining time

  Scenario: A lock at the work deadline does not pause a finished block
    Given a Work Block whose deadline has been reached
    When the session locks
    Then the Work Block does not pause
    And the Break starts at the original expiry on the next tick

  Scenario: A Desk Clock prompt due at the lock instant is dropped
    Given a Work Block whose Desk Clock period reaches zero as the session locks
    When the session unlocks
    Then no Desk Clock prompt appears
    And the Desk Clock starts a full sit period

  Scenario: A Break is never paused
    Given a Break with 8 minutes remaining
    When the session locks for 10 minutes
    Then the Break deadline is unchanged
    And after unlock the overlay waits with Continue enabled

  Scenario: A Paused Work Block survives a restart
    Given a Paused Work Block with 12 minutes remaining
    When plasmashell restarts
    Then the Work Block is still paused with 12 minutes remaining
    When the session unlocks
    Then the Work Block resumes with 12 minutes remaining

  Scenario: Auto-start can be switched off
    Given the auto-start switch is off in the card
    When the session stays unlocked for an hour
    Then no Work Block starts

  Scenario: Auto-start minutes stay in range
    Given the auto-start delay is edited in the card
    When the value is outside 1 to 60
    Then the stored value stays within 1 to 60

  Scenario: Lock source unavailable
    Given the lock state cannot be read
    Then auto-start and Work Block pause are off
    And manual start, continue, skip, disable, and enable still work
    And a Work Block already paused stays frozen until Disable and Enable

  Scenario: The lock source recovers
    Given a temporary lock-source outage cleared the Presence window
    When the source returns while the session stays unlocked
    Then a fresh Presence window opens
    And after the window Auto-start can fire again

  Feature extension: Working-hours gate for Auto-start (SPEC-004, amended by SPEC-007, SPEC-008 and SPEC-009)

  Scenario: Auto-start fires inside Working hours
    Given the widget is idle and auto-start is on with a 5 minute window
    When the Presence window elapses at 10:00 local time
    Then a Work Block of the Default Preset starts

  Scenario: Auto-start does not fire before 06:00
    Given the widget is idle and auto-start is on with a 5 minute window
    When the Presence window elapses at 05:59 local time
    Then no Work Block starts
    And the Presence window stays open

  Scenario: Presence accrued before 06:00 counts
    Given the widget is idle and auto-start is on with a 5 minute window
    When the session unlocks at 05:58 local time
    And the Presence window has elapsed by 06:03 local time
    Then a Work Block of the Default Preset starts at 06:03

  Scenario: The Working hours have no evening end
    Given the widget is idle and auto-start is on with a 5 minute window
    When the Presence window elapses at 17:00 local time
    Then a Work Block of the Default Preset starts

  Scenario: A block started late in the day is not clipped
    Given the Presence window elapses at 16:59 local time
    Then the Work Block starts with its full work length
    And it is not cut short by the hour

  Scenario: The re-armed Disabled path respects 06:00
    Given I chose "Disable for now" and the session has since locked once
    When the Presence window elapses at 05:30 local time
    Then no Work Block starts
    When the window is still elapsed at 06:00 local time
    Then a Work Block of the Default Preset starts

  Scenario: The gate applies every day
    Given the widget is idle and auto-start is on
    When the Presence window elapses on a Saturday at 10:00 local time
    Then a Work Block of the Default Preset starts

  Scenario: Auto-start stops for the day once the Work target is reached
    Given the day's Work Minutes have reached 8 hours
    When the Presence window elapses at 10:00 local time
    Then no Work Block starts
    And the Presence window stays open

  Scenario: Manual starts ignore the gate
    Given the widget is idle at any hour, before 06:00 or after the Work target
    When I click a preset, Enable, Continue, Skip, or Delay
    Then the action works exactly as it does inside Working hours

# --- End-of-day stop (SPEC-005, judged by the Work target under SPEC-007, immediate under SPEC-009) ---

  Scenario: The Work Block in which the target is reached stops at once
    Given a 50 minute Work Block started at 09:00 local time with the day's Work Minutes at 7 hours 59 minutes
    When the target is reached at 09:01
    Then on the next tick the Work Block stops, long before its 09:50 end
    And no Break starts
    And the timer is idle
    And a notification says "8 hours done — Pomodoro stopped."

  Scenario: A Work Block that reaches the target in its last second ends the day
    Given a 50 minute Work Block whose Work Minutes reach 8 hours in its final second
    When the Work Block expires
    Then no Break starts and the timer is idle

  Scenario: A Work Block that never reaches the target breaks as usual
    Given a Work Block with 7 hours 30 minutes of Work Minutes counted that day
    When the Work Block expires without reaching 8 hours
    Then a Break starts and the Cycle advances

  Scenario: A Break in which the target is reached ends the day
    Given a Break that began at the instant the Work Block expired, with the target reached at that instant
    When the Break finishes
    Then the timer is idle instead of waiting for Continue
    And the overlay is hidden

  Scenario: Start break now inside the target block ends the day
    Given the target was reached in the running Work Block
    When I choose "Start break now"
    Then the timer is idle and a notification says the day is done

  Scenario: Start break now before the target is an ordinary break
    Given the target has not been reached in the running Work Block
    When I choose "Start break now"
    Then a Break starts as usual

  Scenario: A block started by hand after the day ended runs normally
    Given the timer stopped for the day after the target was reached
    When I start a Work Block by hand at 17:30 local time
    And it expires at 18:20
    Then a Break starts
    And when the Break finishes the finished-break wait begins

  Scenario: A Paused Work Block that reached the target before the lock ends the day on resume
    Given a Work Block in which the target was reached at 09:11, locked at 09:20 with 30 minutes left
    When the session unlocks at 10:00
    Then the block resumes with its original start
    And on the next tick the timer is idle and no Break starts

  Scenario: A paused Work Block that reached the target does not stop while it is paused
    Given a Work Block in which the target was reached at 09:11, locked at 09:20 with 30 minutes left
    When ticks come at 09:30 while the screen stays locked
    Then the Work Block stays paused with 30 minutes left
    And no notification is sent

  Scenario: A sleep across the target settles on idle
    Given a Work Block in which the target was reached expires while the session sleeps
    When the machine wakes at 12:00
    Then no Break starts and the timer is idle

  Scenario: Delaying a Break in which the target was reached keeps the day's end
    Given a Break in which the target was reached, which began at the Work Block's expiry
    When I Delay Break
    Then work resumes and on its first tick no Break starts and the timer is idle

  Scenario: A restored phase with no recorded start keeps the old behavior
    Given a snapshot saved before the end-of-day rule existed
    When its Work Block expires after the Work target was reached
    Then a Break starts as usual

  Scenario: The next day's first block is not the day's last
    Given the timer stopped for the day after the target was reached
    When the next Work Day begins at 06:00 and I start a Work Block at 09:00
    Then the day's Work Minutes start from zero and a Break starts when the block expires

  Scenario: Ending the day restarts the Cycle
    Given the Cycle has counted Breaks earlier in the day
    When the end-of-day stop sends the timer to idle
    Then the next day's first Break is the first of a fresh Cycle

# --- Work Minutes (SPEC-007) ---

  Feature extension: Work Minutes and the work-state file (SPEC-007)

  Scenario: Focused time in a Work App during a Work Block is a Work Minute
    Given a Work Block is running unpaused and the focused window is "konsole"
    When a minute passes
    Then the day's Work Minutes grow by one minute

  Scenario: Focused time in another app is not a Work Minute
    Given a Work Block is running and the focused window is "org.example.chat"
    When a minute passes
    Then the day's Work Minutes do not change

  Scenario: An app id matches by its last dotted part
    Given the Work apps list contains "zen"
    Then the focused app "app.zen_browser.zen" counts as a Work App

  Scenario: Breaks, the finished-break wait, Idle and Disabled never count
    Given the focused window is a Work App
    When the timer is in a Break, in the finished-break wait, Idle, or Disabled
    Then the day's Work Minutes do not change

  Scenario: A locked screen pauses the Work Block, which then stops counting
    Given a Work Block is running in a Work App
    When the screen locks
    Then the Work Block is paused and the day's Work Minutes do not change while it stays locked

  Scenario: A long gap credits at most two minutes
    Given the widget was suspended for an hour during a Work Block in a Work App
    When it wakes
    Then the day's Work Minutes grow by at most two minutes

  Scenario: The Work Minutes start from zero each Work Day, at 06:00
    Given yesterday's Work Minutes reached 8 hours
    When the first minute after 06:00 local time passes
    Then the Work Day's Work Minutes are counted from that minute only
    And the Work target is no longer reached

  Scenario: A restart never back-fills the downtime
    Given the widget was not running for an hour
    When it starts again during a Work Block in a Work App
    Then no Work Minutes are added for the hour it was off

  Scenario: The popup shows today's total against the target
    Given the day's Work Minutes are 5 hours 12 minutes
    When I open the popup
    Then the line reads "Worked today 5:12 / 8:00"

  Scenario: The Work apps list is edited on the settings page
    Given the settings page is open
    When I change the Work apps list and commit it
    Then the list is stored as typed, trimmed, and matched in lowercase

  Scenario: Missing focus detection is said plainly
    Given the focused-app detection is unavailable
    When I open the settings page
    Then the hint reads "Focused-app detection unavailable: no Work Minutes are counted."

  Scenario: The state file carries today's total
    Given the day's Work Minutes are 312.5 minutes on 2026-12-07
    When the total is written
    Then "~/.local/state/pomodoro/work-today.json" holds {"dayKey":"2026-12-07","workedMinutes":312.5,"updatedAt":...}
    And the file is replaced atomically

  Scenario: The state file is written at startup, every 30 seconds while accruing, on a Work Day change, and on reaching the target
    Given the widget is running
    Then the file is written after startup
    And it is written at most every 30 seconds while Work Minutes accrue
    And it is written again on a Work Day change at 06:00, even when nothing accrues, and when the Work target is reached

  Scenario: A total from another Work Day reads as zero
    Given the state file's dayKey is not the current Work Day's key
    When a reader takes today's total from it
    Then the total is zero

# --- Work Day starts at 06:00 (SPEC-008) ---

  Feature extension: Work Day starts at 06:00 and Auto-start starts the Desk Clock (SPEC-008)

  Scenario: The Work Day runs from 06:00 to 06:00
    Given it is 05:59 local time on 12 December
    Then the Work Day is the Work Day of 11 December
    When it becomes 06:00 local time on 12 December
    Then the Work Day is the Work Day of 12 December

  Scenario: Work at 01:00 counts for the previous Work Day
    Given a Work Block runs in a Work App at 01:00 local time on 12 December
    When a minute passes
    Then the minute counts toward the Work Day of 11 December
    And the popup shows that total until 06:00

  Scenario: A Work Block across 06:00 splits its minutes at 06:00
    Given a Work Block in a Work App runs from 05:50 to 06:20 local time
    Then only the minutes from 06:00 count toward the new Work Day
    And the minutes before 06:00 belong to the previous Work Day

  Scenario: A late wake-up after 06:00 shows zero at once
    Given the snapshot was saved at 22:00 with the Work target reached that Work Day
    When the widget starts again at 09:30 the next morning
    Then the popup reads "Worked today 0:00 / 8:00" before any Work Minute accrues
    And the Work target is not reached

  Scenario: The first tick after 06:00 rewrites the state file even when nothing accrues
    Given the widget is idle, locked, or disabled at 05:59 with yesterday's total in the state file
    When the first tick after 06:00 local time comes
    Then the state file holds the new dayKey and "workedMinutes":0
    And the snapshot is rewritten with the new Work Day

  Scenario: A Work target reached yesterday does not block Auto-start at 06:05
    Given the Work target was reached in yesterday's Work Day
    And the widget is idle and auto-start is on with a 5 minute window
    When the Presence window elapses at 06:05 local time
    Then a Work Block of the Default Preset starts

  Scenario: The Cycle restarts at 06:00, not at midnight
    Given the Cycle counted three Breaks in the Work Day of 11 December
    When a Break starts at 05:30 on 12 December
    Then it is the fourth Break of the Cycle and it is a Large Break
    When a Break starts at 06:10 on 12 December
    Then it is the first Break of a fresh Cycle

  Scenario: Auto-start after a meeting pause starts the Desk Clock
    Given I paused the Desk Clock for a meeting
    When Auto-start starts a Work Block
    Then the meeting pause ends
    And the Desk Clock runs from its frozen remainder
    And the popup no longer shows "Desk clock paused"

  Scenario: Auto-start keeps a Desk Clock that is switched off off
    Given the Desk Clock is switched off in the card
    When Auto-start starts a Work Block
    Then the Desk Clock stays off
    And no Desk Clock prompt ever appears

  Scenario: Auto-start keeps a due switch prompt
    Given a "Time to stand up" prompt is due
    When Auto-start starts a Work Block
    Then the prompt stays due until I acknowledge it

  Scenario: A manual start keeps the meeting pause
    Given I paused the Desk Clock for a meeting
    When I start a preset by hand
    Then the Desk Clock stays paused

# --- Sunday is a rest day (SPEC-009) ---

  Feature extension: Sunday is a rest day (SPEC-009)

  Scenario: The rest day runs from Sunday 06:00 to Monday 06:00
    Given it is Sunday at 06:00 local time
    Then the rest day has begun
    When it becomes Monday at 05:59 local time
    Then the rest day has not ended, because it is still Sunday's Work Day
    When it becomes Monday at 06:00 local time
    Then the rest day has ended

  Scenario: Auto-start does not fire on Sunday
    Given the widget is idle and auto-start is on with a 5 minute window
    When the Presence window elapses on Sunday at 10:00 local time
    Then no Work Block starts
    And the Presence window stays open

  Scenario: Auto-start fires at Monday 06:00 after a Sunday
    Given the Presence window opened on Sunday at 09:50 local time
    When the window is still elapsed at Monday 05:59 local time
    Then no Work Block starts
    When the window is still elapsed at Monday 06:00 local time
    Then a Work Block of the Default Preset starts

  Scenario: Auto-start still fires on Saturday
    Given the widget is idle and auto-start is on with a 5 minute window
    When the Presence window elapses on Saturday at 10:00 local time
    Then a Work Block of the Default Preset starts

  Scenario: A Work Block running into Sunday stops at 06:00
    Given a Work Block started on Saturday at 23:00 is running and not paused
    When the first tick of Sunday comes at 06:00 local time
    Then the timer is idle
    And no Break and no finished-break wait start
    And a notification says "Sunday — Pomodoro off."

  Scenario: A Break or the finished-break wait running into Sunday ends at once
    Given a Break started on Saturday at 23:55 is running, or the finished-break wait has begun
    When the first tick of Sunday comes at 06:00 local time
    Then the timer is idle
    And the overlay is hidden

  Scenario: A paused Work Block from Saturday is stopped on Sunday
    Given a Work Block started on Saturday is paused by a screen lock
    When the first tick of Sunday comes at 06:00 local time
    Then the pause ends and the timer is idle

  Scenario: An idle timer records the rest day without a notice
    Given the timer is idle on Sunday
    When the first tick of Sunday comes
    Then no notification is sent
    And the rest day is recorded so that it is handled once

  Scenario: Disabled stays disabled on Sunday
    Given the timer is disabled for a meeting
    When the rest day begins
    Then the timer stays disabled
    And no notification is sent

  Scenario: A block started by hand on Sunday runs normally
    Given the rest day has begun
    When I start a preset by hand at 10:00 on Sunday
    Then the Work Block runs and its Break starts when it expires

  Scenario: A restart on Sunday does not stop a block started by hand
    Given the rest day was recorded and I started a Work Block by hand on Sunday
    When the widget starts again on Sunday
    Then the Work Block keeps running

  Scenario: The Desk Clock is not changed by the rest day
    Given the Desk Clock is running
    When the rest day begins
    Then the Desk Clock keeps running
