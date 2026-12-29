# core/map/procedural/generator_rendering.py

import os
import csv
import threading
import pygame
from core.ui.mobile_map_tab import get_map_pixel_color, MINIMAP_COLORS

class ProceduralGeneratorRendering:
    def export_world_image(self, layer_idx, output_filename, snapshot=None):
        """Exports the stitched map layer to a JPG image via an offscreen RGB byte buffer."""
        def load_csv(path):
            if not os.path.exists(path): return []
            with open(path, 'r', newline='') as f:
                return list(csv.reader(f))

        if snapshot is None:
            chunk_w = getattr(self, 'chunk_size', 128)
            chunk_h = getattr(self, 'chunk_size', 128)
            grid_w = self.grid_w
            grid_h = self.grid_h
            active_chunks = set(self.active_chunks) if hasattr(self, 'active_chunks') else None
            output_folder = self.output_folder
            raw_defs = getattr(self.game.tile_manager, 'definitions', {}) if hasattr(self.game, 'tile_manager') else {}
            tile_defs = {
                k: {'name': d.get('name', ''), 'is_obstacle': d.get('is_obstacle', False), 'is_statable': d.get('is_statable', False)}
                for k, d in raw_defs.items()
            }
        else:
            chunk_w, chunk_h, grid_w, grid_h, active_chunks, output_folder, tile_defs = snapshot

        map_w = grid_w * chunk_w
        map_h = grid_h * chunk_h
        scale = 4

        bg_fill = MINIMAP_COLORS['void_l1'] if layer_idx == 1 else MINIMAP_COLORS['void_caves']
        buf = bytearray(bytes((bg_fill[0], bg_fill[1], bg_fill[2])) * (map_w * map_h))

        for gy in range(grid_h):
            for gx in range(grid_w):
                if active_chunks is not None and (gx, gy) not in active_chunks:
                    continue

                base_name = f"map_L{layer_idx}_{gx}_{gy}"
                b_data = load_csv(os.path.join(output_folder, base_name + "_map.csv"))
                g_data = load_csv(os.path.join(output_folder, base_name + "_ground.csv"))
                r_data = load_csv(os.path.join(output_folder, base_name + "_roof.csv"))

                if not b_data and not g_data:
                    continue

                offset_x = gx * chunk_w
                offset_y = gy * chunk_h

                for y in range(chunk_h):
                    row_off = ((offset_y + y) * map_w + offset_x) * 3
                    g_row = g_data[y] if y < len(g_data) else None
                    b_row = b_data[y] if y < len(b_data) else None
                    r_row = r_data[y] if y < len(r_data) else None
                    for x in range(chunk_w):
                        g_char = g_row[x] if g_row and x < len(g_row) else ' '
                        b_char = b_row[x] if b_row and x < len(b_row) else ' '
                        r_char = r_row[x] if r_row and x < len(r_row) else ' '

                        color = get_map_pixel_color(g_char, b_char, r_char, tile_defs, layer_idx=layer_idx)
                        idx = row_off + (x * 3)
                        buf[idx] = color[0]
                        buf[idx + 1] = color[1]
                        buf[idx + 2] = color[2]

        out_path = os.path.join(output_folder, output_filename)
        try:
            tiny_surf = pygame.image.frombytes(bytes(buf), (map_w, map_h), "RGB")
            surf = pygame.transform.scale(tiny_surf, (map_w * scale, map_h * scale))
            pygame.image.save(surf, out_path)
            self.game.logger.info(f"[ProceduralGenerator] Saved map image to {out_path}")
        except Exception as e:
            self.game.logger.info(f"[ProceduralGenerator] Failed to save map image: {e}")

    def export_world_images_async(self, layer_indices=(1, 2, 3)):
        """Exports world map JPGs in a background thread using a thread-safe snapshot."""
        raw_defs = getattr(self.game.tile_manager, 'definitions', {}) if hasattr(self.game, 'tile_manager') else {}
        tile_defs = {
            k: {'name': d.get('name', ''), 'is_obstacle': d.get('is_obstacle', False), 'is_statable': d.get('is_statable', False)}
            for k, d in raw_defs.items()
        }
        snapshot = (
            getattr(self, 'chunk_size', 128),
            getattr(self, 'chunk_size', 128),
            self.grid_w,
            self.grid_h,
            set(self.active_chunks) if hasattr(self, 'active_chunks') else None,
            self.output_folder,
            tile_defs,
        )
        layers_to_export = tuple(layer_indices)

        def _worker():
            for l_idx in layers_to_export:
                self.export_world_image(l_idx, f"map_L{l_idx}.jpg", snapshot=snapshot)

        threading.Thread(target=_worker, daemon=True).start()
            
    def _save_chunk(self, fname, layers):
        for name, data in layers.items():
            if name == 'protected_mask':
                continue
            suffix = f"_{name}.csv" if name != 'base' else "_map.csv"
            with open(os.path.join(self.output_folder, fname + suffix), 'w', newline='') as f:
                csv.writer(f).writerows(data)

    def _get_adjacent_bg(self, grid, x, y, w, h):
        for dx, dy in [(0, -1), (0, 1), (-1, 0), (1, 0), (-1, -1), (1, 1), (-1, 1), (-1, -1)]:
            nx, ny = x + dx, y + dy
            if 0 <= nx < w and 0 <= ny < h:
                neighbor = grid[ny][nx]
                is_transparent_overlay = neighbor and (
                    neighbor.startswith('dirty_') or 
                    neighbor.startswith('beach_sand_') or 
                    neighbor.startswith('sand_') or 
                    neighbor.startswith('asphalt_')
                )
                if neighbor and not is_transparent_overlay and neighbor != ' ':
                    return neighbor
        return 'bg_grass'

    def _is_transparent_border(self, g_char):
        if not g_char: return False
        if g_char.startswith('dirty_') and g_char != 'dirty_01': return True
        if g_char.startswith('sand_') and g_char != 'sand_01': return True
        if g_char.startswith('beach_sand_') and g_char != 'beach_sand_01': return True
        if g_char.startswith('asphalt_') and g_char != 'asphalt_01': return True
        return False