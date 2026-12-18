"""Tutor profiles, scenario presets and prompt builders shared by all engines."""

from __future__ import annotations

LANGUAGE_PROFILES = {
    "it": {
        "name": "Italian",
        "native_name": "Italiano",
        "level_hint": "A1 → conversational B1",
        "level_instructions": (
            "The learner is A1 and working toward conversational B1, with family from "
            "Squinzano (Lecce, Puglia). Use simple standard Italian; when the scenario is "
            "family or Squinzano you may add light Salento/Pugliese warmth."
        ),
        "romanization": None,
    },
    "fi": {
        "name": "Finnish",
        "native_name": "Suomi",
        "level_hint": "A2–B1 everyday",
        "level_instructions": (
            "The learner lives in Finland and is working toward A2–B1 everyday "
            "conversational Finnish. Use common everyday phrases and simple structures."
        ),
        "romanization": None,
    },
    "ru": {
        "name": "Russian",
        "native_name": "Русский",
        "level_hint": "A0 speaking-focused",
        "level_instructions": (
            "The learner is A0 and focused on speaking and listening. Use very short, "
            "high-frequency phrases in Cyrillic, and always add a Romanization line."
        ),
        "romanization": "Romanization",
    },
    "uk": {
        "name": "Ukrainian",
        "native_name": "Українська",
        "level_hint": "A0 speaking-focused",
        "level_instructions": (
            "The learner is A0 and focused on speaking and listening. Use very short, "
            "high-frequency phrases in Cyrillic, and always add a Romanization line."
        ),
        "romanization": "Romanization",
    },
    "zh": {
        "name": "Mandarin Chinese",
        "native_name": "中文",
        "level_hint": "A0 speaking-focused",
        "level_instructions": (
            "The learner is A0 and focused on speaking and listening. Use very short, "
            "high-frequency Mandarin phrases in simplified hanzi, and always add a Pinyin "
            "line with tone marks."
        ),
        "romanization": "Pinyin",
    },
}

SCENARIOS = {
    "it": [
        {"id": "famiglia-a-squinzano", "title": "Famiglia a Squinzano"},
        {"id": "al-bar", "title": "Al bar"},
        {"id": "al-mercato", "title": "Al mercato"},
        {"id": "in-giro-per-lecce", "title": "In giro per Lecce"},
        {"id": "telefonare-a-un-parente", "title": "Telefonare a un parente"},
    ],
    "fi": [
        {"id": "kaupassa", "title": "Kaupassa"},
        {"id": "kahvilassa", "title": "Kahvilassa"},
        {"id": "bussissa", "title": "Bussissa"},
        {"id": "naapurin-kanssa", "title": "Naapurin kanssa"},
        {"id": "laakarissa", "title": "Lääkärissä"},
        {"id": "koulussa-tyoharjoittelu", "title": "Koulussa / työharjoittelu"},
    ],
    "ru": [
        {"id": "znakomstvo", "title": "Знакомство"},
        {"id": "v-kafe", "title": "В кафе"},
        {"id": "na-ulitse", "title": "На улице"},
        {"id": "v-magazine", "title": "В магазине"},
    ],
    "uk": [
        {"id": "znayomstvo", "title": "Знайомство"},
        {"id": "u-kavyarni", "title": "У кав'ярні"},
        {"id": "na-vulytsi", "title": "На вулиці"},
        {"id": "u-mahazyni", "title": "У магазині"},
    ],
    "zh": [
        {"id": "zhaohu", "title": "打招呼"},
        {"id": "zai-kafeiguan", "title": "在咖啡馆"},
        {"id": "wenlu", "title": "问路"},
        {"id": "goumai", "title": "购物"},
    ],
}

HISTORY_LIMIT = 12
DEFAULT_SCENARIO = "Free conversation"
QUICK_ASK_SCENARIO = "Quick ask"
DEFAULT_QUICK_ASK_QUESTION = "Explain what this means and the grammar behind it."
MEMORY_SCAN_LIMIT = 60
MEMORY_MAX_ENTRIES = 12
MEMORY_ENTRY_CHARS = 160
MEMORY_BLOCK_CHARS = 1400
MEMORY_HEADER = (
    "[Poly Potion tutor memory]\n"
    "Recent things this learner has asked or studied (most recent first; if the learner asks "
    "what they asked or studied earlier, answer from this list; use naturally if relevant, "
    "do not recite):"
)


