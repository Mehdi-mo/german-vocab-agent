# German Vocabulary Agent

A chat agent that takes a German word, works out everything you need in order to
learn it, and quizzes you on what you have saved. Built with Claude and Gradio.

## Screenshots

![Adding a word](screenshots/add-word.png)

![Taking a quiz](screenshots/quiz.png)

## What it does

**Add a word.** Type a German word into the chat. The agent returns its article
and plural if it is a noun, its Perfekt form if it is a verb, the meaning, and
one simple example sentence. Nothing is saved automatically. A **Save** button
writes the word to disk, and an **Another example** button swaps the sentence
for a different one.

**Quiz.** A separate tab shows a saved German word and four possible meanings as
radio buttons. The three wrong answers are the meanings of other words you have
saved, so the test is whether you can tell your own vocabulary apart rather than
spot the odd one out.

## How it works

**The model proposes, the code commits.** The agent never writes to disk. It
calls a `propose_word` tool that holds the result in memory and returns
"proposed"; the Save button is what actually writes the file. This is
human-in-the-loop approval — the agent does the work, a person decides whether
it lands.

**The quiz runs without the model.** Picking a word, choosing three other
meanings as wrong answers, shuffling them and knowing which is right is all
plain Python. A language model is slower, costs money, and would occasionally
mark a correct answer wrong. The only model call in the quiz is a fallback:
with fewer than four words saved there are not enough real meanings to use as
wrong answers, so the model invents them.

**Storage is a flat JSON file.** Each entry holds the word, its type, article
and plural, Perfekt form, meaning, example sentence, and a counter for how many
times it has been answered wrongly. The counter is unused for now and exists so
that spaced repetition can be added without a migration.

**Claude through the OpenAI-compatible endpoint.** The Anthropic API accepts
OpenAI-format requests, so the standard `openai` client works by pointing
`base_url` at Anthropic. Claude Haiku is used throughout — the task is short and
well defined, and a larger model would cost more for no gain.

## Setup

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/), and an Anthropic
API key.

```bash
git clone https://github.com/Mehdi-mo/german-vocab-agent.git
cd german-vocab-agent
uv sync
```

Create a `.env` file in the project root:

```
ANTHROPIC_API_KEY=your-key-here
```

Then run it:

```bash
uv run app.py
```

Gradio prints a local URL. Open it in a browser.

Your saved words go into `vocab.json`, which is gitignored — a fresh clone
starts empty.

## Next

- Spaced repetition using the existing wrong-answer counter, so words you keep
  missing come up more often
- The harder quiz direction: show the meaning, pick the German word
- Verb conjugation drills for the Perfekt forms already being stored
