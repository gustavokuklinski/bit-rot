# core/entities/item/item_factory.py

import random
import secrets
import pygame
import re
import core.data.config
from core.data.config import *
from core.entities.item.item_data import ITEM_TEMPLATES, load_item_templates_data

COLORABLE_ITEMS = ["Jacket", "Tshirt", "TShirt", "Sneakers", "Pants"]

# Global shared cache: (item_name, (r, g, b)) -> pygame.Surface
TINTED_SPRITE_CACHE = {}

def get_tinted_sprite(base_image, item_name, color):
    """
    Returns a globally shared tinted surface for (item_name, color).
    Reuses existing surfaces instead of copying, saving 50MB+ in RAM.
    """
    if not base_image:
        return None
    if not color or tuple(color)[:3] == WHITE:
        return base_image

    color_key = tuple(color)[:3]
    cache_key = (item_name, color_key)

    if cache_key in TINTED_SPRITE_CACHE:
        return TINTED_SPRITE_CACHE[cache_key]

    tinted = base_image.copy()
    tinted.fill((*color_key, 255), special_flags=pygame.BLEND_RGBA_MULT)
    TINTED_SPRITE_CACHE[cache_key] = tinted
    return tinted

def parse_seasoned_food_name(name):
    """
    Deconstructs a seasoned name back into base item name and seasonings.
    E.g. 'Tuna with Salt, Red Wine Unit (Cooked)' -> ('Tuna (Cooked)', ['Salt', 'Red Wine Unit'])
    """
    if not isinstance(name, str) or " with " not in name:
        return name, []

    prefix, remainder = name.split(" with ", 1)
    suffix = ""
    seasonings_part = remainder

    if "(" in remainder and remainder.strip().endswith(")"):
        s_idx = remainder.rfind("(")
        seasonings_part = remainder[:s_idx].strip()
        suffix = remainder[s_idx:].strip()

    base_candidate = f"{prefix} {suffix}".strip() if suffix else prefix
    seasonings = [s.strip() for s in seasonings_part.split(",") if s.strip()]
    return base_candidate, seasonings

def build_seasoned_food_name(base_name, seasonings):
    """
    Constructs a seasoned name preserving suffixes like (Cooked).
    E.g. ('Tuna (Cooked)', ['Salt', 'Red Wine Unit']) -> 'Tuna with Salt, Red Wine Unit (Cooked)'
    """
    if not seasonings:
        return base_name

    seasoning_str = ", ".join(seasonings)
    if "(" in base_name and base_name.strip().endswith(")"):
        s_idx = base_name.rfind("(")
        prefix = base_name[:s_idx].strip()
        suffix = base_name[s_idx:].strip()
        return f"{prefix} with {seasoning_str} {suffix}"
    return f"{base_name} with {seasoning_str}"

def consolidate_effects(effects_list):
    """
    Consolidates 'restore' and 'reduce' effects for matching status targets.
    Net formula: net_value = sum(restore) - sum(reduce).
      - If net_value > 0: produces {'type': 'restore', 'targets': [status], 'value': net_value}
      - If net_value < 0: produces {'type': 'reduce', 'targets': [status], 'value': abs(net_value)}
      - If net_value == 0: completely cancelled out.
    Preserves any non-restore/reduce effects as-is.
    """
    net_map = {}
    other_effects = []

    for eff in (effects_list or []):
        if not eff:
            continue
        eff_type = eff.get('type')
        val = int(eff.get('value', 0))
        targets = eff.get('targets', [])

        if eff_type in ('restore', 'reduce'):
            for t in targets:
                t_key = t.strip().lower()
                if not t_key:
                    continue
                if t_key not in net_map:
                    net_map[t_clean := t_key] = 0
                if eff_type == 'restore':
                    net_map[t_key] += val
                else:
                    net_map[t_key] -= val
        else:
            other_effects.append(eff)

    consolidated = []
    for status, net_val in net_map.items():
        if net_val > 0:
            consolidated.append({'type': 'restore', 'targets': [status], 'value': net_val})
        elif net_val < 0:
            consolidated.append({'type': 'reduce', 'targets': [status], 'value': abs(net_val)})

    return consolidated + other_effects

