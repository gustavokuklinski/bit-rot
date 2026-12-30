# core/map/procedural/generator.py

import json
import math
import os
import random
import threading
import core.data.config
from core.data.config import *
from core.map.building_loader import load_building_templates
from core.map.procedural.generator_chunk_logic import ProceduralGeneratorChunk
from core.map.procedural.generator_l2_logic import ProceduralGeneratorL2
from core.map.procedural.generator_maze import ProceduralGeneratorMaze
from core.map.procedural.generator_rendering import ProceduralGeneratorRendering
from core.map.procedural.generator_spawning import ProceduralGeneratorSpawning
from core.map.procedural.generator_template_loader import (
    ProceduralGeneratorTemplate,
)
from core.map.procedural.generator_utils import ProceduralGeneratorUtils


class ProceduralGenerator(
    ProceduralGeneratorUtils,
    ProceduralGeneratorRendering,
    ProceduralGeneratorMaze,
    ProceduralGeneratorSpawning,
    ProceduralGeneratorL2,
    ProceduralGeneratorChunk,
    ProceduralGeneratorTemplate,
):

  def __init__(
      self, game, output_folder=None, building_counts=None, chunk_settings=None
  ):
    self.game = game
    self.chunk_size = core.data.config.CHUNK_SIZE
    self.tile_size = core.data.config.TILE_SIZE
    self.output_folder = output_folder if output_folder else MAP_DIR
    self.buildings_path = os.path.join(MAP_DIR, 'buildings')
    self.templates = load_building_templates(self.buildings_path)

    self.default_chunk_settings = {
        'urban_chunk_ratio': 0.75,
        'min_urban_chunks': 1,
        'military_chunk_count': 1,
        'force_start_urban': True,
    }
    self.chunk_settings = self.default_chunk_settings.copy()
    if chunk_settings:
      self.chunk_settings.update(chunk_settings)

    self.forest_border_width = 1
    self.water_tile = 'water_01'
    self.sand_tile = 'beach_sand_01'
    self.coast_width = 20

    self.grid_w = MAP_CHUNKS
    self.grid_h = MAP_CHUNKS
    self.chunk_path = []
    self.active_chunks = set()
    self.isolated_island_chunks = set()
    self.start_chunk = (0, 0)
    self.military_chunk = (0, 0)
    self.connections_grid = []
    self.chunk_priority_map = {}
    self.chunk_l2_priority_map = {}
    self.chunk_l3_priority_map = {}
    self.forest_chunks = set()
    self.urban_chunks = set()
    self.atoll_chunks = set()
    self.generated_chunks = set()
    self._chunk_gen_lock = threading.Lock()
    self._pregen_inflight = set()

    self._init_templates()


  def _link_conns(self, grid, x1, y1, x2, y2, road_type='asphalt', link_l1=True, link_l2=True, link_l3=True):
    if x2 == x1 + 1 and y2 == y1:
      if link_l1:
        grid[y1][x1]['right'] = True
        grid[y1][x1]['right_type'] = road_type
        grid[y2][x2]['left'] = True
        grid[y2][x2]['left_type'] = road_type
      if link_l2:
        grid[y1][x1]['l2_right'] = True
        grid[y2][x2]['l2_left'] = True
      if link_l3:
        grid[y1][x1]['l3_right'] = True
        grid[y2][x2]['l3_left'] = True
    elif x2 == x1 - 1 and y2 == y1:
      if link_l1:
        grid[y1][x1]['left'] = True
        grid[y1][x1]['left_type'] = road_type
        grid[y2][x2]['right'] = True
        grid[y2][x2]['right_type'] = road_type
      if link_l2:
        grid[y1][x1]['l2_left'] = True
        grid[y2][x2]['l2_right'] = True
      if link_l3:
        grid[y1][x1]['l3_left'] = True
        grid[y2][x2]['l3_right'] = True
    elif y2 == y1 + 1 and x2 == x1:
      if link_l1:
        grid[y1][x1]['bottom'] = True
        grid[y1][x1]['bottom_type'] = road_type
        grid[y2][x2]['top'] = True
        grid[y2][x2]['top_type'] = road_type
      if link_l2:
        grid[y1][x1]['l2_bottom'] = True
        grid[y2][x2]['l2_top'] = True
      if link_l3:
        grid[y1][x1]['l3_bottom'] = True
        grid[y2][x2]['l3_top'] = True
    elif y2 == y1 - 1 and x2 == x1:
      if link_l1:
        grid[y1][x1]['top'] = True
        grid[y1][x1]['top_type'] = road_type
        grid[y2][x2]['bottom'] = True
        grid[y2][x2]['bottom_type'] = road_type
      if link_l2:
        grid[y1][x1]['l2_top'] = True
        grid[y2][x2]['l2_bottom'] = True
      if link_l3:
        grid[y1][x1]['l3_top'] = True
        grid[y2][x2]['l3_bottom'] = True

  def _generate_evolving_island_path(self, target_count):
    if target_count <= 1:
      empty_grid = [[{
          'top': False, 'bottom': False, 'left': False, 'right': False,
          'top_type': 'asphalt', 'bottom_type': 'asphalt',
          'left_type': 'asphalt', 'right_type': 'asphalt',
          'l2_top': False, 'l2_bottom': False, 'l2_left': False, 'l2_right': False,
          'l3_top': False, 'l3_bottom': False, 'l3_left': False, 'l3_right': False,
      }]]
      return [(0, 0)], [(0, 0)], {(0, 0)}, empty_grid, 1, 1, (0, 0), None, {(0, 0)}

    DIRS = [(1, 0), (0, 1), (-1, 0), (0, -1)]
    best_result = None

    for attempt in range(300):
      current = (0, 0)
      spine = [current]
      visited = {current}
      current_dir = (1, 0)
      spine_target = max(1, int(target_count * 0.70))

      while len(spine) < spine_target:
        valid_dirs = []
        for d in DIRS:
          nxt = (current[0] + d[0], current[1] + d[1])
          if nxt not in visited:
            valid_dirs.append(d)

        if not valid_dirs:
          break

        if current_dir in valid_dirs and random.random() < 0.65:
          chosen_dir = current_dir
        else:
          perp_dirs = [d for d in valid_dirs if d != current_dir and (d[0] == -current_dir[0] or d[1] == -current_dir[1])]
          if perp_dirs and random.random() < 0.80:
            chosen_dir = random.choice(perp_dirs)
          else:
            chosen_dir = random.choice(valid_dirs)

        current_dir = chosen_dir
        current = (current[0] + chosen_dir[0], current[1] + chosen_dir[1])
        visited.add(current)
        spine.append(current)

      all_cells = list(spine)
      branch_attempts = 0
      while len(all_cells) < target_count and branch_attempts < 600:
        branch_attempts += 1
        parent = random.choice(all_cells)
        free_neighbors = []
        for d in DIRS:
          cand = (parent[0] + d[0], parent[1] + d[1])
          if cand not in visited:
            free_neighbors.append(cand)

        if free_neighbors:
          new_cell = random.choice(free_neighbors)
          visited.add(new_cell)
          all_cells.append(new_cell)

      if len(all_cells) >= target_count:
        best_result = (spine, all_cells[:target_count])
        break

    if not best_result:
      spine = []
      all_cells = []
      w_fallback = 6
      x, y = 0, 0
      dx = 1
      while len(all_cells) < target_count:
        cell = (x, y)
        all_cells.append(cell)
        spine.append(cell)
        x += dx
        if x >= w_fallback:
          x = w_fallback - 1
          y += 1
          dx = -1
        elif x < 0:
          x = 0
          y += 1
          dx = 1
      best_result = (spine, all_cells)

    spine, all_cells = best_result

    min_x = min(c[0] for c in all_cells)
    min_y = min(c[1] for c in all_cells)

    norm_cells = [(c[0] - min_x, c[1] - min_y) for c in all_cells]
    norm_spine = [(c[0] - min_x, c[1] - min_y) for c in spine]

    active_set = set(norm_cells)
    start_chunk = norm_spine[0]
    military_chunk = norm_spine[-1]

    max_w = max(c[0] for c in norm_cells) + 1
    max_h = max(c[1] for c in norm_cells) + 1

    connections_grid = [[
        {
            'top': False,
            'bottom': False,
            'left': False,
            'right': False,
            'top_type': 'asphalt',
            'bottom_type': 'asphalt',
            'left_type': 'asphalt',
            'right_type': 'asphalt',
            'l2_top': False,
            'l2_bottom': False,
            'l2_left': False,
            'l2_right': False,
            'l3_top': False,
            'l3_bottom': False,
            'l3_left': False,
            'l3_right': False,
        }
        for _ in range(max_w)
    ] for _ in range(max_h)]

    for i in range(len(norm_spine) - 1):
      x1, y1 = norm_spine[i]
      x2, y2 = norm_spine[i + 1]
      self._link_conns(connections_grid, x1, y1, x2, y2, 'asphalt', link_l1=True, link_l2=True, link_l3=True)

    for cell in norm_cells:
      cx, cy = cell
      for dx, dy in DIRS:
        nx, ny = cx + dx, cy + dy
        if (nx, ny) in active_set:
          already_connected = False
          if dx == 1 and connections_grid[cy][cx]['right']: already_connected = True
          elif dx == -1 and connections_grid[cy][cx]['left']: already_connected = True
          elif dy == 1 and connections_grid[cy][cx]['bottom']: already_connected = True
          elif dy == -1 and connections_grid[cy][cx]['top']: already_connected = True

          if not already_connected:
            has_any_conn = (connections_grid[cy][cx]['top'] or connections_grid[cy][cx]['bottom'] or
                            connections_grid[cy][cx]['left'] or connections_grid[cy][cx]['right'])
            if not has_any_conn or random.random() < 0.25:
              self._link_conns(connections_grid, cx, cy, nx, ny, 'dirty', link_l1=True, link_l2=True, link_l3=True)

    for cell in norm_cells:
      cx, cy = cell
      for dx, dy in DIRS:
        nx, ny = cx + dx, cy + dy
        if (nx, ny) in active_set:
          self._link_conns(connections_grid, cx, cy, nx, ny, link_l1=False, link_l2=True, link_l3=True)

    num_islands = max(1, target_count // 2)
    isolated_islands = {military_chunk}

    other_candidates = [c for c in norm_cells if c != start_chunk and c != military_chunk]
    if other_candidates and num_islands > 1:
      needed_additional = num_islands - 1
      leaf_candidates = []
      for c in other_candidates:
        cx, cy = c
        l1_count = sum(1 for d in [connections_grid[cy][cx]['top'], connections_grid[cy][cx]['bottom'],
                                   connections_grid[cy][cx]['left'], connections_grid[cy][cx]['right']] if d)
        if l1_count <= 1:
          leaf_candidates.append(c)

      random.shuffle(leaf_candidates)
      random.shuffle(other_candidates)

      pool = leaf_candidates + [c for c in other_candidates if c not in leaf_candidates]
      for c in pool[:needed_additional]:
        isolated_islands.add(c)

    for island_coord in isolated_islands:
      ix, iy = island_coord
      if connections_grid[iy][ix]['top']:
        connections_grid[iy][ix]['top'] = False
        connections_grid[iy - 1][ix]['bottom'] = False
      if connections_grid[iy][ix]['bottom']:
        connections_grid[iy][ix]['bottom'] = False
        connections_grid[iy + 1][ix]['top'] = False
      if connections_grid[iy][ix]['left']:
        connections_grid[iy][ix]['left'] = False
        connections_grid[iy][ix - 1]['right'] = False
      if connections_grid[iy][ix]['right']:
        connections_grid[iy][ix]['right'] = False
        connections_grid[iy][ix + 1]['left'] = False

      has_l2 = (connections_grid[iy][ix]['l2_top'] or connections_grid[iy][ix]['l2_bottom'] or
                connections_grid[iy][ix]['l2_left'] or connections_grid[iy][ix]['l2_right'])
      if not has_l2:
        for dx, dy in DIRS:
          nx, ny = ix + dx, iy + dy
          if (nx, ny) in active_set:
            self._link_conns(connections_grid, ix, iy, nx, ny, link_l1=False, link_l2=True, link_l3=False)
            break

      has_l3 = (connections_grid[iy][ix]['l3_top'] or connections_grid[iy][ix]['l3_bottom'] or
                connections_grid[iy][ix]['l3_left'] or connections_grid[iy][ix]['l3_right'])
      if not has_l3:
        for dx, dy in DIRS:
          nx, ny = ix + dx, iy + dy
          if (nx, ny) in active_set:
            self._link_conns(connections_grid, ix, iy, nx, ny, link_l1=False, link_l2=False, link_l3=True)
            break

    return norm_spine, norm_cells, active_set, connections_grid, max_w, max_h, start_chunk, military_chunk, isolated_islands

  def generate_world(self, seed_pattern=None, regenerate=False):
    self.chunk_size = core.data.config.CHUNK_SIZE
    self.tile_size = core.data.config.TILE_SIZE

    macro_meta_path = os.path.join(self.output_folder, 'macro_world.json')
    if not regenerate and os.path.exists(macro_meta_path):
      try:
        with open(macro_meta_path, 'r') as f:
          meta = json.load(f)
        self.grid_w = meta.get('grid_w', core.data.config.MAP_CHUNKS)
        self.grid_h = meta.get('grid_h', core.data.config.MAP_CHUNKS)
        self.chunk_path = [tuple(c) for c in meta.get('chunk_path', [])]
        self.active_chunks = {tuple(c) for c in meta.get('active_chunks', self.chunk_path)}
        self.isolated_island_chunks = {tuple(c) for c in meta.get('isolated_island_chunks', [])}
        start_c = meta.get('start_chunk')
        self.start_chunk = tuple(start_c) if start_c else (self.chunk_path[0] if self.chunk_path else (0, 0))
        mil_c = meta.get('military_chunk')
        self.military_chunk = tuple(mil_c) if mil_c else None
        lobby_c = meta.get('lobby_chunk')
        self.lobby_chunk = tuple(lobby_c) if lobby_c else None
        self.connections_grid = meta.get('connections_grid', [])
        self.chunk_priority_map = {
            tuple(map(int, k.split('_'))): v
            for k, v in meta.get('chunk_priority_map', {}).items()
        }
        self.chunk_l2_priority_map = {
            tuple(map(int, k.split('_'))): v
            for k, v in meta.get('chunk_l2_priority_map', {}).items()
        }
        self.chunk_l3_priority_map = {
            tuple(map(int, k.split('_'))): v
            for k, v in meta.get('chunk_l3_priority_map', {}).items()
        }
        self.forest_chunks = {
            tuple(c) for c in meta.get('forest_chunks', [])
        }
        self.urban_chunks = {
            tuple(c) for c in meta.get('urban_chunks', [])
        }
        self.atoll_chunks = {
            tuple(c) for c in meta.get('atoll_chunks', meta.get('islet_chunks', []))
        }
        self.generated_chunks = {
            tuple(c) for c in meta.get('generated_chunks', [])
        }
        self._world_seed_str = str(meta.get('world_seed', seed_pattern or 'DEFAULT'))
        self.game.generator = self
        start_gx, start_gy = self.start_chunk
        return f'map_L1_{start_gx}_{start_gy}_map.csv'
      except Exception as e:
        self.game.logger.info(f'Error reading existing macro_world.json: {e}')

    current_chunks = core.data.config.MAP_CHUNKS

    req_n = current_chunks
    actual_seed = seed_pattern or 'DEFAULT'

    target_chunks = max(1, req_n)
    self.game.logger.info(f'[ProceduralGenerator] Seed: {actual_seed} | Target Chunks: {target_chunks} - {CHUNK_SIZE}x{CHUNK_SIZE}')
    self._world_seed_str = str(actual_seed)
    random.seed(actual_seed)

    if not os.path.exists(self.output_folder):
      os.makedirs(self.output_folder)

    (self.chunk_path, all_cells, self.active_chunks,
     self.connections_grid, self.grid_w, self.grid_h,
     island_start_chunk, self.military_chunk,
     self.isolated_island_chunks) = self._generate_evolving_island_path(target_chunks)

    spawn_lobby = getattr(core.data.config, 'SPAWN_LOBBY_CHUNK', True)
    spawn_military = getattr(core.data.config, 'SPAWN_MILITARY_CHUNK', True)

    if not spawn_military:
        self.military_chunk = None

    if spawn_lobby:
        # Find a cardinal neighbor directly adjacent to island_start_chunk to place the Lobby chunk
        sx, sy = island_start_chunk
        candidate_dirs = [(-1, 0), (0, -1), (1, 0), (0, 1)]
        chosen_dir = None
        for dx, dy in candidate_dirs:
          if (sx + dx, sy + dy) not in self.active_chunks:
            chosen_dir = (dx, dy)
            break

        if not chosen_dir:
          for c in all_cells:
            if c != self.military_chunk:
              for dx, dy in candidate_dirs:
                if (c[0] + dx, c[1] + dy) not in self.active_chunks:
                  sx, sy = c
                  chosen_dir = (dx, dy)
                  break
              if chosen_dir:
                break

        if not chosen_dir:
          chosen_dir = (1, 0)
          sx, sy = self.grid_w - 1, 0

        cand_lx = sx + chosen_dir[0]
        cand_ly = sy + chosen_dir[1]

        shift_x = 1 if cand_lx < 0 else 0
        shift_y = 1 if cand_ly < 0 else 0

        if shift_x > 0 or shift_y > 0:
          self.chunk_path = [(c[0] + shift_x, c[1] + shift_y) for c in self.chunk_path]
          all_cells = [(c[0] + shift_x, c[1] + shift_y) for c in all_cells]
          self.active_chunks = {(c[0] + shift_x, c[1] + shift_y) for c in self.active_chunks}
          self.isolated_island_chunks = {(c[0] + shift_x, c[1] + shift_y) for c in self.isolated_island_chunks}
          island_start_chunk = (island_start_chunk[0] + shift_x, island_start_chunk[1] + shift_y)
          if self.military_chunk:
              self.military_chunk = (self.military_chunk[0] + shift_x, self.military_chunk[1] + shift_y)

          old_grid = self.connections_grid
          old_h = len(old_grid)
          old_w = len(old_grid[0]) if old_h > 0 else 0
          new_grid_w = old_w + shift_x
          new_grid_h = old_h + shift_y

          def _empty_conn():
            return {
                'top': False, 'bottom': False, 'left': False, 'right': False,
                'top_type': 'asphalt', 'bottom_type': 'asphalt',
                'left_type': 'asphalt', 'right_type': 'asphalt',
                'l2_top': False, 'l2_bottom': False, 'l2_left': False, 'l2_right': False,
                'l3_top': False, 'l3_bottom': False, 'l3_left': False, 'l3_right': False
            }

          new_conns = [[_empty_conn() for _ in range(new_grid_w)] for _ in range(new_grid_h)]
          for y in range(old_h):
            for x in range(old_w):
              new_conns[y + shift_y][x + shift_x] = old_grid[y][x]

          self.connections_grid = new_conns
          self.grid_w = new_grid_w
          self.grid_h = new_grid_h

        lobby_gx = cand_lx + shift_x
        lobby_gy = cand_ly + shift_y
        self.lobby_chunk = (lobby_gx, lobby_gy)
        self.active_chunks.add(self.lobby_chunk)

        needed_w = max(self.grid_w, lobby_gx + 1)
        needed_h = max(self.grid_h, lobby_gy + 1)
        for y in range(len(self.connections_grid)):
          while len(self.connections_grid[y]) < needed_w:
            self.connections_grid[y].append({
                'top': False, 'bottom': False, 'left': False, 'right': False,
                'top_type': 'asphalt', 'bottom_type': 'asphalt',
                'left_type': 'asphalt', 'right_type': 'asphalt',
                'l2_top': False, 'l2_bottom': False, 'l2_left': False, 'l2_right': False,
                'l3_top': False, 'l3_bottom': False, 'l3_left': False, 'l3_right': False
            })
        while len(self.connections_grid) < needed_h:
          self.connections_grid.append([{
              'top': False, 'bottom': False, 'left': False, 'right': False,
              'top_type': 'asphalt', 'bottom_type': 'asphalt',
              'left_type': 'asphalt', 'right_type': 'asphalt',
              'l2_top': False, 'l2_bottom': False, 'l2_left': False, 'l2_right': False,
              'l3_top': False, 'l3_bottom': False, 'l3_left': False, 'l3_right': False
          } for _ in range(needed_w)])

        self.grid_w = needed_w
        self.grid_h = needed_h

        for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
          nx, ny = lobby_gx + dx, lobby_gy + dy
          if (nx, ny) in self.active_chunks and (nx, ny) != self.lobby_chunk:
            self._link_conns(
                self.connections_grid,
                lobby_gx,
                lobby_gy,
                nx,
                ny,
                link_l1=False,
                link_l2=True,
                link_l3=True
            )
    else:
        self.lobby_chunk = None

    start_at_lobby = spawn_lobby and getattr(core.data.config, 'START_AT_THE_LOBBY', True)
    if start_at_lobby and self.lobby_chunk:
        self.start_chunk = self.lobby_chunk
    else:
        port_candidates = [
            c for c in all_cells 
            if c != getattr(self, 'military_chunk', None) and c != getattr(self, 'lobby_chunk', None)
        ]
        if port_candidates:
            self.start_chunk = random.choice(port_candidates)
        else:
            self.start_chunk = island_start_chunk

    mil_coord = self.military_chunk

    intermediate = [c for c in all_cells if c != mil_coord]
    non_start = [c for c in intermediate if c != island_start_chunk]
    random.shuffle(non_start)

    num_forest = max(0, int(len(non_start) * 0.40)) if non_start else 0
    self.forest_chunks = set(non_start[:num_forest])
    self.urban_chunks = set(non_start[num_forest:])
    self.urban_chunks.add(island_start_chunk)

    num_urban = max(1, len(self.urban_chunks))

    gen_structures = getattr(core.data.config, 'GENERATE_STRUCTURES', True)
    bldg_per_chunk = max(0, int(getattr(core.data.config, 'MAP_TEMPLATE_BUILDING', 18))) if gen_structures else 0
    bunker_per_chunk = max(0, int(getattr(core.data.config, 'MAP_TEMPLATE_BUNKER', 2))) if gen_structures else 0
    dungeon_per_chunk = max(0, int(getattr(core.data.config, 'MAP_TEMPLATE_DUNGEON', 2))) if gen_structures else 0

    self.global_building_limits = {
        'Building': num_urban * bldg_per_chunk,
    }

    self.global_l2_limits = {
        'Bunker': num_urban * bunker_per_chunk,
        'Dungeon': num_urban * dungeon_per_chunk,
    }

    self.global_l3_limits = {
        'Bunker': num_urban * bunker_per_chunk,
        'Dungeon': num_urban * dungeon_per_chunk,
    }

    self.military_deck = []
    for t_name in list(self.templates.keys()):
      low = t_name.lower()
      if 'military' in low or low.startswith('military_'):
        self.military_deck.append(t_name)

    self.heli_template = next(
        (t for t in self.categorized_templates.get('Heli', [])), None
    )
    self.mil_petrol_template = next(
        (t for t in self.categorized_templates.get('Petrol', [])), None
    )

    military_l3_deck = [t for t in self.l3_templates if 'military' in t.lower()]
    for cat in ['Bunker', 'Dungeon']:
        for t in self.categorized_l3_templates.get(cat, []):
            if 'military' in t.lower() and t not in military_l3_deck:
                military_l3_deck.append(t)

    global_deck = []
    for category, limit in self.global_building_limits.items():
      if category in ('Cave', 'Military', 'Heli', 'Lobby', 'Port'):
        continue
      available = [
          t for t in self.categorized_templates.get(category, [])
          if 'military' not in t.lower() and 'lobby' not in t.lower() and 'port' not in t.lower()
      ]
      if not available:
        continue
      pool = list(available)
      random.shuffle(pool)
      for _ in range(limit):
        if not pool:
          pool = list(available)
          random.shuffle(pool)
        if pool:
          global_deck.append(pool.pop())
    random.shuffle(global_deck)

    global_l2_deck = []
    for category, limit in self.global_l2_limits.items():
      available = self.categorized_l2_templates.get(category, [])
      if not available:
        continue
      pool = list(available)
      random.shuffle(pool)
      for _ in range(limit):
        if not pool:
          pool = list(available)
          random.shuffle(pool)
        if pool:
          global_l2_deck.append(pool.pop())
    if gen_structures and self.l2_templates:
      global_l2_deck.extend(self.l2_templates)
    random.shuffle(global_l2_deck)

    global_l3_deck = []
    for category, limit in self.global_l3_limits.items():
      available = self.categorized_l3_templates.get(category, [])
      if not available:
        continue
      pool = list(available)
      random.shuffle(pool)
      for _ in range(limit):
        if not pool:
          pool = list(available)
          random.shuffle(pool)
        if pool:
          global_l3_deck.append(pool.pop())
    if gen_structures and self.l3_templates:
      global_l3_deck.extend(self.l3_templates)
    random.shuffle(global_l3_deck)

    self.chunk_priority_map = {coord: [] for coord in all_cells}
    self.chunk_l2_priority_map = {coord: [] for coord in all_cells}
    self.chunk_l3_priority_map = {coord: [] for coord in all_cells}

    if self.lobby_chunk:
      self.chunk_priority_map[self.lobby_chunk] = []
      if gen_structures:
        l2_cands = [
            t for t in (
                self.categorized_l2_templates.get('Bunker', [])
                + self.categorized_l2_templates.get('Dungeon', [])
                + self.l2_templates
            )
            if 'lobby' not in t.lower()
        ]
        self.chunk_l2_priority_map[self.lobby_chunk] = random.sample(l2_cands, min(2, len(l2_cands))) if l2_cands else []

        l3_cands = [
            t for t in (
                self.categorized_l3_templates.get('Bunker', [])
                + self.categorized_l3_templates.get('Dungeon', [])
                + self.l3_templates
            )
            if 'lobby' not in t.lower()
        ]
        self.chunk_l3_priority_map[self.lobby_chunk] = random.sample(l3_cands, min(2, len(l3_cands))) if l3_cands else []
      else:
        self.chunk_l2_priority_map[self.lobby_chunk] = []
        self.chunk_l3_priority_map[self.lobby_chunk] = []

    if gen_structures and spawn_military and self.military_chunk:
      if military_l3_deck:
        self.chunk_l3_priority_map[self.military_chunk].extend(military_l3_deck)
      if self.military_deck:
        self.chunk_priority_map[self.military_chunk].extend(self.military_deck)
      if self.heli_template:
        self.chunk_priority_map[self.military_chunk].append(self.heli_template)
      if self.mil_petrol_template:
        self.chunk_priority_map[self.military_chunk].append(self.mil_petrol_template)

    cave_temps = [t for t in self.categorized_templates.get('Cave', []) if 'l2' not in t.lower() and 'l3' not in t.lower()]
    if not cave_temps:
      cave_temps = self.categorized_templates.get('Cave', [])
    if cave_temps:
      for coord in all_cells:
        self.chunk_priority_map[coord].append(random.choice(cave_temps))

    # Spawn Petrol far from Urban areas: 1 per Forest chunk (never in Lobby or Military)
    if gen_structures:
      petrol_temps = [
          t for t in self.categorized_templates.get('Petrol', [])
          if 'military' not in t.lower() and 'lobby' not in t.lower()
      ]
      if petrol_temps:
        for f_coord in self.forest_chunks:
          if (not self.lobby_chunk or f_coord != self.lobby_chunk) and (not self.military_chunk or f_coord != self.military_chunk):
            self.chunk_priority_map[f_coord].append(random.choice(petrol_temps))

    # Pure Urban buildings assigned densely to urban chunks
    urban_list = [c for c in self.urban_chunks if c != mil_coord]
    if urban_list and global_deck:
      idx = 0
      for tmpl in global_deck:
        self.chunk_priority_map[urban_list[idx]].append(tmpl)
        idx = (idx + 1) % len(urban_list)

    if urban_list and global_l2_deck:
      idx = 0
      for tmpl in global_l2_deck:
        self.chunk_l2_priority_map[urban_list[idx]].append(tmpl)
        idx = (idx + 1) % len(urban_list)

    if urban_list and global_l3_deck:
      idx = 0
      for tmpl in global_l3_deck:
        self.chunk_l3_priority_map[urban_list[idx]].append(tmpl)
        idx = (idx + 1) % len(urban_list)

    # Connect some random eligible urban chunks with asphalt bridges
    self.atoll_chunks = set()
    target_atolls = max(0, int(getattr(core.data.config, 'MAP_ATOLLS', 2)))

    # Connect urban islands to the next eligible urban chunk (0, 1, or 2 connector atolls via BFS)
    DIRS = [(1, 0, 'right'), (-1, 0, 'left'), (0, 1, 'bottom'), (0, -1, 'top')]

    def _is_eligible_urban(coord):
      return (
          coord in self.urban_chunks
          and coord not in self.forest_chunks
          and coord != self.military_chunk
          and coord != self.lobby_chunk
          and coord not in self.atoll_chunks
      )

    def _get_l1_component(start_coord):
      comp = {start_coord}
      q = [start_coord]
      while q:
        cx_c, cy_c = q.pop(0)
        if not (0 <= cy_c < len(self.connections_grid) and 0 <= cx_c < len(self.connections_grid[0])):
          continue
        cell_conns = self.connections_grid[cy_c][cx_c]
        for dx, dy, dkey in DIRS:
          if cell_conns.get(dkey, False):
            nxt = (cx_c + dx, cy_c + dy)
            if nxt in self.active_chunks and nxt not in comp:
              comp.add(nxt)
              q.append(nxt)
      return comp

    def _ensure_grid_bounds(tx, ty):
      needed_w = max(self.grid_w, tx + 1)
      needed_h = max(self.grid_h, ty + 1)
      if needed_w == self.grid_w and needed_h == self.grid_h:
        return

      def _blank_conn():
        return {
            'top': False, 'bottom': False, 'left': False, 'right': False,
            'top_type': 'asphalt', 'bottom_type': 'asphalt',
            'left_type': 'asphalt', 'right_type': 'asphalt',
            'l2_top': False, 'l2_bottom': False, 'l2_left': False, 'l2_right': False,
            'l3_top': False, 'l3_bottom': False, 'l3_left': False, 'l3_right': False
        }

      for row in self.connections_grid:
        while len(row) < needed_w:
          row.append(_blank_conn())
      while len(self.connections_grid) < needed_h:
        self.connections_grid.append([_blank_conn() for _ in range(needed_w)])
      self.grid_w = needed_w
      self.grid_h = needed_h

    atoll_l2_pool = [
        t for t in (
            self.categorized_l2_templates.get('Bunker', [])
            + self.categorized_l2_templates.get('Dungeon', [])
            + self.l2_templates
        )
        if 'lobby' not in t.lower()
    ]
    atoll_l3_pool = [
        t for t in (
            self.categorized_l3_templates.get('Bunker', [])
            + self.categorized_l3_templates.get('Dungeon', [])
            + self.l3_templates
        )
        if 'lobby' not in t.lower()
    ]

    if not gen_structures:
      atoll_l2_pool = []
      atoll_l3_pool = []

    urban_islands = [
        c for c in sorted(self.isolated_island_chunks)
        if _is_eligible_urban(c)
    ]
    random.shuffle(urban_islands)

    for c1 in urban_islands:
      comp_c1 = _get_l1_component(c1)
      max_bridge_atolls = min(2, max(0, target_atolls - len(self.atoll_chunks)))
      # Find minimal-atoll path (respecting remaining MAP_ATOLLS budget) to another eligible urban chunk
      bfs_q = [(c1, [])]
      visited_empty = {c1}
      found_paths = []
      best_atoll_len = None

      while bfs_q:
        curr, atolls = bfs_q.pop(0)
        if best_atoll_len is not None and len(atolls) > best_atoll_len:
          break

        shuffled_dirs = list(DIRS)
        random.shuffle(shuffled_dirs)
        for dx, dy, _ in shuffled_dirs:
          nxt = (curr[0] + dx, curr[1] + dy)
          if nxt in self.active_chunks:
            if _is_eligible_urban(nxt) and nxt not in comp_c1:
              best_atoll_len = len(atolls)
              found_paths.append((c1, atolls, nxt))
          else:
            if len(atolls) < max_bridge_atolls and 0 <= nxt[0] <= self.grid_w and 0 <= nxt[1] <= self.grid_h:
              if nxt not in visited_empty:
                visited_empty.add(nxt)
                bfs_q.append((nxt, atolls + [nxt]))

      if not found_paths:
        continue

      ch1, chosen_atolls, ch2 = random.choice(found_paths)
      chain = [ch1] + chosen_atolls + [ch2]

      for atoll_coord in chosen_atolls:
        ax, ay = atoll_coord
        _ensure_grid_bounds(ax, ay)
        if atoll_coord not in self.active_chunks:
          self.active_chunks.add(atoll_coord)
          self.atoll_chunks.add(atoll_coord)
          self.chunk_priority_map[atoll_coord] = []
          self.chunk_l2_priority_map[atoll_coord] = (
              random.sample(atoll_l2_pool, min(2, len(atoll_l2_pool))) if atoll_l2_pool else []
          )
          self.chunk_l3_priority_map[atoll_coord] = (
              random.sample(atoll_l3_pool, min(2, len(atoll_l3_pool))) if atoll_l3_pool else []
          )

      for idx_node in range(len(chain) - 1):
        a = chain[idx_node]
        b = chain[idx_node + 1]
        is_atoll_link = (a in self.atoll_chunks) or (b in self.atoll_chunks)
        self._link_conns(
            self.connections_grid, a[0], a[1], b[0], b[1],
            road_type='asphalt_bridge',
            link_l1=True,
            link_l2=is_atoll_link,
            link_l3=is_atoll_link
        )

      for atoll_coord in chosen_atolls:
        ax, ay = atoll_coord
        for dx, dy, _ in DIRS:
          adj = (ax + dx, ay + dy)
          if adj in self.active_chunks:
            self._link_conns(
                self.connections_grid, ax, ay, adj[0], adj[1],
                link_l1=False, link_l2=True, link_l3=True
            )

    def _is_sand_linkable(coord):
      return (
          coord in self.active_chunks
          and coord != self.lobby_chunk
          and coord != self.military_chunk
      )

    # Place remaining Atolls up to MAP_ATOLLS, prioritizing cells that bridge disconnected islands/continents
    remaining_atolls = max(0, target_atolls - len(self.atoll_chunks))
    for _ in range(remaining_atolls):
      comp_map = {}
      comp_id = 0
      for c in sorted(c for c in self.active_chunks if _is_sand_linkable(c)):
        if c not in comp_map:
          for member in _get_l1_component(c):
            comp_map[member] = comp_id
          comp_id += 1

      candidate_cells = set()
      for vx in range(self.grid_w):
        for vy in range(self.grid_h):
          if (vx, vy) not in self.active_chunks:
            candidate_cells.add((vx, vy))
      for cx_c, cy_c in self.active_chunks:
        for dx, dy, _ in DIRS:
          nx, ny = cx_c + dx, cy_c + dy
          if nx >= 0 and ny >= 0 and (nx, ny) not in self.active_chunks:
            candidate_cells.add((nx, ny))

      if not candidate_cells:
        break

      scored = []
      for cand in candidate_cells:
        cx_a, cy_a = cand
        link_nbrs = []
        any_nbrs = 0
        for dx, dy, _ in DIRS:
          adj = (cx_a + dx, cy_a + dy)
          if adj in self.active_chunks:
            any_nbrs += 1
            if _is_sand_linkable(adj):
              link_nbrs.append(adj)

        distinct_comps = len({comp_map[n] for n in link_nbrs if n in comp_map})
        inside_bbox = 1 if (0 <= cx_a < self.grid_w and 0 <= cy_a < self.grid_h) else 0
        has_link_nbr = 1 if link_nbrs else 0
        has_any_nbr = 1 if any_nbrs > 0 else 0
        scored.append((
            distinct_comps,
            has_link_nbr,
            inside_bbox,
            len(link_nbrs),
            has_any_nbr,
            random.random(),
            cand
        ))

      scored.sort(reverse=True)
      chosen_atoll = scored[0][-1]
      ax, ay = chosen_atoll
      _ensure_grid_bounds(ax, ay)

      self.active_chunks.add(chosen_atoll)
      self.atoll_chunks.add(chosen_atoll)
      self.chunk_priority_map[chosen_atoll] = []
      self.chunk_l2_priority_map[chosen_atoll] = (
          random.sample(atoll_l2_pool, min(2, len(atoll_l2_pool))) if atoll_l2_pool else []
      )
      self.chunk_l3_priority_map[chosen_atoll] = (
          random.sample(atoll_l3_pool, min(2, len(atoll_l3_pool))) if atoll_l3_pool else []
      )

      for dx, dy, dkey in DIRS:
        adj = (ax + dx, ay + dy)
        if adj in self.active_chunks:
          link_l1_sand = _is_sand_linkable(adj) and not self.connections_grid[ay][ax].get(dkey, False)
          self._link_conns(
              self.connections_grid, ax, ay, adj[0], adj[1],
              road_type='sand_bridge', link_l1=link_l1_sand, link_l2=True, link_l3=True
          )

    # Interconnect atolls with adjacent continents, islands, and other atolls on L1 via drunkard sand paths
    for ix, iy in sorted(self.atoll_chunks):
      if not _is_sand_linkable((ix, iy)):
        continue
      for dx, dy, dkey in DIRS:
        adj = (ix + dx, iy + dy)
        if not _is_sand_linkable(adj):
          continue
        if not self.connections_grid[iy][ix].get(dkey, False):
          self._link_conns(
              self.connections_grid, ix, iy, adj[0], adj[1],
              road_type='sand_bridge', link_l1=True, link_l2=True, link_l3=True
          )

    # Ensure any remaining separate L1 components (excluding lobby and military) interconnect via sand_bridge
    all_linkable = sorted(c for c in self.active_chunks if _is_sand_linkable(c))
    if all_linkable:
      while True:
        comp_map = {}
        comp_id = 0
        for c in all_linkable:
          if c not in comp_map:
            for member in _get_l1_component(c):
              comp_map[member] = comp_id
            comp_id += 1
        if comp_id <= 1:
          break

        cross_edges = []
        for cx_c, cy_c in all_linkable:
          for dx, dy, dkey in DIRS:
            adj = (cx_c + dx, cy_c + dy)
            if _is_sand_linkable(adj) and comp_map.get((cx_c, cy_c)) != comp_map.get(adj):
              cross_edges.append(((cx_c, cy_c), adj))
        if not cross_edges:
          break
        a, b = random.choice(cross_edges)
        self._link_conns(
            self.connections_grid, a[0], a[1], b[0], b[1],
            road_type='sand_bridge', link_l1=True, link_l2=False, link_l3=False
        )

    self.game.generator = self
    self.generated_chunks = set()

    for (gx, gy) in self.active_chunks:
      self.generate_chunk_on_demand(gx, gy)

    if getattr(core.data.config, 'GENERATE_IMAGES', True):
      self.game.logger.info("[ProceduralGenerator] Generating world map JPG images...")
      self.export_world_images_async((1, 2, 3))

    try:
      with open(macro_meta_path, 'w') as f:
        json.dump(
            {
                'grid_w': self.grid_w,
                'grid_h': self.grid_h,
                'active_chunks': [list(c) for c in self.active_chunks],
                'isolated_island_chunks': [list(c) for c in self.isolated_island_chunks],
                'chunk_path': self.chunk_path,
                'start_chunk': list(self.start_chunk),
                'lobby_chunk': list(self.lobby_chunk) if self.lobby_chunk else None,
                'military_chunk': list(self.military_chunk) if self.military_chunk else None,
                'connections_grid': self.connections_grid,
                'chunk_priority_map': {
                    f'{k[0]}_{k[1]}': v
                    for k, v in self.chunk_priority_map.items()
                },
                'chunk_l2_priority_map': {
                    f'{k[0]}_{k[1]}': v
                    for k, v in self.chunk_l2_priority_map.items()
                },
                'chunk_l3_priority_map': {
                    f'{k[0]}_{k[1]}': v
                    for k, v in self.chunk_l3_priority_map.items()
                },
                'forest_chunks': [list(c) for c in self.forest_chunks],
                'urban_chunks': [list(c) for c in self.urban_chunks],
                'atoll_chunks': [list(c) for c in self.atoll_chunks],
                'world_seed': getattr(self, '_world_seed_str', 'DEFAULT'),
                'generated_chunks': [list(c) for c in self.generated_chunks],
            },
            f,
            indent=4,
        )
    except Exception as e:
      self.game.logger.info(f'Error saving macro_world.json: {e}')

    start_gx, start_gy = self.start_chunk
    return f'map_L1_{start_gx}_{start_gy}_map.csv'

  def discover_new_isolated_island(self):
    all_x = [c[0] for c in self.active_chunks]
    all_y = [c[1] for c in self.active_chunks]
    min_x = min(all_x) if all_x else 0
    max_x = max(all_x) if all_x else 1
    min_y = min(all_y) if all_y else 0
    max_y = max(all_y) if all_y else 1

    found_coord = None
    for radius in range(1, 10):
        candidates = []
        for dx in range(-radius, radius + 1):
            for dy in range(-radius, radius + 1):
                gx = max(0, min_x + dx + random.randint(0, 2))
                gy = max(0, min_y + dy + random.randint(0, 2))
                coord = (gx, gy)
                if coord not in self.active_chunks:
                    has_cardinal_neighbor = any(
                        (gx + ox, gy + oy) in self.active_chunks
                        for ox, oy in [(-1, 0), (1, 0), (0, -1), (0, 1)]
                    )
                    candidates.append((has_cardinal_neighbor, coord))
        if candidates:
            candidates.sort(key=lambda c: c[0])
            found_coord = candidates[0][1]
            break

    if not found_coord:
        found_coord = (max_x + 2, max_y + 2)

    new_gx, new_gy = found_coord

    needed_w = max(self.grid_w, new_gx + 1)
    needed_h = max(self.grid_h, new_gy + 1)

    def _empty_conn():
        return {
            'top': False, 'bottom': False, 'left': False, 'right': False,
            'top_type': 'asphalt', 'bottom_type': 'asphalt',
            'left_type': 'asphalt', 'right_type': 'asphalt',
            'l2_top': False, 'l2_bottom': False, 'l2_left': False, 'l2_right': False,
            'l3_top': False, 'l3_bottom': False, 'l3_left': False, 'l3_right': False
        }

    for y in range(len(self.connections_grid)):
        while len(self.connections_grid[y]) < needed_w:
            self.connections_grid[y].append(_empty_conn())

    while len(self.connections_grid) < needed_h:
        self.connections_grid.append([_empty_conn() for _ in range(needed_w)])

    self.grid_w = needed_w
    self.grid_h = needed_h

    self.active_chunks.add(found_coord)
    self.isolated_island_chunks.add(found_coord)

    is_forest = random.random() < 0.5
    if is_forest:
        self.forest_chunks.add(found_coord)
    else:
        self.urban_chunks.add(found_coord)

    self.chunk_priority_map[found_coord] = []
    self.chunk_l2_priority_map[found_coord] = []
    self.chunk_l3_priority_map[found_coord] = []

    caves = [t for t in self.categorized_templates.get('Cave', []) if 'l2' not in t.lower() and 'l3' not in t.lower()]
    if caves:
        self.chunk_priority_map[found_coord].append(random.choice(caves))

    gen_structures = getattr(core.data.config, 'GENERATE_STRUCTURES', True)
    if gen_structures:
        if is_forest:
            petrols = [t for t in self.categorized_templates.get('Petrol', []) if 'military' not in t.lower() and 'lobby' not in t.lower()]
            if petrols:
                self.chunk_priority_map[found_coord].append(random.choice(petrols))
        else:
            bldg_cnt = max(0, int(getattr(core.data.config, 'MAP_TEMPLATE_BUILDING', 18)))
            buildings = [t for t in self.categorized_templates.get('Building', []) if 'military' not in t.lower() and 'lobby' not in t.lower() and 'port' not in t.lower()]
            if buildings and bldg_cnt > 0:
                for _ in range(random.randint(max(1, bldg_cnt // 4), max(1, bldg_cnt // 2))):
                    self.chunk_priority_map[found_coord].append(random.choice(buildings))

        if getattr(core.data.config, 'MAP_TEMPLATE_BUNKER', 2) > 0 or getattr(core.data.config, 'MAP_TEMPLATE_DUNGEON', 2) > 0:
            l2_cands = self.categorized_l2_templates.get('Bunker', []) + self.categorized_l2_templates.get('Dungeon', [])
            if l2_cands:
                self.chunk_l2_priority_map[found_coord].append(random.choice(l2_cands))

            l3_cands = self.categorized_l3_templates.get('Bunker', []) + self.categorized_l3_templates.get('Dungeon', [])
            if l3_cands:
                self.chunk_l3_priority_map[found_coord].append(random.choice(l3_cands))

    self.generate_chunk_on_demand(new_gx, new_gy)

    if getattr(core.data.config, 'GENERATE_IMAGES', True):
      for layer_idx in (1, 2, 3):
        self.export_world_image(layer_idx, f"map_L{layer_idx}.jpg")

    macro_meta_path = os.path.join(self.output_folder, 'macro_world.json')
    try:
        with open(macro_meta_path, 'w') as f:
            json.dump(
                {
                    'grid_w': self.grid_w,
                    'grid_h': self.grid_h,
                    'active_chunks': [list(c) for c in self.active_chunks],
                    'isolated_island_chunks': [list(c) for c in self.isolated_island_chunks],
                    'chunk_path': self.chunk_path,
                    'start_chunk': list(self.start_chunk),
                    'lobby_chunk': list(self.lobby_chunk) if self.lobby_chunk else None,
                    'military_chunk': list(self.military_chunk) if self.military_chunk else None,
                    'connections_grid': self.connections_grid,
                    'chunk_priority_map': {
                        f'{k[0]}_{k[1]}': v
                        for k, v in self.chunk_priority_map.items()
                    },
                    'chunk_l2_priority_map': {
                        f'{k[0]}_{k[1]}': v
                        for k, v in self.chunk_l2_priority_map.items()
                    },
                    'chunk_l3_priority_map': {
                        f'{k[0]}_{k[1]}': v
                        for k, v in self.chunk_l3_priority_map.items()
                    },
                    'forest_chunks': [list(c) for c in self.forest_chunks],
                    'urban_chunks': [list(c) for c in self.urban_chunks],
                    'atoll_chunks': [list(c) for c in getattr(self, 'atoll_chunks', set())],
                    'world_seed': getattr(self, '_world_seed_str', 'DEFAULT'),
                    'generated_chunks': [list(c) for c in self.generated_chunks],
                },
                f,
                indent=4,
            )
    except Exception as e:
        self.game.logger.info(f'Error updating macro_world.json: {e}')

    return new_gx, new_gy

  def generate_chunk_on_demand(self, gx, gy):
    if not hasattr(self, '_chunk_gen_lock'):
      self._chunk_gen_lock = threading.Lock()
    if not hasattr(self, '_pregen_inflight'):
      self._pregen_inflight = set()

    with self._chunk_gen_lock:
      if (gx, gy) in self.generated_chunks or (gx, gy) not in self.active_chunks:
        return
      self._generate_chunk_on_demand_locked(gx, gy)

  def pregenerate_neighbor_chunks_async(self, gx, gy):
    """Pre-generates missing neighbor chunk CSVs on a background thread before transition."""
    if not hasattr(self, '_chunk_gen_lock'):
      self._chunk_gen_lock = threading.Lock()
    if not hasattr(self, '_pregen_inflight'):
      self._pregen_inflight = set()

    targets = []
    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
      nx, ny = gx + dx, gy + dy
      coord = (nx, ny)
      if coord not in self.active_chunks:
        continue
      csv_path = os.path.join(self.output_folder, f"map_L1_{nx}_{ny}_map.csv")
      if coord in self.generated_chunks and os.path.exists(csv_path):
        continue
      if coord not in self._pregen_inflight:
        self._pregen_inflight.add(coord)
        targets.append(coord)

    if not targets:
      return

    def _worker():
      generated_any = False
      try:
        for nx, ny in targets:
          with self._chunk_gen_lock:
            csv_path = os.path.join(self.output_folder, f"map_L1_{nx}_{ny}_map.csv")
            if (nx, ny) in self.active_chunks and ((nx, ny) not in self.generated_chunks or not os.path.exists(csv_path)):
              self.generated_chunks.discard((nx, ny))
              self._generate_chunk_on_demand_locked(nx, ny)
              generated_any = True
        if generated_any and hasattr(self.game, 'map_manager') and self.game.map_manager:
          self.game.map_manager.refresh_maps()
      finally:
        for coord in targets:
          self._pregen_inflight.discard(coord)

    threading.Thread(target=_worker, daemon=True).start()

  def _generate_chunk_on_demand_locked(self, gx, gy):
    if (gx, gy) in self.generated_chunks or (gx, gy) not in self.active_chunks:
      return

    is_lobby = (getattr(self, 'lobby_chunk', None) == (gx, gy))
    conns_raw = self.connections_grid[gy][gx]
    is_start = ((gx, gy) == self.start_chunk)
    is_military = ((gx, gy) == self.military_chunk)
    is_forest = ((gx, gy) in self.forest_chunks)
    is_isolated = ((gx, gy) in self.isolated_island_chunks)

    conns_l1 = {
        'top': conns_raw.get('top', False),
        'bottom': conns_raw.get('bottom', False),
        'left': conns_raw.get('left', False),
        'right': conns_raw.get('right', False),
        'top_type': conns_raw.get('top_type', 'asphalt'),
        'bottom_type': conns_raw.get('bottom_type', 'asphalt'),
        'left_type': conns_raw.get('left_type', 'asphalt'),
        'right_type': conns_raw.get('right_type', 'asphalt'),
    }

    conns_l2 = {
        'top': conns_raw.get('l2_top', False),
        'bottom': conns_raw.get('l2_bottom', False),
        'left': conns_raw.get('l2_left', False),
        'right': conns_raw.get('l2_right', False),
    }

    conns_l3 = {
        'top': conns_raw.get('l3_top', False),
        'bottom': conns_raw.get('l3_bottom', False),
        'left': conns_raw.get('l3_left', False),
        'right': conns_raw.get('l3_right', False),
    }

    assigned_buildings = self.chunk_priority_map.get((gx, gy), [])
    assigned_l2 = self.chunk_l2_priority_map.get((gx, gy), [])
    assigned_l3 = self.chunk_l3_priority_map.get((gx, gy), [])

    if is_isolated:
      coast_left = coast_right = coast_top = coast_bottom = True
    else:
      coast_left = (not conns_l1['left']) or (conns_l1['left_type'] in ('asphalt_bridge', 'sand_bridge'))
      coast_right = (not conns_l1['right']) or (conns_l1['right_type'] in ('asphalt_bridge', 'sand_bridge'))
      coast_top = (not conns_l1['top']) or (conns_l1['top_type'] in ('asphalt_bridge', 'sand_bridge'))
      coast_bottom = (not conns_l1['bottom']) or (conns_l1['bottom_type'] in ('asphalt_bridge', 'sand_bridge'))

    c_w = self.chunk_size
    c_h = self.chunk_size

    chunk_data = self._generate_chunk_data(
        gx,
        gy,
        conns_l1,
        is_start=is_start,
        assigned_templates=assigned_buildings,
        assigned_l2_templates=assigned_l2,
        assigned_l3_templates=assigned_l3,
        allow_buildings=(not is_forest or bool(assigned_buildings)),
        force_forest=is_forest,
        cell_w=c_w,
        cell_h=c_h,
        coast_left=coast_left,
        coast_right=coast_right,
        coast_top=coast_top,
        coast_bottom=coast_bottom,
        conns_l2=conns_l2,
        conns_l3=conns_l3,
    )

    l1_layers = {
        k: chunk_data[k]
        for k in ['base', 'ground', 'spawn', 'roof', 'light', 'protected_mask']
        if k in chunk_data
    }
    l2_layers = {
        k.replace('_L2', ''): chunk_data[k]
        for k in chunk_data
        if k.endswith('_L2')
    }
    l3_layers = {
        k.replace('_L3', ''): chunk_data[k]
        for k in chunk_data
        if k.endswith('_L3')
    }

    is_atoll = ((gx, gy) in getattr(self, 'atoll_chunks', set()))
    # If this is the lobby chunk, format L2 & L3 with corridors and spawns, then save
    if not is_lobby:
      self._apply_terrain_smoothing(l1_layers, c_w, c_h)
      self._apply_sand_smoothing(l1_layers, c_w, c_h, 'sand_01')
      self._apply_sand_smoothing(l1_layers, c_w, c_h, 'beach_sand_01')
      self._apply_asphalt_smoothing(l1_layers, c_w, c_h)

      if not is_atoll:
        self._scatter_vehicles(l1_layers, None, c_w, c_h)
      self._scatter_animals(l1_layers, None, c_w, c_h, multiplier=2 if is_forest else 1, is_l2=False)

      if hasattr(self, '_scatter_quest_items'):
        self._scatter_quest_items(l1_layers, None, c_w, c_h, 1)

    # Format Layer 2 (Caves 1) - EXACT SAME SPAWN DENSITY AS L1
    self._connect_l2_drunkards(l2_layers, conns_l2=conns_l2)
    self._enforce_l2_contained_borders(l2_layers, c_w, c_h, conns_l2=conns_l2)
    self._decorate_l2_pathways(l2_layers, c_w, c_h, conns_l2=conns_l2)
    self._populate_l2_spawns(l2_layers)

    if hasattr(self, '_scatter_animals'):
      self._scatter_animals(l2_layers, None, c_w, c_h, multiplier=2 if is_forest else 1, is_l2=False)
    if hasattr(self, '_scatter_npcs_l2'):
      self._scatter_npcs_l2(l2_layers, c_w, c_h, suffix='')
    if hasattr(self, '_scatter_quest_items'):
      self._scatter_quest_items(l2_layers, None, c_w, c_h, 2)

    for y in range(c_h):
        for x in range(c_w):
            if l2_layers['ground'][y][x] in (' ', ''):
                l2_layers['ground'][y][x] = 'dirty_01'
                if l2_layers['base'][y][x] in (' ', '') and not (l2_layers.get('protected_mask') and l2_layers['protected_mask'][y][x] == 1):
                    l2_layers['base'][y][x] = '@'

    # Format Layer 3 (Caves 2) - EXACT SAME SPAWN DENSITY AS L1 AND L2
    self._connect_l2_drunkards(l3_layers, conns_l2=conns_l3)
    self._enforce_l2_contained_borders(l3_layers, c_w, c_h, conns_l2=conns_l3)
    self._decorate_l2_pathways(l3_layers, c_w, c_h, conns_l2=conns_l3)
    self._populate_l2_spawns(l3_layers)

    if hasattr(self, '_scatter_animals'):
      self._scatter_animals(l3_layers, None, c_w, c_h, multiplier=2 if is_forest else 1, is_l2=False)
    if hasattr(self, '_scatter_npcs_l2'):
      self._scatter_npcs_l2(l3_layers, c_w, c_h, suffix='')
    if hasattr(self, '_scatter_quest_items'):
      self._scatter_quest_items(l3_layers, None, c_w, c_h, 3)

    for y in range(c_h):
        for x in range(c_w):
            if l3_layers['ground'][y][x] in (' ', ''):
                l3_layers['ground'][y][x] = 'dirty_01'
                if l3_layers['base'][y][x] in (' ', '') and not (l3_layers.get('protected_mask') and l3_layers['protected_mask'][y][x] == 1):
                    l3_layers['base'][y][x] = '@'

    # Save chunks for all three layers
    self._save_chunk(f'map_L1_{gx}_{gy}', l1_layers)
    self._save_chunk(f'map_L2_{gx}_{gy}', l2_layers)
    self._save_chunk(f'map_L3_{gx}_{gy}', l3_layers)

    self.generated_chunks.add((gx, gy))
    chunk_type_lbl = (
        'MILITARY ISLAND' if is_military else ('ISOLATED ISLAND' if is_isolated else ('ATOLL' if is_atoll else ('FOREST' if is_forest else 'URBAN')))
    )
    self.game.logger.info(
        f'[ProceduralGenerator] Generated {chunk_type_lbl} chunk ({gx},'
        f' {gy}) [Layers 1, 2, 3 - {CHUNK_SIZE}x{CHUNK_SIZE}] successfully.'
    )