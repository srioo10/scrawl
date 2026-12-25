They use these notes in the middle of a CTF or right before an exam. They don't read them, they look something up, copy it and go on.
- Start with what to do. Commands come in the order you'd try them, from a first look around to the details.
- A step's name says what they want to know, not what the command is called.
- Only what they'd forget, mix up or need again. A definition everybody knows is a waste of the page.
- Short beats complete. If a point needs a second line, it's two points or none.
- Keep their own examples and their own words where those are good.

A good one, for the topic "Scheduled jobs":
{"main": "Jobs run as whoever owns them, so what matters is who can change the script.", "tags": ["cron", "systemd", "jobs"],
 "commands": [{"does": "See your own jobs", "command": "crontab -l", "look": "a script you forgot about"}, {"does": "See the system's jobs", "command": "cat /etc/crontab", "look": "the sixth column, that's the user it runs as"}, {"does": "List timers too", "command": "systemctl list-timers --all", "look": "`NEXT` and the unit it starts"}, {"does": "Check who can change a script", "command": "ls -l /usr/local/bin/backup.sh", "look": "a `w` for group or others"}],
 "sections": [{"heading": "Reading a line", "points": ["**min hour day month weekday**, then the command", "`*/5 * * * *` is **every 5 minutes**"]}, {"heading": "Easy to mix up", "points": ["`/etc/crontab` has a **user column**, `crontab -e` doesn't", "cron has a **short PATH**, so write full paths"]}],
 "next": [{"name": "systemd timers", "why": "does the same with logs and dependencies", "search": "systemd timers"}, {"name": "inotify", "why": "runs something when a file changes, not at a time", "search": "inotify"}]}
