# scrawl

**Notes that fight back.** You write by hand on the iPad. scrawl turns the pages into Obsidian notes you can search, then asks you five questions a day about them, and you answer with the Pencil.

```
$ ./scrawl.py read ~/Desktop/ipadss/Linux.pdf
$ ./scrawl.py serve
5 questions today. Open this on the iPad: http://192.168.1.13:8321/.../
```

## What you get

- **One note per notebook.** Commands become code blocks, tables stay tables, red boxes become callouts, your handwritten page sits folded under each part.
- **Clean flowcharts from rough ones.** Boxes and arrows become a flowchart, dead ends you crossed out stay in as "no: ...". Anything with a question mark becomes a to-do.
- **Links to what you already know.** Under every page come the sections of your other notes that go deeper, like the writeup where you used the same trick.
- **A list of what's worth checking.** Things on your pages that look wrong, like `r-w = 6`. A second model checks the first one's claims, but it can still be wrong.
- **Five questions a day.** After you answer, the sheet flips over and shows your own page next to the mark. Right answers come back after 1, 3, 7, 16, 35 and 80 days. Wrong ones come back tomorrow.

## Good to know

- Pages and answers are sent to Claude to be read, through your own Claude Code. Nothing else leaves the laptop.
- The iPad has to be on the same Wi-Fi. Anyone with the full link can open the questions, so don't share it.
- It reads the files you name, and while it's serving, every PDF or picture you put in `~/Desktop/ipadss/scrawl`. Nothing else.
- If you change a note yourself, it never writes over it.
- Needs Python 3.10, `pdftoppm` and Claude Code.
