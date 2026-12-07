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

  Scenario: The Cycle restarts each calendar day
    Given the Cycle counted three Breaks yesterday
    When a Work Block's Break starts today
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

  Feature extension: Working-hours gate for Auto-start (SPEC-004)

  Scenario: Auto-start fires inside Working hours
    Given the widget is idle and auto-start is on with a 5 minute window
    When the Presence window elapses at 10:00 local time
    Then a Work Block of the Default Preset starts

  Scenario: Auto-start does not fire outside Working hours
    Given the widget is idle and auto-start is on with a 5 minute window
    When the Presence window elapses at 08:00 local time
    Then no Work Block starts
    And the Presence window stays open

  Scenario: Presence accrued before 9:00 counts
    Given the widget is idle and auto-start is on with a 5 minute window
    When the session unlocks at 08:56 local time
    And the Presence window has elapsed by 09:00 local time
    Then a Work Block of the Default Preset starts at 09:00

  Scenario: The 17:00 edge is exclusive and defers to the next morning
    Given the widget is idle and auto-start is on with a 5 minute window
    When the Presence window elapses at 17:00 local time
    Then no Work Block starts
    When the window is still elapsed the next morning at 09:00 local time
    Then a Work Block of the Default Preset starts

  Scenario: A block started before 17:00 is not clipped
    Given the Presence window elapses at 16:59 local time
    Then the Work Block starts with its full work length
    And it is not cut short when 17:00 passes

  Scenario: The re-armed Disabled path respects Working hours
    Given I chose "Disable for now" and the session has since locked once
    When the Presence window elapses at 20:00 local time
    Then no Work Block starts
    When the window is still elapsed at 09:00 the next morning
    Then a Work Block of the Default Preset starts

  Scenario: The gate applies every day
    Given the widget is idle and auto-start is on
    When the Presence window elapses on a Saturday at 10:00 local time
    Then a Work Block of the Default Preset starts

  Scenario: Manual starts ignore the gate
    Given the widget is idle at any hour outside Working hours
    When I click a preset, Enable, Continue, Skip, or Delay
    Then the action works exactly as it does inside Working hours

# --- End-of-day stop (SPEC-005) ---

  Scenario: A Work Block that crosses 17:00 finishes, then the timer stops
    Given a 50 minute Work Block started at 16:30 local time
    When 17:00 passes
    Then the Work Block keeps running
    When the Work Block expires at 17:20
    Then no Break starts
    And the timer is idle
    And a notification says the timer stopped for the day

  Scenario: A Break that crosses 17:00 finishes, then the timer stops
    Given a Break running from 16:55 to 17:05
    When the Break finishes
    Then the timer is idle instead of waiting for Continue
    And the overlay is hidden
    And a notification says the timer stopped for the day

  Scenario: A Work Block ending exactly at 17:00 stops the day
    Given a 50 minute Work Block started at 16:10 local time
    When the Work Block expires at 17:00
    Then no Break starts and the timer is idle

  Scenario: A phase that ends before 17:00 behaves as usual
    Given a Break running from 15:50 to 16:00
    When the Break finishes
    Then the finished-break wait begins with Continue enabled

  Scenario: A block started by hand after 17:00 runs normally
    Given I start a Work Block by hand at 18:00 local time
    When it expires
    Then a Break starts
    And when the Break finishes the finished-break wait begins

  Scenario: A sleep across 17:00 settles on idle
    Given a 50 minute Work Block started at 16:00 local time
    And the session sleeps until 20:00
    When the machine wakes
    Then the Work Block's Break ran until 17:00 and the timer is idle
    And the overlay is hidden

  Scenario: Delaying a Break past 17:00 still stops at the end of the delay
    Given a Break running from 16:55 to 17:05
    When I Delay Break at 17:02
    Then work resumes, and when it expires no Break starts and the timer is idle

  Scenario: A restored phase with no recorded start keeps the old behavior
    Given a snapshot saved before the end-of-day rule existed
    When its Work Block expires after 17:00
    Then a Break starts as usual

  Scenario: A Paused Work Block resumed after 17:00 runs normally
    Given a Work Block started at 16:30 and paused by a Screen lock at 16:40
    When the session unlocks at 18:00
    Then the block resumes as a fresh phase and its Break starts at its end

  Scenario: Ending the day restarts the Cycle
    Given the Cycle has counted Breaks earlier in the day
    When the end-of-day stop sends the timer to idle
    Then the next day's first Break is the first of a fresh Cycle
