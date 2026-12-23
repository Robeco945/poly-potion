"""Enriched content copy for drill tests: full Russian pack lesson + script lesson.

The shared fixture keeps ru.l1 thin (2 items) and has no script lesson, so drill
tests copy tests/fixtures/content and extend the ru/zh packs with content that
mirrors the production shapes (ru.l1 greetings pack, ru.l0 Cyrillic script
lesson with items only, extra zh items so MC distractors exist).
"""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from helpers import read_json, write_json

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "content"

RU_L0_LESSON = {
    "id": "ru.l0",
    "unit_id": "ru.u1",
    "title": "Кириллица: читаем вслух",
    "subtitle": "Read the Russian alphabet and first words aloud",
    "type": "script",
    "cefr": "A0",
    "estimated_minutes": 10,
    "sort_order": 2,
}

RU_L0_ITEMS = [
    {"id": "ru.item.script.mama", "kind": "word", "target": "мама", "translation": "mum / mother", "literal": "мама (mum)", "romanization": "mama", "audio_text": "мама", "tags": ["script"], "notes": "All letters are familiar: м = m, а = a.", "lesson_id": "ru.l0", "sort_order": 1},
    {"id": "ru.item.script.papa", "kind": "word", "target": "папа", "translation": "dad / father", "literal": "папа (dad)", "romanization": "papa", "audio_text": "папа", "tags": ["script"], "notes": "п = p, а = a.", "lesson_id": "ru.l0", "sort_order": 2},
    {"id": "ru.item.script.dom", "kind": "word", "target": "дом", "translation": "house", "literal": "дом (house)", "romanization": "dom", "audio_text": "дом", "tags": ["script"], "notes": "д = d, о = o, м = m.", "lesson_id": "ru.l0", "sort_order": 3},
    {"id": "ru.item.script.kot", "kind": "word", "target": "кот", "translation": "cat", "literal": "кот (cat)", "romanization": "kot", "audio_text": "кот", "tags": ["script"], "notes": "к = k, о = o, т = t.", "lesson_id": "ru.l0", "sort_order": 4},
    {"id": "ru.item.script.da", "kind": "word", "target": "да", "translation": "yes", "literal": "да (yes)", "romanization": "da", "audio_text": "да", "tags": ["script"], "notes": "д = d, а = a.", "lesson_id": "ru.l0", "sort_order": 5},
    {"id": "ru.item.script.net", "kind": "word", "target": "нет", "translation": "no", "literal": "нет (no)", "romanization": "net", "audio_text": "нет", "tags": ["script"], "notes": "н looks like Latin H but sounds like n!", "lesson_id": "ru.l0", "sort_order": 6},
    {"id": "ru.item.script.privet", "kind": "word", "target": "привет", "translation": "hi", "literal": "привет (hi)", "romanization": "privet", "audio_text": "привет", "tags": ["script"], "notes": "р = r (false friend), в = v.", "lesson_id": "ru.l0", "sort_order": 7},
]

