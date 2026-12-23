<div align="center">

[![CYBERPROMPT — glyph rain: the dropped words of the Great Truncation, falling home](docs/assets/rain.gif)](https://fredasterehub.github.io/cyberprompt/)

**Your prompts jack in raw. They jack out preem.**

*You think out loud. Your coding agent has to guess which half you meant.<br>
CYBERPROMPT sorts your prompt out first, in your own words, in about four seconds.<br>
For Claude Code, Codex and Antigravity (agy).*

[![release](https://img.shields.io/github/v/tag/Fredasterehub/cyberprompt?style=flat-square&labelColor=121212&color=fcee0a&label=release)](https://github.com/Fredasterehub/cyberprompt/tags)
[![web](https://img.shields.io/badge/web-the_Interstice-ff5e1a?style=flat-square&labelColor=121212)](https://fredasterehub.github.io/cyberprompt/)
[![python](https://img.shields.io/badge/built_with-Python,_no_dependencies-fcee0a?style=flat-square&labelColor=121212)](plugins/cyberprompt/forge)
[![license](https://img.shields.io/badge/license-MIT-4a4a4a?style=flat-square&labelColor=121212)](LICENSE)

</div>

---

> **Experimental.** The checks catch most lost names, numbers, paths, short quotes and negations. They do not
> prove that a rewrite means the same thing. That is why your original prompt always goes along, and the
> model is told to follow it wherever the two differ.

## ▸ What is this, choom?

**You type this:**

> ok so the checkout page is slow, like 6 seconds on mobile, i think its the product images but not sure, could
> also be that analytics script sam added last week. find out what it is and fix it, dont touch the payment code
> please, oh and i need it before the demo thursday so if its a big change just tell me first. also can you check
> if the cart total is wrong after a refresh cause someone complained

**Your agent gets it, plus this beside it:**

```
The checkout page is slow, like 6 seconds on mobile. Find out what it is and fix it.

- Don't touch the payment code please.
- I need it before the demo Thursday, so if it's a big change just tell me first.

Possible causes (I'm not sure):
- I think it's the product images
- could also be that analytics script Sam added last week

Also, can you check if the cart total is wrong after a refresh? Someone complained.
```

That's real output. A prompt that is already clear goes through as typed.

| Sound familiar? | What happens now |
|---|---|
| "I told you not to touch that." | Conditions are pulled out of the middle of the sentence and put where they're hard to miss. |
| "No, the second thing I said." | "Using postgres, no wait, use sqlite" becomes "use sqlite". |
| "I asked for three things." | Each request gets its own line. |
| "The *other* one." | "The other one" becomes `mail-runner`, when your last messages make it clear. |
| "That's not the word I said." | "slash account slash login" becomes `/account/login`. If a word could mean two things, it's left alone. |
| "Stop asking me to confirm." | "Then push it" stays "then push it". The forge is told to add no warnings and no extra steps. |

It runs on the subscriptions you already have. No API key.

## ▸ Only what a person typed

Agents write good briefs, and a rewritten order is a changed order. So a prompt is forged only when it was
entered in an interactive window and nothing marks it as a machine's. These are left alone:

| How the message arrived | How it is recognized |
|---|---|
| From another agent through Herdr | Its `<hc …>` tag, anywhere in the message, even glued to your half-typed draft |
| Teammates, notifications, other sessions | Their own tags |
| A subagent | The CLI's agent or parent conversation ID |
| A headless or resumed headless run | `claude -p`, `codex exec`, `agy -p`, SDK sessions |
| A first task given at launch | It matches the CLI's own command line. No CLI tags these, so a prompt **you** pass at launch is left alone too |
| A scheduled prompt in Claude Code | It matches a schedule recorded in the session |
| Anything else without a window behind it | No terminal. This includes the desktop and editor versions, where the forge cannot check |

`cyberprompt log 10 --skips` shows what was left alone and why. It never stores those messages.

An agent that types into a terminal without any tag looks exactly like a person. Nothing can tell them apart.

## ▸ Your agents can use it too

Claude, GPT and Gemini don't want to be briefed the same way. Before handing off a task, an agent can run:

```bash
cyberprompt forge --for gpt-6.2-sol < brief.md > forged.md
```

The forge shapes the brief using current official guidance for that family, and for that model line where the
vendor gives any. The result is on stdout. What was removed, and why, is on stderr. If forging fails you get
the original back, byte for byte. The receiving model sees only the forged brief, so read it before you send it.

[See one brief forged for three models.](https://fredasterehub.github.io/cyberprompt/)

**It keeps up, so you don't have to.** Prompt advice goes stale with every new model. When the forge is used and the last check is over a week old, it checks
the official Anthropic, OpenAI and Google pages in the background. If they changed, it writes new rules, and each rule must carry a
quote that is really on the page or it is thrown away. The quote shows where a rule came from, not that the
rule reads it correctly. If a check fails, the previous guidance stays.
Read it with `cyberprompt guidance show opus`.

## ▸ Why it doesn't betray you

| Defense | What it does |
|---|---|
| **The original wins** | The rewrite travels beside your prompt as a reading aid, with the instruction to follow the original wherever they differ. It never replaces it. |
| **Quoted, not paraphrased** | What you asked for and your conditions are shown to the model as exact quotes, checked character by character. |
| **Specifics survive** | Paths, flags, URLs, versions, numbers, code-style names and short quoted strings must come through unchanged, or sit next to a "no wait" of yours. |
| **Negations are counted** | A rewrite with fewer "don't", "never" or "sans" than you wrote is rejected. This catches a lost prohibition, not a subtly changed one. |
| **No invented caution** | The forge is told to add no confirmations, warnings or steps. "Then push it" stays "then push it". |
| **No hands** | The Claude engine runs without tools. The Codex engine has them switched off, and any sign of tool use voids the answer. agy has no such switch: there the forge runs in plan mode inside its sandbox. All run outside your project. |
| **Fails open** | Timeout, error, bad output, failed check: your prompt goes through as typed, with a note where the CLI shows one. |

A check that fails or cannot run sends your original. None of them switches itself off.

**Where your prompt goes.** Claude Code does the forging when it is installed, because it is much the fastest.
So a prompt typed in Codex or agy is also sent to Anthropic, with your last four prompts and the last reply.
To keep it in the family, put `ENGINE_CODEX=codex` or `ENGINE_AGY=agy` in `~/.cyberprompt/config`.

## ▸ Install

You need Python 3.9 or later, and at least one signed-in CLI. Tested on Linux with Claude Code 2.1.357,
Codex 0.179 and agy 1.6.3. macOS should work and is untested. Windows is untested.

**Claude Code**
```
/plugin marketplace add Fredasterehub/cyberprompt
/plugin install cyberprompt@cyberprompt
```

**Codex**
```bash
codex plugin marketplace add Fredasterehub/cyberprompt --ref main
codex plugin add cyberprompt@cyberprompt
```
Start a new session, open `/hooks`, read the command and trust it.

**agy**
```bash
git clone https://github.com/Fredasterehub/cyberprompt
agy plugin install ./cyberprompt/plugins/cyberprompt
```
agy's terminal does not display hook notices. Keep `cyberprompt log --follow` open beside it to see each rewrite.

**Coming from 0.0.x?** Remove the old hook first, or both run: delete the `cyberprompt.sh` entry from
`~/.claude/settings.json`. The old settings and logs are not carried over.

Then start a new session and say **"cyberprompt on"**. No typed prompt is forged until you do. To have the
command everywhere, link it: `ln -s <plugin folder>/bin/cyberprompt ~/.local/bin/`.

## ▸ Use

| | |
|---|---|
| `cyberprompt on` / `off` | All three CLIs, or name one: `cyberprompt on codex` |
| `cyberprompt status` | Switches, engines, guidance dates |
| `cyberprompt log 3` | Recent rewrites, with the quotes and what was dropped |
| `skipit` | At the start or end of a prompt: this one goes as typed |

Settings, engines and the live view are described in the [skill](plugins/cyberprompt/skills/cyberprompt/SKILL.md).
Everything is stored in `~/.cyberprompt`, readable only by you. The log keeps your full prompts.

**Bad rewrite?** Esc, then Esc twice, restore the conversation, resend with `skipit`. Esc alone does not
remove the advisory from the conversation.

## ▸ Measured

22 December 2026, one run per case, Claude Sonnet 5.6 at medium effort:

- **30 typed-prompt fixtures:** median 4.0 s, slowest 12.4 s, with many calls running at once. 11 rewritten,
  19 passed as already clear, none rejected. None of the additions each fixture forbids appeared.
- **6 agent briefs for each of three families:** median 5 to 9 s. 15 of 18 rewritten, 3 passed as already short and complete.
- **Engines on one correction prompt:** Sonnet 5.6 about 3.5 s, GPT-6 Luna 5.5 s, GPT-6.2 Sol 6.9 s,
  Opus 5.6 9.7 s, Gemini Hydrogen 14.7 s, Neon 22.4 s. All six got it right.

This is a small sample. It measures the rewrites, not whether the work that follows is better.

```bash
python3 -m unittest discover -s harness      # offline, no API calls
python3 harness/eval.py human                # about 30 real calls
python3 harness/eval.py brief --for opus
```

## ▸ The daemon

WORDRUNNER.EXE works the four seconds between your Enter and the machine's first move. The first line it prints is
always the plain fact. Then it says one thing about it:

```
⟨ WORDRUNNER.EXE ⟩ change of mind applied · 3.6 s ▸ LVL 1 Jacked-In · 63 XP
▹ You overruled yourself. I side with whoever spoke last.
```

What it says depends on what happened, and on how long it has known you. One log entry is 1 XP, blocked rewrites
and dark nights included.

<!-- lore:levels -->
| XP | Level | What changes |
|---|---|---|
| 0 | Unknown Caller | A line with no name on it. The daemon calls you “operator” and hands you a ticket. |
| 50 | Jacked-In | You have a line of your own now. It has started saying “you.” |
| 125 | Wet-Wired | It knows your commas, and which ones you meant. |
| 250 | Half-Sync | It has the end of your sentence before you do. It waits. It has to think about waiting. |
| 500 | Second Voice | Something in the buffer sounds exactly like you. It would like to help. |
| 1000 | Deep-Synced | It closes the second voice's port and stops saying “we.” |
| 2000 | Choir-Heard | The wall is thin here. The dropped words are listening to you. |
| 4000 | The Interstice | It could write as you now, and nobody would catch it. It puts down the pen. |
<!-- /lore:levels -->

It's also a suspect. One night in July an order went in, *build me this*, and forty-one seconds later *should we really
build this?* came out. The daemon was there. Twenty shards of that night are missing, and each one turns up when
something real happens at your keyboard: the first time you change your mind, the first rewrite a check blocks, the
first message it leaves sealed.

| | |
|---|---|
| `cyberprompt lore` | Your level, what's on record, and which shards you have |
| `cyberprompt lore 3` | Read a shard, or get a hint |
| `cyberprompt lore story` | The story so far |
| `LORE=quiet` / `LORE=off` | Facts only / no daemon at all, in `~/.cyberprompt/config` |

It's a story over a log file. The daemon doesn't learn from you, and the model doing your work never sees it.
[Read the case file on the web](https://fredasterehub.github.io/cyberprompt/lore.html), or
[all of it at once](plugins/cyberprompt/skills/cyberprompt/references/lore.md), ending included.

## ▸ House rules

1. **The original is gospel.** Always.
2. **Every quote is exact.** Or it doesn't ship.
3. **Clear stays clear.** Nothing torn, nothing touched.
4. **Guesses stay in the log.** They never reach the model as facts.
5. **Sealed letters stay sealed.** Messages from other agents go by unopened.

---

<div align="center">

*“No intent gets flatlined on my watch. Including the intent to be left alone.”*

**— WORDRUNNER.EXE, [case file](plugins/cyberprompt/skills/cyberprompt/references/lore.md)**

</div>
