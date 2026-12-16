import os
import json
import pygame
import core.data.config
from core.data.config import *

class TileManager:
    """Manages tile definitions, loading them from JSON and handling image assets."""
    def __init__(self, tile_folder=DATA_PATH + 'map/', asset_folder=SPRITE_PATH + 'map/'):
        self.tile_folder = tile_folder
        self.asset_folder = asset_folder
        self.definitions = {}
        self._load_definitions()

    @staticmethod
    def _to_bool(val, default=False):
        if val is None:
            return default
        if isinstance(val, bool):
            return val
        return str(val).strip().lower() in ('true', '1')

    def _load_definitions(self):
        """Parses all JSON files in the tile folder and any subfolders to load tile definitions."""
        if not os.path.exists(self.tile_folder):
            print(f"Warning: Tile folder not found at '{self.tile_folder}'")
            return

        from core.systems.mod_manager import mod_manager

        for root_dir, _, full_paths in mod_manager.vfs_walk(self.tile_folder):
            for filepath in full_paths:
                if not filepath.endswith('.json'):
                    continue
                filename = os.path.basename(filepath)
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        raw_data = json.load(f)
                except Exception as e:
                    print(f"Warning: Could not parse JSON file {filepath}: {e}")
                    continue

                map_nodes = []
                if isinstance(raw_data, list):
                    for entry in raw_data:
                        if isinstance(entry, dict):
                            map_nodes.append(entry.get('map', entry))
                elif isinstance(raw_data, dict):
                    if 'map' in raw_data:
                        m_val = raw_data['map']
                        map_nodes = m_val if isinstance(m_val, list) else [m_val]
                    elif 'maps' in raw_data:
                        m_val = raw_data['maps']
                        if isinstance(m_val, dict):
                            map_nodes = list(m_val.values())
                        elif isinstance(m_val, list):
                            map_nodes = m_val
                    elif 'char' in raw_data:
                        map_nodes = [raw_data]

                for m_info in map_nodes:
                    if not isinstance(m_info, dict):
                        continue

                    char = m_info.get('char')
                    state = m_info.get('state')

                    # Resolve sprite file from visuals.sprites (or fallback shapes)
                    sprite_file = None
                    visuals = m_info.get('visuals', {}) or {}
                    if isinstance(visuals, dict):
                        sprites_list = visuals.get('sprites')
                        if isinstance(sprites_list, list) and sprites_list:
                            chosen = None
                            if state:
                                chosen = next((s for s in sprites_list if isinstance(s, dict) and s.get('id') == state), None)
                            if chosen is None:
                                chosen = sprites_list[0]
                            sprite_file = chosen.get('file') if isinstance(chosen, dict) else chosen
                        elif 'sprite' in visuals:
                            sp = visuals['sprite']
                            sprite_file = sp.get('file') if isinstance(sp, dict) else sp
                        elif 'file' in visuals:
                            sprite_file = visuals['file']

                    if not (char and sprite_file):
                        continue

                    is_obstacle = self._to_bool(m_info.get('is_obstacle'), False)
                    is_destructible = self._to_bool(m_info.get('destructible'), False)
                    allow_liquid = self._to_bool(m_info.get('allow_liquid'), False)
                    is_opened = self._to_bool(m_info.get('is_opened'), False)

                    raw_inf = m_info.get('infinite_liquid')
                    if raw_inf is not None:
                        infinite_liquid = self._to_bool(raw_inf, False)
                    else:
                        infinite_liquid = allow_liquid and is_opened

                    is_stair = self._to_bool(m_info.get('is_stair'), False)
                    is_visible = self._to_bool(m_info.get('is_visible'), False)
                    target_layer = int(m_info.get('target_layer', 0))
                    allow_sleep = self._to_bool(m_info.get('allow_sleep'), False)
                    allow_delete = self._to_bool(m_info.get('allow_delete'), False)
                    set_respawn = self._to_bool(m_info.get('set_respawn'), False)

                    is_tree_tile = (
                        'tree' in filename.lower()
                        or 'tree' in str(char).lower()
                        or 'tree' in str(m_info.get('name', '')).lower()
                    )
                    props_preview = m_info.get('properties', {}) or {}
                    raw_can_pickup = m_info.get('can_pickup')
                    if raw_can_pickup is None and isinstance(props_preview, dict):
                        raw_can_pickup = props_preview.get('can_pickup')
                    can_pickup = self._to_bool(raw_can_pickup, not is_tree_tile)

                    raw_can_destroy = m_info.get('can_destroy')
                    if raw_can_destroy is None and isinstance(props_preview, dict):
                        raw_can_destroy = props_preview.get('can_destroy')
                    can_destroy = self._to_bool(raw_can_destroy, not is_tree_tile)

                    image_path = mod_manager.get_override_path(os.path.join(self.asset_folder, sprite_file))

                    if not os.path.exists(image_path):
                        rel_sub = os.path.relpath(root_dir, self.tile_folder)
                        alt_path = mod_manager.get_override_path(os.path.join(self.asset_folder, rel_sub, sprite_file))
                        if os.path.exists(alt_path):
                            image_path = alt_path

                    try:
                        image = pygame.image.load(image_path).convert_alpha()
                        image = pygame.transform.scale(image, (TILE_SIZE, TILE_SIZE))
                        mask = pygame.mask.from_surface(image, 127)

                        tile_type = m_info.get('type')
                        definition = {
                            'name': m_info.get('name', 'Unknown'),
                            'is_obstacle': is_obstacle,
                            'destructible': is_destructible,
                            'allow_liquid': allow_liquid,
                            'can_pickup': can_pickup,
                            'can_destroy': can_destroy,
                            'allow_liquid': allow_liquid,
                            'infinite_liquid': infinite_liquid,
                            'is_opened': is_opened,
                            'is_visible': is_visible,
                            'image': image,
                            'mask': mask,
                            'type': tile_type,
                            'state': state,
                            'is_statable': state is not None,
                            'light_state': m_info.get('light', 'off'),
                            'light_radius': int(m_info.get('light_radius', 0)),
                            'is_stair': is_stair,
                            'target_layer': target_layer,
                            'allow_sleep': allow_sleep,
                            'allow_delete': allow_delete,
                            'set_respawn': set_respawn
                        }

                        # Parse Properties (health, repair, drop fallback)
                        props_node = m_info.get('properties', {}) or {}
                        if isinstance(props_node, dict):
                            health_node = props_node.get('health')
                            if health_node is not None:
                                if isinstance(health_node, dict):
                                    definition['health_min'] = int(health_node.get('min', 1))
                                    definition['health_max'] = int(health_node.get('max', 1))
                                else:
                                    definition['health_min'] = int(health_node)
                                    definition['health_max'] = int(health_node)

                            repair_node = props_node.get('repair')
                            if isinstance(repair_node, dict):
                                raw_items = repair_node.get('items', {})
                                parsed_items = {}
                                if isinstance(raw_items, dict):
                                    for i_name, i_qty in raw_items.items():
                                        parsed_items[str(i_name).strip()] = int(i_qty)
                                elif isinstance(raw_items, str):
                                    clean_items = raw_items.replace('[', '').replace(']', '').strip()
                                    for pair in clean_items.split(','):
                                        if ':' in pair:
                                            i_name, i_qty = pair.split(':', 1)
                                            parsed_items[i_name.strip()] = int(i_qty.strip())

                                raw_xp = repair_node.get('gain_xp', {})
                                parsed_xp = {}
                                if isinstance(raw_xp, dict):
                                    for skill, amt in raw_xp.items():
                                        parsed_xp[str(skill).strip()] = float(amt)
                                elif isinstance(raw_xp, str):
                                    clean_xp = raw_xp.replace('[', '').replace(']', '').strip()
                                    for pair in clean_xp.split(','):
                                        if ':' in pair:
                                            skill, amt = pair.split(':', 1)
                                            parsed_xp[skill.strip()] = float(amt.strip())

                                definition['repair_info'] = {
                                    'items': parsed_items,
                                    'gain_xp': parsed_xp,
                                    'magazine': repair_node.get('magazine'),
                                    'time': float(repair_node.get('time', 1.5))
                                }

                        # Parse Explicit Drops
                        drop_list = m_info.get('drop')
                        if drop_list is None and isinstance(props_node, dict):
                            drop_list = props_node.get('drop')

                        if isinstance(drop_list, list):
                            definition['drops'] = []
                            for item_node in drop_list:
                                if not isinstance(item_node, dict):
                                    continue
                                item_name = item_node.get('item') or item_node.get('name')
                                if item_name:
                                    definition['drops'].append({
                                        'item': item_name,
                                        'chance': float(item_node.get('chance', 1.0)),
                                        'min_qty': int(item_node.get('min', 1)),
                                        'max_qty': int(item_node.get('max', 1))
                                    })

                        char_low = str(char).lower()
                        fname_low = filename.lower()
                        tname_low = str(definition.get('name', '')).lower()
                        is_garden_grass = (
                            'garden_grass' in char_low
                            or 'garden_grass' in fname_low
                            or 'garden_grass' in tname_low
                            or 'garden_tall_grass' in char_low
                        )
                        is_garden_stone = (
                            'garden_stone' in char_low
                            or 'garden_stone' in fname_low
                            or 'garden_stone' in tname_low
                        )

                        if definition['destructible'] or 'tree' in fname_low or is_garden_grass or is_garden_stone:
                            if 'health_max' not in definition:
                                if is_garden_grass:
                                    definition['health_min'] = 5
                                    definition['health_max'] = 15
                                else:
                                    definition['health_min'] = 60
                                    definition['health_max'] = 100
                            definition['destructible'] = True

                        sound_node = m_info.get('sound') or m_info.get('sounds')
                        if sound_node is not None:
                            if isinstance(sound_node, dict):
                                definition['sound_src'] = sound_node.get('src')
                            else:
                                definition['sound_src'] = str(sound_node)

                        def _parse_loot(raw_loot):
                            parsed_loot = []
                            for item_node in raw_loot:
                                if not isinstance(item_node, dict):
                                    continue
                                entry = {'chance': float(item_node.get('chance', 0))}
                                if item_node.get('type'):
                                    entry['type'] = item_node.get('type')
                                    entry['min'] = int(item_node.get('min', 1))
                                    entry['max'] = int(item_node.get('max', 1))
                                    id_val = item_node.get('id') or item_node.get('slot')
                                    if id_val:
                                        entry['id'] = id_val
                                elif item_node.get('item') or item_node.get('name'):
                                    entry['item'] = item_node.get('item') or item_node.get('name')
                                parsed_loot.append(entry)
                            return parsed_loot

                        if tile_type == 'maptile_car':
                            car_node = m_info.get('car')
                            if isinstance(car_node, dict):
                                def _car_val(k, default):
                                    v = car_node.get(k)
                                    if isinstance(v, dict):
                                        return str(v.get('value', default))
                                    return str(v) if v is not None else str(default)

                                definition['car_stats'] = {
                                    'max_speed': _car_val('max_speed', '10'),
                                    'key': _car_val('key', 'false'),
                                    'fuel': _car_val('fuel', '0'),
                                    'motor': _car_val('motor', '1'),
                                    'battery': _car_val('battery', '1')
                                }
                                lights_node = car_node.get('lights')
                                if isinstance(lights_node, dict):
                                    definition['car_stats']['lights'] = str(lights_node.get('value', 'off'))
                                    definition['car_stats']['lights_radius'] = str(lights_node.get('radius', '4'))
                                else:
                                    definition['car_stats']['lights'] = str(lights_node) if lights_node is not None else 'off'
                                    definition['car_stats']['lights_radius'] = '4'

                            cap_val = m_info.get('capacity')
                            if isinstance(cap_val, dict):
                                cap_val = cap_val.get('value')
                            if cap_val is not None:
                                definition['capacity'] = int(cap_val)

                            loot_node = m_info.get('loot')
                            if isinstance(loot_node, list):
                                definition['loot'] = _parse_loot(loot_node)

                        if tile_type == 'maptile_container':
                            cap_val = m_info.get('capacity')
                            if isinstance(cap_val, dict):
                                cap_val = cap_val.get('value')
                            if cap_val is not None:
                                definition['capacity'] = int(cap_val)

                            loot_node = m_info.get('loot')
                            if isinstance(loot_node, list):
                                definition['loot'] = _parse_loot(loot_node)

                        self.definitions[char] = definition
                    except pygame.error as e:
                        print(f"Error loading image {image_path} for tile '{char}': {e}")