import pygame
import math
import random
import core.data.config
from core.data.config import *
from core.entities.item.item import Item
from core.entities.item.item_data import ITEM_TEMPLATES, load_item_templates_data
from core.entities.zombie.zombie import Zombie
from core.entities.npc.npc import NPC
from core.entities.vehicle.vehicle_data import VehicleData
from core.messages import display_message
from core.data.localization import tr
from core.entities.item.item_helpers import find_item_recursive

class Vehicle:
    def __init__(self, name, x, y, width, height, image, stats, capacity=15, items=None, loot_table=None, facing='right'):

        self.item_type = 'vehicle'
        self.name = name

        # Fetch stats directly from the definition if they are missing or empty (e.g., during load from save state)
        if not stats:
            if not VehicleData.VEHICLE_TEMPLATES: VehicleData.load_templates()
            definition = VehicleData.get_definition_by_name(name)
            if definition and 'stats' in definition:
                merged_stats = definition['stats'].copy()
                if stats:
                    merged_stats.update(stats)
                stats = merged_stats

        # Dynamically map required tires from the JSON stats
        self.required_tires = [k for k in stats.keys() if k.startswith('tire_')]
        if not self.required_tires:
            self.required_tires = ['tire_front_left', 'tire_front_right', 'tire_back_left', 'tire_back_right']

        self.x = x
        self.y = y
        self.width = width
        self.height = height
        
        self.images = {}
        self.facing = facing
        
        if isinstance(image, dict):
            self.images = {
                k: (pygame.transform.scale(v, (TILE_SIZE, TILE_SIZE)) if v and v.get_size() != (TILE_SIZE, TILE_SIZE) else v)
                for k, v in image.items()
            }
        elif image:
            scaled_img = pygame.transform.scale(image, (TILE_SIZE, TILE_SIZE)) if image.get_size() != (TILE_SIZE, TILE_SIZE) else image
            self.images['right'] = scaled_img

        if self.images:
            self.width = TILE_SIZE
            self.height = TILE_SIZE

        self.rect = pygame.Rect(x, y, self.width, self.height)
        self.color = PURE_BLUE
        
        self.capacity = capacity
        self.inventory = items if items is not None else []
        self.max_speed = float(stats.get('max_speed', 10))
        
        # Explicit vehicle fuel capacity (independent of canister capacity)
        self.max_fuel = float(stats.get('max_fuel', stats.get('fuel_max', 100.0)))
        self.fuel = min(self.max_fuel, float(stats.get('fuel', 0.0)))
        self.battery = float(stats.get('battery', 0.0))
        self.motor = float(stats.get('motor', 0.0))

        self.lights = stats.get('lights', 'off')
        if self.lights == '1.0': self.lights = 'off' 
        
        self.light_radius = float(stats.get('lights_radius', 4.0))
        
        self.car_state = "Off" 
        
        key_val = stats.get('key', 'false').strip()
        if key_val.lower() in ['false', 'none', '0', '']:
            self.required_key_id = None 
        else:
            self.required_key_id = key_val
        
        self.equipment = {
            'motor': None,
            'key': None,
            'fuel': None,
            'battery': None
        }
        for t_slot in self.required_tires:
            self.equipment[t_slot] = None
        
        self.velocity = [0, 0]
        self.acceleration = 0.4
        self.friction = 0.4
        self.active = False 

        self.driver = None

        self.hit_entities = []
        self.id = str(uuid.uuid4())

        self._spawn_random_equipment()
        self.generate_trunk_loot(loot_table)
        self.update_stats_from_equipment()
        

        surf_mask = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
        pygame.draw.rect(surf_mask, WHITE_OPAQUE, pygame.Rect(2, 2, max(2, self.width - 4), max(2, self.height - 4)), border_radius=4)
        self.mask = pygame.mask.from_surface(surf_mask)
        
        self.engine_channel = None
        self.sounds = {}
        
        if not VehicleData.VEHICLE_TEMPLATES: VehicleData.load_templates()
        definition = VehicleData.get_definition_by_name(name)
        if definition and 'sounds' in definition:
            self.sounds = definition['sounds']


    def has_key_access(self, player=None):
        """
        Returns True ONLY if the vehicle key is physically inserted in equipment['key'].
        Keys stored in player inventory, belt, or clothes do NOT grant trunk access.
        """
        # If the vehicle doesn't require a key, access is always granted
        if not self.required_key_id or str(self.required_key_id).lower() in ['false', 'none', '']:
            return True

        # ONLY the key physically set in equipment['key'] grants access
        key_item = self.equipment.get('key')
        if key_item and self.can_equip(key_item, 'key'):
            return True

        return False

    @property
    def image(self):
        if not self.images:
            if not VehicleData.VEHICLE_TEMPLATES: VehicleData.load_templates()
            definition = VehicleData.get_definition_by_name(self.name)
            if definition and definition.get('images'):
                self.images = definition['images']
        
        img = self.images.get(self.facing)
        if not img and self.images:
            img = next(iter(self.images.values()))
            
        if img:
            if self.width != img.get_width() or self.height != img.get_height():
                 self.width = img.get_width()
                 self.height = img.get_height()
                 self.rect.size = (self.width, self.height)
                 surf_mask = pygame.Surface((self.width, self.height), pygame.SRCALPHA)
                 pygame.draw.rect(surf_mask, WHITE_OPAQUE, pygame.Rect(2, 2, max(2, self.width - 4), max(2, self.height - 4)), border_radius=4)
                 self.mask = pygame.mask.from_surface(surf_mask)
            return img
            
        return None

    @image.setter
    def image(self, value):
        if isinstance(value, dict):
            self.images = {
                k: (pygame.transform.scale(v, (TILE_SIZE, TILE_SIZE)) if v and v.get_size() != (TILE_SIZE, TILE_SIZE) else v)
                for k, v in value.items()
            }
        else:
            if value and value.get_size() != (TILE_SIZE, TILE_SIZE):
                value = pygame.transform.scale(value, (TILE_SIZE, TILE_SIZE))
            self.images = {'right': value}
            self.facing = 'right'
            if value:
                self.mask = pygame.mask.from_surface(value)

    @property
    def current_speed_val(self):
        return math.hypot(self.velocity[0], self.velocity[1])

    def brake(self, brake_force=0.9, game=None): 
        if not self.active: return
        self._brake_timer = pygame.time.get_ticks()
        multiplier = game.dt_mult if game else 1.0
        scale = math.pow(brake_force, multiplier)
        
        self.velocity[0] *= scale
        self.velocity[1] *= scale
        
        if self.current_speed_val < 0.1:
            self.velocity = [0, 0]

    def _spawn_random_equipment(self):
        veh_has_key = getattr(core.data.config, 'VEH_HAS_KEY', 0.25)
        veh_has_fuel = getattr(core.data.config, 'VEH_HAS_FUEL', 0.25)
        veh_has_motor = getattr(core.data.config, 'VEH_HAS_MOTOR', 1.0)
        veh_has_battery = getattr(core.data.config, 'VEH_HAS_BATTERY', 0.75)
        veh_has_tires = getattr(core.data.config, 'VEH_HAS_TIRES', 1.0)

        if self.required_key_id and random.random() < veh_has_key:
            key_item = Item.create_from_name(self.required_key_id)
            if key_item:
                self.equipment['key'] = key_item

        # Only randomize fuel on brand new vehicle spawns if initial fuel was not explicitly set
        if self.equipment.get('fuel') is None:
            if self.fuel > 1.0:
                tank_item = Item.create_from_name("Fuel Unit")
                if tank_item:
                    tank_item.capacity = int(self.max_fuel)
                    tank_item.load = float(self.fuel)
                    self.equipment['fuel'] = tank_item
            elif random.random() < veh_has_fuel:
                tank_item = Item.create_from_name("Fuel Unit")
                if tank_item:
                    tank_item.capacity = int(self.max_fuel)
                    # Spawns with random fuel between 10.0 and 50% tank capacity
                    tank_item.load = round(random.uniform(10.0, max(12.0, self.max_fuel * 0.5)), 1)
                    self.fuel = float(tank_item.load)
                    self.equipment['fuel'] = tank_item
            else:
                self.fuel = 0.0
        
        if random.random() < veh_has_motor:
            motor_item = Item.create_from_name("Car Engine")
            if motor_item:
                if hasattr(motor_item, 'durability') and motor_item.durability is not None:
                    motor_item.durability = float(motor_item.durability)
                self.equipment['motor'] = motor_item

        if random.random() < veh_has_battery:
            batt_item = Item.create_from_name("Car Battery")
            if batt_item:
                if hasattr(batt_item, 'durability') and hasattr(batt_item, 'max_durability'):
                    batt_item.durability = random.uniform(1.0, float(batt_item.max_durability))
                elif hasattr(batt_item, 'capacity') and batt_item.capacity:
                    if hasattr(batt_item, 'load'): 
                        batt_item.load = random.uniform(1.0, float(batt_item.capacity))
                self.equipment['battery'] = batt_item

        for tire_slot in self.required_tires:
            if random.random() < veh_has_tires:
                tire_item = Item.create_from_name("Car Tire")
                if tire_item:
                    if hasattr(tire_item, 'durability') and hasattr(tire_item, 'max_durability'):
                        tire_item.durability = random.uniform(20.0, float(tire_item.max_durability))
                    self.equipment[tire_slot] = tire_item

    def generate_trunk_loot(self, loot_table=None):
        if not loot_table: return
        if not ITEM_TEMPLATES: load_item_templates_data()
            
        for entry in loot_table:
            if len(self.inventory) >= self.capacity: break
            chance = entry.get('chance', 0)
            try: chance = float(chance)
            except (ValueError, TypeError): chance = 0.0
            
            if random.random() < chance:
                if 'type' in entry:
                    min_qty = entry.get('min', 1)
                    max_qty = entry.get('max', 1)
                    qty = random.randint(min_qty, max_qty)
                    target_type = str(entry['type']).lower().strip()
                    target_id = str(entry.get('id', entry.get('slot', ''))).lower().strip()

                    def _norm(s):
                        if s in ('hand', 'hands'): return 'hands'
                        if s in ('foot', 'feet'): return 'feet'
                        if s in ('leg', 'legs'): return 'legs'
                        if s in ('arm', 'arms'): return 'arms'
                        if s in ('face', 'facial'): return 'facial'
                        if s in ('head', 'hat', 'cap', 'helmet'): return 'head'
                        if s in ('body', 'torso', 'tshirt'): return 'body'
                        if s in ('util', 'util1', 'util2', 'util3'): return 'util'
                        return s

                    matching_items = []
                    for n, d in ITEM_TEMPLATES.items():
                        if str(d.get('type', '')).lower().strip() == target_type and not n.endswith(' on') and not n.startswith('Empty '):
                            if target_id:
                                props = d.get('properties', {})
                                slot = props.get('slot', {}).get('value') if isinstance(props.get('slot'), dict) else props.get('slot')
                                if not slot:
                                    slot = d.get('slot') or d.get('id')
                                slot_str = str(slot).lower().strip() if slot else ''
                                if slot_str != target_id and _norm(slot_str) != _norm(target_id):
                                    continue
                            matching_items.append(n)

                    if matching_items:
                        for _ in range(qty):
                            if len(self.inventory) >= self.capacity: break
                            chosen_name = random.choice(matching_items)
                            new_item = Item.create_from_name(chosen_name)
                            if new_item: self.inventory.append(new_item)
                elif 'item' in entry:
                    item_name = entry.get('item')
                    item = Item.create_from_name(item_name)
                    if item: self.inventory.append(item)

    def is_driveable(self):
        if self.motor <= 0: return False

        required_key = self.required_key_id
        if required_key and required_key.lower() != 'true':
            key_item = self.equipment.get('key')
            if not key_item or key_item.name != required_key:
                 return False

        # Strictly disallow driving if fuel is zero or empty
        if self.fuel <= 0.0:
            return False

        fuel_item = self.equipment.get('fuel')
        if not fuel_item or (hasattr(fuel_item, 'load') and fuel_item.load <= 0):
            return False
            
        battery_item = self.equipment.get('battery')
        has_power = False
        if battery_item:
            if battery_item.durability is not None and battery_item.durability > 0:
                has_power = True
            elif hasattr(battery_item, 'load') and battery_item.load is not None and battery_item.load > 0:
                has_power = True
        if not has_power: return False
        
        for t_slot in self.required_tires:
            tire = self.equipment.get(t_slot)
            if not tire or getattr(tire, 'durability', 0) <= 0:
                return False
                
        return True

    def damage_motor(self, amount):
        motor_item = self.equipment.get('motor')
        if not motor_item: return 

        if hasattr(motor_item, 'load') and motor_item.load is not None:
             motor_item.load = max(0, motor_item.load - amount)
             if motor_item.load <= 0:
                 print(f"Motor hit! Damage: {amount}. Remaining Status: {motor_item.load}/{motor_item.capacity}")
             
        elif hasattr(motor_item, 'durability') and motor_item.durability is not None:
             motor_item.durability = max(0, motor_item.durability - amount)
        
        self.update_stats_from_equipment()
        
        if self.motor <= 0:
            self.active = False
            self.car_state = "Off"
            print("Motor failed! Engine stopped.")

    def move(self, dx, dy, obstacles, game=None):
        if not self.active: return

        if game:
            from core.systems.utils import add_vehicle_trails
            now_t = pygame.time.get_ticks()
            is_braking = (now_t - getattr(self, '_brake_timer', 0)) < 350
            add_vehicle_trails(game, self, dx, dy, is_braking=is_braking)

        if abs(dx) > abs(dy):
            if dx > 0: self.facing = 'right'
            elif dx < 0: self.facing = 'left'
        elif abs(dy) > abs(dx):
            if dy > 0: self.facing = 'down'
            elif dy < 0: self.facing = 'top'

        dist = math.hypot(dx, dy)
        if dist > 0:
            # 1. FUEL: 1 unit per 2 tiles
            fuel_drain = dist / (5.0 * TILE_SIZE)
            self.fuel = max(0.0, self.fuel - fuel_drain)

            fuel_item = self.equipment.get('fuel')
            if fuel_item:
                fuel_item.load = self.fuel

            if self.fuel <= 0.0:
                self.fuel = 0.0
                if fuel_item:
                    fuel_item.load = 0.0
                self.active = False
                self.car_state = "Off"
                self.velocity = [0, 0]
                self._prev_t1 = None
                self._prev_t2 = None
                if self.engine_channel:
                    self.engine_channel.stop()
                    self.engine_channel = None
                    self._current_sound_type = None
                display_message(tr('msg', "Engine died (No Fuel)."))
                return

            # 2. TIRES: 1 durability loss per 10 tiles
            tire_degradation = dist / (20.0 * TILE_SIZE)
            broken_tire = False
            for tire_slot in self.required_tires:
                tire = self.equipment.get(tire_slot)
                if tire and hasattr(tire, 'durability') and tire.durability is not None:
                    tire.durability = max(0.0, tire.durability - tire_degradation)
                    if tire.durability <= 0.0:
                        tire.durability = 0.0
                        broken_tire = True
            
            if broken_tire:
                display_message(tr('msg', "A tire has broken!"))
                self.velocity = [0, 0]
                self.active = False
                self.car_state = "Off"
                if self.engine_channel:
                    self.engine_channel.stop()
                    self.engine_channel = None
                    self._current_sound_type = None
                return
        
        def check_collision(rect_check):
            for obstacle in obstacles:
                if rect_check.colliderect(obstacle):
                    if game:
                        gx = obstacle.x // TILE_SIZE
                        gy = obstacle.y // TILE_SIZE
                        tile_def = game.map_manager.get_tile_at(gx, gy)
                        if tile_def and 'mask' in tile_def:
                            offset = (obstacle.x - rect_check.x, obstacle.y - rect_check.y)
                            if self.mask.overlap(tile_def['mask'], offset):
                                return True, obstacle
                        else:
                            return True, obstacle
                    else:
                        return True, obstacle

            # Block vehicle from passing through any door or window (open, closed, or broken)
            if game:
                from core.systems.utils import is_rect_on_door_or_window
                if is_rect_on_door_or_window(game, rect_check):
                    return True, None

            if game:
                curr_layer = getattr(game, 'current_layer_index', 1)
                entities = game.zombies + (list(game.npcs) if hasattr(game.npcs, '__iter__') else []) + [game.player]
                for entity in entities:
                    if entity == self: continue 
                    if entity == self.driver: continue 
                    if getattr(entity, 'is_dead', False) or getattr(entity, 'health', 1) <= 0: continue
                    if getattr(entity, 'layer', curr_layer) != curr_layer: continue
                    
                    if rect_check.colliderect(entity.rect):
                        if hasattr(entity, 'mask') and entity.mask:
                             offset = (entity.rect.x - rect_check.x, entity.rect.y - rect_check.y)
                             if self.mask.overlap(entity.mask, offset):
                                 return True, entity
                        else:
                             return True, entity
            return False, None

        self.x += dx
        self.rect.x = int(self.x)
        collision, collider = check_collision(self.rect)
        
        if collision:
            is_entity = False
            if hasattr(collider, 'take_damage') or hasattr(collider, 'health') or type(collider).__name__ in ['Zombie', 'NPC', 'Player']:
                is_entity = True
            
            if is_entity:
                if collider not in self.hit_entities:
                    self.hit_entities.append(collider)
            else:
                self.x -= dx
                self.rect.x = int(self.x)
                self.velocity[0] = 0

        self.y += dy
        self.rect.y = int(self.y)
        collision, collider = check_collision(self.rect)
        
        if collision:
            is_entity = False
            if hasattr(collider, 'take_damage') or hasattr(collider, 'health') or type(collider).__name__ in ['Zombie', 'NPC', 'Player']:
                is_entity = True

            if is_entity:
                if collider not in self.hit_entities:
                    self.hit_entities.append(collider)
            else:
                self.y -= dy
                self.rect.y = int(self.y)
                self.velocity[1] = 0

    @property
    def current_light_radius(self):
        if self.lights != 'on': return 0
        if self.battery <= 0: return 0
        return self.light_radius * TILE_SIZE

    def toggle_lights(self):
        if self.lights == 'on':
            self.lights = 'off'
        else:
            battery_item = self.equipment.get('battery')
            has_power = False
            if battery_item:
                if battery_item.durability is not None and battery_item.durability > 0:
                    has_power = True
                elif hasattr(battery_item, 'load') and battery_item.load is not None and battery_item.load > 0:
                    has_power = True
            
            if has_power:
                self.lights = 'on'
            else:
                display_message(tr('msg', "Cannot turn on lights: No Battery Power."))

    def honk(self, game=None):
        """Plays the vehicle horn sound and alerts nearby zombies."""
        if not game and self.driver and hasattr(self.driver, 'game'):
            game = self.driver.game
        horn_sound = self.sounds.get('horn', 'vehicle_horn.ogg') if hasattr(self, 'sounds') else 'vehicle_horn.ogg'
        if game and hasattr(game, 'sound_manager') and horn_sound:
            game.sound_manager.play_sound(
                horn_sound,
                subdir='vehicles',
                game=game,
                source_pos=self.rect.center,
                base_volume=0.7,
                is_critical=True
            )
        if game and hasattr(game, 'emit_noise'):
            game.emit_noise(self.rect.center, radius=TILE_SIZE * 25, source_type="horn")

    def toggle_engine(self, game=None):

        driver_seat = self.driver
        if not driver_seat or type(driver_seat).__name__ != 'Player':
            display_message(tr('msg', "Cannot start engine: No driver."))
            return

        if game is None and hasattr(driver_seat, 'game'):
            game = driver_seat.game

        if self.active:
            self.active = False
            self.car_state = "Off"

            self._prev_t1 = None
            self._prev_t2 = None
            
            if self.engine_channel:
                self.engine_channel.stop()
                self.engine_channel = None

            display_message(f"{self.name} {tr('msg', 'engine turned OFF.')}")
            
            if getattr(self, '_auto_key_inserted', False) and self.equipment.get('key'):
                key_item = self.equipment.get('key')
                target_list = getattr(self, '_auto_key_container', driver_seat.inventory)
                self.remove_equipment('key')
                self._auto_key_inserted = False
                self._auto_key_container = None
                
                returned = False
                if isinstance(target_list, list):
                    if target_list is driver_seat.belt:
                        for i in range(len(driver_seat.belt)):
                            if driver_seat.belt[i] is None:
                                driver_seat.belt[i] = key_item
                                returned = True
                                break
                    elif target_list is driver_seat.inventory:
                        if len(driver_seat.inventory) < driver_seat.get_total_inventory_slots():
                            driver_seat.inventory.append(key_item)
                            if hasattr(driver_seat, 'stack_item_in_inventory'):
                                driver_seat.stack_item_in_inventory(key_item)
                            returned = True
                    else:
                        target_list.append(key_item) 
                        returned = True
                        
                if not returned:
                    if len(driver_seat.inventory) < driver_seat.get_total_inventory_slots():
                        driver_seat.inventory.append(key_item)
                        if hasattr(driver_seat, 'stack_item_in_inventory'):
                            driver_seat.stack_item_in_inventory(key_item)
                    else:
                        key_item.rect.center = driver_seat.rect.center
                        if hasattr(driver_seat, 'game') and hasattr(driver_seat.game, 'items_on_ground'):
                            driver_seat.game.items_on_ground.append(key_item)
        else:
            has_key = self.equipment.get('key') is not None
            
            if not has_key:
                found_key, src_list, idx, _ = find_item_recursive(
                    driver_seat.belt, lambda it: self.can_equip(it, 'key')
                )
                if not found_key:
                    found_key, src_list, idx, _ = find_item_recursive(
                        driver_seat.inventory, lambda it: self.can_equip(it, 'key')
                    )
                if not found_key:
                    for k, v in driver_seat.clothes.items():
                        if not v:
                            continue
                        if self.can_equip(v, 'key'):
                            found_key, src_list, idx = v, driver_seat.clothes, k
                            break
                        if hasattr(v, 'inventory') and v.inventory:
                            found_key, src_list, idx, _ = find_item_recursive(
                                v.inventory, lambda it: self.can_equip(it, 'key')
                            )
                            if found_key:
                                break

                if found_key:
                    if src_list is driver_seat.belt:
                        driver_seat.belt[idx] = None
                    elif src_list is driver_seat.clothes:
                        driver_seat.clothes[idx] = None
                    else:
                        src_list.pop(idx)

                    self.equipment['key'] = found_key
                    self.update_stats_from_equipment()
                    self._auto_key_inserted = True
                    self._auto_key_container = src_list
                    has_key = True

            battery_item = self.equipment.get('battery')
            has_power = False
            if battery_item:
                if battery_item.durability is not None and battery_item.durability > 0:
                    has_power = True
                elif hasattr(battery_item, 'load') and battery_item.load is not None and battery_item.load > 0:
                    has_power = True

            fuel_item = self.equipment.get('fuel')
            has_fuel = self.fuel > 0.0 and fuel_item and (not hasattr(fuel_item, 'load') or fuel_item.load > 0.0)
            
            missing_tires = []
            for t_slot in self.required_tires:
                tire = self.equipment.get(t_slot)
                if not tire or getattr(tire, 'durability', 0) <= 0:
                    missing_tires.append(t_slot)
            has_all_tires = len(missing_tires) == 0

            if has_key and has_power and has_fuel and has_all_tires:
                self.active = True
                self.car_state = "On"
                if game and hasattr(game, 'emit_noise'):
                    game.emit_noise(self.rect.center, radius=TILE_SIZE * 22, source_type="vehicle")
                    
                if game and 'on' in self.sounds:
                    game.sound_manager.play_sound(
                        self.sounds['on'], 
                        subdir='vehicles', 
                        game=game, 
                        source_pos=self.rect.center,
                        base_volume=0.5,
                        is_critical=True
                    )

                print(f"{self.name} engine turned ON.")
            else:
                if game and 'fail' in self.sounds:
                    game.sound_manager.play_sound(
                        self.sounds['fail'], 
                        subdir='vehicles', 
                        game=game, 
                        source_pos=self.rect.center,
                        base_volume=0.5,
                        is_critical=True
                    )

                missing = []
                if not has_key: missing.append(tr('tooltip', "Key"))
                if not has_power: missing.append(tr('tooltip', "Power"))
                if not has_fuel: missing.append(tr('tooltip', "Fuel"))
                if not has_all_tires: missing.append(tr('tooltip', "Tires"))
                display_message(f"{tr('msg', 'Cannot start. Missing/Empty:')} {', '.join(missing)}")

    def can_equip(self, item, slot):
        if slot not in self.equipment: return False

        if slot == 'key':
            if not self.required_key_id:
                item_key_id = getattr(item, 'key_id', getattr(item, 'key', None))
                if item_key_id and str(item_key_id).strip().lower() == self.name.lower():
                    self.required_key_id = str(item_key_id).strip()
                else:
                    return False

            item_type = getattr(item, 'item_type', getattr(item, 'type', None))
            if item_type != 'car_key': return False

            required_val = str(self.required_key_id).strip().lower()
            item_name = getattr(item, 'name', '').strip().lower()
            item_key_id = getattr(item, 'key_id', '')
            if item_key_id: item_key_id = str(item_key_id).strip().lower()

            return (item_name == required_val) or (item_key_id and item_key_id == required_val)
            
        elif slot == 'fuel': 
            if getattr(item, 'status_effect', None) == 'fuel' or getattr(item, 'name', '') == 'Fuel Unit':
                return True
            if hasattr(item, 'inventory') and item.inventory:
                for it in item.inventory:
                    if getattr(it, 'status_effect', None) == 'fuel' or getattr(it, 'name', '') == 'Fuel Unit':
                        return True
            return False
            
        elif slot == 'battery':
            item_type = getattr(item, 'item_type', getattr(item, 'type', None))
            return item_type == 'car_battery' or getattr(item, 'name', '') == 'Car Battery'
        
        elif slot == 'motor':
            item_type = getattr(item, 'item_type', getattr(item, 'type', None))
            return item_type == 'car_motor' or getattr(item, 'name', '') == 'Car Engine' or getattr(item, 'status', None) == 'motor'
        
        elif slot in self.required_tires:
            item_type = getattr(item, 'item_type', getattr(item, 'type', None))
            return item_type == 'car_tire' or getattr(item, 'name', '') == 'Car Tire'

        return False


        
    def close_trunk(self, game=None):
        """Immediately closes any open trunk/container modals for this vehicle."""
        if not game:
            from core.messages import _game_instance
            game = _game_instance
        if game and hasattr(game, 'modals'):
            game.modals = [m for m in game.modals if not (m.get('type') == 'container' and m.get('item') == self)]

    def refuel(self, fuel_item):
        """
        Pours fuel from a canister, container, or loose fuel unit into the vehicle tank,
        strictly respecting self.max_fuel without overriding tank capacity.
        Returns (transferred_amount, error_message).
        """
        space_available = max(0.0, self.max_fuel - self.fuel)
        if space_available <= 0:
            return 0.0, "Fuel tank is already full."

        from core.entities.item.item_helpers import is_infinite_liquid_source
        
        # Case A: fuel_item is a container holding liquid in its inventory
        source_fuel_unit = None
        if hasattr(fuel_item, 'inventory') and fuel_item.inventory:
            for it in fuel_item.inventory:
                if it and (getattr(it, 'status_effect', None) == 'fuel' or it.name == "Fuel Unit") and (getattr(it, 'load', 0) or 0) > 0:
                    source_fuel_unit = it
                    break

        # Case B: fuel_item itself is the Fuel Unit item
        if not source_fuel_unit and (getattr(fuel_item, 'status_effect', None) == 'fuel' or getattr(fuel_item, 'name', '') == "Fuel Unit"):
            source_fuel_unit = fuel_item

        if not source_fuel_unit:
            return 0.0, "Fuel container is empty or does not contain fuel."

        item_load = float(getattr(source_fuel_unit, 'load', 0) or 0)
        if item_load <= 0:
            return 0.0, "Fuel container is empty or does not contain fuel."

        transfer = min(space_available, item_load)
        self.fuel = min(self.max_fuel, self.fuel + transfer)
        
        if is_infinite_liquid_source(fuel_item):
            # Infinite sources never deplete
            source_fuel_unit.load = getattr(source_fuel_unit, 'capacity', 100)
        else:
            source_fuel_unit.load = max(0.0, item_load - transfer)
            # If stored inside a container and now depleted, remove the empty liquid stack
            if hasattr(fuel_item, 'inventory') and source_fuel_unit.load <= 0:
                if source_fuel_unit in fuel_item.inventory:
                    fuel_item.inventory.remove(source_fuel_unit)

        # Update vehicle's internal fuel tank item representation
        tank_item = self.equipment.get('fuel')
        if not tank_item:
            tank_item = Item.create_from_name("Fuel Unit")
            self.equipment['fuel'] = tank_item

        if tank_item:
            tank_item.capacity = int(self.max_fuel)
            tank_item.load = self.fuel

        #if hasattr(fuel_item, 'load'):
        #    fuel_item.load = item_load

        self.update_stats_from_equipment()
        return transfer, None



    def add_equipment(self, item, slot):
        if not self.can_equip(item, slot):
            display_message(f"{tr('msg', 'Cannot equip')} {tr('item', item.name)} {tr('msg', 'in')} {slot} {tr('msg', 'slot.')}")
            return False
        
        if slot == 'fuel':
            # Fuel is a resource, not a swappable part.
            # We add the load to the current fuel and return None so it's not given back to inventory.
            fuel_amount = float(getattr(item, 'load', 0))
            self.fuel = min(self.max_fuel, self.fuel + fuel_amount)
            
            # Sync the equipment item to the new float value
            tank_item = self.equipment.get('fuel')
            if tank_item:
                tank_item.load = self.fuel
            
            return None # Item is consumed into the tank, return nothing to inventory

        old_item = self.equipment.get(slot)
        self.equipment[slot] = item
        self.update_stats_from_equipment()
        return old_item

    def remove_equipment(self, slot):
        if slot in self.equipment:
            item = self.equipment[slot]
            self.equipment[slot] = None 
            self.update_stats_from_equipment()
            if slot == 'key':
                self.close_trunk()
            return item
        return None

    def update_stats_from_equipment(self):
        battery_item = self.equipment.get('battery')
        if battery_item:
            if hasattr(battery_item, 'durability') and battery_item.durability is not None:
                 self.battery = float(battery_item.durability)
            elif hasattr(battery_item, 'load') and battery_item.load is not None:
                 self.battery = float(battery_item.load)
            else: self.battery = 0.0 
        else: self.battery = 0 
        
        fuel_item = self.equipment.get('fuel')
        if fuel_item:
            # The FLOAT (self.fuel) is the Master. The ITEM reflects the float.
            fuel_item.capacity = int(getattr(self, 'max_fuel', 100.0))
            fuel_item.load = self.fuel 
        
        motor_item = self.equipment.get('motor')
        if motor_item:
            current = 0.0
            maximum = 100.0
            if hasattr(motor_item, 'durability') and motor_item.durability is not None:
                current = float(motor_item.durability)
                maximum = float(getattr(motor_item, 'max_durability', 100.0))
            elif hasattr(motor_item, 'load') and motor_item.load is not None:
                current = float(motor_item.load)
                maximum = float(getattr(motor_item, 'capacity', 100.0))
            
            if maximum > 0: self.motor = max(0.0, min(1.0, current / maximum))
            else: self.motor = 0.0
        else: self.motor = 0.0

    def update(self, game=None, game_map=None, dt_mult=1.0):
        self.update_stats_from_equipment()
        battery_item = self.equipment.get('battery')
        fuel_item = self.equipment.get('fuel')
        speed = self.current_speed_val

        if self.active and speed > 0.1 and game:
            # Alert zombies to moving vehicle engine
            if not hasattr(self, '_last_noise_time') or pygame.time.get_ticks() - self._last_noise_time > 1000:
                self._last_noise_time = pygame.time.get_ticks()
                if hasattr(game, 'emit_noise'):
                    game.emit_noise(self.rect.center, radius=TILE_SIZE * 18, source_type="vehicle")

            if self.fuel <= 0.0:
                self.fuel = 0.0
                if fuel_item: fuel_item.load = 0.0
                self.active = False
                self.car_state = "Off"
                display_message(tr('msg', "Engine died (No Fuel)."))
                return

            if self.battery <= 0:
                self.active = False
                self.car_state = "Off"
                display_message(tr('msg', "Engine stopped (Battery Dead/Missing)."))
                return

            if self.motor <= 0:
                self.active = False
                self.car_state = "Off"
                display_message(tr('msg', "Engine failed (Motor Destroyed/Missing)."))
                return

            for t_slot in self.required_tires:
                tire = self.equipment.get(t_slot)
                if not tire or getattr(tire, 'durability', 0) <= 0:
                    self.active = False
                    self.car_state = "Off"
                    display_message(tr('msg', f"Engine stopped ({t_slot.replace('_', ' ')} Broken/Missing)."))
                    return

            if game:
                current_speed = self.current_speed_val
                VEHICLE_BASE_VOL = 0.5
                
                # Check distance to player view radius
                dist_to_player = math.hypot(self.rect.centerx - game.player.rect.centerx, self.rect.centery - game.player.rect.centery)
                max_audible = game.sound_manager.get_max_audible_distance(game, subdir='vehicles')
                in_earshot = dist_to_player <= max_audible

                desired_sound = None
                if in_earshot:
                    desired_sound = 'idle' if current_speed < 0.5 else 'moving'

                current_sound_type = getattr(self, '_current_sound_type', None)

                # Cleanly switch states between idle and moving
                if desired_sound != current_sound_type:
                    if self.engine_channel:
                        self.engine_channel.stop()
                        self.engine_channel = None
                    self._current_sound_type = desired_sound

                    if desired_sound and desired_sound in self.sounds:
                        self.engine_channel = game.sound_manager.play_sound(
                            self.sounds[desired_sound], 
                            subdir='vehicles', 
                            game=game, 
                            source_pos=self.rect.center,
                            base_volume=VEHICLE_BASE_VOL, 
                            loops=-1
                        )

                if self.engine_channel:
                    if not in_earshot:
                        self.engine_channel.stop()
                        self.engine_channel = None
                        self._current_sound_type = None
                    else:
                        game.sound_manager.update_spatial_volume(
                            self.engine_channel, 
                            self.rect.center, 
                            game, 
                            base_volume=VEHICLE_BASE_VOL, 
                            subdir='vehicles'
                        )

        if not self.active and self.engine_channel:
            self.engine_channel.stop()
            self.engine_channel = None
            self._current_sound_type = None

            fuel_drain = 0.0001 * dt_mult
            if self.fuel > 0:
                self.fuel -= fuel_drain
                if fuel_item and hasattr(fuel_item, 'load') and fuel_item.load is not None:
                    fuel_item.load = max(0, fuel_item.load - fuel_drain)
            else:
                self.active = False
                self.car_state = "Off"
                self.velocity = [0, 0]
                self._last_actual_speed = 0.0
                display_message(tr('msg', "Engine died (No Fuel)."))

            for t_slot in self.required_tires:
                tire = self.equipment.get(t_slot)
                if not tire or getattr(tire, 'durability', 0) <= 0:
                    self.active = False
                    self.car_state = "Off"
                    self.velocity = [0, 0]
                    self._last_actual_speed = 0.0
                    display_message(tr('msg', "Engine stopped (Missing Tire)."))
                    break

        if self.lights == 'on':
            drain_amount = 0.0005 * dt_mult
            if self.battery > 0:
                self.battery -= drain_amount
                if battery_item:
                    if hasattr(battery_item, 'durability') and battery_item.durability is not None:
                        battery_item.durability = max(0, battery_item.durability - drain_amount)
                    elif hasattr(battery_item, 'load') and battery_item.load is not None:
                        battery_item.load = max(0, battery_item.load - drain_amount)
            else:
                self.battery = 0
                self.lights = 'off'
                if self.active:
                    self.active = False
                    self.car_state = "Off"
                    self.velocity = [0, 0]
                    self._last_actual_speed = 0.0
                    display_message(tr('msg', "Engine died (No Battery)."))

        has_key = self.equipment.get('key') is not None
        if not has_key:
            if self.required_key_id:
                self.close_trunk(game)
            if self.active:
                self.active = False
                self.car_state = "Off"
                self.velocity = [0, 0]
                self._last_actual_speed = 0.0
                display_message(tr('msg', "Engine stopped (Key removed)."))
             
        if not battery_item and self.active:
             self.active = False
             self.car_state = "Off"
             self.velocity = [0, 0]
             self._last_actual_speed = 0.0
             display_message(tr('msg', "Engine stopped (Battery removed)."))

        if self.driver is None:
             self.velocity = [0, 0]
             self._last_actual_speed = 0.0

    def draw(self, surface, offset_x, offset_y):
        if self.image:
            surface.blit(self.image, (self.rect.x + offset_x, self.rect.y + offset_y))
        else:
            draw_rect = self.rect.move(offset_x, offset_y)
            pygame.draw.rect(surface, self.color, draw_rect)