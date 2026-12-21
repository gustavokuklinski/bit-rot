# core/entities/npc/npc.py

import pygame
import random
import math
import time
import core.data.config
from core.data.config import *
from core.entities.item.item import Item, Projectile, ITEM_TEMPLATES
from core.entities.item.item_factory import get_tinted_sprite
from core.entities.zombie.zombie import Zombie
from core.entities.zombie.zombie_data import ZombieData  
from core.messages import display_message
from faker import Faker
from core.entities.npc.npc_dialog import NPCDialog
from core.systems.utils import create_smooth_entity_mask, resolve_stuck_in_obstacle

_npc_faker = Faker()

# Mixins
from core.entities.npc.npc_data import NPCData
from core.entities.npc.npc_graphics import NPCGraphics
from core.entities.npc.npc_dialog import NPCDialog
from core.entities.npc.npc_combat import NPCCombat

class NPC(NPCData, NPCGraphics, NPCDialog, NPCCombat, Zombie):
    def __init__(self, x, y, game, is_static=False, layer=None):
        if not NPCData.NPC_TEMPLATES:
            NPCData.load_templates()
            
        if NPCDialog.NPC_DIALOGS is None:
            NPCDialog.load_dialogs(game)

        if NPCData.NPC_TEMPLATES:
            preferred_pool = NPCData.FRIENDLY_TEMPLATES if is_static else NPCData.HOSTILE_TEMPLATES
            if not preferred_pool:
                preferred_pool = [
                    t for t in NPCData.NPC_TEMPLATES
                    if bool(t.get('is_friendly', False) or t.get('is_static', False)) == bool(is_static)
                ]

            if preferred_pool:
                template_weights = [t.get('spawn_weight', 10) for t in preferred_pool]
                template = random.choices(preferred_pool, weights=template_weights, k=1)[0]
            else:
                template = random.choices(NPCData.NPC_TEMPLATES, weights=[t.get('spawn_weight', 10) for t in NPCData.NPC_TEMPLATES], k=1)[0]
        else:
            template = {
                'type': 'common',
                'name': "RANDOM",
                'sex': random.choice(['Male', 'Female']),
                'health': 100,
                'speed': 1.0,
                'min_xp': 10,
                'max_xp': 20,
                'min_attack': 1,
                'max_attack': 5,
                'loot': [],
                'sprites': {},
                'clothes': {},
                'is_friendly': False,
                'is_static': False,
                'spawn_zombies': 0
            }

        Zombie.__init__(self, x, y, template)
        try:
            self.spawn_zombies_multiplier = float(
                template.get('spawn_zombies_multiplier', template.get('spawn_zombies', 0.0))
            )
        except (ValueError, TypeError):
            self.spawn_zombies_multiplier = 0.0
        self.spawn_zombies_max = self.spawn_zombies_multiplier

        self.trade_config = template.get('trade_config')
        self.trade_stock = []
        self.trade_stock_generated = False

        if hasattr(self, 'loot_table'):
            self.loot_table = [loot for loot in self.loot_table if loot.get('item') not in ["Pants", "Jacket", "Tshirt", "TShirt", "Sneakers"]]

        self.game = game
        
        if layer is not None:
            self.layer = layer
        else:
            self.layer = game.current_layer_index if hasattr(game, 'current_layer_index') else 1

        self.max_health = int(self.max_health * NPC_HEALTH_MULTIPLIER)
        self.health = int(self.health * NPC_HEALTH_MULTIPLIER)
        self.min_attack = int(self.min_attack * NPC_DAMAGE_MULTIPLIER)
        self.max_attack = int(self.max_attack * NPC_DAMAGE_MULTIPLIER)
        
        min_spd = float(template.get('min_speed', template.get('speed', 1.0)))
        max_spd = float(template.get('max_speed', template.get('speed', 1.0)))
        base_spd = random.uniform(min_spd, max(min_spd, max_spd))
        if base_spd <= 0:
            base_spd = 1.0
        self.speed = base_spd * core.data.config.ZOMBIE_SPEED * core.data.config.NPC_SPEED_MULTIPLIER

        self.base_search_range = NPC_DETECTION_RADIUS
        
        name_val = template.get('name', 'RANDOM')
        template_static = template.get('is_static', False)
        template_friendly = template.get('is_friendly', False)
        sex_val = template.get('sex', 'Random').capitalize()
        if sex_val == 'Random':
            sex_val = random.choice(['Male', 'Female'])
        self.sex = sex_val

        if name_val != 'RANDOM' and name_val != 'Zombie':
            self.name = name_val
        else:
            try:
                if self.sex == 'Male':
                    self.name = _npc_faker.first_name_male()
                else:
                    self.name = _npc_faker.first_name_female()
            except Exception:
                self.name = f"Survivor {random.randint(100, 999)}"

        if layer in (2, 3):
            self.is_static = False
            self.is_friendly = False
        elif is_static or template_friendly or template_static:
            self.is_friendly = True
            self.is_static = True
        else:
            self.is_friendly = False
            self.is_static = False
            
        self.state = 'idle' if self.is_friendly else 'wandering'

        self.start_x = x
        self.start_y = y

        self.idle_timer = 0
        self.stuck_timer = 0
        self.stuck_angle = 0

        self.dialog_flags = set()
        self.special_dialogs = []

        self.saved = False
        self.is_at_lobby = False
        self.is_at_port = False
        self.assigned_quest = None

        loaded_data = locals().get('data', locals().get('save_data', None))

        if loaded_data:
            self.health = loaded_data.get('health', self.max_health)
            self.state = loaded_data.get('state', 'idle')
            
            if 'inventory' in loaded_data:
                self.inventory = [item_factory.create_item_from_dict(i_data) for i_data in loaded_data['inventory']]
            if 'belt' in loaded_data:
                self.belt = [item_factory.create_item_from_dict(i_data) if i_data else None for i_data in loaded_data['belt']]
            if 'clothes' in loaded_data:
                self.clothes = {}
                for slot, c_data in loaded_data['clothes'].items():
                    self.clothes[slot] = item_factory.create_item_from_dict(c_data) if c_data else None
                    
            self.dialog_flags = set(loaded_data.get('dialog_flags', []))
            self.special_dialogs = loaded_data.get('special_dialogs', [])

        self.knockback_velocity = [0, 0]
        self.knockback_timer = 0

        self.aggro_timer = 0
        self.current_attacker = None

        self.inventory = []
        self.inventory = []
        id_name = f"ID: {self.name}"
        id_card = Item.create_from_name(id_name)
        if id_card:
            id_text = f"Name: {self.name}\nSex: {self.sex}"
            id_card.text = id_text
            id_card.original_text = id_text
            self.inventory.append(id_card)
        
        mobile = Item.create_from_name("Mobile off")
        if mobile:
            mobile.state = "off"
            self.inventory.append(mobile)

        if not self.inventory:
             random_item = Item.generate_random()
             if random_item and not random_item.liquid:
                 self.inventory.append(random_item)

        # 1. Categorize all available weapons from templates
        melee_pool = [name for name, data in ITEM_TEMPLATES.items() if data.get('type') == 'weapon_melee']
        ranged_pool = [name for name, data in ITEM_TEMPLATES.items() if data.get('type') == 'weapon_ranged']
        
        template_weapons = []
        if hasattr(self, 'loot_table'):
            for loot_dict in self.loot_table:
                item_name = loot_dict.get('item')
                if item_name in ITEM_TEMPLATES and ITEM_TEMPLATES[item_name].get('type') in ['weapon_melee', 'weapon_ranged']:
                    template_weapons.append(item_name)
        
        weapon_name = None

        # 2. Handle Weapon Assignment
        if template_weapons:
            t_ranged = [w for w in template_weapons if ITEM_TEMPLATES[w].get('type') == 'weapon_ranged']
            t_melee = [w for w in template_weapons if ITEM_TEMPLATES[w].get('type') == 'weapon_melee']
            if not self.is_friendly:
                if random.random() < 0.01 and t_ranged:
                    weapon_name = random.choice(t_ranged)
                elif t_melee:
                    weapon_name = random.choice(t_melee)
                else:
                    weapon_name = random.choice(template_weapons)
            else:
                weapon_name = random.choice(template_weapons)
        elif not self.is_friendly:
            if random.random() < 0.01 and ranged_pool:
                weapon_name = random.choice(ranged_pool)
            elif melee_pool:
                weapon_name = random.choice(melee_pool)
            else:
                weapon_name = "Knife"
        else:
            all_weapons = melee_pool + ranged_pool
            if all_weapons:
                weapon_name = random.choice(all_weapons)
            else:
                weapon_name = "Knife"

        if weapon_name:
            self.equipped_weapon = Item.create_from_name(weapon_name, randomize_durability=True)
        else:
            self.equipped_weapon = Item.create_from_name("Knife", randomize_durability=True)
            
        if not self.equipped_weapon:
             self.equipped_weapon = Item.generate_random()

        if self.equipped_weapon and self.equipped_weapon.item_type == 'weapon_ranged':
            ammo_type = self.equipped_weapon.ammo_type
            if ammo_type:
                ammo_item = Item.create_from_name(ammo_type)
                if ammo_item:
                    ammo_item.load = 50 
                    self.inventory.append(ammo_item)

        self.melee_swing_timer = 0
        self.melee_swing_angle = 0

        self.ranged_attack_timer = 0

        self.is_dead = False
        self.dead_image = False
        
        if not hasattr(self, 'angle'): self.angle = 0
        if not hasattr(self, 'dx'): self.dx = 0
        if not hasattr(self, 'dy'): self.dy = 0
            
        self.attack_range = TILE_SIZE * 1.5
        self.last_attack_time = 0
        self.attack_cooldown = 1000
        
        self.health_bar_timer = 0
        
        if not hasattr(self, 'path'): self.path = []
        if not hasattr(self, 'last_path_calc_time'): self.last_path_calc_time = 0

        if not self.images or not self.images.get('center'):
            self._load_base_sprite()
            
        self.clothes = {}
        hair_options = ['Bald', 'Mowalk', 'Cut', 'Crew', 'Long']
        predefined_clothes = template.get('predefined_clothes', {})
        clothes_slots = template.get('clothes_slots', []) 
        
        clothes_to_equip = {
            "feet": "Sneakers",
            "legs": "Pants",
            "body": "Tshirt",
            "arms": "Jacket" if random.random() < 0.2 else None,
            "hair": random.choice(hair_options)
        }
        
        for slot_name in clothes_slots:
            cloth_name = predefined_clothes.get(slot_name)
            if cloth_name:
                clothes_to_equip[slot_name] = cloth_name
            else:
                available_pool = ZombieData.ZOMBIE_CLOTHES_POOL.get(slot_name, [])
                if available_pool:
                    choice = random.choice(available_pool)
                    clothes_to_equip[slot_name] = choice['name'] if isinstance(choice, dict) else choice
                elif slot_name not in clothes_to_equip:
                    clothes_to_equip[slot_name] = None
                    
        for slot_name, cloth_name in predefined_clothes.items():
            if slot_name not in clothes_to_equip:
                clothes_to_equip[slot_name] = cloth_name
        
        for slot_name, cloth_name in clothes_to_equip.items():
            if not cloth_name:
                continue
            item = Item.create_from_name(cloth_name)
            if item:
                is_explicitly_defined = (slot_name in predefined_clothes and predefined_clothes.get(slot_name) == cloth_name)

                if not is_explicitly_defined and cloth_name in ("Tshirt", "Pants", "Jacket", "Sneakers"):
                    item.apply_color(random.choice(CLOTHING_COLORS))
                
                actual_slot = getattr(item, 'slot', slot_name)
                
                if not getattr(item, 'slot', None):
                    if cloth_name == "Pants": actual_slot = "legs"
                    elif cloth_name == "Jacket": actual_slot = "arms"
                    elif cloth_name == "Tshirt": actual_slot = "body"
                    elif cloth_name == "Sneakers": actual_slot = "feet"
                    elif cloth_name in hair_options: actual_slot = "hair"

                if actual_slot not in self.clothes:
                    self.clothes[actual_slot] = item
        
        
        self.mask = create_smooth_entity_mask(TILE_SIZE, TILE_SIZE, inset_x=2, inset_y=2)

        self.last_grid_pos = (int(self.rect.centerx // TILE_SIZE), int(self.rect.centery // TILE_SIZE))

    def attack(self, target_entity, game):
        if getattr(self, 'is_dead', False) or getattr(self, 'health', 0) <= 0:
            return
        if getattr(target_entity, 'is_dead', False) or getattr(target_entity, 'health', 1) <= 0:
            return

        # Friendly NPCs and animals are never attacked; hostile NPCs ignore zombies, while FNPCs attack zombies
        if hasattr(game, 'npcs') and target_entity in game.npcs and getattr(target_entity, 'is_friendly', False):
            return
        if getattr(target_entity, 'type', '') == 'animal' or type(target_entity).__name__ == 'Animal':
            return
        if isinstance(target_entity, Zombie) and getattr(target_entity, 'type', '') != 'animal':
            if not getattr(self, 'is_friendly', False):
                return

        dx = target_entity.rect.centerx - self.rect.centerx
        dy = target_entity.rect.centery - self.rect.centery
        self.melee_swing_angle = math.atan2(-dy, dx)
        self.aim_angle = math.degrees(self.melee_swing_angle)

        weapon = getattr(self, 'equipped_weapon', None)
        is_ranged = weapon and getattr(weapon, 'item_type', '') == 'weapon_ranged'

        base_damage = random.randint(self.min_attack, self.max_attack)
        weapon_dmg = 0
        if weapon:
            if hasattr(weapon, 'damage'):
                weapon_dmg = weapon.damage
            elif hasattr(weapon, 'min_damage') and hasattr(weapon, 'max_damage'):
                weapon_dmg = random.randint(weapon.min_damage, weapon.max_damage)
        damage_to_deal = max(1, base_damage + weapon_dmg)

        current_time = pygame.time.get_ticks()

        if is_ranged:
            if self.has_line_of_sight(target_entity.rect, game, current_time):
                self.ranged_attack_timer = 15
                if weapon and hasattr(weapon, 'sounds') and weapon.sounds.get('shoot'):
                    self.ranged_attack_timer = 15
                    game.sound_manager.play_sound(
                        weapon.sounds['shoot'],
                        subdir='items',
                        game=game,
                        source_pos=self.rect.center,
                        base_volume=0.5,
                        is_critical=True
                    )
                projectile = Projectile(
                    self.rect.centerx,
                    self.rect.centery,
                    target_entity.rect.centerx,
                    target_entity.rect.centery,
                    speed=20,
                    damage=damage_to_deal,
                    game=game
                )
                projectile.owner = self
                projectile.hostile = not getattr(self, 'is_friendly', False)
                game.projectiles.append(projectile)
        else:
            self.melee_swing_timer = 15
            if getattr(self, 'sound_attack', None):
                game.sound_manager.play_sound(
                    self.sound_attack,
                    subdir='npc',
                    game=game,
                    source_pos=self.rect.center,
                    base_volume=0.4,
                    pitch_variance=0.15
                )
            elif weapon and hasattr(weapon, 'sounds') and weapon.sounds.get('swing'):
                game.sound_manager.play_sound(
                    weapon.sounds['swing'],
                    subdir='items',
                    game=game,
                    source_pos=self.rect.center,
                    base_volume=0.4,
                    is_critical=True
                )

            if target_entity == game.player:
                if getattr(game.player, 'vehicle', None):
                    veh = game.player.vehicle
                    veh.damage_motor(random.uniform(0.5, 1.5))
                else:
                    target_entity.take_damage(game, damage_to_deal, 0, attacker=self)
            else:
                is_dead = target_entity.take_damage(damage_to_deal, game, attacker=self)
                if is_dead:
                    if isinstance(target_entity, Zombie) and getattr(target_entity, 'type', '') != 'animal' and type(target_entity).__name__ != 'NPC':
                        from core.update.combat import handle_zombie_death
                        handle_zombie_death(game, target_entity, game.items_on_ground, game.obstacles, None)
                    else:
                        target_entity.die(game)

    def update(self, game):
        if getattr(self, 'is_dead', False) or getattr(self, 'health', 0) <= 0:
            return

        if getattr(self, 'layer', 1) != getattr(game, 'current_layer_index', 1):
            return

        current_time = pygame.time.get_ticks()

        # Process physical push / knockback for all NPCs (including static & friendly FNPCs)
        if getattr(self, 'knockback_timer', 0) > 0:
            self._process_npc_knockback(game)
            if getattr(self, 'is_static', False):
                if game.player:
                    dx = game.player.rect.centerx - self.rect.centerx
                    dy = game.player.rect.centery - self.rect.centery
                    if math.hypot(dx, dy) < TILE_SIZE * 3:
                        self.aim_angle = math.degrees(math.atan2(-dy, dx))
            if self.health_bar_timer > 0:
                self.health_bar_timer -= game.dt_ms
            if getattr(self, 'ranged_attack_timer', 0) > 0:
                self.ranged_attack_timer = max(0.0, self.ranged_attack_timer - getattr(game, 'dt_mult', 1.0))
            return

        self._push_blocked = False

        if getattr(self, 'is_friendly', False):
            self._separate_overlapping_npcs(game)

        # Static friendly NPCs stay stopped at their spawn point (never wander or chase)
        if getattr(self, 'is_friendly', False):
            self.vx = 0
            self.vy = 0
            self.walk_anim_angle = 0
            self.state = 'idle'
            if game.player:
                dx = game.player.rect.centerx - self.rect.centerx
                dy = game.player.rect.centery - self.rect.centery
                if math.hypot(dx, dy) < TILE_SIZE * 3:
                    self.aim_angle = math.degrees(math.atan2(-dy, dx))
            if self.health_bar_timer > 0:
                self.health_bar_timer -= game.dt_ms
            return

        # --- HOSTILE NPC: Behaves exactly like a Zombie ---
        if getattr(self, 'knockback_timer', 0) > 0:
            super().update(game)
            return

        if getattr(self, 'aggro_timer', 0) > 0:
            self.aggro_timer -= game.dt_ms

        if hasattr(game, 'quadtree') and game.quadtree:
            nearby_entities = [
                e for e in game.quadtree.query(self.rect.inflate(128, 128))
                if e is not self and getattr(e, 'layer', 1) == self.layer
            ]
        else:
            nearby_entities = [
                e for e in getattr(game, 'active_zombies', game.zombies)
                if getattr(e, 'layer', 1) == self.layer
            ] + [
                n for n in getattr(game, 'active_npcs', getattr(game, 'npcs', []))
                if n != self and getattr(n, 'layer', 1) == self.layer
            ]
        if hasattr(game, 'cached_obstacle_grid') and game.cached_obstacle_grid:
            from core.update.utils import get_nearby_obstacles
            obstacles = get_nearby_obstacles(self.rect, game.cached_obstacle_grid, 128)
        else:
            obstacles = getattr(game, 'obstacles', [])

        self.update_ai(game.player.rect, obstacles, nearby_entities, game)

        # Smooth aim angle for weapon graphics
        if game.player:
            dx = game.player.rect.centerx - self.rect.centerx
            dy = game.player.rect.centery - self.rect.centery
            dist_to_p = math.hypot(dx, dy)
            if dist_to_p <= self.attack_range * 1.5 or getattr(self, 'state', '') == 'chasing':
                self.aim_angle = math.degrees(math.atan2(-dy, dx))
            elif abs(self.vx) > 0.1 or abs(self.vy) > 0.1:
                self.aim_angle = math.degrees(math.atan2(-self.vy, self.vx))

        if self.health_bar_timer > 0:
            self.health_bar_timer -= game.dt_ms
        if getattr(self, 'ranged_attack_timer', 0) > 0:
            self.ranged_attack_timer = max(0.0, self.ranged_attack_timer - getattr(game, 'dt_mult', 1.0))

    def _update_friendly_behavior(self, game, current_time):
        detect_radius = max(
            getattr(core.data.config, 'NPC_DETECTION_RADIUS', 5 * TILE_SIZE),
            getattr(self, 'attack_range', TILE_SIZE * 1.5),
            TILE_SIZE * 8
        )
        detect_radius_sq = detect_radius * detect_radius

        best_zombie = getattr(self, '_friendly_target', None)
        best_dist_sq = float('inf')

        if best_zombie is not None:
            if getattr(best_zombie, 'is_dead', False) or getattr(best_zombie, 'health', 0) <= 0 or getattr(best_zombie, 'layer', 1) != self.layer:
                best_zombie = None
            else:
                dx = best_zombie.rect.centerx - self.rect.centerx
                dy = best_zombie.rect.centery - self.rect.centery
                best_dist_sq = dx * dx + dy * dy
                if best_dist_sq > detect_radius_sq:
                    best_zombie = None

        if best_zombie is None or current_time - getattr(self, '_last_friendly_scan_time', 0) >= 200:
            self._last_friendly_scan_time = current_time
            if hasattr(game, 'quadtree') and game.quadtree:
                z_pool = game.quadtree.query(self.rect.inflate(int(detect_radius * 2), int(detect_radius * 2)))
            else:
                z_pool = getattr(game, 'active_zombies', game.zombies)

            candidates = []
            for z in z_pool:
                if getattr(z, 'is_dead', False) or getattr(z, 'health', 0) <= 0:
                    continue
                if getattr(z, 'type', 'zombie') == 'animal' or type(z).__name__ == 'NPC' or not isinstance(z, Zombie):
                    continue
                if getattr(z, 'layer', 1) != self.layer:
                    continue
                dx = z.rect.centerx - self.rect.centerx
                dy = z.rect.centery - self.rect.centery
                dist_sq = dx * dx + dy * dy
                if dist_sq <= detect_radius_sq:
                    candidates.append((dist_sq, z))

            candidates.sort(key=lambda item: item[0])
            best_zombie = None
            best_dist_sq = float('inf')
            for dist_sq, z in candidates:
                if self.has_line_of_sight(z.rect, game, current_time):
                    best_zombie = z
                    best_dist_sq = dist_sq
                    break
            self._friendly_target = best_zombie

        if best_zombie is not None:
            dx = best_zombie.rect.centerx - self.rect.centerx
            dy = best_zombie.rect.centery - self.rect.centery
            self.aim_angle = math.degrees(math.atan2(-dy, dx))
            self.state = 'chasing'

            if best_dist_sq <= (self.attack_range ** 2):
                self.vx = 0
                self.vy = 0
                self.walk_anim_angle = 0
                attack_cooldown = getattr(self, 'attack_cooldown', 1000)
                if current_time - getattr(self, 'last_attack_time', 0) > attack_cooldown:
                    self.attack(best_zombie, game)
                    self.last_attack_time = current_time
            else:
                if hasattr(game, 'cached_obstacle_grid') and game.cached_obstacle_grid:
                    from core.update.utils import get_nearby_obstacles
                    obstacles = get_nearby_obstacles(self.rect, game.cached_obstacle_grid, 128)
                else:
                    obstacles = getattr(game, 'obstacles', [])
                if hasattr(game, 'quadtree') and game.quadtree:
                    nearby_entities = [
                        e for e in game.quadtree.query(self.rect.inflate(128, 128))
                        if e is not self and getattr(e, 'layer', 1) == self.layer
                    ]
                else:
                    nearby_entities = [
                        e for e in getattr(game, 'active_zombies', game.zombies)
                        if getattr(e, 'layer', 1) == self.layer
                    ] + [
                        n for n in getattr(game, 'active_npcs', getattr(game, 'npcs', []))
                        if n != self and getattr(n, 'layer', 1) == self.layer
                    ]
                self.move_towards(
                    best_zombie.rect.center, obstacles, nearby_entities, game,
                    can_see_target=True, allow_break_obstacles=False
                )
            return

        if getattr(self, 'is_static', False):
            self.vx = 0
            self.vy = 0
            self.walk_anim_angle = 0
            self.state = 'idle'
            if game.player:
                dx = game.player.rect.centerx - self.rect.centerx
                dy = game.player.rect.centery - self.rect.centery
                if math.hypot(dx, dy) < TILE_SIZE * 3:
                    self.aim_angle = math.degrees(math.atan2(-dy, dx))
            return

        self.state = 'wandering'
        if core.data.config.ZOMBIE_WANDER_ENABLED and getattr(game, 'map_data', None):
            target_reached = self.wander_target and math.hypot(
                self.wander_target[0] - self.rect.centerx,
                self.wander_target[1] - self.rect.centery
            ) < TILE_SIZE
            wander_interval = core.data.config.ZOMBIE_WANDER_CHANGE_INTERVAL
            if (current_time - getattr(self, 'last_wander_change', 0) > wander_interval) or (self.wander_target is None) or target_reached:
                for _ in range(6):
                    wander_radius = 5 * TILE_SIZE
                    new_tx = self.rect.centerx + random.randint(-wander_radius, wander_radius)
                    new_ty = self.rect.centery + random.randint(-wander_radius, wander_radius)
                    gx, gy = int(new_tx // TILE_SIZE), int(new_ty // TILE_SIZE)
                    if 0 <= gy < len(game.map_data) and 0 <= gx < len(game.map_data[0]):
                        tile = game.map_manager.get_tile_at(gx, gy)
                        if not tile or not tile.get('is_obstacle', False):
                            self.wander_target = (new_tx, new_ty)
                            break
                self.last_wander_change = current_time
            if self.wander_target:
                if hasattr(game, 'cached_obstacle_grid') and game.cached_obstacle_grid:
                    from core.update.utils import get_nearby_obstacles
                    obstacles = get_nearby_obstacles(self.rect, game.cached_obstacle_grid, 128)
                else:
                    obstacles = getattr(game, 'obstacles', [])
                nearby_npcs = [n for n in getattr(game, 'active_npcs', getattr(game, 'npcs', [])) if n != self and getattr(n, 'layer', 1) == self.layer]
                self.move_towards(
                    self.wander_target, obstacles, nearby_npcs, game,
                    can_see_target=False, allow_break_obstacles=False
                )

    def _process_npc_knockback(self, game):
        obstacles = getattr(game, 'obstacles', [])
        resolve_stuck_in_obstacle(self, obstacles, game)
        my_layer = getattr(self, 'layer', 1)
        other_npcs = [
            n for n in getattr(game, 'npcs', [])
            if n is not self and not getattr(n, 'is_dead', False) and getattr(n, 'layer', 1) == my_layer
        ]
        dt_mult = getattr(game, 'dt_mult', 1.0)
        kb_x = self.knockback_velocity[0] * 0.25 * dt_mult
        kb_y = self.knockback_velocity[1] * 0.25 * dt_mult
        moved_any = False

        def _hits_obstacle(rect_check):
            for idx in rect_check.collidelistall(obstacles):
                obs = obstacles[idx]
                gx = obs.x // TILE_SIZE
                gy = obs.y // TILE_SIZE
                tile_def = game.map_manager.get_tile_at(gx, gy) if hasattr(game, 'map_manager') else None
                if tile_def and 'mask' in tile_def and getattr(self, 'mask', None):
                    offset = (obs.x - rect_check.x, obs.y - rect_check.y)
                    if self.mask.overlap(tile_def['mask'], offset):
                        return True
                else:
                    return True
            return False

        # X axis with obstacle and NPC-to-NPC collision + push propagation
        self.x += kb_x
        self.rect.x = round(self.x)
        hit_x = _hits_obstacle(self.rect)
        if not hit_x:
            cur_fx = self.x + self.rect.width * 0.5
            prev_fx = cur_fx - kb_x
            for other in other_npcs:
                if self.rect.colliderect(other.rect.inflate(-2, -2)):
                    other_fx = getattr(other, 'x', other.rect.x) + other.rect.width * 0.5
                    if abs(cur_fx - other_fx) < abs(prev_fx - other_fx):
                        if getattr(other, 'is_friendly', False):
                            if not hasattr(other, 'knockback_velocity') or isinstance(other.knockback_velocity, tuple):
                                other.knockback_velocity = [0.0, 0.0]
                            push_dir = 1.0 if kb_x > 0 else (-1.0 if kb_x < 0 else 0.0)
                            other.knockback_velocity[0] += push_dir * 1.0
                            other.knockback_timer = max(getattr(other, 'knockback_timer', 0), 120)
                        hit_x = True
                        break
        if hit_x:
            self.x -= kb_x
            self.rect.x = round(self.x)
            self.knockback_velocity[0] = 0.0
        elif abs(kb_x) > 0.01:
            moved_any = True

        # Y axis with obstacle and NPC-to-NPC collision + push propagation
        self.y += kb_y
        self.rect.y = round(self.y)
        hit_y = _hits_obstacle(self.rect)
        if not hit_y:
            cur_fy = self.y + self.rect.height * 0.5
            prev_fy = cur_fy - kb_y
            for other in other_npcs:
                if self.rect.colliderect(other.rect.inflate(-2, -2)):
                    other_fy = getattr(other, 'y', other.rect.y) + other.rect.height * 0.5
                    if abs(cur_fy - other_fy) < abs(prev_fy - other_fy):
                        if getattr(other, 'is_friendly', False):
                            if not hasattr(other, 'knockback_velocity') or isinstance(other.knockback_velocity, tuple):
                                other.knockback_velocity = [0.0, 0.0]
                            push_dir = 1.0 if kb_y > 0 else (-1.0 if kb_y < 0 else 0.0)
                            other.knockback_velocity[1] += push_dir * 1.0
                            other.knockback_timer = max(getattr(other, 'knockback_timer', 0), 120)
                        hit_y = True
                        break
        if hit_y:
            self.y -= kb_y
            self.rect.y = round(self.y)
            self.knockback_velocity[1] = 0.0
        elif abs(kb_y) > 0.01:
            moved_any = True

        self.rect.topleft = (round(self.x), round(self.y))
        if moved_any and getattr(self, 'is_static', False):
            self.start_x = self.x
            self.start_y = self.y
        self._push_blocked = (not moved_any) and (abs(kb_x) > 0.01 or abs(kb_y) > 0.01)
        self.walk_anim_angle = math.sin(time.time() * 15) * 2 if moved_any else 0

        self.knockback_timer -= getattr(game, 'dt_ms', 16)
        decay_factor = math.pow(0.9, dt_mult)
        self.knockback_velocity[0] *= decay_factor
        self.knockback_velocity[1] *= decay_factor

    def _separate_overlapping_npcs(self, game):
        if hasattr(game, 'cached_obstacle_grid') and game.cached_obstacle_grid:
            from core.update.utils import get_nearby_obstacles
            obstacles = get_nearby_obstacles(self.rect, game.cached_obstacle_grid, 128)
        else:
            obstacles = getattr(game, 'obstacles', [])
        my_layer = getattr(self, 'layer', 1)

        def _cand_hits_obstacle(rect_check):
            for idx in rect_check.collidelistall(obstacles):
                obs = obstacles[idx]
                gx = obs.x // TILE_SIZE
                gy = obs.y // TILE_SIZE
                tile_def = game.map_manager.get_tile_at(gx, gy) if hasattr(game, 'map_manager') else None
                if tile_def and 'mask' in tile_def and getattr(self, 'mask', None):
                    offset = (obs.x - rect_check.x, obs.y - rect_check.y)
                    if self.mask.overlap(tile_def['mask'], offset):
                        return True
                else:
                    return True
            return False

        my_x, my_y = self.rect.x, self.rect.y
        for other in getattr(game, 'active_npcs', getattr(game, 'npcs', [])):
            if other is self or getattr(other, 'is_dead', False) or getattr(other, 'layer', 1) != my_layer:
                continue
            if abs(other.rect.x - my_x) >= TILE_SIZE or abs(other.rect.y - my_y) >= TILE_SIZE:
                continue
            if self.rect.colliderect(other.rect):
                dx = self.rect.centerx - other.rect.centerx
                dy = self.rect.centery - other.rect.centery
                dist = math.hypot(dx, dy)
                if dist > 0.001:
                    nx, ny = (dx / dist) * 1.5, (dy / dist) * 1.5
                else:
                    nx, ny = (1.5 if id(self) > id(other) else -1.5), 0.0
                cand = self.rect.move(round(nx), round(ny))
                if not _cand_hits_obstacle(cand):
                    self.x += nx
                    self.y += ny
                    self.rect.topleft = (round(self.x), round(self.y))

    def stop_moving(self):
        self.state = 'idle'
        self.path = []      
        self.idle_timer = 500
    
    def is_in_lobby(self, game=None):
        if getattr(self, 'is_at_lobby', False) or getattr(self, 'saved', False):
            return True
        g = game or getattr(self, 'game', None)
        if not g:
            return False
        gen = getattr(g, 'generator', None)
        lobby_chunk = getattr(gen, 'lobby_chunk', None) if gen else None
        if lobby_chunk is not None and getattr(self, 'layer', 1) == 1:
            lobby_map = f"map_L1_{lobby_chunk[0]}_{lobby_chunk[1]}_map.csv"
            cur_map = getattr(getattr(g, 'map_manager', None), 'current_map_filename', '')
            npc_map = getattr(self, 'map_filename', '') or cur_map
            if npc_map == lobby_map:
                return True
        return False

    def die(self, game):
        if self.is_dead or self.is_in_lobby(game):
            return

        if not hasattr(self, 'inventory') or self.inventory is None:
            self.inventory = []

        if hasattr(self, 'equipped_weapon') and self.equipped_weapon:
            self.inventory.append(self.equipped_weapon)
            self.equipped_weapon = None
            
        EXCLUDED_CORPSE_SLOTS = ('hair', 'facial')
        if hasattr(self, 'clothes'):
            for slot, cloth_item in self.clothes.items():
                if cloth_item and slot not in EXCLUDED_CORPSE_SLOTS:
                    if getattr(cloth_item, 'slot', None) not in EXCLUDED_CORPSE_SLOTS:
                        self.inventory.append(cloth_item)
            self.clothes = {}

        if hasattr(self, 'trade_stock') and self.trade_stock:
            for it in self.trade_stock:
                self.inventory.append(it)
            self.trade_stock = []

        super().die(game)
        try:
            self.kill()
        except:
            pass

        # --- SPAWN ZOMBIES ON PLAYER RADIUS (Using spawn_zombies_multiplier) ---
        multiplier = float(getattr(self, 'spawn_zombies_multiplier', 0.0))
        if multiplier > 0 and getattr(game, 'player', None):
            from core.entities.zombie.zombie import Zombie
            from core.map.spawn_manager import find_free_spawn_tile

            base_spawns = getattr(core.data.config, 'ZOMBIES_PER_SPAWN', 1) or 1
            num_z_to_spawn = max(1, int(round(base_spawns * multiplier)))

            max_z_global = getattr(core.data.config, 'MAX_ZOMBIES_GLOBAL', 500)
            p_center = game.player.rect.center
            view_radius = getattr(game, 'player_view_radius', 10 * TILE_SIZE)
            z_layer = getattr(self, 'layer', getattr(game, 'current_layer_index', 1))
            occupied_z = {(int(ez.rect.centerx // TILE_SIZE), int(ez.rect.centery // TILE_SIZE)) for ez in game.zombies}

            for _ in range(num_z_to_spawn):
                if len(game.zombies) >= max_z_global:
                    break
                angle = random.uniform(0, math.pi * 2)
                dist = random.uniform(TILE_SIZE * 3, max(TILE_SIZE * 5, view_radius))
                zx = int(p_center[0] + math.cos(angle) * dist)
                zy = int(p_center[1] + math.sin(angle) * dist)

                free_pos = find_free_spawn_tile(game, zx, zy, layer=z_layer, max_radius=8, occupied_tiles=occupied_z)
                if free_pos:
                    z = Zombie.create_random(free_pos[0], free_pos[1], layer=z_layer)
                    if z:
                        game.zombies.append(z)

        # ---------------------------------------------------------
        # Dynamic Instant Circular NPC Respawn (10 tiles from view radius)
        # ---------------------------------------------------------
        from core.map.spawn_manager import get_out_of_sight_spawn_pos

        max_npc = getattr(core.data.config, 'MAX_NPCS_GLOBAL', 1500)
        max_npc_chunk = getattr(core.data.config, 'NPC_MAX_CHUNK', 6)
        if getattr(core.data.config, 'NPC_RESPAWN', True) and max_npc > 0 and max_npc_chunk > 0:
            num_npcs = int(getattr(core.data.config, 'NPCS_PER_SPAWN', 1))
            if num_npcs > 0:
                for _ in range(num_npcs):
                    if len(game.npcs) >= max_npc:
                        break
                    respawn_layer = getattr(self, 'layer', getattr(game, 'current_layer_index', 1))
                    spawn_pos = get_out_of_sight_spawn_pos(game, layer=respawn_layer)
                    if spawn_pos:
                        is_friendly_respawn = (respawn_layer not in (2, 3)) and (random.random() > getattr(core.data.config, 'NPC_HOSTILE_PERCENT', 0.6))
                        new_npc = NPC(
                            spawn_pos[0], 
                            spawn_pos[1], 
                            game, 
                            is_static=is_friendly_respawn, 
                            layer=respawn_layer
                        )
                        new_npc.is_friendly = is_friendly_respawn
                        new_npc.is_static = is_friendly_respawn
                        game.npcs.add(new_npc)

        max_zombies = getattr(core.data.config, 'MAX_ZOMBIES_GLOBAL', 500)
        max_z_chunk = getattr(core.data.config, 'ZOMBIE_MAX_CHUNK', 6)
        if getattr(core.data.config, 'ZOMBIE_RESPAWN', True) and max_zombies > 0 and max_z_chunk > 0:
            from core.entities.zombie.zombie import Zombie
            num_zombies = int(getattr(core.data.config, 'ZOMBIES_PER_SPAWN', 1))
            if num_zombies > 0:
                respawn_layer = getattr(self, 'layer', getattr(game, 'current_layer_index', 1))
                occupied_z = {(int(ez.rect.centerx // TILE_SIZE), int(ez.rect.centery // TILE_SIZE)) for ez in game.zombies}
                for _ in range(num_zombies):
                    if len(game.zombies) >= max_zombies:
                        break
                    spawn_pos = get_out_of_sight_spawn_pos(game, layer=respawn_layer, occupied_tiles=occupied_z)
                    if spawn_pos:
                        zombie = Zombie.create_random(spawn_pos[0], spawn_pos[1], layer=respawn_layer)
                        game.zombies.append(zombie)

        if hasattr(game, 'spatial_manager'):
            game.spatial_manager.rebuild_zombie_grid()

        # Add death burst visual effect
        if hasattr(game, 'splashes'):
            game.splashes.append({
                'pos': (self.rect.centerx, self.rect.bottom), 
                'time': pygame.time.get_ticks(),
                'duration': 250, 
                'radius': 5,    
                'type': 'death_burst'
            })

        self.rect.x = -9999
        self.rect.y = -9999