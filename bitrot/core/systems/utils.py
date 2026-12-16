# core/systems/utils.py

import os
import csv
import re
import pygame
import math
import random
import core.data.config
from core.data.config import GAME_OFFSET_X, GAME_WIDTH, GAME_HEIGHT, TILE_SIZE, TAN_SAND, DARK_UMBER, WHITE, GRAY_35
from core.messages import display_message
from core.placement import find_free_tile
from core.data.localization import tr


def create_smooth_entity_mask(width=TILE_SIZE, height=TILE_SIZE, inset_x=2, inset_y=2):
    """Creates a smoothed, rounded collision mask that glides around corners and through 1-tile doorways."""
    surf = pygame.Surface((width, height), pygame.SRCALPHA)
    rect = pygame.Rect(inset_x, inset_y, max(2, width - inset_x * 2), max(2, height - inset_y * 2))
    pygame.draw.ellipse(surf, ((*WHITE, 255)), rect)
    return pygame.mask.from_surface(surf)

def teleport_player_to_chunk(game, dest_gx, dest_gy, dest_layer=1):
    if not getattr(game, 'player', None):
        return

    # Vehicles cannot use boat
    if getattr(game.player, 'vehicle', None):
        display_message(tr('msg', "Exit the vehicle to use the boat"))
        return

    current_map = game.map_manager.current_map_filename
    game.map_states.setdefault(current_map, {})

    from core.map.spawn_manager import async_spawner, spawn_initial_animals, spawn_random_vehicles
    from core.entities.npc.npc import NPC
    from core.entities.zombie.zombie import Zombie
    from core.entities.animal.animal import Animal

    async_spawner.clear_pending()

    is_respawning = bool(getattr(game, '_is_respawning_player', False))
    if is_respawning:
        game.map_states[current_map]['zombies'] = list(game.zombies)
        if hasattr(game, 'active_animals'):
            game.map_states[current_map]['active_animals'] = list(game.active_animals)
        game.map_states[current_map]['items_on_ground'] = list(game.items_on_ground)
    else:
        chasing_zombies = [z for z in game.zombies if getattr(z, 'state', '') == 'chasing']
        game.map_states[current_map]['zombies'] = [z for z in game.zombies if z not in chasing_zombies]

        chasing_animals = []
        if hasattr(game, 'active_animals'):
            chasing_animals = [a for a in game.active_animals if getattr(a, 'state', '') == 'chasing']
            game.map_states[current_map]['active_animals'] = [a for a in game.active_animals if a not in chasing_animals]

        sync_items = [i for i in game.items_on_ground if i not in chasing_animals]
        game.map_states[current_map]['items_on_ground'] = sync_items

    game.map_states[current_map]['ground_trails'] = list(getattr(game, 'ground_trails', []))
    game.map_states[current_map]['blood_stains'] = list(getattr(game, 'blood_stains', []))

    if hasattr(game, 'npcs'):
        game.map_states[current_map]['npcs'] = list(game.npcs)

    clean_containers = [c for c in game.containers if c != getattr(game.player, 'vehicle', None)]
    game.map_states[current_map]['containers'] = clean_containers

    curr_layer = getattr(game, 'current_layer_index', 1)
    if curr_layer == 1 and hasattr(game.map_manager, 'vehicles'):
        clean_vehicles = [v for v in game.map_manager.vehicles if v != getattr(game.player, 'vehicle', None)]
        game.map_states[current_map]['vehicles'] = clean_vehicles

    if hasattr(game, 'map_manager') and hasattr(game.map_manager, 'save_map_to_file'):
        game.map_manager.save_map_to_file(game.map_manager.map_folder)

    new_map = f"map_L{dest_layer}_{dest_gx}_{dest_gy}_map.csv"

    # Generate chunk on demand if needed
    if new_map not in game.map_manager.map_files:
        if hasattr(game, 'generator') and game.generator:
            game.generator.generate_chunk_on_demand(dest_gx, dest_gy)
            game.map_manager.refresh_maps()

    if new_map not in game.map_manager.map_files:
        display_message(tr('msg', "Failed to navigate to destination."))
        return

    game.load_map(new_map)

    is_dest_lobby_l1 = bool(
        dest_layer == 1
        and getattr(game, 'generator', None)
        and (dest_gx, dest_gy) == getattr(game.generator, 'lobby_chunk', None)
    )

    game.splashes = []
    dest_state = game.map_states.get(new_map, {})
    has_saved_entities = any(k in dest_state for k in ('items_on_ground', 'zombies', 'npcs', 'active_animals'))

    # Restore or spawn state
    if new_map in game.map_states and has_saved_entities:
        game.items_on_ground = dest_state.get('items_on_ground', [])
        game.zombies = dest_state.get('zombies', [])
        game.ground_trails = dest_state.get('ground_trails', [])
        game.blood_stains = dest_state.get('blood_stains', [])
        if hasattr(game, 'active_animals'):
            game.active_animals = dest_state.get('active_animals', [])
        if is_dest_lobby_l1:
            game.zombies = []
            if hasattr(game, 'active_animals'):
                game.active_animals = []
            game.items_on_ground = [it for it in game.items_on_ground if not isinstance(it, Animal) and getattr(it, 'type', '') != 'animal']

        if hasattr(game, 'npcs'):
            game.npcs.empty()
            for npc in dest_state.get('npcs', []):
                game.npcs.add(npc)
        if 'containers' in dest_state:
            default_container_rects = [c.rect for c in game.containers]
            obstacle_container_rects = [r for r in default_container_rects if r in game.obstacles]
            game.obstacles = [obs for obs in game.obstacles if obs not in default_container_rects]
            game.containers = dest_state['containers']
            for c in game.containers:
                if c.rect in obstacle_container_rects and c.rect not in game.obstacles:
                    game.obstacles.append(c.rect)
        if 'vehicles' in dest_state and hasattr(game.map_manager, 'vehicles'):
            default_veh_rects = [v.rect for v in game.map_manager.vehicles]
            game.obstacles = [obs for obs in game.obstacles if obs not in default_veh_rects]
            if dest_layer == 1:
                game.map_manager.vehicles = dest_state['vehicles']
                game.vehicles = game.map_manager.vehicles
                for v in game.map_manager.vehicles:
                    if v not in game.containers:
                        game.containers.append(v)
                    if v.rect not in game.obstacles:
                        game.obstacles.append(v.rect)
            else:
                game.map_manager.vehicles = []
                game.vehicles = []
            game.cached_obstacle_sig = None
    else:
        game.items_on_ground = []
        game.zombies = []
        game.ground_trails = dest_state.get('ground_trails', [])
        game.blood_stains = dest_state.get('blood_stains', [])
        if hasattr(game, 'active_animals'):
            game.active_animals = []
        if hasattr(game, 'npcs'):
            game.npcs.empty()

        if is_dest_lobby_l1:
            occupied_tiles = set()
            spawned_lobby_npcs = 0
            for spawn_data in getattr(game, 'npc_spawn_points', []):
                if spawned_lobby_npcs >= 3:
                    break
                nx, ny = spawn_data[0], spawn_data[1]
                npc_type = spawn_data[2] if len(spawn_data) == 3 else 'HNPC'
                if npc_type != 'FNPC':
                    continue
                npc = NPC(nx, ny, game, is_static=True, layer=1)
                npc.is_friendly = True
                blocked_obstacles = list(game.obstacles) + [n.rect for n in game.npcs]
                free_pos = find_free_tile(npc.rect, blocked_obstacles, max_radius=6, initial_pos=(nx, ny))
                if free_pos and free_pos not in occupied_tiles:
                    occupied_tiles.add(free_pos)
                    npc.rect.topleft = free_pos
                    npc.x, npc.y = free_pos
                    npc.is_at_lobby = True
                    npc.saved = False
                    game.npcs.add(npc)
                    spawned_lobby_npcs += 1
        else:
            max_z_chunk = getattr(core.data.config, 'ZOMBIE_MAX_CHUNK', 6)
            z_per_spawn = getattr(core.data.config, 'ZOMBIES_PER_SPAWN', 3)
            max_z_global = getattr(core.data.config, 'MAX_ZOMBIES_GLOBAL', 500)
            if getattr(game, 'current_zombie_spawns', None) and max_z_chunk > 0 and max_z_global > 0 and z_per_spawn > 0:
                for szx, szy in game.current_zombie_spawns:
                    if len(game.zombies) >= max_z_chunk or len(game.zombies) >= max_z_global:
                        break
                    for _ in range(z_per_spawn):
                        z = Zombie.create_random(szx, szy, layer=dest_layer)
                        if z:
                            free_spot = find_free_tile(z.rect, game.obstacles, max_radius=15, initial_pos=(szx, szy))
                            if free_spot:
                                z.rect.topleft = free_spot
                                z.x, z.y = free_spot
                                game.zombies.append(z)

            max_npc_chunk = getattr(core.data.config, 'NPC_MAX_CHUNK', 6)
            max_npc_global = getattr(core.data.config, 'MAX_NPCS_GLOBAL', 1500)
            if getattr(game, 'npc_spawn_points', None) and max_npc_chunk > 0 and max_npc_global > 0 and getattr(core.data.config, 'NPC_SPAWN_CHANCE', 1.0) > 0.0:
                for spawn_data in game.npc_spawn_points:
                    if len(game.npcs) >= max_npc_chunk:
                        break
                    nx, ny = spawn_data[0], spawn_data[1]
                    npc_type = spawn_data[2] if len(spawn_data) == 3 else 'HNPC'
                    is_static = (npc_type == 'FNPC') if dest_layer not in (2, 3) else False
                    npc = NPC(nx, ny, game, is_static=is_static, layer=dest_layer)
                    npc.is_friendly = is_static
                    blocked_obstacles = list(game.obstacles) + [n.rect for n in game.npcs]
                    free_spot = find_free_tile(npc.rect, blocked_obstacles, max_radius=15, initial_pos=(nx, ny))
                    if free_spot:
                        npc.rect.topleft = free_spot
                        npc.x, npc.y = free_spot
                        game.npcs.add(npc)

            max_anim = getattr(core.data.config, 'ANIMAL_MAX_CHUNK', 6)
            anim_per_spawn = getattr(core.data.config, 'ANIMALS_PER_SPAWN', 3)
            if getattr(game, 'current_animal_spawns', None) and max_anim > 0 and anim_per_spawn > 0:
                new_animals = spawn_initial_animals(
                    game.obstacles,
                    game.current_animal_spawns,
                    game.items_on_ground + [game.player],
                    limit=max_anim,
                    spawns_per_marker=anim_per_spawn,
                    map_width_px=getattr(game, 'map_width_pixels', None),
                    map_height_px=getattr(game, 'map_height_pixels', None),
                    player=game.player,
                    game=game,
                    layer=dest_layer
                )
                if not hasattr(game, 'active_animals'):
                    game.active_animals = []
                for a in new_animals:
                    a.map_filename = new_map
                    game.active_animals.append(a)
                    game.items_on_ground.append(a)

            if dest_layer == 1:
                spawn_random_vehicles(game, count=getattr(core.data.config, 'MAX_VEH_CHUNK', 6))

    h = len(game.map_data) if game.map_data else 0
    w = len(game.map_data[0]) if h > 0 else 0

    is_dest_lobby = getattr(game, 'generator', None) and (dest_gx, dest_gy) == getattr(game.generator, 'lobby_chunk', None)
    target_marker = 'P' if is_dest_lobby else 'P2'

    spawn_pos = None

    # 0. Check parsed player spawn
    if getattr(game, 'player_spawn', None):
        test_rect = pygame.Rect(game.player_spawn[0], game.player_spawn[1], TILE_SIZE, TILE_SIZE)
        if not any(test_rect.colliderect(ob) for ob in game.obstacles):
            spawn_pos = game.player_spawn

    # 1. Search for target spawn marker: 'P' for Lobby, 'P2' for other chunks (sand tile at Port_L1)
    if not spawn_pos and getattr(game, 'spawn_data', None):
        for y in range(min(h, len(game.spawn_data))):
            for x in range(min(w, len(game.spawn_data[y]))):
                char = game.spawn_data[y][x]
                if isinstance(char, str) and char.strip() == target_marker:
                    test_rect = pygame.Rect(x * TILE_SIZE, y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                    if not any(test_rect.colliderect(ob) for ob in game.obstacles):
                        spawn_pos = (x * TILE_SIZE, y * TILE_SIZE)
                        break
            if spawn_pos:
                break

        # 1.5 Fallback if the exact marker tile is blocked by an obstacle
        if not spawn_pos:
            for y in range(min(h, len(game.spawn_data))):
                for x in range(min(w, len(game.spawn_data[y]))):
                    char = game.spawn_data[y][x]
                    if isinstance(char, str) and char.strip() == target_marker:
                        free_tile = find_free_tile(game.player.rect, game.obstacles, initial_pos=(x * TILE_SIZE, y * TILE_SIZE), max_radius=8)
                        if free_tile:
                            spawn_pos = free_tile
                            break
                if spawn_pos:
                    break

    # 2. If marker not found, locate the boat
    boat_tx, boat_ty = None, None
    if not spawn_pos:
        for y in range(h):
            for x in range(w):
                b_char = game.map_data[y][x] if y < len(game.map_data) and x < len(game.map_data[y]) else ''
                g_char = game.ground_data[y][x] if (getattr(game, 'ground_data', None) and y < len(game.ground_data) and x < len(game.ground_data[y])) else ''
                s_char = game.spawn_data[y][x] if (getattr(game, 'spawn_data', None) and y < len(game.spawn_data) and x < len(game.spawn_data[y])) else ''
                t_def = game.map_manager.get_tile_at(x, y)

                if (
                    (isinstance(b_char, str) and b_char.strip() in ('tp_boat', 'teleport_boat')) or
                    (isinstance(g_char, str) and g_char.strip() in ('tp_boat', 'teleport_boat')) or
                    (isinstance(s_char, str) and s_char.strip() in ('tp_boat', 'teleport_boat')) or
                    (t_def and (t_def.get('type') == 'maptile_teleport' or t_def.get('name') in ('tp_boat', 'teleport_boat') or 'boat' in t_def.get('name', '').lower()))
                ):
                    boat_tx, boat_ty = x, y
                    break
            if boat_tx is not None:
                break

    # 3. Locate the nearest walkable sand tile to the boat at Port_L1
    if not spawn_pos and boat_tx is not None and boat_ty is not None:
        sand_near_boat = []
        for dy in range(-15, 16):
            for dx in range(-15, 16):
                sx = boat_tx + dx
                sy = boat_ty + dy
                if 0 <= sx < w and 0 <= sy < h:
                    g_char = game.ground_data[sy][sx] if (getattr(game, 'ground_data', None) and sy < len(game.ground_data) and sx < len(game.ground_data[sy])) else ''
                    g_name = g_char.strip().lower() if isinstance(g_char, str) else ''
                    b_char = game.map_data[sy][sx] if sy < len(game.map_data) and sx < len(game.map_data[sy]) else ''
                    b_char = b_char.strip() if isinstance(b_char, str) else ''
                    b_def = game.map_manager.get_tile_at(sx, sy)

                    if b_char in ('', ' ') and not (b_def and b_def.get('is_obstacle', False)):
                        if 'sand' in g_name or 'beach' in g_name:
                            test_rect = pygame.Rect(sx * TILE_SIZE, sy * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                            if not any(test_rect.colliderect(ob) for ob in game.obstacles):
                                dist = math.hypot(dx, dy)
                                sand_near_boat.append((dist, sx * TILE_SIZE, sy * TILE_SIZE))

        if sand_near_boat:
            sand_near_boat.sort(key=lambda c: c[0])
            spawn_pos = (sand_near_boat[0][1], sand_near_boat[0][2])

    # 4. Fallback directly near the boat (never center chunk!)
    if not spawn_pos and boat_tx is not None and boat_ty is not None:
        free_tile = find_free_tile(game.player.rect, game.obstacles, initial_pos=(boat_tx * TILE_SIZE, boat_ty * TILE_SIZE), max_radius=8)
        if free_tile:
            spawn_pos = free_tile

    # 5. Fallback on any free sand tile in the map
    if not spawn_pos:
        for y in range(h):
            for x in range(w):
                g_char = game.ground_data[y][x] if (getattr(game, 'ground_data', None) and y < len(game.ground_data) and x < len(game.ground_data[y])) else ''
                b_char = game.map_data[y][x] if y < len(game.map_data) and x < len(game.map_data[y]) else ''
                b_def = game.map_manager.get_tile_at(x, y)
                g_char = g_char.strip() if isinstance(g_char, str) else ''
                b_char = b_char.strip() if isinstance(b_char, str) else ''
                
                if b_char in (' ', '') and not (b_def and b_def.get('is_obstacle', False)):
                    if 'sand' in g_char.lower() or 'beach' in g_char.lower():
                        test_rect = pygame.Rect(x * TILE_SIZE, y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                        if not any(test_rect.colliderect(ob) for ob in game.obstacles):
                            spawn_pos = (x * TILE_SIZE, y * TILE_SIZE)
                            break
            if spawn_pos:
                break

    # 6. Fallback on any walkable non-water, non-obstacle tile (e.g. military chunk or L2/L3)
    if not spawn_pos and h > 0 and w > 0:
        cx_tile, cy_tile = w // 2, h // 2
        free_tile = find_free_tile(game.player.rect, game.obstacles, initial_pos=(cx_tile * TILE_SIZE, cy_tile * TILE_SIZE), max_radius=24)
        if free_tile:
            fgx, fgy = free_tile[0] // TILE_SIZE, free_tile[1] // TILE_SIZE
            g_tile = str(game.ground_data[fgy][fgx]).lower() if (getattr(game, 'ground_data', None) and 0 <= fgy < len(game.ground_data) and 0 <= fgx < len(game.ground_data[fgy])) else ''
            if 'water' not in g_tile:
                spawn_pos = free_tile
        if not spawn_pos:
            for y in range(2, h - 2):
                for x in range(2, w - 2):
                    g_char = str(game.ground_data[y][x]).lower() if (getattr(game, 'ground_data', None) and y < len(game.ground_data) and x < len(game.ground_data[y])) else ''
                    b_char = str(game.map_data[y][x]).strip()
                    b_def = game.map_manager.get_tile_at(x, y)
                    if b_char in ('', ' ') and not (b_def and b_def.get('is_obstacle', False)):
                        if 'water' not in g_char and g_char not in ('', ' '):
                            test_rect = pygame.Rect(x * TILE_SIZE, y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                            if not any(test_rect.colliderect(ob) for ob in game.obstacles):
                                spawn_pos = (x * TILE_SIZE, y * TILE_SIZE)
                                break
                if spawn_pos:
                    break

    # Apply spawn position directly
    if spawn_pos:
        game.player.x = float(spawn_pos[0])
        game.player.y = float(spawn_pos[1])
        game.player.rect.topleft = (int(game.player.x), int(game.player.y))
    game.player.vx = 0
    game.player.vy = 0

    # Center camera directly on the player
    view_w = int(game.dynamic_w / game.zoom_level)
    view_h = int(game.dynamic_h / game.zoom_level)
    game.true_camera_x = game.player.rect.centerx - (view_w / 2)
    game.true_camera_y = game.player.rect.centery - (view_h / 2)
    game.camera_pan_x = 0
    game.camera_pan_y = 0

    # Refresh spatial grids
    if hasattr(game, 'spatial_manager'):
        game.spatial_manager.rebuild_zombie_grid()
        game.spatial_manager.rebuild_item_grid(force=True)
        game.spatial_manager.rebuild_container_grid()

    if getattr(game, '_is_respawning_player', False):
        game._chunk_loading_title = tr('ui', 'Loading')
        game._chunk_loading_bg_type = 'load'
    else:
        game._chunk_loading_title = tr('ui', 'Loading')
        game._chunk_loading_bg_type = 'layer' if dest_layer in (2, 3) else 'boat'
        display_message(tr('msg', "Arrived at destination."))
    game._chunk_load_timer = None
    game.game_state = 'CHUNK_LOADING'
    display_message(tr('msg', "Arrived at destination."))

def resolve_stuck_in_obstacle(entity, obstacles, game):
    """Gently nudges an entity outward if it ever starts inside an obstacle."""
    if not obstacles or not hasattr(entity, 'rect'):
        return
    indices = entity.rect.collidelistall(obstacles)
    for idx in indices:
        obs = obstacles[idx]
        gx = obs.x // TILE_SIZE
        gy = obs.y // TILE_SIZE
        tile_def = game.map_manager.get_tile_at(gx, gy) if hasattr(game, 'map_manager') else None
        
        collides = False
        if tile_def and 'mask' in tile_def and getattr(entity, 'mask', None):
            offset = (obs.x - entity.rect.x, obs.y - entity.rect.y)
            if entity.mask.overlap(tile_def['mask'], offset):
                collides = True
        else:
            collides = True
            
        if collides:
            dx = entity.rect.centerx - obs.centerx
            dy = entity.rect.centery - obs.centery
            dist = math.hypot(dx, dy)
            push = 2.0
            if dist > 0.001:
                entity.x += (dx / dist) * push
                entity.y += (dy / dist) * push
            else:
                entity.x += push
            entity.rect.topleft = (round(entity.x), round(entity.y))


def get_terrain_trail_info(game, world_x, world_y):
    """Returns terrain category ('sand', 'dirty', or None) and corresponding imprint color."""
    gx = int(world_x // TILE_SIZE)
    gy = int(world_y // TILE_SIZE)
    gd = getattr(game, 'ground_data', None)
    if gd and 0 <= gy < len(gd) and 0 <= gx < len(gd[gy]):
        char = str(gd[gy][gx]).lower().strip()
        if 'sand' in char or 'beach' in char:
            return 'sand', TAN_SAND
        elif 'dirty' in char or 'dirt' in char:
            return 'dirty', DARK_UMBER
    return None, None

def add_entity_footstep(game, entity, dist_moved):
    """Spawns an alternating left/right footstep dot when walking on sand or dirt."""
    if not game or dist_moved <= 0:
        return
    if not hasattr(game, 'ground_trails'):
        game.ground_trails = []

    entity._step_accum = getattr(entity, '_step_accum', 0.0) + dist_moved
    if entity._step_accum < 9.0:
        return
    entity._step_accum = 0.0

    foot_x = entity.rect.centerx
    foot_y = entity.rect.bottom - 2

    terrain, color = get_terrain_trail_info(game, foot_x, foot_y)
    if not terrain:
        return

    side = getattr(entity, '_foot_side', 1)
    entity._foot_side = -side

    vx = getattr(entity, 'vx', getattr(entity, 'dx', 0))
    vy = getattr(entity, 'vy', getattr(entity, 'dy', 0))
    if vx != 0 or vy != 0:
        mag = math.hypot(vx, vy) or 1.0
        off_x = (-vy / mag) * 2.0 * side
        off_y = (vx / mag) * 2.0 * side
    else:
        off_x = 2.0 * side
        off_y = 0.0

    game.ground_trails.append({
        'type': 'dot',
        'pos': (int(foot_x + off_x), int(foot_y + off_y)),
        'color': color,
        'size': 2,
        'layer': getattr(game, 'current_layer_index', 1),
        'map_filename': getattr(getattr(game, 'map_manager', None), 'current_map_filename', ''),
        'time': pygame.time.get_ticks(),
        'duration': 18000
    })

def add_vehicle_trails(game, vehicle, dx, dy, is_braking=False):
    """Creates two continuous parallel line trails for vehicles."""
    if not game:
        return
    if not hasattr(game, 'ground_trails'):
        game.ground_trails = []

    dist = math.hypot(dx, dy)
    if dist <= 0:
        vehicle._prev_t1 = None
        vehicle._prev_t2 = None
        return

    # Calculate perpendicular vector for left and right wheels
    cx = vehicle.rect.centerx
    cy = vehicle.rect.centery
    nx = -dy / dist
    ny = dx / dist

    # Position tracks near the rear/center axle
    half_track = min(vehicle.rect.width, vehicle.rect.height) * 0.35
    rear_offset = max(vehicle.rect.width, vehicle.rect.height) * 0.20
    fx = dx / dist
    fy = dy / dist

    axle_x = cx - fx * rear_offset
    axle_y = cy - fy * rear_offset

    curr_t1 = (axle_x + nx * half_track, axle_y + ny * half_track)
    curr_t2 = (axle_x - nx * half_track, axle_y - ny * half_track)

    prev_t1 = getattr(vehicle, '_prev_t1', None)
    prev_t2 = getattr(vehicle, '_prev_t2', None)

    # Initialize previous positions on first movement frame or after teleport
    if prev_t1 is None or prev_t2 is None:
        vehicle._prev_t1 = curr_t1
        vehicle._prev_t2 = curr_t2
        return

    # Guard against map chunk teleports or sudden jumps
    seg_len = math.hypot(curr_t1[0] - prev_t1[0], curr_t1[1] - prev_t1[1])
    if seg_len > 32.0:
        vehicle._prev_t1 = curr_t1
        vehicle._prev_t2 = curr_t2
        return

    # Record line segment once vehicle has traveled at least 3.5 pixels
    if seg_len < 3.5:
        return

    now = pygame.time.get_ticks()

    if is_braking:
        # Skid mark lines on all floor types
        skid_color = GRAY_35
        for prev_p, curr_p in [(prev_t1, curr_t1), (prev_t2, curr_t2)]:
            game.ground_trails.append({
                'type': 'line',
                'start': (int(prev_p[0]), int(prev_p[1])),
                'end': (int(curr_p[0]), int(curr_p[1])),
                'color': skid_color,
                'width': 2,
                'layer': getattr(game, 'current_layer_index', 1),
                'map_filename': getattr(getattr(game, 'map_manager', None), 'current_map_filename', ''),
                'time': now,
                'duration': 22000
            })
        vehicle._prev_t1 = curr_t1
        vehicle._prev_t2 = curr_t2
    else:
        # Normal driving: each tire only leaves lines on sand and dirty floors
        t1_valid = False
        t2_valid = False
        trail_layer = getattr(game, 'current_layer_index', 1)
        trail_map = getattr(getattr(game, 'map_manager', None), 'current_map_filename', '')

        terrain1, col1 = get_terrain_trail_info(game, curr_t1[0], curr_t1[1])
        if terrain1:
            game.ground_trails.append({
                'type': 'line',
                'start': (int(prev_t1[0]), int(prev_t1[1])),
                'end': (int(curr_t1[0]), int(curr_t1[1])),
                'color': col1,
                'width': 2,
                'layer': trail_layer,
                'map_filename': trail_map,
                'time': now,
                'duration': 16000
            })
            t1_valid = True

        terrain2, col2 = get_terrain_trail_info(game, curr_t2[0], curr_t2[1])
        if terrain2:
            game.ground_trails.append({
                'type': 'line',
                'start': (int(prev_t2[0]), int(prev_t2[1])),
                'end': (int(curr_t2[0]), int(curr_t2[1])),
                'color': col2,
                'width': 2,
                'layer': trail_layer,
                'map_filename': trail_map,
                'time': now,
                'duration': 16000
            })
            t2_valid = True

        # Anchor points for the next segment
        vehicle._prev_t1 = curr_t1 if t1_valid else None
        vehicle._prev_t2 = curr_t2 if t2_valid else None


def capture_pause_screen(game):
    """Creates a black and white version of the current screen for the pause menu."""
    game.paused_surface = game.game_screen.copy()
    try:
        game.paused_surface = pygame.transform.grayscale(game.paused_surface)
    except AttributeError:
        bw = pygame.Surface(game.paused_surface.get_size())
        bw.fill(WHITE)
        game.paused_surface.blit(bw, (0,0), special_flags=pygame.BLEND_RGB_MULT)

def get_scaled_mouse_pos(game):
    real_mouse_pos = pygame.mouse.get_pos()
    display_surf = pygame.display.get_surface()
    if display_surf and game.game_screen is not display_surf:
        current_w, current_h = display_surf.get_size()
    else:
        current_w, current_h = game.game_screen.get_size()
    if current_w <= 0 or current_h <= 0:
        return real_mouse_pos
    scale = min(current_w / GAME_WIDTH, current_h / GAME_HEIGHT)
    if scale <= 0:
        return real_mouse_pos
    scaled_w, scaled_h = int(GAME_WIDTH * scale), int(GAME_HEIGHT * scale)
    blit_x = (current_w - scaled_w) // 2
    blit_y = (current_h - scaled_h) // 2
    return ((real_mouse_pos[0] - blit_x) / scale, (real_mouse_pos[1] - blit_y) / scale)

def get_player_facing_tile(game):
    if not game.player: return None, None
    player_grid_x = game.player.rect.centerx // TILE_SIZE
    player_grid_y = game.player.rect.centery // TILE_SIZE
    facing_x, facing_y = getattr(game.player, 'facing_direction', (0, 1))
    return player_grid_x + facing_x, player_grid_y + facing_y

def find_interactable_tile(game):
    if not game.player: return None

    facing_x, facing_y = get_player_facing_tile(game)
    if facing_x is not None:
        t = game.map_manager.get_tile_at(facing_x, facing_y)
        if t and t.get('is_statable'):
                return (facing_x, facing_y)

    player_pos = game.player.rect.center
    p_grid_x = int(player_pos[0] // TILE_SIZE)
    p_grid_y = int(player_pos[1] // TILE_SIZE)
    
    best_tile = None
    best_dist = float('inf')
    
    for dx in range(-1, 2):
        for dy in range(-1, 2):
            tx, ty = p_grid_x + dx, p_grid_y + dy
            t = game.map_manager.get_tile_at(tx, ty)
            
            if t and t.get('is_statable'):
                    tile_center_x = (tx * TILE_SIZE) + (TILE_SIZE / 2)
                    tile_center_y = (ty * TILE_SIZE) + (TILE_SIZE / 2)
                    dist = math.hypot(player_pos[0] - tile_center_x, player_pos[1] - tile_center_y)
                    
                    if dist <= TILE_SIZE * 1.5 and dist < best_dist:
                        best_dist = dist
                        best_tile = (tx, ty)
    
    return best_tile

def find_nearby_containers(game):
    nearby_objects = []
    seen_ids = set()
    all_candidates = game.items_on_ground + game.containers + getattr(game, 'corpses', [])
    
    for obj in all_candidates:
        if id(obj) in seen_ids:
            continue
            
        if hasattr(obj, 'rect'):
            dist = math.hypot(game.player.rect.centerx - obj.rect.centerx, game.player.rect.centery - obj.rect.centery)
            if dist <= TILE_SIZE * 1.5:
                nearby_objects.append(obj)
                seen_ids.add(id(obj))
                
    return nearby_objects

def get_targeted_interactable(game):
    if not getattr(game, 'player', None): return None

    facing_x, facing_y = get_player_facing_tile(game)
    if facing_x is None: return None
    
    target_world_x = facing_x * TILE_SIZE + TILE_SIZE / 2
    target_world_y = facing_y * TILE_SIZE + TILE_SIZE / 2
    
    candidates = []
    px, py = int(game.player.rect.centerx // TILE_SIZE), int(game.player.rect.centery // TILE_SIZE)
    
    # 1. Stairs
    if hasattr(game, 'map_data') and 0 <= py < len(game.map_data) and 0 <= px < len(game.map_data[0]):
        current_t = game.map_manager.get_tile_at(px, py)
        if current_t and current_t.get('is_stair'):
            candidates.append({'type': 'stair', 'entity': (px, py), 'dist': -1}) 
    
    # 2. Facing Tile & Nearby Tiles
    best_tile = find_interactable_tile(game)
    if best_tile:
        tx, ty = best_tile
        t_def = game.map_manager.get_tile_at(tx, ty)
        if t_def and not t_def.get('is_stair'):
            tile_center_x = (tx * TILE_SIZE) + (TILE_SIZE / 2)
            tile_center_y = (ty * TILE_SIZE) + (TILE_SIZE / 2)
            dist = math.hypot(game.player.rect.centerx - tile_center_x, game.player.rect.centery - tile_center_y)
            candidates.append({'type': 'tile', 'entity': (tx, ty), 'dist': dist})
    
    if hasattr(game, 'map_data') and 0 <= facing_y < len(game.map_data) and 0 <= facing_x < len(game.map_data[0]):
        facing_t = game.map_manager.get_tile_at(facing_x, facing_y)
        if facing_t and facing_t.get('is_stair'):
             candidates.append({'type': 'tile', 'entity': (facing_x, facing_y), 'dist': 0.1})

    # --- [FIX] Add boat detection within 1.5 tiles ---
    p_grid_x = int(game.player.rect.centerx // TILE_SIZE)
    p_grid_y = int(game.player.rect.centery // TILE_SIZE)
    for dy in range(-1, 2):
        for dx in range(-1, 2):
            tx, ty = p_grid_x + dx, p_grid_y + dy
            t_def = game.map_manager.get_tile_at(tx, ty)
            char = ""
            try: char = game.map_data[ty][tx]
            except: pass
            
            is_boat = (t_def and (t_def.get('type') == 'maptile_teleport' or t_def.get('name') in ('tp_boat', 'teleport_boat'))) or char in ('tp_boat', 'teleport_boat')
            if is_boat:
                dist = math.hypot(game.player.rect.centerx - (tx*TILE_SIZE + TILE_SIZE/2), game.player.rect.centery - (ty*TILE_SIZE + TILE_SIZE/2))
                if dist <= TILE_SIZE * 1.5:
                    candidates.append({'type': 'maptile_teleport', 'entity': (tx, ty), 'char': char, 'dist': dist})
    # -------------------------------------------------

    # 3. NPCs
    for npc in getattr(game, 'npcs', []):
        if not getattr(npc, 'is_friendly', False) or getattr(npc, 'aggro_timer', 0) > 0: continue
        dist = math.hypot(game.player.rect.centerx - npc.rect.centerx, game.player.rect.centery - npc.rect.centery)
        if dist < TILE_SIZE * 1.5:
            facing_dist = math.hypot(target_world_x - npc.rect.centerx, target_world_y - npc.rect.centery)
            candidates.append({'type': 'npc', 'entity': npc, 'dist': facing_dist})
            
    # 4. Vehicles
    for obj in getattr(game, 'containers', []):
        if getattr(obj, 'item_type', '') == 'vehicle':
            if getattr(game.player, 'vehicle', None) == obj:
                continue
            interact_rect = obj.rect.inflate(TILE_SIZE, TILE_SIZE)
            if interact_rect.colliderect(game.player.rect):
                facing_dist = math.hypot(target_world_x - obj.rect.centerx, target_world_y - obj.rect.centery)
                facing_rect = pygame.Rect(facing_x * TILE_SIZE, facing_y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                if obj.rect.colliderect(facing_rect):
                    facing_dist -= 1000 
                candidates.append({'type': 'vehicle', 'entity': obj, 'dist': facing_dist})

    for obj in find_nearby_containers(game):
        if getattr(obj, 'item_type', '') == 'vehicle':
            continue
        
        is_valid = False
        item_type = getattr(obj, 'item_type', '')
        if item_type == 'maptile_container':
            # Do not allow opening a maptile_container if it was dropped on the ground
            if obj in getattr(game, 'containers', []) and obj not in getattr(game, 'items_on_ground', []):
                is_valid = True
        elif item_type in ['container', 'corpse']:
            is_valid = True
        elif type(obj).__name__ == 'Corpse':
            is_valid = True
            
        if is_valid:
            facing_dist = math.hypot(target_world_x - obj.rect.centerx, target_world_y - obj.rect.centery)
            facing_rect = pygame.Rect(facing_x * TILE_SIZE, facing_y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            if obj.rect.colliderect(facing_rect):
                facing_dist -= 500 
            candidates.append({'type': 'container', 'entity': obj, 'dist': facing_dist})

    if not candidates:
        return None
        
    candidates.sort(key=lambda x: x['dist'])
    return candidates[0]

def is_door_or_window_tile(game, grid_x, grid_y):
    """Returns True if the given tile coordinates correspond to a door or window (open, closed, or broken)."""
    if not game or not hasattr(game, 'map_data') or not game.map_data:
        return False
    if not (0 <= grid_y < len(game.map_data) and 0 <= grid_x < len(game.map_data[0])):
        return False

    char = str(game.map_data[grid_y][grid_x]).lower().strip()
    tile_def = game.map_manager.get_tile_at(grid_x, grid_y) if hasattr(game, 'map_manager') else None
    name = str(tile_def.get('name', '')).lower().strip() if tile_def else ''

    if tile_def and not tile_def.get('is_stair') and (tile_def.get('is_statable') or tile_def.get('is_window')):
        return True
    if any(k in char for k in ('door', 'window', '_open', '_close', '_broke')):
        return True
    if any(k in name for k in ('door', 'window')):
        return True
    if hasattr(game, 'map_manager') and game.map_manager.get_barricade(grid_x, grid_y):
        return True
    return False

def is_rect_on_door_or_window(game, rect):
    """Checks if a rect intersects any door or window tile on the map."""
    if not game or not hasattr(game, 'map_data') or not game.map_data:
        return False
    min_gx = max(0, rect.left // TILE_SIZE)
    max_gx = min(len(game.map_data[0]) - 1, rect.right // TILE_SIZE)
    min_gy = max(0, rect.top // TILE_SIZE)
    max_gy = min(len(game.map_data) - 1, rect.bottom // TILE_SIZE)

    for gy in range(min_gy, max_gy + 1):
        for gx in range(min_gx, max_gx + 1):
            if is_door_or_window_tile(game, gx, gy):
                tile_rect = pygame.Rect(gx * TILE_SIZE, gy * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                if rect.colliderect(tile_rect):
                    return True
    return False

def get_safe_non_door_pos(game, initial_pos, rect_size=(TILE_SIZE, TILE_SIZE), max_radius=4):
    """
    If initial_pos is on or near a door/window or obstacle, finds the nearest walkable,
    non-door, non-window tile.
    """
    if not game or not hasattr(game, 'map_data') or not game.map_data:
        return initial_pos

    start_gx = int(initial_pos[0] // TILE_SIZE)
    start_gy = int(initial_pos[1] // TILE_SIZE)
    test_rect = pygame.Rect(0, 0, rect_size[0], rect_size[1])
    test_rect.center = initial_pos

    if not is_rect_on_door_or_window(game, test_rect) and not any(test_rect.colliderect(ob) for ob in getattr(game, 'obstacles', [])):
        return initial_pos

    map_h = len(game.map_data)
    map_w = len(game.map_data[0]) if map_h > 0 else 0
    obstacles = getattr(game, 'obstacles', [])
    ground_data = getattr(game, 'ground_data', None)

    for r in range(1, max_radius + 1):
        candidates = []
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                if abs(dx) < r and abs(dy) < r:
                    continue
                nx = start_gx + dx
                ny = start_gy + dy
                if 0 <= nx < map_w and 0 <= ny < map_h:
                    if not is_door_or_window_tile(game, nx, ny):
                        cand_cx = nx * TILE_SIZE + TILE_SIZE // 2
                        cand_cy = ny * TILE_SIZE + TILE_SIZE // 2
                        test_rect.center = (cand_cx, cand_cy)
                        if not any(test_rect.colliderect(ob) for ob in obstacles):
                            if ground_data and 0 <= ny < len(ground_data) and 0 <= nx < len(ground_data[ny]):
                                if 'water' in str(ground_data[ny][nx]).lower():
                                    continue
                            dist = math.hypot(cand_cx - initial_pos[0], cand_cy - initial_pos[1])
                            candidates.append((dist, (cand_cx, cand_cy)))

        if candidates:
            candidates.sort(key=lambda c: c[0])
            return candidates[0][1]

    return initial_pos

def screen_to_world(game, screen_pos):
    screen_x, screen_y = screen_pos
    screen_x -= GAME_OFFSET_X
    zoom = getattr(game, 'zoom_level', 1.0)
    view_x = screen_x / zoom
    view_y = screen_y / zoom
    offset_x = getattr(game, 'offset_x', 0)
    offset_y = getattr(game, 'offset_y', 0)
    return (view_x - offset_x, view_y - offset_y)

def clear_respawn_if_matches_item(game, item):
    """Clears the active respawn point if its placed item is picked up, moved, or deleted."""
    if not game or not item:
        return
    rp = getattr(game, 'respawn_point', None)
    if not rp or rp.get('kind') != 'item':
        return

    item_id = getattr(item, 'id', None)
    if rp.get('item_id') and item_id == rp.get('item_id'):
        game.respawn_point = None
        return

    if hasattr(item, 'rect'):
        igx = int(item.rect.centerx // TILE_SIZE)
        igy = int(item.rect.centery // TILE_SIZE)
        curr_map = getattr(getattr(game, 'map_manager', None), 'current_map_filename', '')
        item_map = getattr(item, 'map_filename', None) or curr_map
        if (
            rp.get('item_name') == getattr(item, 'name', '')
            and rp.get('map_filename') == item_map
            and rp.get('gx') == igx
            and rp.get('gy') == igy
        ):
            game.respawn_point = None

def clear_respawn_if_matches_tile(game, gx, gy, map_filename=None):
    """Clears the active respawn point if its map tile is destroyed or picked up."""
    if not game:
        return
    rp = getattr(game, 'respawn_point', None)
    if not rp or rp.get('kind') != 'map_tile':
        return
    curr_map = map_filename or getattr(getattr(game, 'map_manager', None), 'current_map_filename', '')
    if rp.get('map_filename') == curr_map and rp.get('gx') == gx and rp.get('gy') == gy:
        game.respawn_point = None
    
def get_world_npc_save_counts(game):
    """
    Returns (saved_count, world_total_count) for saveable FNPCs across the entire world,
    excluding native Lobby NPCs.
    """
    if not game:
        return 0, 0

    gen = getattr(game, 'generator', None)
    lobby_chunk = getattr(gen, 'lobby_chunk', None) if gen else None
    lobby_map = f"map_L1_{lobby_chunk[0]}_{lobby_chunk[1]}_map.csv" if lobby_chunk is not None else None
    curr_map = getattr(getattr(game, 'map_manager', None), 'current_map_filename', '')

    seen_npc_ids = set()
    saved_count = 0
    unsaved_world_fnpc_count = 0

    def _tally_npc(n, map_fname):
        nonlocal saved_count, unsaved_world_fnpc_count
        if not n:
            return
        n_id = getattr(n, 'id', None) or id(n)
        if n_id in seen_npc_ids:
            return
        seen_npc_ids.add(n_id)

        if getattr(n, 'is_dead', False):
            return

        is_saved = bool(getattr(n, 'saved', False))
        is_lobby_native = bool(
            (lobby_map and map_fname == lobby_map and not is_saved)
            or (getattr(n, 'is_at_lobby', False) and not is_saved)
        )
        if is_lobby_native:
            return

        if is_saved:
            saved_count += 1
        elif getattr(n, 'is_static', False) or getattr(n, 'is_friendly', False):
            unsaved_world_fnpc_count += 1

    # 1. Active map live NPCs
    for n in getattr(game, 'npcs', []):
        n_map = getattr(n, 'map_filename', None) or curr_map
        _tally_npc(n, n_map)

    # 2. Other visited maps from map_states (including rescued NPCs in Lobby)
    visited_maps = set()
    if curr_map:
        visited_maps.add(curr_map)
    for map_fname in getattr(game, 'explored_tiles_dict', {}).keys():
        visited_maps.add(map_fname)

    for map_fname, m_state in getattr(game, 'map_states', {}).items():
        if 'npcs' in m_state:
            visited_maps.add(map_fname)
            if map_fname == curr_map:
                continue
            for n in m_state.get('npcs', []):
                _tally_npc(n, map_fname)

    # 3. Unvisited L1 chunks on disk (excluding Lobby chunk)
    map_mgr = getattr(game, 'map_manager', None)
    map_files = getattr(map_mgr, 'map_files', {}) if map_mgr else {}
    map_folder = getattr(map_mgr, 'map_folder', '') if map_mgr else ''

    max_npc_chunk = getattr(core.data.config, 'NPC_MAX_CHUNK', 6)
    max_npc_global = getattr(core.data.config, 'MAX_NPCS_GLOBAL', 1500)
    can_spawn_npcs = (
        max_npc_chunk > 0
        and max_npc_global > 0
        and getattr(core.data.config, 'NPC_SPAWN_CHANCE', 1.0) > 0.0
    )

    if can_spawn_npcs and map_files and map_folder:
        if not hasattr(game, '_chunk_fnpc_spawn_counts'):
            game._chunk_fnpc_spawn_counts = {}
        spawn_cache = game._chunk_fnpc_spawn_counts
        world_seed = getattr(game, 'world_seed', '')

        for map_fname, map_info in map_files.items():
            if map_fname in visited_maps:
                continue
            if lobby_map and map_fname == lobby_map:
                continue
            layer_num = map_info.get('layer') if isinstance(map_info, dict) else None
            if layer_num != 1 and not str(map_fname).startswith('map_L1_'):
                continue

            spawn_fname = map_fname.replace('_map.csv', '_spawn.csv')
            cache_key = (map_folder, spawn_fname, max_npc_chunk, world_seed)
            if cache_key not in spawn_cache:
                fnpc_cnt = 0
                spawn_path = os.path.join(map_folder, spawn_fname)
                if os.path.exists(spawn_path):
                    try:
                        with open(spawn_path, 'r', newline='', encoding='utf-8') as f:
                            total_markers = 0
                            for row in csv.reader(f):
                                for cell in row:
                                    c_str = cell.strip()
                                    if c_str in ('HNPC', 'FNPC'):
                                        if total_markers >= max_npc_chunk:
                                            break
                                        total_markers += 1
                                        if c_str == 'FNPC':
                                            fnpc_cnt += 1
                                if total_markers >= max_npc_chunk:
                                    break
                    except Exception:
                        pass
                spawn_cache[cache_key] = fnpc_cnt

            unsaved_world_fnpc_count += spawn_cache[cache_key]

    world_total = saved_count + unsaved_world_fnpc_count
    return saved_count, world_total

def is_lobby_protected_tile(game, grid_x, grid_y, layer_idx=None):
    """
    Returns True if (grid_x, grid_y) is within the Lobby building bounds
    on Layer 1 or Layer 3 of the Lobby chunk.
    """
    if not game:
        return False

    gen = getattr(game, 'generator', None)
    lobby_chunk = getattr(gen, 'lobby_chunk', None) if gen else None
    if lobby_chunk is None:
        return False

    curr_map = getattr(getattr(game, 'map_manager', None), 'current_map_filename', '')
    m = re.match(r'map_L(\d+)_(\d+)_(\d+)_map\.csv', curr_map)
    if not m:
        return False

    map_layer = int(m.group(1))
    check_layer = layer_idx if layer_idx is not None else map_layer
    if check_layer not in (1, 3):
        return False
    if (int(m.group(2)), int(m.group(3))) != tuple(lobby_chunk):
        return False

    map_data = getattr(game, 'map_data', None)
    h = len(map_data) if map_data else getattr(game, 'CHUNK_SIZE', 128)
    w = len(map_data[0]) if (map_data and h > 0) else getattr(game, 'CHUNK_SIZE', 128)

    templates = getattr(gen, 'templates', {}) or {}
    lobby_l1_name = getattr(gen, 'lobby_template', None)
    if not lobby_l1_name:
        lobby_l1_name = next((k for k in templates if 'lobby' in k.lower() and 'l3' not in k.lower()), None)
    tmpl_l1 = templates.get(lobby_l1_name) if lobby_l1_name else None

    lobby_l3_name = getattr(gen, 'lobby_l3_template', None)
    if not lobby_l3_name:
        lobby_l3_name = next((k for k in templates if 'lobby' in k.lower() and 'l3' in k.lower()), None)
    tmpl_l3 = templates.get(lobby_l3_name) if lobby_l3_name else None

    tw, th = 30, 30
    if tmpl_l1:
        tw, th = tmpl_l1.get('width', 30), tmpl_l1.get('height', 30)
    elif tmpl_l3:
        tw, th = tmpl_l3.get('width', 30), tmpl_l3.get('height', 30)

    tx = max(4, (w - tw) // 2)
    ty = max(4, (h - th) // 2)

    if check_layer == 1:
        bw, bh = tw, th
        pad = 2
    else:
        bw = tmpl_l3.get('width', tw) if tmpl_l3 else tw
        bh = tmpl_l3.get('height', th) if tmpl_l3 else th
        pad = 1

    return (tx - pad <= grid_x < tx + bw + pad) and (ty - pad <= grid_y < ty + bh + pad)

def is_boat_teleport_tile(game, grid_x, grid_y, tile_char=None):
    """Returns True if the tile at (grid_x, grid_y) is a teleport boat (tp_boat)."""
    if not game:
        return False

    chars_to_check = []
    if tile_char:
        chars_to_check.append(str(tile_char).strip())

    map_data = getattr(game, 'map_data', None)
    if map_data and 0 <= grid_y < len(map_data) and 0 <= grid_x < len(map_data[grid_y]):
        chars_to_check.append(str(map_data[grid_y][grid_x]).strip())

    ground_data = getattr(game, 'ground_data', None)
    if ground_data and 0 <= grid_y < len(ground_data) and 0 <= grid_x < len(ground_data[grid_y]):
        chars_to_check.append(str(ground_data[grid_y][grid_x]).strip())

    defs = getattr(getattr(game, 'tile_manager', None), 'definitions', {})
    for ch in chars_to_check:
        if not ch or ch == ' ':
            continue
        if ch.lower() in ('tp_boat', 'teleport_boat'):
            return True
        t_def = defs.get(ch)
        if t_def:
            t_type = str(t_def.get('type', '')).lower().strip()
            t_name = str(t_def.get('name', '')).lower().strip()
            if t_type == 'maptile_teleport' or t_name in ('tp_boat', 'teleport_boat'):
                return True
    return False

def is_lobby_destructible_garden_tile(game, grid_x, grid_y):
    """Returns True if the map-layer tile at (grid_x, grid_y) is a garden_grass or garden_stone tile."""
    if not game:
        return False
    map_data = getattr(game, 'map_data', None)
    if not map_data or not (0 <= grid_y < len(map_data) and 0 <= grid_x < len(map_data[grid_y])):
        return False
    ch = str(map_data[grid_y][grid_x]).strip().lower()
    if not ch:
        return False
    return (
        ch in (
            'garden_grass_1', 'garden_grass_2', 'garden_grass_3', 'garden_tall_grass',
            'garden_stone', 'garden_stone_iron', 'garden_stone_powder'
        )
        or 'garden_grass' in ch
        or 'garden_tall_grass' in ch
        or 'garden_stone' in ch
    )

def _is_tree_tile_char(tile_char, t_def=None):
    ch_low = str(tile_char or '').lower()
    name_low = str((t_def or {}).get('name', '')).lower()
    return 'tree' in ch_low or 'tree' in name_low

def _get_tile_char_on_layer(game, grid_x, grid_y, target_layer='map'):
    if target_layer == 'roof':
        data = getattr(game, 'roof_data', None)
    elif target_layer == 'ground':
        data = getattr(game, 'ground_data', None)
    else:
        data = getattr(game, 'map_data', None)

    if data and 0 <= grid_y < len(data) and 0 <= grid_x < len(data[grid_y]):
        return data[grid_y][grid_x]
    return ''

def can_pickup_tile_at(game, grid_x, grid_y, target_layer='map'):
    """Checks JSON 'can_pickup' flag and blocks picking up trees."""
    if not game:
        return True
    tile_char = _get_tile_char_on_layer(game, grid_x, grid_y, target_layer=target_layer)
    if not tile_char or tile_char == ' ':
        return True
    defs = getattr(getattr(game, 'tile_manager', None), 'definitions', {})
    t_def = defs.get(tile_char, {})
    if _is_tree_tile_char(tile_char, t_def):
        return False
    return bool(t_def.get('can_pickup', True))

def can_destroy_tile_at(game, grid_x, grid_y, target_layer='map'):
    """Checks JSON 'can_destroy' flag and blocks destroying trees with Destroy tools."""
    if not game:
        return True
    tile_char = _get_tile_char_on_layer(game, grid_x, grid_y, target_layer=target_layer)
    if not tile_char or tile_char == ' ':
        return True
    defs = getattr(getattr(game, 'tile_manager', None), 'definitions', {})
    t_def = defs.get(tile_char, {})
    if _is_tree_tile_char(tile_char, t_def):
        return False
    return bool(t_def.get('can_destroy', True))