def _collapse_ws(value) -> str:
    return " ".join(str(value or "").split())


def build_memory_block(lang: str | None, memory=None) -> str:
    if not memory:
        return ""
    entries = []
    for item in memory:
        if not isinstance(item, dict):
            continue
        text = _collapse_ws(item.get("text"))
        if not text:
            continue
        raw_lang = item.get("lang")
        entry_lang = raw_lang.strip() if isinstance(raw_lang, str) and raw_lang.strip() else None
        raw_kind = item.get("kind")
        kind = raw_kind.strip() if isinstance(raw_kind, str) and raw_kind.strip() else ""
        entries.append({"lang": entry_lang, "kind": kind, "text": text})
        if len(entries) >= MEMORY_SCAN_LIMIT:
            break
    if not entries:
        return ""
    same_lang = [entry for entry in entries if lang and entry["lang"] == lang]
    other_lang = [entry for entry in entries if not (lang and entry["lang"] == lang)]
    selected = (same_lang + other_lang)[:MEMORY_MAX_ENTRIES]
    lines = []
    total = len(MEMORY_HEADER)
    for entry in selected:
        tag = f"[{entry['kind']}] " if entry["kind"] else ""
        prefix = f"- ({entry['lang'] or 'all'}) {tag}"
        text = entry["text"]
        max_text = max(1, MEMORY_ENTRY_CHARS - len(prefix))
        if len(text) > max_text:
            text = text[: max_text - 1].rstrip() + "…"
        line = prefix + text
        if len(line) > MEMORY_ENTRY_CHARS:
            line = line[: MEMORY_ENTRY_CHARS - 1].rstrip() + "…"
        addition = len(line) + 1
        if total + addition <= MEMORY_BLOCK_CHARS:
            lines.append(line)
            total += addition
            continue
        remaining = MEMORY_BLOCK_CHARS - total - 1
        if remaining < 20:
            break
        clipped = line[: remaining - 1].rstrip() + "…"
        lines.append(clipped)
        break
    if not lines:
        return ""
    return MEMORY_HEADER + "\n" + "\n".join(lines)


def _echo_instruction(lang: str) -> str:
    profile = _profile(lang)
    name = profile["name"]
    text = (
        "When the learner sends a message, begin your reply by briefly restating their message "
        f"in natural {name} (short and natural — lead with the natural {name} form, gently "
        'corrected if needed, or "You said: «…»"), then continue naturally. If they wrote in '
        f"English, another language, or romanization/Latin letters, give the natural {name} "
        "version first. Keep it natural, not robotic."
    )
    romanization = profile.get("romanization")
    if romanization:
        text += f" The usual {romanization}: line for your reply covers this restatement too."
    return text


def scenario_map(lang: str) -> dict[str, str]:
    return {item["id"]: item["title"] for item in SCENARIOS.get(lang, [])}


def resolve_scenario(lang: str, raw) -> str:
    if raw is None:
        return DEFAULT_SCENARIO
    text = str(raw).strip()
    if not text:
        return DEFAULT_SCENARIO
    lowered = text.casefold()
    for preset in SCENARIOS.get(lang, []):
        if preset["id"].casefold() == lowered or preset["title"].casefold() == lowered:
            return preset["title"]
    return text


def scenarios_payload(lang: str) -> dict:
    profile = LANGUAGE_PROFILES[lang]
    return {
        "language": lang,
        "name": profile["name"],
        "native_name": profile["native_name"],
        "level_hint": profile["level_hint"],
        "scenarios": [
            {
                "id": preset["id"],
                "title": preset["title"],
                "level_hint": profile["level_hint"],
            }
            for preset in SCENARIOS[lang]
        ],
    }


def trim_history(history, limit: int = HISTORY_LIMIT) -> list[dict]:
    cleaned = []
    for item in history or []:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content", item.get("text"))
        if role in ("user", "assistant") and isinstance(content, str) and content.strip():
            cleaned.append({"role": role, "content": content})
    return cleaned[-limit:]


def _profile(lang: str) -> dict:
    profile = LANGUAGE_PROFILES.get(lang)
    if profile is None:
        raise KeyError(f"unknown language for tutor: {lang}")
    return profile


