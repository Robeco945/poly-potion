from __future__ import annotations

import pytest

from backend import ai_prompt


@pytest.mark.parametrize(
    ("lang", "titles"),
    [
        (
            "it",
            [
                "Famiglia a Squinzano",
                "Al bar",
                "Al mercato",
                "In giro per Lecce",
                "Telefonare a un parente",
            ],
        ),
        (
            "fi",
            [
                "Kaupassa",
                "Kahvilassa",
                "Bussissa",
                "Naapurin kanssa",
                "Lääkärissä",
                "Koulussa / työharjoittelu",
            ],
        ),
        ("ru", ["Знакомство", "В кафе", "На улице", "В магазине"]),
        ("uk", ["Знайомство", "У кав'ярні", "На вулиці", "У магазині"]),
        ("zh", ["打招呼", "在咖啡馆", "问路", "购物"]),
    ],
)
def test_scenario_presets_and_level_hints(lang, titles):
    payload = ai_prompt.scenarios_payload(lang)
    assert payload["language"] == lang
    assert payload["name"] == ai_prompt.LANGUAGE_PROFILES[lang]["name"]
    assert payload["level_hint"] == ai_prompt.LANGUAGE_PROFILES[lang]["level_hint"]
    assert payload["level_hint"]
    assert [item["title"] for item in payload["scenarios"]] == titles
    assert all(item["id"] and item["title"] for item in payload["scenarios"])
    assert all(item["level_hint"] == payload["level_hint"] for item in payload["scenarios"])
    assert len({item["id"] for item in payload["scenarios"]}) == len(titles)


def test_resolve_scenario_accepts_preset_id_title_or_free_text():
    assert ai_prompt.resolve_scenario("it", "al-bar") == "Al bar"
    assert ai_prompt.resolve_scenario("it", "  AL BAR  ") == "Al bar"
    assert ai_prompt.resolve_scenario("fi", "laakarissa") == "Lääkärissä"
    assert ai_prompt.resolve_scenario("ru", "Знакомство") == "Знакомство"
    assert ai_prompt.resolve_scenario("uk", "у кав'ярні") == "У кав'ярні"
    assert ai_prompt.resolve_scenario("zh", "问路") == "问路"
    assert ai_prompt.resolve_scenario("it", "  Chiacchierata libera  ") == "Chiacchierata libera"
    assert ai_prompt.resolve_scenario("it", "") == "Free conversation"
    assert ai_prompt.resolve_scenario("fi", None) == "Free conversation"


def test_system_prompt_contains_language_level_scenario_and_rules():
    prompt = ai_prompt.build_system_prompt("it", "Famiglia a Squinzano")
    assert "Italian (it)" in prompt
    assert "A1 → conversational B1" in prompt
    assert "Famiglia a Squinzano" in prompt
    assert "Squinzano" in prompt
    assert "2-4 short friendly sentences" in prompt
    assert "one simple question" in prompt
    assert "correct" in prompt.lower()
    assert "Do not add a romanization line" in prompt
    assert "markdown tables" in prompt
    assert "Never switch to English" in prompt


@pytest.mark.parametrize(
    ("lang", "marker"),
    [("ru", '"Romanization:"'), ("uk", '"Romanization:"'), ("zh", '"Pinyin:"')],
)
def test_romanization_languages_require_transliteration_line(lang, marker):
    prompt = ai_prompt.build_system_prompt(lang, "Small talk")
    assert marker in prompt
    assert "tone marks" in prompt if lang == "zh" else True

    msg = ai_prompt.build_messages(lang, "Small talk", [], "Hello", mode="reply")
    assert msg[0]["role"] == "system"
    assert marker in msg[0]["content"]


