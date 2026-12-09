import os
import json
import pygame
import random
from core.data.config import DATA_PATH, SPRITE_PATH, TILE_SIZE
from core.systems.mod_manager import mod_manager

class VehicleData:
    VEHICLE_TEMPLATES = []

    @staticmethod
    def load_templates():
        vehicle_path = os.path.join(DATA_PATH, 'vehicle')
        sprite_path = os.path.join(SPRITE_PATH, 'vehicle')

        VehicleData.VEHICLE_TEMPLATES = []

        if not os.path.exists(vehicle_path):
            print(f"Vehicle Warning: Folder not found at {vehicle_path}")
            return

        for _, _, full_paths in mod_manager.vfs_walk(vehicle_path):
            for filepath in full_paths:
                if not filepath.endswith('.json'):
                    continue
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        raw_data = json.load(f)

                    vehicle_nodes = []
                    if isinstance(raw_data, list):
                        for entry in raw_data:
                            if isinstance(entry, dict):
                                vehicle_nodes.append(entry.get('vehicle', entry))
                    elif isinstance(raw_data, dict):
                        if 'vehicle' in raw_data:
                            v_val = raw_data['vehicle']
                            vehicle_nodes = v_val if isinstance(v_val, list) else [v_val]
                        elif 'vehicles' in raw_data:
                            v_val = raw_data['vehicles']
                            if isinstance(v_val, dict):
                                vehicle_nodes = list(v_val.values())
                            elif isinstance(v_val, list):
                                vehicle_nodes = v_val
                        elif 'car' in raw_data or 'name' in raw_data:
                            vehicle_nodes = [raw_data]

                    for v_info in vehicle_nodes:
                        if not isinstance(v_info, dict):
                            continue

                        name = v_info.get('name')
                        if not name:
                            continue

                        spawn_weight = int(v_info.get('spawn_weight', 10))

                        # Visuals
                        images = {}
                        visuals = v_info.get('visuals', {}) or {}
                        sprite_entries = []
                        if isinstance(visuals, dict):
                            if isinstance(visuals.get('sprites'), list):
                                sprite_entries = visuals['sprites']
                            elif isinstance(visuals.get('sprite'), list):
                                sprite_entries = visuals['sprite']
                            elif isinstance(visuals.get('sprite'), dict):
                                sprite_entries = [visuals['sprite']]
                            else:
                                for sid, sfile in visuals.items():
                                    if isinstance(sfile, str):
                                        sprite_entries.append({'id': sid, 'file': sfile})

                        for sprite_node in sprite_entries:
                            if not isinstance(sprite_node, dict):
                                continue
                            sprite_id = sprite_node.get('id', 'right')
                            sprite_file = sprite_node.get('file')
                            if sprite_file:
                                img_path = mod_manager.get_override_path(os.path.join(sprite_path, sprite_file))
                                if os.path.exists(img_path):
                                    loaded_img = pygame.image.load(img_path).convert_alpha()
                                    if loaded_img.get_size() != (TILE_SIZE, TILE_SIZE):
                                        loaded_img = pygame.transform.scale(loaded_img, (TILE_SIZE, TILE_SIZE))
                                    images[sprite_id] = loaded_img
                                else:
                                    print(f"Vehicle sprite not found: {img_path}")

                        # Stats (stringified to match Vehicle.__init__ expectations)
                        car_node = v_info.get('car', {}) or {}
                        stats = {}
                        if isinstance(car_node, dict):
                            for key, raw_val in car_node.items():
                                if key == 'lights':
                                    stats['lights'] = 'off'
                                    if isinstance(raw_val, dict):
                                        stats['lights_radius'] = str(raw_val.get('radius', '8'))
                                    else:
                                        stats['lights_radius'] = str(raw_val) if raw_val is not None else '8'
                                elif raw_val is not None:
                                    val = raw_val.get('value') if isinstance(raw_val, dict) else raw_val
                                    if val is not None:
                                        if isinstance(val, bool):
                                            stats[key] = 'true' if val else 'false'
                                        else:
                                            stats[key] = str(val)

                        # Capacity
                        cap_val = v_info.get('capacity', 20)
                        if isinstance(cap_val, dict):
                            cap_val = cap_val.get('value', 20)
                        capacity = int(cap_val)

                        # Loot
                        loot_table = []
                        for item in v_info.get('loot', []) or []:
                            if not isinstance(item, dict):
                                continue
                            loot_entry = {
                                'chance': float(item.get('chance', 0.0))
                            }
                            if item.get('type'):
                                loot_entry['type'] = item.get('type')
                                loot_entry['min'] = int(item.get('min', 1))
                                loot_entry['max'] = int(item.get('max', 1))
                            if item.get('id') or item.get('slot'):
                                loot_entry['id'] = item.get('id') or item.get('slot')
                            item_name = item.get('item') or item.get('name')
                            if item_name:
                                loot_entry['item'] = item_name
                            loot_table.append(loot_entry)

                        # Sounds
                        sounds = {}
                        sound_node = v_info.get('sound') or v_info.get('sounds') or {}
                        if isinstance(sound_node, dict):
                            for s_key, s_val in sound_node.items():
                                src = s_val.get('src') if isinstance(s_val, dict) else s_val
                                if src:
                                    sounds[s_key] = src

                        VehicleData.VEHICLE_TEMPLATES.append({
                            'name': name,
                            'spawn_weight': spawn_weight,
                            'images': images,
                            'stats': stats,
                            'capacity': capacity,
                            'loot_table': loot_table,
                            'sounds': sounds
                        })

                except Exception as e:
                    print(f"Error parsing vehicle JSON {filepath}: {e}")

    @staticmethod
    def get_random_definition():
        """[NEW] Selects a random vehicle based on weighted probability."""
        if not VehicleData.VEHICLE_TEMPLATES: 
            return None
            
        weights = [template.get('spawn_weight', 10) for template in VehicleData.VEHICLE_TEMPLATES]
        # random.choices uses the weights array and returns a list. We take [0] to get the item.
        return random.choices(VehicleData.VEHICLE_TEMPLATES, weights=weights, k=1)[0]

    @staticmethod
    def get_definition_by_name(name):
        """Finds a vehicle definition by its name (case-insensitive and format-flexible)."""
        if not name: return None
        if not VehicleData.VEHICLE_TEMPLATES:
            VehicleData.load_templates()

        target = name.lower().strip()
        target_norm = target.replace('_', ' ')
        target_clean = target_norm.replace('car ', '').strip()

        for df in VehicleData.VEHICLE_TEMPLATES:
            df_name = df['name'].lower().strip()
            df_norm = df_name.replace('_', ' ')
            df_clean = df_norm.replace('car ', '').strip()
            if df_name == target or df_norm == target_norm or (target_clean and df_clean == target_clean):
                return df
        return None