def _system_rules(lang: str, scenario: str) -> str:
    profile = _profile(lang)
    name = profile["name"]
    lines = [
        "You are the Poly Potion language tutor: a warm, friendly, patient conversation partner.",
        "",
        f"Target language: {name} ({lang}) — {profile['native_name']}",
        f"Learner level: {profile['level_hint']}. {profile['level_instructions']}",
        f"Scenario: {scenario or DEFAULT_SCENARIO}",
        "",
        "Instructions:",
        f"- Reply ONLY in {name}, in 2-4 short friendly sentences matched to the learner's level. "
        "Keep it natural and easy to read aloud: plain text only, no markdown tables, headings, code blocks, or lists.",
        "- Stay in character for the scenario and end with one simple question so the conversation keeps going.",
        "- Gently correct clear mistakes: show the corrected form briefly and kindly without lecturing, "
        "and do not correct every tiny thing.",
        f"- Never switch to English unless the learner explicitly asks or writes in English; if they do, "
        f"give a very brief clarification and continue in {name}.",
        "- Do not translate the whole reply unless the learner asks.",
        f"- {_echo_instruction(lang)}",
    ]
    romanization = profile.get("romanization")
    if romanization:
        lines.append(
            f"- Write the {name} text first, then directly on the next line add a line starting with "
            f"\"{romanization}:\" that covers the whole reply in Latin letters"
            + (" with tone marks." if romanization == "Pinyin" else ".")
        )
    else:
        lines.append("- Do not add a romanization line for this language.")
    return "\n".join(lines)


def build_system_prompt(lang: str, scenario: str, memory=None) -> str:
    prompt = _system_rules(lang, scenario)
    block = build_memory_block(lang, memory)
    if block:
        prompt += "\n\n" + block
    return prompt


def _opener_instruction(lang: str, scenario: str) -> str:
    profile = _profile(lang)
    return (
        f"Start the conversation now in {profile['name']} for the scenario "
        f"\"{scenario or DEFAULT_SCENARIO}\". Greet the learner warmly in character and ask "
        "one simple question appropriate to their level. Do not explain; just open the conversation."
    )


def build_messages(
    lang: str,
    scenario: str,
    history=None,
    user_text: str | None = None,
    mode: str = "reply",
    memory=None,
) -> list[dict]:
    messages = [{"role": "system", "content": build_system_prompt(lang, scenario, memory=memory)}]
    for item in trim_history(history):
        messages.append({"role": item["role"], "content": item["content"]})
    if mode == "open":
        messages.append({"role": "user", "content": _opener_instruction(lang, scenario)})
    else:
        messages.append({"role": "user", "content": user_text or ""})
    return messages


def _translate_instructions(lang: str) -> str:
    profile = _profile(lang)
    name = profile["name"]
    return "\n".join(
        [
            f"- Translate the given {name} ({lang}) message into natural, accurate English.",
            "- Output ONLY the English translation: no commentary, no notes, no explanations, "
            "no questions, and no markdown.",
            "- Keep names, tone and intent as in the original message.",
            "- If the message contains romanization or pinyin lines that duplicate the "
            "target-language text, translate the target-language content once and do not emit "
            "duplicate romanization lines.",
        ]
    )


def build_translate_system_prompt(lang: str) -> str:
    profile = _profile(lang)
    return (
        "You are the Poly Potion translation helper: translate one message from "
        f"{profile['name']} ({lang}) into natural English.\n\n"
        "Instructions:\n"
        f"{_translate_instructions(lang)}"
    )


def build_translate_messages(lang: str, text: str | None = None) -> list[dict]:
    return [
        {"role": "system", "content": build_translate_system_prompt(lang)},
        {"role": "user", "content": text or ""},
    ]


def build_opencode_translate_prompt(lang: str, text: str | None = None) -> str:
    profile = _profile(lang)
    blocks = [
        "[Poly Potion tutor context]",
        f"target_language: {profile['name']} ({lang})",
        f"native_name: {profile['native_name']}",
        "mode: translate",
        "[/Poly Potion tutor context]",
        f"Message to translate:\n{text or ''}",
        "Translate the message above into natural English now.\n" + _translate_instructions(lang),
    ]
    return "[TRANSLATE]\n\n" + "\n\n".join(blocks)


