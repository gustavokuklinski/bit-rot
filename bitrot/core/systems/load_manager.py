# core/systems/load_manager.py

import os
import json
import re
import uuid
import pygame
import random
from datetime import datetime
from core.data.config import *
import core.data.config
from core.entities.player.player import Player
from core.entities.zombie.zombie import Zombie
from core.entities.zombie.corpse import Corpse
from core.entities.animal.animal import Animal
from core.entities.item.item import Item
from core.entities.npc.npc import NPC
from core.entities.vehicle.vehicle import Vehicle
from core.map.world_layers import load_all_map_layers, set_active_layer
from core.map.map_loader import parse_layered_map_layout
from core.map.spawn_manager import (
    get_house_spawn_position, spawn_initial_zombies, manage_dynamic_npcs,
    spawn_l2_population, spawn_random_vehicles, spawn_animals
)
from core.map.procedural.generator import ProceduralGenerator
from core.map.world_time import WorldTime
from core.ui.assets import load_assets
from core.systems.quadtree import Quadtree
from core.entities.item.item_helpers import deserialize_item
from core.data.radio_manager import RadioManager
from core.placement import find_free_tile
from core.systems.save_manager import save_game, flush_pending_save
from core.systems.utils import teleport_player_to_chunk
from core.ui.notifications import add_notification
from core.data.localization import tr
from core.ui.helpers.keybinds import get_open_ui_prompt_text
from core.data.player_json_parser import parse_player_data
from core.ui.helpers.trait_config_loader import TRAIT_DEFINITIONS, load_config_data

def _resolve_cli_path(raw_path):
    if not raw_path:
        return None
    p = str(raw_path).strip()
    if os.path.exists(p):
        return p
    rel = p.lstrip('/\\')
    if rel.startswith('bitrot/'):
        rel_stripped = rel[len('bitrot/'):]
    elif rel.startswith('bitrot\\'):
        rel_stripped = rel[len('bitrot\\'):]
    else:
        rel_stripped = rel

    for cand in (
        os.path.join(BASE_DIR, rel),
        os.path.join(BASE_DIR, rel_stripped),
        os.path.join(get_writable_dir(), rel),
        os.path.join(get_writable_dir(), rel_stripped),
    ):
        if os.path.exists(cand):
            return cand
    return p

def _load_debug_world_data(world_path):
    if not world_path:
        return load_config_data(core.data.config.get_world_config_path("world"))
    resolved = _resolve_cli_path(world_path)
    if not resolved or not os.path.exists(resolved):
        print(f"[Debug] Warning: World template not found at '{world_path}', using default world.")
        return load_config_data(core.data.config.get_world_config_path("world"))

    try:
        with open(resolved, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict) and 'builds' in raw and isinstance(raw['builds'], dict) and raw['builds']:
            stem = os.path.splitext(os.path.basename(resolved))[0].lower()
            build_node = raw['builds'].get(stem) or next(iter(raw['builds'].values()))
            return build_node.get('world', build_node)
        return raw.get('world', raw)
    except Exception as e:
        print(f"[Debug] Error loading world JSON '{resolved}': {e}")
        return load_config_data(core.data.config.get_world_config_path("world"))

def _extract_name_from_item_json(raw_arg):
    resolved = _resolve_cli_path(raw_arg)
    if resolved and os.path.exists(resolved) and resolved.lower().endswith('.json'):
        try:
            with open(resolved, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, list) and data and isinstance(data[0], dict):
                node = data[0].get('item', data[0].get('cloth', data[0]))
                if isinstance(node, dict) and node.get('name'):
                    return node['name']
            elif isinstance(data, dict):
                if data.get('name'):
                    return data['name']
                for key in ('item', 'cloth', 'items', 'clothes'):
                    sub = data.get(key)
                    if isinstance(sub, dict):
                        if sub.get('name'):
                            return sub['name']
                        first_val = next(iter(sub.values()), None)
                        if isinstance(first_val, dict) and first_val.get('name'):
                            return first_val['name']
                    elif isinstance(sub, list) and sub and isinstance(sub[0], dict) and sub[0].get('name'):
                        return sub[0]['name']
        except Exception as e:
            print(f"[Debug] Error parsing JSON '{resolved}': {e}")
    return str(raw_arg).strip()

def prepare_debug_game(game, debug_config):
    game.debug_tab_unlocked = True

    world_path = debug_config.get('world')
    world_data = _load_debug_world_data(world_path)
    game_mode = 'debug'
    if world_path:
        game_mode = os.path.splitext(os.path.basename(world_path))[0] or 'debug'

    # Resolve seed and chunk count from world template
    map_cfg = world_data.get('map', {}) if isinstance(world_data, dict) else {}
    raw_chunks = map_cfg.get('map_chunks', map_cfg.get('chunks', {}))
    chunks_val = raw_chunks.get('value') if isinstance(raw_chunks, dict) else raw_chunks
    try:
        chunks = int(chunks_val) if chunks_val is not None else core.data.config.MAP_CHUNKS
    except (ValueError, TypeError):
        chunks = core.data.config.MAP_CHUNKS

    seed_node = map_cfg.get('seed', map_cfg.get('world_seed', {}))
    raw_seed = seed_node.get('value', '') if isinstance(seed_node, dict) else str(seed_node or '')
    raw_seed = str(raw_seed).strip()
    if not raw_seed:
        raw_seed = "".join(str(random.randint(0, 9)) for _ in range(12))
    world_seed = raw_seed if raw_seed.startswith(f"{chunks}-") else f"{chunks}-{raw_seed}"

    # Parse player template
    player_path = _resolve_cli_path(debug_config.get('player')) if debug_config.get('player') else None
    base_data, trait_names = parse_player_data(filepath=player_path)
    if not base_data:
        base_data = {'name': 'DebugPlayer', 'sex': 'Male', 'stats': {}, 'attributes': {}, 'clothes': {}, 'visuals': {}}

    player_data = dict(base_data)
    player_data['player_id'] = str(uuid.uuid4())
    player_data['traits'] = list(trait_names)
    player_data.setdefault('visuals', {'center': 'player.png', 'left': 'player_left.png', 'right': 'player_right.png'})
    player_data['sounds'] = {'steps': 'steps.ogg'}

    # Apply trait stat/level bonuses if defined
    attrs = {k: (v.copy() if isinstance(v, dict) else v) for k, v in player_data.get('attributes', {}).items()}
    stats = dict(player_data.get('stats', {}))
    for t_id in player_data['traits']:
        t_def = TRAIT_DEFINITIONS.get(t_id, {})
        for attr, val in t_def.get('starting_levels', {}).items():
            if attr in attrs:
                if isinstance(attrs[attr], dict):
                    attrs[attr]['level'] = max(0, attrs[attr].get('level', 0) + val)
                else:
                    attrs[attr] = max(0, attrs[attr] + val)
        if 'drugs' in t_def.get('stats', {}):
            stats['drugs'] = max(float(stats.get('drugs', 0.0)), float(t_def['stats']['drugs']))
    player_data['attributes'] = attrs
    player_data['stats'] = stats

    # Collect CLI spawned items and clothes
    spawn_names = []
    for raw_item in debug_config.get('spawn_items', []) or []:
        iname = _extract_name_from_item_json(raw_item)
        if iname:
            spawn_names.append(iname)
    for raw_cloth in debug_config.get('spawn_clothes', []) or []:
        cname = _extract_name_from_item_json(raw_cloth)
        if cname:
            spawn_names.append(cname)

    player_data['debug_spawn_items'] = spawn_names
    player_data['debug_weather'] = debug_config.get('weather')
    player_data['debug_time'] = debug_config.get('time')
    player_data['game_mode'] = game_mode
    player_data['game_settings'] = world_data
    player_data['world_seed'] = world_seed

    game.game_mode = game_mode
    game.loading_data = player_data
    game.loading_done = False
    game.game_state = 'LOADING'

