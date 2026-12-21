# German Vocabulary Agent

I'm learning German and kept losing new words in notes I never looked at again.
This is a small app that takes a German word, works out the parts I actually
need, saves it, and then quizzes me on what I've saved.

Built with Claude and Gradio.

## Screenshots

![Adding a word](screenshots/add-word.png)

![Taking a quiz](screenshots/quiz.png)

## What it does

Type a German word into the chat. You get the article and plural if it's a
noun, the Perfekt form if it's a verb, the meaning in English, and one easy
example sentence.

Nothing is saved until you press Save. There's also an "Another example" button
for when the sentence it picked isn't useful.

Type a word you've already saved and it skips the model, showing you the saved
entry instead.

The Quiz tab shows a saved word and four possible meanings. The three wrong
answers come from other words you've saved, so you have to tell your own
vocabulary apart rather than spot the one that looks different.

## How it works

The agent doesn't write to the file. It calls a `propose_word` tool that holds
the word in memory and returns "proposed", and the Save button is what actually
writes it. I split it that way because the model isn't always right. It once
gave me "die Zuverlässigkeiten" as a plural, which you can form but nobody
says. Now I see what it produced before anything reaches my file.

The quiz has no model in it. Picking a word, taking three other meanings as
wrong answers and shuffling them is plain Python. It's instant, it's free, and
it can't mark a right answer wrong. The one exception is when fewer than four
words are saved, because then there aren't enough real meanings to use and the
model has to invent the missing ones.

Looking up a word you already have works on the same idea. Comparing a string
against a list that's already in memory beats an API call.

Words go in a flat JSON file. Each entry has the word, its type, article,
plural, Perfekt form, meaning, example sentence, and a count of how many times
I've got it wrong. Nothing reads that count yet. It's there so I can add spaced
repetition later without changing the file format.

The model is Claude Haiku through the OpenAI-compatible endpoint, so the normal
`openai` client works with `base_url` pointed at Anthropic. Haiku is enough
here. A bigger model would cost more and wouldn't do this better.

## Setup

You need Python 3.12, [uv](https://docs.astral.sh/uv/), and an Anthropic API
key.

```bash
git clone https://github.com/Mehdi-mo/german-vocab-agent.git
cd german-vocab-agent
uv sync
```

Put your key in a `.env` file in the project root:

```
ANTHROPIC_API_KEY=your-key-here
```

Then run it:

```bash
uv run app.py
```

Gradio prints a local URL. Open it in a browser.

Saved words go into `vocab.json`. That file is gitignored, so a fresh clone
starts empty.
