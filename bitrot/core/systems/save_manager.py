import os
import shutil
import json
import re
import platform
import uuid
import threading
from datetime import datetime
from core.entities.vehicle.vehicle import Vehicle
from core.entities.animal.animal import Animal
from core.data.config import MAP_DIR, WHITE, get_writable_dir
from core.entities.npc.npc_dialog import NPCDialog
from core.entities.item.item_helpers import deserialize_item, serialize_item
from core.data.radio_manager import RadioManager 

def delete_pending_world_save(game, state=None):
    """
    Deletes the unstarted/pending world save folder if the player backs out before starting gameplay.
    Never deletes an existing save during respawn (respawn_save_folder).
    """
    if state and state.get('respawn_save_folder'):
        return

    save_name = None
    if state:
        save_name = state.get('save_folder_name')
    if not save_name and hasattr(game, 'world_setup_state'):
        save_name = game.world_setup_state.get('save_folder_name')
    if not save_name:
        save_name = getattr(game, 'current_save_folder_name', None)

    if not save_name:
        return

    save_dir = os.path.join(get_writable_dir(), "data.rot", "save", "game", save_name)
    host_rot = os.path.join(save_dir, "host.json")
    world_rot = os.path.join(save_dir, "world.rot")

    # Safety: ONLY delete if it's an unstarted save (host.rot or world.rot does not exist)
    if os.path.exists(save_dir) and (not os.path.exists(host_rot) or not os.path.exists(world_rot)):
        try:
            shutil.rmtree(save_dir)
            if hasattr(game, 'logger'):
                game.logger.info(f"Cleaned up unstarted world save folder: {save_name}")
            else:
                print(f"[SaveManager] Cleaned up unstarted world save folder: {save_name}")
        except Exception as e:
            print(f"[SaveManager] Error cleaning up unstarted save {save_name}: {e}")

    # Reset save folder references
    if state:
        state['save_folder_name'] = None
        state['world_json_path'] = None
    if hasattr(game, 'world_setup_state'):
        game.world_setup_state['save_folder_name'] = None
        game.world_setup_state['world_json_path'] = None
    if hasattr(game, 'player_setup_state'):
        game.player_setup_state['save_folder_name'] = None
        game.player_setup_state['world_json_path'] = None
    game.current_save_folder_name = None
    
_save_lock = threading.Lock()
_active_save_thread = None

def flush_pending_save(timeout=10.0):
    """Waits for any in-flight background save thread to finish writing to disk."""
    global _active_save_thread
    t = _active_save_thread
    if t is not None and t.is_alive() and t is not threading.current_thread():
        t.join(timeout=timeout)
        if not t.is_alive():
            _active_save_thread = None

