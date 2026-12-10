"""slugify.py — deterministic ASCII ids for registry-like objects.

Cyrillic is transliterated, not translated: `Отцовский топор` becomes
`ottsovskiy-topor`. That is deliberately boring; callers that want an English
semantic id (`fathers-axe`) should pass an explicit id map. The important part
is that an importer never invents an opaque `item-0001`.
"""
from __future__ import annotations

import re

TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}

# Common gear words. The importer uses the first match as an English base;
# explicit `--id-map` always wins. This is a naming aid, not a translation.
ITEM_EN = {
    "топор": "axe", "меч": "sword", "копь": "spear", "копье": "spear",
    "кинжал": "dagger", "нож": "knife", "лук": "bow", "стрел": "arrows",
    "щит": "shield", "кольчуг": "mail", "доспех": "armor", "жилет": "vest",
    "плащ": "cloak", "одежд": "clothes", "сапог": "boots", "перчат": "gloves",
    "шлем": "helm", "верёв": "rope", "верев": "rope", "канат": "rope",
    "рюкзак": "backpack", "сумк": "bag", "мешок": "sack", "фляг": "waterskin",
    "паёк": "rations", "паек": "rations", "мясо": "meat", "сыр": "cheese",
    "хлеб": "bread", "спальник": "bedroll", "одеял": "blanket",
    "капкан": "trap", "свисток": "whistle", "флейт": "flute",
    "обруч": "bracelet", "кольцо": "ring", "амулет": "amulet",
    "котел": "pot", "котелок": "pot", "кружк": "mug", "факел": "torch",
    "свеч": "candle", "трут": "tinder", "огнив": "flint", "кремень": "flint",
    "шкур": "hide", "кож": "leather", "рог": "horn", "ключ": "key",
    "карта": "map", "письм": "letter", "записк": "note", "контракт": "contract",
    "документ": "document", "зелье": "potion", "снадоб": "potion",
    "деньг": "coins", "монет": "coins", "значок": "badge", "жетон": "token",
    "коз": "goats", "собак": "dog", "мул": "mule",
}


def english_item_base(text: str) -> str:
    low = (text or "").lower().replace("ё", "е")
    # Longest key first, so "котелок" wins over "котел".
    for key in sorted(ITEM_EN, key=len, reverse=True):
        if key.replace("ё", "е") in low:
            return ITEM_EN[key]
    return ""


def slugify(text: str, fallback: str = "item", max_len: int = 60) -> str:
    out = []
    for ch in (text or "").lower():
        if ch in TRANSLIT:
            out.append(TRANSLIT[ch])
        elif ch.isalnum() and ch.isascii():
            out.append(ch)
        else:
            out.append("-")
    slug = re.sub(r"-+", "-", "".join(out)).strip("-")
    if len(slug) > max_len:
        slug = slug[:max_len].rsplit("-", 1)[0].strip("-")
    return slug or fallback