RU_L1_EXTRA_ITEMS = [
    {"id": "ru.item.zdravstvuyte", "kind": "word", "target": "Здравствуйте", "translation": "Hello (formal / to strangers)", "literal": "Здравствуйте (hello)", "romanization": "zdravstvuyte", "audio_text": "Здравствуйте", "tags": ["greeting"], "notes": "Formal or plural; safe with anyone.", "pack_id": "ru.pack.greetings", "lesson_id": "ru.l1", "sort_order": 3},
    {"id": "ru.item.dobryy-den", "kind": "phrase", "target": "Добрый день", "translation": "Good afternoon / Hello", "literal": "Добрый (good) день (day)", "romanization": "dobryy den", "audio_text": "Добрый день", "tags": ["greeting"], "notes": "Polite daytime greeting.", "pack_id": "ru.pack.greetings", "lesson_id": "ru.l1", "sort_order": 4},
    {"id": "ru.item.kak-dela", "kind": "phrase", "target": "Как дела?", "translation": "How are you?", "literal": "Как (how) дела (things)", "romanization": "kak dela", "audio_text": "Как дела?", "tags": ["greeting"], "notes": "Informal; literally 'how are things?'", "pack_id": "ru.pack.greetings", "lesson_id": "ru.l1", "sort_order": 5},
    {"id": "ru.item.khorosho", "kind": "phrase", "target": "Хорошо, спасибо", "translation": "Good, thank you", "literal": "Хорошо (good) спасибо (thank you)", "romanization": "khorosho, spasibo", "audio_text": "Хорошо, спасибо", "tags": ["greeting"], "notes": "Or 'Отлично!' (otlichno) = Great!", "pack_id": "ru.pack.greetings", "lesson_id": "ru.l1", "sort_order": 6},
    {"id": "ru.item.kak-vas-zovut", "kind": "phrase", "target": "Как вас зовут?", "translation": "What is your name? (formal)", "literal": "Как (how) вас (you-formal-ACC) зовут (call)", "romanization": "kak vas zovut", "audio_text": "Как вас зовут?", "tags": ["intro"], "notes": "Informal: 'Как тебя зовут?' (kak tebya zovut).", "pack_id": "ru.pack.greetings", "lesson_id": "ru.l1", "sort_order": 7},
    {"id": "ru.item.menya-zovut", "kind": "sentence", "target": "Меня зовут Роберто.", "translation": "My name is Roberto.", "literal": "Меня (me-ACC) зовут (call) Роберто (Roberto)", "romanization": "menya zovut Roberto", "audio_text": "Меня зовут Роберто.", "tags": ["intro"], "notes": "Literally 'they call me...'.", "pack_id": "ru.pack.greetings", "lesson_id": "ru.l1", "sort_order": 8},
    {"id": "ru.item.ochen-priyatno", "kind": "phrase", "target": "Очень приятно", "translation": "Nice to meet you", "literal": "Очень (very) приятно (pleasant)", "romanization": "ochen priyatno", "audio_text": "Очень приятно", "tags": ["greeting"], "notes": "Standard reply when introduced.", "pack_id": "ru.pack.greetings", "lesson_id": "ru.l1", "sort_order": 9},
    {"id": "ru.item.do-svidaniya", "kind": "phrase", "target": "До свидания", "translation": "Goodbye", "literal": "До (until) свидания (meeting-GEN)", "romanization": "do svidaniya", "audio_text": "До свидания", "tags": ["greeting"], "notes": "Informal: 'Пока!' (poka) = bye.", "pack_id": "ru.pack.greetings", "lesson_id": "ru.l1", "sort_order": 10},
]

RU_GRAMMAR_L1B = {
    "id": "ru.gram.l1b",
    "lesson_id": "ru.l1",
    "title": "Introducing yourself",
    "explanation": "Как вас зовут? (formal) and Как тебя зовут? (informal) both mean 'What is your name?'. The answer uses Меня зовут + name — literally 'they call me ...'. Очень приятно is the standard 'nice to meet you' reply.",
    "examples": [
        {"target": "Как вас зовут?", "translation": "What is your name? (formal)", "romanization": "kak vas zovut", "literal": "Как (how) вас (you-formal-ACC) зовут (call)"},
        {"target": "Меня зовут Роберто.", "translation": "My name is Roberto.", "romanization": "menya zovut Roberto", "literal": "Меня (me-ACC) зовут (call) Роберто (Roberto)"},
        {"target": "Очень приятно.", "translation": "Nice to meet you.", "romanization": "ochen priyatno", "literal": "Очень (very) приятно (pleasant)"}
    ],
    "sort_order": 2,
}

ZH_EXTRA_ITEMS = [
    {"id": "zh.item.zaijian", "kind": "phrase", "target": "再见", "translation": "Goodbye", "literal": "再 (again) 见 (see)", "romanization": "zàijiàn", "audio_text": "再见", "tags": ["greeting"], "pack_id": "zh.pack.greetings", "lesson_id": "zh.l1", "sort_order": 3},
    {"id": "zh.item.duibuqi", "kind": "phrase", "target": "对不起", "translation": "Sorry", "literal": "对 (correct) 不 (not) 起 (rise)", "romanization": "duìbuqǐ", "audio_text": "对不起", "tags": ["polite"], "pack_id": "zh.pack.greetings", "lesson_id": "zh.l1", "sort_order": 4},
]


def drills_content_copy(tmp_path: Path) -> Path:
    dest = tmp_path / f"drills_content_{uuid.uuid4().hex[:8]}"
    shutil.copytree(FIXTURE, dest)

    ru_path = dest / "ru" / "pack.json"
    ru = read_json(ru_path)
    ru["lessons"].append(RU_L0_LESSON)
    ru["items"].extend(RU_L0_ITEMS)
    ru["items"].extend(RU_L1_EXTRA_ITEMS)
    ru["grammar_points"].append(RU_GRAMMAR_L1B)
    write_json(ru_path, ru)

    zh_path = dest / "zh" / "pack.json"
    zh = read_json(zh_path)
    zh["items"].extend(ZH_EXTRA_ITEMS)
    write_json(zh_path, zh)
    return dest
