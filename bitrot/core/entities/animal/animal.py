# core/entities/animal/animal.py

import pygame
import random
import os
import math
import core.data.config
from core.entities.zombie.zombie import Zombie
from core.entities.animal.animal_loader import AnimalLoader
from core.entities.zombie.corpse import Corpse
from core.entities.item.item import Item
from core.ui.notifications import check_milestone_progress
from core.data.config import TILE_SIZE
from core.systems.utils import create_smooth_entity_mask

class Animal(Zombie):

    def __init__(self, x, y, animal_type=None, game=None, layer=None):
        if not AnimalLoader.definitions:
            AnimalLoader.load_animals()

        # 1. Resolve target layer into a local variable before initializing Sprite
        if layer is not None:
            target_layer = layer
        elif game:
            target_layer = getattr(game, 'current_layer_index', 1)
        else:
            target_layer = 1

        # 2. Get definition matching the resolved layer
        template = AnimalLoader.get_definition(animal_type, layer=target_layer)

        visuals = template.get('sprites') or {}
        sprite_center = visuals.get('center') or template.get('sprite', 'rat.png')
        sprites_dict = visuals if visuals else {'center': sprite_center, 'left': sprite_center, 'right': sprite_center}

        zombie_template = {
            'name': template['name'],
            'health': template['stats']['health']['max'], 
            'speed': template['stats']['speed']['max'],
            'min_attack': template['stats']['attack']['min'],
            'max_attack': template['stats']['attack']['max'],
            'min_infection': template['stats']['infection']['min'],
            'max_infection': template['stats']['infection']['max'],
            'loot': template['loot'],
            'sounds': template.get('sounds', {}),
            'min_xp': 1, 
            'max_xp': 3,
            'sex': 'Animal', 
            'vaccine': 'False',
            'sprites': sprites_dict 
        }

        # 3. Call super().__init__ which initializes pygame.sprite.Sprite
        super().__init__(x, y, zombie_template)

        # 4. Now safe to set self.layer on the initialized Sprite
        
        self.mask = create_smooth_entity_mask(TILE_SIZE, TILE_SIZE, inset_x=2, inset_y=2)
        self.layer = target_layer
        self.attack_player = template.get('attack_player', False)
        self.spawn_zombies_multiplier = float(
            template.get('spawn_zombies_multiplier', template.get('spawn_zombies', 0.0))
        )

        sounds = template.get('sounds', {})
        self.sound_hit = sounds.get('hit')
        self.sound_dead = sounds.get('dead')
        self.sound_attack = sounds.get('attack')
        self.sound_steps = sounds.get('steps')
        self.sound_wander = sounds.get('wander')

        self.inventory = []
        self.type = "animal"
        
        min_hp = int(template['stats']['health']['min'])
        max_hp = int(template['stats']['health']['max'])
        self.max_health = random.randint(min_hp, max(min_hp, max_hp))
        self.health = self.max_health
        
        min_spd = float(template['stats']['speed']['min'])
        max_spd = float(template['stats']['speed']['max'])
        self.speed = random.uniform(min_spd, max(min_spd, max_spd))

    def attack(self, target_entity, game):
        # Prevent non-hostile animals from ever damaging players
        if not self.attack_player and target_entity == getattr(game, 'player', None):
            return

        # Animals ignore and never attack FNPCs
        if hasattr(game, 'npcs') and target_entity in game.npcs and getattr(target_entity, 'is_friendly', False):
            return

        super().attack(target_entity, game)

    def update(self, game):
        super().update(game)
        if self.is_dead:
            return

        is_moving = hasattr(self, 'dx') and hasattr(self, 'dy') and (self.dx != 0 or self.dy != 0)
        if is_moving and getattr(self, 'sound_steps', None):
            current_time = pygame.time.get_ticks()
            if not hasattr(self, 'last_step_sound_time'):
                self.last_step_sound_time = current_time + random.randint(0, 400)
                self.current_step_delay = random.randint(350, 450)
                
            delay = getattr(self, 'current_step_delay', 400)
            if current_time - getattr(self, 'last_step_sound_time', 0) > delay:
                game.sound_manager.play_sound(
                    self.sound_steps, 
                    subdir='animals',  
                    game=game, 
                    source_pos=self.rect.center, 
                    base_volume=0.3,
                    pitch_variance=0.2
                )
                self.last_step_sound_time = current_time
                self.current_step_delay = random.randint(350, 500)

    def update_ai(self, player_rect, obstacles, other_zombies, game):
        if self.is_dead:
            return

        # Predator animals that are flagged to attack players
        if self.attack_player:
            super().update_ai(player_rect, obstacles, other_zombies, game)
            return

        # Non-hostile animals: flee from threats or wander peacefully
        threat_radius = 150 if self.name.lower() != "cow" else 250
        threat_detected = False
        flee_x, flee_y = 0, 0
        
        threats = []
        my_layer = getattr(self, 'layer', 1)
        if game.player and not game.player.is_dead:
            if getattr(game, 'current_layer_index', 1) == my_layer:
                threats.append(game.player)

        for t in threats:
            dx = t.rect.centerx - self.rect.centerx
            dy = t.rect.centery - self.rect.centery
            dist = math.hypot(dx, dy)
            
            if getattr(t, 'gun_flash_timer', 0) > 0 and dist < threat_radius * 2:
                flee_x -= dx
                flee_y -= dy
                threat_detected = True
            elif dist < threat_radius and (getattr(t, 'is_running', False) or getattr(self, 'aggro_timer', 0) > 0):
                flee_x -= dx
                flee_y -= dy
                threat_detected = True

        for entity in other_zombies + getattr(game, 'active_npcs', []):
            if entity is self or getattr(entity, 'is_dead', False): 
                continue

            # Animals ignore FNPCs (do not flee from them)
            if getattr(entity, 'is_friendly', False) and type(entity).__name__ == 'NPC':
                continue

            # Non-predator animals should not panic-flee from other passive animals
            if isinstance(entity, Animal) and not getattr(entity, 'attack_player', False):
                continue

            dx = entity.rect.centerx - self.rect.centerx
            dy = entity.rect.centery - self.rect.centery
            dist = math.hypot(dx, dy)
            if dist < threat_radius:
                flee_x -= dx
                flee_y -= dy
                threat_detected = True

        if threat_detected:
            self.state = 'fleeing'
            self.aggro_timer = 3000
            flee_dist = math.hypot(flee_x, flee_y)
            if flee_dist <= 0.01:
                ang = random.uniform(0, math.pi * 2)
                ux, uy = math.cos(ang), math.sin(ang)
            else:
                ux, uy = flee_x / flee_dist, flee_y / flee_dist

            base_angle = math.atan2(uy, ux) + random.uniform(-0.25, 0.25)
            map_h = len(game.map_data) if getattr(game, 'map_data', None) else 0
            map_w = len(game.map_data[0]) if map_h > 0 else 0
            max_px_x = max(TILE_SIZE * 2, (map_w * TILE_SIZE) - TILE_SIZE) if map_w > 0 else 99999
            max_px_y = max(TILE_SIZE * 2, (map_h * TILE_SIZE) - TILE_SIZE) if map_h > 0 else 99999
            g_layer = game.all_ground_layers.get(getattr(self, 'layer', 1), [[]]) if hasattr(game, 'all_ground_layers') else [[]]

            chosen_flee = None
            flee_clear = False
            for angle_deg in (0, 45, -45, 90, -90, 135, -135, 180):
                ang = base_angle + math.radians(angle_deg)
                cand_x = max(TILE_SIZE, min(max_px_x, int(self.rect.centerx + math.cos(ang) * (4 * TILE_SIZE))))
                cand_y = max(TILE_SIZE, min(max_px_y, int(self.rect.centery + math.sin(ang) * (4 * TILE_SIZE))))
                gx, gy = int(cand_x // TILE_SIZE), int(cand_y // TILE_SIZE)
                if map_w > 0 and (0 <= gy < map_h and 0 <= gx < map_w):
                    tile = game.map_manager.get_tile_at(gx, gy) if hasattr(game, 'map_manager') else None
                    if tile and tile.get('is_obstacle', False):
                        continue
                    g_tile = g_layer[gy][gx] if 0 <= gy < len(g_layer) and 0 <= gx < len(g_layer[0]) else ''
                    if 'water' in g_tile.lower():
                        continue
                if any(ob.collidepoint(cand_x, cand_y) for ob in obstacles):
                    continue
                if not any(ob.clipline(self.rect.center, (cand_x, cand_y)) for ob in obstacles):
                    chosen_flee = (cand_x, cand_y)
                    flee_clear = True
                    break
                if chosen_flee is None:
                    chosen_flee = (cand_x, cand_y)

            if chosen_flee:
                self.move_towards(chosen_flee, obstacles, other_zombies, game, can_see_target=flee_clear, allow_break_obstacles=False)
        else:
            if getattr(self, 'aggro_timer', 0) > 0:
                self.aggro_timer -= getattr(game, 'dt_ms', 16)

            self.state = 'wandering'
            current_time = pygame.time.get_ticks()

            if getattr(self, 'sound_wander', None):
                if current_time - getattr(self, 'last_wander_sound_time', 0) > getattr(self, 'wander_sound_cooldown', 8000):
                    game.sound_manager.play_sound(
                        self.sound_wander,
                        subdir='animals',
                        game=game,
                        source_pos=self.rect.center,
                        base_volume=0.3,
                        pitch_variance=0.15
                    )
                    self.last_wander_sound_time = current_time
                    self.wander_sound_cooldown = random.randint(6000, 14000)

            target_reached = self.wander_target and math.hypot(self.wander_target[0] - self.rect.centerx, self.wander_target[1] - self.rect.centery) < TILE_SIZE
            wander_interval = getattr(core.data.config, 'ZOMBIE_WANDER_CHANGE_INTERVAL', 2500)

            if (current_time - getattr(self, 'last_wander_change', 0) > wander_interval) or (self.wander_target is None) or target_reached:
                self.wander_target = None
                for _ in range(10):
                    wander_radius = 5 * TILE_SIZE
                    new_target_x = self.rect.centerx + random.randint(-wander_radius, wander_radius)
                    new_target_y = self.rect.centery + random.randint(-wander_radius, wander_radius)

                    grid_x = int(new_target_x // TILE_SIZE)
                    grid_y = int(new_target_y // TILE_SIZE)

                    map_h = len(game.map_data) if getattr(game, 'map_data', None) else 0
                    map_w = len(game.map_data[0]) if map_h > 0 else 0
                    if map_w > 4 and map_h > 4 and 2 <= grid_y < map_h - 2 and 2 <= grid_x < map_w - 2:
                        tile = game.map_manager.get_tile_at(grid_x, grid_y) if hasattr(game, 'map_manager') else None
                        if not tile or not tile.get('is_obstacle', False):
                            if any(ob.collidepoint(new_target_x, new_target_y) for ob in obstacles):
                                continue
                            g_layer = game.all_ground_layers.get(getattr(self, 'layer', 1), [[]])
                            g_tile = g_layer[grid_y][grid_x] if 0 <= grid_y < len(g_layer) and 0 <= grid_x < len(g_layer[0]) else ''
                            gt_low = str(g_tile).lower().strip()
                            if gt_low and 'water' not in gt_low and 'petrol' not in gt_low:
                                self.wander_target = (new_target_x, new_target_y)
                                break

                self.last_wander_change = current_time

            if self.wander_target:
                clear_los = not any(ob.clipline(self.rect.center, self.wander_target) for ob in obstacles)
                self.move_towards(self.wander_target, obstacles, other_zombies, game, can_see_target=clear_los, allow_break_obstacles=False)
                if self.vx == 0 and self.vy == 0 and not self.path:
                    self.wander_target = None
                    self.last_wander_change = current_time - wander_interval + 400
    def take_damage(self, amount, game, attacker=None):
        
            
        if getattr(self, 'is_dead', False):
            return False

        # Neither Zombies nor HNPCs kill animals
        if attacker is not None:
            if isinstance(attacker, Zombie) and getattr(attacker, 'type', '') != 'animal':
                return False
            if type(attacker).__name__ == 'NPC' and not getattr(attacker, 'is_friendly', True):
                return False

        self.health -= amount
        self.show_health_bar_timer = 120

        current_time = pygame.time.get_ticks()
        if hasattr(self, 'sound_hit') and self.sound_hit and game and hasattr(game, 'sound_manager'):
            if current_time - getattr(self, 'last_hit_sound_time', 0) > getattr(self, 'hit_sound_cooldown', 300):
                game.sound_manager.play_sound(
                    self.sound_hit, 
                    subdir='animals', 
                    game=game, 
                    source_pos=self.rect.center, 
                    base_volume=0.3, 
                    pitch_variance=0.15
                ) 
                self.last_hit_sound_time = current_time

        if self.health <= 0:
            self.health = 0
            self.state = 'dead'
            player = getattr(game, 'player', None)
            if attacker == player or attacker is None:
                check_milestone_progress(game, 'kill', 'animal')
            self.die(game)
            return True

        if self.attack_player:
            self.aggro_timer = 10000
            self.state = 'chasing'
        else:
            self.aggro_timer = 4000
            self.state = 'fleeing'

        return False

    def die(self, game):
        if self.is_dead: return
        self.is_dead = True
        self.state = 'dead'

        if getattr(self, 'sound_dead', None) and hasattr(game, 'sound_manager'):
            game.sound_manager.play_sound(
                self.sound_dead, 
                subdir='animals', 
                game=game, 
                source_pos=self.rect.center, 
                base_volume=0.3, 
                pitch_variance=0.15
            )

        corpse_layer = getattr(self, 'layer', getattr(game, 'current_layer_index', 1))
        map_name = getattr(self, 'map_filename', getattr(game.map_manager, 'current_map_filename', ''))

        from core.systems.utils import get_safe_non_door_pos
        safe_death_pos = get_safe_non_door_pos(game, self.rect.center)

        corpse_capacity = int(getattr(self, 'capacity', 10) or 10)

        corpse = Corpse(
            name=f"Dead {self.name}",
            capacity=corpse_capacity, 
            image_path="../animals/dead.png",  
            pos=safe_death_pos,
            decay_ms=60000,
            layer=corpse_layer,
            map_filename=map_name
        )

        if hasattr(self, 'loot_table') and self.loot_table:
            for loot_entry in self.loot_table:
                chance_val = float(loot_entry.get('chance', 0))
                if chance_val > 1.0: chance_val /= 100.0
                if random.random() <= chance_val:
                    item_name = loot_entry.get('item')
                    new_item = Item.create_from_name(item_name)
                    if new_item:
                        new_item.layer = corpse_layer
                        new_item.map_filename = map_name
                        corpse.inventory.append(new_item)

        game.items_on_ground.append(corpse)

        if self in game.items_on_ground:
            try: game.items_on_ground.remove(self)
            except ValueError: pass
        if hasattr(game, 'active_animals') and self in game.active_animals:
            try: game.active_animals.remove(self)
            except ValueError: pass

        # --- SPAWN ZOMBIES ON PLAYER RADIUS (Using spawn_zombies_multiplier) ---
        multiplier = float(getattr(self, 'spawn_zombies_multiplier', 0.0))
        if multiplier > 0 and getattr(game, 'player', None):
            from core.entities.zombie.zombie import Zombie
            from core.map.spawn_manager import find_free_spawn_tile
            
            # Multiply base config ZOMBIES_PER_SPAWN by the animal's multiplier
            base_spawns = getattr(core.data.config, 'ZOMBIES_PER_SPAWN', 1) or 1
            num_z_to_spawn = max(1, int(round(base_spawns * multiplier)))

            max_z_global = getattr(core.data.config, 'MAX_ZOMBIES_GLOBAL', 500)
            p_center = game.player.rect.center
            view_radius = getattr(game, 'player_view_radius', 10 * TILE_SIZE)
            occupied_z = {(int(ez.rect.centerx // TILE_SIZE), int(ez.rect.centery // TILE_SIZE)) for ez in game.zombies}

            for _ in range(num_z_to_spawn):
                if len(game.zombies) >= max_z_global:
                    break
                angle = random.uniform(0, math.pi * 2)
                dist = random.uniform(TILE_SIZE * 3, max(TILE_SIZE * 5, view_radius))
                zx = int(p_center[0] + math.cos(angle) * dist)
                zy = int(p_center[1] + math.sin(angle) * dist)

                free_pos = find_free_spawn_tile(game, zx, zy, layer=self.layer, max_radius=8, occupied_tiles=occupied_z)
                if free_pos:
                    z = Zombie.create_random(free_pos[0], free_pos[1], layer=self.layer)
                    if z:
                        game.zombies.append(z)

        # --- DIVERSIFIED RESPAWN (Strictly on self.layer) ---
        from core.map.spawn_manager import get_out_of_sight_spawn_pos

        max_anim = getattr(core.data.config, 'ANIMAL_MAX_CHUNK', 6)
        if getattr(core.data.config, 'ANIMAL_RESPAWN', True) and max_anim > 0:
            animals_per_spawn = int(getattr(core.data.config, 'ANIMALS_PER_SPAWN', 1))
            if animals_per_spawn > 0:
                for _ in range(animals_per_spawn):
                    spawn_pos = get_out_of_sight_spawn_pos(game, layer=self.layer)
                    if spawn_pos:
                        diverse_type = AnimalLoader.get_random_animal_type(layer=self.layer)
                        if diverse_type:
                            new_animal = Animal(spawn_pos[0], spawn_pos[1], diverse_type, game=game, layer=self.layer)
                            game.items_on_ground.append(new_animal)
                            if hasattr(game, 'active_animals'):
                                game.active_animals.append(new_animal)

        if hasattr(game, 'splashes'):
            game.splashes.append({
                'pos': (self.rect.centerx, self.rect.bottom), 
                'time': pygame.time.get_ticks(),
                'duration': 250, 
                'radius': 5,    
                'type': 'death_burst'
            })

        if hasattr(game, 'spatial_manager'):
            game.spatial_manager.rebuild_zombie_grid()
            game.spatial_manager.rebuild_item_grid(force=True)

        try: self.kill()
        except Exception: pass

        self.rect.x = -9999
        self.rect.y = -9999