def _build_save_snapshot(game):
    """Captures a thread-safe, plain-data snapshot of all game state on the calling thread."""
    if game.current_save_folder_name:
        save_name = game.current_save_folder_name
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        save_name = f"save_{timestamp}"
        game.current_save_folder_name = save_name

    save_dir_base = getattr(game, 'save_dir_base', os.path.join(get_writable_dir(), "data.rot", "save", "game"))
    save_path = getattr(game, 'save_path', os.path.join(save_dir_base, save_name))
    player_dir = os.path.join(save_path, "player")

    map_src = os.path.abspath(game.map_manager.map_folder)
    map_dst = os.path.abspath(os.path.join(save_path, "map"))
    copy_map_src = map_src if map_src != map_dst else None
    if map_src != map_dst:
        game.map_manager.map_folder = map_dst

    # Sync active runtime map layers into layer dicts, then copy row lists for safe CSV writing
    curr_l = getattr(game, 'current_layer_index', 1)
    if getattr(game, 'map_data', None):
        game.all_map_layers[curr_l] = game.map_data
    if getattr(game, 'ground_data', None):
        game.all_ground_layers[curr_l] = game.ground_data
    if getattr(game, 'spawn_data', None):
        game.all_spawn_layers[curr_l] = game.spawn_data
    if getattr(game, 'roof_data', None):
        game.all_roof_layers[curr_l] = game.roof_data
    if getattr(game, 'light_data', None):
        game.all_light_layers[curr_l] = game.light_data

    current_name = getattr(game.map_manager, 'current_map_filename', '')
    chunk_match = re.match(r'map_L\d+_(\d+)_(\d+)_map\.csv', current_name)
    csv_files = {}
    for attr_name, suffix in (
        ('all_map_layers', '_map.csv'),
        ('all_ground_layers', '_ground.csv'),
        ('all_spawn_layers', '_spawn.csv'),
        ('all_roof_layers', '_roof.csv'),
        ('all_light_layers', '_light.csv'),
    ):
        for layer_idx, layout in getattr(game, attr_name, {}).items():
            if not layout:
                continue
            if chunk_match:
                gx, gy = chunk_match.groups()
                fname = f"map_L{layer_idx}_{gx}_{gy}{suffix}"
            else:
                fname = f"map_L{layer_idx}_world{suffix}"
            csv_files[fname] = [row[:] for row in layout]

    world_json_path = os.path.join(save_path, "world.json")
    world_json_data = None
    if not os.path.exists(world_json_path):
        from core.ui.helpers.trait_config_loader import load_config_data
        w_data = getattr(game, 'world_setup_state', {}).get('world_data')
        if not w_data:
            w_data = load_config_data(core.data.config.get_world_config_path("world"))
        world_json_data = w_data

    # --- 1. PREPARE PLAYER DATA ---
    player_id = None
    player_data = None
    host_entry = None
    if getattr(game, 'player', None):
        player_id = getattr(game.player, 'player_id', None)
        if not player_id:
            player_id = str(uuid.uuid4())
            game.player.player_id = player_id

        attributes_base = {
            attr_id: game.player.progression.get_level(attr_id)
            for attr_id in game.player.progression.config.attributes.keys()
        }
        progression_data = {k: dict(v) for k, v in game.player.progression.attributes.items()}
        is_player_alive = not getattr(game.player, 'is_dead', False) and game.player.health > 0

        player_data = {
            "player_id": player_id,
            "game_mode": getattr(game, 'game_mode', None),
            "name": game.player.name,
            "sex": game.player.sex,
            "x": game.player.x,
            "y": game.player.y,
            "alive": is_player_alive,
            "map_filename": game.map_manager.current_map_filename,
            "zombies_killed": game.zombies_killed,
            "stats": {
                "health": game.player.health,
                "water": game.player.water,
                "food": game.player.food,
                "stamina": game.player.stamina,
                "infection": game.player.infection,
                "anxiety": game.player.anxiety,
                "drugs": game.player.drugs
            },
            "attributes": attributes_base,
            "progression": progression_data,
            "traits": list(game.player.traits),
            "known_recipes": list(game.player.known_recipes),
            "visuals": dict(game.player.visuals),
            "sounds": dict(game.player.sounds_data),
            "inventory": [serialize_item(i) for i in game.player.inventory if i],
            "belt": [serialize_item(i) for i in game.player.belt],
            "clothes": {slot: serialize_item(item) for slot, item in game.player.clothes.items()},
            "clothes_colors": {slot: list(getattr(item, 'color', WHITE)) for slot, item in game.player.clothes.items() if item},
            "quests": list(getattr(game.player, 'quests', [])),
            "completed_quests": list(getattr(game.player, 'completed_quests', [])),
            "quest_assignments": dict(getattr(game.player, 'quest_assignments', {})),
            "dialog_history": list(getattr(game.player, 'dialog_history', [])),
            "special_dialogs": list(getattr(game.player, 'special_dialogs', [])),
            "completed_milestones": list(getattr(game.player, 'completed_milestones', [])),
            "milestone_progress": dict(getattr(game.player, 'milestone_progress', {}))
        }
        host_entry = {
            "name": game.player.name,
            "playerID": f"{player_id}.json",
            "alive": is_player_alive,
            "x": int(game.player.x),
            "y": int(game.player.y)
        }

    # --- 2. SNAPSHOT NPCS ---
    npc_data = []
    saved_npc_ids = set()

    def add_npc_to_save(npc_obj, map_fname, l_idx):
        n_id = getattr(npc_obj, 'id', None)
        if n_id and n_id in saved_npc_ids: return
        if n_id: saved_npc_ids.add(n_id)

        safe_clothes = {
            slot: (item.to_dict() if (item and hasattr(item, 'to_dict')) else item)
            for slot, item in npc_obj.clothes.items()
        }
        safe_inventory = [i.to_dict() if hasattr(i, 'to_dict') else i for i in npc_obj.inventory]
        safe_weapon = npc_obj.equipped_weapon.to_dict() if (npc_obj.equipped_weapon and hasattr(npc_obj.equipped_weapon, 'to_dict')) else npc_obj.equipped_weapon
        safe_trade_stock = [i.to_dict() if hasattr(i, 'to_dict') else i for i in getattr(npc_obj, 'trade_stock', [])]

        npc_data.append({
            "id": n_id,
            "x": npc_obj.rect.x,
            "y": npc_obj.rect.y,
            "layer": getattr(npc_obj, 'layer', l_idx),
            "map_filename": getattr(npc_obj, 'map_filename', map_fname),
            "name": npc_obj.name,
            "health": npc_obj.health,
            "max_health": getattr(npc_obj, 'max_health', 100),
            "is_friendly": npc_obj.is_friendly,
            "is_static": getattr(npc_obj, 'is_static', False),
            "saved": bool(getattr(npc_obj, 'saved', False)),
            "is_at_lobby": bool(getattr(npc_obj, 'is_at_lobby', False)),
            "is_at_port": bool(getattr(npc_obj, 'is_at_port', False)),
            "assigned_quest": getattr(npc_obj, 'assigned_quest', None),
            "inventory": safe_inventory,
            "equipped_weapon": safe_weapon,
            "clothes": safe_clothes,
            "trade_stock": safe_trade_stock,
            "loot_table": list(getattr(npc_obj, 'loot_table', [])),
            "dialog_flags": list(getattr(npc_obj, 'dialog_flags', []))
        })

    curr_map = current_name
    curr_layer = curr_l
    for n in game.npcs:
        add_npc_to_save(n, curr_map, curr_layer)
    for map_fname, m_state in getattr(game, 'map_states', {}).items():
        if map_fname == curr_map: continue
        m_match = re.search(r'map_L(\d+)_', map_fname)
        l_idx = int(m_match.group(1)) if m_match else 1
        for n in m_state.get('npcs', []):
            add_npc_to_save(n, map_fname, l_idx)

    # --- 3. SNAPSHOT ZOMBIES ---
    zombie_data = []
    saved_zombie_ids = set()

    def add_zombie_to_save(z_obj, map_fname, l_idx):
        if getattr(z_obj, 'type', 'zombie') == 'animal': return
        z_id = getattr(z_obj, 'id', None)
        if z_id and z_id in saved_zombie_ids: return
        if z_id: saved_zombie_ids.add(z_id)

        safe_clothes = {}
        if hasattr(z_obj, 'clothes') and z_obj.clothes:
            for slot, item in z_obj.clothes.items():
                safe_clothes[slot] = item.to_dict() if (item and hasattr(item, 'to_dict')) else item

        safe_inventory = [i.to_dict() if hasattr(i, 'to_dict') else i for i in getattr(z_obj, 'inventory', [])]
        zombie_data.append({
            "id": z_id,
            "x": z_obj.x,
            "y": z_obj.y,
            "layer": getattr(z_obj, 'layer', l_idx),
            "map_filename": getattr(z_obj, 'map_filename', map_fname),
            "health": z_obj.health,
            "max_health": getattr(z_obj, 'max_health', 10),
            "name": getattr(z_obj, 'name', 'Zombie'),
            "sex": getattr(z_obj, 'sex', 'Male'),
            "vaccine": getattr(z_obj, 'vaccine', False),
            "speed": getattr(z_obj, 'speed', 1.0),
            "loot_table": list(getattr(z_obj, 'loot_table', [])),
            "inventory": safe_inventory,
            "clothes": safe_clothes,
            "sprites": dict(getattr(z_obj, 'sprites_data', {}))
        })

    for z in game.zombies:
        add_zombie_to_save(z, curr_map, curr_layer)
    for map_fname, m_state in getattr(game, 'map_states', {}).items():
        if map_fname == curr_map: continue
        m_match = re.search(r'map_L(\d+)_', map_fname)
        l_idx = int(m_match.group(1)) if m_match else 1
        for z in m_state.get('zombies', []):
            add_zombie_to_save(z, map_fname, l_idx)

    # --- 4. SNAPSHOT ANIMALS ---
    animal_data = []
    saved_animal_ids = set()

    def add_animal_to_save(item, map_fname, l_idx):
        if not isinstance(item, Animal):
            return
        a_id = getattr(item, 'id', None)
        if a_id and a_id in saved_animal_ids:
            return
        if a_id:
            saved_animal_ids.add(a_id)

        safe_clothes = {}
        if hasattr(item, 'clothes') and item.clothes:
            for slot, it in item.clothes.items():
                safe_clothes[slot] = it.to_dict() if (it and hasattr(it, 'to_dict')) else it

        safe_inventory = [i.to_dict() if hasattr(i, 'to_dict') else i for i in getattr(item, 'inventory', [])]
        animal_data.append({
            "id": a_id,
            "x": item.x,
            "y": item.y,
            "layer": getattr(item, 'layer', l_idx),
            "map_filename": getattr(item, 'map_filename', None) or map_fname,
            "health": item.health,
            "max_health": getattr(item, 'max_health', 10),
            "name": getattr(item, 'name', 'Animal'),
            "type": "animal",
            "speed": getattr(item, 'speed', 1.0),
            "loot_table": list(getattr(item, 'loot_table', [])),
            "inventory": safe_inventory,
            "clothes": safe_clothes,
            "sprites": dict(getattr(item, 'sprites_data', {}))
        })

    for item in game.items_on_ground:
        add_animal_to_save(item, curr_map, curr_layer)
    for map_fname, m_state in getattr(game, 'map_states', {}).items():
        if map_fname == curr_map:
            continue
        m_match = re.search(r'map_L(\d+)_', map_fname)
        l_idx = int(m_match.group(1)) if m_match else 1
        for item in m_state.get('active_animals', []) + m_state.get('items_on_ground', []):
            add_animal_to_save(item, map_fname, l_idx)

    # --- 5. SNAPSHOT VEHICLES ---
    vehicle_data = []
    for v in game.containers:
        if not isinstance(v, Vehicle):
            continue
        safe_inv = [i.to_dict() if hasattr(i, 'to_dict') else i for i in getattr(v, 'inventory', [])]
        safe_equipment = {}
        if hasattr(v, 'equipment'):
            for slot, item in v.equipment.items():
                safe_equipment[slot] = item.to_dict() if (item and hasattr(item, 'to_dict')) else item
        vehicle_data.append({
            "id": str(uuid.uuid4()),
            "x": v.rect.x,
            "y": v.rect.y,
            "name": v.name,
            "facing": getattr(v, 'facing', 'right'),
            "inventory": safe_inv,
            "equipment": safe_equipment,
            "lights": getattr(v, 'lights', 'off')
        })

    # --- 6. SNAPSHOT CONTAINERS & GROUND ITEMS ---
    container_data = []
    saved_container_keys = set()
    for c in game.containers:
        if isinstance(c, Vehicle): continue
        if getattr(c, 'item_type', '') == 'maptile_container' and not getattr(c, 'is_opened', False): continue
        ckey = f"{c.rect.x if hasattr(c, 'rect') else c.x}_{c.rect.y if hasattr(c, 'rect') else c.y}"
        if ckey in saved_container_keys: continue
        saved_container_keys.add(ckey)
        safe_inv = [i.to_dict() if hasattr(i, 'to_dict') else i for i in getattr(c, 'inventory', [])]
        container_data.append({
            "id": str(uuid.uuid4()),
            "x": c.rect.x if hasattr(c, 'rect') else c.x,
            "y": c.rect.y if hasattr(c, 'rect') else c.y,
            "inventory": safe_inv,
            "is_opened": True
        })

    if curr_map:
        game.map_states.setdefault(curr_map, {})
        game.map_states[curr_map]['items_on_ground'] = [
            it for it in game.items_on_ground if not isinstance(it, Animal) and getattr(it, 'type', '') != 'animal'
        ]

    safe_ground_items = []
    seen_item_ids = set()

    def add_item_to_save(it, map_fname, layer_idx):
        if not it or isinstance(it, Animal) or getattr(it, 'type', '') == 'animal':
            return
        item_id = getattr(it, 'id', None)
        if item_id and item_id in seen_item_ids:
            return
        if item_id:
            seen_item_ids.add(item_id)

        actual_layer = layer_idx
        if hasattr(it, 'layer') and it.layer is not None:
            actual_layer = it.layer
        elif layer_idx is not None:
            actual_layer = layer_idx
            it.layer = layer_idx

        actual_map = map_fname
        if hasattr(it, 'map_filename') and it.map_filename:
            actual_map = it.map_filename
        else:
            it.map_filename = map_fname

        item_data = it.to_dict() if hasattr(it, 'to_dict') else it
        if isinstance(item_data, dict):
            item_data['layer'] = actual_layer
            item_data['map_filename'] = actual_map
            if getattr(it, 'is_placed', False):
                item_data['is_placed'] = True

        safe_ground_items.append({
            "data": item_data,
            "x": it.rect.x if hasattr(it, 'rect') else it.x,
            "y": it.rect.y if hasattr(it, 'rect') else it.y,
            "layer": actual_layer,
            "map_filename": actual_map
        })

    for it in game.items_on_ground:
        add_item_to_save(it, curr_map, curr_layer)
    for map_fname, m_state in getattr(game, 'map_states', {}).items():
        if map_fname == curr_map:
            continue
        m_match = re.search(r'map_L(\d+)_', map_fname)
        l_idx = int(m_match.group(1)) if m_match else 1
        for it in m_state.get('items_on_ground', []):
            add_item_to_save(it, map_fname, l_idx)

    saved_farm_crops = []
    for map_name, m_state in game.map_states.items():
        if 'farm_crops' in m_state:
            for (gx, gy), c_data in m_state['farm_crops'].items():
                saved_farm_crops.append({
                    'map': map_name,
                    'gx': gx,
                    'gy': gy,
                    'plant_tile': c_data['plant_tile'],
                    'harvest_tile': c_data['harvest_tile'],
                    'item': c_data['item'],
                    'min': c_data['min'],
                    'max': c_data['max'],
                    'total_hours': c_data['total_hours'],
                    'remaining_hours': c_data['remaining_hours'],
                    'layer': c_data.get('layer', 1)
                })

    saved_barricades = []
    for map_name, m_state in game.map_states.items():
        if 'barricades' in m_state:
            for (gx, gy), b in m_state['barricades'].items():
                saved_barricades.append({
                    'map': map_name,
                    'gx': gx,
                    'gy': gy,
                    'item_name': b['item_name'],
                    'health': b['health'],
                    'max_health': b['max_health'],
                    'remove_items': list(b['remove_items']),
                    'remove_time': b['remove_time']
                })

    saved_explored_tiles = {}
    if hasattr(game, 'explored_tiles_dict'):
        curr_map_name = getattr(game.map_manager, 'current_map_filename', '')
        cur_explored = getattr(game, 'explored_tiles', None)
        if curr_map_name and isinstance(cur_explored, (bytearray, bytes)) and len(cur_explored) > 0:
            game.explored_tiles_dict[curr_map_name] = cur_explored
        for m_name, b_arr in game.explored_tiles_dict.items():
            if isinstance(b_arr, (bytearray, bytes)):
                saved_explored_tiles[m_name] = b_arr.hex()

    saved_gps_explored_tiles = {}
    if hasattr(game, 'gps_explored_dict'):
        curr_map_name = getattr(game.map_manager, 'current_map_filename', '')
        cur_gps_explored = getattr(game, 'gps_explored_tiles', None)
        if curr_map_name and isinstance(cur_gps_explored, (bytearray, bytes)) and len(cur_gps_explored) > 0:
            game.gps_explored_dict[curr_map_name] = cur_gps_explored
        for m_name, b_arr in game.gps_explored_dict.items():
            if isinstance(b_arr, (bytearray, bytes)):
                saved_gps_explored_tiles[m_name] = b_arr.hex()

    saved_open_modals = []
    for m in getattr(game, 'modals', []):
        m_type = m.get('type')
        if not m_type or m_type in ('belt',):
            continue
        m_entry = {
            'type': m_type,
            'position': [m['rect'].x, m['rect'].y] if 'rect' in m else list(m.get('position', (0, 0))),
            'active_tab': m.get('active_tab'),
            'scroll_offset_y': m.get('scroll_offset_y', 0)
        }
        if m_type == 'container' and m.get('item'):
            c_it = m['item']
            m_entry['item_id'] = getattr(c_it, 'id', None)
            m_entry['item_name'] = getattr(c_it, 'name', None)
            if hasattr(c_it, 'rect'):
                m_entry['item_pos'] = [c_it.rect.x, c_it.rect.y]
        saved_open_modals.append(m_entry)

    world_data = {
        "game_mode": getattr(game, 'game_mode', None),
        "time": {
            "game_time_ms": game.world_time.game_time_ms,
            "day_count": game.world_time.day_count
        },
        "layer_spawn_triggers": {str(k): [list(c) for c in v] for k, v in game.layer_spawn_triggers.items()},
        "layer_animal_spawn_triggers": {str(k): [list(c) for c in v] for k, v in getattr(game, 'layer_animal_spawn_triggers', {}).items()},
        "items": safe_ground_items,
        "containers": container_data,
        "open_modals": saved_open_modals,
        "modal_positions": dict(game.last_modal_positions),
        "barricades": saved_barricades,
        "farm_crops": saved_farm_crops,
        "radio_frequencies": dict(getattr(game, 'radio_frequencies', {})),
        "current_radio_freq": getattr(game, 'current_radio_freq', 110.42),
        "explored_tiles": saved_explored_tiles,
        "respawn_point": dict(game.respawn_point) if isinstance(getattr(game, 'respawn_point', None), dict) else None,
        "gps_explored_tiles": saved_gps_explored_tiles,
        "quest_markers": [dict(qm) for qm in getattr(game, 'quest_markers', [])],
        "processed_quest_marker_ids": list(getattr(game, 'processed_quest_marker_ids', set())),
        "player_corpse_markers": [dict(pm) for pm in getattr(game, 'player_corpse_markers', [])]
    }

    return {
        "save_path": save_path,
        "player_dir": player_dir,
        "copy_map_src": copy_map_src,
        "map_dst": map_dst,
        "csv_files": csv_files,
        "world_json_path": world_json_path,
        "world_json_data": world_json_data,
        "game_mode": getattr(game, 'game_mode', None),
        "player_id": player_id,
        "player_data": player_data,
        "host_entry": host_entry,
        "npc_data": npc_data,
        "zombie_data": zombie_data,
        "animal_data": animal_data,
        "vehicle_data": vehicle_data,
        "world_data": world_data,
    }

