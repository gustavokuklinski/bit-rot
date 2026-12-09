# core/entities/player/player_movement.py

import math
import re
import random
import pygame
import core.data.config
from core.data.config import *
from core.messages import display_message
from core.placement import find_free_tile
from core.entities.npc.npc import NPC
from core.entities.animal.animal import Animal
from core.entities.animal.animal_loader import AnimalLoader
from core.entities.zombie.zombie import Zombie
from core.map.spawn_manager import spawn_random_vehicles
from core.data.localization import tr
from core.systems.utils import resolve_stuck_in_obstacle

def get_available_chunk_transition(game):
    """Checks if player or vehicle is at an active chunk exit boundary and positioned at the connection."""
    if not getattr(game, 'player', None) or getattr(game, 'is_giant_map', False):
        return None

    current_map = getattr(game.map_manager, 'current_map_filename', '')
    match = re.match(r'map_L(\d+)_(\d+)_(\d+)_map\.csv', current_map)
    if not match:
        return None

    layer = int(match.group(1))
    gx = int(match.group(2))
    gy = int(match.group(3))

    target = game.player.vehicle if getattr(game.player, 'vehicle', None) else game.player
    chunk_width_px = getattr(game, 'map_width_pixels', game.CHUNK_SIZE * TILE_SIZE)
    chunk_height_px = getattr(game, 'map_height_pixels', game.CHUNK_SIZE * TILE_SIZE)

    margin = TILE_SIZE * 1.5
    dir_x, dir_y = 0, 0

    if target.rect.left <= margin:
        dir_x = -1
    elif target.rect.right >= chunk_width_px - margin:
        dir_x = 1
    elif target.rect.top <= margin:
        dir_y = -1
    elif target.rect.bottom >= chunk_height_px - margin:
        dir_y = 1
    else:
        return None

    # Connection corridor geometry (centered along each boundary)
    cx_px = chunk_width_px // 2
    cy_px = chunk_height_px // 2
    corridor_tolerance = 2.0 * TILE_SIZE  # Must be on top of the 4-tile corridor opening

    # Only allow teleportation when player reaches the open connection corridor
    if dir_x != 0 and abs(target.rect.centery - cy_px) > corridor_tolerance:
        return None
    if dir_y != 0 and abs(target.rect.centerx - cx_px) > corridor_tolerance:
        return None

    # Verify the actual chunk boundary tile aligned with the player/vehicle is open (no '@' wall or water)
    if layer == 1 and getattr(game, 'map_data', None):
        map_h = len(game.map_data)
        map_w = len(game.map_data[0]) if map_h > 0 else 0
        if map_w > 0 and map_h > 0:
            if dir_x == -1:
                edge_gx, edge_gy = 0, max(0, min(map_h - 1, int(target.rect.centery // TILE_SIZE)))
            elif dir_x == 1:
                edge_gx, edge_gy = map_w - 1, max(0, min(map_h - 1, int(target.rect.centery // TILE_SIZE)))
            elif dir_y == -1:
                edge_gx, edge_gy = max(0, min(map_w - 1, int(target.rect.centerx // TILE_SIZE))), 0
            else:
                edge_gx, edge_gy = max(0, min(map_w - 1, int(target.rect.centerx // TILE_SIZE))), map_h - 1

            b_char = str(game.map_data[edge_gy][edge_gx]).strip()
            if b_char in ('@', '#'):
                return None
            t_def = game.map_manager.get_tile_at(edge_gx, edge_gy) if hasattr(game, 'map_manager') else None
            if t_def and t_def.get('is_obstacle', False):
                return None
            if getattr(game, 'ground_data', None) and 0 <= edge_gy < len(game.ground_data) and 0 <= edge_gx < len(game.ground_data[edge_gy]):
                if 'water' in str(game.ground_data[edge_gy][edge_gx]).lower():
                    return None

    new_gx = gx + dir_x
    new_gy = gy + dir_y

    # Check connection on Layer 1
    if layer == 1:
        conn_key = 'right' if dir_x == 1 else ('left' if dir_x == -1 else ('bottom' if dir_y == 1 else ('top' if dir_y == -1 else None)))
        if conn_key and hasattr(game, 'generator') and hasattr(game.generator, 'connections_grid'):
            cg = game.generator.connections_grid
            if 0 <= gy < len(cg) and 0 <= gx < len(cg[0]):
                if not cg[gy][gx].get(conn_key, False):
                    return None
        else:
            return None
    elif layer in (2, 3):
        conn_key = f'l{layer}_' + ('right' if dir_x == 1 else ('left' if dir_x == -1 else ('bottom' if dir_y == 1 else ('top' if dir_y == -1 else ''))))
        if hasattr(game, 'generator') and hasattr(game.generator, 'connections_grid'):
            cg = game.generator.connections_grid
            if 0 <= gy < len(cg) and 0 <= gx < len(cg[0]):
                if not cg[gy][gx].get(conn_key, False):
                    return None
        elif hasattr(game, 'generator') and hasattr(game.generator, 'active_chunks'):
            if (new_gx, new_gy) not in game.generator.active_chunks:
                return None

    new_map = f"map_L{layer}_{new_gx}_{new_gy}_map.csv"
    return (dir_x, dir_y, new_map, layer)

def perform_chunk_transition(game, dir_x, dir_y, new_map, layer):
    """Performs the chunk transition when E is pressed."""
    current_map = game.map_manager.current_map_filename
    match = re.match(r'map_L(\d+)_(\d+)_(\d+)_map\.csv', current_map)
    if not match:
        return False

    gx, gy = int(match.group(2)), int(match.group(3))
    new_gx, new_gy = gx + dir_x, gy + dir_y

    if new_map not in game.map_manager.map_files:
        if hasattr(game, 'generator') and game.generator:
            game.generator.generate_chunk_on_demand(new_gx, new_gy)
            game.map_manager.refresh_maps()

    if new_map not in game.map_manager.map_files:
        return False

    target = game.player.vehicle if getattr(game.player, 'vehicle', None) else game.player
    chunk_width_px = getattr(game, 'map_width_pixels', game.CHUNK_SIZE * TILE_SIZE)
    chunk_height_px = getattr(game, 'map_height_pixels', game.CHUNK_SIZE * TILE_SIZE)

    if hasattr(game, 'map_manager') and hasattr(game.map_manager, 'save_map_to_file'):
        game.map_manager.save_map_to_file(game.map_manager.map_folder)

    game.map_states.setdefault(current_map, {})
    chasing_zombies = [z for z in game.zombies if getattr(z, 'state', '') == 'chasing']
    game.map_states[current_map]['zombies'] = [z for z in game.zombies if z not in chasing_zombies]
    game.map_states[current_map]['ground_trails'] = list(getattr(game, 'ground_trails', []))
    game.map_states[current_map]['blood_stains'] = list(getattr(game, 'blood_stains', []))
    chasing_animals = []

    if hasattr(game, 'active_animals'):
        chasing_animals = [a for a in game.active_animals if getattr(a, 'state', '') == 'chasing']
        game.map_states[current_map]['active_animals'] = [a for a in game.active_animals if a not in chasing_animals]

    game.map_states[current_map]['items_on_ground'] = [i for i in game.items_on_ground if i not in chasing_animals]

    if hasattr(game, 'npcs'):
        game.map_states[current_map]['npcs'] = list(game.npcs)

    clean_containers = [c for c in game.containers if c != getattr(game.player, 'vehicle', None)]
    game.map_states[current_map]['containers'] = clean_containers

    if layer == 1 and hasattr(game.map_manager, 'vehicles'):
        clean_vehicles = [v for v in game.map_manager.vehicles if v != getattr(game.player, 'vehicle', None)]
        game.map_states[current_map]['vehicles'] = clean_vehicles

    entities_to_teleport = [target] + chasing_zombies + chasing_animals

    old_width = chunk_width_px
    old_height = chunk_height_px

    game.load_map(new_map)

    new_width = getattr(game, 'map_width_pixels', game.CHUNK_SIZE * TILE_SIZE)
    new_height = getattr(game, 'map_height_pixels', game.CHUNK_SIZE * TILE_SIZE)

    cx_px = new_width // 2
    cy_px = new_height // 2

    old_cx_px = old_width / 2.0
    old_cy_px = old_height / 2.0
    min_open_x = cx_px - 2 * TILE_SIZE
    max_open_x = cx_px + 2 * TILE_SIZE - target.rect.width
    min_open_y = cy_px - 2 * TILE_SIZE
    max_open_y = cy_px + 2 * TILE_SIZE - target.rect.height

    if dir_x == 1:
        dest_x = 2 * TILE_SIZE
        if layer in (2, 3):
            dest_y = cy_px - target.rect.height / 2.0
        else:
            raw_y = cy_px + (target.rect.centery - old_cy_px) - target.rect.height / 2.0
            dest_y = max(min_open_y, min(raw_y, max_open_y))
    elif dir_x == -1:
        dest_x = new_width - (2 * TILE_SIZE) - target.rect.width
        if layer in (2, 3):
            dest_y = cy_px - target.rect.height / 2.0
        else:
            raw_y = cy_px + (target.rect.centery - old_cy_px) - target.rect.height / 2.0
            dest_y = max(min_open_y, min(raw_y, max_open_y))
    elif dir_y == 1:
        if layer in (2, 3):
            dest_x = cx_px - target.rect.width / 2.0
        else:
            raw_x = cx_px + (target.rect.centerx - old_cx_px) - target.rect.width / 2.0
            dest_x = max(min_open_x, min(raw_x, max_open_x))
        dest_y = 2 * TILE_SIZE
    elif dir_y == -1:
        if layer in (2, 3):
            dest_x = cx_px - target.rect.width / 2.0
        else:
            raw_x = cx_px + (target.rect.centerx - old_cx_px) - target.rect.width / 2.0
            dest_x = max(min_open_x, min(raw_x, max_open_x))
        dest_y = new_height - (2 * TILE_SIZE) - target.rect.height
    else:
        dest_x = cx_px - target.rect.width / 2.0
        dest_y = cy_px - target.rect.height / 2.0

    dest_x = max(2 * TILE_SIZE, min(dest_x, new_width - 2 * TILE_SIZE - target.rect.width))
    dest_y = max(2 * TILE_SIZE, min(dest_y, new_height - 2 * TILE_SIZE - target.rect.height))

    delta_x = dest_x - target.x
    delta_y = dest_y - target.y

    for ent in entities_to_teleport:
        ent.x += delta_x
        ent.y += delta_y
        ent.rect.topleft = (int(ent.x), int(ent.y))

    free_pos = find_free_tile(target.rect, game.obstacles, initial_pos=(int(target.x), int(target.y)), max_radius=4)
    if free_pos and (0 < free_pos[0] < new_width - TILE_SIZE) and (0 < free_pos[1] < new_height - TILE_SIZE):
        shift_x = free_pos[0] - target.x
        shift_y = free_pos[1] - target.y
        target.x, target.y = free_pos
        target.rect.topleft = (int(target.x), int(target.y))
        for ent in entities_to_teleport[1:]:
            ent.x += shift_x
            ent.y += shift_y
            ent.rect.topleft = (int(ent.x), int(ent.y))

    if getattr(game.player, 'vehicle', None):
        game.player.x = game.player.vehicle.x
        game.player.y = game.player.vehicle.y
        game.player.rect.topleft = (int(game.player.x), int(game.player.y))
    else:
        game.player.vx = 0
        game.player.vy = 0
        game.player.is_moving = False

    game.splashes = []
    if getattr(game.player, 'vehicle', None):
        game.player.vehicle._prev_t1 = None
        game.player.vehicle._prev_t2 = None

    # Restore / spawn new chunk state
    if new_map in game.map_states:
        game.items_on_ground = game.map_states[new_map].get('items_on_ground', [])
        game.zombies = game.map_states[new_map].get('zombies', [])
        game.ground_trails = game.map_states[new_map].get('ground_trails', [])
        game.blood_stains = game.map_states[new_map].get('blood_stains', [])
        if hasattr(game, 'active_animals'):
            game.active_animals = game.map_states[new_map].get('active_animals', [])
        if hasattr(game, 'npcs'):
            game.npcs.empty()
            for npc in game.map_states[new_map].get('npcs', []):
                game.npcs.add(npc)
        if 'containers' in game.map_states[new_map]:
            default_container_rects = [c.rect for c in game.containers]
            obstacle_container_rects = [rect for rect in default_container_rects if rect in game.obstacles]
            game.obstacles = [obs for obs in game.obstacles if obs not in default_container_rects]
            game.containers = game.map_states[new_map]['containers']
            for c in game.containers:
                if c.rect in obstacle_container_rects and c.rect not in game.obstacles:
                    game.obstacles.append(c.rect)
        if layer == 1 and 'vehicles' in game.map_states[new_map] and hasattr(game.map_manager, 'vehicles'):
            default_veh_rects = [v.rect for v in game.map_manager.vehicles]
            game.obstacles = [obs for obs in game.obstacles if obs not in default_veh_rects]
            game.map_manager.vehicles = game.map_states[new_map]['vehicles']
            game.vehicles = game.map_manager.vehicles
            for v in game.map_manager.vehicles:
                if v not in game.containers:
                    game.containers.append(v)
                if v.rect not in game.obstacles:
                    game.obstacles.append(v.rect)
        elif layer != 1 and hasattr(game.map_manager, 'vehicles'):
            game.map_manager.vehicles = []
            game.vehicles = []
        game.cached_obstacle_sig = None
    else:
        game.items_on_ground = []
        game.zombies = []
        game.ground_trails = []
        game.blood_stains = []
        if hasattr(game, 'active_animals'): game.active_animals = []
        if hasattr(game, 'npcs'): game.npcs.empty()

        max_z_chunk = getattr(core.data.config, 'ZOMBIE_MAX_CHUNK', 6)
        z_per_spawn = getattr(core.data.config, 'ZOMBIES_PER_SPAWN', 3)
        max_z_global = getattr(core.data.config, 'MAX_ZOMBIES_GLOBAL', 500)

        if hasattr(game, 'current_zombie_spawns') and game.current_zombie_spawns and max_z_chunk > 0 and max_z_global > 0 and z_per_spawn > 0:
            for szx, szy in game.current_zombie_spawns:
                if len(game.zombies) >= max_z_chunk or len(game.zombies) >= max_z_global: break
                for _ in range(z_per_spawn):
                    z = Zombie.create_random(szx, szy)
                    if z:
                        free_spot = find_free_tile(z.rect, game.obstacles, max_radius=15, initial_pos=(szx, szy))
                        if free_spot:
                            z.rect.topleft = free_spot
                            z.x, z.y = free_spot
                            game.zombies.append(z)

        max_npc_chunk = getattr(core.data.config, 'NPC_MAX_CHUNK', 6)
        max_npc_global = getattr(core.data.config, 'MAX_NPCS_GLOBAL', 1500)
        can_spawn_npcs = max_npc_chunk > 0 and max_npc_global > 0 and getattr(core.data.config, 'NPC_SPAWN_CHANCE', 1.0) > 0.0

        if hasattr(game, 'npc_spawn_points') and game.npc_spawn_points and can_spawn_npcs:
            for spawn_data in game.npc_spawn_points:
                if len(game.npcs) >= max_npc_chunk: break
                nx, ny = spawn_data[0], spawn_data[1]
                npc_type = spawn_data[2] if len(spawn_data) == 3 else 'HNPC'
                is_static = (npc_type in ('FNPC')) if layer not in (2, 3) else False
                npc = NPC(nx, ny, game, is_static=is_static, layer=layer)
                npc.is_friendly = is_static
                blocked_obstacles = list(game.obstacles) + [n.rect for n in game.npcs]
                free_spot = find_free_tile(npc.rect, blocked_obstacles, max_radius=15, initial_pos=(nx, ny))
                if free_spot:
                    npc.rect.topleft = free_spot
                    npc.x, npc.y = free_spot
                    game.npcs.add(npc)

        max_anim = getattr(core.data.config, 'ANIMAL_MAX_CHUNK', 6)
        anim_per_spawn = getattr(core.data.config, 'ANIMALS_PER_SPAWN', 3)
        if hasattr(game, 'current_animal_spawns') and game.current_animal_spawns and max_anim > 0 and anim_per_spawn > 0:
            from core.map.spawn_manager import spawn_initial_animals
            new_animals = spawn_initial_animals(
                game.obstacles,
                game.current_animal_spawns,
                game.items_on_ground + [game.player],
                limit=max_anim,
                spawns_per_marker=anim_per_spawn,
                map_width_px=new_width,
                map_height_px=new_height,
                player=game.player,
                game=game,
                layer=layer
            )
            if not hasattr(game, 'active_animals'):
                game.active_animals = []
            for a in new_animals:
                game.active_animals.append(a)
                game.items_on_ground.append(a)

        if layer == 1:
            spawn_random_vehicles(game, count=getattr(core.data.config, 'MAX_VEH_CHUNK', 6))

    game.zombies.extend(chasing_zombies)
    if hasattr(game, 'active_animals'):
        game.active_animals.extend(chasing_animals)
        game.items_on_ground.extend(chasing_animals)

    if getattr(game.player, 'vehicle', None):
        veh = game.player.vehicle
        if veh not in game.containers: game.containers.append(veh)
        if hasattr(game.map_manager, 'vehicles') and veh not in game.map_manager.vehicles:
            game.map_manager.vehicles.append(veh)
        if veh.rect in game.obstacles: game.obstacles.remove(veh.rect)

    zoom = getattr(game, 'zoom_level', 1.0)
    view_w = int(game.dynamic_w / zoom)
    view_h = int(game.dynamic_h / zoom)
    game.true_camera_x = target.rect.centerx - (view_w / 2)
    game.true_camera_y = target.rect.centery - (view_h / 2)

    if hasattr(game, 'dt_ms'):
        game.dt_ms = 16.0
        game.dt_mult = 1.0

    game._chunk_loading_title = tr('ui', 'Loading')
    game._chunk_loading_bg_type = 'layer' if layer in (2, 3) else 'island'
    game._chunk_load_timer = None
    game.game_state = 'CHUNK_LOADING'
    return True


class PlayerMovement:
    def enter_vehicle(self, vehicle, game):
        if getattr(vehicle, 'driver', None) is not None:
            display_message(tr('msg', "Vehicle is already occupied!"))
            return

        self.vehicle = vehicle
        self.x = vehicle.x 
        self.y = vehicle.y
        self.rect.topleft = (self.x, self.y)
        vehicle.driver = self

        if vehicle.rect in game.obstacles:
            game.obstacles.remove(vehicle.rect)
        
        game.cached_obstacle_sig = None
        display_message(f"{tr('msg', 'Entered')} {vehicle.name}")

    def exit_vehicle(self, game):
        if self.vehicle:
            if self.vehicle.active:
                self.vehicle.toggle_engine(game=game)

            self.vehicle.velocity = [0, 0]
            self.vehicle._last_actual_speed = 0.0
            self.vehicle.driver = None

            if self.vehicle.rect not in game.obstacles:
                game.obstacles.append(self.vehicle.rect)

            game.cached_obstacle_sig = None
            exit_points = [
                (self.vehicle.rect.right + 2, self.vehicle.rect.centery - (self.rect.height / 2)),
                (self.vehicle.rect.left - self.rect.width - 2, self.vehicle.rect.centery - (self.rect.height / 2)),
                (self.vehicle.rect.centerx - (self.rect.width / 2), self.vehicle.rect.bottom + 2),
                (self.vehicle.rect.centerx - (self.rect.width / 2), self.vehicle.rect.top - self.rect.height - 2)
            ]
            
            placed = False
            for px, py in exit_points:
                self.rect.topleft = (int(px), int(py))
                collision = False
                for ob in game.obstacles:
                    if self.rect.colliderect(ob):
                        collision = True
                        break
                        
                if not collision:
                    self.x, self.y = px, py
                    placed = True
                    break
            
            if not placed:
                self.x = self.vehicle.rect.centerx - (self.rect.width / 2)
                self.y = self.vehicle.rect.centery - (self.rect.height / 2)
                self.rect.topleft = (int(self.x), int(self.y))
                
                free_pos = find_free_tile(self.rect, game.obstacles, max_radius=2, initial_pos=(self.x, self.y))
                if free_pos:
                    self.x, self.y = free_pos
                    self.rect.topleft = (int(self.x), int(self.y))
            
            self.vehicle = None
            display_message(tr('msg', "Exited vehicle"))

    def update_position(self, obstacles, zombies, game):
        if self.vehicle:
            if not self.vehicle.is_driveable():
                self.vehicle.velocity = [0, 0]
                self.vehicle._last_actual_speed = 0.0
                return

            current_max_speed = self.vehicle.max_speed
            input_x = 0
            input_y = 0
            
            if self.vehicle.active and (self.vx != 0 or self.vy != 0):
                input_magnitude = math.sqrt(self.vx**2 + self.vy**2)
                if input_magnitude > 0:
                    input_x = (self.vx / input_magnitude)
                    input_y = (self.vy / input_magnitude)

            if input_x != 0 or input_y != 0:
                self.vehicle.velocity[0] += input_x * self.vehicle.acceleration * game.dt_mult
                self.vehicle.velocity[1] += input_y * self.vehicle.acceleration * game.dt_mult
            else:
                speed = self.vehicle.current_speed_val
                if speed > 0:
                    friction_loss = min(speed, self.vehicle.friction * game.dt_mult)
                    scale = (speed - friction_loss) / speed
                    self.vehicle.velocity[0] *= scale
                    self.vehicle.velocity[1] *= scale

            speed = self.vehicle.current_speed_val
            if speed > current_max_speed:
                scale = current_max_speed / speed
                self.vehicle.velocity[0] *= scale
                self.vehicle.velocity[1] *= scale
            
            curr_layer = getattr(game, 'current_layer_index', 1)
            overlapping_zombies = any(
                not getattr(z, 'is_dead', False)
                and getattr(z, 'health', 0) > 0
                and getattr(z, 'layer', 1) == curr_layer
                and self.vehicle.rect.colliderect(z.rect)
                for z in zombies
            )
            speed_mult = 0.35 if overlapping_zombies else 1.0

            move_x = self.vehicle.velocity[0] * speed_mult
            move_y = self.vehicle.velocity[1] * speed_mult

            if self.vehicle.active and speed > 0.1:
                self.vehicle.battery = min(1.0, self.vehicle.battery + 0.0005 * game.dt_mult)

            # move() now performs the single authoritative fuel and tire deduction
            prev_vx_pos, prev_vy_pos = self.vehicle.x, self.vehicle.y
            self.vehicle.move(move_x, move_y, obstacles, game=game)
            vehicle_rect = self.vehicle.rect
            actual_dx = self.vehicle.x - prev_vx_pos
            actual_dy = self.vehicle.y - prev_vy_pos
            impact_speed = math.hypot(actual_dx, actual_dy)
            self.vehicle._last_actual_speed = impact_speed
            current_time = pygame.time.get_ticks()

            from core.update.combat import create_blood_splatter, handle_zombie_death

            for zombie in zombies[:]:
                if getattr(zombie, 'is_dead', False) or getattr(zombie, 'health', 0) <= 0:
                    continue
                if getattr(zombie, 'layer', 1) != curr_layer:
                    continue
                if vehicle_rect.colliderect(zombie.rect):
                    if impact_speed > 0.5 and (current_time - getattr(zombie, 'last_vehicle_hit_time', 0) >= 500):
                        zombie.last_vehicle_hit_time = current_time
                        self.vehicle.damage_motor(1.5)
                        damage_to_zombie = max(2, min(15, int(impact_speed * 3.0)))
                        vel_dir = [actual_dx / impact_speed, actual_dy / impact_speed]
                        create_blood_splatter(game, zombie.rect, damage_to_zombie, vel_dir)

                        if zombie.take_damage(damage_to_zombie, game):
                            handle_zombie_death(game, zombie, game.items_on_ground, game.obstacles, None)
                            display_message(tr('msg', "Roadkill! Zombie splattered."))
                            if hasattr(game, 'zombies_killed'):
                                game.zombies_killed += 1
                            if zombie in game.zombies:
                                try: game.zombies.remove(zombie)
                                except ValueError: pass
                        else:
                            zombie.knockback_velocity = [vel_dir[0] * 10, vel_dir[1] * 10]
                            zombie.knockback_timer = 200
                            zombie.aggro_timer = max(getattr(zombie, 'aggro_timer', 0), 10000)
                            zombie.state = 'chasing'

                        self.vehicle.velocity[0] *= 0.5
                        self.vehicle.velocity[1] *= 0.5

            animals_to_check = getattr(game, 'active_animals', [])
            for animal in list(animals_to_check):
                if getattr(animal, 'is_dead', False) or getattr(animal, 'health', 0) <= 0:
                    continue
                if getattr(animal, 'layer', 1) != curr_layer:
                    continue
                if vehicle_rect.colliderect(animal.rect):
                    if impact_speed > 0.5 and (current_time - getattr(animal, 'last_vehicle_hit_time', 0) >= 500):
                        animal.last_vehicle_hit_time = current_time
                        self.vehicle.damage_motor(1.5)
                        damage_to_animal = max(2, min(8, int(impact_speed * 1.5)))
                        vel_dir = [actual_dx / impact_speed, actual_dy / impact_speed]
                        create_blood_splatter(game, animal.rect, damage_to_animal, vel_dir)

                        if animal.take_damage(damage_to_animal, game, attacker=self):
                            animal.die(game)
                            if animal in game.items_on_ground:
                                game.items_on_ground.remove(animal)
                            if animal in game.active_animals:
                                game.active_animals.remove(animal)
                            display_message(tr('msg', "Roadkill! Animal splattered."))
                        else:
                            animal.knockback_velocity = [vel_dir[0] * 10, vel_dir[1] * 10]
                            animal.knockback_timer = 200

                        self.vehicle.velocity[0] *= 0.5
                        self.vehicle.velocity[1] *= 0.5

            if hasattr(game, 'npcs'):
                npcs_to_check = game.npcs.sprites() if hasattr(game.npcs, 'sprites') else game.npcs
                for npc in list(npcs_to_check):
                    is_lobby_npc = npc.is_in_lobby(game) if hasattr(npc, 'is_in_lobby') else (getattr(npc, 'is_at_lobby', False) or getattr(npc, 'saved', False))
                    if not npc.is_dead and not is_lobby_npc and getattr(npc, 'layer', 1) == curr_layer and vehicle_rect.colliderect(npc.rect):
                        if impact_speed > 0.5 and (current_time - getattr(npc, 'last_vehicle_hit_time', 0) >= 500):
                            npc.last_vehicle_hit_time = current_time
                            self.vehicle.damage_motor(1.5)
                            damage_to_npc = 2
                            is_dead = npc.take_damage(damage_to_npc, game, attacker=self)
                            self.vehicle.velocity[0] *= 0.5
                            self.vehicle.velocity[1] *= 0.5
                            if is_dead:
                                npc.die(game)
                                display_message(f"{tr('msg', 'You ran over')} {npc.name}!")

            self.x = self.vehicle.x
            self.y = self.vehicle.y
            self.rect.topleft = (int(self.x), int(self.y))
            
        else:
            resolve_stuck_in_obstacle(self, obstacles, game)
            
            speed_mult = 1.0

            # 1. STRICT LAYER FILTER: Only check entities on the player's current layer
            curr_layer = getattr(game, 'current_layer_index', 1)
            raw_entities = list(getattr(game, 'active_zombies', zombies)) + list(getattr(game, 'active_npcs', getattr(game, 'npcs', []))) + list(getattr(game, 'active_animals', []))
            entities = []
            friendly_npcs = []
            for e in raw_entities:
                if getattr(e, 'layer', 1) != curr_layer:
                    continue  # Prevents invisible L1/L2 entities from blocking L3!
                entities.append(e)
                if getattr(e, 'is_friendly', False) and not getattr(e, 'is_dead', False):
                    friendly_npcs.append(e)

            initially_inside_fnpc = {
                id(e) for e in friendly_npcs if self.rect.colliderect(e.rect.inflate(-4, -4))
            }

            if not hasattr(self, '_fnpc_push_frames'):
                self._fnpc_push_frames = {}

            nearby_fnpc_ids = {
                id(e) for e in friendly_npcs if self.rect.inflate(8, 8).colliderect(e.rect)
            }
            for fid in list(self._fnpc_push_frames.keys()):
                if fid not in nearby_fnpc_ids:
                    del self._fnpc_push_frames[fid]

            passable_fnpcs = set(initially_inside_fnpc)
            pushed_this_frame = set()

            def _apply_fnpc_push(fnpc):
                fid = id(fnpc)
                if fid in pushed_this_frame:
                    return
                pushed_this_frame.add(fid)

                self._fnpc_push_frames[fid] = self._fnpc_push_frames.get(fid, 0) + 1
                if getattr(fnpc, '_push_blocked', False) or self._fnpc_push_frames[fid] >= 10:
                    passable_fnpcs.add(fid)

                dx = fnpc.rect.centerx - self.rect.centerx
                dy = fnpc.rect.centery - self.rect.centery
                dist = math.hypot(dx, dy)
                if dist > 0.001:
                    nx, ny = dx / dist, dy / dist
                else:
                    v_mag = math.hypot(self.vx, self.vy)
                    if v_mag > 0.001:
                        nx, ny = self.vx / v_mag, self.vy / v_mag
                    else:
                        nx, ny = random.choice([(-1.0, 0.0), (1.0, 0.0), (0.0, -1.0), (0.0, 1.0)])
                push_power = 2.0
                if not hasattr(fnpc, 'knockback_velocity') or isinstance(fnpc.knockback_velocity, tuple):
                    fnpc.knockback_velocity = [0.0, 0.0]
                fnpc.knockback_velocity[0] += nx * push_power
                fnpc.knockback_velocity[1] += ny * push_power
                kb_mag = math.hypot(fnpc.knockback_velocity[0], fnpc.knockback_velocity[1])
                if kb_mag > 3.5:
                    fnpc.knockback_velocity[0] = (fnpc.knockback_velocity[0] / kb_mag) * 3.5
                    fnpc.knockback_velocity[1] = (fnpc.knockback_velocity[1] / kb_mag) * 3.5
                fnpc.knockback_timer = max(getattr(fnpc, 'knockback_timer', 0), 120)

            def check_collision(rect_check):
                indices = rect_check.collidelistall(obstacles)

                for idx in indices:
                    obstacle = obstacles[idx]
                    gx = obstacle.x // TILE_SIZE
                    gy = obstacle.y // TILE_SIZE
                    tile_def = game.map_manager.get_tile_at(gx, gy)
                    if tile_def and 'mask' in tile_def and getattr(self, 'mask', None):
                        offset = (obstacle.x - rect_check.x, obstacle.y - rect_check.y)
                        if self.mask.overlap(tile_def['mask'], offset):
                            return 'tile'
                    else:
                        return 'tile'

                for fnpc in friendly_npcs:
                    fid = id(fnpc)
                    if fid in passable_fnpcs:
                        continue
                    if rect_check.colliderect(fnpc.rect.inflate(-4, -4)):
                        if self.vx != 0 or self.vy != 0:
                            _apply_fnpc_push(fnpc)
                            if fid in passable_fnpcs:
                                continue
                        return 'tile'
                return None

            is_player_moving = (self.vx != 0 or self.vy != 0)
            for entity in entities:
                if not getattr(entity, 'is_dead', False) and self.rect.colliderect(entity.rect):
                    is_fnpc = getattr(entity, 'is_friendly', False)
                    if is_fnpc:
                        if is_player_moving or self.rect.colliderect(entity.rect.inflate(-4, -4)):
                            speed_mult = min(speed_mult, 0.20)
                            _apply_fnpc_push(entity)
                        continue

                    if hasattr(self, 'mask') and hasattr(entity, 'mask') and self.mask and entity.mask:
                        offset = (entity.rect.x - self.rect.x, entity.rect.y - self.rect.y)
                        if not self.mask.overlap(entity.mask, offset):
                            continue

                    speed_mult = min(speed_mult, 0.20) 
                    dx = entity.rect.centerx - self.rect.centerx
                    dy = entity.rect.centery - self.rect.centery
                    dist = math.hypot(dx, dy)
                    push_power = 0.5 
                    if not hasattr(entity, 'knockback_velocity') or isinstance(entity.knockback_velocity, tuple):
                        entity.knockback_velocity = [0.0, 0.0]
                    if dist > 0:
                        entity.knockback_velocity[0] += (dx / dist) * push_power
                        entity.knockback_velocity[1] += (dy / dist) * push_power
                    else:
                        entity.knockback_velocity[0] += random.choice([-1.0, 1.0]) * push_power
                        entity.knockback_velocity[1] += random.choice([-1.0, 1.0]) * push_power
                    entity.knockback_timer = max(getattr(entity, 'knockback_timer', 0), 100)

            # Windows only slow down on surface (Layer 1)
            if curr_layer == 1:
                gx = self.rect.centerx // TILE_SIZE
                gy = self.rect.centery // TILE_SIZE
                if hasattr(game, 'map_manager'):
                    tile_def = game.map_manager.get_tile_at(gx, gy)
                    if tile_def:
                        name = tile_def.get('name', '').lower()
                        if 'window' in name or tile_def.get('is_window'):
                            speed_mult = min(speed_mult, 0.35)

            move_x = self.vx * speed_mult * game.dt_mult
            move_y = self.vy * speed_mult * game.dt_mult

            total_dist = max(abs(move_x), abs(move_y))
            steps = max(1, int(math.ceil(total_dist)))
            step_x = move_x / steps
            step_y = move_y / steps
            max_slide = 6 

            for _ in range(steps):
                # X Axis Movement
                self.x += step_x
                self.rect.x = round(self.x)
                if check_collision(self.rect) == 'tile':
                    resolved = False
                    orig_y = self.rect.y
                    for offset in range(1, max_slide + 1):
                        self.rect.y = orig_y - offset
                        if check_collision(self.rect) != 'tile':
                            self.y -= offset
                            self.rect.y = round(self.y)
                            resolved = True
                            break
                        self.rect.y = orig_y + offset
                        if check_collision(self.rect) != 'tile':
                            self.y += offset
                            self.rect.y = round(self.y)
                            resolved = True
                            break
                    if not resolved:
                        self.rect.y = orig_y
                        self.x -= step_x
                        self.rect.x = round(self.x)

                # Y Axis Movement
                self.y += step_y
                self.rect.y = round(self.y)
                if check_collision(self.rect) == 'tile':
                    resolved = False
                    orig_x = self.rect.x
                    for offset in range(1, max_slide + 1):
                        self.rect.x = orig_x - offset
                        if check_collision(self.rect) != 'tile':
                            self.x -= offset
                            self.rect.x = round(self.x)
                            resolved = True
                            break
                        self.rect.x = orig_x + offset
                        if check_collision(self.rect) != 'tile':
                            self.x += offset
                            self.rect.x = round(self.x)
                            resolved = True
                            break
                    if not resolved:
                        self.rect.x = orig_x
                        self.y -= step_y
                        self.rect.y = round(self.y)

            # Record footstep dots when walking on foot
            from core.systems.utils import add_entity_footstep
            actual_moved = math.hypot(move_x, move_y)
            add_entity_footstep(game, self, actual_moved)

        # --- CHUNK BOUNDARY CLAMP (Manual transition required via 'E') ---
        if not getattr(game, 'is_giant_map', False):
            chunk_width_px = getattr(game, 'map_width_pixels', game.CHUNK_SIZE * TILE_SIZE)
            chunk_height_px = getattr(game, 'map_height_pixels', game.CHUNK_SIZE * TILE_SIZE)

            target = self.vehicle if self.vehicle else self
            target.x = max(0, min(target.x, chunk_width_px - target.rect.width))
            target.y = max(0, min(target.y, chunk_height_px - target.rect.height))
            target.rect.topleft = (int(target.x), int(target.y))
            if self.vehicle:
                self.x = self.vehicle.x
                self.y = self.vehicle.y
                self.rect.topleft = (int(self.x), int(self.y))