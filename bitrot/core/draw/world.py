# core/draw/world.py

import pygame
import time
import random
import core.data.config
from core.data.config import TILE_SIZE, DARK_GRAY, BLOOD_RED, GRAY

def _is_transparent_overlay(char):
    if not char:
        return False
    return (
        (char.startswith('dirty_') and char != 'dirty_01') or
        (char.startswith('sand_') and char != 'sand_01') or
        (char.startswith('beach_sand_') and char != 'beach_sand_01') or
        (char.startswith('asphalt_') and char != 'asphalt_01') or
        char == 'farm_soil'
    )

def draw_world(game, surface, offset_x, offset_y, view_w, view_h):
    tile_size = TILE_SIZE
    
    # 1. Retrieve active layer data
    base_data = getattr(game, 'map_data', None)
    if not base_data:
        return

    map_h = len(base_data)
    map_w = len(base_data[0]) if map_h > 0 else 0
    if map_w == 0 or map_h == 0:
        return

    d_info = getattr(game, 'item_to_destroy', None)
    p_info = getattr(game, 'item_to_pickup', None)
    hide_map_layer = False
    if d_info and d_info.get('target_layer') == 'ground':
        hide_map_layer = True
    elif p_info and p_info.get('target_layer') == 'ground':
        hide_map_layer = True

    ground_data = getattr(game, 'ground_data', None)
    if not ground_data and hasattr(game, 'all_ground_layers'):
        ground_data = game.all_ground_layers.get(game.current_layer_index, [])

    light_data = getattr(game, 'light_data', None)
    if not light_data and hasattr(game, 'all_light_layers'):
        light_data = game.all_light_layers.get(game.current_layer_index, [])

    tm_defs = game.tile_manager.definitions
    shaking_tiles = game.map_manager.shaking_tiles
    current_time = time.time()
    tiles_to_remove = []

    # 2. Viewport Culling: Compute exact visible grid boundaries
    # 1 tile margin prevents visual popping at camera edges
    start_x = max(0, int(-offset_x // tile_size) - 1)
    end_x = min(map_w, int((-offset_x + view_w) // tile_size) + 2)
    start_y = max(0, int(-offset_y // tile_size) - 1)
    end_y = min(map_h, int((-offset_y + view_h) // tile_size) + 2)

    map_mgr = game.map_manager

    def _draw_tile_range(sx, ex, sy, ey):
        fallback_key = 'dirty_01' if game.current_layer_index in (2, 3) else 'bg_grass'
        fallback_img = tm_defs[fallback_key]['image'] if fallback_key in tm_defs else None
        for y in range(sy, ey):
            row_ground = ground_data[y] if ground_data and y < len(ground_data) else None
            row_base = base_data[y]
            row_light = light_data[y] if light_data and y < len(light_data) else None
            screen_py = int(y * tile_size + offset_y)

            for x in range(sx, ex):
                screen_px = int(x * tile_size + offset_x)
                if row_ground and x < len(row_ground):
                    g_char = row_ground[x]
                    if g_char and g_char != ' ':
                        if _is_transparent_overlay(g_char):
                            bg_tile = map_mgr._get_adjacent_bg(ground_data, x, y)
                            if bg_tile in tm_defs:
                                surface.blit(tm_defs[bg_tile]['image'], (screen_px, screen_py))
                        defn = tm_defs.get(g_char)
                        if defn:
                            surface.blit(defn['image'], (screen_px, screen_py))
                        elif fallback_img:
                            surface.blit(fallback_img, (screen_px, screen_py))
                    elif fallback_img:
                        surface.blit(fallback_img, (screen_px, screen_py))
                elif fallback_img:
                    surface.blit(fallback_img, (screen_px, screen_py))

                if not hide_map_layer and (x, y) not in shaking_tiles and x < len(row_base):
                    b_char = row_base[x]
                    if b_char and b_char != ' ':
                        defn = tm_defs.get(b_char)
                        if defn:
                            surface.blit(defn['image'], (screen_px, screen_py))

                if not hide_map_layer and row_light and x < len(row_light):
                    l_char = row_light[x]
                    if l_char and l_char != ' ':
                        defn = tm_defs.get(l_char)
                        if defn:
                            surface.blit(defn['image'], (screen_px, screen_py))

    # 3. Cached Render-Chunk Blitting (16x16 tiles per cached surface)
    if not hide_map_layer:
        curr_layer = getattr(game, 'current_layer_index', 1)
        r_tiles = getattr(map_mgr, 'RENDER_CHUNK_TILES', 16)
        r_px = r_tiles * tile_size

        min_rcx = max(0, start_x // r_tiles)
        max_rcx = max(0, (end_x - 1) // r_tiles) if end_x > 0 else 0
        min_rcy = max(0, start_y // r_tiles)
        max_rcy = max(0, (end_y - 1) // r_tiles) if end_y > 0 else 0

        if getattr(game, 'frame_count', 0) % 120 == 0:
            map_mgr.unload_far_chunks((min_rcx + max_rcx) // 2, (min_rcy + max_rcy) // 2, keep_radius=8)

        for rcy in range(min_rcy, max_rcy + 1):
            for rcx in range(min_rcx, max_rcx + 1):
                chunk_surf = map_mgr.get_chunk_surface(rcx, rcy, curr_layer, 'world')
                if chunk_surf is not None:
                    surface.blit(chunk_surf, (int(rcx * r_px + offset_x), int(rcy * r_px + offset_y)))
                else:
                    _draw_tile_range(
                        max(start_x, rcx * r_tiles),
                        min(end_x, (rcx + 1) * r_tiles),
                        max(start_y, rcy * r_tiles),
                        min(end_y, (rcy + 1) * r_tiles),
                    )
    else:
        _draw_tile_range(start_x, end_x, start_y, end_y)

    # --- 4. Draw Placed Barricades over Doors and Windows ---
    if not hide_map_layer:
        map_name = game.map_manager.current_map_filename
        if map_name in game.map_states and 'barricades' in game.map_states[map_name]:
            for (gx, gy), b_data in list(game.map_states[map_name]['barricades'].items()):
                if (gx, gy) in shaking_tiles:
                    continue
                screen_px = int(gx * tile_size + offset_x)
                screen_py = int(gy * tile_size + offset_y)
                if -tile_size < screen_px < view_w and -tile_size < screen_py < view_h:
                    b_sprite = b_data.get('sprite')
                    if not b_sprite and b_data.get('item_name'):
                        from core.entities.item.item import Item
                        item_def = Item.create_from_name(b_data['item_name'])
                        if item_def and item_def.image:
                            b_data['sprite'] = item_def.image
                            b_sprite = item_def.image
                    if b_sprite:
                        surface.blit(b_sprite, (screen_px, screen_py))

    # --- 5. Draw Shaking Tiles (Doors, Windows, and Barricades) ---
    if not hide_map_layer:
        for pos, start_t in shaking_tiles.items():
            gx, gy = pos
            screen_px = int(gx * tile_size + offset_x)
            screen_py = int(gy * tile_size + offset_y)
            
            if -tile_size < screen_px < view_w and -tile_size < screen_py < view_h:
                b_key = game.map_data[gy][gx]
                if b_key and b_key != ' ':
                    b_def = tm_defs.get(b_key)
                    if b_def:
                        draw_x, draw_y = screen_px, screen_py
                        if current_time - start_t > 0.2:
                            tiles_to_remove.append(pos)
                        else:
                            draw_x += random.randint(-2, 2)
                            draw_y += random.randint(-2, 2)

                        # Blit ground underneath to prevent ghost visual artifacts
                        try:
                            g_char = game.all_ground_layers[game.current_layer_index][gy][gx]
                            g_def = tm_defs.get(g_char)
                            if _is_transparent_overlay(g_char):
                                bg_tile = map_mgr._get_adjacent_bg(ground_data, gx, gy)
                                if bg_tile in tm_defs:
                                    surface.blit(tm_defs[bg_tile]['image'], (screen_px, screen_py))
                            if g_def:
                                surface.blit(g_def['image'], (screen_px, screen_py))
                            else:
                                fb = 'dirty_01' if game.current_layer_index in (2, 3) else 'bg_grass'
                                if fb in tm_defs:
                                    surface.blit(tm_defs[fb]['image'], (screen_px, screen_py))
                        except Exception:
                            pass

                        surface.blit(b_def['image'], (draw_x, draw_y))

                        # If this tile is barricaded, draw the shaking barricade sprite on top
                        barricade = game.map_manager.get_barricade(gx, gy)
                        if barricade:
                            b_sprite = barricade.get('sprite')
                            if not b_sprite and barricade.get('item_name'):
                                from core.entities.item.item import Item
                                item_def = Item.create_from_name(barricade['item_name'])
                                if item_def and item_def.image:
                                    barricade['sprite'] = item_def.image
                                    b_sprite = item_def.image
                            if b_sprite:
                                surface.blit(b_sprite, (draw_x, draw_y))
    
    for k in tiles_to_remove:
        if k in game.map_manager.shaking_tiles:
            del game.map_manager.shaking_tiles[k]

    # --- 6. Draw Blood Stains ---
    if hasattr(game, 'blood_stains'):
        min_view_x, max_view_x = -offset_x - 100, -offset_x + view_w + 100
        min_view_y, max_view_y = -offset_y - 100, -offset_y + view_h + 100
        for stain in game.blood_stains:
            stain_wx, stain_wy = stain['pos']
            if not (min_view_x < stain_wx < max_view_x and min_view_y < stain_wy < max_view_y): 
                continue
            pygame.draw.circle(
                surface, 
                stain.get('color', BLOOD_RED), 
                (int(stain_wx + offset_x), int(stain_wy + offset_y)), 
                stain['size'] // 2
            )
    
    # --- 7. Draw Footsteps and Vehicle Trails ---
    if hasattr(game, 'ground_trails'):
        min_view_x, max_view_x = -offset_x - 50, -offset_x + view_w + 50
        min_view_y, max_view_y = -offset_y - 50, -offset_y + view_h + 50
        curr_layer = getattr(game, 'current_layer_index', 1)
        curr_map = getattr(game.map_manager, 'current_map_filename', '')
        for trail in game.ground_trails:
            if trail.get('layer', curr_layer) != curr_layer:
                continue
            t_map = trail.get('map_filename')
            if t_map and curr_map and t_map != curr_map:
                continue
            color = trail.get('color', GRAY)

            if trail.get('type') == 'line':
                x1, y1 = trail['start']
                x2, y2 = trail['end']
                # Viewport culling
                if not (min_view_x < x1 < max_view_x or min_view_x < x2 < max_view_x):
                    continue
                if not (min_view_y < y1 < max_view_y or min_view_y < y2 < max_view_y):
                    continue

                sx1 = int(x1 + offset_x)
                sy1 = int(y1 + offset_y)
                sx2 = int(x2 + offset_x)
                sy2 = int(y2 + offset_y)
                pygame.draw.line(surface, color, (sx1, sy1), (sx2, sy2), trail.get('width', 2))

            else:
                # Footstep dot (Player, Zombie, NPC)
                tx, ty = trail['pos']
                if not (min_view_x < tx < max_view_x and min_view_y < ty < max_view_y):
                    continue
                sx = int(tx + offset_x)
                sy = int(ty + offset_y)
                size = trail.get('size', 2)
                surface.fill(color, pygame.Rect(sx, sy, size, size))