def _write_save_snapshot(snapshot, logger=None):
    """Writes a previously captured snapshot to disk under _save_lock."""
    import csv
    with _save_lock:
        save_path = snapshot["save_path"]
        player_dir = snapshot["player_dir"]
        os.makedirs(save_path, exist_ok=True)
        os.makedirs(player_dir, exist_ok=True)

        copy_map_src = snapshot["copy_map_src"]
        map_dst = snapshot["map_dst"]
        if copy_map_src and copy_map_src != map_dst:
            if os.path.exists(map_dst):
                shutil.rmtree(map_dst)
            shutil.copytree(copy_map_src, map_dst, dirs_exist_ok=True)

        os.makedirs(map_dst, exist_ok=True)
        for fname, rows in snapshot["csv_files"].items():
            with open(os.path.join(map_dst, fname), 'w', newline='') as f:
                csv.writer(f).writerows(rows)

        if snapshot["world_json_data"] is not None and not os.path.exists(snapshot["world_json_path"]):
            from core.ui.helpers.trait_config_loader import save_config_json
            save_config_json(snapshot["world_json_data"], snapshot["world_json_path"])

        host_path = os.path.join(save_path, "host.json")
        host_data = {
            "os": platform.system(),
            "game_mode": snapshot["game_mode"],
            "host": {},
            "remote": {}
        }
        if os.path.exists(host_path):
            try:
                with open(host_path, "r") as f:
                    existing_host = json.load(f)
                if isinstance(existing_host, dict):
                    if "host" in existing_host:
                        host_data["host"] = existing_host["host"]
                    elif "players" in existing_host:
                        host_data["host"] = existing_host["players"]
                    if "remote" in existing_host:
                        host_data["remote"] = existing_host["remote"]
            except Exception as e:
                if logger:
                    logger.info(f"Could not read existing host.json: {e}")

        if snapshot["player_id"] and snapshot["player_data"] is not None:
            player_file_path = os.path.join(player_dir, f"{snapshot['player_id']}.json")
            with open(player_file_path, "w") as f:
                json.dump(snapshot["player_data"], f, indent=4)
            if snapshot["host_entry"] is not None:
                host_data["host"][snapshot["player_id"]] = snapshot["host_entry"]

        with open(host_path, "w") as f:
            json.dump(host_data, f, indent=4)

        with open(os.path.join(save_path, "npc.json"), "w") as f:
            json.dump(snapshot["npc_data"], f, indent=4)

        with open(os.path.join(save_path, "zombies.json"), "w") as f:
            json.dump(snapshot["zombie_data"], f, indent=4)

        with open(os.path.join(save_path, "animal.json"), "w") as f:
            json.dump(snapshot["animal_data"], f, indent=4)

        with open(os.path.join(save_path, "vehicles.json"), "w") as f:
            json.dump(snapshot["vehicle_data"], f, indent=4)

        with open(os.path.join(save_path, "world.jsonl"), "w") as f:
            json.dump(snapshot["world_data"], f, indent=4)

        if logger:
            logger.info("Game saved successfully!")

def save_game(game, async_io=None):
    global _active_save_thread
    if async_io is None:
        async_io = (threading.current_thread() is threading.main_thread())

    flush_pending_save()

    try:
        snapshot = _build_save_snapshot(game)
        game.logger.info(f"Saving game to {snapshot['save_path']}...")

        if not async_io:
            _write_save_snapshot(snapshot, logger=game.logger)
            return True

        def _worker():
            try:
                _write_save_snapshot(snapshot, logger=game.logger)
            except Exception as e:
                game.logger.info(f"Error saving game in background: {e}")
                import traceback
                traceback.print_exc()

        _active_save_thread = threading.Thread(target=_worker, daemon=True)
        _active_save_thread.start()
        return True
    except Exception as e:
        game.logger.info(f"Error building save snapshot: {e}")
        import traceback
        traceback.print_exc()
        return False