def test_build_messages_trims_history_to_last_12_and_appends_user():
    history = [
        {"role": "user" if index % 2 == 0 else "assistant", "content": f"msg-{index}"}
        for index in range(20)
    ]
    messages = ai_prompt.build_messages("it", "Al bar", history, "Ciao!", mode="reply")
    assert messages[0]["role"] == "system"
    assert "Al bar" in messages[0]["content"]
    assert len(messages) == 1 + 12 + 1
    assert messages[1] == {"role": "user", "content": "msg-8"}
    assert messages[12] == {"role": "assistant", "content": "msg-19"}
    assert messages[-1] == {"role": "user", "content": "Ciao!"}


def test_build_messages_open_mode_starts_scenario_conversation():
    messages = ai_prompt.build_messages("fi", "Kaupassa", [], None, mode="open")
    assert messages[0]["role"] == "system"
    assert "Finnish (fi)" in messages[0]["content"]
    assert "Kaupassa" in messages[0]["content"]
    assert messages[-1]["role"] == "user"
    assert "Start the conversation now in Finnish" in messages[-1]["content"]
    assert "ask one simple question" in messages[-1]["content"]


def test_opencode_prompt_context_and_fresh_history_only_when_fresh():
    history = [
        {"role": "user", "content": "Ciao"},
        {"role": "assistant", "content": "Buongiorno!"},
    ]
    normal = ai_prompt.build_opencode_prompt(
        "it", "Al bar", history, "Un caffè, per favore", mode="reply", fresh=False
    )
    assert "[Poly Potion tutor context]" in normal
    assert "target_language: Italian (it)" in normal
    assert "scenario: Al bar" in normal
    assert "romanization_required: no" in normal
    assert "Un caffè, per favore" in normal
    assert "Recent conversation so far" not in normal

    fresh = ai_prompt.build_opencode_prompt(
        "it", "Al bar", history, "Un caffè, per favore", mode="reply", fresh=True
    )
    assert "Recent conversation so far" in fresh
    assert "user: Ciao" in fresh
    assert "assistant: Buongiorno!" in fresh

    zh = ai_prompt.build_opencode_prompt("zh", "在咖啡馆", [], "你好", mode="reply", fresh=True)
    assert "romanization_required: yes" in zh
    assert '"Pinyin:"' in zh


def test_opencode_opener_prompt():
    prompt = ai_prompt.build_opencode_prompt("ru", "Знакомство", [], None, mode="open", fresh=True)
    assert "mode: open" in prompt
    assert 'romanization_required: yes' in prompt
    assert "Start the conversation now in Russian" in prompt
    assert "Знакомство" in prompt
    assert "Recent conversation so far" not in prompt


def test_feedback_prompts_include_exercise_context_and_user_answer():
    exercise = {
        "type": "write_short",
        "prompt": "Write 'Hi, how are you?' in Italian.",
        "answer": "Ciao, come stai?",
        "alternatives": ["Come stai?"],
        "explanation": "'Come stai?' is informal.",
        "payload": {"translation": "Hi, how are you?", "hint": "Ciao, come ..."},
    }
    messages = ai_prompt.build_feedback_messages("it", exercise, "ciao come stai")
    assert messages[0]["role"] == "system"
    assert "English" in messages[0]["content"]
    assert "2-3 short sentences" in messages[0]["content"]
    user_message = messages[1]["content"]
    assert "Write 'Hi, how are you?' in Italian." in user_message
    assert "Expected answer: Ciao, come stai?" in user_message
    assert "Come stai?" in user_message
    assert "'Come stai?' is informal." in user_message
    assert "Hi, how are you?" in user_message
    assert "Learner's answer: ciao come stai" in user_message

    prompt = ai_prompt.build_opencode_feedback_prompt("it", exercise, "ciao come stai")
    assert prompt.startswith("[FEEDBACK]\n\n")
    assert "[Poly Potion tutor context]" in prompt
    assert "mode: feedback" in prompt
    assert "English (the app's UI language)" in prompt
    assert "target-language form" in prompt
    assert "Write 'Hi, how are you?' in Italian." in prompt
    assert "Expected answer: Ciao, come stai?" in prompt
    assert "Learner's answer: ciao come stai" in prompt
    assert "2-3 short sentences" in prompt
