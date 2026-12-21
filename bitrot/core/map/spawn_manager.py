# core/map/spawn_manager.py

import math
import queue
import re
import random
import threading
import core.data.config
from core.data.config import *
from core.entities.animal.animal import Animal
from core.entities.animal.animal_loader import AnimalLoader
from core.entities.item.item import Item
from core.entities.npc.npc import NPC
from core.entities.vehicle.vehicle import Vehicle
from core.entities.vehicle.vehicle_data import VehicleData
from core.entities.zombie.zombie import Zombie
from core.placement import find_free_tile
import pygame
import re

NPC_SPAWN_RADIUS = 70 * TILE_SIZE
NPC_DESPAWN_RADIUS = 80 * TILE_SIZE
NPC_MIN_SPAWN_DIST = 50 * TILE_SIZE

def _is_water_or_petrol_tile(char, defs):
  if not char or char == ' ':
    return False
  c_low = str(char).lower()
  if 'water' in c_low or 'petrol' in c_low:
    return True
  t_def = defs.get(char)
  if t_def:
    n_low = str(t_def.get('name', '')).lower()
    if 'water' in n_low or 'petrol' in n_low:
      return True
  return False


def _is_open_spawn_cell(game, m_data, g_data, defs, gx, gy, target_layer, curr_layer):
  if not m_data or not (1 <= gy < len(m_data) - 1 and 1 <= gx < len(m_data[gy]) - 1):
    return False

  if g_data:
    if not (0 <= gy < len(g_data) and 0 <= gx < len(g_data[gy])):
      return False
    g_char = str(g_data[gy][gx]).strip()
    if not g_char or g_char in ('@', '#') or _is_water_or_petrol_tile(g_char, defs):
      return False
    if g_char in defs and defs[g_char].get('is_obstacle', False):
      return False

  b_char = str(m_data[gy][gx]).strip()
  if b_char:
    if b_char in ('@', '#') or _is_water_or_petrol_tile(b_char, defs):
      return False
    b_def = defs.get(b_char)
    if b_def and (
        b_def.get('is_obstacle', False)
        or b_def.get('is_statable', False)
        or b_def.get('is_window', False)
        or b_def.get('is_stair', False)
    ):
      return False
    b_low = b_char.lower()
    if any(k in b_low for k in ('door', 'window', 'stair', 'barricad', '_open', '_close', '_broke')):
      return False

  if target_layer == curr_layer:
    tile_rect = pygame.Rect(gx * TILE_SIZE, gy * TILE_SIZE, TILE_SIZE, TILE_SIZE)
    if any(tile_rect.colliderect(ob) for ob in getattr(game, 'obstacles', [])):
      return False
    if target_layer == 1:
      for v in getattr(game, 'vehicles', []):
        if hasattr(v, 'rect') and tile_rect.colliderect(v.rect):
          return False

  return True


def is_walkable_spawn_tile(game, gx, gy, layer=None, strict_dry=False):
  """Returns True if (gx, gy) on target layer is dry, away from water/petrol edges, and not trapped."""
  if not game:
    return True
  curr_layer = getattr(game, 'current_layer_index', 1)
  target_layer = layer if layer is not None else curr_layer

  m_data = getattr(game, 'all_map_layers', {}).get(target_layer)
  if m_data is None and target_layer == curr_layer:
    m_data = getattr(game, 'map_data', None)

  g_data = getattr(game, 'all_ground_layers', {}).get(target_layer)
  if g_data is None and target_layer == curr_layer:
    g_data = getattr(game, 'ground_data', None)

  defs = getattr(getattr(game, 'tile_manager', None), 'definitions', {})

  if not _is_open_spawn_cell(game, m_data, g_data, defs, gx, gy, target_layer, curr_layer):
    return False

  # Reject shoreline / water / petrol edge tiles and verify at least 2 walkable exits
  walkable_cardinals = 0
  for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
    nx, ny = gx + dx, gy + dy
    if g_data:
      if not (0 <= ny < len(g_data) and 0 <= nx < len(g_data[ny])):
        return False
      ng = str(g_data[ny][nx]).strip()
      if not ng or _is_water_or_petrol_tile(ng, defs):
        return False
    if 0 <= ny < len(m_data) and 0 <= nx < len(m_data[ny]):
      nb = str(m_data[ny][nx]).strip()
      if _is_water_or_petrol_tile(nb, defs):
        return False
    if _is_open_spawn_cell(game, m_data, g_data, defs, nx, ny, target_layer, curr_layer):
      walkable_cardinals += 1

  if walkable_cardinals < 2:
    return False

  if strict_dry:
    for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
      nx, ny = gx + dx, gy + dy
      if g_data:
        if not (0 <= ny < len(g_data) and 0 <= nx < len(g_data[ny])):
          return False
        ng = str(g_data[ny][nx]).strip()
        if not ng or _is_water_or_petrol_tile(ng, defs):
          return False
      if 0 <= ny < len(m_data) and 0 <= nx < len(m_data[ny]):
        nb = str(m_data[ny][nx]).strip()
        if _is_water_or_petrol_tile(nb, defs):
          return False

  return True