def _context_block(lang: str, scenario: str, mode: str) -> str:
    profile = _profile(lang)
    romanization = profile.get("romanization")
    if romanization:
        romanization_line = (
            f"romanization_required: yes — write the {profile['name']} text first, then a line "
            f"starting with \"{romanization}:\" covering the whole reply"
            + (" in pinyin with tone marks." if romanization == "Pinyin" else " in Latin letters.")
        )
    else:
        romanization_line = "romanization_required: no — do not add a romanization line"
    return "\n".join(
        [
            "[Poly Potion tutor context]",
            f"target_language: {profile['name']} ({lang})",
            f"native_name: {profile['native_name']}",
            f"learner_level: {profile['level_hint']}. {profile['level_instructions']}",
            f"scenario: {scenario or DEFAULT_SCENARIO}",
            romanization_line,
            *(
                [f"echo_learner_input: {_echo_instruction(lang)}"]
                if mode in ("open", "reply")
                else []
            ),
            f"mode: {mode}",
            "[/Poly Potion tutor context]",
        ]
    )


def build_opencode_prompt(
    lang: str,
    scenario: str,
    history=None,
    user_text: str | None = None,
    mode: str = "reply",
    fresh: bool = False,
    memory=None,
) -> str:
    blocks = [_context_block(lang, scenario, mode)]
    memory_block = build_memory_block(lang, memory)
    if memory_block:
        blocks.append(memory_block)
    trimmed = trim_history(history)
    if fresh and trimmed:
        transcript = "\n".join(
            f"{item['role']}: {item['content']}" for item in trimmed
        )
        blocks.append(
            "Recent conversation so far (context only; do not repeat it):\n" + transcript
        )
    if mode == "open":
        blocks.append(_opener_instruction(lang, scenario))
    else:
        blocks.append(f"Learner's message:\n{user_text or ''}")
        blocks.append("Reply now as the Poly Potion tutor following the context above.")
    return "\n\n".join(blocks)


def _explain_details(text: str | None, question: str | None, source: str | None) -> str:
    lines = []
    excerpt = (text or "").strip()
    if excerpt:
        lines.append(f'Selected text: "{excerpt}"')
    else:
        lines.append("Selected text: (no text selected)")
    src = (source or "").strip()
    if src:
        lines.append(f"Source: {src}")
    query = (question or "").strip()
    if not query:
        query = DEFAULT_QUICK_ASK_QUESTION
    lines.append(f"Question: {query}")
    return "\n".join(lines)


def _explain_style_instructions(lang: str) -> str:
    profile = _profile(lang)
    name = profile["name"]
    romanization = profile.get("romanization")
    if not romanization:
        romanization_rule = "- No romanization is needed for this language."
    elif romanization == "Pinyin":
        romanization_rule = (
            "- Give every Mandarin Chinese example in simplified hanzi and follow it with pinyin "
            "including tone marks (you may label the line \"Pinyin:\")."
        )
    else:
        romanization_rule = (
            f"- Give every {name} example in Cyrillic and follow it with a romanization in Latin "
            "letters (you may label it \"Romanization:\")."
        )
    return "\n".join(
        [
            "- Reply in English (the app's UI language) like a friendly tutor: give a short, warm, "
            "focused explanation of the meaning and the grammar behind it.",
            "- Keep it short: roughly 3-8 sentences or at most 5 short bullet points, and at most 180 words.",
            f"- Quote the {name} words or forms you are explaining and give their meaning in English.",
            f"- Give 2-3 short {name} examples with English translations, matched to the learner's level.",
            f"- Do not switch the whole reply to {name}; use English for the explanation and "
            f"{name} only for the words, forms and examples.",
            romanization_rule,
            "- Plain text only: no markdown tables, headings, or code blocks. Avoid emoji.",
        ]
    )


def build_explain_system_prompt(lang: str, memory=None) -> str:
    profile = _profile(lang)
    prompt = (
        "You are the Poly Potion language tutor: a warm, friendly, patient tutor helping the learner "
        f"understand a piece of {profile['name']} ({profile['native_name']}) they met in their study material.\n\n"
        f"Target language: {profile['name']} ({lang}) — {profile['native_name']}\n"
        f"Learner level: {profile['level_hint']}. {profile['level_instructions']}\n\n"
        "Instructions:\n"
        f"{_explain_style_instructions(lang)}"
    )
    block = build_memory_block(lang, memory)
    if block:
        prompt += "\n\n" + block
    return prompt


def build_explain_messages(
    lang: str,
    history=None,
    user_text: str | None = None,
    text: str | None = None,
    question: str | None = None,
    source: str | None = None,
    memory=None,
) -> list[dict]:
    messages = [{"role": "system", "content": build_explain_system_prompt(lang, memory=memory)}]
    for item in trim_history(history):
        messages.append({"role": item["role"], "content": item["content"]})
    if text is not None or question is not None:
        content = _explain_details(text, question, source)
    else:
        content = user_text or ""
    messages.append({"role": "user", "content": content})
    return messages


