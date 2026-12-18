# core/ui/helpers/select_character.py

import os
import json
import random
import pygame
import uuid
from types import SimpleNamespace
from faker import Faker

import core.data.config
from core.data.config import (
    GAME_WIDTH, GAME_HEIGHT, UI_SCALE, TILE_SIZE, WHITE, GRAY, DARK_GRAY,
    GRAY_10, GRAY_22, GRAY_25, GRAY_32, GRAY_35, GRAY_45, GRAY_50, GRAY_55,
    GRAY_60, GRAY_70, GRAY_80, GRAY_150, GRAY_160, GRAY_180, GOLD,
    GREEN, RED, YELLOW, CRIMSON_RED, SADDLE_BROWN, STEEL_BLUE, TEAL_BLUE,
    AZURE_BLUE, PASTEL_GREEN, SALMON_RED, LIGHT_BLUE,
    NATURAL_HAIR_COLORS, CLOTHING_COLORS, font_16, font_14, font_12,
    SPRITE_PATH, BASE_DIR, get_writable_dir
)

from core.data.localization import tr
from core.entities.item.item import Item
from core.entities.item.item_data import ITEM_TEMPLATES
from core.entities.item.item_factory import get_tinted_sprite
from core.ui.tooltip import draw_tooltip
from core.ui.helpers.trait_config_loader import TRAIT_DEFINITIONS
from core.systems.save_manager import delete_pending_world_save

fake = Faker()
_cloth_item_cache = {}
_base_player_sprite = None
_base_face_cache = {}
_char_preview_cache = {}

# Strictly allow ONLY these generic clothes to be tinted
TINTABLE_CLOTHES = {"tshirt", "pants", "jacket", "shoes", "sneakers"}

HAIR_STYLES = ['Bald', 'Mowalk', 'Cut', 'Crew', 'Long']



def load_player_builds():
    """Dynamically loads player build classes from JSON files in player_builds/."""
    classes = []
    builds_dir = os.path.join(BASE_DIR, "data.rot", "lib", "data", "player_builds")
    
    if os.path.exists(builds_dir):
        for filename in os.listdir(builds_dir):
            if filename.endswith(".json"):
                filepath = os.path.join(builds_dir, filename)
                try:
                    with open(filepath, "r", encoding="utf-8") as f:
                        data = json.load(f)

                    raw_builds = data.get("player_builds", {})
                    # Support single build per file or a collection of builds
                    if not raw_builds and ("name" in data or "clothes" in data):
                        raw_builds = {os.path.splitext(filename)[0]: data}

                    for cid, b_info in raw_builds.items():
                        name = b_info.get('name', cid.capitalize())
                        subtitle = b_info.get('subtitle', "")
                        desc = b_info.get('description', "")
                        profession = b_info.get('profession', "")  # <-- Extracted profession

                        raw_color = b_info.get('color', b_info.get('accent', list(WHITE)))
                        if isinstance(raw_color, (list, tuple)) and len(raw_color) >= 3:
                            accent = tuple(int(p) for p in raw_color[:3])
                        else:
                            accent = WHITE

                        raw_clothes = b_info.get('clothes', {})
                        if isinstance(raw_clothes, dict):
                            clothes_list = list(raw_clothes.values())
                            clothes_dict = dict(raw_clothes)
                        elif isinstance(raw_clothes, list):
                            clothes_list = list(raw_clothes)
                            clothes_dict = {}
                        else:
                            clothes_list = []
                            clothes_dict = {}

                        raw_items = b_info.get('items', [])
                        items_list = list(raw_items) if isinstance(raw_items, list) else []

                        classes.append({
                            'id': cid,
                            'name': name,
                            'subtitle': subtitle,
                            'description': desc,
                            'accent': accent,
                            'color': accent,
                            'profession': profession,  # <-- Stored in class definition
                            'clothes': clothes_list,
                            'clothes_dict': clothes_dict,
                            'items': items_list
                        })
                except Exception as e:
                    print(f"[SelectCharacter] Error loading build {filename}: {e}")

    if not classes:
        print("[SelectCharacter] No valid JSON player builds found.")

    classes.sort(key=lambda x: x['name'])
    return classes


# Initialize the classes directly
CHARACTER_CLASSES = load_player_builds()

# Baseline thematic colors ONLY for Tshirt, Pants, Jacket, Shoes, Sneakers
DEFAULT_TINTABLE_COLORS = {
    'rsf': {'feet': GRAY_50, 'legs': GRAY_50, 'arms': SADDLE_BROWN},
    'civilian': {'feet': CRIMSON_RED, 'body': STEEL_BLUE},
    'doctor': {'feet': GRAY_50, 'body': TEAL_BLUE}
}

def is_tintable_cloth(item_name):
    """Checks if an item is strictly Tshirt, Pants, Jacket, Shoes, or Sneakers."""
    if not item_name: return False
    return item_name.lower().strip() in TINTABLE_CLOTHES

def _get_base_player_sprite():
    """Loads and caches the default 16x16 base player sprite."""
    global _base_player_sprite
    if _base_player_sprite is not None:
        return _base_player_sprite
    path = os.path.join(SPRITE_PATH, "player", "player.png")
    if os.path.exists(path):
        try:
            img = pygame.image.load(path).convert_alpha()
            _base_player_sprite = pygame.transform.scale(img, (TILE_SIZE, TILE_SIZE))
            return _base_player_sprite
        except Exception as e:
            print(f"[SelectCharacter] Error loading base player sprite: {e}")
    _base_player_sprite = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
    _base_player_sprite.fill(AZURE_BLUE)
    return _base_player_sprite


