# core/update/__init__.py

import pygame
from core.data.config import TILE_SIZE
from core.map.spawn_manager import async_spawner
from core.systems.load_manager import handle_player_death
from core.update.combat import (
    create_blood_splatter,
    handle_zombie_death,
    player_hit_zombie,
    trigger_explosion,
    update_capsule_drops,
)
from core.update.entities import update_entities
from core.update.projectiles import update_projectiles
from core.update.spawns import check_dynamic_zombie_spawns, check_dynamic_animal_spawns
from core.update.utils import build_obstacle_grid, get_nearby_obstacles
from core.update.vehicles import update_vehicles

def update_game_state(game):
  GRID_SIZE = 128

  current_obstacle_sig = (id(game.obstacles), len(game.obstacles))
  if not hasattr(game, 'cached_obstacle_grid') or getattr(
      game, 'cached_obstacle_sig', None
  ) != current_obstacle_sig:
    game.cached_obstacle_grid = build_obstacle_grid(game.obstacles, GRID_SIZE)
    game.cached_obstacle_count = len(game.obstacles)
    game.cached_obstacle_sig = current_obstacle_sig

  if getattr(game, 'player', None):
    nearby_player_obstacles = get_nearby_obstacles(
        game.player.rect, game.cached_obstacle_grid, GRID_SIZE
    )
    game.player.update_position(nearby_player_obstacles, game.zombies, game)
    
    if getattr(game, 'game_state', None) == 'CHUNK_LOADING':
      return

    game.hovered_interactable_tile_rect = None
    facing_x, facing_y = game.get_player_facing_tile()
    target_tile = game.find_interactable_tile()
    if target_tile:
      tx, ty = target_tile
      game.hovered_interactable_tile_rect = pygame.Rect(
          tx * TILE_SIZE, ty * TILE_SIZE, TILE_SIZE, TILE_SIZE
      )

    if game.player.update_stats(game):
      handle_player_death(game)
      game.game_state = 'GAME_OVER'
      return

  if game.frame_count % 30 == 0 and hasattr(game, 'update_quest_markers'):
    game.update_quest_markers()

  # Check spawns and flush background-threaded spawns
  check_dynamic_zombie_spawns(game, GRID_SIZE)
  check_dynamic_animal_spawns(game, GRID_SIZE)
  async_spawner.flush_to_game(game)

  zombies_to_remove = []

  update_projectiles(game, GRID_SIZE, zombies_to_remove)
  update_capsule_drops(game)
  update_entities(game, GRID_SIZE, zombies_to_remove)
  update_vehicles(game, zombies_to_remove)