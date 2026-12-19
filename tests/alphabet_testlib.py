"""Generated Cyrillic alphabet content helpers for backend tests (temp copies only)."""

from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "content"
ALPHABET_LANGS = ("ru", "uk")

RU_LETTERS = [
    ("А", "а", "а", "a"),
    ("Б", "б", "бэ", "b"),
    ("В", "в", "вэ", "v"),
    ("Г", "г", "гэ", "g"),
    ("Д", "д", "дэ", "d"),
    ("Е", "е", "е", "ye"),
    ("Ё", "ё", "ё", "yo"),
    ("Ж", "ж", "жэ", "zh"),
    ("З", "з", "зэ", "z"),
    ("И", "и", "и", "i"),
    ("Й", "й", "и краткое", "y"),
    ("К", "к", "ка", "k"),
    ("Л", "л", "эль", "l"),
    ("М", "м", "эм", "m"),
    ("Н", "н", "эн", "n"),
    ("О", "о", "о", "o"),
    ("П", "п", "пэ", "p"),
    ("Р", "р", "эр", "r"),
    ("С", "с", "эс", "s"),
    ("Т", "т", "тэ", "t"),
    ("У", "у", "у", "u"),
    ("Ф", "ф", "эф", "f"),
    ("Х", "х", "ха", "kh"),
    ("Ц", "ц", "цэ", "ts"),
    ("Ч", "ч", "че", "ch"),
    ("Ш", "ш", "ша", "sh"),
    ("Щ", "щ", "ща", "shch"),
    ("Ъ", "ъ", "твёрдый знак", "hard sign"),
    ("Ы", "ы", "ы", "yery"),
    ("Ь", "ь", "мягкий знак", "soft sign"),
    ("Э", "э", "э", "e"),
    ("Ю", "ю", "ю", "yu"),
    ("Я", "я", "я", "ya"),
]

UK_LETTERS = [
    ("А", "а", "а", "a"),
    ("Б", "б", "бе", "b"),
    ("В", "в", "ве", "v"),
    ("Г", "г", "ге", "h"),
    ("Ґ", "ґ", "ґе", "g"),
    ("Д", "д", "де", "d"),
    ("Е", "е", "е", "e"),
    ("Є", "є", "є", "ye"),
    ("Ж", "ж", "же", "zh"),
    ("З", "з", "зе", "z"),
    ("И", "и", "и", "y"),
    ("І", "і", "і", "i"),
    ("Ї", "ї", "ї", "yi"),
    ("Й", "й", "йот", "y_short"),
    ("К", "к", "ка", "k"),
    ("Л", "л", "ел", "l"),
    ("М", "м", "ем", "m"),
    ("Н", "н", "ен", "n"),
    ("О", "о", "о", "o"),
    ("П", "п", "пе", "p"),
    ("Р", "р", "ер", "r"),
    ("С", "с", "ес", "s"),
    ("Т", "т", "те", "t"),
    ("У", "у", "у", "u"),
    ("Ф", "ф", "еф", "f"),
    ("Х", "х", "ха", "kh"),
    ("Ц", "ц", "це", "ts"),
    ("Ч", "ч", "че", "ch"),
    ("Ш", "ш", "ша", "sh"),
    ("Щ", "щ", "ща", "shch"),
    ("Ь", "ь", "м'який знак", "soft sign"),
    ("Ю", "ю", "ю", "yu"),
    ("Я", "я", "я", "ya"),
]

LETTERS_BY_LANG = {"ru": RU_LETTERS, "uk": UK_LETTERS}


def alphabet_letters_for(
    lang: str, count: int = 33, case_letters: int = 11
) -> list[dict]:
    specs = LETTERS_BY_LANG[lang]
    if count > len(specs):
        extra_needed = count - len(specs)
        specs = list(specs)
        for extra in range(extra_needed):
            specs.append(
                (
                    chr(0x0391 + extra),
                    chr(0x03B1 + extra),
                    f"extra {extra + 1}",
                    f"extra{extra + 1}",
                )
            )
    letters = []
    for idx, (upper, lower, name, latin) in enumerate(specs[:count], start=1):
        words = []
        for wi in (1, 2):
            target = f"{lower}word{idx}{wi}"
            translation = f"word meaning {idx}.{wi}"
            words.append(
                {
                    "target": target,
                    "romanization": f"{lang}rom word {idx}.{wi}",
                    "translation": translation,
                    "literal": f"{target} ({translation})",
                }
            )
        cases = []
        if idx <= case_letters:
            for ci in (1, 2):
                cases.append(
                    {
                        "id": f"{lang}.case.{idx}.{ci}",
                        "context": f"Context {idx}.{ci}",
                        "sound": f"{lang}-sound-{idx}-{ci}",
                        "rule": f"Rule for letter {lower} in case {ci}.",
                        "example": {
                            "target": f"Example sentence {idx}.{ci}.",
                            "translation": f"Example translation {idx}.{ci}.",
                            "literal": f"Example (example) sentence (sentence) {idx}.{ci}",
                            "romanization": f"{lang}rom sentence {idx}.{ci}.",
                        },
                    }
                )
        letter = {
            "id": f"{lang}.letter.{idx}",
            "lang": lang,
            "sort_order": idx,
            "upper": upper,
            "lower": lower,
            "name": name,
            "pronunciation": f"Pronounced like {latin} (example {idx})",
            "latin": latin,
            "words": words,
            "cases": cases,
        }
        if idx % 4 == 1:
            letter["note"] = f"Note for {lower}"
        letters.append(letter)
    return letters


def alphabet_document(
    lang: str, count: int = 33, case_letters: int = 11
) -> dict:
    return {
        "schema_version": 1,
        "title": f"{lang} alphabet title",
        "note": f"Intro note for {lang} alphabet.",
        "special_notes": [f"Special note {lang} 1", f"Special note {lang} 2"],
        "letters": alphabet_letters_for(lang, count, case_letters),
    }


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def copy_fixture(tmp_path: Path) -> Path:
    dest = tmp_path / f"content_alphabet_{uuid.uuid4().hex[:8]}"
    shutil.copytree(FIXTURE, dest)
    return dest


def write_alphabet_files(
    dest: Path,
    langs=ALPHABET_LANGS,
    count: int = 33,
    case_letters: int = 11,
) -> Path:
    for lang in langs:
        write_json(dest / lang / "alphabet.json", alphabet_document(lang, count, case_letters))
    return dest


def alphabet_content_copy(
    tmp_path: Path,
    langs=ALPHABET_LANGS,
    count: int = 33,
    case_letters: int = 11,
) -> Path:
    dest = copy_fixture(tmp_path)
    return write_alphabet_files(dest, langs=langs, count=count, case_letters=case_letters)
