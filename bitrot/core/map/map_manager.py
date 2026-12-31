# core/map/map_manager.py

import os
import re
import csv
import pygame
import random
import time
import threading
import core.data.config
from core.data.config import *
from core.messages import display_message
from core.entities.item.item import Item
from core.placement import find_free_tile
from core.data.localization import tr
from core.entities.animal.animal import Animal

class MapManager:
    def __init__(self, game, map_folder=f"{os.path.join(BASE_DIR, 'data.rot', 'lib', 'map')}"):
        
        self.game = game
        self.map_folder = map_folder
        self.current_map_filename = 'map_L1_world_map.csv' 
        self.map_files = self._discover_maps()
        self.shaking_tiles = {}
        self.tile_hit_timers = {}
        
        # [NEW] Chunk Caching System
        self.chunk_surfaces = {} 
        self.CHUNK_SIZE = CHUNK_SIZE if 'CHUNK_SIZE' in globals() else 32

        self.RENDER_CHUNK_TILES = 16

        # [NEW] Performance: Chunk Generation Throttling
        self.chunks_generated_this_frame = 0
        self.MAX_CHUNKS_PER_FRAME = 4  # Throttling limit per frame
        self._discover_lock = threading.Lock()

        if not hasattr(self.game, 'vehicles'):
            self.game.vehicles = []

    def refresh_maps(self):
        """Re-scans the map folder and updates the map_files list."""
        print("Refreshing map file list...")
        lock = getattr(self, '_discover_lock', None)
        if lock:
            with lock:
                self.map_files = self._discover_maps()
        else:
            self.map_files = self._discover_maps()
        print(f"Found {len(self.map_files)} map files.")

    def _discover_maps(self):
        maps = {}
        # Regex for single world map
        pattern_world = re.compile(r'map_L(\d+)_world_map\.csv')
        # Regex for separated chunks
        pattern_chunk = re.compile(r'map_L(\d+)_(\d+)_(\d+)_map\.csv')

        if not os.path.exists(self.map_folder):
            print(f"Warning: Map folder '{self.map_folder}' does not exist.")
            return maps

        for filename in os.listdir(self.map_folder):
            match_world = pattern_world.match(filename)
            match_chunk = pattern_chunk.match(filename)
            
            if match_chunk:
                try:
                    layer = int(match_chunk.group(1))
                    maps[filename] = {
                        'filename': filename,
                        'layer': layer,
                        'gx': int(match_chunk.group(2)),
                        'gy': int(match_chunk.group(3)),
                        'position': 0,
                    }
                except ValueError:
                    print(f"Warning: Could not parse chunk map filename {filename}")
            elif match_world:
                try:
                    layer = int(match_world.group(1))
                    maps[filename] = {
                        'filename': filename,
                        'layer': layer,
                        'position': 0,
                    }
                except ValueError:
                    print(f"Warning: Could not parse world map filename {filename}")
        return maps

    def get_current_map_connections(self):
        return None

    def transition(self, direction):
        return None

    # [NEW] Chunk Caching Methods
    def clear_cache(self):
        """Clears all cached chunk surfaces."""
        self.chunk_surfaces.clear()

    def reset_frame_metrics(self):
        """Called by Game loop every frame to reset generation limits."""
        self.chunks_generated_this_frame = 0

    def update_chunks(self, player_center_pos):
        pass

    def unload_far_chunks(self, center_cx, center_cy, keep_radius):
        """Unloads chunks outside the keep_radius to free memory."""
        keys_to_remove = []
        for key in self.chunk_surfaces:
            l, cx, cy, mode = key
            if abs(cx - center_cx) > keep_radius or abs(cy - center_cy) > keep_radius:
                keys_to_remove.append(key)
        
        for k in keys_to_remove:
            del self.chunk_surfaces[k]

    def invalidate_chunk(self, grid_x, grid_y, layer_idx=None):
        """Removes the cached surface for the chunk containing (grid_x, grid_y) so it redraws next frame."""
        if layer_idx is None: 
            layer_idx = self.game.current_layer_index
            
        r_tiles = getattr(self, 'RENDER_CHUNK_TILES', 16)
        cx = grid_x // r_tiles
        cy = grid_y // r_tiles
        
        # Identify keys to remove (matching layer and render sub-chunk coordinates)
        keys_to_remove = [k for k in self.chunk_surfaces if k[0] == layer_idx and k[1] == cx and k[2] == cy]
        
        for k in keys_to_remove:
            del self.chunk_surfaces[k]

        if hasattr(self.game, '_minimap_dirty_rev'):
            self.game._minimap_dirty_rev += 1
        else:
            self.game._minimap_dirty_rev = 1

    def _get_adjacent_bg(self, grid, x, y):
        """Helper to find the adjacent solid terrain to fill transparent gaps in live chunks."""
        h = len(grid)
        current_tile = grid[y][x] if 0 <= y < h and 0 <= x < len(grid[y]) else ''
        own_prefix = ''
        for p in ('dirty_', 'beach_sand_', 'sand_', 'asphalt_'):
            if current_tile.startswith(p):
                own_prefix = p
                break

        preferred_dirs = []
        if '_top_' in current_tile:
            preferred_dirs.append((0, -1))
        if '_bottom_' in current_tile:
            preferred_dirs.append((0, 1))
        if '_right_' in current_tile:
            preferred_dirs.extend([(-1, 0), (1, 0)])
        if '_left_' in current_tile:
            preferred_dirs.extend([(1, 0), (-1, 0)])

        all_dirs = preferred_dirs + [
            d for d in [(0, -1), (0, 1), (-1, 0), (1, 0), (-1, -1), (1, 1), (-1, 1), (1, -1)]
            if d not in preferred_dirs
        ]

        def _is_transparent_overlay(tile):
            return bool(tile) and (
                (tile.startswith('dirty_') and tile != 'dirty_01') or
                (tile.startswith('beach_sand_') and tile != 'beach_sand_01') or
                (tile.startswith('sand_') and tile != 'sand_01') or
                (tile.startswith('asphalt_') and tile != 'asphalt_01') or
                tile == 'farm_soil'
            )

        # Pass 1: Prefer adjacent solid terrain from a different terrain family
        for dx, dy in all_dirs:
            nx, ny = x + dx, y + dy
            if 0 <= ny < h:
                row = grid[ny]
                if 0 <= nx < len(row):
                    neighbor = row[nx]
                    if not neighbor or neighbor == ' ' or _is_transparent_overlay(neighbor):
                        continue
                    if own_prefix and neighbor.startswith(own_prefix):
                        continue
                    if own_prefix in ('sand_', 'beach_sand_') and (neighbor.startswith('sand_') or neighbor.startswith('beach_sand_')):
                        continue
                    return neighbor

        # Pass 2: Allow sand/beach_sand cross-transition if no other solid neighbor exists
        if own_prefix in ('sand_', 'beach_sand_'):
            for dx, dy in all_dirs:
                nx, ny = x + dx, y + dy
                if 0 <= ny < h:
                    row = grid[ny]
                    if 0 <= nx < len(row):
                        neighbor = row[nx]
                        if not neighbor or neighbor == ' ' or _is_transparent_overlay(neighbor):
                            continue
                        if not neighbor.startswith(own_prefix):
                            return neighbor

        return 'dirty_01' if getattr(self.game, 'current_layer_index', 1) in (2, 3) else 'bg_grass'

    def get_chunk_surface(self, cx, cy, layer_idx, layer_type='world'):
        """
        Returns a cached surface for a specific chunk. 
        layer_type: 'world' (Ground + Base objects) or 'roof'
        """
        key = (layer_idx, cx, cy, layer_type)
        if key in self.chunk_surfaces:
            return self.chunk_surfaces[key]

        # [NEW] Throttling: If we generated too many chunks this frame, postpone this one.
        if self.chunks_generated_this_frame >= self.MAX_CHUNKS_PER_FRAME:
            return None

        self.chunks_generated_this_frame += 1

        # Calculate dimensions
        r_tiles = getattr(self, 'RENDER_CHUNK_TILES', 16)
        pixel_size = r_tiles * TILE_SIZE
        if layer_type == 'world':
            surface = pygame.Surface((pixel_size, pixel_size)).convert()
            surface.fill(PANEL_COLOR)
        else:
            surface = pygame.Surface((pixel_size, pixel_size), pygame.SRCALPHA)
        
        min_x = cx * r_tiles
        min_y = cy * r_tiles
        max_x = min_x + r_tiles
        max_y = min_y + r_tiles

        # Determine data sources
        ground_data = None
        base_data = None
        roof_data = None
        light_data = None

        # If requesting the currently active layer, use the direct references for speed
        if layer_idx == self.game.current_layer_index:
            ground_data = getattr(self.game, 'ground_data', None)
            base_data = getattr(self.game, 'map_data', None)
            roof_data = getattr(self.game, 'roof_data', None)
            light_data = getattr(self.game, 'light_data', None)
        else:
            # Otherwise fetch from storage
            if hasattr(self.game, 'all_ground_layers'):
                ground_data = self.game.all_ground_layers.get(layer_idx)
            if hasattr(self.game, 'all_map_layers'):
                base_data = self.game.all_map_layers.get(layer_idx)
            if hasattr(self.game, 'all_roof_layers'):
                roof_data = self.game.all_roof_layers.get(layer_idx)
            if hasattr(self.game, 'all_light_layers'):
                light_data = self.game.all_light_layers.get(layer_idx)

        tm = self.game.tile_manager

        # Render Tiles to Surface
        if layer_type == 'world':
            map_h = len(base_data) if base_data else (len(ground_data) if ground_data else 0)
            map_w = len(base_data[0]) if (base_data and map_h > 0) else (len(ground_data[0]) if (ground_data and map_h > 0) else 0)
            y_start = max(0, min_y)
            y_end = min(max_y, map_h)
            x_start = max(0, min_x)
            x_end = min(max_x, map_w)

            fallback_key = 'dirty_01' if layer_idx in (2, 3) else 'bg_grass'
            fallback_img = tm.definitions[fallback_key]['image'] if fallback_key in tm.definitions else None

            for y in range(y_start, y_end):
                row_ground = ground_data[y] if ground_data and y < len(ground_data) else None
                row_base = base_data[y] if base_data and y < len(base_data) else None
                row_light = light_data[y] if light_data and y < len(light_data) else None
                py = (y - min_y) * TILE_SIZE

                for x in range(x_start, x_end):
                    px = (x - min_x) * TILE_SIZE

                    # 1. Ground Layer
                    if row_ground and x < len(row_ground):
                        char = row_ground[x]
                        if char and char != ' ':
                            is_overlay = (
                                (char.startswith('dirty_') and char != 'dirty_01') or
                                (char.startswith('sand_') and char != 'sand_01') or
                                (char.startswith('beach_sand_') and char != 'beach_sand_01') or
                                (char.startswith('asphalt_') and char != 'asphalt_01') or
                                (char == 'farm_soil')
                            )
                            if is_overlay:
                                bg_tile = self._get_adjacent_bg(ground_data, x, y)
                                if bg_tile in tm.definitions:
                                    surface.blit(tm.definitions[bg_tile]['image'], (px, py))

                            defn = tm.definitions.get(char)
                            if defn:
                                surface.blit(defn['image'], (px, py))
                            elif fallback_img:
                                surface.blit(fallback_img, (px, py))
                        elif fallback_img:
                            surface.blit(fallback_img, (px, py))
                    elif fallback_img:
                        surface.blit(fallback_img, (px, py))

                    # 2. Base Layer (Walls, Objects)
                    if row_base and x < len(row_base):
                        b_char = row_base[x]
                        if b_char and b_char != ' ':
                            defn = tm.definitions.get(b_char)
                            if defn:
                                surface.blit(defn['image'], (px, py))

                    # 3. Light Layer
                    if row_light and x < len(row_light):
                        l_char = row_light[x]
                        if l_char and l_char != ' ':
                            defn = tm.definitions.get(l_char)
                            if defn:
                                surface.blit(defn['image'], (px, py))

        elif layer_type == 'roof':
            if roof_data:
                y_start = max(0, min_y)
                y_end = min(max_y, len(roof_data))
                
                for y in range(y_start, y_end):
                    row_data = roof_data[y]
                    row_len = len(row_data)

                    x_start = max(0, min_x)
                    x_end = min(max_x, row_len)

                    for x in range(x_start, x_end):
                        char = row_data[x]
                        if char and char != ' ':
                            defn = tm.definitions.get(char)
                            if defn:
                                surface.blit(defn['image'], ((x - min_x) * TILE_SIZE, (y - min_y) * TILE_SIZE))

        if layer_type != 'world':
            surface = surface.convert_alpha()
        self.chunk_surfaces[key] = surface
        return surface

    def get_vehicle_at(self, grid_x, grid_y):
        """
        Finds a dynamic vehicle object located at the given grid coordinates.
        Used by handle_right_click in mouse.py.
        """
        for vehicle in self.game.vehicles:
            veh_grid_x = int(vehicle.x // TILE_SIZE)
            veh_grid_y = int(vehicle.y // TILE_SIZE)
            tile_rect = pygame.Rect(grid_x * TILE_SIZE, grid_y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            if vehicle.rect.colliderect(tile_rect):
                return vehicle
        return None

    def get_tile_at(self, grid_x, grid_y):
        """Gets the tile definition at a specific grid coordinate."""
        if self.game.map_data and 0 <= grid_y < len(self.game.map_data) and 0 <= grid_x < len(self.game.map_data[0]):
            char = self.game.map_data[grid_y][grid_x]
            if char in self.game.tile_manager.definitions:
                return self.game.tile_manager.definitions[char]
            if hasattr(self.game, 'ground_data') and self.game.ground_data:
                if 0 <= grid_y < len(self.game.ground_data) and 0 <= grid_x < len(self.game.ground_data[0]):
                    g_char = self.game.ground_data[grid_y][grid_x]
                    if g_char in self.game.tile_manager.definitions:
                        return self.game.tile_manager.definitions[g_char]
        return None

    def save_map_to_file(self, save_dir):
        """Saves the current state of map layers to CSV files in the save directory."""
        if not os.path.exists(save_dir):
            os.makedirs(save_dir, exist_ok=True)
        
        def write_layer(layout, filename):
            if not layout:
                return
            path = os.path.join(save_dir, filename)
            try:
                with open(path, 'w', newline='') as f:
                    writer = csv.writer(f)
                    writer.writerows(layout)
                print(f"Saved map layer to {path}")
            except Exception as e:
                print(f"Error saving map layer {filename}: {e}")

        # Synchronize active runtime layers into storage before writing
        curr_l = getattr(self.game, 'current_layer_index', 1)
        if hasattr(self.game, 'map_data') and self.game.map_data:
            self.game.all_map_layers[curr_l] = self.game.map_data
        if hasattr(self.game, 'ground_data') and self.game.ground_data:
            self.game.all_ground_layers[curr_l] = self.game.ground_data
        if hasattr(self.game, 'spawn_data') and self.game.spawn_data:
            self.game.all_spawn_layers[curr_l] = self.game.spawn_data
        if hasattr(self.game, 'roof_data') and self.game.roof_data:
            self.game.all_roof_layers[curr_l] = self.game.roof_data
        if hasattr(self.game, 'light_data') and self.game.light_data:
            self.game.all_light_layers[curr_l] = self.game.light_data

        # Extract base prefix to save using chunk nomenclature
        current_name = self.current_map_filename
        chunk_match = re.match(r'map_L\d+_(\d+)_(\d+)_map\.csv', current_name)

        if hasattr(self.game, 'all_map_layers'):
            for layer_idx, layout in self.game.all_map_layers.items():
                if chunk_match:
                    gx, gy = chunk_match.groups()
                    filename = f'map_L{layer_idx}_{gx}_{gy}_map.csv'
                else:
                    filename = f'map_L{layer_idx}_world_map.csv'
                write_layer(layout, filename)

        if hasattr(self.game, 'all_ground_layers'):
            for layer_idx, layout in self.game.all_ground_layers.items():
                if chunk_match:
                    gx, gy = chunk_match.groups()
                    filename = f'map_L{layer_idx}_{gx}_{gy}_ground.csv'
                else:
                    filename = f'map_L{layer_idx}_world_ground.csv'
                write_layer(layout, filename)
        
        if hasattr(self.game, 'all_spawn_layers'):
            for layer_idx, layout in self.game.all_spawn_layers.items():
                if chunk_match:
                    gx, gy = chunk_match.groups()
                    filename = f'map_L{layer_idx}_{gx}_{gy}_spawn.csv'
                else:
                    filename = f'map_L{layer_idx}_world_spawn.csv'
                write_layer(layout, filename)

        if hasattr(self.game, 'all_roof_layers'):
            for layer_idx, layout in self.game.all_roof_layers.items():
                if chunk_match:
                    gx, gy = chunk_match.groups()
                    filename = f'map_L{layer_idx}_{gx}_{gy}_roof.csv'
                else:
                    filename = f'map_L{layer_idx}_world_roof.csv'
                write_layer(layout, filename)

        if hasattr(self.game, 'all_light_layers'):
            for layer_idx, layout in self.game.all_light_layers.items():
                if chunk_match:
                    gx, gy = chunk_match.groups()
                    filename = f'map_L{layer_idx}_{gx}_{gy}_light.csv'
                else:
                    filename = f'map_L{layer_idx}_world_light.csv'
                write_layer(layout, filename)

    def toggle_door_state(self, grid_x, grid_y):
        """Toggles a 'statable' tile (like a door) between its states."""
        
        if self.get_barricade(grid_x, grid_y):
            display_message(tr('msg', "Door is barricaded!"))
            return

        if not self.game.map_data: return

        current_char = self.game.map_data[grid_y][grid_x]
        current_def = self.game.tile_manager.definitions.get(current_char)

        if not current_def or not current_def.get('is_statable'):
            return

        if 'barricate' in current_char or 'barricad' in current_char:
            return

        current_state = current_def.get('state')
        new_state = "open" if current_state == "close" else "close"

        tile_rect = pygame.Rect(grid_x * TILE_SIZE, grid_y * TILE_SIZE, TILE_SIZE, TILE_SIZE)

        tile_rect = pygame.Rect(grid_x * TILE_SIZE, grid_y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
        door_cx = tile_rect.centerx
        door_cy = tile_rect.centery

        if new_state == "close":
            # Collect all active entities on this layer
            entities_to_check = []
            if getattr(self.game, 'player', None) and not getattr(self.game.player, 'is_dead', False):
                entities_to_check.append(self.game.player)
            for z in getattr(self.game, 'zombies', []):
                if not getattr(z, 'is_dead', False) and getattr(z, 'health', 0) > 0:
                    entities_to_check.append(z)
            for n in getattr(self.game, 'npcs', []):
                if not getattr(n, 'is_dead', False) and getattr(n, 'health', 0) > 0:
                    entities_to_check.append(n)
            for a in getattr(self.game, 'active_animals', []):
                if not getattr(a, 'is_dead', False) and getattr(a, 'health', 0) > 0:
                    entities_to_check.append(a)
            for it in getattr(self.game, 'items_on_ground', []):
                if isinstance(it, Animal) and not getattr(it, 'is_dead', False) and getattr(it, 'health', 0) > 0:
                    if it not in entities_to_check:
                        entities_to_check.append(it)
            

            entities_in_door = []
            five_pct = TILE_SIZE * 0.05  # 5% threshold

            for entity in entities_to_check:
                if entity.rect.colliderect(tile_rect):
                    overlap = entity.rect.clip(tile_rect)
                    if overlap.width >= five_pct and overlap.height >= five_pct:
                        entities_in_door.append(entity)

            if entities_in_door:
                # 1. Avoid closing if any entity is in the middle of the door
                middle_threshold = TILE_SIZE * 0.18
                for entity in entities_in_door:
                    dx = abs(entity.rect.centerx - door_cx)
                    dy = abs(entity.rect.centery - door_cy)
                    if dx <= middle_threshold and dy <= middle_threshold:
                        if entity == getattr(self.game, 'player', None):
                            display_message(tr('msg', "Player is in the doorway, cannot close."))
                        else:
                            display_message(tr('msg', "Doorway is blocked, cannot close."))
                        return

                # 2. Relocate entities to the tile where they are predominantly located
                def is_tile_walkable(tx, ty):
                    if not (0 <= ty < len(self.game.map_data) and 0 <= tx < len(self.game.map_data[0])):
                        return False
                    t_def = self.get_tile_at(tx, ty)
                    if t_def and t_def.get('is_obstacle', False):
                        return False
                    t_rect = pygame.Rect(tx * TILE_SIZE, ty * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                    if any(t_rect.colliderect(ob) for ob in self.game.obstacles):
                        return False
                    return True

                for entity in entities_in_door:
                    ex = entity.rect.centerx
                    ey = entity.rect.centery
                    dx = ex - door_cx
                    dy = ey - door_cy

                    # Identify preferred target tile based on displacement axis
                    target_candidates = []
                    if abs(dx) >= abs(dy):
                        primary = (grid_x - 1, grid_y) if dx < 0 else (grid_x + 1, grid_y)
                        secondary = (grid_x, grid_y - 1) if dy < 0 else (grid_x, grid_y + 1)
                        target_candidates = [primary, secondary]
                    else:
                        primary = (grid_x, grid_y - 1) if dy < 0 else (grid_x, grid_y + 1)
                        secondary = (grid_x - 1, grid_y) if dx < 0 else (grid_x + 1, grid_y)
                        target_candidates = [primary, secondary]

                    # Append remaining directions as fallback
                    for cand_dir in [(grid_x + 1, grid_y), (grid_x - 1, grid_y), (grid_x, grid_y + 1), (grid_x, grid_y - 1)]:
                        if cand_dir not in target_candidates:
                            target_candidates.append(cand_dir)

                    pushed = False
                    for tgx, tgy in target_candidates:
                        if is_tile_walkable(tgx, tgy):
                            target_rect = pygame.Rect(tgx * TILE_SIZE, tgy * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                            entity.rect.center = target_rect.center
                            if hasattr(entity, 'x'): entity.x = float(entity.rect.x)
                            if hasattr(entity, 'y'): entity.y = float(entity.rect.y)
                            if hasattr(entity, 'vx'): entity.vx = 0
                            if hasattr(entity, 'vy'): entity.vy = 0
                            pushed = True
                            break

                    if not pushed:
                        display_message(tr('msg', "Doorway is blocked, cannot close."))
                        return
        
        base_name = current_char.replace("_open", "").replace("_close", "")
        new_char = f"{base_name}_{new_state}"

        if new_char in self.game.tile_manager.definitions:
            new_def = self.game.tile_manager.definitions[new_char]
            
            self._replace_tile(grid_x, grid_y, current_char, new_char)
            
            if new_def.get('sound_src'):
                self.game.sound_manager.play_sound(
                    new_def['sound_src'],
                    subdir='map',
                    game=self.game,
                    source_pos=tile_rect.center,
                    base_volume=0.4,
                    pitch_variance=0.15,
                    is_critical=True
                )

        else:
            print(f"Warning: Could not find matching door state '{new_char}'")
    

    def draw_tile_health_bars(self, surface, offset_x, offset_y):
        if not self.tile_hit_timers:
            return

        coords = list(self.tile_hit_timers.keys())
        map_name = self.current_map_filename

        bar_w = int(TILE_SIZE * 0.75)
        bar_h = 3
        bar_x_offset = (TILE_SIZE - bar_w) // 2

        for pos in coords:
            grid_x, grid_y = pos
            barricade = self.get_barricade(grid_x, grid_y)
            
            draw_x = grid_x * TILE_SIZE + offset_x + bar_x_offset
            draw_y = grid_y * TILE_SIZE + offset_y - 5

            bg_bar_rect = pygame.Rect(draw_x, draw_y, bar_w, bar_h)

            # --- FIX: Clean Game-Standard UI design (No outlines) ---
            if barricade:
                pygame.draw.rect(surface, DARK_GRAY, bg_bar_rect)
                pct = max(0.0, min(1.0, barricade['health'] / barricade['max_health']))
                fill_w = int(pct * bar_w)
                if fill_w > 0:
                    bar_rect = pygame.Rect(draw_x, draw_y, fill_w, bar_h)
                    pygame.draw.rect(surface, YELLOW, bar_rect)

            elif map_name in self.game.map_states and 'tile_health' in self.game.map_states[map_name]:
                if pos in self.game.map_states[map_name]['tile_health']:
                    current_hp = self.game.map_states[map_name]['tile_health'][pos]
                    char = self.game.map_data[grid_y][grid_x]
                    defn = self.game.tile_manager.definitions.get(char)
                    
                    base_name = char.replace("_open", "").replace("_close", "").replace("_broke", "")
                    close_def = self.game.tile_manager.definitions.get(f"{base_name}_close")
                    max_hp = (defn.get('health_max') if defn and defn.get('health_max') else 
                              (close_def.get('health_max', 100) if close_def else 100))

                    pygame.draw.rect(surface, DARK_GRAY, bg_bar_rect)
                    pct = max(0.0, min(1.0, current_hp / max_hp))
                    bar_color = GREEN if pct > 0.5 else (YELLOW if pct > 0.25 else RED)
                    fill_w = int(pct * bar_w)
                    if fill_w > 0:
                        bar_rect = pygame.Rect(draw_x, draw_y, fill_w, bar_h)
                        pygame.draw.rect(surface, bar_color, bar_rect)

            self.tile_hit_timers[pos] -= 1
            if self.tile_hit_timers[pos] <= 0:
                del self.tile_hit_timers[pos]


    def get_crop(self, grid_x, grid_y):
        map_name = self.current_map_filename
        if map_name in self.game.map_states and 'farm_crops' in self.game.map_states[map_name]:
            return self.game.map_states[map_name]['farm_crops'].get((grid_x, grid_y))
        return None
    
    def fertilize_crop(self, grid_x, grid_y, boost_pct=0.15):
        crop = self.get_crop(grid_x, grid_y)
        if not crop or crop.get('remaining_hours', 0) <= 0:
            return False

        tot_h = crop.get('total_hours', 1.0)
        boost_hours = tot_h * boost_pct
        crop['remaining_hours'] = max(0.0, crop['remaining_hours'] - boost_hours)

        # If time reached 0, convert to harvest tile immediately
        if crop['remaining_hours'] <= 0:
            harvest_char = crop['harvest_tile']
            if 0 <= grid_y < len(self.game.map_data) and 0 <= grid_x < len(self.game.map_data[0]):
                cur_char = self.game.map_data[grid_y][grid_x]
                self._replace_tile(grid_x, grid_y, cur_char, harvest_char)
        return True

    def create_farm_soil(self, grid_x, grid_y):
        if not self.game.ground_data or not (0 <= grid_y < len(self.game.ground_data) and 0 <= grid_x < len(self.game.ground_data[0])):
            return False

        curr_layer = getattr(self.game, 'current_layer_index', 1)
        self.game.ground_data[grid_y][grid_x] = 'farm_soil'
        if hasattr(self.game, 'all_ground_layers') and curr_layer in self.game.all_ground_layers:
            layer_g = self.game.all_ground_layers[curr_layer]
            if 0 <= grid_y < len(layer_g) and 0 <= grid_x < len(layer_g[0]):
                layer_g[grid_y][grid_x] = 'farm_soil'

        self.invalidate_chunk(grid_x, grid_y)
        return True

    def plant_seed(self, grid_x, grid_y, seed_item):
        h_data = getattr(seed_item, 'harvest', None)
        if not h_data:
            tmpl = ITEM_TEMPLATES.get(getattr(seed_item, 'name', ''))
            if tmpl:
                h_data = tmpl.get('harvest')

        if not h_data or 'maptile_plant' not in h_data:
            return False

        plant_char = h_data.get('maptile_plant', 'farm_plant_carrot_01')
        harvest_char = h_data.get('maptile_harvest', 'farm_harvest_carrot_01')
        growth_hours = float(h_data.get('time_hours', 1.0))
        target_item = h_data.get('item', 'Carrot')
        min_qty = int(h_data.get('min', 1))
        max_qty = int(h_data.get('max', 3))

        map_name = self.current_map_filename
        self.game.map_states.setdefault(map_name, {})
        self.game.map_states[map_name].setdefault('farm_crops', {})

        self.game.map_states[map_name]['farm_crops'][(grid_x, grid_y)] = {
            'plant_tile': plant_char,
            'harvest_tile': harvest_char,
            'item': target_item,
            'min': min_qty,
            'max': max_qty,
            'total_hours': growth_hours,
            'remaining_hours': growth_hours,
            'layer': self.game.current_layer_index
        }

        # Place the plant tile on the map's base layer
        old_char = self.game.map_data[grid_y][grid_x]
        self._replace_tile(grid_x, grid_y, old_char, plant_char)
        return True

    def update_crops(self, elapsed_game_hours):
        """Advances crop growth based on in-game time and switches tile to harvest when ready."""
        map_name = self.current_map_filename
        if map_name not in self.game.map_states or 'farm_crops' not in self.game.map_states[map_name]:
            return

        crops = self.game.map_states[map_name]['farm_crops']
        from core.systems.utils import is_lobby_protected_tile
        if is_lobby_protected_tile(self.game, grid_x, grid_y):
            return False

        curr_layer = getattr(self.game, 'current_layer_index', 1)

        for (gx, gy), crop in list(crops.items()):
            if crop.get('layer', 1) != curr_layer:
                continue

            if crop['remaining_hours'] > 0:
                crop['remaining_hours'] = max(0.0, crop['remaining_hours'] - elapsed_game_hours)
                if crop['remaining_hours'] <= 0:
                    # Switch tile to harvest tile
                    harvest_char = crop['harvest_tile']
                    if 0 <= gy < len(self.game.map_data) and 0 <= gx < len(self.game.map_data[0]):
                        cur_char = self.game.map_data[gy][gx]
                        self._replace_tile(gx, gy, cur_char, harvest_char)

    def harvest_crop(self, grid_x, grid_y, player=None):
        crop = self.get_crop(grid_x, grid_y)
        if not crop:
            return False

        target_item_name = crop.get('item', 'Carrot')
        min_q = crop.get('min', 1)
        max_q = crop.get('max', 3)

        # Farming skill bonus: higher lucky / farming yield extra crops
        lucky_mod = 1.0
        if player and hasattr(player, 'progression'):
            lucky_lvl = player.progression.get_lucky(player)
            lucky_mod += (lucky_lvl * 0.05)

        base_qty = random.randint(min_q, max_q)
        total_qty = max(1, int(round(base_qty * lucky_mod)))

        # Deliver to inventory or drop at feet
        created = 0
        target_inv = player.inventory if player else self.game.player.inventory

        for _ in range(total_qty):
            new_it = Item.create_from_name(target_item_name)
            if new_it:
                if len(target_inv) < self.game.player.get_total_inventory_slots():
                    target_inv.append(new_it)
                    if hasattr(self.game.player, 'stack_item_in_inventory'):
                        self.game.player.stack_item_in_inventory(new_it)
                    created += 1
                else:
                    new_it.rect.center = self.game.player.rect.center
                    new_it.x, new_it.y = new_it.rect.topleft
                    new_it.layer = getattr(self.game, 'current_layer_index', 1)
                    new_it.map_filename = self.current_map_filename
                    self.game.items_on_ground.append(new_it)
                    created += 1

        # Award farming experience
        if player and hasattr(player, 'progression'):
            xp_amt = player.progression.award_action_xp(player, 'farming', 'harvest', fallback=2.0)
        else:
            xp_amt = 2.0

        display_message(f"{tr('ui', 'Harvested')} {created}x {tr('item', target_item_name)}! (+{xp_amt:.1f} XP Farming)")
        if hasattr(self.game, 'sound_manager'):
            self.game.sound_manager.play_sound('grab.ogg', subdir='items', game=self.game, is_critical=True)

        # Remove crop from state and clear the tile back to ' '
        map_name = self.current_map_filename
        self.game.map_states[map_name]['farm_crops'].pop((grid_x, grid_y), None)

        if 0 <= grid_y < len(self.game.map_data) and 0 <= grid_x < len(self.game.map_data[0]):
            cur_char = self.game.map_data[grid_y][grid_x]
            self._replace_tile(grid_x, grid_y, cur_char, ' ')

        return True


    def is_tile_destructible(self, grid_x, grid_y):
        """Checks if a tile can receive damage (has a barricade, destructible tag, or door/window)."""
        if not self.game.map_data or not (0 <= grid_y < len(self.game.map_data) and 0 <= grid_x < len(self.game.map_data[0])):
            return False
        from core.systems.utils import is_lobby_protected_tile, is_boat_teleport_tile, is_lobby_destructible_garden_tile
        if is_lobby_protected_tile(self.game, grid_x, grid_y) and not is_lobby_destructible_garden_tile(self.game, grid_x, grid_y):
            return False
        if is_boat_teleport_tile(self.game, grid_x, grid_y):
            return False
        if self.get_barricade(grid_x, grid_y):
            return True
        char = self.game.map_data[grid_y][grid_x]
        char_low = str(char).lower()
        if 'garden_grass' in char_low or 'garden_tall_grass' in char_low or 'garden_stone' in char_low:
            return True
        tile_def = self.game.tile_manager.definitions.get(char)
        if not tile_def:
            return False
        if tile_def.get('destructible'):
            return True
        if '_open' in char or '_close' in char or 'door' in char.lower() or 'window' in char.lower():
            base_name = char.replace("_open", "").replace("_close", "").replace("_broke", "")
            if f"{base_name}_broke" in self.game.tile_manager.definitions:
                return True
        return False

    def get_barricade(self, grid_x, grid_y):
        map_name = self.current_map_filename
        if map_name in self.game.map_states and 'barricades' in self.game.map_states[map_name]:
            return self.game.map_states[map_name]['barricades'].get((grid_x, grid_y))
        return None

    def add_barricade(self, grid_x, grid_y, item):
        from core.systems.utils import is_lobby_protected_tile
        if is_lobby_protected_tile(self.game, grid_x, grid_y):
            return

        map_name = self.current_map_filename
        if map_name not in self.game.map_states:
            self.game.map_states[map_name] = {}
        if 'barricades' not in self.game.map_states[map_name]:
            self.game.map_states[map_name]['barricades'] = {}

        max_hp = getattr(item, 'barricade_health', 30) or 30
        sprite_img = getattr(item, 'image', None)
        if not sprite_img:
            item_def = Item.create_from_name(item.name)
            if item_def and item_def.image:
                sprite_img = item_def.image

        self.game.map_states[map_name]['barricades'][(grid_x, grid_y)] = {
            'item': item,
            'item_name': item.name,
            'health': max_hp,
            'max_health': max_hp,
            'remove_items': getattr(item, 'remove_items', ['Crowbar', 'Hammer']),
            'remove_time': getattr(item, 'remove_time', 1.5),
            'sprite': sprite_img
        }

        tile_rect = pygame.Rect(grid_x * TILE_SIZE, grid_y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
        if tile_rect not in self.game.obstacles:
            self.game.obstacles.append(tile_rect)

        self.game.cached_obstacle_sig = None
        self.invalidate_chunk(grid_x, grid_y)

    def remove_barricade(self, grid_x, grid_y):
        map_name = self.current_map_filename
        if map_name in self.game.map_states and 'barricades' in self.game.map_states[map_name]:
            b_data = self.game.map_states[map_name]['barricades'].pop((grid_x, grid_y), None)
            
            tile_rect = pygame.Rect(grid_x * TILE_SIZE, grid_y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            char = self.game.map_data[grid_y][grid_x]
            tile_def = self.game.tile_manager.definitions.get(char)
            
            is_obstacle = tile_def and tile_def.get('is_obstacle', False)
            if not is_obstacle and tile_rect in self.game.obstacles:
                self.game.obstacles.remove(tile_rect)
            elif is_obstacle and tile_rect not in self.game.obstacles:
                self.game.obstacles.append(tile_rect)

            self.game.cached_obstacle_sig = None
            self.invalidate_chunk(grid_x, grid_y)
            return b_data
        return None

    def hit_tile(self, grid_x, grid_y, damage, weapon=None, is_projectile=False, attacker=None):
        
            
        if not self.game.map_data or not (0 <= grid_y < len(self.game.map_data) and 0 <= grid_x < len(self.game.map_data[0])):
            return False

        from core.systems.utils import is_lobby_protected_tile, is_boat_teleport_tile, is_lobby_destructible_garden_tile
        if is_lobby_protected_tile(self.game, grid_x, grid_y) and not is_lobby_destructible_garden_tile(self.game, grid_x, grid_y):
            return False
        if is_boat_teleport_tile(self.game, grid_x, grid_y):
            return False

        char = self.game.map_data[grid_y][grid_x]
        definition = self.game.tile_manager.definitions.get(char)
        
        barricade = self.get_barricade(grid_x, grid_y)
        if not barricade and not self.is_tile_destructible(grid_x, grid_y):
            return False

        self.tile_hit_timers[(grid_x, grid_y)] = 60
        is_player = (attacker is None) or (attacker == getattr(self.game, 'player', None))

        if not is_projectile and is_player:
            STAMINA_COST = 0.05
            if self.game.player.stamina < STAMINA_COST:
                display_message(tr('msg', "You are too exhausted to chop/mine!"))
                return True
            self.game.player.stamina = max(0, self.game.player.stamina - STAMINA_COST)

            if weapon and weapon.durability is not None:
                DURABILITY_COST = 0.05
                weapon.durability = max(0, weapon.durability - DURABILITY_COST)
                if weapon.durability <= 0:
                    self.game.player.active_weapon = None
                    display_message(f"{tr('item', weapon.name)} {tr('msg', 'is broken and unequipped.')}")
                    return True

        # Play sound
        if definition and definition.get('sound_src'):
            tile_rect = pygame.Rect(grid_x * TILE_SIZE, grid_y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            self.game.sound_manager.play_sound(
                definition['sound_src'], 
                subdir='map', 
                game=self.game,
                source_pos=tile_rect.center, 
                base_volume=0.4, 
                pitch_variance=0.15
            )

        import time
        # Trigger shake effect
        self.shaking_tiles[(grid_x, grid_y)] = time.time()
        
        # 1. BARRICADE ABSORPTION
        if barricade:
            barricade['health'] -= damage
            if barricade['health'] <= 0:
                self.remove_barricade(grid_x, grid_y)
                display_message(tr('msg', "Barricade destroyed!"))
                return True
            else:
                return True

        # 2. DOOR / WINDOW / DESTRUCTIBLE TILE DAMAGE
        map_name = self.current_map_filename
        if map_name not in self.game.map_states:
            self.game.map_states[map_name] = {}
        if 'tile_health' not in self.game.map_states[map_name]:
            self.game.map_states[map_name]['tile_health'] = {}

        pos_key = (grid_x, grid_y)
        if pos_key not in self.game.map_states[map_name]['tile_health']:
            max_h = definition.get('health_max') if definition else None
            min_h = definition.get('health_min') if definition else None
            if not max_h:
                base_name = char.replace("_open", "").replace("_close", "").replace("_broke", "")
                close_def = self.game.tile_manager.definitions.get(f"{base_name}_close")
                if close_def and close_def.get('health_max'):
                    max_h = close_def.get('health_max')
                    min_h = close_def.get('health_min', max_h)
                else:
                    max_h = 100
                    min_h = 60
            self.game.map_states[map_name]['tile_health'][pos_key] = random.randint(min_h, max_h)

        if barricade:
            barricade['health'] -= damage
            if barricade['health'] <= 0:
                self.remove_barricade(grid_x, grid_y)
                display_message(tr('msg', "Barricade destroyed!"))
                return True
            else:
                return True

        self.game.map_states[map_name]['tile_health'][pos_key] -= damage
        current_hp = self.game.map_states[map_name]['tile_health'][pos_key]

        if current_hp <= 0:
            del self.game.map_states[map_name]['tile_health'][pos_key]
            if 'farm_crops' in self.game.map_states[map_name]:
                self.game.map_states[map_name]['farm_crops'].pop(pos_key, None)

            if (grid_x, grid_y) in self.shaking_tiles:
                del self.shaking_tiles[(grid_x, grid_y)]

            # 1. Process and spawn tile item drops
            if definition and definition.get('drops'):
                spawn_x = grid_x * TILE_SIZE
                spawn_y = grid_y * TILE_SIZE

                m = getattr(core.data.config, 'ITEM_SPAWN_CHANCE_MULTIPLIER', 1.0)
                lucky_bonus = 0.0
                if is_player and getattr(self.game, 'player', None):
                    lucky_bonus = self.game.player.progression.get_lucky(self.game.player) * 0.05

                for drop in definition['drops']:
                    item_name = drop.get('item')
                    if not item_name:
                        continue

                    chance = drop.get('chance', 1.0) * m * (1.0 + lucky_bonus)
                    if random.random() <= chance:
                        min_q = drop.get('min_qty', 1)
                        max_q = drop.get('max_qty', 1)
                        qty = random.randint(min_q, max_q)

                        for _ in range(qty):
                            new_item = Item.create_from_name(item_name)
                            if new_item:
                                new_item.rect.topleft = (spawn_x, spawn_y)
                                new_item.x = spawn_x
                                new_item.y = spawn_y
                                new_item.is_placed = False
                                new_item.layer = getattr(self.game, 'current_layer_index', 1)
                                new_item.map_filename = getattr(self, 'current_map_filename', '')

                                free_spot = find_free_tile(new_item.rect, self.game.obstacles, initial_pos=(spawn_x, spawn_y), max_radius=2)
                                if free_spot:
                                    new_item.rect.topleft = free_spot
                                    new_item.x, new_item.y = free_spot

                                self.game.items_on_ground.append(new_item)

                if hasattr(self.game, 'spatial_manager'):
                    self.game.spatial_manager.rebuild_item_grid(force=True)

            # 2. Determine target tile state (broken sprite or empty space)
            base_name = char.replace("_open", "").replace("_close", "").replace("_broke", "")
            broken_char = f"{base_name}_broke"
            if broken_char in self.game.tile_manager.definitions:
                target_char = broken_char
                display_message(tr('msg', "Door/Window broken!"))
            else:
                target_char = ' '
                tile_name = definition.get('name', 'Object') if definition else 'Object'
                display_message(f"{tr('tile', tile_name)} {tr('msg', 'destroyed!')}")

            self._replace_tile(grid_x, grid_y, char, target_char)
            if is_player and getattr(self.game, 'player', None):
                if hasattr(self.game.player, 'progression'):
                    self.game.player.progression.award_action_xp(self.game.player, 'builder', 'destroy', fallback=1.0)
                    self.game.player.progression.award_action_xp(self.game.player, 'maintenance', 'destroy', fallback=1.0)
        return True

    def _replace_tile(self, grid_x, grid_y, old_char, new_char):
        new_def = self.game.tile_manager.definitions.get(new_char) if new_char != ' ' else None

        tile_rect = pygame.Rect(grid_x * TILE_SIZE, grid_y * TILE_SIZE, TILE_SIZE, TILE_SIZE)

        self.game.map_data[grid_y][grid_x] = new_char
        
        self.game.obstacles = [rect for rect in self.game.obstacles if rect != tile_rect]
        if new_def and new_def.get('is_obstacle', False):
            self.game.obstacles.append(tile_rect)
            
        # Invalidate chunk to redraw with updated tile
        self.invalidate_chunk(grid_x, grid_y)

        if new_char != old_char:
            from core.systems.utils import clear_respawn_if_matches_tile
            clear_respawn_if_matches_tile(self.game, grid_x, grid_y, self.current_map_filename)
        
        
    def remove_vehicle_tile(self, grid_x, grid_y):
        """
        Call this when a player starts driving to remove the static tile 
        representation of the car from the map data.
        """
        try:
            ground_char = self.game.all_ground_layers[self.game.current_layer_index][grid_y][grid_x]
        except (KeyError, IndexError, AttributeError):
            ground_char = "."
            
        self._replace_tile(grid_x, grid_y, self.game.map_data[grid_y][grid_x], ground_char)