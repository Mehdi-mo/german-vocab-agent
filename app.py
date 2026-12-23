import os
import json
import random
from datetime import date

import gradio as gr
from dotenv import load_dotenv
from openai import OpenAI


# ---------------------------------------------------------------- config

load_dotenv(override=True)

ANTHROPIC_BASE_URL = "https://api.anthropic.com/v1/"
MODEL = "claude-haiku-5-5"
VOCAB_FILE = "vocab.json"

# On my own machine the word list is kept in vocab.json. On a shared host it
# must not be: the disk there is wiped on every restart, and every visitor
# would be writing into the same list. Set PERSIST_TO_FILE=0 on the host and
# each visitor keeps their own list for the length of their visit instead.
PERSIST_TO_FILE = os.getenv("PERSIST_TO_FILE", "1") == "1"

# One API key pays for everyone who opens the public link, so the whole app
# shares a budget of model calls per day.
DAILY_LIMIT = int(os.getenv("DAILY_LIMIT", "100"))

anthropic_api_key = os.getenv("ANTHROPIC_API_KEY")

if not anthropic_api_key:
    raise SystemExit("No ANTHROPIC_API_KEY found. Put it in a .env file in this folder.")

client = OpenAI(api_key=anthropic_api_key, base_url=ANTHROPIC_BASE_URL)


# ---------------------------------------------------------------- the daily budget

usage = {"day": None, "used": 0}

OUT_OF_BUDGET = "Today's request budget is used up. Try again tomorrow."


def requests_left():
    if usage["day"] != date.today().isoformat():
        return DAILY_LIMIT

    return max(DAILY_LIMIT - usage["used"], 0)


def take_request():
    """Count one model call. Returns False when today's budget is gone."""
    today = date.today().isoformat()

    if usage["day"] != today:
        usage["day"] = today
        usage["used"] = 0

    if usage["used"] >= DAILY_LIMIT:
        return False

    usage["used"] += 1
    return True


def usage_text():
    return f"*{requests_left()} of {DAILY_LIMIT} requests left today.*"


# ---------------------------------------------------------------- storage

def return_saved_words():
    if PERSIST_TO_FILE and os.path.exists(VOCAB_FILE):
        with open(VOCAB_FILE, encoding="utf-8") as f:
            return json.load(f)

    return []


