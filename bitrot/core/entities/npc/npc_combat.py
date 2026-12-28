import math
import pygame
import random
from core.entities.item.item import Item
from core.entities.zombie.corpse import Corpse
from core.data.config import TILE_SIZE, BLOOD_RED
from core.ui.notifications import check_milestone_progress
from core.entities.zombie.zombie import Zombie

class NPCCombat:
    def check_line_of_sight(self, target, game):
        x1, y1 = self.rect.center
        x2, y2 = target.rect.center
        distance = math.hypot(x2 - x1, y2 - y1)
        if distance == 0: return True
        step_size = TILE_SIZE / 2
        steps = int(distance / step_size)
        if steps < 1: return True
        dx = (x2 - x1) / steps
        dy = (y2 - y1) / steps
        check_rect = pygame.Rect(0, 0, 4, 4) 
        for i in range(1, steps): 
            check_x = x1 + dx * i
            check_y = y1 + dy * i
            check_rect.center = (int(check_x), int(check_y))
            for obstacle in game.obstacles:
                if check_rect.colliderect(obstacle):
                    # [NEW] Check if this obstacle tile allows visibility
                    gx = obstacle.centerx // TILE_SIZE
                    gy = obstacle.centery // TILE_SIZE
                    tile_def = game.map_manager.get_tile_at(gx, gy)
                    if tile_def and tile_def.get('is_visible'):
                        continue # It's transparent, keep checking further!
                        
                    return False
        return True

    def _switch_weapon(self, game):
        best_candidate = None
        for item in self.inventory:
            if item.item_type == 'weapon_melee':
                best_candidate = item; break 
            elif item.item_type == 'weapon_ranged' and item.load > 0:
                best_candidate = item; break 
        if best_candidate:
            if self.equipped_weapon:
                self.inventory.append(self.equipped_weapon)
            self.inventory.remove(best_candidate)
            self.equipped_weapon = best_candidate
            return True
        return False

    def _try_reload(self, weapon, game):
        if not weapon.ammo_type: return False
        for item in self.inventory:
            if tr('item', item.name) == weapon.ammo_type and item.load > 0:
                needed = weapon.capacity - weapon.load
                amount = min(needed, item.load)
                weapon.load += amount
                item.load -= amount
                if item.load <= 0: self.inventory.remove(item)
                return True
        return False

    def take_damage(self, damage, game, attacker=None):
        
            
        if self.is_dead: return True

        # FNPCs are ignored and immune to Zombies, Animals, and HNPCs
        # Lobby NPCs cannot be damaged or killed by anything, including the player
        is_lobby = self.is_in_lobby(game) if hasattr(self, 'is_in_lobby') else (getattr(self, 'is_at_lobby', False) or getattr(self, 'saved', False))
        if is_lobby:
            return False

        # World FNPCs remain immune to Zombies, Animals, and other NPCs (but can be killed by the player)
        if getattr(self, 'is_friendly', False) and attacker is not None:
            if isinstance(attacker, Zombie):
                return False
            if type(attacker).__name__ == 'NPC':
                return False

        # Zombies and Animals do not damage or kill HNPCs
        if not getattr(self, 'is_friendly', True) and attacker is not None:
            if isinstance(attacker, Zombie) and getattr(attacker, 'type', '') != 'animal':
                return False
            if getattr(attacker, 'type', '') == 'animal' or type(attacker).__name__ == 'Animal':
                return False

        player = getattr(game, 'player', None)
        
        # --- Quest NPC Invulnerability & Hostility ---
        if getattr(self, 'quest_npc', False):
            if attacker != game.player:
                return False
            else:
                self.is_friendly = False
                self.is_static = False
                self.state = 'chasing'
                
        self.health -= damage
        self.health_bar_timer = 180
        
       
        # Track who attacked this NPC
        if attacker:
            self.current_attacker = attacker
            self.aggro_timer = 10000  # 10 seconds aggro
        
        # If attacked by player, become hostile and un-freeze static state to retaliate
        if attacker is not None and attacker == player:
            self.is_friendly = False
            self.is_static = False
            self.current_attacker = attacker
            self.state = 'chasing'
        elif attacker is None and player is not None:
            self.is_friendly = False
            self.is_static = False
            self.current_attacker = player
            self.aggro_timer = 10000
            self.state = 'chasing'

        if hasattr(game, 'blood_stains') and damage > 0:
             count = random.randint(1, 2)
             for _ in range(count):
                 game.blood_stains.append({
                    'pos': (self.rect.centerx + random.randint(-8, 8), self.rect.centery + random.randint(-8, 8)),
                    'size': random.randint(5, 12),
                    'color': BLOOD_RED,
                    'time': pygame.time.get_ticks(),
                    'duration': random.randint(30000, 60000)
                 })
        if hasattr(game, 'splashes') and damage > 0:
             game.splashes.append({
                'pos': self.rect.center,
                'time': pygame.time.get_ticks(),
                'duration': 350,
                'radius': 3,
                'type': 'hit_puff'
             })
        
        if hasattr(game, 'sound_manager') and hasattr(self, 'sound_hit') and self.sound_hit:
            current_time = pygame.time.get_ticks()
            if current_time - getattr(self, 'last_hit_sound_time', 0) > getattr(self, 'hit_sound_cooldown', 300):
                game.sound_manager.play_sound(
                    self.sound_hit, 
                    subdir='npc', 
                    game=game, 
                    source_pos=self.rect.center, 
                    base_volume=0.4,
                    pitch_variance=0.15
                )
                self.last_hit_sound_time = current_time

        if self.health <= 0:
            self.die(game)
            return True
        return False

    def die(self, game):
        is_lobby = self.is_in_lobby(game) if hasattr(self, 'is_in_lobby') else (getattr(self, 'is_at_lobby', False) or getattr(self, 'saved', False))
        if self.is_dead or is_lobby: return
        self.is_dead = True 

        if hasattr(game, 'sound_manager') and hasattr(self, 'sound_dead') and self.sound_dead:
            game.sound_manager.play_sound(
                self.sound_dead, 
                subdir='npc', 
                game=game, 
                source_pos=self.rect.center, 
                base_volume=0.3, 
                pitch_variance=0.15
            )

        corpse_layer = getattr(self, 'layer', getattr(game, 'current_layer_index', 1))
        map_name = getattr(self, 'map_filename', getattr(game.map_manager, 'current_map_filename', ''))

        from core.systems.utils import get_safe_non_door_pos
        safe_death_pos = get_safe_non_door_pos(game, self.rect.center)

        corpse = Corpse(
            name=f"Corpse of {self.name}",
            capacity=15,
            pos=safe_death_pos, 
            image_path="zombie/dead.png",
            decay_ms=60000,
            layer=corpse_layer,
            map_filename=map_name,
            is_opened=False
        )
        
        EXCLUDED_CORPSE_SLOTS = ('hair', 'facial')
        for item in self.inventory:
            if getattr(item, 'slot', None) in EXCLUDED_CORPSE_SLOTS or getattr(item, 'name', '') in ('Bald', 'Mowalk', 'Cut', 'Crew', 'Long'):
                continue
            if hasattr(item, 'layer'):
                item.layer = corpse_layer
            corpse.pre_loot.append(item)
            
        if self.equipped_weapon:
            if hasattr(self.equipped_weapon, 'layer'):
                self.equipped_weapon.layer = corpse_layer
            corpse.pre_loot.append(self.equipped_weapon)
            
        if hasattr(self, 'clothes') and self.clothes:
            for slot_key, cloth_data in self.clothes.items():
                if slot_key in EXCLUDED_CORPSE_SLOTS:
                    continue
                if isinstance(cloth_data, Item):
                    if getattr(cloth_data, 'slot', None) in EXCLUDED_CORPSE_SLOTS:
                        continue
                    cloth_data.layer = corpse_layer
                    corpse.pre_loot.append(cloth_data)
                elif isinstance(cloth_data, dict):
                    if cloth_data.get('slot') in EXCLUDED_CORPSE_SLOTS:
                        continue
                    name = cloth_data.get('name')
                    if name and name not in ('Bald', 'Mowalk', 'Cut', 'Crew', 'Long'):
                        it = Item.create_from_name(name)
                        if it and getattr(it, 'slot', None) not in EXCLUDED_CORPSE_SLOTS:
                            it.layer = corpse_layer
                            corpse.pre_loot.append(it)
                elif isinstance(cloth_data, str):
                    if cloth_data not in ('Bald', 'Mowalk', 'Cut', 'Crew', 'Long'):
                        it = Item.create_from_name(cloth_data)
                        if it and getattr(it, 'slot', None) not in EXCLUDED_CORPSE_SLOTS:
                            it.layer = corpse_layer
                            corpse.pre_loot.append(it)

        game.items_on_ground.append(corpse)

        if hasattr(game, 'spatial_manager'):
            game.spatial_manager.rebuild_item_grid(force=True)

        if self in game.npcs:
            game.npcs.remove(self)
        if self in game.active_npcs:
            game.active_npcs.remove(self)