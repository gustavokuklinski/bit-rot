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

DYNAMIC_QUEST_PATTERNS = [
    (
        re.compile(r'^Unexpected:\s*(.+)$', re.IGNORECASE),
        "Unexpected: [RANDOM_ITEM_NAME]",
        lambda m, trans: trans.replace("[RANDOM_ITEM_NAME]", tr('item', m.group(1).strip()))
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

    lang_dir = os.path.join(BASE_DIR, "data.rot", "lib", "data","lang")

    standard_files = [
        f"{lang_code}.json",
        f"{lang_code}_items.json",
        f"{lang_code}_clothes.json",
        f"{lang_code}_traits.json",
        f"{lang_code}_milestones.json",
        f"{lang_code}_npc_tips.json",
        f"{lang_code}_npc_chat.json",
        f"{lang_code}_quests.json"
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
    if cat == 'milestones':
        return 'milestone'
    if cat in ('quests', 'quest'):
        return 'quest'
    if cat in ('npc_tips', 'npc_chat', 'dialog', 'dialogs'):
        return 'dialog'
    return cat

def _parse_dialog_option_to_dict(opt):
    q = opt.get('player_question') or opt.get('q')
    tr_q = opt.get('translation_player_question') or opt.get('translation_q') or opt.get('translation_question')
    a = opt.get('npc_answer') or opt.get('a')
    tr_a = opt.get('translation_npc_answer') or opt.get('translation_a') or opt.get('translation_answer')
    tip = opt.get('tip')
    tr_tip = opt.get('translation_tip')

    if q and tr_q:
        translations.setdefault('dialog', {})[q] = str(tr_q)
    if a and tr_a:
        translations.setdefault('dialog', {})[a] = str(tr_a)
    if tip and tr_tip:
        translations.setdefault('dialog', {})[tip] = str(tr_tip)
        translations.setdefault('quest', {})[tip] = str(tr_tip)
        translations.setdefault('ui', {})[tip] = str(tr_tip)

def _parse_quest_node_to_dict(q_node):
    q_id = q_node.get('id')
    tr_id = q_node.get('translation_id') or q_node.get('translation_name') or q_node.get('translation')
    if q_id and tr_id:
        translations.setdefault('quest', {})[q_id] = str(tr_id)
        translations.setdefault('dialog', {})[q_id] = str(tr_id)
        translations.setdefault('ui', {})[q_id] = str(tr_id)
        if q_id.startswith("Quest:"):
            short_id = q_id[6:].strip()
            short_tr = str(tr_id)
            if short_tr.startswith("Quest:") or short_tr.startswith("Missão:"):
                short_tr = short_tr.split(":", 1)[1].strip()
            translations.setdefault('quest', {})[short_id] = str(short_tr)
            translations.setdefault('dialog', {})[short_id] = str(short_tr)
            translations.setdefault('ui', {})[short_id] = str(short_tr)
        elif q_id.startswith("Unexpected:"):
            short_id = q_id[11:].strip()
            short_tr = str(tr_id)
            if short_tr.startswith("Unexpected:") or short_tr.startswith("Inesperado:"):
                short_tr = short_tr.split(":", 1)[1].strip()
            translations.setdefault('quest', {})[short_id] = str(short_tr)
            translations.setdefault('dialog', {})[short_id] = str(short_tr)
            translations.setdefault('ui', {})[short_id] = str(short_tr)

    q_tip = q_node.get('tip')
    q_tr_tip = q_node.get('translation_tip')
    if q_tip and q_tr_tip:
        translations.setdefault('dialog', {})[q_tip] = str(q_tr_tip)
        translations.setdefault('quest', {})[q_tip] = str(q_tr_tip)
        translations.setdefault('ui', {})[q_tip] = str(q_tr_tip)

    for opt in q_node.get('options', []) or []:
        if isinstance(opt, dict):
            if 'player_question' in opt or 'npc_answer' in opt:
                _parse_dialog_option_to_dict(opt)
            else:
                _parse_quest_node_to_dict(opt)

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

        # 1. Parse Milestones
        if raw_cat == 'milestones' and isinstance(entries, list):
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                name = entry.get('name')
                tr_name = entry.get('translation_name') or entry.get('translation')
                msg = entry.get('message')
                tr_msg = entry.get('translation_message')

                if name and tr_name:
                    translations.setdefault('milestone', {})[name] = str(tr_name)
                    translations.setdefault('ui', {})[name] = str(tr_name)
                if msg and tr_msg:
                    translations.setdefault('milestone', {})[msg] = str(tr_msg)
                    translations.setdefault('ui', {})[msg] = str(tr_msg)
                    translations.setdefault('message', {})[msg] = str(tr_msg)
            continue

        # 2. Parse NPC Tips and NPC Chat
        # 2. Parse NPC Tips, NPC Chat, and standard dialog translation entries
        if raw_cat in ('npc_tips', 'npc_chat', 'dialog', 'dialogs') and isinstance(entries, list):
            for node in entries:
                if not isinstance(node, dict):
                    continue
                if isinstance(node.get('options'), list):
                    for opt in node['options']:
                        if isinstance(opt, dict):
                            _parse_dialog_option_to_dict(opt)
                else:
                    key = node.get('name') or node.get('id')
                    if not key:
                        continue
                    for attr_name, attr_val in node.items():
                        if attr_name in ('name', 'id') or attr_val is None:
                            continue
                        if attr_name.startswith('translation_'):
                            real_cat = _normalize_tr_category(attr_name.replace('translation_', ''))
                            translations.setdefault(real_cat, {})[key] = str(attr_val)
                        elif attr_name in ('translation', 'trans', 'value', 'text'):
                            translations.setdefault(cat_hint, {})[key] = str(attr_val)
            continue

        # 3. Parse Quests
        if raw_cat in ('quests', 'quest') and isinstance(entries, list):
            for q_root in entries:
                if not isinstance(q_root, dict):
                    continue
                # Process both static and dynamic quest templates
                for key in ('options', 'dynamic_options'):
                    nodes = q_root.get(key)
                    if isinstance(nodes, list):
                        for node in nodes:
                            if isinstance(node, dict):
                                _parse_quest_node_to_dict(node)
                
                # Also parse the root itself in case it's a single quest definition
                if 'id' in q_root:
                    _parse_quest_node_to_dict(q_root)
            continue

        # 4. Standard dictionaries and lists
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

    # 2b. Dynamic pattern matching for dynamic quests (uses JSON template translations)
    if category in ('quest', 'dialog', 'ui', 'message'):
        clean_key = str(key).strip()
        for regex, template_key, formatter in DYNAMIC_QUEST_PATTERNS:
            match = regex.match(clean_key)
            if match:
                translated_template = cat_dict.get(template_key) or translations.get('quest', {}).get(template_key)
                if translated_template:
                    return formatter(match, translated_template)

    # 3. Cross-category fallback for shared terms (dialog, quest, milestone, ui, message)
    if category in ('dialog', 'quest', 'milestone', 'ui', 'message'):
        for fallback_cat in ('dialog', 'quest', 'milestone', 'ui', 'message'):
            if fallback_cat != category:
                fallback_dict = translations.get(fallback_cat, {})
                if key in fallback_dict:
                    return fallback_dict[key]

    return key