def find_free_spawn_tile(game, world_x, world_y, layer=None, max_radius=8, occupied_tiles=None):
  """Finds the nearest dry, obstacle-free, non-shoreline tile to (world_x, world_y)."""
  start_gx = int(world_x // TILE_SIZE)
  start_gy = int(world_y // TILE_SIZE)
  occ = occupied_tiles if occupied_tiles is not None else set()

  for strict in (True, False):
    for radius in range(0, max_radius + 1):
      for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
          if radius > 0 and abs(dx) < radius and abs(dy) < radius:
            continue
          gx = start_gx + dx
          gy = start_gy + dy
          if (gx, gy) in occ:
            continue
          if is_walkable_spawn_tile(game, gx, gy, layer=layer, strict_dry=strict):
            occ.add((gx, gy))
            return (gx * TILE_SIZE, gy * TILE_SIZE)
  return None

# =====================================================================
# --- ASYNCHRONOUS SPAWN WORKER (RUNS ON A DEDICATED THREAD) ---
# =====================================================================
class AsyncSpawnManager:

  def __init__(self):
    self.request_queue = queue.Queue()
    self.completed_queue = queue.Queue()
    self.running = True
    self.generation_id = 0
    self._gen_lock = threading.Lock()
    self.worker_thread = threading.Thread(
        target=self._worker_loop, daemon=True
    )
    self.worker_thread.start()

  def stop(self):
    self.running = False
    self.request_queue.put(None)

  def clear_pending(self):
    """Drains queued spawn requests/results and invalidates in-flight worker spawns."""
    with self._gen_lock:
      self.generation_id += 1
    for q in (self.request_queue, self.completed_queue):
      while not q.empty():
        try:
          item = q.get_nowait()
          if item is None:
            q.put(None)
            break
        except queue.Empty:
          break

  def request_spawn(
      self,
      entity_type,
      count=1,
      layer=1,
      target_pos=None,
      obstacles=None,
      map_w=3000,
      map_h=3000,
      view_radius=240,
      player_pos=(0, 0),
  ):
    """Schedules an entity spawn on the background thread."""
    if not self.running:
      return
    with self._gen_lock:
      gen_id = self.generation_id
    req = {
        'type': entity_type,  # 'zombie', 'animal', 'hnpc', 'fnpc', 'npc'
        'count': count,
        'layer': layer,
        'target_pos': target_pos,
        'obstacles': [pygame.Rect(o) for o in (obstacles or [])],
        'map_w': map_w,
        'map_h': map_h,
        'view_radius': view_radius,
        'player_pos': player_pos,
        'gen_id': gen_id,
    }
    self.request_queue.put(req)

  def _worker_loop(self):
    while self.running:
      try:
        req = self.request_queue.get(timeout=0.1)
        if req is None:
          break
        self._process_request(req)
      except queue.Empty:
        continue
      except Exception as e:
        print(f'[AsyncSpawner Worker Error]: {e}')

  def _process_request(self, req):
    e_type = req['type']
    count = req['count']
    layer = req['layer']
    px, py = req['player_pos']
    obstacles = req['obstacles']
    map_w, map_h = req['map_w'], req['map_h']
    view_r = req['view_radius']

    spawn_r = view_r + (10 * TILE_SIZE)

    for _ in range(count):
      pos = req['target_pos']
      if not pos:
        pos = self._find_out_of_sight(px, py, spawn_r, obstacles, map_w, map_h)

      if not pos:
        continue

      spawn_x, spawn_y = pos
      req_gen_id = req.get('gen_id', 0)
      with self._gen_lock:
        if req_gen_id != self.generation_id:
          return
      self.completed_queue.put({
          'type': e_type,
          'x': spawn_x,
          'y': spawn_y,
          'layer': layer,
          'from_marker': req['target_pos'] is not None,
          'gen_id': req_gen_id,
      })

  def _find_out_of_sight(self, px, py, spawn_r, obstacles, map_w, map_h):
    start_angle = random.uniform(0, math.pi * 2)
    steps = 24
    # Spawn right along the outer perimeter (2 to 4 tiles past view radius)
    offsets = [0, TILE_SIZE * 2, TILE_SIZE * 3]

    for r_off in offsets:
      cur_r = max(TILE_SIZE * 5, spawn_r + r_off)
      for i in range(steps):
        angle = start_angle + (i * (2 * math.pi / steps))
        tx = (int(px + math.cos(angle) * cur_r) // TILE_SIZE) * TILE_SIZE
        ty = (int(py + math.sin(angle) * cur_r) // TILE_SIZE) * TILE_SIZE

        if not (0 <= tx < map_w - TILE_SIZE and 0 <= ty < map_h - TILE_SIZE):
          continue

        test_rect = pygame.Rect(tx, ty, TILE_SIZE, TILE_SIZE)
        if any(test_rect.colliderect(ob) for ob in obstacles):
          continue

        return (tx, ty)
    return None

  def flush_to_game(self, game):
    if not hasattr(game, 'player') or not game.player:
      return

    curr_map = getattr(getattr(game, 'map_manager', None), 'current_map_filename', '')
    is_lobby_l1 = False
    m_curr = re.match(r'map_L(\d+)_(\d+)_(\d+)_map\.csv', curr_map)
    if m_curr and getattr(game, 'generator', None) and hasattr(game.generator, 'lobby_chunk'):
      if int(m_curr.group(1)) == 1 and (int(m_curr.group(2)), int(m_curr.group(3))) == game.generator.lobby_chunk:
        is_lobby_l1 = True

    flushed_count = 0
    max_flushes_per_frame = 2

    while not self.completed_queue.empty() and flushed_count < max_flushes_per_frame:
      try:
        item = self.completed_queue.get_nowait()
      except queue.Empty:
        break

      with self._gen_lock:
        if item.get('gen_id', 0) != self.generation_id:
          continue

      flushed_count += 1
      e_type = item['type']
      x, y = item['x'], item['y']
      layer = item['layer']

      if e_type == 'zombie':
        if is_lobby_l1:
          continue
        max_z = getattr(core.data.config, 'MAX_ZOMBIES_GLOBAL', 500)
        max_chunk_z = getattr(core.data.config, 'ZOMBIE_MAX_CHUNK', 6)
        if max_z > 0 and max_chunk_z > 0 and len(game.zombies) < max_z:
          occupied_z = {
              (int(ez.rect.centerx // TILE_SIZE), int(ez.rect.centery // TILE_SIZE))
              for ez in game.zombies
              if not getattr(ez, 'is_dead', False) and getattr(ez, 'layer', 1) == layer
          }
          if getattr(game, 'player', None) and getattr(game, 'current_layer_index', 1) == layer:
            occupied_z.add((int(game.player.rect.centerx // TILE_SIZE), int(game.player.rect.centery // TILE_SIZE)))

          spawn_xy = find_free_spawn_tile(game, x, y, layer=layer, max_radius=6, occupied_tiles=occupied_z)
          if not spawn_xy and not item.get('from_marker', False):
            spawn_xy = get_out_of_sight_spawn_pos(game, layer=layer, occupied_tiles=occupied_z)
          if not spawn_xy:
            continue

          z = Zombie.create_random(spawn_xy[0], spawn_xy[1], layer=layer)
          z.layer = layer
          game.zombies.append(z)

      elif e_type == 'animal':
        max_anim = getattr(core.data.config, 'ANIMAL_MAX_CHUNK', 6)
        if is_lobby_l1:
          continue
        current_anim_count = len(getattr(game, 'active_animals', []))
        if max_anim > 0 and current_anim_count < max_anim:
          occupied_a = {
              (int(a.rect.centerx // TILE_SIZE), int(a.rect.centery // TILE_SIZE))
              for a in getattr(game, 'active_animals', [])
              if not getattr(a, 'is_dead', False) and getattr(a, 'layer', 1) == layer
          }
          spawn_xy = find_free_spawn_tile(game, x, y, layer=layer, max_radius=8, occupied_tiles=occupied_a)
          if not spawn_xy and not item.get('from_marker', False):
            spawn_xy = get_out_of_sight_spawn_pos(game, layer=layer, occupied_tiles=occupied_a)
          if not spawn_xy:
            continue

          a_type = AnimalLoader.get_random_animal_type(layer=layer)
          animal = Animal(spawn_xy[0], spawn_xy[1], a_type, game=game, layer=layer)
          animal.map_filename = curr_map
          if hasattr(game, 'active_animals'):
            game.active_animals.append(animal)
          if hasattr(game, 'items_on_ground'):
            game.items_on_ground.append(animal)

      # Hostile NPC (HNPC)
      elif e_type in ('hnpc'):
        max_npc = getattr(core.data.config, 'MAX_NPCS_GLOBAL', 1500)
        max_npc_chunk = getattr(core.data.config, 'NPC_MAX_CHUNK', 6)
        if max_npc > 0 and max_npc_chunk > 0 and len(game.npcs) < max_npc:
          occupied_n = {
              (int(n.rect.centerx // TILE_SIZE), int(n.rect.centery // TILE_SIZE))
              for n in game.npcs
              if not getattr(n, 'is_dead', False) and getattr(n, 'layer', 1) == layer
          }
          free_pos = find_free_spawn_tile(game, x, y, layer=layer, max_radius=8, occupied_tiles=occupied_n)
          if not free_pos and not item.get('from_marker', False):
            free_pos = get_out_of_sight_spawn_pos(game, layer=layer, occupied_tiles=occupied_n)
          if free_pos:
            npc = NPC(free_pos[0], free_pos[1], game, is_static=False, layer=layer)
            npc.is_friendly = False
            game.npcs.add(npc)

      # Friendly NPC (FNPC)
      elif e_type in ('fnpc'):
        # Never spawn FNPC at L2 or L3
        is_hostile_fallback = layer in (2, 3)
        max_npc = getattr(core.data.config, 'MAX_NPCS_GLOBAL', 1500)
        max_npc_chunk = getattr(core.data.config, 'NPC_MAX_CHUNK', 6)
        if max_npc > 0 and max_npc_chunk > 0 and len(game.npcs) < max_npc:
          occupied_n = {
              (int(n.rect.centerx // TILE_SIZE), int(n.rect.centery // TILE_SIZE))
              for n in game.npcs
              if not getattr(n, 'is_dead', False) and getattr(n, 'layer', 1) == layer
          }
          free_pos = find_free_spawn_tile(game, x, y, layer=layer, max_radius=8, occupied_tiles=occupied_n)
          if not free_pos and not item.get('from_marker', False):
            free_pos = get_out_of_sight_spawn_pos(game, layer=layer, occupied_tiles=occupied_n)
          if free_pos:
            is_static = not is_hostile_fallback
            npc = NPC(free_pos[0], free_pos[1], game, is_static=is_static, layer=layer)
            npc.is_friendly = is_static
            game.npcs.add(npc)

      elif e_type in ('hnpc', 'fnpc'):
        curr_map = getattr(game.map_manager, 'current_map_filename', '')
        match = re.match(r'map_L(\d+)_(\d+)_(\d+)_map\.csv', curr_map)
        if match and getattr(game, 'generator', None):
            layer_num = int(match.group(1))
            curr_coord = (int(match.group(2)), int(match.group(3)))
            if curr_coord == getattr(game.generator, 'lobby_chunk', None) and layer_num == 1:
                continue

        max_npc = getattr(core.data.config, 'MAX_NPCS_GLOBAL', 1500)
        max_npc_chunk = getattr(core.data.config, 'NPC_MAX_CHUNK', 6)
        if max_npc > 0 and max_npc_chunk > 0 and len(game.npcs) < max_npc:
          is_friendly = (e_type == 'fnpc') and (layer == 1)
          npc = NPC(x, y, game, is_static=is_friendly, layer=layer)
          npc.is_friendly = is_friendly

          # Route to layer cache if player changed layers during async generation
          if layer != getattr(game, 'current_layer_index', 1):
              if not hasattr(game, 'layer_npcs'): game.layer_npcs = {}
              game.layer_npcs.setdefault(layer, []).append(npc)
          else:
              game.npcs.add(npc)

# Global instance
async_spawner = AsyncSpawnManager()


# =====================================================================
# --- STANDARD SPAWNER HELPERS ---
# =====================================================================


def get_house_spawn_position(game):
  valid_spawns = []
  layer = game.current_layer_index
  ground_layer = game.all_ground_layers.get(layer)
  base_layer = game.all_map_layers.get(layer)

  if not ground_layer or not base_layer:
    return None

  map_height = len(ground_layer)
  defs = game.tile_manager.definitions

  for y in range(map_height):
    row_width = len(ground_layer[y])
    for x in range(row_width):
      g_char = ground_layer[y][x]
      if g_char and g_char != ' ':
        tile_def = defs.get(g_char)
        ground_name = (
            tile_def.get('name', '').lower() if tile_def else g_char.lower()
        )
        if g_char == 'house_floor_01' or 'house_floor_01' in ground_name:
          if (
              y < len(base_layer)
              and x < len(base_layer[y])
              and base_layer[y][x] == ' '
          ):
            valid_spawns.append((x, y))

  if valid_spawns:
    spawn_grid_x, spawn_grid_y = random.choice(valid_spawns)
    return spawn_grid_x * TILE_SIZE, spawn_grid_y * TILE_SIZE
  return None


def spawn_initial_items(obstacles, item_spawns):
  items_on_ground = []
  occupied_tiles = set((ob.x // TILE_SIZE, ob.y // TILE_SIZE) for ob in obstacles)

  for spawn_data in item_spawns:
    if len(spawn_data) == 3:
      x, y, name = spawn_data
      item = Item.create_from_name(name)
      if item:
        item.rect.topleft = (x, y)
        item.x, item.y = x, y
        item_tile = (x // TILE_SIZE, y // TILE_SIZE)
        stacked = False
        if item.is_stackable():
          for existing in items_on_ground:
            if existing.rect.topleft == (x, y) and existing.can_stack_with(
                item
            ):
              existing.load = (existing.load or 1) + (item.load or 1)
              stacked = True
              break
        if not stacked:
          items_on_ground.append(item)
          occupied_tiles.add(item_tile)
    else:
      pos = spawn_data
      item = Item.generate_random()
      if item:
        item.rect.topleft = pos
        item.x, item.y = pos[0], pos[1]
        item_tile = (item.rect.x // TILE_SIZE, item.rect.y // TILE_SIZE)
        stacked = False
        if item.is_stackable():
          for existing in items_on_ground:
            if existing.rect.topleft == pos and existing.can_stack_with(item):
              existing.load = (existing.load or 1) + (item.load or 1)
              stacked = True
              break
        if not stacked and item_tile not in occupied_tiles:
          items_on_ground.append(item)
          occupied_tiles.add(item_tile)
  return items_on_ground


def _find_spawn_spot_near(
    initial_pos_px,
    occupied_tiles,
    obstacles,
    map_width_px,
    map_height_px,
    max_radius=5,
    game=None,
    layer=None,
):
  start_x_tile = initial_pos_px[0] // TILE_SIZE
  start_y_tile = initial_pos_px[1] // TILE_SIZE
  max_x_tile = (map_width_px or 99999) // TILE_SIZE
  max_y_tile = (map_height_px or 99999) // TILE_SIZE

  def is_physically_free(tx, ty):
    test_rect = pygame.Rect(tx * TILE_SIZE, ty * TILE_SIZE, TILE_SIZE, TILE_SIZE)
    if any(test_rect.colliderect(ob) for ob in obstacles):
      return False
    if game is not None:
      return is_walkable_spawn_tile(game, tx, ty, layer=layer)
    return True

  tile_coord = (start_x_tile, start_y_tile)
  if (
      tile_coord not in occupied_tiles
      and 0 <= tile_coord[0] < max_x_tile
      and 0 <= tile_coord[1] < max_y_tile
  ):
    if is_physically_free(start_x_tile, start_y_tile):
      occupied_tiles.add(tile_coord)
      return (start_x_tile * TILE_SIZE, start_y_tile * TILE_SIZE)

  for radius in range(1, max_radius + 1):
    for i in range(-radius, radius + 1):
      for j in range(-radius, radius + 1):
        if abs(i) < radius and abs(j) < radius:
          continue
        cx = start_x_tile + i
        cy = start_y_tile + j
        if not (0 <= cx < max_x_tile and 0 <= cy < max_y_tile):
          continue
        tc = (cx, cy)
        if tc not in occupied_tiles and is_physically_free(cx, cy):
          occupied_tiles.add(tc)
          return (cx * TILE_SIZE, cy * TILE_SIZE)
  return None


def spawn_initial_animals(obstacles, animal_spawns, items_on_ground, limit=1000, spawns_per_marker=None, map_width_px=None, map_height_px=None, player=None, game=None, layer=1):
    if limit <= 0: return []
    animals = []
    if not animal_spawns: return []

    occupied_tiles = set((ob.x // TILE_SIZE, ob.y // TILE_SIZE) for ob in obstacles)
    for entity in items_on_ground:
        occupied_tiles.add((entity.rect.x // TILE_SIZE, entity.rect.y // TILE_SIZE))
    if player:
        occupied_tiles.add((player.rect.x // TILE_SIZE, player.rect.y // TILE_SIZE))

    spawns_count = spawns_per_marker if spawns_per_marker is not None else 1

    AnimalLoader.load_animals()

    for pos in animal_spawns:
        if len(animals) >= limit:
            break
        for _ in range(spawns_count):
            if len(animals) >= limit:
                break
            spot = _find_spawn_spot_near(
                pos, occupied_tiles, obstacles, map_width_px, map_height_px
            )
            if spot:
                a_type = AnimalLoader.get_random_animal_type(layer=layer)
                if a_type:
                    animal = Animal(spot[0], spot[1], a_type, game=game, layer=layer)
                    animals.append(animal)
            else:
                break
    return animals


def manage_dynamic_npcs(game):
    if not game.player:
        return

    curr_map = getattr(game.map_manager, 'current_map_filename', '')
    match = re.match(r'map_L(\d+)_(\d+)_(\d+)_map\.csv', curr_map)
    if match and getattr(game, 'generator', None):
        layer_num = int(match.group(1))
        curr_coord = (int(match.group(2)), int(match.group(3)))
        if curr_coord == getattr(game.generator, 'lobby_chunk', None) and layer_num == 1:
            return
    
    max_npc_chunk = getattr(core.data.config, 'NPC_MAX_CHUNK', 6)
    max_npc_global = getattr(core.data.config, 'MAX_NPCS_GLOBAL', 1500)
    if max_npc_chunk <= 0 or max_npc_global <= 0 or getattr(core.data.config, 'NPC_SPAWN_CHANCE', 1.0) <= 0.0:
        return

    px, py = game.player.rect.centerx, game.player.rect.centery
    view_radius = getattr(game, 'player_view_radius', 12 * TILE_SIZE)

    # FIX: Despawn radius must be significantly larger than spawn radius (16 tiles away vs 3 tiles)
    despawn_radius = view_radius + (16 * TILE_SIZE)
    despawn_radius_sq = despawn_radius * despawn_radius

    for npc in list(game.npcs):
        if not hasattr(npc, 'layer'):
            npc.layer = 1
        if npc.layer != game.current_layer_index:
            game.layer_npcs.setdefault(npc.layer, []).append(npc)
            game.npcs.remove(npc)
            continue
        
        # Preserve static and friendly NPCs from despawning
        if getattr(npc, 'is_static', False) or getattr(npc, 'is_friendly', False):
            continue

        # Only despawn when player has moved far away
        dist_sq = (npc.rect.centerx - px) ** 2 + (npc.rect.centery - py) ** 2
        if dist_sq > despawn_radius_sq and getattr(npc, 'aggro_timer', 0) <= 0:
            game.npcs.remove(npc)

    curr_layer = game.current_layer_index
    if curr_layer in getattr(game, 'layer_npcs', {}):
        for npc in game.layer_npcs[curr_layer]:
            if npc not in game.npcs:
                game.npcs.add(npc)
        game.layer_npcs[curr_layer] = []

    current_layer_npcs = [n for n in game.npcs if getattr(n, 'layer', 1) == curr_layer and not n.is_dead]
    if len(current_layer_npcs) >= max_npc_chunk:
        return

    # Spawn just outside view boundary (3 tiles away)
    async_spawner.request_spawn(
        'hnpc',
        count=1,
        layer=curr_layer,
        obstacles=getattr(game, 'obstacles', []),
        map_w=getattr(game, 'map_width_pixels', 3000),
        map_h=getattr(game, 'map_height_pixels', 3000),
        view_radius=view_radius + (2 * TILE_SIZE),
        player_pos=(px, py),
    )


def spawn_animals(game, count=None, target_layer=None):
    max_chunk = getattr(core.data.config, 'ANIMAL_MAX_CHUNK', 6)
    if max_chunk <= 0:
        return

    if count is None:
        count = max_chunk
    count = min(count, max_chunk)
    if count <= 0:
        return

    if target_layer is None:
        target_layer = getattr(game, 'current_layer_index', 1)

    px, py = (
        game.player.rect.centerx if game.player else 0,
        game.player.rect.centery if game.player else 0,
    )
    async_spawner.request_spawn(
        'animal',
        count=count,
        layer=target_layer,
        obstacles=getattr(game, 'obstacles', []),
        map_w=getattr(game, 'map_width_pixels', 3000),
        map_h=getattr(game, 'map_height_pixels', 3000),
        view_radius=getattr(game, 'player_view_radius', 240),
        player_pos=(px, py),
    )


def spawn_random_vehicles(game, count=10):
  max_veh = getattr(core.data.config, 'MAX_VEH_CHUNK', 6)
  if count <= 0 or max_veh <= 0:
    return

  if not VehicleData.VEHICLE_TEMPLATES:
    VehicleData.load_templates()
  if not VehicleData.VEHICLE_TEMPLATES:
    return

  layer_idx = game.current_layer_index
  valid_tiles = []
  spawn_layer = getattr(game, 'all_spawn_layers', {}).get(layer_idx)

  if layer_idx != 1:
    return

  curr_map = getattr(getattr(game, 'map_manager', None), 'current_map_filename', '')
  gen = getattr(game, 'generator', None)
  lobby_chunk = getattr(gen, 'lobby_chunk', None) if gen else None
  if lobby_chunk is not None:
    m_curr = re.match(r'map_L(\d+)_(\d+)_(\d+)_map\.csv', curr_map)
    if m_curr and int(m_curr.group(1)) == 1 and (int(m_curr.group(2)), int(m_curr.group(3))) == tuple(lobby_chunk):
      return

  from core.systems.utils import is_lobby_protected_tile

  if spawn_layer:
    h = len(spawn_layer)
    w = len(spawn_layer[0]) if h > 0 else 0
    for y in range(h):
      for x in range(w):
        if spawn_layer[y][x] == 'VEH' and not is_lobby_protected_tile(game, x, y, layer_idx=layer_idx):
          valid_tiles.append((x, y))

  if not valid_tiles:
    map_data = getattr(game, 'all_ground_layers', {}).get(layer_idx, [])
    for y, row in enumerate(map_data):
      for x, char in enumerate(row):
        if is_lobby_protected_tile(game, x, y, layer_idx=layer_idx):
          continue
        t_def = game.tile_manager.definitions.get(char)
        if t_def:
          t_name = t_def.get('name', '').lower()
          if 'road' in t_name or 'dirty_01' in t_name:
            valid_tiles.append((x, y))

  if not valid_tiles:
    return

  random.shuffle(valid_tiles)
  spawned = 0
  limit = count

  for tx, ty in valid_tiles:
    if spawned >= limit:
      break
    if is_lobby_protected_tile(game, tx, ty, layer_idx=layer_idx):
      continue
    defn = VehicleData.get_random_definition()
    if not defn:
      break

    images = defn.get('images', {})
    random_facing = random.choice(['top', 'down', 'left', 'right'])
    base_img = images.get(random_facing) or (
        next(iter(images.values())) if images else None
    )

    w = base_img.get_width() if base_img else TILE_SIZE * 2
    h = base_img.get_height() if base_img else TILE_SIZE * 3
    px, py = tx * TILE_SIZE, ty * TILE_SIZE

    veh_rect = pygame.Rect(px, py, w, h)
    if any(veh_rect.colliderect(ob) for ob in game.obstacles):
      continue

    vehicle = Vehicle(
        name=defn['name'],
        x=px,
        y=py,
        width=w,
        height=h,
        image=images,
        stats=defn['stats'],
        capacity=defn['capacity'],
        loot_table=defn['loot_table'],
        facing=random_facing,
    )
    game.vehicles.append(vehicle)
    game.containers.append(vehicle)
    game.obstacles.append(vehicle.rect)
    spawned += 1


def spawn_l2_population(game, count=None, target_layer=None):
  max_z = getattr(core.data.config, 'ZOMBIE_MAX_CHUNK', 6)
  if count is None:
    count = max_z
  count = min(count, max_z)
  if count <= 0:
    return
  if target_layer is None:
    target_layer = game.current_layer_index
  px, py = (
      game.player.rect.centerx if game.player else 0,
      game.player.rect.centery if game.player else 0,
  )
  async_spawner.request_spawn(
      'zombie',
      count=count,
      layer=target_layer,
      obstacles=getattr(game, 'obstacles', []),
      map_w=getattr(game, 'map_width_pixels', 3000),
      map_h=getattr(game, 'map_height_pixels', 3000),
      view_radius=getattr(game, 'player_view_radius', 240),
      player_pos=(px, py),
  )


def spawn_initial_zombies(
    obstacles,
    zombie_spawns,
    items_on_ground,
    limit=1000,
    spawns_per_marker=None,
    map_width_px=None,
    map_height_px=None,
    player=None,
    obstacle_grid=None,
    grid_size=128,
    game=None,
    layer=None,
):
  if (
      core.data.config.MAX_ZOMBIES_GLOBAL <= 0
      or core.data.config.ZOMBIES_PER_SPAWN <= 0
  ):
    return []

  zombies = []
  if not zombie_spawns:
    return []

  occupied_tiles = set((ob.x // TILE_SIZE, ob.y // TILE_SIZE) for ob in obstacles)
  for entity in items_on_ground:
    occupied_tiles.add((entity.rect.x // TILE_SIZE, entity.rect.y // TILE_SIZE))
  if player:
    occupied_tiles.add((player.rect.x // TILE_SIZE, player.rect.y // TILE_SIZE))

  if spawns_per_marker is not None:
      spawns_count = spawns_per_marker
  else:
      spawns_count = getattr(core.data.config, 'ZOMBIES_PER_SPAWN', 3)

  target_layer = layer if layer is not None else (getattr(game, 'current_layer_index', 1) if game else 1)

  for pos in zombie_spawns:
    if len(zombies) >= limit:
      break
    for _ in range(spawns_count):
      if len(zombies) >= limit:
        break
      spot = _find_spawn_spot_near(
          pos, occupied_tiles, obstacles, map_width_px, map_height_px,
          game=game, layer=target_layer
      )
      if spot:
        zombie = Zombie.create_random(spot[0], spot[1], layer=target_layer)
        zombies.append(zombie)
      else:
        break
  return zombies


def get_out_of_sight_spawn_pos(game, layer=None, occupied_tiles=None):
    """Finds a replacement spawn outside player view on dry, walkable, obstacle-free ground."""
    if not game or not getattr(game, 'player', None):
        return None
    target_layer = layer if layer is not None else getattr(game, 'current_layer_index', 1)
    px, py = game.player.rect.centerx, game.player.rect.centery
    view_r = getattr(game, 'player_view_radius', 240)
    map_w = getattr(game, 'map_width_pixels', 3000)
    map_h = getattr(game, 'map_height_pixels', 3000)
    occ = occupied_tiles if occupied_tiles is not None else set()

    start_angle = random.uniform(0, math.pi * 2)
    steps = 32
    offsets = [0, TILE_SIZE, -TILE_SIZE, 2 * TILE_SIZE, 4 * TILE_SIZE, 8 * TILE_SIZE, 14 * TILE_SIZE]
    spawn_r = view_r + (10 * TILE_SIZE)

    for strict in (True, False):
        for r_off in offsets:
            cur_r = max(TILE_SIZE * 5, spawn_r + r_off)
            for i in range(steps):
                angle = start_angle + (i * (2 * math.pi / steps))
                tx = (int(px + math.cos(angle) * cur_r) // TILE_SIZE) * TILE_SIZE
                ty = (int(py + math.sin(angle) * cur_r) // TILE_SIZE) * TILE_SIZE

                if not (0 <= tx < map_w - TILE_SIZE and 0 <= ty < map_h - TILE_SIZE):
                    continue

                gx = tx // TILE_SIZE
                gy = ty // TILE_SIZE
                if (gx, gy) in occ:
                    continue
                if not is_walkable_spawn_tile(game, gx, gy, layer=target_layer, strict_dry=strict):
                    continue

                occ.add((gx, gy))
                return (tx, ty)
    return None