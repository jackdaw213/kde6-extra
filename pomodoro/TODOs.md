# TODOs

Live checks on a Plasma 6 session. The gate (`scripts/check.sh`) cannot run these.

1. Install: `kpackagetool6 -t Plasma/Applet -i ~/GitHub/kde6-extra/pomodoro/plasmoid`, then add the widget to a panel. The packaging is verified with a redirected data home only.
2. Overlay attach: set one preset to a short Work length (for example 1 minute). Start it. The fullscreen overlay must cover the panel and stay above a true-fullscreen application. If the overlay is a plain window, check the `console.warn` output in `journalctl --user` and ADR-0002.
3. MPRIS: with Spotify or Firefox playing, a Break must pause the media. The media must never resume by itself.
4. Chime: the bundled `.ogg` must play through QtMultimedia at Break start and at a Desk Clock prompt.
5. Reboot mid-break: the overlay must show again after the session restarts.
6. Card settings: the three preset editors round-trip (Work, Break and Large spin boxes; the star moves to another preset). The Desk Clock switch and its sit and stand spin boxes round-trip.
7. Auto-start: while idle, with Auto-start on and a 5-minute window, the Default Preset starts after 5 unlocked minutes. One "Pomodoro started" notification appears, and no chime plays. Check `journalctl --user` for a "screen saver unavailable" warning. If it appears, the logind fallback must still pause and start the timer.
8. Lock pause: lock the screen during a Work Block. The panel `mm:ss` freezes. Unlock: the block resumes from the same remaining time. Lock during a Break: the Break keeps counting. After unlock, the overlay waits with Continue enabled.
9. Meeting mode: choose Disable for now and stay unlocked past the window. Nothing starts. Lock once, unlock, and wait 5 minutes: the Default Preset starts.
10. Restart while paused: lock during a Work Block, restart plasmashell, and unlock. The block stays paused at the same remaining time, then resumes.
11. Auto-start row: the switch, the 1 to 60 minute spin box and the hint render inside the card. When the lock source is unavailable, the switch is inert and the hint says why. Delay and Start break now are disabled while a block is paused.
12. Popup fit: the main page and the settings page both fit without clipping. On a short host, the card scrolls to the bottom controls, and a page switch resets the scroll to the top.
13. Work Minutes: during a Work Block, focus a Work App. `~/.local/state/pomodoro/work-today.json` updates within 30 seconds. The browser bridge reads the file.
