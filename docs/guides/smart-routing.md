# Smart Routing

Claude Code can hand parts of its work to agents (subagents), and without other instructions an agent runs on the same model as the conversation. With Opus in the conversation, even a file search runs on Opus. **Smart Routing** gives each of those tasks to the cheapest model that can do it well, and to a stronger one when the first could not complete it.

It is off until you turn it on, in the **Routing** tab.

## What it can and cannot do

- **It picks the model of the agents Claude starts.** A hook, which Claude Code supports for this, sets the model before the agent starts.
- **It does not change the model of the conversation.** No hook can (a [local session](#local-model) is a separate command). Pick it with `/model` or in [Settings](settings.md). A Claude Code *mod* can change it for each request, but every change throws away the prompt cache, so a long conversation is read again at full price: cc-profiles does not do it.
- **No agents, no saving.** A session where Claude does everything itself costs the same as before.
- It works with a Pro, Max or Team plan and needs no API key. It never reads sign-ins or tokens, and does not change Claude Code's own program.
- Forks always keep the conversation's model. Agents that name a model of their own (`model:` in their file), plugin agents, and a model you ask Claude for by name are left as they are.

The bottom of the tab lists what the installed version of Claude Code supports.

## Turn it on

1. Open **Routing**. **Global** holds the settings every profile follows.
2. Turn on **Smart Routing**, pick a mode, and **Save changes**. A confirmation says what is added and to which profiles.
3. Restart the open Claude Code sessions.

To change one profile only, pick it at the top and click **Use its own settings**. **Follow the global settings** goes back.

What cc-profiles adds to a profile where routing is on:

- five hooks in `settings.json`, next to yours, which run `cc-profiles route-hook`;
- three agents: `cc-simple`, `cc-standard` and `cc-complex`. If you have an agent with one of these names, cc-profiles stops and asks you to rename it.

Profiles that share `settings.json` or `agents/` share these files too: each still follows its own mode and rules, but the model and effort written in the shared agents are those of the first profile with routing on.

Turning routing off removes them, and like every change it can be undone from [Backups](backups.md). If cc-profiles is uninstalled by hand, the hooks do nothing.

## How a task is decided

No model is asked, so a decision costs no tokens. It follows fixed steps, and the same task always gets the same answer:

1. **Rules**, from the top: the agent's name first, then the task's title, then the first 400 characters of its instructions. The first match wins. In a rule, `migrat*` matches any ending and `^find` only a title that starts with it. In the instructions, rules for simple tasks do not count: a passing "see the docs" does not make a task easy. It puts the task at a difficulty (simple 0 points, standard 4, complex 8), or always on one model.
2. **Signals** add or take points: hard reasoning, architecture and dependencies, or risk (+2 each), three or more files named (+1, +2 from eight), long instructions (+1 or +2), mechanical changes (−2), only reading (−1). A task no rule recognises starts from 3, or goes to the **Default model** if you picked one.
3. **The mode** turns points into a difficulty:

| Mode | Standard from | Complex from |
|---|---|---|
| Economy | 5 points | 10 points |
| Balanced | 3 points | 8 points |
| Performance | 1 point | 6 points |

4. **The difficulty** picks the model: Haiku, Sonnet and Opus unless you change them. An excluded model gives its tasks to the closest allowed one, a stronger one first.

Models are Claude Code's own names (`haiku`, `sonnet`, `opus`, `fable`), so a new version of a model is used as soon as Claude Code uses it.

**Try a task** shows the decision for any title without starting anything. In a terminal: `cc-profiles route "Fix the login redirect"`.

## Effort

Each difficulty also has an effort. It works on the three `cc-` agents, because Claude Code reads the effort from an agent's file: other agents keep the conversation's effort. Models without effort levels ignore it.

## Escalation

An agent ends its report with a line that says how it went: `ROUTE: done`, `escalate` or `blocked`. After `escalate`, Claude starts the task again with the same title and what was learned, and it goes one model up. If Claude's own check finds a "done" task wrong, it can ask for the same. After `blocked` nothing goes up: a stronger model would not help, only you can.

A task goes up at most twice (**Automatic escalation** sets it from 1 to 3), never past the model of complex tasks. Then the hook refuses another try, and tells Claude to finish it in the conversation or ask you.

Claude decides whether to start the agent again: the hook sets the model, it cannot start agents by itself.

## Local model

A model on your computer uses none of your plan. cc-profiles works with a server that speaks Anthropic's Messages API, as Ollama and LM Studio do. It does not install the server, start it or download models.

1. Start the server and download a model that supports tools, e.g. `ollama pull qwen3.5:9b`. Give it at least 64k tokens of context: in Ollama's settings, or with `OLLAMA_CONTEXT_LENGTH=65536 ollama serve`.
2. In **Routing**, **Local model**, click **Set up…**, then **Check**: it asks the model one small question, and says whether it uses tools and, with Ollama, how much context it really has.
3. Use it in one of two ways, or both.

**For some tasks.** Turn on **Local tasks** in the settings and save. Claude Code uses one server per session, so an agent cannot run on a local model while the conversation is on Claude. Instead, Claude is told it may run `cc-profiles local "TITLE"`, a separate process on the local model, and reads its report:

- it can only find and read. It cannot edit files or use the web;
- Claude decides when to use it. The first time, Claude Code asks you to allow the command;
- when the server is off, the model gives up or takes more than 15 minutes, the task goes to `cc-simple`;
- a small model makes more mistakes, so Claude is told to check what it reports. Starting it and reading the report still takes some tokens of the conversation: for a tiny search it can cost more than it saves.

**Local tasks run in** Claude Code or, if they are installed, [Codex](https://developers.openai.com/codex) or [Qwen Code](https://github.com/QwenLM/qwen-code). Pick it in **Change…**:

| | Claude Code | Codex | Qwen Code |
|---|---|---|---|
| What it can read | the current folder only | any file your user can read | the current folder only |
| Commands | none | yes, in its sandbox, which refuses writes and the network | none |
| Local models | not supported by Anthropic | a provider of your own is a Codex setting | any server with an OpenAI-compatible API |

None uses your sign-in or your settings: the other two get folders of their own too, `~/.cc-profiles/local-codex` and `local-qwen`. During a task all are cut off from everything that is not on this computer.

**For a whole session.** `claude-local` (you choose the name) starts Claude Code entirely on the local model. It has a folder of its own, `~/.cc-profiles/local-claude`, so your skills, memories and conversations are not there. The quality is that of the local model.

**Your sign-in stays out of it.** Claude Code sends the claude.ai token to whatever server it is pointed to, unless it is given another one. cc-profiles always gives it a placeholder, uses a folder without a sign-in, and accepts only a server on this computer. Ollama's cloud models (`…:cloud`) are refused, because they run on Ollama's servers.

Anthropic [does not support](https://code.claude.com/docs/en/llm-gateway) Claude Code on other companies' models: a new version can stop working with them.

Compared in December 2026 with `qwen3.5:9b` in Ollama 0.40, on an 18 GB M3 Pro: five questions with a known answer about 52 Python files, each asked twice, with at most 150 seconds per answer.

| | Right answers | Median time | Average tokens per answer |
|---|---|---|---|
| Claude Code 2.1.358 | 9 of 10 | 59 s | 15,000 |
| Qwen Code 0.31.1 | 9 of 10 | 46 s | 16,000 |
| Codex 0.171 (run earlier) | 10 of 10 | 55 s | 38,000 |

The two answers missing did not come in time. Times change a lot between runs: Claude Code's median was 36 seconds the first time and 59 the second. Two of Qwen Code's right answers named a wrong line number next to the right code. So few easy questions do not show that one is better: Claude Code is the default because it is already installed and reads only the current folder.

## Analytics

Every decision is recorded in `~/.cc-profiles/routing/`, on this computer only: the title of the task, the models, the tokens. Never the instructions or the report. **Clear history** moves it to a backup.

- **Measured**: tasks, models, escalations, and the tokens Claude Code recorded for each agent.
- **The agents' own word**: completed tasks. It is not a check of the work.
- **Local tasks** have their tokens measured, but no list price: they are left out of the costs and of the saving.
- **Estimated**: costs, at Anthropic's list prices, and the saving. The saving compares what every try cost with the same tokens at the price of the conversation's model, counted once per task. Another model would have used a different number of tokens.

Nothing here says how much of a Pro or Max plan is left: see the plan limits in the Profiles tab.

## A measured comparison

A small test on Claude Code 2.1.358 (December 2026), with Sonnet 5.6 in the conversation and two tasks for two agents: list the functions that read files in five Python modules, and write a short document about one of them. Each way was run twice.

| | Whole session, as Claude Code reported it |
|---|---|
| Routing off | $0.42 and $0.41 |
| Routing on (both agents on Haiku) | $0.13 and $0.13 |

The Analytics put the saving of those agents at about $0.24 a session; the measured difference was $0.28.

In one of the two runs with routing on, the agent of the first task ended as `blocked` with a partial list, because it was not allowed to use Bash; the runs without routing completed both tasks. Four runs of one example show that routing works, not how much you will save: that depends on how much of your work goes to agents.

## If it does not seem to work

- The top of the tab lists what gets in the way: hooks turned off (`disableAllHooks`), `CLAUDE_CODE_SUBAGENT_MODEL_FORCE`, a list of allowed models without the one needed, a deny rule for `Agent`.
- In auto mode, Claude Code can refuse a call that a hook changed. Claude then sends it again, already changed, and it goes through: one task, one more short step.
- When the hook has an error, Claude Code goes on without routing and the tab shows the error.