def is_wildcard_item_spec(spec_str):
    """Checks if string defines a wildcard container with dynamic loot."""
    if not isinstance(spec_str, str):
        return False
    return bool(re.search(r'baseitem\s*:', spec_str, re.IGNORECASE))

def parse_wildcard_spec(spec_str):
    """
    Parses wildcard container specifications such as:
      '[{baseItem:Cup}, {loot:[Water Unit:2]}]'
      '[{baseItem:Cup}, {loot:[Water Unit:2]}] with Sugar, Salt'
      'Cup with [{baseItem:Cup}, {loot:[Water Unit:2]}]'
      'Coffee Cup [{baseItem:Cup}, {loot:[Water Unit:2]}]'
    """
    if not isinstance(spec_str, str):
        return None

    # 1. Extract any attached seasonings appended after the wildcard brackets
    # e.g. '[{baseItem:Cup}, {loot:[Water Unit:2]}] with Sugar, Salt'
    attached_seasonings = []
    clean_spec = spec_str.strip()
    bracket_idx = clean_spec.rfind(']')
    if bracket_idx != -1 and " with " in clean_spec[bracket_idx:]:
        remainder = clean_spec[bracket_idx:].split(" with ", 1)[1].strip()
        attached_seasonings = [s.strip() for s in remainder.split(',') if s.strip()]
        clean_spec = clean_spec[:bracket_idx + 1].strip()

    base_match = re.search(r'baseitem\s*:\s*([^},\]]+)', clean_spec, re.IGNORECASE)
    if not base_match:
        return None
    base_item = base_match.group(1).strip()

    loot_items = []
    loot_match = re.search(r'loot\s*:\s*\[([^\]]*)\]', clean_spec, re.IGNORECASE)
    if not loot_match:
        loot_match = re.search(r'loot\s*:\s*([^},\]]+)', clean_spec, re.IGNORECASE)

    if loot_match:
        raw_loot = loot_match.group(1).strip()
        if raw_loot:
            for entry in raw_loot.split(','):
                entry = entry.strip()
                if not entry:
                    continue
                if ':' in entry:
                    iname, iqty_str = entry.rsplit(':', 1)
                    try:
                        iqty = float(iqty_str.strip())
                        if iqty.is_integer():
                            iqty = int(iqty)
                    except ValueError:
                        iqty = 1
                    loot_items.append((iname.strip(), iqty))
                else:
                    loot_items.append((entry, 1))

    spec_start = re.search(r'\[?\s*\{?\s*baseitem', clean_spec, re.IGNORECASE)
    prefix = clean_spec[:spec_start.start()].strip() if spec_start else ""

    first_loot_name = loot_items[0][0] if loot_items else ""
    if attached_seasonings and first_loot_name:
        seasoned_loot_name = build_seasoned_food_name(first_loot_name, attached_seasonings)
    else:
        seasoned_loot_name = first_loot_name

    if prefix:
        p_low = prefix.lower()
        if p_low.endswith("with") or p_low.endswith("of") or p_low.endswith("de"):
            friendly_name = f"{prefix} {seasoned_loot_name}".strip()
        else:
            friendly_name = build_seasoned_food_name(prefix, attached_seasonings) if attached_seasonings else prefix
    else:
        if seasoned_loot_name:
            friendly_name = f"{base_item} with {seasoned_loot_name}"
        else:
            friendly_name = base_item

    return {
        'base_item': base_item,
        'loot': loot_items,
        'prefix': prefix,
        'friendly_name': friendly_name,
        'seasonings': attached_seasonings
    }

def generate_random_item(cls):
    if random.random() > core.data.config.ITEM_SPAWN_CHANCE_MULTIPLIER:
        return None

    if not ITEM_TEMPLATES:
        load_item_templates_data()
        
    spawnable = {n: d for n, d in ITEM_TEMPLATES.items() if d.get('spawn_chance', 1.0) > 0}
    if not spawnable:
        return None
        
    names = []
    chances = []
    
    for name, data in spawnable.items():
        if name.endswith(' on'):
            continue

        base_chance = float(data.get('spawn_chance', 1.0))
        names.append(name)
        chances.append(base_chance)
    
    total_chance = sum(chances)
    if total_chance == 0:
        return None
        
    normalized_chances = [c / total_chance for c in chances]
    chosen_name = random.choices(names, weights=normalized_chances, k=1)[0]
    return create_item_from_name(cls, chosen_name, randomize_durability=True)

