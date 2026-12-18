# core/entities/item/item.py
import pygame
import uuid
import random
import core.data.config
from core.data.config import *
from core.entities.item.projectile import Projectile
from core.entities.item.item_data import ITEM_TEMPLATES, load_item_templates_data
from core.entities.item.item_factory import create_item_from_name, generate_random_item
from core.data.localization import tr
from core.systems.mod_manager import mod_manager

SPRITE_CACHE = {}

class Item:
    """Base class for all in-game items."""
    def __init__(self, name, item_type, durability=None, load=None, capacity=None, color=WHITE, ammo_type=None, pellets=1, spread_angle=0, sprite_file=None, face_file=None, min_damage=None, max_damage=None, min_restore=None, max_restore=None, slot=None, defence=None, speed=None, state=None, min_light=None, max_light=None, fuel_type=None, text=None, attribute_modifiers=None, min_reduce=None, max_reduce=None, sounds=None, status_effect=None, effects=None, repair_list=None, knockback=None, machine_gun=False, firing_second=0.0, allow_sleep=False, set_respawn=False, key_id=None, firing_distance=None, disposable=False, liquid=False, allow_liquid=False, require=None, allow_belt=False, tip=None, consume_time=1.0, max_liquid=None, map_value=None, barricade_health=0, remove_items=None, remove_time=1.5, place_items=None, place_time=1.5, ammo_drop_capsule=None, allow_type=None, disallow_type=None, allow_use=False, hotbar=False, can_write=False, text_length=0, is_written=False, map_location=None, tile_char=None, is_maptile=False, destroy_tile=False, pickup_maptile=False, **kwargs):
        self.name = name
        self.item_type = item_type
        self.destroy_tile = bool(destroy_tile)
        self.pickup_maptile = bool(pickup_maptile)
        self.id = str(uuid.uuid4())
        self.durability = durability
        self.load = load
        self.capacity = capacity
        self.ammo_type = ammo_type
        self.ammo_drop_capsule = ammo_drop_capsule
        self.pellets = pellets
        self.spread_angle = spread_angle
        self.image = self.load_sprite(sprite_file)
        self.base_image = self.image
        self.face_image = self.load_sprite(face_file, scale_to_tile=False) if face_file else None
        self.base_face_image = self.face_image
        self.rect = pygame.Rect(0, 0, TILE_SIZE, TILE_SIZE)
        
        self.x = 0
        self.y = 0

        self.inventory = []

        self.color = color
        self.min_damage = min_damage
        self.max_damage = max_damage
        self.min_restore = min_restore
        self.max_restore = max_restore

        self.min_reduce = min_reduce
        self.max_reduce = max_reduce

        self.slot = slot
        self.defence = defence
        self.speed = speed

        self.state = state
        self.min_light = min_light
        self.max_light = max_light
        self.fuel_type = fuel_type

        self.text = text
        self.original_text = text
        self.can_write = bool(can_write)
        self.text_length = int(text_length) if text_length else 0
        self.is_written = bool(is_written)
        if self.item_type == 'map':
            self.can_write = True
            if self.text_length <= 0:
                self.text_length = 256
        self.map_strokes = list(kwargs.get('map_strokes', []) or [])
        self.map_texts = list(kwargs.get('map_texts', []) or [])
        self.attribute_modifiers = attribute_modifiers if attribute_modifiers is not None else {} 
        self.sounds = sounds if sounds is not None else {}

        self.status_effect = status_effect
        self.effects = effects if effects is not None else []
        self.repair_list = repair_list if repair_list is not None else []
        self.knockback = knockback
        self.machine_gun = machine_gun
        self.firing_second = firing_second
        self.key_id = key_id
        self.allow_sleep = allow_sleep
        self.set_respawn = bool(set_respawn)
        self.firing_distance = firing_distance
        self.disposable = (self.item_type == 'container_disposable') or bool(disposable)

        is_liq = (self.item_type in ('liquid', 'car_fuel')) or (self.name == 'Fuel Unit') or bool(liquid)
        self.liquid = is_liq

        self.map_location = map_location
        self.tile_char = tile_char
        self.is_maptile = is_maptile or (item_type in ('maptile', 'maptile_container'))

        if self.is_maptile and self.item_type != 'maptile_container':
            if self.capacity is None:
                self.capacity = 50
            if self.load is None and self.durability is None:
                self.load = 1

        # Initialize app_slots for mobile items
        raw_slots = kwargs.get('app_slots')
        if raw_slots is not None:
            self.app_slots = list(raw_slots)
            while len(self.app_slots) < 5:
                self.app_slots.append(None)
            self.app_slots = self.app_slots[:5]
        elif self.item_type == 'mobile' or 'mobile' in self.name.lower():
            self.app_slots = [None] * 5
        else:
            self.app_slots = None

        self.radio_freq = kwargs.get('radio_freq', None)
        self.selected_map_name = kwargs.get('selected_map_name', None)
        self.lan_input_text = kwargs.get('lan_input_text', None)
        self.mobile_active_tab = kwargs.get('mobile_active_tab', None)


        # Format allow_type and disallow_type lists
        if isinstance(allow_type, str):
            self.allow_type = [t.strip().lower() for t in allow_type.replace('[', '').replace(']', '').split(',') if t.strip()]
        elif isinstance(allow_type, (list, tuple, set)):
            self.allow_type = [str(t).strip().lower() for t in allow_type if str(t).strip()]
        else:
            self.allow_type = None

        if isinstance(disallow_type, str):
            self.disallow_type = [t.strip().lower() for t in disallow_type.replace('[', '').replace(']', '').split(',') if t.strip()]
        elif isinstance(disallow_type, (list, tuple, set)):
            self.disallow_type = [str(t).strip().lower() for t in disallow_type if str(t).strip()]
        else:
            self.disallow_type = None

        # Derive allow_liquid seamlessly from allow_type/disallow_type
        if self.allow_type is not None:
            self.allow_liquid = ('liquid' in self.allow_type) or ('car_fuel' in self.allow_type)
        elif self.disallow_type is not None and ('liquid' in self.disallow_type or 'car_fuel' in self.disallow_type):
            self.allow_liquid = False
        else:
            self.allow_liquid = str(allow_liquid).lower() == 'true' if isinstance(allow_liquid, str) else bool(allow_liquid)

        self.require = require
        
        self.allow_belt = allow_belt
        self.allow_use = str(allow_use).lower() == 'true' if isinstance(allow_use, str) else bool(allow_use)
        self.hotbar = str(hotbar).lower() == 'true' if isinstance(hotbar, str) else bool(hotbar)
        self.in_belt = False
        self.tip = tip

        self.consume_time = consume_time

        self.max_liquid = max_liquid
        self.map_value = map_value

        self.barricade_health = barricade_health
        self.remove_items = remove_items
        self.remove_time = remove_time

        self.place_items = place_items if place_items is not None else []
        self.place_time = place_time
        self.harvest = kwargs.get('harvest', None)
        self.harvest_fertilizer = kwargs.get('harvest_fertilizer', False)
        self.alias = kwargs.get('alias', None)
        self.layer = 1
        self.map_filename = None

    def apply_color(self, color):
        """Applies a tint color to the base image without destructive compounding."""
        if not color:
            return
        self.color = tuple(color)[:3]
        base = getattr(self, 'base_image', None) or self.image
        if base:
            if self.color != WHITE:
                from core.entities.item.item_factory import get_tinted_sprite
                self.image = get_tinted_sprite(base, self.name, self.color)
            else:
                self.image = base

        base_face = getattr(self, 'base_face_image', None) or getattr(self, 'face_image', None)
        if base_face:
            if self.color != WHITE:
                from core.entities.item.item_factory import get_tinted_sprite
                self.face_image = get_tinted_sprite(base_face, f"{self.name}__face", self.color)
            else:
                self.face_image = base_face

    def update_dynamic_text(self, player):
        """Replaces placeholders in the item's text dynamically."""
        # Do not overwrite Zombie or NPC IDs
        if getattr(self, 'name', '').startswith("ID: "):
            return

        if self.original_text and "[PLAYER" in self.original_text:
            from core.ui.helpers.trait_config_loader import TRAIT_DEFINITIONS

            p_name = str(getattr(player, 'name', 'Unknown'))
            p_sex = tr('ui', str(getattr(player, 'sex', 'Unknown')))

            traits_list = getattr(player, 'traits', []) or []
            if traits_list:
                trait_names = [
                    tr('trait', TRAIT_DEFINITIONS.get(t_id, {}).get('name', str(t_id).capitalize()))
                    for t_id in traits_list
                ]
                p_traits = ", ".join(trait_names)
            else:
                p_traits = tr('ui', "None")

            text = self.original_text
            text = text.replace("[PLAYER_NAME]", p_name).replace("[PLAYER NAME]", p_name)
            text = text.replace("[PLAYER_SEX]", p_sex).replace("[PLAYER SEX]", p_sex)
            text = text.replace("[PLAYER_TRAITS]", p_traits).replace("[PLAYER TRAITS]", p_traits)
            self.text = text

    def to_dict(self):
        """Serializes the item's dynamic state to a dictionary."""
        data = {
            'id': getattr(self, 'id', str(uuid.uuid4())),
            'name': self.name,
            'durability': self.durability,
            'load': self.load,
            'state': self.state,
            'layer': getattr(self, 'layer', 1),
            'map_filename': getattr(self, 'map_filename', None),
            'inventory': [i.to_dict() if hasattr(i, 'to_dict') else i for i in self.inventory] if self.inventory else []
        }
        if hasattr(self, 'color') and self.color and tuple(self.color)[:3] != WHITE:
            data['color'] = list(self.color)[:3]
            
        if getattr(self, 'allow_use', False):
            data['allow_use'] = self.allow_use

        if getattr(self, 'allow_type', None) is not None:
            data['allow_type'] = self.allow_type
        if getattr(self, 'disallow_type', None) is not None:
            data['disallow_type'] = self.disallow_type

        if getattr(self, 'in_belt', False):
            data['in_belt'] = self.in_belt

        if getattr(self, 'max_liquid', None) is not None:
            data['max_liquid'] = self.max_liquid
        
        if getattr(self, 'capacity', None) is not None:
            data['capacity'] = self.capacity

        if getattr(self, 'is_placed', False):
            data['is_placed'] = self.is_placed

        if self.text is not None:
            data['text'] = getattr(self, 'original_text', self.text)

        if getattr(self, 'is_written', False):
            data['is_written'] = True

        if getattr(self, 'map_strokes', None):
            data['map_strokes'] = self.map_strokes

        if getattr(self, 'map_texts', None):
            data['map_texts'] = self.map_texts

        if getattr(self, 'tip', None) is not None:
            data['tip'] = self.tip

        if hasattr(self, 'color') and self.color != WHITE:
            data['color'] = self.color


        if getattr(self, 'map_value', None) is not None:
            data['map_value'] = self.map_value
        
        if getattr(self, 'hotbar', False):
            data['hotbar'] = self.hotbar
        
        if getattr(self, 'seasonings', None):
            data['seasonings'] = self.seasonings
        if getattr(self, 'base_item_name', None):
            data['base_item_name'] = self.base_item_name
        if getattr(self, 'effects', None):
            data['effects'] = self.effects
        if getattr(self, 'harvest', None):
            data['harvest'] = self.harvest
        if getattr(self, 'harvest_fertilizer', False):
            data['harvest_fertilizer'] = self.harvest_fertilizer
        if getattr(self, 'alias', None):
            data['alias'] = self.alias
        
        if getattr(self, 'is_maptile', False):
            data['is_maptile'] = True
        if getattr(self, 'map_location', None):
            data['map_location'] = self.map_location
        if getattr(self, 'tile_char', None):
            data['tile_char'] = self.tile_char
        
        if getattr(self, 'destroy_tile', False):
            data['destroy_tile'] = True
        
        if getattr(self, 'pickup_maptile', False):
            data['pickup_maptile'] = True

        if getattr(self, 'app_slots', None) is not None:
            data['app_slots'] = [i.to_dict() if hasattr(i, 'to_dict') else i for i in self.app_slots[:5]]
        if getattr(self, 'radio_freq', None) is not None:
            data['radio_freq'] = self.radio_freq
        if getattr(self, 'selected_map_name', None) is not None:
            data['selected_map_name'] = self.selected_map_name
        if getattr(self, 'lan_input_text', None) is not None:
            data['lan_input_text'] = self.lan_input_text
        if getattr(self, 'mobile_active_tab', None) is not None:
            data['mobile_active_tab'] = self.mobile_active_tab
        
        return data

    @staticmethod
    def from_dict(data):
        if not data or 'name' not in data: return None
        saved_color = tuple(data['color']) if 'color' in data else None
        
        # create_from_name applies the color once
        item = Item.create_from_name(data['name'], force_color=saved_color, spawn_loot=False)
        if not item: return None
        if 'allow_type' in data: item.allow_type = data['allow_type']
        if 'disallow_type' in data: item.disallow_type = data['disallow_type']

        if 'id' in data: item.id = data['id']
        if 'durability' in data: item.durability = data['durability']
        if 'load' in data: item.load = data['load']
        if 'state' in data: item.state = data['state']
        if 'in_belt' in data: item.in_belt = data['in_belt']
        if 'is_placed' in data: item.is_placed = data['is_placed']
        item.layer = data.get('layer', 1)
        item.map_filename = data.get('map_filename', None)

        if 'text' in data and (data['text'] or item.can_write or not item.text):
            item.text = data['text']
            item.original_text = data['text']

        if 'is_written' in data:
            item.is_written = bool(data['is_written'])
        elif item.can_write and item.text and str(item.text).strip():
            item.is_written = True
        
        if 'map_strokes' in data and isinstance(data['map_strokes'], list):
            item.map_strokes = data['map_strokes']

        if 'map_texts' in data and isinstance(data['map_texts'], list):
            item.map_texts = data['map_texts']

        if 'max_liquid' in data:
            item.max_liquid = data['max_liquid']
        
        if 'capacity' in data and data['capacity'] is not None:
            item.capacity = data['capacity']

        # Ensure color is set without re-tinting over an already-tinted image
        if saved_color and getattr(item, 'color', None) != saved_color:
            item.apply_color(saved_color)

        if 'inventory' in data:
            item.inventory = []
            for i_data in data['inventory']:
                if isinstance(i_data, dict):
                    nested = Item.from_dict(i_data)
                elif isinstance(i_data, str):
                    nested = Item.create_from_name(i_data)
                else:
                    nested = None
                if nested:
                    item.inventory.append(nested)
        

        if 'map_value' in data:
            item.map_value = data['map_value']
        
        if 'allow_use' in data:
            item.allow_use = data['allow_use']
        
        if 'hotbar' in data:
            item.hotbar = data['hotbar']
        
        if 'effects' in data:
            item.effects = data['effects']
        if 'seasonings' in data:
            item.seasonings = data['seasonings']
        if 'harvest' in data:
            item.harvest = data['harvest']
        if 'harvest_fertilizer' in data:
            item.harvest_fertilizer = data['harvest_fertilizer']
        if 'base_item_name' in data:
            item.base_item_name = data['base_item_name']
        if 'alias' in data:
            item.alias = data['alias']
        
        if data.get('is_maptile'):
            item.is_maptile = True
        if 'map_location' in data:
            item.map_location = data['map_location']
        if 'tile_char' in data:
            item.tile_char = data['tile_char']

        if item.is_maptile and item.item_type != 'maptile_container':
            if item.capacity is None:
                item.capacity = 50
            if item.load is None and item.durability is None:
                item.load = 1

        if 'destroy_tile' in data:
            item.destroy_tile = bool(data['destroy_tile'])
        
        if 'pickup_maptile' in data:
            item.pickup_maptile = bool(data['pickup_maptile'])

        if 'app_slots' in data and data['app_slots'] is not None:
            item.app_slots = []
            for s_data in data['app_slots'][:5]:
                if s_data:
                    nested_sd = Item.from_dict(s_data) if isinstance(s_data, dict) else Item.create_from_name(s_data)
                    item.app_slots.append(nested_sd)
                else:
                    item.app_slots.append(None)
            while len(item.app_slots) < 5:
                item.app_slots.append(None)
        elif getattr(item, 'item_type', '') == 'mobile' or 'mobile' in getattr(item, 'name', '').lower():
            if not hasattr(item, 'app_slots') or item.app_slots is None:
                item.app_slots = [None] * 5

        if 'radio_freq' in data:
            item.radio_freq = data['radio_freq']
        if 'selected_map_name' in data:
            item.selected_map_name = data['selected_map_name']
        if 'lan_input_text' in data:
            item.lan_input_text = data['lan_input_text']
        if 'mobile_active_tab' in data:
            item.mobile_active_tab = data['mobile_active_tab']

        return item
        
    @property
    def damage(self):
        if self.min_damage is not None and self.max_damage is not None:
            base_damage = random.randint(self.min_damage, self.max_damage)
            if self.durability is not None:
                template = ITEM_TEMPLATES.get(self.name)
                if template:
                    props = template.get('properties', {})
                    if 'durability' in props and 'max' in props['durability']:
                        max_durability = float(props['durability']['max'])
                        if max_durability > 0:
                            durability_percentage = self.durability / max_durability
                            return int(base_damage * durability_percentage)
            return base_damage
        return 0

    @property
    def max_durability(self):
        template = ITEM_TEMPLATES.get(self.name)
        if template:
            props = template.get('properties', {})
            if 'durability' in props and 'max' in props['durability']:
                max_dur = float(props['durability']['max'])
                multiplier = core.data.config.DURABILITY_MULTIPLIER
                if template['type'] == 'weapon_melee':
                    multiplier *= core.data.config.WEAPON_MELEE_DURABILITY_MULTIPLIER
                elif template['type'] == 'weapon_ranged':
                    multiplier *= core.data.config.WEAPON_RANGED_DURABILITY_MULTIPLIER
                elif template['type'] == 'tool':
                    multiplier *= core.data.config.TOOL_DURABILITY_MULTIPLIER
                elif template['type'] == 'cloth':
                    multiplier *= core.data.config.CLOTH_DURABILITY_MULTIPLIER
                
                return max_dur * multiplier
                
        return self.durability or 100 
        
    @property
    def current_light_radius(self):
        if self.state != 'on' or self.min_light is None or self.max_light is None:
            return 0
        
        max_dur = self.max_durability
        if max_dur <= 0 or self.durability is None:
            return self.min_light
            
        dur_percent = max(0, min(1, self.durability / max_dur))
        light_range = self.max_light - self.min_light
        return (self.min_light + (light_range * dur_percent)) * TILE_SIZE

    def is_stackable(self):
        if self.durability is not None:
            return False
        if getattr(self, 'is_maptile', False) and getattr(self, 'item_type', '') != 'maptile_container':
            return True
        itype = getattr(self, 'item_type', '') or ''
        valid_type = (
            itype.startswith('consumable') or
            itype in [
                'weapon_throw', 'consumable', 'currency', 'resource', 'recipe', 
                'reciple', 'car_fuel', 'utility', 'liquid', 'book', 'consumable_book',
                'farm_seed', 'maptile'
            ]
        )
        if not valid_type:
            return False
        if self.capacity is not None and self.capacity > 1:
            return True
        if self.load is not None and self.load > 1:
            return True
        return False

    #def is_stackable(self):
    #    return (self.capacity is not None and self.capacity > 1 and 
    #            self.durability is None and self.item_type in ['weapon_throw','consumable','currency','resource','reciple','car_fuel','consumable_medication','consumable_drugs','consumable_drink','consumable_ammo','consumable_food', 'utility', 'liquid'])

    def can_stack_with(self, other_item):
        if not self.is_stackable() or not other_item.is_stackable():
            return False
        type_matches = (self.item_type == other_item.item_type) or (self.liquid and getattr(other_item, 'liquid', False))
        if getattr(self, 'is_maptile', False) and getattr(other_item, 'is_maptile', False):
            if getattr(self, 'item_type', '') != 'maptile_container' and getattr(other_item, 'item_type', '') != 'maptile_container':
                type_matches = True
        return (self.name == other_item.name and 
                type_matches and
                self.durability is None and
                getattr(self, 'alias', None) == getattr(other_item, 'alias', None))

    @property
    def current_damage_range(self):
        if self.min_damage is not None and self.max_damage is not None:
            if self.durability is not None:
                template = ITEM_TEMPLATES.get(self.name)
                if template:
                    props = template.get('properties', {})
                    if 'durability' in props and 'max' in props['durability']:
                        max_durability = float(props['durability']['max'])
                        if max_durability > 0:
                            durability_percentage = self.durability / max_durability
                            min_damage = int(self.min_damage * durability_percentage)
                            max_damage = int(self.max_damage * durability_percentage)
                            return (min_damage, max_damage)
            return (self.min_damage, self.max_damage)
        return (0, 0)

    def __repr__(self):
        parts = [self.name]
        if self.durability is not None:
            parts.append(f"Dur:{self.durability:.0f}")
        if self.load is not None:
            parts.append(f"Load:{self.load:.0f}")
        return "(" + ", ".join(parts) + ")"

    def load_sprite(self, sprite_file, scale_to_tile=True):
        if not sprite_file:
            return None
        
        cache_key = sprite_file if scale_to_tile else ('raw', sprite_file)
        if cache_key in SPRITE_CACHE:
            return SPRITE_CACHE[cache_key]

        try:
            if sprite_file.startswith("./data.rot/") or os.path.isabs(sprite_file):
                path = mod_manager.get_override_path(sprite_file)
            else:
                clean_file = sprite_file.replace("../", "")
                subfolder = "clothes" if self.item_type == 'cloth' else "items"
                primary_path = mod_manager.get_override_path(os.path.join(SPRITE_PATH, subfolder, clean_file))
                
                if os.path.exists(primary_path):
                    path = primary_path
                else:
                    candidates = [
                        mod_manager.get_override_path(os.path.join(SPRITE_PATH, clean_file)),
                        mod_manager.get_override_path(os.path.join(SPRITE_PATH, "player", os.path.basename(clean_file))),
                        mod_manager.get_override_path(os.path.join(SPRITE_PATH, "zombie", os.path.basename(clean_file))),
                        mod_manager.get_override_path(os.path.join(SPRITE_PATH, "animals", os.path.basename(clean_file))),
                        mod_manager.get_override_path(os.path.join(SPRITE_PATH, "items", clean_file))
                    ]
                    path = next((c for c in candidates if os.path.exists(c)), primary_path)
            
            image = pygame.image.load(path).convert_alpha()
            if scale_to_tile:
                image = pygame.transform.scale(image, (TILE_SIZE, TILE_SIZE))
            
            SPRITE_CACHE[cache_key] = image
            return image
        except Exception as e:
            print(f"Warning: Could not load sprite '{sprite_file}': {e}")
            return None

    @staticmethod
    def load_item_templates(items_dir=DATA_PATH + 'items/'):
        load_item_templates_data(items_dir)

    @staticmethod
    def generate_random():
        return generate_random_item(Item)

    @classmethod
    def create_from_name(cls, item_name, randomize_durability=False, force_color=None, spawn_loot=True, silent=False):
        return create_item_from_name(cls, item_name, randomize_durability, force_color, spawn_loot=spawn_loot, silent=silent)

    @staticmethod
    def cleanup_disposables(item_list, modals=None, message_func=None):
        if item_list is None: return

        for item in list(item_list):
            if not item: continue

            if hasattr(item, 'inventory') and item.inventory:
                Item.cleanup_disposables(item.inventory, modals, message_func)

            if getattr(item, 'disposable', False) and not getattr(item, '_drag_locked', False):
                is_empty = False
                
                if getattr(item, 'load', None) is not None:
                    is_empty = (item.load <= 0)
                elif hasattr(item, 'inventory'):
                    is_empty = (len(item.inventory) == 0)
                else:
                    is_empty = True

                if is_empty:
                    if modals:
                        for m in list(modals):
                            if m.get('item') == item:
                                modals.remove(m)
                    
                    if message_func:
                        message_func(f"Discarded empty {tr('item', item.name)}.")
                    
                    if item in item_list:
                        item_list.remove(item)

    def draw(self, surface, offset_x, offset_y, opacity=0):
        draw_rect = self.rect.move(offset_x, offset_y)
        
        if self.image:
            temp_image = self.image.copy()
            if opacity < 0:
                temp_image.fill((*WHITE, opacity), special_flags=pygame.BLEND_RGBA_MULT)
            surface.blit(temp_image, draw_rect)
        else:
            temp_surface = pygame.Surface(self.rect.size, pygame.SRCALPHA)
            temp_surface.fill((*self.color, opacity))
            surface.blit(temp_surface, draw_rect)

class Container(Item):
    def __init__(self, name, items=None, capacity=0):
        super().__init__(name, item_type='container', capacity=capacity)
        self.inventory = items if items is not None else []
        self.is_opened = True
        self.tile_def = None
        self.pre_loot = []
        self.allow_delete = False

    def open(self, game=None):
        """Generates loot from tile definition upon first interaction and plays open sound."""
        if getattr(self, 'is_opened', False):
            return

        if not game:
            import core.messages
            game = getattr(core.messages, '_game_instance', None)
            
            
        self.is_opened = True
        self.is_opening = False

        if getattr(self, 'tile_def', None):
            from core.map.map_loader import _generate_container_items
            generated = _generate_container_items(self.tile_def, game=game)
            self.inventory = list(getattr(self, 'pre_loot', [])) + generated
        else:
            self.inventory = list(getattr(self, 'pre_loot', []))

        if game and hasattr(game, 'on_container_opened'):
            game.on_container_opened(self)

        # Play open_maptile.ogg once when finished opening
        if game and hasattr(game, 'sound_manager'):
            game.sound_manager.play_sound(
                'open_maptile.ogg',
                subdir='map',
                game=game,
                source_pos=self.rect.center,
                base_volume=0.5,
                is_critical=True
            )