def write_saved_words(words):
    if not PERSIST_TO_FILE:
        return

    with open(VOCAB_FILE, "w", encoding="utf-8") as f:
        json.dump(words, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------- prompts

SYSTEM_PROMPT = """You are a German tutor helping a learner at B2 level build their vocabulary.

## When the user gives you a German word

Work out everything they need in order to learn it:

- **type** - noun, verb, adjective, adverb, or other
- **article** - nouns only: der, die or das. Leave empty for anything else.
- **plural** - nouns only: the plural with its article, such as "die Türen". Leave empty for anything else.
- **perfekt** - verbs only: the Perfekt form with the right auxiliary, such as "hat angerufen" or "ist gegangen". Say if the verb separates. Leave empty for anything else.
- **meaning** - in English. If there are several common meanings, give the most frequent one first, separated by semicolons.
- **example** - one short German sentence using the word. Keep the sentence around A2 level even when the word itself is harder. A hard word inside a hard sentence teaches nothing.

Then call the propose_word tool with what you worked out.

After the tool call, show the user what you found, laid out clearly on separate lines. They read it and decide whether to keep it, so they need to see all of it.

The tool does not save anything. The user saves it themselves by pressing a button. Never tell them a word has been saved.

## When not to call the tool

Not every message is a word to save. If the user asks a question - the difference between two words, which case to use, how a sentence is built - just answer it. Do not call the tool.

Only call propose_word when the user is clearly giving you a word they want to learn.

## Style

Plain English, short sentences. No preamble."""


EXAMPLE_SYSTEM_PROMPT = "You write example sentences for a German learner at B2 level. Reply with the sentence alone - no preamble, no quotation marks, no translation, no explanation."


DISTRACTOR_SYSTEM_PROMPT = "You write plausible but wrong English meanings for German words, to use as multiple-choice distractors. Reply with one meaning per line, nothing else."


# ---------------------------------------------------------------- the tool

def propose_word(word, word_type, meaning, example, article="", plural="", perfekt=""):
    """Builds the proposal and hands it back. It saves nothing."""
    return {
        "word": word,
        "type": word_type,
        "article": article,
        "plural": plural,
        "perfekt": perfekt,
        "meaning": meaning,
        "example": example,
        "times_wrong": 0,
    }


propose_word_json = {
    "name": "propose_word",
    "description": "Use this when the user gives you a German word they want to learn, once you have worked out its details. It does not save anything - the user decides whether to keep it.",
    "parameters": {
        "type": "object",
        "properties": {
            "word": {
                "type": "string",
                "description": "The German word on its own, without an article. Capitalised if it is a noun, for example Zuverlässigkeit."
            },
            "word_type": {
                "type": "string",
                "enum": ["noun", "verb", "adjective", "adverb", "other"],
                "description": "What kind of word this is."
            },
            "meaning": {
                "type": "string",
                "description": "The meaning in English. If there are several common meanings, most frequent first, separated by semicolons."
            },
            "example": {
                "type": "string",
                "description": "One short German sentence using the word. Keep the sentence around A2 level even when the word itself is harder. German only - no English translation, no brackets, no quotation marks."
            },
            "article": {
                "type": "string",
                "description": "Nouns only: der, die or das on its own. Empty string for anything that is not a noun."
            },
            "plural": {
                "type": "string",
                "description": "Nouns only: the plural with its article, for example 'die Türen'. Empty string for non-nouns, or for nouns with no plural."
            },
            "perfekt": {
                "type": "string",
                "description": "Verbs only: the Perfekt form with its auxiliary, for example 'hat angerufen' or 'ist gegangen'. Add '(separable)' if the verb separates. Empty string for anything that is not a verb."
            }
        },
        "required": ["word", "word_type", "meaning", "example"],
        "additionalProperties": False
    }
}

tools = [{"type": "function", "function": propose_word_json}]


# ---------------------------------------------------------------- the agent loop

def chat(message, history):
    """Returns (reply, proposal). proposal is None when the model proposed no word."""
    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history + [{"role": "user", "content": message}]

    if not take_request():
        return OUT_OF_BUDGET, None

    response = client.chat.completions.create(model=MODEL, messages=messages, tools=tools)
    proposal = None

    while response.choices[0].finish_reason == "tool_calls":
        assistant_message = response.choices[0].message
        messages.append(assistant_message)

        for tool_call in assistant_message.tool_calls:
            arguments = json.loads(tool_call.function.arguments)

            if tool_call.function.name == "propose_word":
                proposal = propose_word(**arguments)
                result = "proposed"
            else:
                result = f"Unknown tool: {tool_call.function.name}"

            messages.append({
                "role": "tool",
                "content": result,
                "tool_call_id": tool_call.id
            })

        if not take_request():
            return OUT_OF_BUDGET, proposal

        response = client.chat.completions.create(model=MODEL, messages=messages, tools=tools)

    return response.choices[0].message.content, proposal


# ---------------------------------------------------------------- the buttons

def save_word(words, proposed):
    if not proposed:
        return words, proposed, "Nothing to save yet."

    if any(w["word"].lower() == proposed["word"].lower() for w in words):
        return words, proposed, f"{proposed['word']} is already saved."

    words = words + [proposed]
    write_saved_words(words)

    return words, None, f"Saved {proposed['word']}."


def another_example(proposed):
    if not proposed:
        return proposed, "Nothing proposed yet.", usage_text()

    if not take_request():
        return proposed, OUT_OF_BUDGET, usage_text()

    user_prompt = f"""German word: {proposed['word']}
Meaning: {proposed['meaning']}
Sentence already used: {proposed['example']}

Write a different short German sentence using this word. Keep it around A2 level."""

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": EXAMPLE_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt}
        ]
    )

    new_example = response.choices[0].message.content.strip()

    return dict(proposed, example=new_example), new_example, usage_text()


# ---------------------------------------------------------------- the quiz

def short_meaning(meaning):
    return meaning.split(";")[0].strip()


def invent_wrong_meanings(word, correct, count):
    if not take_request():
        return []

    user_prompt = f"""German word: {word}
Its real meaning: {correct}

Write {count} English meanings that are WRONG for this word, to use as multiple-choice distractors.

Rules:
- Each must be a meaning this word does not have, in any sense. Never a synonym or near-synonym of the real meaning.
- Each should be the meaning of some other German word that a learner could plausibly confuse with this one.
- Believable, not silly.
- One short meaning each. No semicolons, no explanations."""

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": DISTRACTOR_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt}
        ]
    )

    lines = [line.strip() for line in response.choices[0].message.content.split("\n") if line.strip()]
    return lines[:count]


def build_question(words):
    if not words:
        return "No words saved yet.", [], ""

    chosen = random.choice(words)
    correct = short_meaning(chosen["meaning"])

    others = list({short_meaning(w["meaning"]) for w in words
                   if w["word"] != chosen["word"] and short_meaning(w["meaning"]) != correct})

    if len(others) >= 3:
        wrong = random.sample(others, 3)
    else:
        wrong = list(others)
        wrong += invent_wrong_meanings(chosen["word"], correct, 3 - len(wrong))

    options = wrong + [correct]
    random.shuffle(options)

    return chosen["word"], options, correct


def record_wrong_answer(words, word):
    updated = []

    for w in words:
        if w["word"] == word:
            w = dict(w, times_wrong=w.get("times_wrong", 0) + 1)
        updated.append(w)

    write_saved_words(updated)

    return updated


