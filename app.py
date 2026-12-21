import os
import json
import random

import gradio as gr
from dotenv import load_dotenv
from openai import OpenAI


# ---------------------------------------------------------------- config

load_dotenv(override=True)

ANTHROPIC_BASE_URL = "https://api.anthropic.com/v1/"
MODEL = "claude-haiku-5-5"
VOCAB_FILE = "vocab.json"

anthropic_api_key = os.getenv("ANTHROPIC_API_KEY")

if not anthropic_api_key:
    raise SystemExit("No ANTHROPIC_API_KEY found. Put it in a .env file in this folder.")

client = OpenAI(api_key=anthropic_api_key, base_url=ANTHROPIC_BASE_URL)


# ---------------------------------------------------------------- storage

def return_saved_words():
    if os.path.exists(VOCAB_FILE):
        with open(VOCAB_FILE, encoding="utf-8") as f:
            return json.load(f)

    return []


def write_saved_words(words):
    with open(VOCAB_FILE, "w", encoding="utf-8") as f:
        json.dump(words, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------- prompts

SYSTEM_PROMPT = """You are a German tutor helping a learner at B2 level build their vocabulary.

## When the user gives you a German word

Work out everything they need in order to learn it:

- **type** — noun, verb, adjective, adverb, or other
- **article** — nouns only: der, die or das. Leave empty for anything else.
- **plural** — nouns only: the plural with its article, such as "die Türen". Leave empty for anything else.
- **perfekt** — verbs only: the Perfekt form with the right auxiliary, such as "hat angerufen" or "ist gegangen". Say if the verb separates. Leave empty for anything else.
- **meaning** — in English. If there are several common meanings, give the most frequent one first, separated by semicolons.
- **example** — one short German sentence using the word. Keep the sentence around A2 level even when the word itself is harder. A hard word inside a hard sentence teaches nothing.

Then call the propose_word tool with what you worked out.

After the tool call, show the user what you found, laid out clearly on separate lines. They read it and decide whether to keep it, so they need to see all of it.

The tool does not save anything. The user saves it themselves by pressing a button. Never tell them a word has been saved.

## When not to call the tool

Not every message is a word to save. If the user asks a question — the difference between two words, which case to use, how a sentence is built — just answer it. Do not call the tool.

Only call propose_word when the user is clearly giving you a word they want to learn.

## Style

Plain English, short sentences. No preamble."""


EXAMPLE_SYSTEM_PROMPT = "You write example sentences for a German learner at B2 level. Reply with the sentence alone — no preamble, no quotation marks, no translation, no explanation."


DISTRACTOR_SYSTEM_PROMPT = "You write plausible but wrong English meanings for German words, to use as multiple-choice distractors. Reply with one meaning per line, nothing else."


# ---------------------------------------------------------------- the tool

proposed = None


def propose_word(word, word_type, meaning, example, article="", plural="", perfekt=""):
    global proposed

    proposed = {
        "word": word,
        "type": word_type,
        "article": article,
        "plural": plural,
        "perfekt": perfekt,
        "meaning": meaning,
        "example": example,
        "times_wrong": 0,
    }

    return "proposed"


propose_word_json = {
    "name": "propose_word",
    "description": "Use this when the user gives you a German word they want to learn, once you have worked out its details. It does not save anything — the user decides whether to keep it.",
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
                "description": "One short German sentence using the word. Keep the sentence around A2 level even when the word itself is harder. German only — no English translation, no brackets, no quotation marks."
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
    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history + [{"role": "user", "content": message}]

    response = client.chat.completions.create(model=MODEL, messages=messages, tools=tools)

    while response.choices[0].finish_reason == "tool_calls":
        assistant_message = response.choices[0].message
        messages.append(assistant_message)

        for tool_call in assistant_message.tool_calls:
            arguments = json.loads(tool_call.function.arguments)

            if tool_call.function.name == "propose_word":
                result = propose_word(**arguments)
            else:
                result = f"Unknown tool: {tool_call.function.name}"

            messages.append({
                "role": "tool",
                "content": result,
                "tool_call_id": tool_call.id
            })

        response = client.chat.completions.create(model=MODEL, messages=messages, tools=tools)

    return response.choices[0].message.content


# ---------------------------------------------------------------- the buttons

def save_word():
    global proposed

    if not proposed:
        return "Nothing to save yet."

    words = return_saved_words()

    if any(w["word"].lower() == proposed["word"].lower() for w in words):
        return f"{proposed['word']} is already saved."

    words.append(proposed)
    write_saved_words(words)

    saved = proposed["word"]
    proposed = None

    return f"Saved {saved}."


def another_example():
    if not proposed:
        return "Nothing proposed yet."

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
    proposed["example"] = new_example

    return new_example


# ---------------------------------------------------------------- the quiz

def short_meaning(meaning):
    return meaning.split(";")[0].strip()


def invent_wrong_meanings(word, correct, count):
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


def build_question():
    words = return_saved_words()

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


def record_wrong_answer(word):
    words = return_saved_words()

    for w in words:
        if w["word"] == word:
            w["times_wrong"] = w.get("times_wrong", 0) + 1

    write_saved_words(words)


def check_answer(word, selected, correct):
    if not correct:
        return "Press New question first."

    if not selected:
        return "Pick an answer."

    if selected == correct:
        return f"**Correct.** {word} — {correct}"

    record_wrong_answer(word)
    return f"**Not quite.** {word} means: {correct}"


# ---------------------------------------------------------------- the interface

def history_text(content):
    """Gradio may hand back content as a plain string or as a list of blocks."""
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        parts = [b.get("text", "") for b in content if isinstance(b, dict)]
        return " ".join(p for p in parts if p)

    return str(content)


def find_saved_word(text):
    wanted = text.strip().lower()

    for w in return_saved_words():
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


def respond(message, history):
    global proposed

    if not message.strip():
        return "", history

    existing = find_saved_word(message)

    if existing:
        proposed = None
        reply = "You already have this one.\n\n" + format_word(existing)

        history = history + [
            {"role": "user", "content": message},
            {"role": "assistant", "content": reply},
        ]

        return "", history

    clean_history = []
    for h in history:
        entry = h if isinstance(h, dict) else {"role": h.role, "content": h.content}
        clean_history.append({"role": entry["role"], "content": history_text(entry["content"])})

    reply = chat(message, clean_history)

    history = history + [
        {"role": "user", "content": message},
        {"role": "assistant", "content": reply},
    ]

    return "", history


def new_question():
    word, options, correct = build_question()

    return (
        f"## {word}",
        gr.update(choices=options, value=None),
        word,
        correct,
        "",
    )


CSS = """
.gradio-container { max-width: 1100px !important; }
"""


with gr.Blocks(title="German Vocabulary Agent", css=CSS) as ui:
    gr.Markdown("# German Vocabulary Agent")
    gr.Markdown(
        "Type a German word and the agent works out its article, plural, Perfekt form, "
        "meaning and an example sentence. Nothing is stored until you press **Save**. "
        "Test yourself in the **Quiz** tab."
    )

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

        message_box.submit(respond, [message_box, chatbot], [message_box, chatbot])
        send_button.click(respond, [message_box, chatbot], [message_box, chatbot])
        save_button.click(save_word, None, add_status)
        example_button.click(another_example, None, add_status)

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
            None,
            [question_word, answer_options, state_word, state_correct, quiz_result],
        )
        check_button.click(
            check_answer,
            [state_word, answer_options, state_correct],
            quiz_result,
        )


if __name__ == "__main__":
    ui.launch()
