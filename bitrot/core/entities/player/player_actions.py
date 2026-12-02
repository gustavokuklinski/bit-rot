# core/entities/player/player_actions.py

import random
import os
import math
from core.data.config import *
import core.messages
from core.messages import display_message
from core.entities.item.item import Item
from core.entities.zombie.corpse import Corpse
from core.data.recipe_manager import RecipeManager
from core.data.localization import tr
from core.entities.item.item_helpers import is_container_on_player


class PlayerActions:
    def start_action(self, action_name, base_duration_mult, callback, xp_reward=5, 
                     allow_walk=False, cancel_on_move=False, on_cancel=None, 
                     action_sound=None, action_sound_subdir='items'):
        if self.action_timer > 0:
            display_message(tr('msg', "Busy..."))
            return False

        UNIT_TIME = 60
        agility = self.attributes.get('agility', 0.0)
        agility = max(0.0, min(10.0, agility))
        base_seconds = 3.0 - (0.2 * agility)
        
        total_duration = int(UNIT_TIME * base_seconds * base_duration_mult)
        
        # Stop any previous action sound channel
        if getattr(self, 'action_sound_channel', None):
            try:
                self.action_sound_channel.stop()
            except Exception:
                pass
            self.action_sound_channel = None

        self.action_timer = total_duration
        self.action_total_time = total_duration
        self.action_name = action_name
        self.action_callback = callback
        self.action_xp_reward = xp_reward
        self.action_allow_walk = allow_walk
        self.action_cancel_on_move = cancel_on_move
        self.action_on_cancel = on_cancel

        # Start looping action sound if provided
        if action_sound:
            target_game = getattr(self, 'game', None) or getattr(core.messages, '_game_instance', None)
            if target_game and hasattr(target_game, 'sound_manager'):
                self.action_sound_channel = target_game.sound_manager.play_sound(
                    action_sound,
                    subdir=action_sound_subdir,
                    game=target_game,
                    source_pos=self.rect.center,
                    base_volume=0.5,
                    loops=-1,
                    is_critical=True
                )
        
        display_message(f"{action_name}...")
        return True

    def consume_item(self, item, source_type, item_index, container_item=None, is_auto_drink=False, game=None, target_part=None):
        if self.action_timer > 0 and not is_auto_drink:
            display_message(tr('msg', "Busy..."))
            return False

        # Restrict 'Use' to items in player inventory/possession unless allow_use is True
        is_on_player = (source_type in ('inventory', 'belt', 'gear')) or (source_type == 'container' and container_item and is_container_on_player(container_item, self))
        is_allowed = is_on_player or getattr(item, 'allow_use', False)
        if not is_allowed:
            display_message(tr('msg', "Item must be in inventory to use."))
            return False

        # Proximity check if using from an external container or maptile
        if not is_on_player:
            check_obj = container_item if (container_item and hasattr(container_item, 'rect')) else item
            if check_obj and hasattr(check_obj, 'rect'):
                dist = math.hypot(self.rect.centerx - check_obj.rect.centerx, self.rect.centery - check_obj.rect.centery)
                if dist > TILE_SIZE * 2.5:
                    display_message(tr('msg', "Too far away to use."))
                    return False

            if container_item:
                from core.entities.item.item_helpers import is_container_closed_or_locked
                if is_container_closed_or_locked(container_item, self):
                    display_message(tr('msg', "Container is closed."))
                    return False

        if getattr(item, 'item_type', '').lower() == 'recipe':
            self.read_recipe_book(item)
            return True

        # Requirement Check Logic
        required_item_found = None
        required_source = None
        required_index = -1
        required_container = None

        if hasattr(item, 'require') and item.require:
            raw_req = item.require
            if isinstance(raw_req, dict) and 'type' in raw_req:
                raw_req = raw_req['type']
            candidates = []
            if isinstance(raw_req, list):
                candidates = raw_req
            elif isinstance(raw_req, str):
                if raw_req.startswith('[') and raw_req.endswith(']'):
                    candidates = [s.strip() for s in raw_req[1:-1].split(',')]
                else:
                    candidates = [raw_req]
            
            def find_candidate(cand_name):
                for i, it in enumerate(self.belt):
                    if it and it.name == cand_name:
                        if hasattr(it, 'load') and it.load is not None and it.load <= 0: continue
                        return it, 'belt', i, None
                for i, it in enumerate(self.inventory):
                    if it and it.name == cand_name:
                        if hasattr(it, 'load') and it.load is not None and it.load <= 0: continue
                        return it, 'inventory', i, None
                return None, None, None, None

            for cand in candidates:
                r_item, r_src, r_idx, r_cont = find_candidate(cand)
                if r_item:
                    required_item_found = r_item
                    required_source = r_src
                    required_index = r_idx
                    required_container = r_cont
                    break
            
            if not required_item_found:
                req_str = " or ".join(candidates)
                display_message(f"{tr('msg', 'Requires')} {req_str} {tr('msg', 'to use.')}")
                return False

        source_inventory = self._get_source_inventory(source_type, container_item)

        from core.entities.item.item_helpers import is_infinite_liquid_source
        is_infinite = container_item and is_infinite_liquid_source(container_item) and getattr(item, 'liquid', False)

        if is_infinite:
            item.load = getattr(item, 'capacity', 100) or 100

        # Custom handler for Sleeping Pills item
        if "sleeping pills" in getattr(item, 'name', '').lower():
            target_game = game or getattr(self, 'game', None) or getattr(core.messages, '_game_instance', None)

            import time
            if hasattr(item, 'load') and item.load is not None:
                item.load -= 1
                if item.load <= 0 and not is_infinite:
                    if source_type == 'belt':
                        self.belt[item_index] = None
                    elif source_type == 'inventory':
                        if item_index < len(self.inventory) and self.inventory[item_index] == item:
                            self.inventory.pop(item_index)
                        elif item in self.inventory:
                            self.inventory.remove(item)
                    elif source_type == 'gear':
                        self.clothes[item_index] = None
                    elif (source_type in ('container', 'nearby', 'container_map')) and container_item:
                        if hasattr(container_item, 'inventory'):
                            if item_index is not None and 0 <= item_index < len(container_item.inventory) and container_item.inventory[item_index] == item:
                                container_item.inventory.pop(item_index)
                            elif item in container_item.inventory:
                                container_item.inventory.remove(item)

            if target_game and hasattr(target_game, 'world_time') and target_game.world_time:
                target_game.world_time.advance_time(8.0)

            # 50% Drugs, 50% Anxiety, 50% Water, 50% Food, 50% Stamina and full health
            self.health = self.max_health
            self.stamina = self.max_stamina * 0.5
            self.drugs = 50.0
            self.anxiety = 50.0
            self.water = 50.0
            self.food = 50.0
            self.last_decay_time = time.time()

            display_message(f"{tr('msg', 'Used')} {tr('item', item.name)}. {tr('msg', 'You fell asleep for 8 hours.')}")
            return True

        if not (item.item_type.startswith('consumable') or item.item_type == 'liquid' or getattr(item, 'allow_use', False)):
            return False

        if item.load is not None and item.load <= 0 and not is_infinite:
            if not is_auto_drink:
                display_message(f"{tr('msg', 'Cannot use')} {tr('item', item.name)}{tr('msg', ', it is empty.')}")
            return False
            
        duration_mult = getattr(item, 'consume_time', 1.0)
        
        # Check action walking vs cancel-on-move
        item_type = getattr(item, 'item_type', '')
        walkable_types = {'consumable_food', 'consumable_drink', 'consumable_drugs', 'consumable_medication', 'liquid'}
        is_book = (item_type == 'consumable_book' or 'book' in item_type.lower() or item_type == 'recipe' or 'book' in getattr(item, 'name', '').lower())

        allow_walk = (item_type in walkable_types) and not is_book and is_on_player
        cancel_on_move = is_book or (not is_on_player)
        action_sound = 'read.ogg' if is_book else None

        def execute_consume():
            consumed = False
            old_alcohol = getattr(self, 'drugs', 0.0)

            if hasattr(item, 'effects') and item.effects:
                for effect in item.effects:
                    eff_type = effect['type'] 
                    targets = effect['targets'] 
                    val = effect.get('value', 0)
                    
                    for target_stat in targets:
                        if eff_type == 'restore' and target_stat == 'health':
                             if self.health >= self.max_health:
                                 consumed = False
                             else:
                                self.health = min(self.max_health, self.health + val)
                                if not is_auto_drink:
                                    display_message(f"{tr('msg', 'Used')} {tr('item', item.name)}. {tr('msg', 'Restored')} {val} {tr('msg', 'Health.')}")
                                consumed = True
                                 
                        elif hasattr(self, target_stat):
                            current_val = getattr(self, target_stat)
                            
                            if eff_type == 'restore':
                                stat_cap = 100.0
                                if target_stat == 'health': stat_cap = self.max_health
                                elif target_stat == 'stamina': stat_cap = self.max_stamina

                                new_val = min(stat_cap, current_val + val)
                                setattr(self, target_stat, new_val)
                                if target_stat != 'drugs' and not is_auto_drink:
                                    display_message(f"{tr('msg', 'Used')} {tr('item', item.name)}. {tr('msg', 'Restored')} {val} {target_stat.capitalize()}.")
                                consumed = True

                            elif eff_type == 'reduce':
                                min_cap = 0.0
                                new_val = max(min_cap, current_val - val)
                                setattr(self, target_stat, new_val)
                                if target_stat != 'drugs' and not is_auto_drink:
                                    display_message(f"{tr('msg', 'Used')} {tr('item', item.name)}. {tr('msg', 'Reduced')} {target_stat.capitalize()} {tr('msg', 'by')} {val}.")
                                consumed = True
            
            if consumed:
                if is_infinite:
                    item.load = getattr(item, 'capacity', 100) or 100
                elif hasattr(item, 'load') and item.load is not None:
                    item.load -= 1

                if old_alcohol < 30.0 <= getattr(self, 'drugs', 0.0):
                    display_message(tr('msg', "You feel dizzy and your vision narrows..."))
                    
                if hasattr(item, 'load') and item.load is not None and item.load <= 0 and not is_infinite:
                    if source_type == 'belt':
                        self.belt[item_index] = None
                    elif source_type == 'inventory':
                        if item_index < len(self.inventory) and self.inventory[item_index] == item:
                            self.inventory.pop(item_index)
                    elif source_type == 'gear':
                        self.clothes[item_index] = None
                    elif (source_type in ('container', 'nearby', 'container_map')) and container_item:
                        if hasattr(container_item, 'inventory'):
                            if item_index is not None and 0 <= item_index < len(container_item.inventory) and container_item.inventory[item_index] == item:
                                container_item.inventory.pop(item_index)
                            elif item in container_item.inventory:
                                container_item.inventory.remove(item)
                    elif source_type == 'ground':
                        target_game = game or getattr(self, 'game', None) or getattr(core.messages, '_game_instance', None)
                        if target_game and hasattr(target_game, 'items_on_ground') and item in target_game.items_on_ground:
                            target_game.items_on_ground.remove(item)
                            
                if required_item_found:
                    if hasattr(required_item_found, 'load') and required_item_found.load is not None:
                        required_item_found.load -= 1
                        if required_item_found.load <= 0:
                            if required_source == 'belt':
                                self.belt[required_index] = None
                            elif required_source == 'inventory':
                                try:
                                    idx = self.inventory.index(required_item_found)
                                    self.inventory.pop(idx)
                                except ValueError: pass
                            elif required_source == 'container' and required_container:
                                try:
                                    idx = required_container.inventory.index(required_item_found)
                                    required_container.inventory.pop(idx)
                                except ValueError: pass
                            
                            display_message(f"{tr('item', required_item_found.name)} {tr('msg', 'used up.')}")

        if is_auto_drink or duration_mult <= 0:
            execute_consume()
            return True
        else:
            return self.start_action(
                f"Using {tr('item', item.name)}",
                duration_mult,
                execute_consume,
                xp_reward=5,
                allow_walk=allow_walk,
                cancel_on_move=cancel_on_move,
                action_sound=action_sound,
                action_sound_subdir='items'
            )

    def toggle_utility_item(self, item, source, index, container_item):
        if not hasattr(item, 'state'):
            return None

        is_on_ground = (source == 'ground') or (source == 'nearby' and getattr(container_item, 'item_type', '') == 'ground')

        # Prevent turning on/off campfires if they are not explicitly placed on the ground
        restricted_toggle_items = ["Campfire"]
        if any(name in item.name for name in restricted_toggle_items):
            if not is_on_ground or not getattr(item, 'is_placed', False):
                display_message(tr('msg', "This item can only be turned on/off when Placed on the ground."))
                return None

        new_name = ""
        if item.state == "on":
            new_name = item.name.replace(" on", " off")
        elif item.state == "off":
            if item.durability is not None and item.durability <= 0:
                display_message(f"{tr('msg', 'Cannot turn on')} {tr('item', item.name)}{tr('msg', ', it´s out of power.')}")
                return None

            # Check Requirements (Lighters/Matches) for ignition
            req_consumed = False
            if hasattr(item, 'require') and item.require:
                raw_req = item.require
                if isinstance(raw_req, dict) and 'type' in raw_req:
                    raw_req = raw_req['type']
                candidates = []
                if isinstance(raw_req, list):
                    candidates = raw_req
                elif isinstance(raw_req, str):
                    if raw_req.startswith('[') and raw_req.endswith(']'):
                        candidates = [s.strip() for s in raw_req[1:-1].split(',')]
                    else:
                        candidates = [raw_req]

                def find_candidate(cand_name):
                    for i, it in enumerate(self.belt):
                        if it and it.name == cand_name:
                            if hasattr(it, 'load') and it.load is not None and it.load <= 0: continue
                            return it, 'belt', i, None
                    for i, it in enumerate(self.inventory):
                        if it and it.name == cand_name:
                            if hasattr(it, 'load') and it.load is not None and it.load <= 0: continue
                            return it, 'inventory', i, None
                    return None, None, None, None

                required_item_found = None
                required_source = None
                required_index = -1
                required_container = None

                for cand in candidates:
                    r_item, r_src, r_idx, r_cont = find_candidate(cand)
                    if r_item:
                        required_item_found = r_item
                        required_source = r_src
                        required_index = r_idx
                        required_container = r_cont
                        break
                
                if not required_item_found:
                    req_str = " or ".join(candidates)
                    display_message(f"{tr('msg', 'Requires')} {req_str} {tr('msg', 'to turn on.')}")
                    return None
                
                if hasattr(required_item_found, 'load') and required_item_found.load is not None:
                    required_item_found.load -= 1
                    if required_item_found.load <= 0:
                        if required_source == 'belt':
                            self.belt[required_index] = None
                        elif required_source == 'inventory':
                            try: self.inventory.remove(required_item_found)
                            except ValueError: pass
                        elif required_source == 'container' and required_container:
                            try: required_container.inventory.remove(required_item_found)
                            except ValueError: pass
                        display_message(f"{tr('item', required_item_found.name)} {tr('msg', 'used up.')}")
                req_consumed = True

            # Fallback for older code behavior
            if not req_consumed and getattr(item, 'fuel_type', None) == "Matches":
                matches, m_source, m_index, m_container = self.find_fuel("Matches")
                if not matches:
                    display_message(tr('msg', "No matches to light the lantern."))
                    return None

                matches.load -= 1
                if matches.load <= 0:
                    m_inv = self._get_source_inventory(m_source, m_container)
                    if m_inv and m_index < len(m_inv) and m_inv[m_index] == matches:
                        m_inv.pop(m_index)

            new_name = item.name.replace(" off", " on")

        if not new_name:
            return None

        new_item = Item.create_from_name(new_name)
        if not new_item:
            print(f"Error: Could not find item template for '{new_name}'")
            return None

        new_item.durability = item.durability
        new_item.load = item.load
        new_item.rect.center = item.rect.center
        new_item.x = item.x
        new_item.y = item.y
        new_item.is_placed = getattr(item, 'is_placed', False)
        new_item.layer = getattr(item, 'layer', getattr(self, 'layer', 1))
        new_item.map_filename = getattr(item, 'map_filename', None)

        # Transfer SD cards and mobile state to the toggled mobile item instance
        if hasattr(item, 'app_slots') and item.app_slots is not None:
            new_item.app_slots = list(item.app_slots)
        if hasattr(item, 'radio_freq'):
            new_item.radio_freq = item.radio_freq
        if hasattr(item, 'selected_map_name'):
            new_item.selected_map_name = item.selected_map_name
        if hasattr(item, 'lan_input_text'):
            new_item.lan_input_text = item.lan_input_text
        if hasattr(item, 'mobile_active_tab'):
            new_item.mobile_active_tab = item.mobile_active_tab

        if getattr(item, 'item_type', '') == 'mobile' or 'Mobile' in getattr(item, 'name', ''):
            target_game = getattr(self, 'game', None) or getattr(core.messages, '_game_instance', None)
            if target_game and hasattr(target_game, 'modals'):
                target_game.modals = [m for m in target_game.modals if m.get('type') != 'mobile']

        # Handle ground and nearby sources
        if source == 'ground':
            return new_item
        elif source == 'nearby' and container_item:
            if getattr(container_item, 'item_type', '') == 'ground':
                return new_item
            if index is not None and 0 <= index < len(container_item.inventory):
                container_item.inventory[index] = new_item
                return new_item
        elif source and index is not None:
            source_inventory = self._get_source_inventory(source, container_item)
            if source_inventory and index < len(source_inventory) and source_inventory[index] == item:
                source_inventory[index] = new_item
                return new_item
            else:
                print(f"Error: Could not find item {tr('item', item.name)} in {source} to toggle.")
        elif item in self.belt:
            self.belt[self.belt.index(item)] = new_item
            return new_item
        elif item in self.inventory:
            self.inventory[self.inventory.index(item)] = new_item
            return new_item

        return new_item

    def read_recipe_book(self, item):
        recipes_taught = RecipeManager.get_recipes_by_magazine(item.name)
        
        if not recipes_taught:
            display_message(f"{tr('msg', 'You read')} {tr('item', item.name)}{tr('msg', ', but learn nothing new.')}")
            return

        new_recipes = [r for r in recipes_taught if r.magazine not in self.known_recipes] 
        
        if not new_recipes and item.name in self.known_recipes:
            display_message(f"{tr('msg', 'You already know the recipes in')} {tr('item', item.name)}.")
            return

        def finish_reading():
            if item.name not in self.known_recipes:
                self.known_recipes.append(item.name)
            else:
                display_message(f"{tr('msg', 'You reviewed')} {tr('item', item.name)}.")
            self.progression.award_action_xp(self, 'intelligence', 'reading', fallback=10)

        # Scale reading time by reading_speed effect
        mult, flat = self.progression.get_derived_bonus('reading_speed')
        read_speed_bonus = mult + flat
        duration = max(0.5, round(3.0 / (1.0 + read_speed_bonus), 2)) if read_speed_bonus > 0 else 3.0

        self.start_action(
            f"{tr('msg', 'Reading')} {tr('item', item.name)}",
            duration,
            finish_reading,
            cancel_on_move=True,
            action_sound='read.ogg',
            action_sound_subdir='items'
        )

    def get_item_context_options(self, item, source, container_item=None):
        options = []
        item_type = getattr(item, 'item_type', '')
        
        if getattr(item, 'is_maptile', False) or item_type in ('maptile', 'maptile_container'):
            is_on_player = (source in ('inventory', 'belt', 'gear')) or (source == 'container' and container_item and is_container_on_player(container_item, self))
            if is_on_player:
                if item_type != 'maptile_container' and hasattr(item, 'load') and getattr(item, 'load', 0) > 1:
                    return ['Place', 'Send to', 'Drop one', 'Drop all']
                return ['Place', 'Send to', 'Drop']
            else:
                if item_type != 'maptile_container' and hasattr(item, 'load') and getattr(item, 'load', 0) > 1:
                    return [{'label': 'Grab', 'sub': ['Grab All', 'Grab One', 'Grab Half']}, 'Send to']
                return ['Grab', 'Send to']
        
        if item_type == 'vehicle':
             options.append("Inspect"); return options
        if isinstance(item, Corpse):
            options.append('Open'); return options

        # Check if the item's source is in inventory, belt, gear, or a carried container
        is_on_player = (
            (source in ('inventory', 'belt', 'gear')) 
            or (source == 'container' and container_item and is_container_on_player(container_item, self))
        )

        allow_use = getattr(item, 'allow_use', False)

        # Non-player items in Nearby or external containers only get Grab and Send to (unless allow_use is set)
        if not is_on_player:
            if allow_use:
                options.append('Use')
            return options
        
        if item_type == 'text' or item_type == 'recipe' or item_type == 'map':
            if item_type == 'recipe':
                options.append('Use')
            elif item_type == 'map':
                options.append('Open')
                options.append('Write')
            else:
                options.append('Read')
                if getattr(item, 'can_write', False):
                    options.append('Write')
            if hasattr(item, 'is_stackable') and item.is_stackable():
                options.append('Drop one')
                if getattr(item, 'load', 0) > 1: options.append('Drop all')
            else: options.append('Drop')
            return options

        if item_type.startswith('consumable') or item_type == 'liquid':
            item_name = getattr(item, 'name', '')
            if item_type == 'consumable_ammo' or 'Ammo' in item_name or 'Shells' in item_name:
                pass
            else:
                if 'Use' not in options:
                    options.append('Use')
            
            if getattr(item, 'allow_belt', False):
                options.append('Equip')
                
        elif item_type in ['utility', 'mobile']:
            item_state = getattr(item, 'state', '')
            is_restricted_toggle = any(name in getattr(item, 'name', '') for name in ["Campfire"])
            is_on_ground = (source == 'ground') or (source == 'nearby' and getattr(container_item, 'item_type', '') == 'ground')
            can_toggle = True
            
            if is_restricted_toggle:
                if not is_on_ground or not getattr(item, 'is_placed', False):
                    can_toggle = False
                    
            if can_toggle:
                if item_state == 'on': options.append('Turn off')
                elif item_state == 'off': options.append('Turn on')
                
            if getattr(item, 'fuel_type', None): options.append('Reload')
            if item_type == 'mobile': options.append('Open')
            
            if getattr(item, 'allow_belt', False):
                options.append('Equip')
        
        if item_type == 'farm_seed':
            options.append('Plant')
            if getattr(item, 'allow_belt', False):
                options.append('Equip')
        elif item_type == 'cloth':
            if (getattr(item, 'capacity', 0) or 0) > 0 and not getattr(item, 'hotbar', False):
                options.append('Open')
            options.append('Equip')
        elif item_type in ['weapon_melee', 'weapon_ranged', 'weapon_throw', 'tool']:
            options.append('Equip')
            if item_type == 'weapon_ranged': options.append('Reload')
            if item_type == 'weapon_ranged' and getattr(item, 'load', None) is not None and getattr(item, 'load', 0) > 0: options.append('Get bullets')
            if getattr(item, 'destroy_tile', False): options.append('Destroy')
            if getattr(item, 'pickup_maptile', False): options.append('Pickup')
        elif item_type in ['container', 'container_disposable']:
            options.append('Open')
            options.append('Equip')
            
        is_liquid = getattr(item, 'liquid', False)
        
        if is_liquid:
            found_names = set()
            from core.entities.item.item_helpers import get_container_available_liquid
            
            def can_accept_liquid(container):
                if not container or not getattr(container, 'allow_liquid', False):
                    return False
                if get_container_available_liquid(container) <= 0:
                    return False
                if len(container.inventory) < (container.capacity or 0):
                    return True
                for inv_item in container.inventory:
                    if hasattr(inv_item, 'can_stack_with') and inv_item.can_stack_with(item):
                        if getattr(inv_item, 'load', 0) < getattr(inv_item, 'capacity', 1):
                            return True
                return False

            for b_item in self.belt:
                if can_accept_liquid(b_item):
                    found_names.add(b_item.name)
            for i_item in self.inventory:
                if can_accept_liquid(i_item):
                    found_names.add(i_item.name)
            for c_item in self.clothes.values():
                if can_accept_liquid(c_item):
                    found_names.add(c_item.name)
            
            for name in sorted(found_names):
                options.append(f"Add to {name}")

        if hasattr(item, 'is_stackable') and item.is_stackable() and getattr(item, 'load', None) is not None:
            options.append('Drop one')
            if getattr(item, 'load', 0) > 1: options.append('Drop all')
        else: 
            options.append('Drop')

        return options