def _get_base_face_sprite(face_spec=None):
    """Loads and caches the base player face sprite."""
    spec = face_spec or "player_face.png"
    if spec in _base_face_cache:
        return _base_face_cache[spec]

    from core.systems.mod_manager import mod_manager
    clean = str(spec).replace("\\", "/").lstrip("/")
    if clean.startswith("player/"):
        clean = clean[len("player/"):]

    candidates = [
        mod_manager.get_override_path(os.path.join(SPRITE_PATH, "player", clean)),
        mod_manager.get_override_path(os.path.join(SPRITE_PATH, clean)),
        mod_manager.get_override_path(os.path.join(SPRITE_PATH, "player", "player_face.png")),
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                img = pygame.image.load(path).convert_alpha()
                _base_face_cache[spec] = img
                return img
            except Exception as e:
                print(f"[SelectCharacter] Error loading base face sprite '{path}': {e}")

    _base_face_cache[spec] = None
    return None


def _find_cloth_item(name):
    """Safely retrieves a clothing item instance with common alias fallbacks."""
    if name in _cloth_item_cache:
        return _cloth_item_cache[name]

    item = Item.create_from_name(name)
    _cloth_item_cache[name] = item
    return item


def _get_candidate_head_equips():
    """Finds all casual head equips (caps, beanies, hats) for builds without head gear."""
    if not ITEM_TEMPLATES:
        Item.load_item_templates()

    candidates = []
    for name, tmpl in ITEM_TEMPLATES.items():
        if tmpl.get('type') == 'cloth':
            props = tmpl.get('properties', {})
            slot = props.get('slot', {}).get('value') or tmpl.get('slot')
            if slot == 'head' and not name.startswith("Empty"):
                candidates.append(name)

    light_heads = [h for h in candidates if 'helmet' not in h.lower() and 'baret' not in h.lower()]
    return light_heads if light_heads else (candidates if candidates else ["Baseball Cap", "Beanie"])


def init_class_dynamic_gear():
    """Generates random hair, hair colors, and head equipment for builds without head equips."""
    gear = {}
    head_candidates = _get_candidate_head_equips()

    for c in CHARACTER_CLASSES:
        cid = c['id']
        clothes_list = list(c['clothes'])

        # Check if already has a head item
        has_head = False
        for it_name in clothes_list:
            it = _find_cloth_item(it_name)
            if it and getattr(it, 'slot', '') == 'head':
                has_head = True
                break

        added_head = None
        if not has_head and head_candidates:
            added_head = random.choice(head_candidates)
            clothes_list.append(added_head)

        hair_style = random.choice(HAIR_STYLES)
        clothes_list.insert(0, hair_style)

        gear[cid] = {
            'clothes': clothes_list,
            'hair': hair_style,
            'added_head': added_head,
            'hair_color': random.choice(NATURAL_HAIR_COLORS)
        }
    return gear


def init_class_colors(dynamic_gear=None, randomize=False):
    """Initializes colors ONLY for Tshirt, Pants, Jacket, Shoes, Sneakers, and Hair."""
    colors = {}
    for c in CHARACTER_CLASSES:
        cid = c['id']
        base = DEFAULT_TINTABLE_COLORS.get(cid, {}).copy()

        all_gear = c['clothes']
        if dynamic_gear and cid in dynamic_gear:
            all_gear = dynamic_gear[cid]['clothes']

        tintable_slots = set()
        for it_name in all_gear:
            if is_tintable_cloth(it_name):
                it = _find_cloth_item(it_name)
                if it and getattr(it, 'slot', None):
                    tintable_slots.add(it.slot)

        if randomize:
            for slot in tintable_slots:
                base[slot] = random.choice(CLOTHING_COLORS)
        else:
            for slot in tintable_slots:
                if slot not in base:
                    base[slot] = random.choice(CLOTHING_COLORS)

        if dynamic_gear and cid in dynamic_gear:
            base['hair'] = dynamic_gear[cid]['hair_color']
        else:
            base['hair'] = random.choice(NATURAL_HAIR_COLORS)

        colors[cid] = base
    return colors


def resolve_profession(prof_identifier):
    """
    Finds the trait ID and definition for a profession specified in player_builds.
    Matches by ID or by 'name' attribute from traits.json (case-insensitive).
    """
    if not prof_identifier or not TRAIT_DEFINITIONS:
        return None, None

    target = str(prof_identifier).strip().lower()
    target_norm = target.replace('_', ' ')

    # 1. Match by trait ID
    for t_id, t_data in TRAIT_DEFINITIONS.items():
        if t_id.lower() == target or t_id.lower().replace('_', ' ') == target_norm:
            return t_id, t_data

    # 2. Match by 'name' from traits.json
    for t_id, t_data in TRAIT_DEFINITIONS.items():
        t_name = str(t_data.get('name', '')).strip().lower()
        if t_name == target or t_name.replace('_', ' ') == target_norm:
            return t_id, t_data

    return None, None

def get_build_profession(class_def):
    """Returns (profession_id, profession_display_name) for a build class."""
    raw = class_def.get('profession', '')
    if not raw:
        return None, None
    prof_id, prof_data = resolve_profession(raw)
    if prof_id and prof_data:
        return prof_id, prof_data.get('name', prof_id)
    return raw, raw

def generate_random_traits(profession_id=None):
    """Generates balanced 4 traits (2 positive, 2 negative) and includes the profession if defined."""
    available = {k: v for k, v in TRAIT_DEFINITIONS.items() if not v.get('is_profession', False)}
    if not available:
        return [profession_id] if profession_id else []

    chosen = []
    disabled = set()

    # If this build has a profession from traits.json, add it first and record its conflicts
    if profession_id and profession_id in TRAIT_DEFINITIONS:
        chosen.append(profession_id)
        prof_data = TRAIT_DEFINITIONS[profession_id]
        for c in prof_data.get('conflicts', []):
            disabled.add(c)
        disabled.add(profession_id)

    pos_traits = [k for k, v in available.items() if v.get('cost', 0) > 0 and k not in disabled]
    neg_traits = [k for k, v in available.items() if v.get('cost', 0) < 0 and k not in disabled]

    random.shuffle(pos_traits)
    random.shuffle(neg_traits)

    # 1. Roll 2 Positive Traits
    for t_id in pos_traits:
        if len([t for t in chosen if t in available and available[t].get('cost', 0) > 0]) >= 2:
            break
        if t_id not in disabled:
            chosen.append(t_id)
            disabled.add(t_id)
            for c in available[t_id].get('conflicts', []):
                disabled.add(c)

    # 2. Roll 2 Negative Traits
    for t_id in neg_traits:
        if len([t for t in chosen if t in available and available[t].get('cost', 0) < 0]) >= 2:
            break
        if t_id not in disabled:
            chosen.append(t_id)
            disabled.add(t_id)
            for c in available[t_id].get('conflicts', []):
                disabled.add(c)

    return chosen

def init_all_class_traits():
    """Rolls traits independently for each class, including its configured profession from traits.json."""
    traits_map = {}
    for c in CHARACTER_CLASSES:
        prof_id, _ = get_build_profession(c)
        traits_map[c['id']] = generate_random_traits(profession_id=prof_id)
    return traits_map


def _render_paper_doll(class_id, clothes_names, class_colors=None, size=(48, 48)):
    """Renders composite layered pixel art. Strictly tints ONLY hair and specified clothes."""
    colors_key = tuple(sorted((class_colors or {}).items()))
    clothes_key = tuple(clothes_names)
    cache_key = (class_id, clothes_key, colors_key, size)
    if cache_key in _char_preview_cache:
        return _char_preview_cache[cache_key]

    base = _get_base_player_sprite()
    surf = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
    if base:
        surf.blit(base, (0, 0))

    if class_id != 'custom':
        layer_order = ['hair', 'feet', 'legs', 'body', 'arms', 'hands', 'facial', 'head']
        resolved_items = []
        for name in clothes_names:
            it = _find_cloth_item(name)
            if it:
                resolved_items.append(it)

        # Check hide_cloth rules (e.g. helmets hiding hair, masks hiding facial)
        hidden_slots = set()
        for it in resolved_items:
            tmpl = ITEM_TEMPLATES.get(it.name)
            props = tmpl.get('properties', {}) if tmpl else getattr(it, 'properties', {})
            if props and 'hide_cloth' in props:
                hidden_slots.update(str(s).strip().lower() for s in props['hide_cloth'])

        def _layer_rank(it):
            slot = str(getattr(it, 'slot', '') or '').strip().lower()
            return layer_order.index(slot) if slot in layer_order else 99

        resolved_items.sort(key=_layer_rank)

        for it in resolved_items:
            slot = str(getattr(it, 'slot', '') or '').strip().lower()
            if slot in hidden_slots:
                continue

            img = getattr(it, 'base_image', None) or getattr(it, 'image', None)
            if img:
                color = None
                if slot == 'hair':
                    color = (class_colors or {}).get('hair')
                elif is_tintable_cloth(it.name):
                    color = (class_colors or {}).get(slot)

                # Strictly tint only if allowed and not white
                if color and color != WHITE:
                    img = get_tinted_sprite(img, it.name, color)
                surf.blit(img, (0, 0))

    scaled = pygame.transform.scale(surf, size)
    _char_preview_cache[cache_key] = scaled
    return scaled


def _render_face_doll(class_id, clothes_names, class_colors=None, face_spec=None, size=(48, 48)):
    """Renders the character face portrait with clothing face overlays, respecting hide_cloth."""
    colors_key = tuple(sorted((class_colors or {}).items()))
    clothes_key = tuple(clothes_names)
    cache_key = ('face', class_id, clothes_key, colors_key, face_spec, size)
    if cache_key in _char_preview_cache:
        return _char_preview_cache[cache_key]

    face_base = _get_base_face_sprite(face_spec)
    if face_base is not None:
        surf = pygame.transform.scale(face_base, size).convert_alpha()
    else:
        base = _get_base_player_sprite()
        surf = pygame.transform.scale(base, size).convert_alpha()

    if class_id != 'custom':
        layer_order = ['hair', 'feet', 'legs', 'body', 'arms', 'hands', 'facial', 'head']
        resolved_items = []
        for name in clothes_names:
            it = _find_cloth_item(name)
            if it:
                resolved_items.append(it)

        hidden_slots = set()
        for it in resolved_items:
            tmpl = ITEM_TEMPLATES.get(it.name)
            props = tmpl.get('properties', {}) if tmpl else getattr(it, 'properties', {})
            if props and 'hide_cloth' in props:
                hidden_slots.update(str(s).strip().lower() for s in props['hide_cloth'])

        def _layer_rank(it):
            slot = str(getattr(it, 'slot', '') or '').strip().lower()
            return layer_order.index(slot) if slot in layer_order else 99

        resolved_items.sort(key=_layer_rank)

        for it in resolved_items:
            slot = str(getattr(it, 'slot', '') or '').strip().lower()
            if slot in hidden_slots:
                continue
            if getattr(it, 'item_type', '') in ('container', 'container_disposable'):
                continue

            face_img = getattr(it, 'base_face_image', None) or getattr(it, 'face_image', None)
            if face_img:
                color = None
                if slot == 'hair':
                    color = (class_colors or {}).get('hair')
                elif is_tintable_cloth(it.name):
                    color = (class_colors or {}).get(slot)

                if color and color != WHITE:
                    face_img = get_tinted_sprite(face_img, f"{it.name}__face", color)

                scaled_face = face_img if face_img.get_size() == size else pygame.transform.scale(face_img, size)
                surf.blit(scaled_face, (0, 0))

    _char_preview_cache[cache_key] = surf
    return surf


def _start_with_class(game, state, class_def):
    """Initializes player data, clothes with specific colors, starter items, and starts the game."""
    final_player_data = state['base_data'].copy()
    final_player_data['player_id'] = str(uuid.uuid4())
    final_player_data['name'] = state.get('player_name', "Survivor")
    final_player_data['sex'] = state['base_data'].get('sex', 'Male')

    clothes_slots = state.get('clothes_slots', ['hair', 'head', 'legs', 'feet', 'body', 'util', 'arms', 'hands', 'facial'])
    chosen_clothes = {slot: "None" for slot in clothes_slots}

    # 1. Apply slot-mapped clothes directly from the JSON definition
    if class_def.get('clothes_dict'):
        for slot, c_name in class_def['clothes_dict'].items():
            if slot in chosen_clothes:
                chosen_clothes[slot] = c_name

    # 2. Overlay dynamic gear (hair, procedural head equips)
    active_gear = state.get('class_dynamic_gear', {}).get(class_def['id'], {})
    active_clothes = active_gear.get('clothes', class_def.get('clothes', []))

    for c_name in active_clothes:
        it = _find_cloth_item(c_name)
        if it:
            slot = getattr(it, 'slot', None)
            if not slot:
                nl = c_name.lower()
                if c_name in HAIR_STYLES: slot = 'hair'
                elif 'helmet' in nl or 'baret' in nl or 'beret' in nl or 'cap' in nl or 'beanie' in nl or 'hat' in nl: slot = 'head'
                elif 'boots' in nl or 'shoes' in nl or 'sneakers' in nl: slot = 'feet'
                elif 'pants' in nl or 'shorts' in nl or 'jeans' in nl: slot = 'legs'
                elif 'tshirt' in nl: slot = 'body'
                elif 'jacket' in nl: slot = 'arms'
                elif 'gloves' in nl: slot = 'hands'
                elif 'mask' in nl: slot = 'facial'
            if slot and slot in chosen_clothes:
                chosen_clothes[slot] = it.name

    final_player_data['clothes'] = chosen_clothes

    # Colors: ONLY hair and Tshirt, Pants, Jacket, Shoes, Sneakers receive custom tints
    class_colors = state.get('class_colors', {}).get(class_def['id'], {})
    final_colors = {slot: WHITE for slot in clothes_slots}

    if 'hair' in class_colors:
        final_colors['hair'] = class_colors['hair']

    for slot, item_name in chosen_clothes.items():
        if is_tintable_cloth(item_name) and slot in class_colors:
            final_colors[slot] = class_colors[slot]

    final_player_data['clothes_colors'] = final_colors

    # Assign uniquely rolled traits
    class_traits = state.get('class_traits', {}).get(class_def['id'], [])
    final_player_data['traits'] = list(class_traits)

    # Transfer starting stats from traits (like drugs: 100 for Drunk)
    if 'stats' not in final_player_data:
        final_player_data['stats'] = {}

    for t_name in final_player_data['traits']:
        t_def = TRAIT_DEFINITIONS.get(t_name, {})
        for s_key, s_val in t_def.get('stats', {}).items():
            if s_key == 'drugs':
                final_player_data['stats']['drugs'] = max(
                    float(final_player_data['stats'].get('drugs', 0.0)),
                    float(s_val)
                )

    # Store profession identifier
    prof_id, prof_name = get_build_profession(class_def)
    if prof_id:
        final_player_data['profession'] = prof_name

    # Starter Inventory Items
    starter_items = list(class_def.get('items', []))
    final_player_data['initial_loot'] = starter_items

    # Calculate starting attribute levels from traits
    final_attrs = {k: (v.copy() if isinstance(v, dict) else v) for k, v in state['base_data']['attributes'].items()}
    for t_name in final_player_data['traits']:
        t_def = TRAIT_DEFINITIONS.get(t_name, {})
        if 'starting_levels' in t_def:
            for attr, val in t_def['starting_levels'].items():
                if attr in final_attrs:
                    cur = final_attrs[attr]
                    if isinstance(cur, dict):
                        cur['level'] = max(0, cur.get('level', 0) + val)
                    else:
                        final_attrs[attr] = max(0, cur + val)

    # Ensure no attribute starts below 0
    for attr in final_attrs:
        if isinstance(final_attrs[attr], dict):
            final_attrs[attr]['level'] = max(0, final_attrs[attr].get('level', 0))
        else:
            final_attrs[attr] = max(0, int(final_attrs[attr]))

    final_player_data['attributes'] = final_attrs

    # Visuals and Audio
    base_vis = state.get('base_data', {}).get('visuals', {})
    final_player_data['visuals'] = {
        'center': base_vis.get('center', 'player.png'),
        'left': base_vis.get('left', 'player_left.png'),
        'right': base_vis.get('right', 'player_right.png')
    }
    if base_vis.get('face'):
        final_player_data['visuals']['face'] = base_vis['face']
    final_player_data['sounds'] = {'steps': 'steps.ogg'}

    # Save and launch environment
    w_state = getattr(game, 'world_setup_state', {})
    preset_to_load = state.get('selected_config_preset') or w_state.get('selected_config_preset', 'world')

    final_mode = state.get('chosen_mode') or w_state.get('chosen_mode') or getattr(game, 'game_mode', None) or 'new_game'
    final_player_data['game_mode'] = final_mode

    save_folder = state.get('respawn_save_folder') or state.get('save_folder_name') or w_state.get('save_folder_name') or getattr(game, 'current_save_folder_name', None)
    
    world_data = w_state.get('world_data') or state.get('world_data')

    if not save_folder and not state.get('respawn_save_folder'):
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        save_folder = f"save_{final_mode}_{timestamp}"
        save_path = os.path.join(get_writable_dir(), "data.rot", "save", "game", save_folder)
        os.makedirs(save_path, exist_ok=True)
        world_json_path = os.path.join(save_path, "world.json")
        if not world_data:
            from core.ui.helpers.trait_config_loader import load_config_data
            world_data = load_config_data(core.data.config.get_world_config_path("world"))
        from core.ui.helpers.trait_config_loader import save_config_json
        save_config_json(world_data, world_json_path)
    elif save_folder:
        save_path = os.path.join(get_writable_dir(), "data.rot", "save", "game", save_folder)
        world_json_path = os.path.join(save_path, "world.json")
    else:
        world_json_path = None

    if world_json_path and os.path.exists(world_json_path):
        core.data.config.load_settings(world_json_path)

    game.current_save_folder_name = save_folder
    final_player_data['save_folder_name'] = save_folder
    final_player_data['world_json_path'] = world_json_path
    final_player_data['selected_config_preset'] = preset_to_load
    final_player_data['game_settings'] = world_data

    if state.get('respawn_save_folder'):
        final_player_data['respawn_save_folder'] = state['respawn_save_folder']

    raw_seed = state.get('world_seed', "").strip()
    chunks = core.data.config.MAP_CHUNKS
    if not raw_seed.startswith(f"{chunks}-"):
        world_seed = f"{chunks}-{raw_seed}"
    else:
        world_seed = raw_seed
    final_player_data['world_seed'] = world_seed

    game.loading_data = final_player_data
    game.game_state = 'LOADING'
    game.loading_done = False

def draw_select_character_screen(game, state, mouse_pos):
    scale = UI_SCALE
    def S(val): return int(val * scale)

    center_x = GAME_WIDTH // 2

    # Initialize traits, dynamic gear (hair & head), colors, and identity states
    if 'class_traits' not in state or not isinstance(state.get('class_traits'), dict):
        state['class_traits'] = init_all_class_traits()
    else:
        for c in CHARACTER_CLASSES:
            if c['id'] not in state['class_traits']:
                prof_id, _ = get_build_profession(c)
                state['class_traits'][c['id']] = generate_random_traits(profession_id=prof_id)

    if 'class_dynamic_gear' not in state:
        state['class_dynamic_gear'] = init_class_dynamic_gear()

    if 'class_colors' not in state:
        state['class_colors'] = init_class_colors(state['class_dynamic_gear'])

    if 'char_carousel_index' not in state:
        state['char_carousel_index'] = 0
    if 'player_name' not in state or not state['player_name']:
        state['player_name'] = fake.name_male()

    # --- ELEMENT SIZES & VERTICAL CENTERING ---
    title_text = font_16.render(tr('ui', "CHOOSE YOUR CHARACTER"), False, WHITE)
    sub_text = font_12.render(tr('ui', "Select your origin to begin your journey"), False, GRAY_160)

    id_bar_h = S(28)
    card_w = S(255)
    card_h = S(350)
    spacing = S(20)
    btn_h = S(42)

    total_screen_h = (
        title_text.get_height()
        + S(10)
        + sub_text.get_height()
        + S(14)
        + id_bar_h
        + S(14)
        + card_h
        + S(20)
        + btn_h
    )
    start_top_y = max(S(20), (GAME_HEIGHT - total_screen_h) // 2)

    # 1. Title & Subtitle
    title_rect = title_text.get_rect(center=(center_x, start_top_y + (title_text.get_height() // 2)))
    game.game_screen.blit(title_text, title_rect)

    sub_rect = sub_text.get_rect(center=(center_x, title_rect.bottom + S(10) + (sub_text.get_height() // 2)))
    game.game_screen.blit(sub_text, sub_rect)

    # 2. Identity Bar (Name Field & Sex Toggles)
    id_bar_y = sub_rect.bottom + S(14)
    cur_sex = state['base_data'].get('sex', 'Male')

    start_bar_x = center_x - S(255)
    name_label = font_12.render(tr('ui', "Name:"), False, GRAY_180)
    game.game_screen.blit(name_label, (start_bar_x, id_bar_y + S(6)))

    name_box_w = S(230)
    name_box = pygame.Rect(start_bar_x + S(55), id_bar_y, name_box_w, id_bar_h)
    pygame.draw.rect(game.game_screen, GRAY_45, name_box, border_radius=S(4))
    pygame.draw.rect(game.game_screen, WHITE if state.get('name_input_active') else GRAY, name_box, width=1, border_radius=S(4))

    name_str = state.get('player_name', '')
    name_txt_surf = font_12.render(name_str, False, WHITE)

    old_clip = game.game_screen.get_clip()
    game.game_screen.set_clip(name_box.inflate(-S(8), -S(4)))
    game.game_screen.blit(name_txt_surf, (name_box.x + S(8), name_box.centery - name_txt_surf.get_height() // 2))

    if state.get('name_input_active') and (pygame.time.get_ticks() // 500) % 2 == 0:
        cursor_x = min(name_box.right - S(6), name_box.x + S(8) + name_txt_surf.get_width() + S(2))
        pygame.draw.line(game.game_screen, WHITE, (cursor_x, name_box.y + S(5)), (cursor_x, name_box.bottom - S(5)), S(2))
    game.game_screen.set_clip(old_clip)

    dice_btn = pygame.Rect(name_box.right + S(6), id_bar_y, id_bar_h, id_bar_h)
    pygame.draw.rect(game.game_screen, GRAY_60, dice_btn, border_radius=S(4))
    dice_txt = font_12.render("*", False, YELLOW)
    game.game_screen.blit(dice_txt, dice_txt.get_rect(center=dice_btn.center))

    male_rect = pygame.Rect(dice_btn.right + S(25), id_bar_y, S(100), id_bar_h)
    female_rect = pygame.Rect(male_rect.right + S(8), id_bar_y, S(100), id_bar_h)

    pygame.draw.rect(game.game_screen, GRAY_70 if cur_sex == 'Male' else GRAY_35, male_rect, border_radius=S(4))
    pygame.draw.rect(game.game_screen, GRAY_70 if cur_sex == 'Female' else GRAY_35, female_rect, border_radius=S(4))
    pygame.draw.rect(game.game_screen, WHITE if cur_sex == 'Male' else GRAY, male_rect, 1, border_radius=S(4))
    pygame.draw.rect(game.game_screen, WHITE if cur_sex == 'Female' else GRAY, female_rect, 1, border_radius=S(4))

    m_surf = font_12.render(tr('ui', "Male"), False, WHITE)
    f_surf = font_12.render(tr('ui', "Female"), False, WHITE)
    game.game_screen.blit(m_surf, m_surf.get_rect(center=male_rect.center))
    game.game_screen.blit(f_surf, f_surf.get_rect(center=female_rect.center))

    # 3. Cards Carousel Layout
    total_w = (card_w * 4) + (spacing * 3)
    start_x = center_x - (total_w // 2)
    card_y = id_bar_y + id_bar_h + S(14)

    clickable_rects = {
        'cards': [],
        'back_button': None,
        'random_button': None,
        'prev_arrow': None,
        'next_arrow': None,
        'name_input': name_box,
        'random_name': dice_btn,
        'sex_male': male_rect,
        'sex_female': female_rect
    }

    # 6 Preset Classes (3 visible at once in carousel)
    max_carousel_idx = max(0, len(CHARACTER_CLASSES) - 4)
    carousel_idx = max(0, min(state['char_carousel_index'], max_carousel_idx))
    state['char_carousel_index'] = carousel_idx

    visible_classes = CHARACTER_CLASSES[carousel_idx : carousel_idx + 4]
    hovered_class = None

    # Navigation Arrows
    arrow_w, arrow_h = S(32), S(48)
    prev_arrow_rect = pygame.Rect(start_x - arrow_w - S(14), card_y + (card_h // 2) - (arrow_h // 2), arrow_w, arrow_h)
    next_arrow_rect = pygame.Rect(start_x + total_w + S(14), card_y + (card_h // 2) - (arrow_h // 2), arrow_w, arrow_h)

    can_prev = carousel_idx > 0
    can_next = carousel_idx < max_carousel_idx

    if len(CHARACTER_CLASSES) > 4:
        prev_hover = prev_arrow_rect.collidepoint(mouse_pos) and can_prev
        next_hover = next_arrow_rect.collidepoint(mouse_pos) and can_next

        pygame.draw.rect(game.game_screen, GRAY_70 if prev_hover else (GRAY_45 if can_prev else GRAY_25), prev_arrow_rect, border_radius=S(5))
        pygame.draw.rect(game.game_screen, WHITE if prev_hover else (GRAY if can_prev else GRAY_50), prev_arrow_rect, 1, border_radius=S(5))
        prev_txt = font_16.render("<", False, WHITE if can_prev else GRAY_80)
        game.game_screen.blit(prev_txt, prev_txt.get_rect(center=prev_arrow_rect.center))

        pygame.draw.rect(game.game_screen, GRAY_70 if next_hover else (GRAY_45 if can_next else GRAY_25), next_arrow_rect, border_radius=S(5))
        pygame.draw.rect(game.game_screen, WHITE if next_hover else (GRAY if can_next else GRAY_50), next_arrow_rect, 1, border_radius=S(5))
        next_txt = font_16.render(">", False, WHITE if can_next else GRAY_80)
        game.game_screen.blit(next_txt, next_txt.get_rect(center=next_arrow_rect.center))

        if can_prev: clickable_rects['prev_arrow'] = prev_arrow_rect
        if can_next: clickable_rects['next_arrow'] = next_arrow_rect

    # Render The 3 Visible Preset Cards
    for i, c_def in enumerate(visible_classes):
        cx = start_x + i * (card_w + spacing)
        card_rect = pygame.Rect(cx, card_y, card_w, card_h)
        is_hovered = card_rect.collidepoint(mouse_pos)

        bg_col = GRAY_45 if is_hovered else GRAY_32
        border_col = c_def['accent'] if is_hovered else GRAY_60
        border_width = 2 if is_hovered else 1

        pygame.draw.rect(game.game_screen, bg_col, card_rect, border_radius=S(8))
        pygame.draw.rect(game.game_screen, border_col, card_rect, width=border_width, border_radius=S(8))

        # Icon Frames: [Character] [Face]
        icon_box_size = S(64)
        box_gap = S(14)
        total_preview_w = (icon_box_size * 2) + box_gap
        preview_start_x = card_rect.centerx - (total_preview_w // 2)
        preview_top_y = card_rect.top + S(50) - (icon_box_size // 2)

        icon_box = pygame.Rect(preview_start_x, preview_top_y, icon_box_size, icon_box_size)
        face_box = pygame.Rect(icon_box.right + box_gap, preview_top_y, icon_box_size, icon_box_size)

        pygame.draw.rect(game.game_screen, GRAY_22, icon_box, border_radius=S(6))
        pygame.draw.rect(game.game_screen, border_col, icon_box, width=1, border_radius=S(6))

        pygame.draw.rect(game.game_screen, GRAY_22, face_box, border_radius=S(6))
        pygame.draw.rect(game.game_screen, border_col, face_box, width=1, border_radius=S(6))

        c_colors = state.get('class_colors', {}).get(c_def['id'], {})
        active_clothes = state.get('class_dynamic_gear', {}).get(c_def['id'], {}).get('clothes', c_def['clothes'])
        face_spec = state.get('base_data', {}).get('visuals', {}).get('face')

        doll_preview = _render_paper_doll(c_def['id'], active_clothes, class_colors=c_colors, size=(S(48), S(48)))
        game.game_screen.blit(doll_preview, doll_preview.get_rect(center=icon_box.center))

        face_preview = _render_face_doll(c_def['id'], active_clothes, class_colors=c_colors, face_spec=face_spec, size=(S(48), S(48)))
        game.game_screen.blit(face_preview, face_preview.get_rect(center=face_box.center))

        # Title
        name_font = font_14 if font_16.size(c_def['name'])[0] > card_w - S(30) else font_16
        name_surf = name_font.render(tr('ui', c_def['name']), False, c_def['accent'] if is_hovered else WHITE)
        game.game_screen.blit(name_surf, name_surf.get_rect(center=(card_rect.centerx, card_rect.top + S(96))))

        # Subtitle
        sub_c_surf = font_12.render(c_def['subtitle'], False, GRAY_180)
        game.game_screen.blit(sub_c_surf, sub_c_surf.get_rect(center=(card_rect.centerx, card_rect.top + S(116))))

        # Divider Line
        pygame.draw.line(
            game.game_screen, GRAY_55,
            (card_rect.left + S(15), card_rect.top + S(134)),
            (card_rect.right - S(15), card_rect.top + S(134)), 1
        )

        # Bullets / Summary Inside Card
        line_cursor_y = card_rect.top + S(144)

        # Display Profession if defined
        prof_id, prof_name = get_build_profession(c_def)
        if prof_name:
            prof_lbl = font_12.render(f"{tr('ui', 'Profession')}:", False, GOLD)
            game.game_screen.blit(prof_lbl, (card_rect.left + S(18), line_cursor_y))
            
            p_name_tr = tr('trait', prof_name)
            p_val = font_12.render(p_name_tr, False, WHITE)
            game.game_screen.blit(p_val, (card_rect.left + S(18) + prof_lbl.get_width() + S(6), line_cursor_y))
            line_cursor_y += S(18)

        # Traits Header
        traits_header = font_12.render(tr('ui', "Traits:"), False, YELLOW)
        game.game_screen.blit(traits_header, (card_rect.left + S(18), line_cursor_y))
        line_cursor_y += S(17)

        class_traits = state['class_traits'].get(c_def['id'], [])
        # Only display non-profession traits under "Traits:" list
        display_traits = [t for t in class_traits if t != prof_id]
        for t_id in display_traits:
            t_def = TRAIT_DEFINITIONS.get(t_id, {})
            base_name = t_def.get('name', t_id.capitalize())
            cost = t_def.get('cost', 0)
            prefix = "+" if cost > 0 else "-"
            col = PASTEL_GREEN if cost > 0 else SALMON_RED
            translated_trait = tr('trait', base_name)
            t_line = font_12.render(f"{prefix} {translated_trait}", False, col)
            game.game_screen.blit(t_line, (card_rect.left + S(22), line_cursor_y))
            line_cursor_y += S(15)

        # Starter Items summary
        if c_def.get('items'):
            line_cursor_y += S(4)
            translated_items = [tr('item', it) if tr('item', it) != it else tr('cloth', it) for it in c_def['items']]
            items_str = ", ".join(translated_items)
            items_txt = f"{tr('ui', 'Items:')} {items_str}"
            if font_12.size(items_txt)[0] > card_w - S(36):
                items_txt = f"{tr('ui', 'Items:')} {len(c_def['items'])} {tr('ui', 'starters')}"
            it_surf = font_12.render(items_txt, False, LIGHT_BLUE)
            game.game_screen.blit(it_surf, (card_rect.left + S(18), line_cursor_y))

        # Card Action Button (Start Game)
        btn_h = S(38)
        btn_rect = pygame.Rect(card_rect.left + S(18), card_rect.bottom - btn_h - S(14), card_rect.width - S(36), btn_h)
        
        # --- NEW: "More info" text left-aligned above the button ---
        info_text = tr('ui', "More info")
        info_dummy_surf = font_12.render(info_text, False, WHITE)
        info_rect = info_dummy_surf.get_rect(bottomleft=(btn_rect.left, btn_rect.top - S(8)))
        
        info_hovered = info_rect.collidepoint(mouse_pos)
        if info_hovered:
            hovered_class = c_def  # Trigger the tooltip
            
        info_color = YELLOW if info_hovered else GRAY_150
        info_surf = font_12.render(info_text, False, info_color)
        game.game_screen.blit(info_surf, info_rect)
        
        # Draw Start Game Button (Highlight only when button is hovered)
        btn_hovered = btn_rect.collidepoint(mouse_pos)
        btn_bg = c_def['accent'] if btn_hovered else GRAY_55
        btn_text_col = GRAY_10 if btn_hovered else WHITE
        pygame.draw.rect(game.game_screen, btn_bg, btn_rect, border_radius=S(5))

        btn_txt = font_12.render(tr('ui', "Start Game"), False, btn_text_col)
        game.game_screen.blit(btn_txt, btn_txt.get_rect(center=btn_rect.center))

        # Store btn_rect instead of card_rect for click detection
        clickable_rects['cards'].append((c_def, btn_rect))

    # --- 5. BOTTOM BAR: BACK, RANDOM, AND CUSTOM CHARACTER ---
    back_w = S(160)
    rand_w = S(180)
    gap = S(20)

    total_bottom_w = back_w + rand_w + gap
    start_bottom_x = center_x - (total_bottom_w // 2)
    bottom_y = card_y + card_h + S(20)

    back_rect = pygame.Rect(start_bottom_x, bottom_y, back_w, btn_h)
    is_back_hover = back_rect.collidepoint(mouse_pos)
    pygame.draw.rect(game.game_screen, GRAY_80 if is_back_hover else GRAY_60, back_rect, border_radius=S(6))
    back_txt = font_16.render(tr('ui', "Back"), False, WHITE)
    game.game_screen.blit(back_txt, back_txt.get_rect(center=back_rect.center))
    clickable_rects['back_button'] = back_rect

    # 2. Random Button (re-rolls traits for all classes + sets new random colors, hair, head equips, name & sex)
    rand_rect = pygame.Rect(back_rect.right + gap, bottom_y, rand_w, btn_h)
    is_rand_hover = rand_rect.collidepoint(mouse_pos)
    rand_bg = GRAY_80 if is_rand_hover else GRAY_60
    pygame.draw.rect(game.game_screen, rand_bg, rand_rect, border_radius=S(6))
    rand_txt = font_16.render(tr('ui', "Random"), False, WHITE)
    game.game_screen.blit(rand_txt, rand_txt.get_rect(center=rand_rect.center))
    clickable_rects['random_button'] = rand_rect
    
    # --- BUTTON HOVER SOUND TRACKER ---
    all_char_buttons = [back_rect, rand_rect, dice_btn, male_rect, female_rect, prev_arrow_rect, next_arrow_rect]
    for _, b_rect in clickable_rects.get('cards', []):
        all_char_buttons.append(b_rect)

    all_char_buttons = [b for b in all_char_buttons if b is not None]
    hovered_idx = None
    for idx, b_rect in enumerate(all_char_buttons):
        if b_rect.collidepoint(mouse_pos):
            hovered_idx = idx
            break

    if hovered_idx is not None and hovered_idx != getattr(game, '_char_select_hovered_btn_idx', None):
        if hasattr(game, 'sound_manager'):
            game.sound_manager.play_ui_hover()
    game._char_select_hovered_btn_idx = hovered_idx

    # --- 6. TOOLTIP ON HOVER (COMPACT VERTICAL LIST FORMAT) ---
    if hovered_class:
        class_traits = state['class_traits'].get(hovered_class['id'], [])
        
        desc = hovered_class['description']
        desc_lines = []
        words = desc.split(' ')
        cur = []
        for w in words:
            cur.append(w)
            if len(' '.join(cur)) > 40:
                cur.pop()
                desc_lines.append(' '.join(cur))
                cur = [w]
        if cur:
            desc_lines.append(' '.join(cur))

        tooltip_lines = list(desc_lines)
        
        # Display profession in tooltip
        prof_id, prof_name = get_build_profession(hovered_class)
        if prof_name:
            tooltip_lines.append("")
            tooltip_lines.append(f"{tr('ui', 'Profession')}: {tr('trait', prof_name)}")
            if prof_id and prof_id in TRAIT_DEFINITIONS:
                p_tooltip = TRAIT_DEFINITIONS[prof_id].get('tooltip')
                if p_tooltip:
                    tooltip_lines.append(f"  {tr('trait_tooltip', p_tooltip)}")

        tooltip_lines.append("")
        tooltip_lines.append(f"{tr('ui', 'Clothes:')}")
        
        active_clothes = state.get('class_dynamic_gear', {}).get(hovered_class['id'], {}).get('clothes', hovered_class['clothes'])
        for c_name in active_clothes:
            c_trans = tr('cloth', c_name)
            if c_trans == c_name:
                c_trans = tr('item', c_name)
            tooltip_lines.append(f"  • {c_trans}")

        if hovered_class.get('items'):
            tooltip_lines.append("")
            tooltip_lines.append(f"{tr('ui', 'Starter Items:')}")
            for it_name in hovered_class['items']:
                it_trans = tr('item', it_name)
                if it_trans == it_name:
                    it_trans = tr('cloth', it_name)
                tooltip_lines.append(f"  • {it_trans}")

        tooltip_lines.append("")
        tooltip_lines.append(tr('ui', "Traits:"))
        display_traits = [t for t in class_traits if t != prof_id]
        for t_id in display_traits:
            t_def = TRAIT_DEFINITIONS.get(t_id, {})
            t_name = t_def.get('name', t_id)
            t_cost = t_def.get('cost', 0)
            tooltip_lines.append(f"  • {tr('trait', t_name)} ({t_cost:+})")

        t_proxy = SimpleNamespace(
            name=tr('ui', hovered_class['name']),
            tooltip_lines=tooltip_lines,
            tooltip_text=None,
            item_type=None,
            durability=None,
            defence=None,
            load=None,
            capacity=None,
            min_damage=None,
            max_damage=None,
            ammo_type=None
        )
        draw_tooltip(game.game_screen, t_proxy, (mouse_pos[0] + S(15), mouse_pos[1] + S(15)))

    return clickable_rects


def handle_select_character_events(game, state, event, mouse_pos, clickable_rects):
    # Keyboard typing for name
    if event.type == pygame.KEYDOWN:
        if state.get('name_input_active'):
            if event.key == pygame.K_BACKSPACE:
                state['player_name'] = state['player_name'][:-1]
            elif event.key == pygame.K_RETURN:
                state['name_input_active'] = False
            elif len(state['player_name']) < 24 and event.unicode.isprintable():
                state['player_name'] += event.unicode
            return

    # Mouse Wheel for Cards Carousel
    elif event.type == pygame.MOUSEWHEEL:
        cur_idx = state.get('char_carousel_index', 0)
        max_idx = max(0, len(CHARACTER_CLASSES) - 4)
        if event.y < 0:
            state['char_carousel_index'] = min(max_idx, cur_idx + 1)
        elif event.y > 0:
            state['char_carousel_index'] = max(0, cur_idx - 1)
        return

    elif event.type == pygame.MOUSEBUTTONDOWN and getattr(event, 'button', 1) == 1:
        # Carousel Arrow Controls
        if clickable_rects.get('prev_arrow') and clickable_rects['prev_arrow'].collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            state['char_carousel_index'] = max(0, state.get('char_carousel_index', 0) - 1)
            return

        if clickable_rects.get('next_arrow') and clickable_rects['next_arrow'].collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            max_idx = max(0, len(CHARACTER_CLASSES) - 4)
            state['char_carousel_index'] = min(max_idx, state.get('char_carousel_index', 0) + 1)
            return

        # Back Button
        if clickable_rects.get('back_button') and clickable_rects['back_button'].collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            if state.get('respawn_save_folder'):
                game.current_save_folder_name = None
                game.game_state = 'MENU'
            else:
                delete_pending_world_save(game, state) 
                state['current_tab'] = 'SelectWorld'
            return

        # Random Button (rerolls traits, colors, hair, head equips, name & sex)
        if clickable_rects.get('random_button') and clickable_rects['random_button'].collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            state['class_traits'] = init_all_class_traits()
            state['class_dynamic_gear'] = init_class_dynamic_gear()
            state['class_colors'] = init_class_colors(state['class_dynamic_gear'], randomize=True)
            _char_preview_cache.clear()
            new_sex = random.choice(['Male', 'Female'])
            state['base_data']['sex'] = new_sex
            state['player_name'] = fake.name_male() if new_sex == 'Male' else fake.name_female()
            return

        # Class Cards Click (Start Game directly with selected preset)
        for c_def, rect in clickable_rects.get('cards', []):
            if rect.collidepoint(mouse_pos):
                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_ui_click()
                _start_with_class(game, state, c_def)
                return

        # Name Input Field Activation
        name_rect = clickable_rects.get('name_input')
        if name_rect and name_rect.collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            state['name_input_active'] = True
        else:
            state['name_input_active'] = False

        # Random Name Dice Button
        rand_name_rect = clickable_rects.get('random_name')
        if rand_name_rect and rand_name_rect.collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            is_male = state['base_data'].get('sex', 'Male') == 'Male'
            state['player_name'] = fake.name_male() if is_male else fake.name_female()
            return

        # Sex Toggles
        male_rect = clickable_rects.get('sex_male')
        female_rect = clickable_rects.get('sex_female')
        if male_rect and male_rect.collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            state['base_data']['sex'] = 'Male'
            return
        if female_rect and female_rect.collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            state['base_data']['sex'] = 'Female'
            return