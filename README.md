# scrawl

I write my study notes by hand on an iPad. scrawl turns them into digital notes in Obsidian, the ones I'd have made if I had the whole evening, and asks me about them the next day.

Hand in a PDF or photos on its page and watch it being read. What you get back isn't a copy, it's a cheat sheet you can use in the middle of a CTF.

## What's in a note

- **An index and tags.** Fifty pages become one short note per topic, and the index jumps right to a step. Search it by topic, tag or command.
- **Steps to try one by one:** what you want to know, the command in a box to copy, and what to look for in the output.
- **A few short reminders** from your own notes, only what you'd forget or mix up.
- **Explore next:** other ways to do the same job and related topics, each with a real page behind it.
- **News:** holes in that software that attackers use right now, and good articles, with dates and links.
- **Your mistakes**, like `r-w = 6`, with the right answer.
- **Links to your other notes** about the same thing.

Not how you like it? Write "more commands, fewer words" under a note, or run `scrawl style "..."`. It keeps to that from then on.

## Then it asks you

Five questions a day, from the day after, or right away with "Ask me about it". Answer with a pencil on the iPad, by typing, or in the terminal. What you get wrong is marked "Come back to this" in the note itself, listed in one place, and asked again tomorrow. What you get right comes back later and later, up to 80 days.

## How it stays accurate

- **It looks things up first:** the [tldr](https://github.com/tldr-pages/tldr) pages of your commands and your own older notes go to the AI together with your pages.
- **Commands** are only kept if the program exists and every option is in its manual, in [tldr](https://github.com/tldr-pages/tldr) or, for Windows, in Microsoft's docs. Each one links to its manual. Nothing is run.
- **Facts it adds** need a source. The AI has to quote the sentence that proves the fact, and scrawl checks that the sentence really is on that page, word for word. No quote, no fact. In two last trials with facts it had never seen, it kept 14 of 16 true ones and none of 16 false ones.
- **News** comes from [CISA's list](https://www.cisa.gov/known-exploited-vulnerabilities-catalog) and Hacker News. The AI can only pick from what's there.
- **A second AI checks** every line the first one wrote. What it can't confirm is left out, and the note says what that was.

It can still be wrong, so look twice before an exam.

## Any AI agent works

It uses Claude Code first (Opus writes the notes, Sonnet reads your pages and checks what Opus wrote), then Antigravity (Gemini), then [opencode](https://opencode.ai) with its free models, whichever you have. You don't need to pay for one. If one is at its limit, gets stuck or answers nonsense, the next one takes over. Before a model may read handwriting it has to pass a small eye test, because some say they can see and make it up.

```
export SCRAWL_AGENT="opencode; claude"                    # your own order
export SCRAWL_AGENT="some-agent --ask {prompt} {image}"   # any other command
```

I've tested all three. Six handwritten pages took about a minute with Claude and up to 7 minutes with the free ones.

## Use it

```
./scrawl.py setup https://github.com/you/you.github.io ~/my-obsidian-vault
ln -s "$PWD/scrawl.py" ~/.local/bin/scrawl
scrawl
```

`scrawl` turns the page on and gives you the link for the iPad. `scrawl off` turns it off.

It also looks at your GitHub page every minute, so a PDF, picture or Markdown file you upload there becomes a note too. `scrawl add FILE` takes a file from the computer, and `scrawl ask` puts the questions in the terminal.

It needs Python 3.10, git, ImageMagick, `pdftoppm` and `pdftotext`.

## Good to know

- Pictures of your handwriting are deleted from the computer as soon as the note is done. Only the text stays. scrawl also deletes its chats from Antigravity's and opencode's history on your computer.
- Your notes go to the AI you chose, and a few search words about the topic go to Hacker News, the Arch Wiki and Wikipedia to find links and sources. Notes on a GitHub page are public anyway.
- If you change a note yourself, it never writes over it. It only adds or removes the "Come back to this" line.
- Anyone on your Wi-Fi with the full link can read your notes and hand in new ones, so don't share it.
