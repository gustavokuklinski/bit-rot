# core/entities/npc/npc_data.py

import os
import json
import random
from core.entities.item.item import Item
from core.entities.zombie.zombie_data import ZombieData
from core.data.config import DATA_PATH

class NPCData:
    NPC_TEMPLATES = []
    FRIENDLY_TEMPLATES = []
    HOSTILE_TEMPLATES = []

    @staticmethod
    def load_templates():
        npc_folder = os.path.join(DATA_PATH, 'npc')
        NPCData.NPC_TEMPLATES = []
        NPCData.FRIENDLY_TEMPLATES = []
        NPCData.HOSTILE_TEMPLATES = []

        if not os.path.exists(npc_folder):
            print(f"[NPCData] Warning: Folder not found at {npc_folder}")
            return

        from core.systems.mod_manager import mod_manager

        loaded_count = 0
        loaded_paths = set()

        def _load_dir(target_dir, forced_category=None):
            nonlocal loaded_count
            for _, _, full_paths in mod_manager.vfs_walk(target_dir):
                for filepath in full_paths:
                    if not filepath.endswith('.json'):
                        continue
                    norm_path = os.path.normpath(filepath)
                    if norm_path in loaded_paths:
                        continue
                    loaded_paths.add(norm_path)

                    filename = os.path.basename(filepath)
                    path_low = norm_path.replace('\\', '/').lower()
                    in_friendly = (forced_category == 'friendly') or ('/friendly/' in path_low)
                    in_hostile = (forced_category == 'hostile') or ('/hostile/' in path_low)

                    try:
                        with open(filepath, 'r', encoding='utf-8') as f:
                            raw_data = json.load(f)

                        # Support "npcs": { ... } or "npc": { ... } or direct object
                        raw_npcs = raw_data.get('npcs', {})
                        if not raw_npcs:
                            if 'npc' in raw_data:
                                raw_npcs = {os.path.splitext(filename)[0]: raw_data['npc']}
                            elif 'stats' in raw_data or 'name' in raw_data:
                                raw_npcs = {os.path.splitext(filename)[0]: raw_data}

                        for npc_type, n_info in raw_npcs.items():
                            spawn_weight = int(n_info.get('spawn_weight', 10))
                            if in_friendly:
                                is_friendly = bool(n_info.get('is_friendly', True))
                                is_static = bool(n_info.get('is_static', True))
                                category = 'friendly'
                            elif in_hostile:
                                is_friendly = bool(n_info.get('is_friendly', False))
                                is_static = bool(n_info.get('is_static', False))
                                category = 'hostile'
                            else:
                                is_friendly = bool(n_info.get('is_friendly', False))
                                is_static = bool(n_info.get('is_static', False))
                                category = 'friendly' if (is_friendly or is_static) else 'hostile'

                            try:
                                mult_val = n_info.get('spawn_zombies_multiplier')
                                if mult_val is not None:
                                    spawn_zombies_multiplier = float(mult_val)
                                else:
                                    spawn_zombies_multiplier = float(n_info.get('spawn_zombies', 0.0))
                            except (ValueError, TypeError):
                                spawn_zombies_multiplier = 0.0

                            name = n_info.get('name', 'Survivor')
                            sex = n_info.get('sex', 'Random')

                            # Parse Stats
                            stats = n_info.get('stats', {})
                            health_node = stats.get('health', {})
                            min_health = int(health_node.get('min', 100))
                            max_health = int(health_node.get('max', 100))

                            speed_node = stats.get('speed', {})
                            min_speed = float(speed_node.get('min', 1.0))
                            max_speed = float(speed_node.get('max', 1.0))

                            attack_node = stats.get('attack', {})
                            min_attack = int(attack_node.get('min', 1))
                            max_attack = int(attack_node.get('max', 15))

                            infection_node = stats.get('infection', {})
                            min_infection = int(infection_node.get('min', 0))
                            max_infection = int(infection_node.get('max', 0))

                            # Parse XP
                            xp_node = n_info.get('xp', {})
                            min_xp = float(xp_node.get('min', 10.0))
                            max_xp = float(xp_node.get('max', 20.0))

                            # Parse Visuals / Sprites
                            sprites = {}
                            visuals = n_info.get('visuals', {})
                            if isinstance(visuals, dict):
                                for k_vis, v_vis in visuals.items():
                                    if isinstance(v_vis, dict):
                                        v_vis = v_vis.get('file')
                                    if v_vis:
                                        sprites[k_vis] = v_vis
                            if 'center' not in sprites and 'sprite' in n_info:
                                sprite_file = n_info['sprite']
                                sprites.setdefault('center', sprite_file)
                                sprites.setdefault('left', sprite_file)
                                sprites.setdefault('right', sprite_file)

                            # Parse Clothes
                            predefined_clothes = {}
                            clothes_slots = []
                            clothes_raw = n_info.get('clothes', {})
                            if isinstance(clothes_raw, dict):
                                for slot_name, cloth_name in clothes_raw.items():
                                    clothes_slots.append(slot_name)
                                    if cloth_name:
                                        predefined_clothes[slot_name] = cloth_name
                            elif isinstance(clothes_raw, list):
                                for c_item in clothes_raw:
                                    if isinstance(c_item, dict):
                                        slot = c_item.get('slot')
                                        c_name = c_item.get('name')
                                        if slot:
                                            clothes_slots.append(slot)
                                            if c_name:
                                                predefined_clothes[slot] = c_name

                            # Parse Loot Table
                            loot = []
                            for item_entry in n_info.get('loot', []):
                                iname = item_entry.get('item') or item_entry.get('name')
                                chance = float(item_entry.get('chance', 1.0))
                                if iname:
                                    loot.append({
                                        'item': iname,
                                        'chance': chance
                                    })

                            # Parse Trade Configuration
                            trade_node = n_info.get('trade')
                            trade_config = None
                            if trade_node:
                                try:
                                    limit = int(trade_node.get('limit', 15))
                                except (ValueError, TypeError):
                                    limit = 15

                                allowed_types = trade_node.get('types') or trade_node.get('allowed_types') or []
                                allowed_items = trade_node.get('items') or trade_node.get('allowed_items') or []

                                trade_config = {
                                    'limit': limit,
                                    'types': list(allowed_types),
                                    'items': list(allowed_items)
                                }

                            # Parse Sounds
                            sound_data = n_info.get('sound') or n_info.get('sounds') or {}
                            sounds = dict(sound_data)

                            template = {
                                'type': npc_type.lower(),
                                'spawn_weight': spawn_weight,
                                'category': category,
                                'is_friendly': is_friendly,
                                'is_static': is_static,
                                'spawn_zombies_multiplier': spawn_zombies_multiplier,
                                'spawn_zombies': spawn_zombies_multiplier,
                                'name': name,
                                'sex': sex,
                                'min_health': min_health,
                                'max_health': max_health,
                                'health': max_health,
                                'min_speed': min_speed,
                                'max_speed': max_speed,
                                'speed': max_speed,
                                'min_attack': min_attack,
                                'max_attack': max_attack,
                                'min_infection': min_infection,
                                'max_infection': max_infection,
                                'min_xp': min_xp,
                                'max_xp': max_xp,
                                'sprites': sprites,
                                'clothes_slots': clothes_slots,
                                'predefined_clothes': predefined_clothes,
                                'loot': loot,
                                'trade_config': trade_config,
                                'sounds': sounds
                            }

                            NPCData.NPC_TEMPLATES.append(template)
                            if category == 'friendly':
                                NPCData.FRIENDLY_TEMPLATES.append(template)
                            else:
                                NPCData.HOSTILE_TEMPLATES.append(template)
                            loaded_count += 1

                    except Exception as e:
                        print(f"[NPCData] Error loading NPC JSON '{filepath}': {e}")

        _load_dir(os.path.join(npc_folder, 'friendly'), forced_category='friendly')
        _load_dir(os.path.join(npc_folder, 'hostile'), forced_category='hostile')
        _load_dir(npc_folder, forced_category=None)

        print(
            f"[NPCData] Successfully loaded {loaded_count} NPC templates "
            f"({len(NPCData.FRIENDLY_TEMPLATES)} friendly, {len(NPCData.HOSTILE_TEMPLATES)} hostile) from '{npc_folder}'."
        )

    def _assign_random_clothes(self):
        self.clothes = {}
        slots = ['hair', 'head', 'legs', 'feet', 'body', 'util', 'arms', 'hands', 'facial']
        for slot in slots:
            if slot == 'head' and random.random() < 0.3: continue 
            available = ZombieData.ZOMBIE_CLOTHES_POOL.get(slot, [])
            if available:
                choice = random.choice(available)
                if isinstance(choice, str):
                    self.clothes[slot] = Item.create_from_name(choice)
                elif isinstance(choice, dict) and 'name' in choice:
                    self.clothes[slot] = Item.create_from_name(choice['name'])