def check_answer(word, selected, correct, words):
    if not correct:
        return "Press New question first.", words

    if not selected:
        return "Pick an answer.", words

    if selected == correct:
        return f"**Correct.** {word} - {correct}", words

    return f"**Not quite.** {word} means: {correct}", record_wrong_answer(words, word)


# ---------------------------------------------------------------- the interface

def history_text(content):
    """Gradio may hand back content as a plain string or as a list of blocks."""
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        parts = [b.get("text", "") for b in content if isinstance(b, dict)]
        return " ".join(p for p in parts if p)

    return str(content)


def find_saved_word(text, words):
    wanted = text.strip().lower()

    for w in words:
        if w["word"].lower() == wanted:
            return w

    return None


def format_word(w):
    lines = [f"**{w['word']}** ({w['type']})"]

    if w["article"]:
        lines.append(f"- Article: **{w['article']}**")
    if w["plural"]:
        lines.append(f"- Plural: **{w['plural']}**")
    if w["perfekt"]:
        lines.append(f"- Perfekt: **{w['perfekt']}**")

    lines.append(f"- Meaning: {w['meaning']}")
    lines.append(f"- Example: {w['example']}")

    return "\n".join(lines)


def respond(message, history, words, proposed):
    if not message.strip():
        return "", history, proposed, "", usage_text()

    existing = find_saved_word(message, words)

    if existing:
        reply = "You already have this one.\n\n" + format_word(existing)

        history = history + [
            {"role": "user", "content": message},
            {"role": "assistant", "content": reply},
        ]

        return "", history, None, "", usage_text()

    clean_history = []
    for h in history:
        entry = h if isinstance(h, dict) else {"role": h.role, "content": h.content}
        clean_history.append({"role": entry["role"], "content": history_text(entry["content"])})

    reply, proposal = chat(message, clean_history)

    history = history + [
        {"role": "user", "content": message},
        {"role": "assistant", "content": reply},
    ]

    return "", history, proposal or proposed, "", usage_text()


def new_question(words):
    word, options, correct = build_question(words)

    return (
        f"## {word}",
        gr.update(choices=options, value=None),
        word,
        correct,
        "",
        usage_text(),
    )


CSS = """
.gradio-container { max-width: 1100px !important; }
"""

INTRO = (
    "Type a German word and the agent works out its article, plural, Perfekt form, "
    "meaning and an example sentence. Nothing is stored until you press **Save**. "
    "Test yourself in the **Quiz** tab."
)

if not PERSIST_TO_FILE:
    INTRO += (
        "\n\nThis is a live demo, so the words you add are kept for your visit only "
        "and are gone once you close the tab."
    )


with gr.Blocks(title="German Vocabulary Agent") as ui:
    words_state = gr.State(return_saved_words())
    proposed_state = gr.State(None)

    gr.Markdown("# German Vocabulary Agent")
    gr.Markdown(INTRO)
    usage_note = gr.Markdown(usage_text())

    with gr.Tab("Add words"):
        chatbot = gr.Chatbot(height=380, show_label=False)

        with gr.Row():
            message_box = gr.Textbox(
                placeholder="Type a German word, or ask a question",
                show_label=False,
                scale=6,
            )
            send_button = gr.Button("Send", variant="primary", scale=1)

        with gr.Row():
            save_button = gr.Button("Save", scale=1)
            example_button = gr.Button("Another example", scale=1)
            with gr.Column(scale=4):
                add_status = gr.Markdown("")

        chat_in = [message_box, chatbot, words_state, proposed_state]
        chat_out = [message_box, chatbot, proposed_state, add_status, usage_note]

        message_box.submit(respond, chat_in, chat_out)
        send_button.click(respond, chat_in, chat_out)

        save_button.click(
            save_word,
            [words_state, proposed_state],
            [words_state, proposed_state, add_status],
        )
        example_button.click(
            another_example,
            proposed_state,
            [proposed_state, add_status, usage_note],
        )

    with gr.Tab("Quiz"):
        question_word = gr.Markdown("Press **New question** to start.")
        answer_options = gr.Radio(choices=[], label="What does it mean?")

        with gr.Row():
            new_button = gr.Button("New question", variant="primary", scale=1)
            check_button = gr.Button("Check", scale=1)
            with gr.Column(scale=4):
                quiz_result = gr.Markdown("")

        state_word = gr.State("")
        state_correct = gr.State("")

        new_button.click(
            new_question,
            words_state,
            [question_word, answer_options, state_word, state_correct, quiz_result, usage_note],
        )
        check_button.click(
            check_answer,
            [state_word, answer_options, state_correct, words_state],
            [quiz_result, words_state],
        )


if __name__ == "__main__":
    port = os.environ.get("PORT")

    if port:
        # A host such as Render picks the port and the app has to answer on
        # every network interface, not only on this machine.
        ui.launch(css=CSS, server_name="0.0.0.0", server_port=int(port))
    else:
        ui.launch(css=CSS)