def create_item_from_name(cls, item_name, randomize_durability=False, force_color=None, spawn_loot=True, silent=False):
    if not ITEM_TEMPLATES:
        load_item_templates_data()

    actual_name = item_name
    template_name = item_name

    # Check if we are dealing with a dynamic cartography map
    def _pick_random_world_chunk():
        chosen = (0, 0)
        from core.messages import _game_instance
        g = getattr(core.messages, '_game_instance', None)
        if g and hasattr(g, 'generator') and hasattr(g.generator, 'active_chunks'):
            excluded = set()
            if hasattr(g.generator, 'military_chunk') and g.generator.military_chunk is not None:
                excluded.add(tuple(g.generator.military_chunk))
            if hasattr(g.generator, 'lobby_chunk') and g.generator.lobby_chunk is not None:
                excluded.add(tuple(g.generator.lobby_chunk))

            valid = [c for c in g.generator.active_chunks if tuple(c) not in excluded]
            if valid:
                chosen = random.choice(valid)
            elif g.generator.active_chunks:
                chosen = random.choice(list(g.generator.active_chunks))
        return chosen

    # --- DYNAMIC MAP ITEMS RESOLUTION ---
    is_cartography = actual_name.startswith("Cartography Sector ") or actual_name.strip() in ("Cartography Sector [MAP_POS]", "Cartography Sector")
    is_island = actual_name.strip().lower() == "island map"
    is_dungeon_map = actual_name.startswith("Dungeon Map ") or actual_name.strip() in ("Dungeon Map [LYR_N]", "Dungeon Map") or ("[LYR_N]" in actual_name and "Sector" not in actual_name)
    is_dungeon_sector = actual_name.startswith("Dungeon Sector ") or actual_name.strip() in ("Dungeon Sector [LYR_N] [MAP_POS]", "Dungeon Sector") or ("[LYR_N]" in actual_name and "[MAP_POS]" in actual_name)

    if is_cartography:
        template_name = "Cartography Sector [MAP_POS]"
        if "[MAP_POS]" in actual_name or actual_name.strip() in ("Cartography Sector [MAP_POS]", "Cartography Sector"):
            chunk = _pick_random_world_chunk()
            actual_name = f"Cartography Sector {chunk[0]}_{chunk[1]}"

    elif is_island:
        template_name = "Island Map"
        actual_name = "Island Map"

    elif is_dungeon_map:
        template_name = "Dungeon Map [LYR_N]"
        if "[LYR_N]" in actual_name or actual_name.strip() in ("Dungeon Map [LYR_N]", "Dungeon Map"):
            chosen_layer = random.choice([2, 3])
            actual_name = f"Dungeon Map {chosen_layer}"

    elif is_dungeon_sector:
        template_name = "Dungeon Sector [LYR_N] [MAP_POS]"
        if "[LYR_N]" in actual_name or "[MAP_POS]" in actual_name or actual_name.strip() in ("Dungeon Sector [LYR_N] [MAP_POS]", "Dungeon Sector"):
            chosen_layer = random.choice([2, 3])
            chunk = _pick_random_world_chunk()
            actual_name = f"Dungeon Sector {chosen_layer} {chunk[0]}_{chunk[1]}"

    
    # --- DYNAMIC SEASONED / COOKED FOOD VIRTUAL ITEMS ---
    if " with " in actual_name and "baseitem" not in actual_name.lower():
        base_name, seasonings = parse_seasoned_food_name(actual_name)
        base_item = create_item_from_name(
            cls, base_name, randomize_durability=randomize_durability, 
            force_color=force_color, spawn_loot=spawn_loot, silent=True
        )
        if base_item:
            base_item.name = actual_name
            base_item.base_item_name = base_name
            base_item.seasonings = list(seasonings)

            # Collect all raw effects from base item + each seasoning
            import copy
            raw_effects = copy.deepcopy(getattr(base_item, 'effects', []) or [])
            for s_name in seasonings:
                s_tmpl = ITEM_TEMPLATES.get(s_name)
                if s_tmpl and s_tmpl.get('effects'):
                    for s_eff in s_tmpl['effects']:
                        raw_effects.append(copy.deepcopy(s_eff))
                else:
                    # Default seasoning boost if item has no explicit effects
                    raw_effects.append({'type': 'restore', 'targets': ['food'], 'value': 1})

            # Calculate net restore minus reduce for each affected status
            base_item.effects = consolidate_effects(raw_effects)
            return base_item

    # --- WILDCARD CONTAINER GENERATION ---
    if is_wildcard_item_spec(item_name):
        parsed = parse_wildcard_spec(item_name)
        if parsed:
            base_name = parsed['base_item']
            container_item = create_item_from_name(
                cls, base_name, randomize_durability=randomize_durability, 
                force_color=force_color, spawn_loot=False
            )
            if not container_item:
                return None

            container_item.inventory = []
            attached_seasonings = parsed.get('seasonings', [])

            for loot_name, loot_qty in parsed['loot']:
                # Attach extra_ingredients / seasonings directly to the loot item inside the container
                if attached_seasonings:
                    actual_loot_name = build_seasoned_food_name(loot_name, attached_seasonings)
                else:
                    actual_loot_name = loot_name

                loot_item = create_item_from_name(cls, actual_loot_name, randomize_durability=False, spawn_loot=True)
                if loot_item:
                    is_liq = getattr(loot_item, 'liquid', False)
                    if is_liq and getattr(container_item, 'max_liquid', None) is not None:
                        loot_item.capacity = container_item.max_liquid
                        loot_item.load = min(loot_qty, container_item.max_liquid)
                    elif getattr(loot_item, 'is_stackable', lambda: False)():
                        loot_item.load = loot_qty

                    container_item.inventory.append(loot_item)

                    if not is_liq and not getattr(loot_item, 'is_stackable', lambda: False)():
                        cap = container_item.capacity or 99
                        for _ in range(min(int(loot_qty) - 1, cap - len(container_item.inventory))):
                            extra = create_item_from_name(cls, actual_loot_name, randomize_durability=False, spawn_loot=True)
                            if extra:
                                container_item.inventory.append(extra)

            return container_item
    # --------------------------------------

    if actual_name.startswith("ID: "):
        if "ID" in ITEM_TEMPLATES:
            template_name = "ID"
        elif "ID Card" in ITEM_TEMPLATES:
            template_name = "ID Card"
    
    if template_name not in ITEM_TEMPLATES:
        target_lower = str(template_name).lower().strip()
        for t_name in ITEM_TEMPLATES:
            if t_name.lower().strip() == target_lower:
                template_name = t_name
                break

    if template_name not in ITEM_TEMPLATES:
        if actual_name.startswith("ID: "):
            item = cls(actual_name, item_type='text', weight=0.001)
            item.text = actual_name
            return item

        # Check if the requested name matches a known map tile (e.g. Stove, Furnace)
        from core.messages import _game_instance
        g = _game_instance
        if g and hasattr(g, 'tile_manager') and hasattr(g.tile_manager, 'definitions'):
            for char_key, t_def in g.tile_manager.definitions.items():
                t_name = t_def.get('name', '')
                if (t_name and t_name.lower().strip() == actual_name.lower().strip()) or (char_key.lower().strip() == actual_name.lower().strip()):
                    t_type = t_def.get('type')
                    itype = 'maptile_container' if t_type == 'maptile_container' else 'maptile'
                    item = cls(actual_name, item_type=itype)
                    item.image = t_def.get('image')
                    item.is_maptile = True
                    item.tile_char = char_key
                    item.tile_def = t_def
                    if itype == 'maptile_container':
                        item.capacity = t_def.get('capacity', 20)
                        item.inventory = []
                    return item

        if not silent:
            print(f"Error: No template for '{actual_name}'")
        return None

    template = ITEM_TEMPLATES[template_name]

    if template['type'] in ['weapon_melee', 'weapon_ranged', 'utility', 'cloth']:
        randomize_durability = True
        
    props = template['properties']

    def get_prop_val(prop_dict, key, subkey='value', default=None):
        if key not in prop_dict: return default
        return prop_dict[key].get(subkey, default)

    durability = None
    min_dur = 0.0
    max_dur = 0.0
    needs_durability = False

    if 'durability' in props and 'max' in props['durability']:
        min_dur = float(props['durability'].get('min', 0))
        max_dur = float(props['durability']['max'])
        needs_durability = True
    
    if needs_durability:
        multiplier = core.data.config.DURABILITY_MULTIPLIER
        if template['type'] == 'weapon_melee':
            multiplier *= core.data.config.WEAPON_MELEE_DURABILITY_MULTIPLIER
        elif template['type'] == 'weapon_ranged':
            multiplier *= core.data.config.WEAPON_RANGED_DURABILITY_MULTIPLIER
        elif template['type'] == 'tool':
            multiplier *= core.data.config.TOOL_DURABILITY_MULTIPLIER
        elif template['type'] == 'cloth':
            multiplier *= core.data.config.CLOTH_DURABILITY_MULTIPLIER
        
        min_dur *= multiplier
        max_dur *= multiplier

        if randomize_durability:
            durability = random.uniform(min_dur, max_dur)
        else:
            durability = max_dur

    load = None
    if 'load' in props:
        if 'min' in props['load']:
            load = random.randint(int(props['load']['min']), int(props['load']['max']))
        else:
            load = float(props['load'].get('value', 0))
    
    capacity_str = get_prop_val(props, 'capacity', 'value', None)
    capacity = int(capacity_str) if capacity_str else None
    if load is not None and capacity is None:
        capacity = max(1, int(load))
    
    capacity_str = get_prop_val(props, 'capacity', 'value', None)
    capacity = int(capacity_str) if capacity_str else None

    color_prop = props.get('color', {'r':'255','g':'255','b':'255'})
    color = (int(color_prop.get('r', 255)), int(color_prop.get('g', 255)), int(color_prop.get('b', 255)))
    
    ammo_type = get_prop_val(props, 'ammo', 'type', None)
    ammo_drop_capsule = get_prop_val(props, 'ammo_drop_capsule', 'type', None)
    
    pellets_str = get_prop_val(props, 'firing', 'pellets', '1')
    pellets = int(pellets_str)
    
    spread_angle_str = get_prop_val(props, 'firing', 'spread_angle', '0')
    spread_angle = float(spread_angle_str)

    firing_distance_str = get_prop_val(props, 'firing', 'distance', None)
    firing_distance = float(firing_distance_str) if firing_distance_str else None
    
    sprite_file = get_prop_val(props, 'sprite', 'file', None)

    face_file = get_prop_val(props, 'face', 'file', None)
    if not face_file and isinstance(props.get('face'), str):
        face_file = props.get('face')

    min_damage = int(get_prop_val(props, 'damage', 'min', 0)) if 'damage' in props else None
    max_damage = int(get_prop_val(props, 'damage', 'max', 0)) if 'damage' in props else None

    min_restore = int(get_prop_val(props, 'restore', 'min', 0)) if 'restore' in props else None
    max_restore = int(get_prop_val(props, 'restore', 'max', 0)) if 'restore' in props else None      

    min_reduce = int(get_prop_val(props, 'reduce', 'min', 0)) if 'reduce' in props else None
    max_reduce = int(get_prop_val(props, 'reduce', 'max', 0)) if 'reduce' in props else None 

    slot = get_prop_val(props, 'slot', 'value', None)
    defence_str = str(get_prop_val(props, 'defence', 'value', '0')).replace('%', '')
    defence = int(float(defence_str))
    
    speed = float(get_prop_val(props, 'speed', 'value', 0))



    state = template.get('state')
    if not state:
        state = get_prop_val(props, 'state', 'value', None)
            
    min_light = int(get_prop_val(props, 'light', 'min', 0)) if 'light' in props else None
    max_light = int(get_prop_val(props, 'light', 'max', 0)) if 'light' in props else None
    
    fuel_type = get_prop_val(props, 'fuel', 'type', None)

    if fuel_type and fuel_type.startswith('[') and fuel_type.endswith(']'):
        fuel_type = [t.strip() for t in fuel_type[1:-1].split(',')]
    
    text = template.get('text')
    tip = template.get('tip')

    attribute_modifiers = template.get('attribute_modifiers', {})
    status_effect = get_prop_val(props, 'status', 'value', None)
    
    sounds = template.get('sounds', {})
    effects = list(template.get('effects', []))
    repair_list = list(template.get('repair_list', []))

    knockback_str = get_prop_val(props, 'knockback', 'value', None)
    knockback = float(knockback_str) if knockback_str else None

    allow_sleep_prop = str(get_prop_val(props, 'allow_sleep', 'value', 'false')).lower() in ('true', '1')
    allow_sleep = bool(template.get('allow_sleep', False) or allow_sleep_prop)

    set_respawn_prop = str(get_prop_val(props, 'set_respawn', 'value', 'false')).lower() in ('true', '1')
    set_respawn = bool(template.get('set_respawn', False) or set_respawn_prop)

    machine_gun_str = get_prop_val(props, 'firing', 'machine_gun', 'false')

    machine_gun = (machine_gun_str.lower() == 'true')

    firing_second_str = get_prop_val(props, 'firing', 'firing_second', '0.0')
    firing_second = float(firing_second_str)
    
    key_id = get_prop_val(props, 'key', 'value', None)
    disposable = (template.get('type') == 'container_disposable') or template.get('disposable', False)
    liquid = (template.get('type') in ('liquid', 'car_fuel')) or (actual_name == 'Fuel Unit') or template.get('liquid', False)
    allow_liquid = template.get('allow_liquid', False)
    allow_belt = template.get('allow_belt', False)

    allow_use = template.get('allow_use', False)
    hotbar = template.get('hotbar', False)

    require = get_prop_val(props, 'require', 'type', None)
    if require and require.startswith('[') and require.endswith(']'):
        require = [t.strip() for t in require[1:-1].split(',')]
    
    consume_time = template.get('consume_time', 1.0)

    max_liquid_str = get_prop_val(props, 'max_liquid', 'value', None)
    max_liquid = int(float(max_liquid_str)) if max_liquid_str else template.get('max_liquid', None)
    map_value = get_prop_val(props, 'map', 'value', None) or template.get('map_value', None)

    barricade_health = template.get('health_max')
    remove_items = template.get('remove_items', [])
    remove_time = template.get('remove_time', 1.5)

    place_items = list(template.get('place_items', []))
    place_time = template.get('place_time', 1.5)

    allow_type = template.get('allow_type', None)
    disallow_type = template.get('disallow_type', None)

    harvest_data = template.get('harvest', None)
    harvest_fertilizer = template.get('harvest_fertilizer', False)

    can_write = template.get('can_write', False)
    text_length = template.get('text_length', 0)

    destroy_tile = template.get('destroy_tile', False)
    
    pickup_maptile = template.get('pickup_maptile', False)

    new_item = cls(
        actual_name, template['type'], durability=durability, load=load, 
        capacity=capacity, color=color, ammo_type=ammo_type, pellets=pellets, 
        spread_angle=spread_angle, sprite_file=sprite_file, face_file=face_file, min_damage=min_damage, 
        max_damage=max_damage, min_restore=min_restore, max_restore=max_restore, 
        slot=slot, defence=defence, speed=speed, state=state, min_light=min_light, 
        max_light=max_light, fuel_type=fuel_type, text=text, min_reduce=min_reduce, 
        max_reduce=max_reduce, sounds=sounds, attribute_modifiers=attribute_modifiers, 
        status_effect=status_effect, effects=effects, repair_list=repair_list, 
        knockback=knockback, machine_gun=machine_gun, firing_second=firing_second, 
        allow_sleep=allow_sleep, key_id=key_id, firing_distance=firing_distance, 
        set_respawn=set_respawn, disposable=disposable, liquid=liquid, allow_liquid=allow_liquid, 
        require=require, 
        allow_belt=allow_belt, tip=tip, consume_time=consume_time,
        max_liquid=max_liquid, map_value=map_value,
        barricade_health=barricade_health, remove_items=remove_items, remove_time=remove_time,
        place_items=place_items, place_time=place_time, ammo_drop_capsule=ammo_drop_capsule,
        allow_type=allow_type, disallow_type=disallow_type,
        allow_use=allow_use, hotbar=hotbar,
        harvest=harvest_data, harvest_fertilizer=harvest_fertilizer,
        can_write=can_write, text_length=text_length,
        destroy_tile=destroy_tile, pickup_maptile=pickup_maptile
    )

    # Use shared cache instead of item.image.copy()
    if force_color is not None:
        new_item.apply_color(force_color)
    elif item_name in COLORABLE_ITEMS:
        new_item.apply_color(secrets.choice(CLOTHING_COLORS))

    if spawn_loot and 'loot' in template and hasattr(new_item, 'inventory'):
        def _norm_slot(s):
            s_low = str(s).lower().strip()
            if s_low in ('hand', 'hands'): return 'hands'
            if s_low in ('foot', 'feet', 'shoe', 'shoes', 'sneakers', 'boots'): return 'feet'
            if s_low in ('leg', 'legs', 'pant', 'pants', 'jeans'): return 'legs'
            if s_low in ('arm', 'arms', 'jacket'): return 'arms'
            if s_low in ('face', 'facial', 'mask'): return 'facial'
            if s_low in ('head', 'hat', 'cap', 'helmet', 'beanie'): return 'head'
            if s_low in ('body', 'torso', 'tshirt', 'shirt'): return 'body'
            if s_low in ('util', 'util1', 'util2', 'util3'): return 'util'
            return s_low

        def _append_loot_item(loot_item):
            if not loot_item:
                return
            if getattr(loot_item, 'liquid', False) and getattr(new_item, 'max_liquid', None) is not None:
                loot_item.capacity = new_item.max_liquid
                loot_item.load = new_item.max_liquid

            if disposable:
                new_item.inventory.append(loot_item)
            else:
                from core.entities.item.item_helpers import can_container_accept_item
                max_cap = new_item.capacity or 0
                fits = (len(new_item.inventory) < max_cap)

                if fits and new_item.item_type in ['container', 'container_disposable', 'cloth']:
                    if not can_container_accept_item(new_item, loot_item):
                        fits = False

                if fits:
                    new_item.inventory.append(loot_item)

        for loot_info in template['loot']:
            if disposable or allow_liquid:
                spawn_loot_check = True
            else:
                m = core.data.config.ITEM_SPAWN_CHANCE_MULTIPLIER
                spawn_loot_check = random.random() < (loot_info['chance'] * m)

            if not spawn_loot_check:
                continue

            min_qty = int(loot_info.get('min', 1))
            max_qty = int(loot_info.get('max', 1))
            qty = random.randint(min_qty, max(min_qty, max_qty))
            if qty <= 0:
                continue

            if 'type' in loot_info:
                target_type = str(loot_info['type']).lower().strip()
                target_id = str(loot_info.get('id', '')).lower().strip()
                matching_items = []
                matching_weights = []

                for n, d in ITEM_TEMPLATES.items():
                    if n == new_item.name or n.endswith(' on') or n.startswith('Empty '):
                        continue
                    if str(d.get('type', '')).lower().strip() != target_type:
                        continue
                    if target_id:
                        props = d.get('properties', {})
                        slot = props.get('slot', {}).get('value') if isinstance(props.get('slot'), dict) else props.get('slot')
                        if not slot:
                            slot = d.get('slot') or d.get('id')
                        slot_str = str(slot).lower().strip() if slot else ''
                        if slot_str != target_id and _norm_slot(slot_str) != _norm_slot(target_id):
                            continue

                    spawn_chance = float(d.get('spawn_chance', 1.0))
                    if spawn_chance > 0 or (allow_liquid and d.get('liquid', False)):
                        matching_items.append(n)
                        matching_weights.append(spawn_chance if spawn_chance > 0 else 1.0)

                if matching_items:
                    for _ in range(qty):
                        chosen_name = random.choices(matching_items, weights=matching_weights, k=1)[0]
                        _append_loot_item(cls.create_from_name(chosen_name))
            else:
                loot_name = loot_info.get('name', '')
                if not loot_name or loot_name.endswith(' on'):
                    continue
                target_template = ITEM_TEMPLATES.get(loot_name, {})
                if target_template.get('spawn_chance', 1.0) <= 0:
                    continue
                for _ in range(qty):
                    _append_loot_item(cls.create_from_name(loot_name))
    
    if template.get('type') in ('quest', 'artifact'):
        new_item.spawn_amount_global = template.get('spawn_amount_global', 1)
        new_item.spawn_maptile = template.get('spawn_maptile', [])
        new_item.spawn_layer = template.get('spawn_layer', [])
    
    new_item.properties = template.get('properties', {})
    
    return new_item