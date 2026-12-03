# core/map/tile_manager.py

import os
import xml.etree.ElementTree as ET
import pygame
import core.data.config
from core.data.config import *
import core.data.config

class TileManager:
    """Manages tile definitions, loading them from XML and handling image assets."""
    def __init__(self, tile_folder=DATA_PATH + 'map/', asset_folder=SPRITE_PATH + 'map/'):
        self.tile_folder = tile_folder
        self.asset_folder = asset_folder
        self.definitions = {}
        self._load_definitions()

    def _load_definitions(self):
        """Parses all XML files in the tile folder and any subfolders to load tile definitions."""
        if not os.path.exists(self.tile_folder):
            print(f"Warning: Tile folder not found at '{self.tile_folder}'")
            return

        from core.systems.mod_manager import mod_manager

        for root_dir, _, full_paths in mod_manager.vfs_walk(self.tile_folder):
            for filepath in full_paths:
                if not filepath.endswith('.xml'):
                    continue
                filename = os.path.basename(filepath)
                try:
                    tree = ET.parse(filepath)
                    root = tree.getroot()
                    if root.tag == 'map':
                        char = root.get('char')
                        is_obstacle = root.get('is_obstacle', 'false').lower() == 'true'
                        
                        is_destructible = root.get('destructible', 'false').lower() == 'true'
                        allow_liquid = root.get('allow_liquid', 'false').lower() == 'true'
                        
                        is_opened = root.get('is_opened', 'false').lower() == 'true'

                        raw_inf = root.get('infinite_liquid')
                        if raw_inf is not None:
                            infinite_liquid = raw_inf.lower() in ('true', '1')
                        else:
                            infinite_liquid = allow_liquid and is_opened

                        is_stair = root.get('is_stair', 'false').lower() == 'true'
                        is_visible = root.get('is_visible', 'false').lower() == 'true'
                        target_layer = int(root.get('target_layer', '0'))
                        allow_sleep = root.get('allow_sleep', 'false').lower() in ('true', '1')
                        allow_delete = root.get('allow_delete', 'false').lower() in ('true', '1')
                        set_respawn = root.get('set_respawn', 'false').lower() in ('true', '1')

                        sprite_node = root.find('visuals/sprite')

                        sprite_file = sprite_node.get('file') if sprite_node is not None else None
                        
                        if char and sprite_file:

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

                                definition = {
                                    'name': root.get('name', 'Unknown'),
                                    'is_obstacle': is_obstacle,
                                    'destructible': is_destructible, 
                                    'allow_liquid': allow_liquid, 
                                    'infinite_liquid': infinite_liquid,
                                    'is_opened': is_opened,
                                    'is_visible': is_visible,
                                    'image': image,
                                    'mask': mask, 
                                    'type': root.get('type'),
                                    'state': root.get('state'),
                                    'is_statable': root.get('state') is not None,
                                    'light_state': root.get('light', 'off'), 
                                    'light_radius': int(root.get('light_radius', '0')),
                                    'is_stair': is_stair,
                                    'target_layer': target_layer,
                                    'allow_sleep': allow_sleep,
                                    'allow_delete': allow_delete,
                                    'set_respawn': set_respawn
                                }

                                # Parse Explicit Health
                                props_node = root.find('properties')
                                if props_node is not None:
                                    health_node = props_node.find('health')
                                    if health_node is not None:
                                        definition['health_min'] = int(health_node.get('min', 1))
                                        definition['health_max'] = int(health_node.get('max', 1))

                                    repair_node = props_node.find('repair')
                                    if repair_node is not None:
                                        raw_items = repair_node.get('items', '')
                                        parsed_items = {}
                                        if raw_items:
                                            clean_items = raw_items.replace('[', '').replace(']', '').strip()
                                            for pair in clean_items.split(','):
                                                if ':' in pair:
                                                    i_name, i_qty = pair.split(':', 1)
                                                    parsed_items[i_name.strip()] = int(i_qty.strip())

                                        raw_xp = repair_node.get('gain_xp', '')
                                        parsed_xp = {}
                                        if raw_xp:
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
                                drop_node = root.find('drop')
                                if drop_node is None and props_node is not None:
                                    drop_node = props_node.find('drop')

                                if drop_node is not None:
                                    definition['drops'] = []
                                    for item_node in drop_node.findall('item'):
                                        item_name = item_node.get('item') or item_node.get('name')
                                        if item_name:
                                            definition['drops'].append({
                                                'item': item_name,
                                                'chance': float(item_node.get('chance', 1.0)),
                                                'min_qty': int(item_node.get('min', 1)),
                                                'max_qty': int(item_node.get('max', 1))
                                            })

                                if definition['destructible'] or 'tree' in filename.lower():
                                    if 'health_max' not in definition:
                                        definition['health_min'] = 60
                                        definition['health_max'] = 100
                                    definition['destructible'] = True

                                sound_node = root.find('sound')
                                if sound_node is not None:
                                    definition['sound_src'] = sound_node.get('src')

                                if root.get('type') == 'maptile_car':
                                    car_node = root.find('car')
                                    if car_node is not None:
                                        key_node = car_node.find('key')
                                        key_value = key_node.get('value', 'false') if key_node is not None else 'false'
                                        definition['car_stats'] = {
                                            'max_speed': car_node.find('max_speed').get('value', '10'),
                                            'key': key_value,
                                            'fuel': car_node.find('fuel').get('value', '0'),
                                            'motor': car_node.find('motor').get('value', '1'),
                                            'battery': car_node.find('battery').get('value', '1')
                                        }
                                        lights_node = car_node.find('lights')
                                        if lights_node is not None:
                                            definition['car_stats']['lights'] = lights_node.get('value', 'off')
                                            definition['car_stats']['lights_radius'] = lights_node.get('radius', '4')
                                        else:
                                            definition['car_stats']['lights'] = 'off'
                                            definition['car_stats']['lights_radius'] = '4'

                                    capacity_node = root.find('capacity')
                                    if capacity_node is not None:
                                        definition['capacity'] = int(capacity_node.get('value'))
                                    loot_node = root.find('loot')
                                    if loot_node is not None:
                                        definition['loot'] = []
                                        for item_node in loot_node.findall('item'):
                                            entry = {'chance': float(item_node.get('chance', '0'))}
                                            if item_node.get('type'):
                                                entry['type'] = item_node.get('type')
                                                entry['min'] = int(item_node.get('min', '1'))
                                                entry['max'] = int(item_node.get('max', '1'))
                                                # Capture the target slot/id if defined
                                                id_val = item_node.get('id') or item_node.get('slot')
                                                if id_val:
                                                    entry['id'] = id_val
                                            elif item_node.get('item'):
                                                entry['item'] = item_node.get('item')
                                            definition['loot'].append(entry)

                                if root.get('type') == 'maptile_container':
                                    capacity_node = root.find('capacity')
                                    if capacity_node is not None:
                                        definition['capacity'] = int(capacity_node.get('value'))
                                    loot_node = root.find('loot')
                                    if loot_node is not None:
                                        definition['loot'] = []
                                        for item_node in loot_node.findall('item'):
                                            entry = {'chance': float(item_node.get('chance', '0'))}
                                            if item_node.get('type'):
                                                entry['type'] = item_node.get('type')
                                                entry['min'] = int(item_node.get('min', '1'))
                                                entry['max'] = int(item_node.get('max', '1'))
                                                # Capture the target slot/id if defined
                                                id_val = item_node.get('id') or item_node.get('slot')
                                                if id_val:
                                                    entry['id'] = id_val
                                            elif item_node.get('item'):
                                                entry['item'] = item_node.get('item')
                                            definition['loot'].append(entry)
                                
                                self.definitions[char] = definition
                            except pygame.error as e:
                                print(f"Error loading image {image_path} for tile '{char}': {e}")
                except ET.ParseError as e:
                    print(f"Warning: Could not parse XML file {filepath}: {e}")