def load_map(game, map_filename):
    game.all_map_layers.clear()
    game.all_ground_layers.clear()
    game.all_spawn_layers.clear()
    if hasattr(game, 'all_roof_layers'):
        game.all_roof_layers.clear()
    if hasattr(game, 'all_light_layers'):
        game.all_light_layers.clear()
    game.layer_items.clear()
    game.layer_zombies.clear()

    if hasattr(game, 'layer_animals'):
        game.layer_animals.clear()
    if hasattr(game, 'layer_npcs'):
        game.layer_npcs.clear()

    # Safety check: if the file does not exist, find an available Layer 1 map file in the folder
    target_path = os.path.join(game.map_manager.map_folder, map_filename)
    if not os.path.exists(target_path):
        if os.path.exists(game.map_manager.map_folder):
            for f in sorted(os.listdir(game.map_manager.map_folder)):
                if f.startswith("map_L1_") and f.endswith("_map.csv"):
                    map_filename = f
                    break

    game.map_manager.current_map_filename = map_filename
    
    # Pass the current map folder (save folder) to the loader
    game.all_map_layers, game.all_ground_layers, game.all_spawn_layers, game.all_roof_layers, game.all_light_layers = \
        load_all_map_layers(map_filename, base_path=game.map_manager.map_folder)

    if 1 not in game.all_map_layers:
        raise FileNotFoundError(f"Base map file {map_filename} (Layer 1) could not be loaded from {game.map_manager.map_folder}.")

    match = re.search(r'map_L(\d+)_', map_filename)
    layer_index = int(match.group(1)) if match else 1
    
    chunk_match = re.match(r'map_L\d+_(\d+)_(\d+)_map\.csv', map_filename)
    if chunk_match and getattr(game, 'generator', None) and hasattr(game.generator, 'pregenerate_neighbor_chunks_async'):
        game.generator.pregenerate_neighbor_chunks_async(int(chunk_match.group(1)), int(chunk_match.group(2)))

    set_active_layer(game, layer_index, skip_cache_save=True)
    
    # Parse the active chunk layer layout to extract physical barriers and containers
    base_layout = game.all_map_layers.get(layer_index)
    ground_layout = game.all_ground_layers.get(layer_index)
    spawn_layout = game.all_spawn_layers.get(layer_index)
    roof_layout = game.all_roof_layers.get(layer_index)
    light_layout = game.all_light_layers.get(layer_index)

    obstacles, renderable_tiles, player_spawn, zombie_spawns, item_spawns, containers, roofs, lights, npc_spawns, animal_spawns = parse_layered_map_layout(
        base_layout, ground_layout, spawn_layout, roof_layout, light_layout, game.tile_manager
    )
    
    if base_layout:
        game.map_width_pixels = len(base_layout[0]) * TILE_SIZE
        game.map_height_pixels = len(base_layout) * TILE_SIZE

    game.obstacles = obstacles
    game.containers = containers
    game.renderable_tiles = renderable_tiles
    game.npc_spawn_points = npc_spawns
    game.current_zombie_spawns = zombie_spawns
    game.current_animal_spawns = animal_spawns
    game.player_spawn = player_spawn

    game.spawn_point_grid.clear()
    game.animal_spawn_point_grid = {}
    grid_scale = getattr(game, 'SPAWN_GRID_SIZE', 512)
    for sp_pos in game.current_zombie_spawns:
        grid_cell = (int(sp_pos[0] // grid_scale), int(sp_pos[1] // grid_scale))
        game.spawn_point_grid.setdefault(grid_cell, []).append(sp_pos)
        
    for sp_pos in game.current_animal_spawns:
        grid_cell = (int(sp_pos[0] // grid_scale), int(sp_pos[1] // grid_scale))
        game.animal_spawn_point_grid.setdefault(grid_cell, []).append(sp_pos)


    map_vehicles = [obj for obj in containers if isinstance(obj, Vehicle)]
    for v in map_vehicles:
        if v in containers: containers.remove(v)
        if v.rect in obstacles: obstacles.remove(v.rect)
    
    from core.systems.utils import is_lobby_protected_tile
    map_vehicles = [
        v for v in map_vehicles
        if not is_lobby_protected_tile(
            game, int(v.rect.x // TILE_SIZE), int(v.rect.y // TILE_SIZE), layer_idx=layer_index
        )
    ]

    game.map_manager.vehicles = map_vehicles
    game.vehicles = map_vehicles
    game.is_giant_map = False

    game.cached_obstacle_grid = {}
    game.cached_obstacle_count = -1
    game.cached_obstacle_sig = None
    
    return None

def handle_player_death(game):
    """
    Saves player belongings into a yellow corpse (utils only from gear)
    with a 30-minute decay timer and marks the player as deceased in host.rot.
    """
    if not getattr(game, 'player', None) or getattr(game.player, 'is_dead', False):
        return

    game.player.is_dead = True
    game.modals = []
    if hasattr(game, 'context_menu'):
        game.context_menu['active'] = False
    game.is_aiming = False
    game.player.is_aiming = False

    from core.map.spawn_manager import async_spawner
    async_spawner.clear_pending()
    raw_death_pos = (game.player.rect.centerx, game.player.rect.centery)
    death_layer = getattr(game, 'current_layer_index', 1)
    death_map = getattr(game.map_manager, 'current_map_filename', f"map_L{death_layer}_0_0_map.csv")
    player_id = getattr(game.player, 'player_id', None) or str(uuid.uuid4())

    from core.systems.utils import get_safe_non_door_pos
    death_pos = get_safe_non_door_pos(game, raw_death_pos)

    if hasattr(game, 'logger'):
        game.logger.info(f"Player '{game.player.name}' (ID: {player_id}) died at {death_pos} on Layer {death_layer} ({death_map}). Creating 30-minute yellow corpse...")

    # 1. Safely exit vehicle if seated
    if getattr(game.player, 'vehicle', None):
        try:
            game.player.exit_vehicle(game)
        except Exception as e:
            if hasattr(game, 'logger'):
                game.logger.info(f"Error exiting vehicle on death: {e}")

    # 2. Create yellow corpse permanently tagged with the exact layer of death
    try:
        spawn_game_h = game.get_current_game_hours() if hasattr(game, 'get_current_game_hours') else 0.0
        corpse = Corpse(
            name=f"Corpse of {game.player.name}",
            capacity=35,
            pos=death_pos,
            image_path="player/dead.png",
            is_permanent=False,
            is_player_corpse=True,
            layer=death_layer,
            map_filename=death_map,
            decay_hours=48.0,
            spawn_game_hours=spawn_game_h
        )
        corpse.layer = death_layer
        corpse.map_filename = death_map

        m_match = re.match(r'map_L\d+_(\d+)_(\d+)_map\.csv', str(death_map))
        m_gx = int(m_match.group(1)) if m_match else 0
        m_gy = int(m_match.group(2)) if m_match else 0
        if not hasattr(game, 'player_corpse_markers'):
            game.player_corpse_markers = []
        game.player_corpse_markers.append({
            'id': corpse.id,
            'map_filename': death_map,
            'layer': death_layer,
            'gx': m_gx,
            'gy': m_gy,
            'tx': int(death_pos[0] // TILE_SIZE),
            'ty': int(death_pos[1] // TILE_SIZE),
            'x': int(death_pos[0]),
            'y': int(death_pos[1]),
            'spawn_game_hours': corpse.spawn_game_hours,
            'decay_hours': 48.0,
            'player_name': getattr(game.player, 'name', 'Player')
        })

        # Inventory and Belt
        for it in list(getattr(game.player, 'inventory', [])):
            if it: corpse.inventory.append(it)
        for it in list(getattr(game.player, 'belt', [])):
            if it: corpse.inventory.append(it)

        # Gear: Only include utility items ('util', 'util2', 'util3')
        util_slots = {'util', 'util2', 'util3'}
        for slot, it in getattr(game.player, 'clothes', {}).items():
            if it and str(slot).lower() in util_slots:
                corpse.inventory.append(it)

        if corpse not in game.items_on_ground:
            game.items_on_ground.append(corpse)

        # Record corpse into the death map's state
        if not hasattr(game, 'map_states'):
            game.map_states = {}
        game.map_states.setdefault(death_map, {})
        if 'items_on_ground' not in game.map_states[death_map]:
            game.map_states[death_map]['items_on_ground'] = []
        if corpse not in game.map_states[death_map]['items_on_ground']:
            game.map_states[death_map]['items_on_ground'].append(corpse)

        if hasattr(game, 'visible_items') and corpse not in game.visible_items:
            game.visible_items.append(corpse)

        if hasattr(game, 'spatial_manager'):
            game.spatial_manager.rebuild_item_grid(force=True)

    except Exception as e:
        if hasattr(game, 'logger'):
            game.logger.info(f"Error creating corpse on death: {e}")

    # 3. Clear dead player's items to avoid duplication
    game.player.inventory = []
    game.player.belt = [None] * game.player.get_max_belt_slots()
    game.player.clothes = {}
    game.player.active_weapon = None

    

    # 5. Save world and update host.rot
    if getattr(game, 'current_save_folder_name', None):
        if getattr(core.data.config, 'PERMADEATH', False):
            import shutil
            try:
                save_path = os.path.join(get_writable_dir(), "data.rot", "save", "game", game.current_save_folder_name)
                if os.path.exists(save_path):
                    shutil.rmtree(save_path)
                    if hasattr(game, 'logger'):
                        game.logger.info(f"Permadeath enabled: Deleted save {save_path}")
            except Exception as e:
                if hasattr(game, 'logger'):
                    game.logger.info(f"Error deleting save for permadeath: {e}")
            game.current_save_folder_name = None  # Wipe the pointer so UI knows it's dead
        else:
            try:
                game.save_game()
            except Exception as e:
                if hasattr(game, 'logger'):
                    game.logger.info(f"Error saving game on death: {e}")

def respawn_player_in_world(game, new_player_data, save_folder_name):
    """Loads existing world state and spawns a new character in the same map."""
    game._is_respawning_player = True
    try:
        load_game(game, save_folder_name)

        if new_player_data.get('game_mode'):
            game.game_mode = new_player_data['game_mode']
        game.zombies_killed = 0
        game.current_save_folder_name = save_folder_name
        game.player_name = new_player_data.get('name', "Player")

        # Generate a fresh unique ID for this new player
        new_player_data['player_id'] = str(uuid.uuid4())
        core.data.config.apply_player_traits_config(new_player_data.get('traits', []))
        new_player = Player(player_data=new_player_data)
        new_player.game = game
        new_player.player_id = new_player_data['player_id']
        game.player = new_player

        initial_loot = new_player_data.get('initial_loot', [])
        game.player.inventory = [Item.create_from_name(name) for name in initial_loot if Item.create_from_name(name)]

        # Locate safe spawn position in the existing map
        respawned_at_custom = False
        rp = getattr(game, 'respawn_point', None)
        if isinstance(rp, dict) and rp.get('map_filename'):
            rp_map = rp['map_filename']
            m_rp = re.match(r'map_L(\d+)_(\d+)_(\d+)_map\.csv', rp_map)
            rp_layer = int(rp.get('layer', m_rp.group(1) if m_rp else 1))

            if rp_map != getattr(game.map_manager, 'current_map_filename', ''):
                if m_rp:
                    teleport_player_to_chunk(game, int(m_rp.group(2)), int(m_rp.group(3)), dest_layer=rp_layer)
                elif rp_map in game.map_manager.map_files:
                    load_map(game, rp_map)

            target_gx, target_gy = None, None
            if getattr(game.map_manager, 'current_map_filename', '') == rp_map:
                if rp.get('kind') == 'item':
                    for it in getattr(game, 'items_on_ground', []):
                        if not getattr(it, 'is_placed', False) or not getattr(it, 'set_respawn', False):
                            continue
                        if getattr(it, 'layer', rp_layer) != rp_layer:
                            continue
                        if (rp.get('item_id') and getattr(it, 'id', None) == rp.get('item_id')) or (
                            getattr(it, 'name', '') == rp.get('item_name')
                            and int(it.rect.centerx // TILE_SIZE) == rp.get('gx')
                            and int(it.rect.centery // TILE_SIZE) == rp.get('gy')
                        ):
                            target_gx = int(it.rect.centerx // TILE_SIZE)
                            target_gy = int(it.rect.centery // TILE_SIZE)
                            break
                elif rp.get('kind') == 'map_tile':
                    gx, gy = int(rp.get('gx', -1)), int(rp.get('gy', -1))
                    if getattr(game, 'map_data', None) and 0 <= gy < len(game.map_data) and 0 <= gx < len(game.map_data[0]):
                        t_def = game.map_manager.get_tile_at(gx, gy)
                        cur_char = game.map_data[gy][gx]
                        if t_def and t_def.get('set_respawn', False) and (not rp.get('tile_char') or cur_char == rp.get('tile_char')):
                            target_gx, target_gy = gx, gy

            if target_gx is not None and target_gy is not None:
                from core.systems.utils import is_rect_on_door_or_window
                map_h = len(game.map_data) if getattr(game, 'map_data', None) else 0
                map_w = len(game.map_data[0]) if map_h > 0 else 0
                g_data = getattr(game, 'all_ground_layers', {}).get(rp_layer) or getattr(game, 'ground_data', None)

                spawn_pos = None
                for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (-1, 1), (1, -1), (-1, -1)):
                    cand_gx, cand_gy = target_gx + dx, target_gy + dy
                    if not (0 <= cand_gy < map_h and 0 <= cand_gx < map_w):
                        continue
                    t_def = game.map_manager.get_tile_at(cand_gx, cand_gy)
                    if t_def and t_def.get('is_obstacle', False):
                        continue
                    if g_data and 0 <= cand_gy < len(g_data) and 0 <= cand_gx < len(g_data[cand_gy]):
                        gt = str(g_data[cand_gy][cand_gx]).lower().strip()
                        if 'water' in gt or 'petrol' in gt or gt == '':
                            continue
                    cand_rect = pygame.Rect(cand_gx * TILE_SIZE, cand_gy * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                    if any(cand_rect.colliderect(ob) for ob in getattr(game, 'obstacles', [])):
                        continue
                    if is_rect_on_door_or_window(game, cand_rect):
                        continue
                    spawn_pos = (cand_gx * TILE_SIZE, cand_gy * TILE_SIZE)
                    break

                if not spawn_pos:
                    spawn_pos = find_free_tile(game.player.rect, game.obstacles, initial_pos=(target_gx * TILE_SIZE, target_gy * TILE_SIZE), max_radius=3)
                if not spawn_pos:
                    spawn_pos = (target_gx * TILE_SIZE, target_gy * TILE_SIZE)

                game.player.x = float(spawn_pos[0])
                game.player.y = float(spawn_pos[1])
                game.player.rect.topleft = (int(spawn_pos[0]), int(spawn_pos[1]))
                game.player.vx = 0
                game.player.vy = 0

                view_w = int(game.dynamic_w / game.zoom_level)
                view_h = int(game.dynamic_h / game.zoom_level)
                game.true_camera_x = game.player.rect.centerx - (view_w / 2)
                game.true_camera_y = game.player.rect.centery - (view_h / 2)
                game.camera_pan_x = 0
                game.camera_pan_y = 0

                game._chunk_loading_title = tr('ui', 'Loading')
                game._chunk_loading_bg_type = 'load'
                game._chunk_load_timer = None
                game.game_state = 'CHUNK_LOADING'
                respawned_at_custom = True
            else:
                game.respawn_point = None

        if not respawned_at_custom:
            start_at_lobby = getattr(core.data.config, 'START_AT_THE_LOBBY', True)
            if start_at_lobby and getattr(game, 'generator', None) and getattr(game.generator, 'lobby_chunk', None) is not None:
                lobby_gx, lobby_gy = game.generator.lobby_chunk
                teleport_player_to_chunk(game, lobby_gx, lobby_gy)
            else:
                # Pick a random island chunk with a Port
                gen = getattr(game, 'generator', None)
                if gen and hasattr(gen, 'active_chunks'):
                    port_candidates = [
                        c for c in gen.active_chunks 
                        if c != getattr(gen, 'military_chunk', None) and c != getattr(gen, 'lobby_chunk', None)
                    ]
                    if port_candidates:
                        dest_gx, dest_gy = random.choice(port_candidates)
                        teleport_player_to_chunk(game, dest_gx, dest_gy)
                    else:
                        teleport_player_to_chunk(game, 0, 0)
                else:
                    teleport_player_to_chunk(game, 0, 0)

                game._chunk_loading_title = tr('ui', 'Respawning')
                game._chunk_loading_bg_type = 'load'
                game._chunk_load_timer = None
                game.game_state = 'CHUNK_LOADING'

        # Initialize player vitals
        game.player.health = game.player.max_health
        game.player.stamina = game.player.max_stamina
        game.player.water = 100.0
        game.player.food = 100.0
        game.player.infection = 0.0
        game.player.anxiety = 0.0
        game.player.drugs = 0.0
        game.player.is_dead = False
        game.player.vehicle = None
        game.player.action_timer = 0
        game.player.is_reloading = False
        game.player.active_weapon = None

        game.modals = []

        init_tab_msg = get_open_ui_prompt_text()
        if hasattr(game, 'message_logs'):
            game.message_logs['All'].append(init_tab_msg)

        add_notification(game, tr('ui', 'UI Tip'), init_tab_msg, duration=None, persistent=True, play_sound=False)

        if hasattr(game, 'spatial_manager'):
            game.spatial_manager.rebuild_zombie_grid()
            game.spatial_manager.rebuild_item_grid(force=True)
            game.spatial_manager.rebuild_container_grid()

        game.save_game()
        game.logger.info(f"Respawned new character '{game.player.name}' ({new_player.player_id}) in world '{save_folder_name}'.")
    finally:
        game._is_respawning_player = False

def start_new_game(game, player_data, save_dir_name=None, spawn_entities=True):
    # --- FIX: Nuke all lingering audio channels from previous sessions to free them up ---
    if pygame.mixer.get_init():
        pygame.mixer.stop()
        if getattr(core.data.config, 'UI_BACKGROUND_MUSIC', False):
            game.sound_manager.play_music('data.rot/lib/sfx/ui/music.ogg', volume=1.0)

    game.is_giant_map = False
    
    game.all_map_layers = {}
    game.all_ground_layers = {}
    game.all_spawn_layers = {}
    game.all_roof_layers = {}
    game.all_light_layers = {}
    game.layer_spawn_triggers = {}
    game.layer_animal_spawn_triggers = {}
    game.triggered_spawns = set()
    
    game.map_states = {}
    game.explored_tiles_dict = {}
    game.respawn_point = None
    game.explored_tiles = bytearray()
    game.explored_map_name = ''
    game.quest_markers = []
    game.processed_quest_marker_ids = set()
    game.player_corpse_markers = []
    game.gps_explored_dict = {}
    game.gps_explored_tiles = bytearray()
    game.gps_explored_map_name = ''
    game._gps_fog_surface = None
    game._gps_fog_map_file = None
    game._gps_pending_reveals = set()
    game.spawn_point_grid = {}
    game.animal_spawn_point_grid = {}
    game.items_on_ground = []
    game.zombies = []
    game.active_animals = []
    from core.map.spawn_manager import async_spawner
    async_spawner.clear_pending()
    game.layer_items = {}
    game.layer_zombies = {}
    game.layer_animals = {}
    game.layer_npcs = {}
    game.active_zombies = []
    game.active_npcs = []
    game.visible_items = []
    game.visible_containers = []
    game.zombie_grid = {}
    game.item_grid = {}
    game.container_grid = {}
    game.last_zombie_grid_positions = {}
    game.last_item_grid_positions = {}
    game.last_container_grid_positions = {}
    game._cached_z_count = -1
    game._cached_i_count = -1
    game._cached_c_count = -1
    game._hud_gps_cache = None
    if hasattr(game, 'spatial_manager'):
        game.spatial_manager._last_item_count = 0
        game.spatial_manager._last_container_count = 0
    game.ground_trails = []
    game.obstacles = []
    game.containers = []
    game.renderable_tiles = []
    game.map_lights = []
    game.projectiles = []
    game.corpses = []
    game.splashes = []
    game.blood_stains = []
    game.npcs.empty()
    game.app_state = {'slots': [None] * 5}

    if not RadioManager.STATIONS:
        RadioManager.load_radios()
        
    game.radio_frequencies = {}
    RadioManager.sync_game_frequencies(game)

    if hasattr(game, '_tile_cache_surface'):
        game._tile_cache_surface = None
    game.tiles_dirty = True
    
    if hasattr(game, 'map_manager'):
        game.map_manager.map_files = {}
        game.map_manager.clear_cache() 

    is_loading_existing_save = bool(save_dir_name)

    if is_loading_existing_save:
        save_name = save_dir_name
        regenerate_map = False
        should_initial_save = False
    else:
        save_name = player_data.get('save_folder_name') or game.current_save_folder_name
        if not save_name:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            game_mode = player_data.get('game_mode', 'sandbox')
            save_name = f"save_{game_mode}_{timestamp}"
        regenerate_map = True
        should_initial_save = True

    if not is_loading_existing_save:
        game.game_mode = player_data.get('game_mode') or (
            'sandbox' if str(save_name).lower().startswith('save_sandbox_') else 'new_game'
        )
    game.current_save_folder_name = save_name
    
    save_path = os.path.join(get_writable_dir(), "data.rot", "save", "game", save_name)
    map_path = os.path.join(save_path, "map")
    
    try:
        os.makedirs(map_path, exist_ok=True)
        game.logger.info(f"Created new save environment at: {map_path}")
    except OSError as e:
        game.logger.info(f"Error creating save directory: {e}")
        map_path = MAP_DIR 

    game.map_manager.map_folder = map_path

    world_json_path = os.path.join(save_path, "world.json")
    if not os.path.exists(world_json_path):
        from core.ui.helpers.trait_config_loader import save_config_json, load_config_data
        game_settings = player_data.get('game_settings')
        if not game_settings:
            default_path = core.data.config.get_world_config_path("world")
            game_settings = load_config_data(default_path)
        save_config_json(game_settings, world_json_path)

    if os.path.exists(world_json_path):
        core.data.config.load_settings(world_json_path)

    # Apply trait-based config modifiers (e.g. 4 base + 5 vaccine + 2 runner = 11)
    core.data.config.apply_player_traits_config(player_data.get('traits', []))

    if 'attributes' not in player_data:
        player_data['attributes'] = {} 

    gen_building_counts = getattr(game, 'player_setup_state', {}).get('building_counts_config', None)
    gen_chunk_settings = getattr(game, 'player_setup_state', {}).get('chunk_settings_config', None)
    
    generator = ProceduralGenerator(
        game, 
        output_folder=map_path,
        building_counts=gen_building_counts,
        chunk_settings=gen_chunk_settings
    )
    game.generator = generator
    
    if save_dir_name:
        raw_seed = player_data.get('world_seed', random.randint(10**11, (10**12) - 1))
    else:
        raw_seed = player_data.get('world_seed')
        if not raw_seed or raw_seed == random.randint(10**11, (10**12) - 1):
            raw_seed = str(uuid.uuid4())
    
    world_seed = raw_seed
    game.world_seed = world_seed
    game.logger.info(f"Generating world with Seed Pattern: {world_seed}")
    
    start_map = generator.generate_world(seed_pattern=world_seed, regenerate=regenerate_map)
    game.map_manager.refresh_maps()

    if start_map:
        game.map_manager.current_map_filename = start_map
        game.logger.info(f"Starting map set to generated file: {start_map}")
    else:
        game.logger.info("Warning: Generator did not return a start map.")

    game.player_name = player_data.get('name', "Player")
    game.player = Player(player_data=player_data)
    game.player.game = game
    from core.entities.item.item_helpers import get_player_mobile
    player_mobile = get_player_mobile(game.player)
    game.app_state = {'slots': player_mobile.app_slots if player_mobile else [None] * 5}
    
    game.zoom_level = core.data.config.START_ZOOM
    
    initial_loot = player_data.get('initial_loot', [])
    game.player.inventory = [Item.create_from_name(name) for name in initial_loot if Item.create_from_name(name)]

    game.zombies_killed = 0
    
    game.modals = []
    if not is_loading_existing_save:
        init_tab_msg = get_open_ui_prompt_text()
        if hasattr(game, 'message_logs'):
            game.message_logs['All'].append(init_tab_msg)

        add_notification(game, tr('ui', 'UI Tip'), init_tab_msg, duration=None, persistent=True, play_sound=False)

    if getattr(core.data.config, 'UI_SHOW_TUTORIAL_DEFAULT', False):
        help_pos = game.last_modal_positions.get('help', (GAME_WIDTH / 2 - HELP_MODAL_WIDTH / 2, GAME_HEIGHT / 2 - HELP_MODAL_HEIGHT / 2))
        game.modals.append({
            'type': 'help', 
            'id': str(uuid.uuid4()), 
            'position': help_pos,
            'rect': pygame.Rect(help_pos, (HELP_MODAL_WIDTH, HELP_MODAL_HEIGHT)),
            'is_dragging': False,
            'drag_offset': (0, 0)
        })
    
    game.map_states = {}
    load_map(game, game.map_manager.current_map_filename)
    
    if hasattr(game, 'map_width_pixels') and hasattr(game, 'map_height_pixels'):
        game.quadtree = Quadtree(pygame.Rect(0, 0, game.map_width_pixels, game.map_height_pixels))
    
    is_in_lobby = getattr(game, 'generator', None) and getattr(game.generator, 'lobby_chunk', None) is not None and \
                  game.generator.start_chunk == game.generator.lobby_chunk

    if spawn_entities:
        if is_in_lobby:
            # Strictly enforce 3 non-overlapping friendly static NPCs in the Lobby
            game.npcs.empty()
            spawned_lobby_npcs = 0
            occupied_tiles = set()

            if game.current_layer_index in game.all_spawn_layers:
                spawn_layer = game.all_spawn_layers[game.current_layer_index]
                for y, row in enumerate(spawn_layer):
                    for x, char in enumerate(row):
                        if char.strip() == 'FNPC' and spawned_lobby_npcs < 3:
                            px, py = x * TILE_SIZE, y * TILE_SIZE
                            npc = NPC(px, py, game, is_static=True)
                            npc.is_friendly = True
                            
                            # Block both physical obstacles AND already placed NPCs
                            blocked_obstacles = list(game.obstacles) + [n.rect for n in game.npcs]
                            free_pos = find_free_tile(npc.rect, blocked_obstacles, max_radius=6, initial_pos=(px, py))
                            if free_pos and free_pos not in occupied_tiles:
                                occupied_tiles.add(free_pos)
                                npc.rect.topleft = free_pos
                                npc.x, npc.y = free_pos
                                npc.is_at_lobby = True
                                npc.saved = False
                                game.npcs.add(npc)
                                spawned_lobby_npcs += 1

            # Fallback: only if fewer than 3 were found on markers, top up to strictly 3
            while spawned_lobby_npcs < 3:
                offset_x = random.randint(-4, 4) * TILE_SIZE
                offset_y = random.randint(-4, 4) * TILE_SIZE
                target_pos = (game.player.x + offset_x, game.player.y + offset_y)
                npc = NPC(target_pos[0], target_pos[1], game, is_static=True)
                npc.is_friendly = True
                
                blocked_obstacles = list(game.obstacles) + [n.rect for n in game.npcs]
                free_pos = find_free_tile(npc.rect, blocked_obstacles, max_radius=10, initial_pos=target_pos)
                if free_pos and free_pos not in occupied_tiles:
                    occupied_tiles.add(free_pos)
                    npc.rect.topleft = free_pos
                    npc.x, npc.y = free_pos
                    npc.is_at_lobby = True
                    npc.saved = False
                    game.npcs.add(npc)
                    spawned_lobby_npcs += 1
                else:
                    break
        else:
            game.npc_spawn_points = []
            max_npc_chunk = getattr(core.data.config, 'NPC_MAX_CHUNK', 6)
            max_npc_global = getattr(core.data.config, 'MAX_NPCS_GLOBAL', 1500)
            can_spawn_npcs = max_npc_chunk > 0 and max_npc_global > 0 and getattr(core.data.config, 'NPC_SPAWN_CHANCE', 1.0) > 0.0

            if game.current_layer_index in game.all_spawn_layers:
                spawn_layer = game.all_spawn_layers[game.current_layer_index]
                for y, row in enumerate(spawn_layer):
                    for x, char in enumerate(row):
                        if can_spawn_npcs:
                            c_str = char.strip()
                            if c_str in ('HNPC'):
                                game.npc_spawn_points.append((x * TILE_SIZE, y * TILE_SIZE, 'HNPC'))
                            elif c_str in ('FNPC'):
                                px, py = x * TILE_SIZE, y * TILE_SIZE
                                if game.current_layer_index in (2, 3):
                                    # Never spawn FNPC at L2 or L3
                                    npc = NPC(px, py, game, is_static=False, layer=game.current_layer_index)
                                    npc.is_friendly = False
                                else:
                                    npc = NPC(px, py, game, is_static=True, layer=game.current_layer_index)
                                
                                blocked_obstacles = list(game.obstacles) + [n.rect for n in game.npcs]
                                free_pos = find_free_tile(npc.rect, blocked_obstacles, max_radius=8, initial_pos=(px, py))
                                if free_pos:
                                    npc.rect.topleft = free_pos
                                    npc.x, npc.y = free_pos
                                    game.npcs.add(npc)

            if 1 in game.all_map_layers:
                game.logger.info("Initializing Layer 1 Population (Vehicles, Animals)...")
                spawn_random_vehicles(game, count=getattr(core.data.config, 'MAX_VEH_CHUNK', 6))

        # Always initialize Layer 2 and Layer 3 underground populations
        if not is_in_lobby:
            if 2 in game.all_map_layers:
                game.logger.info("Initializing Layer 2 Population (Zombies, Animals)...")
                z_l2_count = getattr(core.data.config, 'ZOMBIE_MAX_CHUNK', 6)
                if z_l2_count > 0 and getattr(core.data.config, 'MAX_ZOMBIES_GLOBAL', 500) > 0:
                    spawn_l2_population(game, count=z_l2_count, target_layer=2)

            if 3 in game.all_map_layers:
                game.logger.info("Initializing Layer 3 Population (Zombies, Animals)...")
                z_l3_count = getattr(core.data.config, 'ZOMBIE_MAX_CHUNK', 6)
                if z_l3_count > 0 and getattr(core.data.config, 'MAX_ZOMBIES_GLOBAL', 500) > 0:
                    spawn_l2_population(game, count=z_l3_count, target_layer=3)

    if hasattr(game, 'map_manager') and hasattr(game.map_manager, 'update_chunks'):
        center_x = getattr(game, 'map_width_pixels', 1000) // 2
        center_y = getattr(game, 'map_height_pixels', 1000) // 2
        game.map_manager.update_chunks((center_x, center_y))

    if game.player_spawn:
        game.logger.info(f"Player spawn point found at {game.player_spawn}. Setting player position.")
        game.player.x, game.player.y = game.player_spawn
        game.player.rect.topleft = game.player_spawn
    else:
        # Fallback to nearest Port / Boat sand tile if starting on an island
        boat_char = 'tp_boat'
        found_port_spawn = None
        if hasattr(game, 'map_data') and hasattr(game, 'ground_data'):
            h = len(game.map_data)
            w = len(game.map_data[0]) if h > 0 else 0
            for y in range(h):
                for x in range(w):
                    b_char = game.map_data[y][x]
                    if b_char in ('tp_boat', 'teleport_boat'):
                        # Find walkable sand adjacent to the boat
                        for dy in range(-3, 4):
                            for dx in range(-3, 4):
                                sx, sy = x + dx, y + dy
                                if 0 <= sx < w and 0 <= sy < h:
                                    g_tile = str(game.ground_data[sy][sx]).lower()
                                    if 'sand' in g_tile and game.map_data[sy][sx] == ' ':
                                        found_port_spawn = (sx * TILE_SIZE, sy * TILE_SIZE)
                                        break
                                if found_port_spawn: break
                    if found_port_spawn: break

        if found_port_spawn:
            game.player.x, game.player.y = found_port_spawn
            game.player.rect.topleft = found_port_spawn
        else:
            house_spawn = get_house_spawn_position(game)
            if house_spawn:
                game.player.x, game.player.y = house_spawn
                game.player.rect.topleft = house_spawn
            else:
                game.player.x, game.player.y = (10 * TILE_SIZE, 10 * TILE_SIZE)
                game.player.rect.topleft = (10 * TILE_SIZE, 10 * TILE_SIZE)

    if spawn_entities and not is_in_lobby:
        nearby_spawns = []
        animal_nearby_spawns = []
        GRID_SIZE_SPAWNS = getattr(game, 'SPAWN_GRID_SIZE', 512)
        p_grid_x = int(game.player.x // GRID_SIZE_SPAWNS)
        p_grid_y = int(game.player.y // GRID_SIZE_SPAWNS)
        
        for i in range(-2, 3): 
            for j in range(-2, 3):
                cell = (p_grid_x + i, p_grid_y + j)
                if cell in game.spawn_point_grid:
                    nearby_spawns.extend(game.spawn_point_grid[cell])
                if cell in getattr(game, 'animal_spawn_point_grid', {}):
                    animal_nearby_spawns.extend(game.animal_spawn_point_grid[cell])
                        
        if nearby_spawns:
            if game.current_layer_index not in game.layer_spawn_triggers:
                game.layer_spawn_triggers[game.current_layer_index] = set()
            
            for pos in nearby_spawns:
                game.layer_spawn_triggers[game.current_layer_index].add(pos)

            initial_zombies = spawn_initial_zombies(
                game.obstacles, 
                nearby_spawns, 
                game.items_on_ground + [game.player],
                limit=core.data.config.ZOMBIE_MAX_CHUNK, 
                spawns_per_marker=core.data.config.ZOMBIES_PER_SPAWN,
                map_width_px=game.map_width_pixels,
                map_height_px=game.map_height_pixels,
                player=game.player,
                obstacle_grid=getattr(game, 'cached_obstacle_grid', None),
                game=game
            )
            game.zombies.extend(initial_zombies)
            game.layer_zombies[game.current_layer_index] = game.zombies[:]
            game.logger.info(f"Initial Start Chunk Population: Spawned {len(initial_zombies)} zombies around player.")

        if animal_nearby_spawns:
            if not hasattr(game, 'layer_animal_spawn_triggers'):
                game.layer_animal_spawn_triggers = {}
            if game.current_layer_index not in game.layer_animal_spawn_triggers:
                game.layer_animal_spawn_triggers[game.current_layer_index] = set()
                
            for pos in animal_nearby_spawns:
                game.layer_animal_spawn_triggers[game.current_layer_index].add(pos)
                
            from core.map.spawn_manager import spawn_initial_animals
            initial_animals = spawn_initial_animals(
                game.obstacles,
                animal_nearby_spawns,
                game.items_on_ground + [game.player],
                limit=core.data.config.ANIMAL_MAX_CHUNK,
                spawns_per_marker=getattr(core.data.config, 'ANIMALS_PER_SPAWN', 1),
                map_width_px=game.map_width_pixels,
                map_height_px=game.map_height_pixels,
                player=game.player,
                game=game,
                layer=game.current_layer_index
            )
            
            if not hasattr(game, 'active_animals'):
                game.active_animals = []
                
            for a in initial_animals:
                game.active_animals.append(a)
                game.items_on_ground.append(a)
            
            if not hasattr(game, 'layer_animals'):
                game.layer_animals = {}
            game.layer_animals[game.current_layer_index] = list(game.active_animals)
            game.logger.info(f"Initial Start Chunk Population: Spawned {len(initial_animals)} animals around player.")

        manage_dynamic_npcs(game)

    # Spawn debug CLI items/clothes into player inventory (stacking when possible, dropping overflow at feet)
    debug_spawns = player_data.get('debug_spawn_items', [])
    if debug_spawns and getattr(game, 'player', None):
        Item.load_item_templates()
        for spawn_name in debug_spawns:
            new_item = Item.create_from_name(spawn_name)
            if not new_item:
                continue
            if len(game.player.inventory) < game.player.get_total_inventory_slots():
                game.player.inventory.append(new_item)
                if hasattr(game.player, 'stack_item_in_inventory'):
                    game.player.stack_item_in_inventory(new_item)
            else:
                if hasattr(game.player, 'stack_item_in_inventory'):
                    game.player.stack_item_in_inventory(new_item)
                if getattr(new_item, 'load', 1) != 0 and new_item not in game.player.inventory:
                    new_item.rect.center = game.player.rect.center
                    new_item.x, new_item.y = new_item.rect.topleft
                    new_item.layer = getattr(game, 'current_layer_index', 1)
                    new_item.map_filename = getattr(game.map_manager, 'current_map_filename', '')
                    game.items_on_ground.append(new_item)

    game.world_time = WorldTime(game)

    # Apply debug CLI time override
    debug_time = player_data.get('debug_time')
    if debug_time:
        raw_t = str(debug_time).strip()
        try:
            if ':' in raw_t:
                hh_s, mm_s = raw_t.split(':', 1)
                exact_hr = (int(hh_s) % 24) + (int(mm_s) / 60.0)
            else:
                exact_hr = float(raw_t) % 24.0
            wt = game.world_time
            wt.game_time_ms = (exact_hr / 24.0) * wt.day_length_ms
            wt.current_hour = int(exact_hr)
            if wt.sunrise_hour <= exact_hr < (wt.sunrise_hour + wt.transition_duration_hours):
                wt.state = "TRANSITION_TO_DAY"
                fade = wt.ease_in_out((exact_hr - wt.sunrise_hour) / wt.transition_duration_hours)
            elif (wt.sunrise_hour + wt.transition_duration_hours) <= exact_hr < wt.sunset_hour:
                wt.state = "DAY"
                fade = 1.0
            elif wt.sunset_hour <= exact_hr < (wt.sunset_hour + wt.transition_duration_hours):
                wt.state = "TRANSITION_TO_NIGHT"
                fade = 1.0 - wt.ease_in_out((exact_hr - wt.sunset_hour) / wt.transition_duration_hours)
            else:
                wt.state = "NIGHT"
                fade = 0.0
            wt.current_ambient_light = wt.lerp(wt.night_ambient, wt.day_ambient, fade)
            game.player_view_radius = wt.lerp(wt.night_radius, wt.day_radius, fade)
            wt._last_state = wt.state
        except Exception as e:
            print(f"[Debug] Invalid --time value '{raw_t}': {e}")

    # Apply debug CLI weather override
    debug_weather = player_data.get('debug_weather')
    if debug_weather:
        w_norm = str(debug_weather).strip().upper()
        if w_norm in ('RAIN', 'RAIN_FOG', 'FOG', 'CLEAR'):
            game.world_time.weather = w_norm
            game.world_time.weather_timer = 180000

    game.game_start_time = pygame.time.get_ticks()

    if should_initial_save:
        if game.current_save_folder_name is None:
            game.current_save_folder_name = save_name
        game.save_game()


def load_game(game, save_folder_name):
    flush_pending_save()
    save_path = os.path.join(get_writable_dir(), "data.rot", "save", "game", save_folder_name)
    map_path = os.path.join(save_path, "map")
    player_dir = os.path.join(save_path, "player")
    
    game.logger.info(f"Loading game from {save_path}...")

    world_json_path = os.path.join(save_path, "world.json")
    if os.path.exists(world_json_path):
        core.data.config.load_settings(world_json_path)
    else:
        core.data.config.load_settings(core.data.config.get_world_config_path("world"))
        
    try:
        host_file = os.path.join(save_path, "host.json")
        with open(host_file, "r") as f:
            host_raw = json.load(f)

        player_data = None
        has_alive_player = False

        host_players_map = host_raw.get("host", host_raw.get("players", {}))
        if isinstance(host_players_map, dict) and host_players_map:
            alive_id = None
            for p_id, p_info in host_players_map.items():
                if p_info.get("alive", False):
                    alive_id = p_id
                    has_alive_player = True
                    break

            if not has_alive_player and not getattr(game, '_is_respawning_player', False):
                game.logger.info(f"Save '{save_folder_name}' has no alive players. Redirecting to Player Setup.")
                saved_mode = host_raw.get('game_mode')
                if not saved_mode:
                    world_state_path = os.path.join(save_path, "world.jsonl")
                    if os.path.exists(world_state_path):
                        try:
                            with open(world_state_path, "r") as wf:
                                saved_mode = json.load(wf).get('game_mode')
                        except Exception:
                            pass
                is_sandbox = (
                    str(saved_mode).lower() == 'sandbox'
                    or str(save_folder_name).lower().startswith('save_sandbox_')
                )
                game.game_mode = saved_mode or ('sandbox' if is_sandbox else 'new_game')
                game.world_setup_state = {}
                game.player_setup_state = {}
                game.player_setup_state['current_tab'] = 'Player' if is_sandbox else 'SelectCharacter'
                game.player_setup_state['chosen_mode'] = game.game_mode
                game.player_setup_state['respawn_save_folder'] = save_folder_name
                game.current_save_folder_name = save_folder_name
                game.game_state = 'PLAYER_SETUP'
                return

            target_id = alive_id or next(iter(host_players_map.keys()), None)
            if target_id:
                p_file_name = host_players_map[target_id].get("playerID", f"{target_id}.json")
                p_path = os.path.join(player_dir, p_file_name)
                if os.path.exists(p_path):
                    with open(p_path, "r") as pf:
                        player_data = json.load(pf)
        else:
            player_data = host_raw
            is_player_dead = (
                player_data.get('is_dead', False) or 
                player_data.get('stats', {}).get('health', 100) <= 1 or
                player_data.get('stats', {}).get('infection', 0) >= 100
            )
            if is_player_dead and not getattr(game, '_is_respawning_player', False):
                game.logger.info(f"Save '{save_folder_name}' has a deceased player. Redirecting to Player Setup.")
                saved_mode = player_data.get('game_mode') or host_raw.get('game_mode')
                is_sandbox = (
                    str(saved_mode).lower() == 'sandbox'
                    or str(save_folder_name).lower().startswith('save_sandbox_')
                )
                game.game_mode = saved_mode or ('sandbox' if is_sandbox else 'new_game')
                game.world_setup_state = {}
                game.player_setup_state = {}
                game.player_setup_state['current_tab'] = 'Player' if is_sandbox else 'SelectCharacter'
                game.player_setup_state['chosen_mode'] = game.game_mode
                game.player_setup_state['respawn_save_folder'] = save_folder_name
                game.current_save_folder_name = save_folder_name
                game.game_state = 'PLAYER_SETUP'
                return

        if not player_data:
            player_data = {'name': 'Player', 'stats': {'health': 100}}

        start_new_game(game, player_data, save_dir_name=save_folder_name, spawn_entities=False)
        core.data.config.apply_player_traits_config(player_data.get('traits', []))

        game.zombies_killed = player_data.get('zombies_killed', 0)

        target_map = player_data.get('map_filename')
        if not getattr(game, '_is_respawning_player', False):
            if target_map and target_map != game.map_manager.current_map_filename:
                game.logger.info(f"Switching to saved map: {target_map}")
                load_map(game, target_map)
        
        game.map_manager.map_folder = map_path
        game.map_manager.refresh_maps()

        prog_data = player_data.get('progression', {})
        if hasattr(game.player.progression, 'attributes'):
            for key, value in prog_data.items():
                if key in game.player.progression.attributes:
                    game.player.progression.attributes[key] = value

        game.player.x = player_data.get('x', game.player.x)
        game.player.y = player_data.get('y', game.player.y)
        game.player.player_id = player_data.get('player_id', str(uuid.uuid4()))
        game.player.rect.topleft = (game.player.x, game.player.y)
        
        game.player.inventory = [deserialize_item(d) for d in player_data.get('inventory', []) if deserialize_item(d)]
        # game.player.drugs = float(player_data.get('stats', {}).get('drugs', 0.0))

        game.player.belt = []
        for item_data in player_data.get('belt', [None]*3)[:3]:
            if item_data:
                if isinstance(item_data, dict):
                    game.player.belt.append(Item.from_dict(item_data))
                else:
                    game.player.belt.append(Item.create_from_name(item_data))
            else:
                game.player.belt.append(None)
        
        game.player.clothes = {s: None for s in game.player.clothes_slots}
        slot_aliases = {
            'hand': 'hands',
            'artfact': 'artifact',
            'artfact2': 'artifact2',
            'artfact3': 'artifact3',
        }
        for raw_slot, item_data in player_data.get('clothes', {}).items():
            slot = slot_aliases.get(raw_slot, raw_slot)
            if item_data:
                if isinstance(item_data, dict):
                    game.player.clothes[slot] = Item.from_dict(item_data)
                else:
                    game.player.clothes[slot] = Item.create_from_name(item_data)
            else:
                game.player.clothes[slot] = None

        # Synchronize belt slots with equipped util clothes
        game.player.sync_belt_slots(game)
        
        game.player.quests = list(player_data.get('quests', []))
        game.player.completed_quests = list(player_data.get('completed_quests', []))
        game.player.quest_assignments = dict(player_data.get('quest_assignments', {}))
        game.player.dialog_history = list(player_data.get('dialog_history', []))
        game.player.special_dialogs = list(player_data.get('special_dialogs', []))
        game.player.completed_milestones = list(player_data.get('completed_milestones', []))
        game.player.milestone_progress = dict(player_data.get('milestone_progress', {}))

        # Synchronize carried Mobile item state (with fallback for legacy player saves)
        from core.entities.item.item_helpers import get_player_mobile
        player_mobile = get_player_mobile(game.player)
        if player_mobile:
            if not hasattr(player_mobile, 'app_slots') or player_mobile.app_slots is None:
                player_mobile.app_slots = [None] * 5
            legacy_slots = player_data.get('app_slots')
            if legacy_slots and not any(player_mobile.app_slots):
                for idx, s in enumerate(legacy_slots[:5]):
                    if s:
                        player_mobile.app_slots[idx] = deserialize_item(s) if isinstance(s, (dict, str)) else s
            game.app_state = {'slots': player_mobile.app_slots}
        else:
            game.app_state = {'slots': [None] * 5}

        # Check world state file (world.jsonl takes priority over world.json)
        world_state_path = os.path.join(save_path, "world.jsonl")
        if not os.path.exists(world_state_path):
            world_state_path = os.path.join(save_path, "world.json")
            
        with open(world_state_path, "r") as f:
            world_data = json.load(f)

        game.game_mode = (
            host_raw.get('game_mode')
            or world_data.get('game_mode')
            or player_data.get('game_mode')
            or ('sandbox' if str(save_folder_name).lower().startswith('save_sandbox_') else 'new_game')
        )

        # Restore modal positions
        if "modal_positions" in world_data and isinstance(world_data["modal_positions"], dict):
            game.last_modal_positions.update(world_data["modal_positions"])

        # Restore open/closed modals exactly as they were saved
        game.modals = []
        saved_open_modals = world_data.get("open_modals", None)

        if saved_open_modals is not None:
            DIMENSIONS = {
                'status': (STATUS_MODAL_WIDTH, STATUS_MODAL_HEIGHT),
                'inventory': (INVENTORY_MODAL_WIDTH, INVENTORY_MODAL_HEIGHT),
                'gear': (GEAR_MODAL_WIDTH, GEAR_MODAL_HEIGHT),
                'nearby': (NEARBY_MODAL_WIDTH, NEARBY_MODAL_HEIGHT),
                'messages': (MESSAGES_MODAL_WIDTH, MESSAGES_MODAL_HEIGHT),
                'slots': (SLOTS_MODAL_WIDTH, SLOTS_MODAL_HEIGHT),
                'container': (CONTAINER_MODAL_WIDTH, CONTAINER_MODAL_HEIGHT),
                'help': (HELP_MODAL_WIDTH, HELP_MODAL_HEIGHT),
                'alias_prompt': (340, 145)
            }

            for m_data in saved_open_modals:
                m_type = m_data.get('type')
                pos = tuple(m_data.get('position', game.last_modal_positions.get(m_type, (0, 0))))
                dim = DIMENSIONS.get(m_type, (256, 240))
                new_m = {
                    'id': str(uuid.uuid4()),
                    'type': m_type,
                    'position': pos,
                    'rect': pygame.Rect(pos, dim),
                    'is_dragging': False,
                    'drag_offset': (0, 0),
                    'active_tab': m_data.get('active_tab'),
                    'scroll_offset_y': m_data.get('scroll_offset_y', 0)
                }

                if m_type == 'container':
                    target_id = m_data.get('item_id')
                    target_pos = m_data.get('item_pos')
                    found_c = None
                    candidates = game.containers + game.items_on_ground + game.player.inventory + list(game.player.clothes.values())
                    for cand in candidates:
                        if target_id and getattr(cand, 'id', None) == target_id:
                            found_c = cand
                            break
                        if target_pos and hasattr(cand, 'rect') and [cand.rect.x, cand.rect.y] == target_pos:
                            found_c = cand
                            break
                    if found_c:
                        new_m['item'] = found_c
                        game.modals.append(new_m)
                else:
                    game.modals.append(new_m)
        
        
        if not RadioManager.STATIONS:
            RadioManager.load_radios()
            
        game.radio_frequencies = world_data.get('radio_frequencies')
        game.current_radio_freq = world_data.get('current_radio_freq', 110.42)
        RadioManager.sync_game_frequencies(game)

        game.respawn_point = world_data.get('respawn_point', None)

        for c_entry in world_data.get('farm_crops', []):
            m_name = c_entry['map']
            if m_name not in game.map_states:
                game.map_states[m_name] = {}
            if 'farm_crops' not in game.map_states[m_name]:
                game.map_states[m_name]['farm_crops'] = {}
            game.map_states[m_name]['farm_crops'][(c_entry['gx'], c_entry['gy'])] = {
                'plant_tile': c_entry['plant_tile'],
                'harvest_tile': c_entry['harvest_tile'],
                'item': c_entry['item'],
                'min': c_entry['min'],
                'max': c_entry['max'],
                'total_hours': c_entry['total_hours'],
                'remaining_hours': c_entry['remaining_hours'],
                'layer': c_entry.get('layer', 1)
            }
            
        for b_entry in world_data.get('barricades', []):
            m_name = b_entry['map']
            if m_name not in game.map_states:
                game.map_states[m_name] = {}
            if 'barricades' not in game.map_states[m_name]:
                game.map_states[m_name]['barricades'] = {}

            item_obj = Item.create_from_name(b_entry['item_name'])
            game.map_states[m_name]['barricades'][(b_entry['gx'], b_entry['gy'])] = {
                'item_name': b_entry['item_name'],
                'health': b_entry['health'],
                'max_health': b_entry['max_health'],
                'remove_items': b_entry.get('remove_items', ['Crowbar', 'Hammer']),
                'remove_time': b_entry.get('remove_time', 1.5),
                'sprite': item_obj.image if item_obj else None
            }

        time_data = world_data.get('time', {})
        game.world_time.game_time_ms = time_data.get('game_time_ms', 0)
        game.world_time.day_count = time_data.get('day_count', 0)
        
        saved_containers = world_data.get('containers', [])
        saved_container_map = {f"{c['x']}_{c['y']}": c for c in saved_containers}

        for c in game.containers:
            if hasattr(c, 'rect'):
                key = f"{c.rect.x}_{c.rect.y}"
                if key in saved_container_map:
                    c.is_opened = saved_container_map[key].get('is_opened', True)
                    c.inventory = [] 
                    for i_data in saved_container_map[key].get('inventory', []):
                        item = Item.from_dict(i_data) if isinstance(i_data, dict) else Item.create_from_name(i_data)
                        if item: c.inventory.append(item)
                else:
                    if getattr(c, 'item_type', '') == 'maptile_container':
                        c_is_open = False
                        if hasattr(c, 'tile_def') and c.tile_def:
                            c_is_open = c.tile_def.get('is_opened', False)
                        c.is_opened = c_is_open
                        if not c_is_open:
                            c.inventory = []

        raw_layer_triggers = world_data.get('layer_spawn_triggers', {})
        game.layer_spawn_triggers = {}
        for layer_str, coords_list in raw_layer_triggers.items():
            try:
                layer_int = int(layer_str)
                game.layer_spawn_triggers[layer_int] = set(tuple(c) for c in coords_list)
            except Exception as e:
                pass
                
        raw_animal_triggers = world_data.get('layer_animal_spawn_triggers', {})
        game.layer_animal_spawn_triggers = {}
        for layer_str, coords_list in raw_animal_triggers.items():
            try:
                layer_int = int(layer_str)
                game.layer_animal_spawn_triggers[layer_int] = set(tuple(c) for c in coords_list)
            except Exception as e:
                pass
        
        active_map = game.map_manager.current_map_filename
        active_layer = getattr(game, 'current_layer_index', 1)

        game.items_on_ground = []
        if not hasattr(game, 'map_states'):
            game.map_states = {}

        if 'explored_tiles' in world_data and isinstance(world_data['explored_tiles'], dict):
            if not hasattr(game, 'explored_tiles_dict'):
                game.explored_tiles_dict = {}
            for m_name, hex_data in world_data['explored_tiles'].items():
                try:
                    game.explored_tiles_dict[m_name] = bytearray.fromhex(hex_data)
                except Exception:
                    pass
            if active_map in game.explored_tiles_dict:
                game.explored_tiles = game.explored_tiles_dict[active_map]
                game.explored_map_name = active_map

        if 'gps_explored_tiles' in world_data and isinstance(world_data['gps_explored_tiles'], dict):
            if not hasattr(game, 'gps_explored_dict'):
                game.gps_explored_dict = {}
            for m_name, hex_data in world_data['gps_explored_tiles'].items():
                try:
                    game.gps_explored_dict[m_name] = bytearray.fromhex(hex_data)
                except Exception:
                    pass
            if active_map in game.gps_explored_dict:
                game.gps_explored_tiles = game.gps_explored_dict[active_map]
                game.gps_explored_map_name = active_map

        game.quest_markers = world_data.get('quest_markers', [])
        game.processed_quest_marker_ids = set(world_data.get('processed_quest_marker_ids', []))
        game.player_corpse_markers = world_data.get('player_corpse_markers', [])
        if hasattr(game, 'prune_expired_player_corpse_markers'):
            game.prune_expired_player_corpse_markers()
        game.sync_quest_containers_for_current_map()
        game.update_quest_markers()

        saved_items = world_data.get('items', [])

        for i_data in saved_items:
            try:
                data = i_data.get('data', {})
                item_layer = i_data.get('layer')
                if item_layer is None:
                    item_layer = data.get('layer', 1)
                
                item_map = i_data.get('map_filename') or data.get('map_filename')
                if item_map:
                    m_layer = re.search(r'map_L(\d+)_', item_map)
                    if m_layer:
                        item_layer = int(m_layer.group(1))
                else:
                    item_map = re.sub(r'map_L\d+_', f'map_L{item_layer}_', active_map)

                if data.get('is_corpse') or (isinstance(data.get('name'), str) and data['name'].startswith('Corpse')):
                    name = data.get('name', 'Dead corpse')
                    image_path = data.get('image_path')

                    # FIX: Only flag as player corpse if explicitly saved as is_player_corpse=True
                    # or if the sprite path specifically belongs to the player ('player/dead.png')
                    is_player_corpse = bool(data.get('is_player_corpse', False)) or bool(
                        image_path and 'player' in image_path.lower() and 'zombie' not in image_path.lower()
                    )
                    
                    default_decay = (30 * 60 * 1000) if is_player_corpse else 600000
                    remaining_decay = data.get('remaining_decay_ms', data.get('decay_ms', default_decay))
                    is_permanent = data.get('is_permanent', False)

                    default_decay_hours = 48.0 if is_player_corpse else 24.0
                    decay_hours = data.get('decay_hours', default_decay_hours)
                    spawn_game_hours = data.get('spawn_game_hours')
                    if spawn_game_hours is None and hasattr(game, 'get_current_game_hours'):
                        spawn_game_hours = game.get_current_game_hours()

                    item = Corpse(
                        name=name, 
                        image_path=image_path,
                        pos=(int(i_data.get('x', 0)), int(i_data.get('y', 0))),
                        decay_ms=remaining_decay,
                        is_permanent=is_permanent,
                        is_player_corpse=is_player_corpse,
                        layer=item_layer,
                        map_filename=item_map,
                        is_opened=bool(data.get('is_opened', True)),
                        decay_hours=decay_hours,
                        spawn_game_hours=spawn_game_hours
                    )
                    
                    if 'id' in data: item.id = data['id']
                    elif 'id' in i_data: item.id = i_data['id']
                    
                    if 'inventory' in data and data['inventory']:
                        item.inventory = [Item.from_dict(x) for x in data['inventory'] if x]
                    if 'pre_loot' in data and data['pre_loot']:
                        item.pre_loot = [deserialize_item(x) for x in data['pre_loot'] if deserialize_item(x)]
                    if 'loot_table' in data and data['loot_table']:
                        item.loot_table = list(data['loot_table'])
                    
                    item.x = int(i_data.get('x', 0))
                    item.y = int(i_data.get('y', 0))
                    item.rect.topleft = (item.x, item.y)
                    item.layer = item_layer
                    item.map_filename = item_map
                    
                    # Strictly tint yellow ONLY for player corpses; keep zombie/NPC corpses dark gray
                    if is_player_corpse:
                        item.is_placed = True
                        item.color = (255, 255, 0)
                        item.apply_yellow_tint()
                    else:
                        item.is_placed = False
                        # item.color = WHITE

                    if item.is_expired(game=game):
                        if is_player_corpse and hasattr(game, 'claim_player_corpse_marker'):
                            game.claim_player_corpse_marker(item)
                        continue

                    if item_map == active_map and item_layer == active_layer:
                        game.items_on_ground.append(item)
                    else:
                        game.map_states.setdefault(item_map, {})
                        game.map_states[item_map].setdefault('items_on_ground', [])
                        game.map_states[item_map]['items_on_ground'].append(item)
                        if hasattr(game, 'spatial_manager') and item_map == active_map:
                            game.spatial_manager.rebuild_item_grid(force=True)
                    continue

                if 'data' in i_data and isinstance(i_data['data'], dict):
                    item = Item.from_dict(i_data['data'])
                elif 'name' in i_data:
                    item = Item.create_from_name(i_data['name'])
                else:
                    item = None
                    
                if item:
                    item.x = int(i_data.get('x', 0))
                    item.y = int(i_data.get('y', 0))
                    item.rect.topleft = (item.x, item.y)
                    item.layer = item_layer
                    item.map_filename = item_map

                    if 'is_placed' in data:
                        item.is_placed = data['is_placed']
                    elif 'is_placed' in i_data:
                        item.is_placed = i_data['is_placed']

                    if item_map == active_map and item_layer == active_layer:
                        game.items_on_ground.append(item)
                    else:
                        game.map_states.setdefault(item_map, {})
                        game.map_states[item_map].setdefault('items_on_ground', [])
                        game.map_states[item_map]['items_on_ground'].append(item)
                        if hasattr(game, 'spatial_manager') and item_map == active_map:
                            game.spatial_manager.rebuild_item_grid(force=True)

            except Exception as e:
                pass
        
        # Load Zombies
        game.zombies = [] 
        zombies_path = os.path.join(save_path, "zombies.json")
        if os.path.exists(zombies_path):
            with open(zombies_path, "r") as f:
                zombie_list = json.load(f)
            
            for z_data in zombie_list:
                template = {
                    'name': z_data.get('name', 'Zombie'),
                    'sex': z_data.get('sex', 'Male'),
                    'health': z_data.get('max_health', 10), 
                    'speed': z_data.get('speed', 1.0),
                    'vaccine': str(z_data.get('vaccine', False)),
                    'min_xp': z_data.get('xp_value', 1), 
                    'max_xp': z_data.get('xp_value', 5),
                    'min_attack': z_data.get('min_attack', 1),
                    'max_attack': z_data.get('max_attack', 3),
                    'min_infection': z_data.get('min_infection', 0),
                    'max_infection': z_data.get('max_infection', 1),
                    'loot': z_data.get('loot_table', []),
                    'clothes': z_data.get('clothes', {}), 
                    'sprites': z_data.get('sprites', {})
                }
                
                z = Zombie(z_data['x'], z_data['y'], template)
                layer = z_data.get('layer', 1)
                z.layer = layer
                z_map = z_data.get('map_filename', active_map)
                z.map_filename = z_map
                z.health = z_data.get('health', z.max_health)
                z.max_health = z_data.get('max_health', z.health)
                if 'id' in z_data and z_data['id']:
                    z.id = z_data['id']
                
                if 'inventory' in z_data:
                    z.inventory = [Item.from_dict(i_data) if isinstance(i_data, dict) else Item.create_from_name(i_data) for i_data in z_data['inventory']]
                
                clothes_data = z_data.get('clothes', {})
                z.clothes = {}
                for slot, c_data in clothes_data.items():
                    z.clothes[slot] = (Item.from_dict(c_data) if isinstance(c_data, dict) else Item.create_from_name(c_data)) if c_data else None

                if z_map == active_map and layer == active_layer:
                    game.zombies.append(z)
                else:
                    game.map_states.setdefault(z_map, {})
                    game.map_states[z_map].setdefault('zombies', []).append(z)

        # Load Animals
        animal_path = os.path.join(save_path, "animal.json")
        if os.path.exists(animal_path):
            with open(animal_path, "r") as f:
                animal_list = json.load(f)
            
            lobby_map_l1 = None
            if getattr(game, 'generator', None) and getattr(game.generator, 'lobby_chunk', None):
                lgx, lgy = game.generator.lobby_chunk
                lobby_map_l1 = f"map_L1_{lgx}_{lgy}_map.csv"

            for a_data in animal_list:
                animal_type = a_data.get('name', 'Rat')
                layer = a_data.get('layer', 1)
                a_map = a_data.get('map_filename') or re.sub(r'map_L\d+_', f'map_L{layer}_', active_map)
                if lobby_map_l1 and a_map == lobby_map_l1 and layer == 1:
                    continue

                a = Animal(a_data['x'], a_data['y'], animal_type, game=game, layer=layer)
                a.map_filename = a_map
                a.health = a_data.get('health', a.max_health)
                a.max_health = a_data.get('max_health', a.health)
                if 'id' in a_data and a_data['id']:
                    a.id = a_data['id']
                
                if 'inventory' in a_data:
                    a.inventory = [Item.from_dict(i_data) if isinstance(i_data, dict) else Item.create_from_name(i_data) for i_data in a_data['inventory']]

                if a_map == active_map and layer == active_layer:
                    game.items_on_ground.append(a)
                    if hasattr(game, 'active_animals'):
                        game.active_animals.append(a)
                else:
                    game.map_states.setdefault(a_map, {})
                    game.map_states[a_map].setdefault('items_on_ground', []).append(a)
                    game.map_states[a_map].setdefault('active_animals', []).append(a)
        
        # Load NPCs
        if os.path.exists(os.path.join(save_path, "npc.json")):
            with open(os.path.join(save_path, "npc.json"), "r") as f:
                npc_list = json.load(f)
            game.npcs.empty()
            for n_data in npc_list:
                layer = n_data.get('layer', 1)
                if layer in (2, 3):
                    is_static = False
                    is_friendly = False
                else:
                    is_static = n_data.get('is_static', False)
                    is_friendly = n_data.get('is_friendly', True)
                n_map = n_data.get('map_filename', active_map)
                npc = NPC(n_data['x'], n_data['y'], game, is_static=is_static, layer=layer)
                npc.map_filename = n_map
                npc.name = n_data.get('name', 'Survivor')
                npc.health = n_data.get('health', 100)
                npc.max_health = n_data.get('max_health', 100)
                npc.is_friendly = is_friendly
                npc.is_static = is_static
                npc.saved = bool(n_data.get('saved', False))
                npc.is_at_lobby = bool(n_data.get('is_at_lobby', False))
                npc.is_at_port = bool(n_data.get('is_at_port', False))
                npc.assigned_quest = n_data.get('assigned_quest', None)
                if 'id' in n_data and n_data['id']: npc.id = n_data['id']
                if 'dialog_flags' in n_data: npc.dialog_flags = set(n_data['dialog_flags'])
                
                npc.inventory = [Item.from_dict(i_data) if isinstance(i_data, dict) else Item.create_from_name(i_data) for i_data in n_data.get('inventory', [])]

                if 'trade_stock' in n_data and n_data['trade_stock']:
                    npc.trade_stock = [Item.from_dict(i_data) if isinstance(i_data, dict) else Item.create_from_name(i_data) for i_data in n_data['trade_stock']]
                    npc.trade_stock_generated = True

                w_data = n_data.get('equipped_weapon')
                if w_data:
                    npc.equipped_weapon = Item.from_dict(w_data) if isinstance(w_data, dict) else Item.create_from_name(w_data)

                clothes_data = n_data.get('clothes', {})
                npc.clothes = {}
                for slot, c_data in clothes_data.items():
                    npc.clothes[slot] = (Item.from_dict(c_data) if isinstance(c_data, dict) else Item.create_from_name(c_data)) if c_data else None
                
                if 'loot_table' in n_data: npc.loot_table = n_data['loot_table']
                        
                if n_map == active_map and layer == active_layer:
                    game.npcs.add(npc)
                else:
                    game.map_states.setdefault(n_map, {})
                    game.map_states[n_map].setdefault('npcs', []).append(npc)
            
            match = re.match(r'map_L(\d+)_(\d+)_(\d+)_map\.csv', active_map)
            if match and getattr(game, 'generator', None) and hasattr(game.generator, 'lobby_chunk'):
                layer_num = int(match.group(1))
                gx, gy = int(match.group(2)), int(match.group(3))
                if (gx, gy) == game.generator.lobby_chunk and layer_num == 1:
                    seen_positions = set()
                    unique_lobby_npcs = []
                    for n in list(game.npcs):
                        pos = (n.rect.x, n.rect.y)
                        if pos not in seen_positions:
                            seen_positions.add(pos)
                            unique_lobby_npcs.append(n)
                    game.npcs.empty()
                    for n in unique_lobby_npcs:
                        game.npcs.add(n)

        # Load Vehicles
        if os.path.exists(os.path.join(save_path, "vehicles.json")):
            with open(os.path.join(save_path, "vehicles.json"), "r") as f:
                v_list = json.load(f)
                
            if not hasattr(game.map_manager, 'vehicles'):
                game.map_manager.vehicles = []
            else:
                game.map_manager.vehicles.clear()
                
            if not hasattr(game, 'vehicles'):
                game.vehicles = []
            else:
                game.vehicles.clear()

            game.containers = [c for c in game.containers if not isinstance(c, Vehicle)]
            
            for v_data in v_list:
                vehicle_def = game.tile_manager.definitions.get(v_data.get('name').lower().replace(" ", "_"), None)
                v_img = vehicle_def['image'] if vehicle_def else None 
                    
                vehicle = Vehicle(
                    name=v_data.get('name'),
                    x=v_data.get('x'),
                    y=v_data.get('y'),
                    width=TILE_SIZE,
                    height=TILE_SIZE,
                    image=v_img, 
                    stats={}, 
                    capacity=20,
                    facing=v_data.get('facing', 'right')
                )
                
                vehicle.inventory = [Item.from_dict(i_data) if isinstance(i_data, dict) else Item.create_from_name(i_data) for i_data in v_data.get('inventory', [])]
                
                if 'equipment' in v_data:
                    for slot, item_data in v_data['equipment'].items():
                        vehicle.equipment[slot] = (Item.from_dict(item_data) if isinstance(item_data, dict) else Item.create_from_name(item_data)) if item_data else None
                    vehicle.update_stats_from_equipment()
                    
                if 'lights' in v_data:
                    vehicle.lights = v_data['lights']

                if active_layer == 1:
                    game.map_manager.vehicles.append(vehicle)
                    game.vehicles.append(vehicle)
                    game.containers.append(vehicle)
                    game.obstacles.append(vehicle.rect)
                else:
                    l1_map_name = re.sub(r'map_L\d+_', 'map_L1_', active_map)
                    game.map_states.setdefault(l1_map_name, {})
                    game.map_states[l1_map_name].setdefault('vehicles', []).append(vehicle)
                    game.map_states[l1_map_name].setdefault('containers', []).append(vehicle)

        game.logger.info("Game loaded successfully!")

    except Exception as e:
        game.logger.info(f"Error loading game: {e}")
        import traceback
        traceback.print_exc()
        game.game_state = 'MENU'