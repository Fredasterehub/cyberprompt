---
name: cyberprompt
description: Tunes a brief for the AI model that will receive it, and controls CYBERPROMPT, the forge that repairs prompts a person types. Use when a substantial task brief for another agent or model (Claude, GPT or Gemini) should be tuned before it is sent, and when the user says "cyberprompt on/off", asks for its status, log or guidance, or reports it misbehaving.
---

# CYBERPROMPT

Every command below is `python3 <plugin root>/bin/cyberprompt …`. The plugin root is two folders above this file. If `cyberprompt` is on PATH, use that.

## Tune a brief before you send it

```sh
cyberprompt forge --for gpt-6.2-sol < brief.md > forged.md
```

- Name the model that will READ the brief: `opus`, `claude-sonnet-5-6`, `gpt-6.3-astra`, `gemini-4-neon`.
- Stdout is the forged brief and nothing else. Stderr says what was removed and why. Read those lines before sending.
- It usually takes 5 to 10 seconds, at most 3 minutes. If forging fails, stdout is your original brief, byte for byte, and stderr says UNCHANGED.
- The receiver sees only the forged brief. Compare it with yours before sending: the checks catch lost specifics, not changed meaning. Add `--strict` to get exit code 3 instead.
- Worth it for a real task brief. Skip it for one-line messages, status reports and answers.
- Write the brief completely first. The forge shapes what you wrote; it cannot supply a missing goal, path or limit.

To write for a model yourself, read its current guidance: `cyberprompt guidance show gpt-6.2-sol`.

## Automatic forging of typed prompts

Only what a person types in an interactive window is forged. Left untouched: messages from other agents (Herdr, teammates, notifications), subagents, headless runs, scheduled prompts, a first task given on the command line at launch (it carries no sign of who wrote it), and anything with no terminal behind it.

| The user wants | Run |
|---|---|
| On or off everywhere | `cyberprompt on` / `cyberprompt off` |
| On or off in one CLI | `cyberprompt on codex` (or `claude`, `agy`) |
| Status, engines, guidance dates | `cyberprompt status` |
| Recent rewrites, with what was asked and dropped | `cyberprompt log 3` |
| Watch rewrites live in a side pane (agy's terminal does not display them) | `cyberprompt log --follow` |
| Why a prompt was left alone | `cyberprompt log 10 --skips` |
| The daemon, their level, XP, shards or the story | `cyberprompt lore`, `cyberprompt lore 3`, `cyberprompt lore story`. Show the output as it is. Never reveal a shard they haven't recovered unless they ask for spoilers (`cyberprompt lore all`). |
| Fresh guidance now | `cyberprompt guidance refresh` |
| One prompt as typed | start or end that prompt with `skipit` |

Changes apply to the next prompt, no restart. In Codex the hook also has to be trusted once, in `/hooks`.

After a bad rewrite: Esc, then Esc twice, restore the conversation, resend with `skipit`. Pressing Esc alone leaves the advisory in the conversation.

## Settings

`~/.cyberprompt/config` holds optional `KEY=value` lines:

| Key | Default | Meaning |
|---|---|---|
| `ENGINE` | `auto` | Forge model as `cli/model/effort`, such as `claude/claude-sonnet-5-6/medium`. `auto` tries Sonnet 5.6, then the current CLI's own family. So prompts typed in Codex or agy go to Anthropic too, unless you set the line below. |
| `ENGINE_CLAUDE`, `ENGINE_CODEX`, `ENGINE_AGY` | | The same, for one CLI. `ENGINE_CODEX=codex` keeps Codex prompts at OpenAI. |
| `MIN_CHARS` | `40` | Shorter prompts are left alone |
| `TIMEOUT` | `60` | Seconds before the original is used (keep under 80); a brief gets three times as long |
| `HISTORY_TURNS` | `4` | Recent prompts shown to the forge to resolve "it" and "that"; `0` for none |
| `GUIDANCE_DAYS` | `7` | How often official docs are checked; `0` for never |
| `LORE` | `on` | WORDRUNNER.EXE. `quiet` keeps only its first line, the plain fact; `off` removes it |

`log.jsonl` in the same folder keeps full prompts, readable only by the user. The full story, spoilers included, is in `references/lore.md`.
