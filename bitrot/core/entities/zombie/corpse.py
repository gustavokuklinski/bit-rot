# core/entities/zombie/corpse.py

import pygame
import os
from core.data.config import TILE_SIZE, DARK_GRAY, YELLOW
from core.entities.item.item import Item

PLAYER_CORPSE_DECAY_MS = 30 * 60 * 1000  # Legacy fallback constant
ENEMY_CORPSE_DECAY_HOURS = 24.0
PLAYER_CORPSE_DECAY_HOURS = 48.0

def get_current_game_hours(game=None):
    """Returns total elapsed in-game hours from WorldTime, or None if unavailable."""
    if not game:
        import core.messages
        game = getattr(core.messages, '_game_instance', None)
    wt = getattr(game, 'world_time', None) if game else None
    if wt and getattr(wt, 'day_length_ms', 0) > 0:
        return (getattr(wt, 'day_count', 0) * 24.0) + ((getattr(wt, 'game_time_ms', 0) / float(wt.day_length_ms)) * 24.0)
    return None

class Corpse(Item):
    """Lootable corpse container with automatic decay."""

    def __init__(self, name="Dead corpse", capacity=15, image_path=None, pos=(0, 0), decay_ms=160000, is_permanent=False, is_player_corpse=False, layer=None, map_filename=None, is_opened=None, pre_loot=None, loot_table=None, decay_hours=None, spawn_game_hours=None):
        img_path = image_path or "zombie/dead.png"
        super().__init__(name, 'container', capacity=capacity, sprite_file=img_path)
        
        self.image_path = img_path
        self.rect.center = pos
        self.x = self.rect.x
        self.y = self.rect.y
        if layer is not None:
            self.layer = int(layer)
        else:
            from core.messages import _game_instance
            if _game_instance and hasattr(_game_instance, 'current_layer_index'):
                self.layer = int(_game_instance.current_layer_index)
            else:
                self.layer = 1
        self.map_filename = map_filename
        
        self.spawn_time = pygame.time.get_ticks()
        self.decay_ms = decay_ms
        self.is_permanent = is_permanent
        self.is_player_corpse = is_player_corpse
        if decay_hours is not None:
            self.decay_hours = float(decay_hours)
        else:
            self.decay_hours = PLAYER_CORPSE_DECAY_HOURS if is_player_corpse else ENEMY_CORPSE_DECAY_HOURS

        if spawn_game_hours is not None:
            self.spawn_game_hours = float(spawn_game_hours)
        else:
            cur_game_h = get_current_game_hours()
            self.spawn_game_hours = cur_game_h if cur_game_h is not None else 0.0

        self.is_corpse = True
        self.is_opening = False
        self.is_opened = bool(is_player_corpse) if is_opened is None else bool(is_opened)
        self.pre_loot = list(pre_loot) if pre_loot is not None else []
        self.loot_table = list(loot_table) if loot_table is not None else []

        # Dead player corpse is full size (16x16) and yellow; zombie corpses stay small (8x8)
        if self.is_player_corpse:
            self.is_placed = True
            self.color = YELLOW
            self.apply_yellow_tint()
        else:
            self.is_placed = False
            self.color = DARK_GRAY

    def apply_yellow_tint(self):
        """Tints the corpse sprite yellow."""
        if self.image:
            tinted = self.image.copy()
            tinted.fill((*YELLOW, 255), special_flags=pygame.BLEND_RGBA_MULT)
            self.image = tinted
        else:
            surf = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
            surf.fill((*YELLOW, 255))
            self.image = surf

    def to_dict(self):
        """Serialize corpse data, preserving remaining decay time, player corpse flag, and color."""
        data = super().to_dict()
        data['image_path'] = self.image_path
        data['is_corpse'] = True
        data['is_permanent'] = getattr(self, 'is_permanent', False)
        data['is_player_corpse'] = getattr(self, 'is_player_corpse', False)
        data['is_placed'] = getattr(self, 'is_placed', False)
        data['decay_ms'] = getattr(self, 'decay_ms', None)

        data['decay_ms'] = getattr(self, 'decay_ms', None)
        data['layer'] = getattr(self, 'layer', 1)
        data['map_filename'] = getattr(self, 'map_filename', None)
        data['decay_hours'] = getattr(self, 'decay_hours', PLAYER_CORPSE_DECAY_HOURS if getattr(self, 'is_player_corpse', False) else ENEMY_CORPSE_DECAY_HOURS)
        data['spawn_game_hours'] = getattr(self, 'spawn_game_hours', 0.0)

        # Track remaining lifetime so reloading doesn't reset or prematurely delete the corpse
        now_ms = pygame.time.get_ticks()
        elapsed = now_ms - getattr(self, 'spawn_time', now_ms)
        if self.decay_ms is not None:
            data['remaining_decay_ms'] = max(1000, self.decay_ms - elapsed)

        if hasattr(self, 'color'):
            data['color'] = self.color
        data['is_opened'] = getattr(self, 'is_opened', True)
        if getattr(self, 'pre_loot', None):
            data['pre_loot'] = [i.to_dict() if hasattr(i, 'to_dict') else i for i in self.pre_loot]
        if getattr(self, 'loot_table', None):
            data['loot_table'] = list(self.loot_table)
        return data

    def open(self, game=None):
        """Rolls random loot_table items on first open and reveals pre_loot."""
        if getattr(self, 'is_opened', False):
            return

        if not game:
            import core.messages
            game = getattr(core.messages, '_game_instance', None)

        self.is_opened = True
        self.is_opening = False

        corpse_layer = getattr(self, 'layer', getattr(game, 'current_layer_index', 1) if game else 1)
        map_name = getattr(self, 'map_filename', None)
        if not map_name and game and hasattr(game, 'map_manager'):
            map_name = getattr(game.map_manager, 'current_map_filename', '')

        generated = []
        if getattr(self, 'loot_table', None):
            import random
            for loot_entry in self.loot_table:
                if self.capacity and (len(self.pre_loot) + len(generated)) >= self.capacity:
                    break
                chance_val = float(loot_entry.get('chance', 0))
                if chance_val > 1.0:
                    chance_val /= 100.0
                if random.random() <= chance_val:
                    item_name = loot_entry.get('item') or loot_entry.get('name')
                    if not item_name or item_name in ('Bald', 'Mowalk', 'Cut', 'Crew', 'Long'):
                        continue
                    new_item = Item.create_from_name(item_name)
                    if new_item:
                        if getattr(new_item, 'slot', None) in ('hair', 'facial'):
                            continue
                        new_item.layer = corpse_layer
                        new_item.map_filename = map_name
                        generated.append(new_item)

        self.inventory = list(getattr(self, 'pre_loot', [])) + generated
        self.pre_loot = []
        self.loot_table = []

        if game and hasattr(game, 'sound_manager'):
            game.sound_manager.play_sound(
                'open_maptile.ogg',
                subdir='map',
                game=game,
                source_pos=self.rect.center,
                base_volume=0.5,
                is_critical=True
            )

    def is_expired(self, now_ms=None, game=None):
        """Return True if corpse lifetime exceeded decay_hours in in-game time."""
        if getattr(self, 'is_permanent', False):
            return False
        cur_game_h = get_current_game_hours(game)
        if cur_game_h is not None and getattr(self, 'decay_hours', None) is not None:
            return (cur_game_h - getattr(self, 'spawn_game_hours', cur_game_h)) >= self.decay_hours
        if self.decay_ms is None or self.decay_ms == float('inf'):
            return False
        if now_ms is None:
            now_ms = pygame.time.get_ticks()
        return (now_ms - self.spawn_time) > self.decay_ms

    def spill_contents_to_ground(self, items_on_ground, drop_pos=None):
        if drop_pos is None:
            drop_x, drop_y = self.rect.center
        else:
            drop_x, drop_y = drop_pos
        for it in list(self.inventory):
            try:
                it.rect.center = (drop_x + 4, drop_y + 4)
                it.x = it.rect.x
                it.y = it.rect.y
                it.layer = getattr(self, 'layer', 1)
                it.map_filename = getattr(self, 'map_filename', None)
            except Exception:
                pass
            items_on_ground.append(it)
        self.inventory.clear()