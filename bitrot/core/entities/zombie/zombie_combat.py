import random
import math
import pygame
from core.entities.zombie.corpse import Corpse
from core.entities.item.item import Item
from core.data.config import ZOMBIE_INFECTION_CHANCE
import core.data.config
from core.ui.notifications import check_milestone_progress

class ZombieCombat:
    def take_damage(self, amount, game, attacker=None):
        if getattr(self, 'is_dead', False) or getattr(self, 'health', 0) <= 0:
            return False

        # HNPCs do not damage or kill zombies
        if attacker is not None and type(attacker).__name__ == 'NPC' and not getattr(attacker, 'is_friendly', True):
            return False

        

        # Prevent multiple kill triggers on an already dead zombie
        was_dead = getattr(self, 'is_dead', False) or self.health <= 0
        
        player = getattr(game, 'player', None)
        
        # --- TRIGGER HIT STATIC NPC MILESTONE ---
        if (attacker == player or attacker is None) and type(self).__name__ == 'NPC' and getattr(self, 'is_static', False):
            check_milestone_progress(game, 'hit', 'static_npc')
        # ---------------------------------------------

        self.health -= amount

        # [FIX] Ensure health does not stay stuck at 1 or above
        if self.health <= 0:
            self.health = 0

            # --- TRIGGER KILL MILESTONES (Only if it just died from this hit) ---
            if not was_dead:
                # Treat 'None' as the player to catch default weapon/projectile hits
                if attacker == player or attacker is None:
                    if type(self).__name__ == 'NPC':
                        if not getattr(self, 'is_friendly', True):
                            check_milestone_progress(game, 'kill', 'hostile_npc')
                    else:
                        check_milestone_progress(game, 'kill', 'zombie')
                        if player and hasattr(player, 'progression') and getattr(self, 'type', 'zombie') != 'animal':
                            player.progression.reduce_anxiety_on_kill(player)
            # --------------------------------------------------------------------

        self.show_health_bar_timer = 120 

        current_time = pygame.time.get_ticks()
        if current_time - getattr(self, 'last_hit_sound_time', 0) > getattr(self, 'hit_sound_cooldown', 300):
            if hasattr(self, 'sound_hit') and self.sound_hit:
                snd_dir = 'animals' if getattr(self, 'type', '') == 'animal' else ('npc' if (hasattr(self, 'is_friendly') or type(self).__name__ == 'NPC') else 'zombie')
                game.sound_manager.play_sound(
                    self.sound_hit, 
                    subdir=snd_dir, 
                    game=game, 
                    source_pos=self.rect.center, 
                    base_volume=0.6
                    
                )
            self.last_hit_sound_time = current_time

        if self.health <= 0:
            return True
        return False

    def attack(self, target_entity, game):
        if getattr(self, 'is_dead', False) or getattr(self, 'health', 0) <= 0:
            return

        if getattr(target_entity, 'is_dead', False) or getattr(target_entity, 'health', 1) <= 0:
            return
            
        if getattr(target_entity, 'type', '') == 'animal' or target_entity.__class__.__name__ == 'Animal':
            return

        # If player is driving a vehicle, attack damages the vehicle motor instead of biting the player
        if target_entity == getattr(game, 'player', None) and getattr(game.player, 'vehicle', None):
            veh = game.player.vehicle
            veh.damage_motor(random.uniform(0.5, 1.5))
            self.melee_swing_timer = 10
            return

        self.melee_swing_timer = 10
        dx = target_entity.rect.centerx - self.rect.centerx
        dy = target_entity.rect.centery - self.rect.centery
        self.melee_swing_angle = math.atan2(-dy, dx)
        damage = random.randint(self.min_attack, self.max_attack)

        # 1. Target is the Player or a RemotePlayer
        if target_entity == game.player:
            infection = 0
            if random.random() < ZOMBIE_INFECTION_CHANCE:
                infection = random.uniform(self.min_infection, self.max_infection)
            
            final_dmg, final_inf = target_entity.take_damage(game, damage, infection, attacker=self)
            if final_inf > 0:
                print(f"**HIT!** Zombie hit you for {final_dmg:.1f} damage and {final_inf:.1f} infection!")
            else:
                print(f"**HIT!** Zombie hit you for {final_dmg:.1f} damage.")
            
                
        # 2. Target is an NPC, Animal, or other Zombie
        else:
            # Zombies ignore animals
            if getattr(target_entity, 'type', '') == 'animal' or target_entity.__class__.__name__ == 'Animal':
                return

            # Zombies ignore all NPCs (both FNPC and HNPC)
            if hasattr(game, 'npcs') and target_entity in game.npcs:
                return

            is_dead = target_entity.take_damage(damage, game, attacker=self)
            if is_dead and hasattr(game, 'npcs') and target_entity in game.npcs:
                print("A survivor has been killed by a zombie.")

        # Play attack sound only when actually biting/hitting an unshielded entity
        if getattr(self, 'sound_attack', None):
            snd_dir = 'animals' if getattr(self, 'type', '') == 'animal' else ('npc' if (hasattr(self, 'is_friendly') or type(self).__name__ == 'NPC') else 'zombie')
            game.sound_manager.play_sound(
                self.sound_attack, 
                subdir=snd_dir, 
                game=game, 
                source_pos=self.rect.center, 
                base_volume=0.6
            )

    def die(self, game):
        """Handles zombie death: plays sound, creates corpse, generates loot, and respawns reinforcements."""
        if getattr(self, 'is_dead', False): return

        self.is_dead = True
        self.health = 0
        self.state = 'dead'
        self.vx = 0
        self.vy = 0
        self.aggro_timer = 0
        self.noise_target = None
        self.path = []

        if not hasattr(self, 'inventory') or self.inventory is None:
            self.inventory = []

        # Exclude hair and facial slots from dropping into corpse
        EXCLUDED_CORPSE_SLOTS = ('hair', 'facial')
        if hasattr(self, 'clothes'):
            for slot, cloth_item in self.clothes.items():
                if cloth_item and slot not in EXCLUDED_CORPSE_SLOTS:
                    if getattr(cloth_item, 'slot', None) not in EXCLUDED_CORPSE_SLOTS:
                        self.inventory.append(cloth_item)
            self.clothes = {}

        # 1. Play sound
        if getattr(self, 'sound_dead', None) and hasattr(game, 'sound_manager'):
            snd_dir = 'animals' if getattr(self, 'type', '') == 'animal' else ('npc' if (hasattr(self, 'is_friendly') or type(self).__name__ == 'NPC') else 'zombie')
            game.sound_manager.play_sound(
                self.sound_dead, 
                subdir=snd_dir, 
                game=game, 
                source_pos=self.rect.center, 
                base_volume=0.3
            )
             
        # 2. Create Corpse at death position
        corpse_layer = getattr(self, 'layer', getattr(game, 'current_layer_index', 1))
        map_name = getattr(self, 'map_filename', getattr(game.map_manager, 'current_map_filename', ''))

        from core.systems.utils import get_safe_non_door_pos
        safe_death_pos = get_safe_non_door_pos(game, self.rect.center)

        corpse = Corpse(
            name=f"Corpse of {self.name}",
            capacity=15, 
            image_path="zombie/dead.png",
            pos=safe_death_pos,
            decay_ms=60000,
            layer=corpse_layer,
            map_filename=map_name
        )

        for item in self.inventory:
            # Prevent hair/facial items from being added to the corpse
            if getattr(item, 'slot', None) in EXCLUDED_CORPSE_SLOTS or getattr(item, 'name', '') in ('Bald', 'Mowalk', 'Cut', 'Crew', 'Long'):
                continue
            if hasattr(item, 'layer'):
                item.layer = corpse_layer
            corpse.inventory.append(item)

        if getattr(self, 'loot_table', None):
            for loot_entry in self.loot_table:
                chance_val = float(loot_entry.get('chance', 0))
                if chance_val > 1.0:
                    chance_val /= 100.0
                if random.random() <= chance_val:
                    item_name = loot_entry.get('item')
                    if item_name in ('Bald', 'Mowalk', 'Cut', 'Crew', 'Long'):
                        continue
                    new_item = Item.create_from_name(item_name)
                    if new_item:
                        if getattr(new_item, 'slot', None) in EXCLUDED_CORPSE_SLOTS:
                            continue
                        new_item.layer = corpse_layer
                        new_item.map_filename = map_name
                        corpse.inventory.append(new_item)

        game.items_on_ground.append(corpse)

        # Remove from active lists
        if self in game.zombies:
            try: game.zombies.remove(self)
            except ValueError: pass
        if hasattr(game, 'active_zombies') and self in game.active_zombies:
            try: game.active_zombies.remove(self)
            except ValueError: pass

        # Move dead zombie's hitbox completely out of world bounds
        self.rect.x = -9999
        self.rect.y = -9999
        self.x = -9999
        self.y = -9999
        try:
            self.kill()
        except Exception:
            pass

        # 3. Dynamic Circular Zombie Respawn via background async spawner
        if getattr(core.data.config, 'ZOMBIE_RESPAWN', True) and getattr(self, 'type', 'zombie') != 'animal':
            max_spawn = getattr(core.data.config, 'ZOMBIES_PER_SPAWN', 1)
            num_to_spawn = max(1, int(max_spawn))

            if len(game.zombies) < core.data.config.MAX_ZOMBIES_GLOBAL:
                from core.map.spawn_manager import async_spawner
                p_pos = game.player.rect.center if getattr(game, 'player', None) else (0, 0)
                async_spawner.request_spawn(
                    'zombie',
                    count=num_to_spawn,
                    layer=corpse_layer,
                    obstacles=getattr(game, 'obstacles', []),
                    map_w=getattr(game, 'map_width_pixels', 3000),
                    map_h=getattr(game, 'map_height_pixels', 3000),
                    view_radius=getattr(game, 'player_view_radius', 240),
                    player_pos=p_pos
                )

        if hasattr(game, 'spatial_manager'):
            game.spatial_manager.rebuild_zombie_grid(force=True)