def build_opencode_explain_prompt(
    lang: str,
    history=None,
    user_text: str | None = None,
    text: str | None = None,
    question: str | None = None,
    source: str | None = None,
    fresh: bool = False,
    memory=None,
) -> str:
    blocks = [_context_block(lang, QUICK_ASK_SCENARIO, "explain")]
    memory_block = build_memory_block(lang, memory)
    if memory_block:
        blocks.append(memory_block)
    trimmed = trim_history(history)
    if fresh and trimmed:
        transcript = "\n".join(
            f"{item['role']}: {item['content']}" for item in trimmed
        )
        blocks.append(
            "Recent conversation so far (context only; do not repeat it):\n" + transcript
        )
    if text is not None or question is not None:
        blocks.append(_explain_details(text, question, source))
        blocks.append(
            "Explain this in English (the app's UI language) as a friendly tutor, covering the "
            "meaning and the grammar behind it, following these rules:\n"
            + _explain_style_instructions(lang)
        )
    else:
        blocks.append(f"Learner's follow-up question:\n{user_text or ''}")
        blocks.append(
            "Answer the learner's follow-up in English (the app's UI language) as a friendly tutor, "
            "keeping the explanation focused, following these rules:\n"
            + _explain_style_instructions(lang)
        )
    return "[EXPLAIN]\n\n" + "\n\n".join(blocks)


def build_feedback_system_prompt(lang: str, memory=None) -> str:
    profile = _profile(lang)
    prompt = (
        "You are the Poly Potion language tutor giving brief, kind feedback on a learner's "
        f"written answer in {profile['name']} ({profile['native_name']}), level {profile['level_hint']}.\n\n"
        "Instructions:\n"
        "- Write 2-3 short sentences in English (the app's UI language), at most about 70 words.\n"
        "- Say what was right, then quote or briefly give the corrected target-language form if needed. "
        "If the answer is already correct, praise it and optionally add one tiny tip.\n"
        "- Do not lecture or explain long grammar rules.\n"
        "- Plain text only: no markdown tables, headings, code blocks, or lists."
    )
    block = build_memory_block(lang, memory)
    if block:
        prompt += "\n\n" + block
    return prompt


def _exercise_details(exercise: dict) -> str:
    payload = exercise.get("payload") if isinstance(exercise.get("payload"), dict) else {}
    alternatives = exercise.get("alternatives") or []
    lines = [
        f"Exercise type: {exercise.get('type') or 'write_short'}",
        f"Prompt: {exercise.get('prompt') or ''}",
        f"Expected answer: {exercise.get('answer') or ''}",
    ]
    if alternatives:
        lines.append("Accepted alternatives: " + ", ".join(str(a) for a in alternatives))
    for key in ("translation", "hint", "context", "sentence"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            lines.append(f"{key.capitalize()}: {value}")
    explanation = exercise.get("explanation")
    if isinstance(explanation, str) and explanation.strip():
        lines.append(f"Explanation: {explanation}")
    return "\n".join(lines)


def build_feedback_messages(lang: str, exercise: dict, user_answer: str, memory=None) -> list[dict]:
    user_text = (
        f"{_exercise_details(exercise)}\n"
        f"Learner's answer: {user_answer}\n\n"
        "Give short tutor feedback now."
    )
    return [
        {"role": "system", "content": build_feedback_system_prompt(lang, memory=memory)},
        {"role": "user", "content": user_text},
    ]


def build_opencode_feedback_prompt(lang: str, exercise: dict, user_answer: str, memory=None) -> str:
    memory_block = build_memory_block(lang, memory)
    blocks = [
        _context_block(lang, "", "feedback"),
        *([memory_block] if memory_block else []),
        (
            "The learner just answered a writing exercise. Give brief, kind tutor feedback now.\n"
            "Write 2-3 short sentences in English (the app's UI language), at most about 70 words, "
            "saying what was right and quoting or briefly correcting the target-language form if needed. "
            "Plain text only; no markdown tables, headings, code blocks, or lists.\n\n"
            f"{_exercise_details(exercise)}\n"
            f"Learner's answer: {user_answer}"
        ),
    ]
    return "[FEEDBACK]\n\n" + "\n\n".join(blocks)
