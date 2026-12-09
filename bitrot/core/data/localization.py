# core/data/localization.py

import json
import os
import re
from core.data.config import BASE_DIR

translations = {}

# Dynamic item template keys matching your translation JSON definitions
DYNAMIC_ITEM_PATTERNS = [
    # 1. "Dungeon Sector {layer} {gx}_{gy}" -> "Dungeon Sector [LYR_N] [MAP_POS]"
    (
        re.compile(r'^Dungeon Sector\s+(\d+)\s+(\d+_\d+)$', re.IGNORECASE),
        "Dungeon Sector [LYR_N] [MAP_POS]",
        lambda m, trans: trans.replace("[LYR_N]", m.group(1)).replace("[MAP_POS]", m.group(2))
    ),
    # 2. "Dungeon Map {layer}" -> "Dungeon Map [LYR_N]"
    (
        re.compile(r'^Dungeon Map\s+(\d+)$', re.IGNORECASE),
        "Dungeon Map [LYR_N]",
        lambda m, trans: trans.replace("[LYR_N]", m.group(1))
    ),
    # 3. "Cartography Sector {gx}_{gy}" -> "Cartography Sector [MAP_POS]"
    (
        re.compile(r'^Cartography Sector\s+(\d+_\d+)$', re.IGNORECASE),
        "Cartography Sector [MAP_POS]",
        lambda m, trans: trans.replace("[MAP_POS]", m.group(1))
    )
]

def load_language(lang_code="pt_BR"):
    from core.systems.mod_manager import mod_manager
    global translations
    translations.clear()

    # Validate requested language against default ('en_US') + enabled language_* mods
    enabled_langs = mod_manager.get_enabled_languages()
    matched_code = next(
        (item['code'] for item in enabled_langs if item['code'].lower() == str(lang_code).lower()),
        None
    )
    if matched_code is None:
        matched_code = 'en_US'
        import core.data.config as config
        config.GAME_LANGUAGE = matched_code
    lang_code = matched_code

    lang_dir = os.path.join(BASE_DIR, "data.rot", "lib", "lang")

    standard_files = [
        f"{lang_code}.json",
        f"{lang_code}_items.json",
        f"{lang_code}_clothes.json",
        f"{lang_code}_traits.json"
    ]

    # Case-insensitive filename lookup in base lang_dir
    base_files_lower = {}
    if os.path.isdir(lang_dir):
        for fname in os.listdir(lang_dir):
            base_files_lower[fname.lower()] = os.path.join(lang_dir, fname)

    # 1. Parse base language files first as the baseline
    for filename in standard_files:
        base_path = os.path.join(lang_dir, filename)
        if not os.path.exists(base_path):
            base_path = base_files_lower.get(filename.lower(), base_path)
        if os.path.exists(base_path):
            try:
                _parse_json_to_dict(base_path)
            except Exception as e:
                print(f"[Localization] Error loading base language file {filename}: {e}")

    # 2. Parse mod translation files from lowest priority to highest priority
    # Reversed iteration guarantees the first (topmost) enabled mod gets final override on conflicts
    for mod_name in reversed(mod_manager.enabled_mods):
        mod_files = mod_manager.get_mod_translation_files(mod_name, lang_code)
        for filepath in mod_files:
            try:
                _parse_json_to_dict(filepath)
            except Exception as e:
                print(f"[Localization] Error loading mod translation file '{filepath}' from mod '{mod_name}': {e}")

def _normalize_tr_category(cat):
    if cat == 'type':
        return 'item_type'
    if cat == 'items':
        return 'item'
    if cat == 'clothes':
        return 'cloth'
    if cat == 'traits':
        return 'trait'
    return cat

def _parse_json_to_dict(filepath):
    global translations
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            raw_data = json.load(f)
    except Exception as e:
        print(f"[Localization] JSON parse error in {filepath}: {e}")
        return

    if not isinstance(raw_data, dict):
        return

    root = raw_data.get('language', raw_data)
    if not isinstance(root, dict):
        return

    for raw_cat, entries in root.items():
        if raw_cat == 'name' and isinstance(entries, str):
            continue

        cat_hint = _normalize_tr_category(raw_cat)

        if isinstance(entries, dict):
            for k, v in entries.items():
                if v is not None:
                    translations.setdefault(cat_hint, {})[k] = str(v)
                    if cat_hint == 'cloth':
                        translations.setdefault('item', {})[k] = str(v)
                    if raw_cat == 'cloth_id':
                        translations.setdefault('cloth_id', {})[k] = str(v)
                        translations.setdefault('ui', {})[k.capitalize()] = str(v).capitalize()
        elif isinstance(entries, list):
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                key = entry.get('name') or entry.get('id')
                if not key:
                    continue

                for attr_name, attr_val in entry.items():
                    if attr_name in ('name', 'id') or attr_val is None:
                        continue
                    if attr_name.startswith('translation_'):
                        real_cat = _normalize_tr_category(attr_name.replace('translation_', ''))
                        translations.setdefault(real_cat, {})[key] = str(attr_val)
                        if real_cat == 'cloth':
                            translations.setdefault('item', {})[key] = str(attr_val)
                        if raw_cat == 'cloth_id':
                            translations.setdefault('cloth_id', {})[key] = str(attr_val)
                            translations.setdefault('ui', {})[key.capitalize()] = str(attr_val).capitalize()
                    elif attr_name in ('translation', 'trans', 'value', 'text'):
                        translations.setdefault(cat_hint, {})[key] = str(attr_val)
                        if cat_hint == 'cloth':
                            translations.setdefault('item', {})[key] = str(attr_val)
                        if raw_cat == 'cloth_id':
                            translations.setdefault('cloth_id', {})[key] = str(attr_val)
                            translations.setdefault('ui', {})[key.capitalize()] = str(attr_val).capitalize()

def tr(category, key):
    """Translates a key within a given category, handling dynamic parameterized items."""
    if not key:
        return key

    cat_dict = translations.get(category, {})

    # 1. Fast direct lookup
    if key in cat_dict:
        return cat_dict[key]

    # 2. Dynamic pattern matching for item names and tips
    if category in ('item', 'tips'):
        clean_key = str(key).strip()
        for regex, template_key, formatter in DYNAMIC_ITEM_PATTERNS:
            match = regex.match(clean_key)
            if match:
                translated_template = cat_dict.get(template_key)
                if translated_template:
                    return formatter(match, translated_template)

    return key