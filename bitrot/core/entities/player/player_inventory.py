# core/entities/player/player_inventory.py
import random
from core.data.config import *
from core.entities.item.item import Item
from core.ui.inventory_modal import get_inventory_slot_rect, get_belt_slot_rect_in_modal
from core.messages import display_message
from core.data.localization import tr
from core.placement import find_free_tile
from core.entities.item.item_helpers import is_infinite_liquid_source

class PlayerInventory:
    def get_total_inventory_slots(self):
        return self.base_inventory_slots
    
    def get_max_belt_slots(self):
        """Default is 2 slots. Adds capacity for every id='util' cloth equipped in util, util2, util3 with hotbar='true'."""
        base_slots = 2
        if hasattr(self, 'clothes') and self.clothes:
            for slot_key in ('util', 'util2', 'util3'):
                util_item = self.clothes.get(slot_key)
                if util_item and getattr(util_item, 'hotbar', False):
                    item_slot = getattr(util_item, 'slot', None)
                    if item_slot in ('util', 'util1', 'util2', 'util3'):
                        cap = getattr(util_item, 'capacity', 0) or 0
                        base_slots += max(0, int(cap))
        return base_slots

    def sync_belt_slots(self, game=None):
        """Dynamically expands or shrinks player.belt without losing items."""
        target_slots = self.get_max_belt_slots()
        current_len = len(self.belt)

        if current_len < target_slots:
            self.belt.extend([None] * (target_slots - current_len))
        elif current_len > target_slots:
            # Safely move items from the removed slots into inventory or drop them
            overflow_items = [item for item in self.belt[target_slots:] if item is not None]
            self.belt = self.belt[:target_slots]

            for item in overflow_items:
                item.in_belt = False
                if getattr(self, 'active_weapon', None) == item:
                    self.active_weapon = None

                if len(self.inventory) < self.get_total_inventory_slots():
                    self.inventory.append(item)
                    if hasattr(self, 'stack_item_in_inventory'):
                        self.stack_item_in_inventory(item)
                else:
                    target_game = game or getattr(self, 'game', None) or getattr(core.messages, '_game_instance', None)
                    if target_game and hasattr(target_game, 'items_on_ground'):
                        item.rect.center = self.rect.center
                        item.x, item.y = item.rect.topleft
                        target_game.items_on_ground.append(item)


    def find_consumable_at_mouse(self, mouse_pos):
        for i, item in enumerate(self.inventory):
            if item and item.item_type.startswith('consumable'):
                slot_rect = get_inventory_slot_rect(i)
                if slot_rect.collidepoint(mouse_pos):
                    return item, i
        return None, None

    def find_item_at_mouse(self, mouse_pos):
        for i, item in enumerate(self.inventory):
            if item:
                slot_rect = get_inventory_slot_rect(i)
                if slot_rect.collidepoint(mouse_pos):
                    return item, 'inventory', i
        return None, None, None

    def find_matching_ammo(self, weapon):
        if not weapon or not weapon.ammo_type:
            return None, None, None, None
        ammo_type_needed = weapon.ammo_type
        
        def search_recursive(container_item):
            if not hasattr(container_item, 'inventory') or not container_item.inventory:
                return None
            for i, item in enumerate(container_item.inventory):
                if item:
                    if item.item_type.startswith('consumable') and (item.load or 0) > 0 and item.name == ammo_type_needed:
                        return item, 'container', i, container_item
                    result = search_recursive(item)
                    if result: return result
            return None

        for i, item in enumerate(self.belt):
            if item:
                if item.item_type.startswith('consumable') and (item.load or 0) > 0 and item.name == ammo_type_needed:
                    return item, 'belt', i, None
                res = search_recursive(item)
                if res: return res

        for i, item in enumerate(self.inventory):
            if item:
                if item.item_type.startswith('consumable') and (item.load or 0) > 0 and item.name == ammo_type_needed:
                    return item, 'inventory', i, None
                res = search_recursive(item)
                if res: return res
        
        for slot, item in self.clothes.items():
            if item:
                if item.item_type.startswith('consumable') and (item.load or 0) > 0 and item.name == ammo_type_needed:
                    return item, 'gear', slot, None
                res = search_recursive(item)
                if res: return res

        return None, None, None, None

    def find_fuel(self, fuel_identifier):
        if not fuel_identifier: return None, None, None, None
            
        candidates = []
        if isinstance(fuel_identifier, list):
            candidates = fuel_identifier
        elif isinstance(fuel_identifier, str):
            if fuel_identifier.startswith('[') and fuel_identifier.endswith(']'):
                candidates = [s.strip() for s in fuel_identifier[1:-1].split(',')]
            else:
                candidates = [fuel_identifier]
        
        def is_match(it):
            return it and it.name in candidates and getattr(it, 'load', 0) > 0

        for i, item in enumerate(self.belt):
            if is_match(item): return item, 'belt', i, None

        for i, item in enumerate(self.inventory):
            if is_match(item): return item, 'inventory', i, None
                    
        return None, None, None, None

    def _get_source_inventory(self, source_type, container_item=None):
        if source_type == 'inventory':
            return self.inventory
        elif source_type == 'belt':
            return self.belt
        elif source_type in ['container', 'nearby', 'gear', 'clothes'] and container_item:
            return container_item.inventory
        return None

    def equip_item_to_belt(self, item, source_type, item_index, container_item=None):
        if not any(slot is None for slot in self.belt):
            display_message(tr('msg', "Belt is full."))
            return False

        source_inventory = self._get_source_inventory(source_type, container_item)
        if source_inventory is None:
             print(f"Error: Could not find source inventory for {source_type}")
             return False

        for i, slot in enumerate(self.belt):
            if slot is None:
                self.belt[i] = item
                item.in_belt = True
                if source_type == 'belt':
                    source_inventory[item_index] = None
                else:
                    source_inventory.pop(item_index)
                display_message(f"{tr('msg', 'Equipped')} {tr('item', item.name)} {tr('msg', 'to belt.')}")

                target_game = getattr(self, 'game', None) or getattr(core.messages, '_game_instance', None)
                if target_game and hasattr(target_game, 'sound_manager'):
                    target_game.sound_manager.play_sound(
                        'equip_belt.ogg',
                        subdir='items',
                        game=target_game,
                        source_pos=self.rect.center,
                        base_volume=0.5,
                        is_critical=True
                    )
                    
                return True
        return False
    
    def find_item_and_stack(self, source, index, container_item):
        source_inventory = self._get_source_inventory(source, container_item)
        if source_inventory and 0 <= index < len(source_inventory):
            item = source_inventory[index]
            return item, source_inventory
        return None, None

    def drop_item_stack(self, game, source, index, container_item, quantity):
        item, source_inventory = self.find_item_and_stack(source, index, container_item)
        if not item: return

        # --- INFINITE SOURCE LOGIC ---
        #is_infinite = container_item and getattr(container_item, 'allow_liquid', False) and getattr(item, 'liquid', False)
        is_infinite = container_item and is_infinite_liquid_source(container_item) and getattr(item, 'liquid', False)

        item_to_drop = None
        if is_infinite:
            item.load = getattr(item, 'capacity', 100)
            item_to_drop = Item.create_from_name(tr('item', item.name))
            if item_to_drop:
                transfer_amount = min(item_to_drop.capacity or 100, quantity) if quantity != 'all' else (item_to_drop.capacity or 100)
                item_to_drop.load = transfer_amount
                item_to_drop.durability = item.durability
        else:
            if quantity == 'all' or quantity >= item.load:
                item_to_drop = self.drop_item(game, source, index, container_item)
            elif quantity > 0 and item.load > 0:
                item_to_drop = Item.create_from_name(item.name)
                if not item_to_drop: return

                if getattr(item, 'is_maptile', False):
                    item_to_drop.is_maptile = True
                    item_to_drop.map_location = getattr(item, 'map_location', None)
                    item_to_drop.tile_char = getattr(item, 'tile_char', None)
                    item_to_drop.tile_def = getattr(item, 'tile_def', None)

                transfer_amount = min(item.load, quantity)
                item_to_drop.load = transfer_amount
                item_to_drop.durability = item.durability 
                
                item.load -= transfer_amount
                if item.load <= 0:
                    self.drop_item(game, source, index, container_item) 
        
        if item_to_drop:
            snap_x = (self.rect.x // TILE_SIZE) * TILE_SIZE
            snap_y = (self.rect.y // TILE_SIZE) * TILE_SIZE
            
            item_to_drop.rect.topleft = (snap_x, snap_y)
            item_to_drop.x = snap_x
            item_to_drop.y = snap_y
            item_to_drop.layer = getattr(game, 'current_layer_index', 1)
            item_to_drop.map_filename = getattr(game.map_manager, 'current_map_filename', '')

            found_pos = find_free_tile(
                item_to_drop.rect, 
                game.obstacles, 
                items_on_ground=None, 
                initial_pos=(snap_x, snap_y), 
                max_radius=2
            )
            if found_pos:
                item_to_drop.rect.topleft = found_pos
                item_to_drop.x, item_to_drop.y = found_pos

            item_to_drop.is_placed = False

            
            
            if item_to_drop not in game.items_on_ground:
                game.items_on_ground.append(item_to_drop)

            if game and hasattr(game, 'sound_manager'):
                game.sound_manager.play_sound(
                    'drop.ogg',
                    subdir='items',
                    game=game,
                    source_pos=item_to_drop.rect.center,
                    base_volume=0.5,
                    is_critical=True
                )

            return item_to_drop

        return None

    def transfer_item_stack(self, source, index, container_item, target_container, game=None):
        if self.action_timer > 0:
            display_message(tr('msg', "Busy..."))
            return

        def execute_transfer():
            item = None
            source_inventory = self._get_source_inventory(source, container_item) 
            if source_inventory and 0 <= index < len(source_inventory): item = source_inventory[index] 

            targets = []
            if target_container is self:
                targets.append({'inv': self.inventory, 'cap': self.base_inventory_slots, 'name': "Inventory", 'obj': self})
            elif target_container and hasattr(target_container, 'inventory'):
                targets.append({'inv': target_container.inventory, 'cap': target_container.capacity or 0, 'name': target_container.name, 'obj': target_container})
            else: return

            if not item: return
            
            is_item_liquid = getattr(item, 'liquid', False)
            is_infinite = container_item and is_infinite_liquid_source(container_item) and is_item_liquid
            
            if is_infinite:
                item.load = getattr(item, 'capacity', 100) # Ensure map tile stays at max capacity
                remaining_load = 9999
            else:
                remaining_load = item.load

            for target in targets:
                target_obj = target.get('obj')
                if str(getattr(target_obj, 'allow_liquid', False)).lower() != str(is_item_liquid).lower():
                    continue
                    
                target_inv = target['inv']
                for target_item in target_inv:
                    if target_item.can_stack_with(item):
                        item_max_cap = getattr(target_obj, 'max_liquid', None) if is_item_liquid else target_item.capacity
                        if item_max_cap is None:
                            item_max_cap = target_item.capacity or 100
                            
                        available_space = item_max_cap - target_item.load
                        transfer = min(available_space, remaining_load)
                        target_item.load += transfer
                        target_item.capacity = item_max_cap
                        remaining_load -= transfer
                        if not is_infinite:
                            item.load = remaining_load
                        if remaining_load <= 0: break
            
            if not is_infinite and item.load <= 0:
                if source_inventory and 0 <= index < len(source_inventory) and source_inventory[index] == item:
                    if source == 'belt':
                        self.belt[index] = None
                        item.in_belt = False
                    else:
                        source_inventory.pop(index)
                    if game and getattr(container_item, 'item_type', '') == 'ground' and item in game.items_on_ground:
                        game.items_on_ground.remove(item)
                dest_name = targets[0]['name'] if targets else "Inventory"
                
                display_message(f"{tr('msg', 'Merged all of')} {tr('item', item.name)} {tr('msg', 'into')} {dest_name}.")
                return
                
            if remaining_load > 0:
                transferred = False
                for target in targets:
                    target_obj = target.get('obj')
                    if str(getattr(target_obj, 'allow_liquid', False)).lower() != str(is_item_liquid).lower():
                        continue
                        
                    target_inv = target['inv']
                    target_cap = target['cap']
                    target_name = target['name']

                    if len(target_inv) < target_cap:
                        new_stack = Item.create_from_name(tr('item', item.name))
                        max_cap_allowed = new_stack.capacity or 100
                        if is_item_liquid and getattr(target_obj, 'max_liquid', None) is not None:
                            max_cap_allowed = target_obj.max_liquid
                            new_stack.capacity = max_cap_allowed

                        transfer_amt = min(max_cap_allowed, remaining_load)
                        new_stack.load = transfer_amt
                        new_stack.durability = item.durability
                        target_inv.append(new_stack)
                        remaining_load -= transfer_amt
                        
                        if not is_infinite:
                            item.load = remaining_load
                            if item.load <= 0:
                                if source_inventory and 0 <= index < len(source_inventory) and source_inventory[index] == item:
                                    if source == 'belt':
                                        self.belt[index] = None
                                        item.in_belt = False
                                    else:
                                        source_inventory.pop(index)
                                    if game and getattr(container_item, 'item_type', '') == 'ground' and item in game.items_on_ground:
                                        game.items_on_ground.remove(item)

                        display_message(f"{tr('msg', 'Sent')} {transfer_amt} {tr('item', item.name)} {tr('msg', 'to')} {target_name}.")
                        transferred = True
                        if remaining_load <= 0: break 
                
                if not transferred and not is_infinite:
                    display_message(f"{tr('msg', 'Inventory full. Could not transfer remaining')} {remaining_load}.")

        def is_on_player(container):
            if not container: return False
            if container is self: return True 
            
            if hasattr(container, 'inventory'):
                if container.inventory is self or container.inventory is getattr(self, 'inventory', None):
                    return True

            if isinstance(container, str):
                if container in ['inventory', 'belt', 'gear', 'clothes']: return True
                if hasattr(self, 'clothes') and container in self.clothes: return True
                return False

            c_id = getattr(container, 'id', None)
            
            def check_recursive(items):
                if not items: return False
                items_to_check = items.values() if isinstance(items, dict) else items
                for item in items_to_check:
                    if not item: continue
                    if item is container or (c_id is not None and getattr(item, 'id', None) == c_id): return True
                    if hasattr(item, 'inventory') and item.inventory:
                        if check_recursive(item.inventory): return True
                return False

            if hasattr(self, 'belt') and check_recursive(self.belt): return True
            if hasattr(self, 'clothes') and check_recursive(self.clothes): return True
            if hasattr(self, 'inventory') and check_recursive(self.inventory): return True
            return False

        source_is_on_player = is_on_player(source) or is_on_player(container_item)
        target_is_on_player = is_on_player(target_container)
        
        needs_timer = not (source_is_on_player and target_is_on_player)
        action_label = "Looting" if not source_is_on_player and target_is_on_player else "Transferring"

        if needs_timer: self.start_action(action_label, 1.5, execute_transfer, xp_reward=2)
        else: execute_transfer()

    def drop_item(self, game, source, index, container_item=None):
        if self.drop_cooldown > 0:
            display_message(tr('msg', "Cannot drop items so quickly."))
            return None

        item_to_drop = None
        
        if source == 'inventory' and index < len(self.inventory):
            item_to_drop = self.inventory.pop(index)
        elif source == 'belt' and index < len(self.belt):
            item_to_drop = self.belt[index]
            self.belt[index] = None
            if item_to_drop: item_to_drop.in_belt = False
            if self.active_weapon == item_to_drop: self.active_weapon = None
        elif source == 'gear':
            item_to_drop = self.clothes.get(index) 
            self.clothes[index] = None
        elif source in ['container', 'nearby', 'gear', 'clothes'] and container_item and index < len(container_item.inventory):
            item_to_drop = container_item.inventory.pop(index)

        if item_to_drop:
            snap_x = (self.rect.x // TILE_SIZE) * TILE_SIZE
            snap_y = (self.rect.y // TILE_SIZE) * TILE_SIZE
            
            item_to_drop.rect.topleft = (snap_x, snap_y)
            item_to_drop.x = snap_x
            item_to_drop.y = snap_y
            item_to_drop.layer = getattr(game, 'current_layer_index', 1)
            item_to_drop.map_filename = getattr(game.map_manager, 'current_map_filename', '')
            
            found_pos = find_free_tile(
                item_to_drop.rect, 
                game.obstacles, 
                items_on_ground=None, 
                initial_pos=(snap_x, snap_y), 
                max_radius=2
            )
            
            if found_pos:
                item_to_drop.rect.topleft = found_pos
                item_to_drop.x, item_to_drop.y = found_pos
                item_to_drop.is_placed = False
            else:
                item_to_drop.is_placed = False

            
            
            if item_to_drop not in game.items_on_ground:
                game.items_on_ground.append(item_to_drop)

            self.drop_cooldown = 10 
            return item_to_drop
        return None

    def stack_item_in_inventory(self, item_to_stack):
        if not item_to_stack.is_stackable(): return 
        
        if getattr(item_to_stack, 'load', None) is None:
            item_to_stack.load = 1
        if getattr(item_to_stack, 'capacity', None) is None:
            item_to_stack.capacity = 50 if (getattr(item_to_stack, 'is_maptile', False) and getattr(item_to_stack, 'item_type', '') != 'maptile_container') else 100

        for item in self.inventory:
            if item is item_to_stack: continue
            if item.can_stack_with(item_to_stack):
                item_cap = item.capacity if (item.capacity is not None and item.capacity > 0) else (50 if getattr(item, 'is_maptile', False) else 100)
                item_load = item.load if item.load is not None else 1
                available_space = max(0, item_cap - item_load)
                transfer = min(available_space, item_to_stack.load)
                if transfer > 0:
                    item.load = item_load + transfer
                    item.capacity = item_cap
                    item_to_stack.load -= transfer
                    if item_to_stack.load <= 0:
                        if item_to_stack in self.inventory:
                            self.inventory.remove(item_to_stack)
                        return

        for item in self.belt:
            if item is item_to_stack: continue
            if item and item.can_stack_with(item_to_stack):
                item_cap = item.capacity if (item.capacity is not None and item.capacity > 0) else (50 if getattr(item, 'is_maptile', False) else 100)
                item_load = item.load if item.load is not None else 1
                available_space = max(0, item_cap - item_load)
                transfer = min(available_space, item_to_stack.load)
                if transfer > 0:
                    item.load = item_load + transfer
                    item.capacity = item_cap
                    item_to_stack.load -= transfer
                    if item_to_stack.load <= 0:
                        if item_to_stack in self.inventory:
                            self.inventory.remove(item_to_stack)
                        return

    def find_water_to_auto_drink(self):
        WATER_ITEM_NAME = 'Water Unit'

        def is_valid_water(item):
            return (
                item is not None
                and item.name == WATER_ITEM_NAME
                and (getattr(item, 'load', 0) or 0) > 0
            )

        def search_recursive(container_item):
            if not hasattr(container_item, 'inventory') or not container_item.inventory:
                return None
            for i, item in enumerate(container_item.inventory):
                if is_valid_water(item):
                    return item, 'container', i, container_item
                result = search_recursive(item)
                if result:
                    return result
            return None

        # 1. Search Belt
        for i, item in enumerate(self.belt):
            if is_valid_water(item):
                return item, 'belt', i, None
            res = search_recursive(item)
            if res:
                return res

        # 2. Search Inventory
        for i, item in enumerate(self.inventory):
            if is_valid_water(item):
                return item, 'inventory', i, None
            res = search_recursive(item)
            if res:
                return res

        # 3. Search Equipped Clothes / Gear (Bags, Vests, etc.)
        for slot, item in self.clothes.items():
            if is_valid_water(item):
                return item, 'gear', slot, None
            res = search_recursive(item)
            if res:
                return res

        return None, None, None, None