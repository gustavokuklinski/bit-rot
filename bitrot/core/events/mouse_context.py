# core/events/mouse_context.py

import os
import pygame
import uuid
import math
import random
import re
import core.data.config
from core.data.config import *
from core.entities.item.item import Item
from core.data.recipe_manager import RecipeManager
from core.entities.zombie.corpse import Corpse
from core.entities.animal.animal import Animal
from core.ui.inventory_modal import get_belt_hud_slot_rect, get_inventory_slot_rect
from core.ui.container_modal import get_container_slot_rect
from core.messages import display_message
from core.data.localization import tr
from core.entities.item.item_data import ITEM_TEMPLATES
from core.ui.crafting_common import is_recipe_relevant_to_item
from core.entities.item.item_helpers import (
    is_infinite_liquid_source, is_container_on_player, is_valid_send_to_container, 
    item_allows_belt, is_container_closed_or_locked, player_has_any_item, does_allow_delete
)
from core.events.mouse_context_helpers import (
    get_fuel_icon, is_fuel_item, get_player_fuel_units,
    consume_player_fuel_units, calculate_boat_fuel_cost,
    is_barricade_item, teleport_player_to_chunk
)
from core.events.mouse_context_submenus import (
    build_equip_submenu, build_send_to_submenu,
    build_remove_fuel_submenu, build_crafts_submenu, build_grab_submenu
)
from core.events.mouse_context_actions import (
    handle_context_menu_click, remove_from_source
)

def handle_right_click(game, mouse_pos):
    game.context_menu['active'] = False
    game.context_menu['options'] = []
    game.context_menu['rects'] = []
    game.context_menu['action_map'] = []
    game.context_menu['tooltips'] = {}
    game.context_menu['last_hovered_sub'] = -1
    game.context_menu.pop('craft_recipes', None)

    clicked_item = None
    click_source = None
    click_index = -1
    click_container_item = None
    click_modal_type = None

    # Find the single topmost modal under mouse_pos based on z-order
    top_modal = None
    for modal in reversed(game.modals):
        if modal.get('rect') and modal['rect'].collidepoint(mouse_pos):
            top_modal = modal
            break

    # Unconditionally define is_over_any_modal so it is available on all code paths
    is_over_any_modal = (top_modal is not None)

    # If right-clicking on a modal, bring it to the front (focused)
    if top_modal:
        if game.modals[-1] != top_modal:
            game.modals.remove(top_modal)
            game.modals.append(top_modal)


        modal = top_modal
        if modal['type'] == 'inventory':
            if modal.get('active_tab', 'Inventory') == 'Inventory':
                for i, item in enumerate(game.player.inventory):
                    if item and get_inventory_slot_rect(i, modal['position']).collidepoint(mouse_pos):
                        clicked_item, click_source, click_index = item, 'inventory', i
                        click_modal_type = 'inventory'
                        break
            
            elif modal.get('active_tab') in modal.get('container_mapping', {}):
                container = modal['container_mapping'][modal['active_tab']]
                if container:
                    pos_for_calc = (modal['rect'].x, modal['rect'].y + 40)
                    for i, item in enumerate(container.inventory):
                        if item and get_container_slot_rect(pos_for_calc, i).collidepoint(mouse_pos):
                            clicked_item, click_source, click_index = item, 'container', i
                            click_container_item = container
                            click_modal_type = 'inventory'
                            break
                            
            elif modal.get('active_tab') == 'Gear':
                if 'gear_slot_rects' in modal:
                    for slot_name, slot_rect in modal['gear_slot_rects'].items():
                        if slot_rect.collidepoint(mouse_pos):
                            item = game.player.clothes.get(slot_name)
                            if item:
                                clicked_item, click_source, click_index = item, 'gear', slot_name
                                click_modal_type = 'inventory'
                                break

        elif modal['type'] == 'gear':
            active_tab = modal.get('active_tab', 'Gear')
            if active_tab == 'Gear':
                if 'gear_slot_rects' in modal:
                    for slot_name, slot_rect in modal['gear_slot_rects'].items():
                        if slot_rect.collidepoint(mouse_pos):
                            item = game.player.clothes.get(slot_name)
                            if item:
                                clicked_item, click_source, click_index = item, 'gear', slot_name
                                click_modal_type = 'gear'
                                break
            elif active_tab in modal.get('container_mapping', {}):
                container = modal['container_mapping'][active_tab]
                if container:
                    pos_for_calc = (modal['rect'].x, modal['rect'].y + 40)
                    for i, item in enumerate(container.inventory):
                        if item and get_container_slot_rect(pos_for_calc, i).collidepoint(mouse_pos):
                            clicked_item, click_source, click_index, click_container_item = item, 'container', i, container
                            click_modal_type = 'gear'
                            break

        elif modal['type'] == 'container':
            container = modal['item']
            for i, item in enumerate(container.inventory):
                if item and get_container_slot_rect(modal['position'], i).collidepoint(mouse_pos):
                    clicked_item, click_source, click_index, click_container_item = item, 'container', i, container
                    click_modal_type = 'container'
                    break
        
        elif modal['type'] == 'slots':
            for slot_data in modal.get('slot_rects', []):
                if slot_data['rect'].collidepoint(mouse_pos):
                    c = slot_data['container']
                    i = slot_data['index']
                    if i < len(c.inventory):
                        clicked_item, click_source, click_index, click_container_item = c.inventory[i], 'container', i, c
                        click_modal_type = 'slots'
                        break
        
        elif modal['type'] == 'vehicle':
            if modal.get('active_tab') == 'Mechanics' and 'equipment_rects' in modal:
                for slot_name, slot_rect in modal['equipment_rects'].items():
                    if slot_rect.collidepoint(mouse_pos):
                        veh = modal['vehicle']
                        existing_item = veh.equipment.get(slot_name)
                        
                        if existing_item:
                            clicked_item = existing_item
                            click_source = 'vehicle_equipment'
                            click_index = slot_name
                            click_container_item = veh
                            break
                        else:
                            # Empty slot clicked: only allow insert key if locked
                            if slot_name != 'key' and veh.equipment.get('key') is None:
                                display_message(tr('msg', "Vehicle requires key inserted in the Key slot."))
                                return

                            
                            return

        elif modal['type'] == 'nearby':
            active_tab_label = modal.get('active_tab')
            active_container = None
            for tab_data in modal.get('tabs_data', []):
                if tab_data['label'] == active_tab_label:
                    active_container = tab_data['container']
                    break
            
            content_rect = modal.get('content_rect')
            if active_container and hasattr(active_container, 'inventory') and content_rect:
                # Disallow right-click inspection if container is closed or vehicle trunk is locked
                is_closed = is_container_closed_or_locked(active_container, game.player)
                if not is_closed:
                    pos = content_rect.topleft
                    for i, item in enumerate(active_container.inventory):
                        if item and get_container_slot_rect(pos, i).collidepoint(mouse_pos):
                            clicked_item, click_source, click_index, click_container_item = item, 'nearby', i, active_container
                            click_modal_type = 'nearby'
                            break

        if not clicked_item:
            return

    if not clicked_item and not is_over_any_modal:
        for i, item in enumerate(game.player.belt):
            if item and get_belt_hud_slot_rect(i, game=game).collidepoint(mouse_pos):
                clicked_item = item
                click_source = 'belt'
                click_index = i
                click_modal_type = 'belt'
                break

    if not clicked_item and not is_over_any_modal:
        adjusted_mouse_pos = (mouse_pos[0] - game.viewport_left_offset, mouse_pos[1])
        world_pos = game.screen_to_world(adjusted_mouse_pos)

        curr_layer = getattr(game, 'current_layer_index', 1)
        max_interact_dist_sq = (TILE_SIZE * 2.5) ** 2
        for i, ground_item in enumerate(game.items_on_ground):
            if getattr(ground_item, 'layer', 1) != curr_layer:
                continue
            if isinstance(ground_item, Animal) or getattr(ground_item, 'type', '') == 'animal':
                continue
            if ground_item.rect.collidepoint(world_pos):
                dx = game.player.rect.centerx - ground_item.rect.centerx
                dy = game.player.rect.centery - ground_item.rect.centery
                dist_sq = dx*dx + dy*dy
                if dist_sq < max_interact_dist_sq:
                    clicked_item = ground_item
                    click_source = 'ground'
                    click_index = i
                    click_container_item = None
                    click_modal_type = 'ground'
                    break
                else:
                    display_message(tr('msg', "Item is too far away to interact with."))

        if not clicked_item:
            p_grid_x = int(game.player.rect.centerx // TILE_SIZE)
            p_grid_y = int(game.player.rect.centery // TILE_SIZE)

            for i, container in enumerate(game.containers):
                if container.rect.collidepoint(world_pos):
                    is_vehicle = getattr(container, 'item_type', '') == 'vehicle'
                    if is_vehicle:
                        dx = game.player.rect.centerx - container.rect.centerx
                        dy = game.player.rect.centery - container.rect.centery
                        in_range = (dx * dx + dy * dy) < (TILE_SIZE * 2.5) ** 2
                    else:
                        c_gx = int(container.rect.centerx // TILE_SIZE)
                        c_gy = int(container.rect.centery // TILE_SIZE)
                        in_range = (abs(c_gx - p_grid_x) <= 1 and abs(c_gy - p_grid_y) <= 1)

                    if in_range:
                        clicked_item = container
                        click_source = 'container_map'
                        click_index = i
                        click_container_item = None
                        break
                    else:
                        display_message(tr('msg', "Item is too far away to interact with."))

        # If not clicked directly on the rect, check if the grid tile belongs to a container
        if not clicked_item:
            grid_x = int(world_pos[0] // TILE_SIZE)
            grid_y = int(world_pos[1] // TILE_SIZE)
            tile_rect = pygame.Rect(grid_x * TILE_SIZE, grid_y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            p_grid_x = int(game.player.rect.centerx // TILE_SIZE)
            p_grid_y = int(game.player.rect.centery // TILE_SIZE)

            for i, container in enumerate(game.containers):
                if hasattr(container, 'rect') and container.rect.colliderect(tile_rect):
                    is_vehicle = getattr(container, 'item_type', '') == 'vehicle'
                    if is_vehicle:
                        dx = game.player.rect.centerx - container.rect.centerx
                        dy = game.player.rect.centery - container.rect.centery
                        in_range = (dx * dx + dy * dy) < (TILE_SIZE * 2.5) ** 2
                    else:
                        in_range = (abs(grid_x - p_grid_x) <= 1 and abs(grid_y - p_grid_y) <= 1)

                    if in_range:
                        clicked_item = container
                        click_source = 'container_map'
                        click_index = i
                        click_container_item = None
                        break
                    else:
                        display_message(tr('msg', "Item is too far away to interact with."))

        if not clicked_item:
            if game.player.rect.collidepoint(world_pos):
                clicked_item = game.player
                click_source = 'player_self'
                click_index = 0
                click_container_item = None

        if not clicked_item:
            for npc in game.npcs:
                # Context menu strictly on static friendly NPCs
                if npc.rect.collidepoint(world_pos) and getattr(npc, 'is_static', False) and npc.is_friendly and npc.aggro_timer <= 0:
                    clicked_item = npc
                    click_source = 'npc'
                    click_index = 0
                    break

        if not clicked_item:
            grid_x = int(world_pos[0] // TILE_SIZE)
            grid_y = int(world_pos[1] // TILE_SIZE)
            tile = game.map_manager.get_tile_at(grid_x, grid_y)

            tile_cx = (grid_x + 0.5) * TILE_SIZE
            tile_cy = (grid_y + 0.5) * TILE_SIZE
            dx = game.player.rect.centerx - tile_cx
            dy = game.player.rect.centery - tile_cy
            dist_sq = dx*dx + dy*dy

            # Resolve ground and base characters with layer fallback
            ground_data = getattr(game, 'ground_data', None)
            if not ground_data and hasattr(game, 'all_ground_layers'):
                ground_data = game.all_ground_layers.get(getattr(game, 'current_layer_index', 1), [])

            map_data = getattr(game, 'map_data', None)
            if not map_data and hasattr(game, 'all_map_layers'):
                map_data = game.all_map_layers.get(getattr(game, 'current_layer_index', 1), [])

            g_char = ""
            if ground_data and 0 <= grid_y < len(ground_data) and 0 <= grid_x < len(ground_data[grid_y]):
                g_char = str(ground_data[grid_y][grid_x]).strip()

            b_char = ""
            if map_data and 0 <= grid_y < len(map_data) and 0 <= grid_x < len(map_data[grid_y]):
                b_char = str(map_data[grid_y][grid_x]).strip()

            char = b_char or g_char

            if tile or g_char or b_char:
                is_boat = (
                    (tile and (tile.get('type') == "maptile_teleport" or 
                     tile.get('name') in ("tp_boat", "teleport_boat") or
                     'boat' in str(tile.get('name', '')).lower())) or
                    char in ("tp_boat", "teleport_boat") or
                    b_char in ("tp_boat", "teleport_boat") or
                    g_char in ("tp_boat", "teleport_boat")
                )

                is_water = not is_boat and (
                    g_char.lower().startswith('water_') or 
                    b_char.lower().startswith('water_') or 
                    'water_' in g_char.lower() or 
                    'water_' in b_char.lower() or
                    (tile and 'water_' in str(tile.get('name', '')).lower())
                )

                is_petrol = not is_boat and (
                    g_char.lower().startswith('petrol_') or 
                    b_char.lower().startswith('petrol_') or 
                    'petrol_' in g_char.lower() or 
                    'petrol_' in b_char.lower() or
                    (tile and 'petrol_' in str(tile.get('name', '')).lower())
                )

                is_farm_tile = (
                    (tile and tile.get('type') in ('maptile_plant', 'maptile_harvest')) or
                    char.startswith('farm_plant_') or char.startswith('farm_harvest_')
                )

                is_door_window = (
                    (tile and (tile.get('is_statable') or tile.get('is_window'))) or 
                    '_open' in char.lower() or 
                    '_close' in char.lower() or 
                    '_broke' in char.lower() or
                    'door' in char.lower() or 
                    'window' in char.lower() or
                    (tile and tile.get('name') and ('door' in tile['name'].lower() or 'window' in tile['name'].lower()))
                )

                is_sleep_tile = bool(tile and (tile.get('allow_sleep') or str(tile.get('allow_sleep', '')).lower() in ('true', '1')))
                is_respawn_tile = bool(tile and (tile.get('set_respawn') or str(tile.get('set_respawn', '')).lower() in ('true', '1')))
                p_grid_x = int(game.player.rect.centerx // TILE_SIZE)
                p_grid_y = int(game.player.rect.centery // TILE_SIZE)
                is_adjacent_tile = (abs(grid_x - p_grid_x) <= 1 and abs(grid_y - p_grid_y) <= 1)
                tile_dist = math.hypot(game.player.rect.centerx - tile_cx, game.player.rect.centery - tile_cy)

                # Water tiles can be targeted up to 4.5 tiles for fishing; other objects require 1-2 tiles
                if is_water:
                    is_tile_in_range = (tile_dist <= TILE_SIZE * 4.5)
                else:
                    is_tile_in_range = is_adjacent_tile or (dist_sq <= (TILE_SIZE * 2.0) ** 2)

                if tile and tile.get('type') == "maptile_car":
                    is_tile_in_range = is_tile_in_range or (dist_sq <= (TILE_SIZE * 2.0) ** 2)

                if is_boat or is_water or is_petrol or is_door_window or is_farm_tile or is_sleep_tile or (tile and tile.get('type') == "maptile_car"):
                    if is_tile_in_range:
                        if tile and tile.get('type') == "maptile_car":
                            vehicle = game.map_manager.get_vehicle_at(grid_x, grid_y)
                            if vehicle:
                                clicked_item = vehicle
                                click_source = 'container_map'
                                click_index = 0
                        elif is_sleep_tile or is_respawn_tile:
                            clicked_item = {
                                'name': tile.get('name', 'Bed'),
                                'type': 'map_tile',
                                'sub_type': 'sleep_tile' if is_sleep_tile else 'respawn_tile',
                                'set_respawn': is_respawn_tile,
                                'grid_x': grid_x,
                                'grid_y': grid_y,
                                'tile_def': tile,
                                'char': char
                            }
                            click_source = 'map_tile'
                            vehicle = game.map_manager.get_vehicle_at(grid_x, grid_y)
                            if vehicle:
                                clicked_item = vehicle
                                click_source = 'container_map'
                                click_index = 0

                        elif is_boat:
                            if getattr(game.player, 'vehicle', None):
                                display_message(tr('msg', "Exit the vehicle to use the boat"))
                                return

                            clicked_item = {
                                'name': tile.get('name', 'Boat') if tile else 'Boat', 
                                'type': 'maptile_teleport', 
                                'grid_x': grid_x, 
                                'grid_y': grid_y, 
                                'char': char
                            }
                            click_source = 'map_tile'

                        elif is_water or is_petrol:
                            clicked_item = {
                                'name': 'Water' if is_water else 'Petrol',
                                'type': 'liquid_source',
                                'liquid_name': 'Dirty Water Unit' if is_water else 'Crude Oil Unit',
                                'grid_x': grid_x, 
                                'grid_y': grid_y,
                                'tile_pos': (grid_x * TILE_SIZE + TILE_SIZE // 2, grid_y * TILE_SIZE + TILE_SIZE // 2),
                                'char': char,
                                'g_char': g_char
                            }
                            click_source = 'liquid_source'

                        elif is_farm_tile:
                            crop = game.map_manager.get_crop(grid_x, grid_y)
                            clicked_item = {
                                'name': tile.get('name', 'Plant') if tile else 'Plant',
                                'type': 'map_tile',
                                'sub_type': 'farm_crop',
                                'grid_x': grid_x,
                                'grid_y': grid_y,
                                'char': char,
                                'crop': crop
                            }
                            click_source = 'map_tile'

                        elif is_door_window:
                            clicked_item = {
                                'name': tile.get('name', 'Object') if tile else 'Object', 
                                'type': 'map_tile', 
                                'grid_x': grid_x, 
                                'grid_y': grid_y, 
                                'state': tile.get('state') if tile else None,
                                'char': char
                            }
                            click_source = 'map_tile'
                    else:
                        display_message(tr('msg', "Too far away to interact."))

    if not clicked_item:
        adjusted_mouse_pos = (mouse_pos[0] - game.viewport_left_offset, mouse_pos[1])
        world_pos = game.screen_to_world(adjusted_mouse_pos)
        for light in game.map_lights:
            if light['rect'].collidepoint(world_pos):
                clicked_item = light
                click_source = 'light_source'
                click_index = 0
                break

    if clicked_item:
        game.context_menu['active'] = True
        game.context_menu['item'] = clicked_item
        game.context_menu['source'] = click_source
        game.context_menu['index'] = click_index
        game.context_menu['container_item'] = click_container_item
        game.context_menu['position'] = mouse_pos
        
        if 'tooltips' not in game.context_menu:
            game.context_menu['tooltips'] = {}
        game.context_menu['colors'] = {}

        options = []

        def _apply_sleep_option_state():
            sleep_tt = tr('tooltip', "Only can sleep between: 22:00 and 00:00")
            game.context_menu['tooltips']['Sleep'] = sleep_tt

            wt = getattr(game, 'world_time', None)
            can_sleep = False
            if wt and hasattr(wt, 'is_sleep_time'):
                can_sleep = wt.is_sleep_time()
            elif wt and hasattr(wt, 'game_time_ms') and hasattr(wt, 'day_length_ms') and wt.day_length_ms:
                exact_hour = (wt.game_time_ms / wt.day_length_ms) * 24.0
                can_sleep = (22.0 <= exact_hour < 24.0)

            from core.events.mouse_context_helpers import find_player_sleeping_pills
            has_pills = (find_player_sleeping_pills(game.player)[0] is not None)

            if not can_sleep and not has_pills:
                game.context_menu['colors']['Sleep'] = GRAY

        def _apply_set_respawn_option():
            options.append('Set Respawn')
            if getattr(game, 'respawn_point', None):
                game.context_menu['tooltips']['Set Respawn'] = tr('tooltip', "Previous respawn will be disabled")

        if click_source == 'npc':
            dx = game.player.rect.centerx - clicked_item.rect.centerx
            dy = game.player.rect.centery - clicked_item.rect.centery
            dist_sq = dx*dx + dy*dy
            # FIX: Use 2.5 tiles (40px) so standing adjacent properly allows interaction
            max_dist_px = TILE_SIZE * 2.5
            if dist_sq <= max_dist_px ** 2:
                if getattr(clicked_item, 'is_static', False) and clicked_item.is_friendly and clicked_item.aggro_timer <= 0:
                    options.append('Talk')
                    options.append('Save')
                    game.context_menu['tooltips']['Save'] = tr('ui', "Rescue survivor: requires Fuel, Charm, or both.")
                    if hasattr(clicked_item, 'stop_moving'):
                        clicked_item.stop_moving()
            else:
                display_message(tr('msg', "Too far to interact with them."))

        elif click_source == 'map_tile':
            options = []
            gx = clicked_item['grid_x']
            gy = clicked_item['grid_y']
            char = clicked_item.get('char', '')
            t_def = game.map_manager.get_tile_at(gx, gy)

            if clicked_item.get('sub_type') == 'sleep_tile':
                options.append('Sleep')
                _apply_sleep_option_state()

            if clicked_item.get('set_respawn'):
                _apply_set_respawn_option()

            if clicked_item.get('sub_type') == 'farm_crop':
                crop = game.map_manager.get_crop(gx, gy)
                if crop:
                    if crop.get('remaining_hours', 0) <= 0:
                        options.append('Harvest')
                    else:
                        from core.events.mouse_context_helpers import find_player_fertilizer
                        fert_item, _, _, _ = find_player_fertilizer(game.player)
                        if fert_item:
                            options.append('Fertilize')
                            game.context_menu['tooltips']['Fertilize'] = (
                                f"{tr('ui', 'Use')} {tr('item', fert_item.name)} (-15% {tr('ui', 'growth time')})"
                            )
                        else:
                            display_message(tr('msg', "Not ready to harvest."))
                            game.context_menu['active'] = False
                            return

            if clicked_item.get('type') == 'maptile_teleport':
                cur_map = game.map_manager.current_map_filename
                match = re.match(r'map_L\d+_(\d+)_(\d+)_map\.csv', cur_map)
                cur_gx, cur_gy = (int(match.group(1)), int(match.group(2))) if match else (None, None)

                gen = getattr(game, 'generator', None)
                active_chunks = set()
                lobby_chunk = None
                military_chunk = None
                isolated_islands = set()

                if gen:
                    active_chunks = getattr(gen, 'active_chunks', set())
                    lobby_chunk = getattr(gen, 'lobby_chunk', None)
                    military_chunk = getattr(gen, 'military_chunk', None)
                    isolated_islands = getattr(gen, 'isolated_island_chunks', set())

                owned_maps = set()
                def check_inventory_for_maps(inv):
                    for it in inv:
                        if not it: continue
                        if it.name.startswith("Cartography Sector "):
                            chunk_str = it.name.replace("Cartography Sector ", "").strip()
                            owned_maps.add(chunk_str)
                        if hasattr(it, 'inventory') and it.inventory:
                            check_inventory_for_maps(it.inventory)

                if game.player:
                    check_inventory_for_maps(game.player.inventory)
                    check_inventory_for_maps(game.player.belt)
                    check_inventory_for_maps(game.player.clothes.values())

                sub_opts = []
                display_map = {}
                icon_map = {}
                extra_text_map = {}
                extra_color_map = {}
                tooltip_map = {}

                player_fuel = get_player_fuel_units(game.player)
                fuel_icon = get_fuel_icon()

                is_islet_boat = bool(gen and (cur_gx, cur_gy) in getattr(gen, 'islet_chunks', set()))

                # Only Port tp_boat buildings (not islet tp_boat) allow traveling back to Lobby
                can_travel_to_lobby = (
                    not is_islet_boat
                    and getattr(core.data.config, 'SPAWN_LOBBY_CHUNK', True)
                    and not getattr(core.data.config, 'NO_BOAT_TO_LOBBY', False)
                    and lobby_chunk is not None
                )
                if can_travel_to_lobby and (cur_gx, cur_gy) != lobby_chunk:
                    sub_key = f"{lobby_chunk[0]}_{lobby_chunk[1]}"
                    sub_opts.append(sub_key)
                    fuel_cost = calculate_boat_fuel_cost(game, lobby_chunk[0], lobby_chunk[1])
                    display_map[sub_key] = f"{tr('ui', 'Lobby (Safe Haven)')} - "
                    if fuel_icon: icon_map[sub_key] = fuel_icon
                    extra_text_map[sub_key] = f"{fuel_cost}"
                    extra_color_map[sub_key] = GREEN if player_fuel >= fuel_cost else RED
                    tooltip_map[sub_key] = (
                        f"{tr('ui', 'Destination:')} {tr('ui', 'Lobby')}\n"
                        f"{tr('ui', 'Fuel needed:')} {fuel_cost}\n"
                        f"{tr('ui', 'Available fuel:')} {player_fuel}"
                    )

                for (cgx, cgy) in sorted(list(active_chunks)):
                    sub_key = f"{cgx}_{cgy}"
                    if military_chunk and (cgx, cgy) == military_chunk: continue
                    if lobby_chunk and (cgx, cgy) == lobby_chunk: continue
                    if (cgx, cgy) == (cur_gx, cur_gy): continue
                    if sub_key not in owned_maps: continue

                    sub_opts.append(sub_key)
                    fuel_cost = calculate_boat_fuel_cost(game, cgx, cgy)
                    chunk_type_lbl = tr('ui', 'Island') if (cgx, cgy) in isolated_islands else tr('ui', 'Sector')
                    display_map[sub_key] = f"{chunk_type_lbl} ({cgx}, {cgy}) - "
                    if fuel_icon: icon_map[sub_key] = fuel_icon
                    extra_text_map[sub_key] = f"{fuel_cost}"
                    extra_color_map[sub_key] = GREEN if player_fuel >= fuel_cost else RED
                    tooltip_map[sub_key] = (
                        f"{tr('ui', 'Destination:')} {chunk_type_lbl} ({cgx}, {cgy})\n"
                        f"{tr('ui', 'Fuel needed:')} {fuel_cost}\n"
                        f"{tr('ui', 'Available fuel:')} {player_fuel}"
                    )

                options = []
                if sub_opts:
                    options.append({
                        'label': 'Travel to', 
                        'sub': sub_opts, 
                        'display_names': display_map,
                        'icons': icon_map,
                        'extra_texts': extra_text_map,
                        'extra_colors': extra_color_map,
                        'tooltips': tooltip_map,
                        'extra_text_map': extra_text_map,
                        'extra_color_map': extra_color_map,
                        'tooltip_map': tooltip_map
                    })

                # Islet tp_boat only travels to cartography-owned sectors (no Discover Island)
                if not is_islet_boat and not getattr(core.data.config, 'DISABLE_DISCOVER_ISLAND', False):
                    options.append('Discover Island')
                    game.context_menu['tooltips']['Discover Island'] = (
                        f"{tr('ui', 'Discover a new isolated island.')}\n"
                        f"{tr('ui', 'Cost:')} 25x {tr('item', 'Fuel Unit')}\n"
                        f"{tr('ui', 'Available fuel:')} {player_fuel}"
                    )

                # Only return if neither destinations nor Discovery island are available
                if not options:
                    display_message(tr('msg', "You need Cartography maps to navigate further."))
                    game.context_menu['active'] = False
                    return


            barricade = game.map_manager.get_barricade(gx, gy)

            if not barricade:
                tile_state = clicked_item.get('state')
                if not tile_state and t_def:
                    tile_state = t_def.get('state')
                if not tile_state:
                    if '_open' in char: tile_state = 'open'
                    elif '_close' in char: tile_state = 'close'

                if tile_state == 'close':
                    options.append('Open door/window')
                elif tile_state == 'open':
                    options.append('Close door/window')

            is_door_or_window = (
                'door' in char.lower() or 'window' in char.lower() or
                '_open' in char.lower() or '_close' in char.lower() or '_broke' in char.lower() or
                (t_def and (t_def.get('is_statable') or 'door' in str(t_def.get('name', '')).lower() or 'window' in str(t_def.get('name', '')).lower()))
            )

            from core.systems.utils import is_lobby_protected_tile
            if is_door_or_window and not is_lobby_protected_tile(game, gx, gy):
                if barricade:
                    options.append('Remove barricade')
                    req_tools = barricade.get('remove_items', ['Crowbar', 'Hammer', 'Metal Hammer', 'Primitive Hammer', 'Picaxe'])
                    tt_lines = [tr('ui', "To remove barricade need:")]
                    tt_lines.append(f"- {', '.join(req_tools)}")
                    game.context_menu['tooltips']['Remove barricade'] = "\n".join(tt_lines)
                else:
                    options.append('Place barricade')

                    barricade_ref = None
                    for it in game.player.inventory + game.player.belt:
                        if is_barricade_item(it):
                            barricade_ref = it
                            break

                    if not barricade_ref:
                        tmpl = ITEM_TEMPLATES.get('Wood Barricade', {})
                        if tmpl:
                            barricade_ref = Item.create_from_name('Wood Barricade')

                    if barricade_ref and getattr(barricade_ref, 'place_items', None):
                        tt_lines = [tr('ui', "Place barricade need:")]
                        for req in barricade_ref.place_items:
                            cands_str = ", ".join(req.get('items', []))
                            amt = req.get('amount', 1)
                            if amt > 1:
                                tt_lines.append(f"- {cands_str} ({amt}x)")
                            else:
                                tt_lines.append(f"- {cands_str}")
                        game.context_menu['tooltips']['Place barricade'] = "\n".join(tt_lines)
                    else:
                        game.context_menu['tooltips']['Place barricade'] = tr('ui', "Barricade must be in inventory")

            if t_def and t_def.get('repair_info'):
                r_info = t_def['repair_info']
                is_broken = '_broke' in char
                map_name = game.map_manager.current_map_filename
                tile_health_map = game.map_states.get(map_name, {}).get('tile_health', {})
                max_h = t_def.get('health_max', 100)
                is_damaged = (gx, gy) in tile_health_map and tile_health_map[(gx, gy)] < max_h

                if is_broken or is_damaged:
                    options.append('Repair Door/Window')
                    tt_lines = [tr('ui', "Required Materials:")]
                    for req_item, req_qty in r_info['items'].items():
                        tt_lines.append(f"- {tr('item', req_item)}: x{req_qty}")
                    if r_info.get('magazine'):
                        tt_lines.append(f"{tr('ui', 'Requires:')} {r_info['magazine']}")
                    game.context_menu['tooltips']['Repair Door/Window'] = "\n".join(tt_lines)
                        
        elif click_source == 'light_source':
            options = ['Toggle Light']
        elif click_source == 'player_self':
            options = ['Status', 'Inventory', 'Gear']
        elif click_source == 'vehicle_equipment':
            veh = click_container_item
            has_vehicle_key = (veh.equipment.get('key') is not None) if (veh and hasattr(veh, 'equipment')) else False

            # Require key inserted in the Key slot to remove or send any parts
            if not has_vehicle_key:
                display_message(tr('msg', "Vehicle requires key inserted in the Key slot."))
                return

            # Keep ONLY 'Send to' (Remove is deleted)
            options = []
            if click_index == 'fuel':
                # Fuel slot only permits siphoning into containers
                options.append('Remove fuel to')
            else:
                options.append('Send to')

        elif click_source == 'liquid_source':
            if getattr(game.player, 'vehicle', None):
                display_message(tr('msg', "Exit the vehicle to interact."))
                game.context_menu['active'] = False
                return

            options = []

            # Check tile distance
            p_gx = int(game.player.rect.centerx // TILE_SIZE)
            p_gy = int(game.player.rect.centery // TILE_SIZE)
            is_1_tile_away = (abs(clicked_item['grid_x'] - p_gx) <= 1 and abs(clicked_item['grid_y'] - p_gy) <= 1)
            dist_to_water = math.hypot(clicked_item['grid_x'] - p_gx, clicked_item['grid_y'] - p_gy)

            # Check if water tile
            is_water_tile = (
                clicked_item.get('name') == 'Water' or
                'water' in str(clicked_item.get('char', '')).lower() or
                'water' in str(clicked_item.get('g_char', '')).lower() or
                clicked_item.get('liquid_name') == 'Dirty Water Unit'
            )

            # 1. Fishing option (Allowed up to 4.5 tiles away)
            has_fishing_rod = False
            if is_water_tile and dist_to_water <= 4.5:
                from core.events.mouse_context_actions import get_equipped_fishing_rod
                if get_equipped_fishing_rod(game.player):
                    has_fishing_rod = True
                    options.append('Fishing')

            # 2. Water collection option (Strictly allowed ONLY within 1 tile)
            if is_1_tile_away:
                liquid_name = clicked_item['liquid_name']
                dummy_liquid = Item.create_from_name(liquid_name)
                if not dummy_liquid:
                    dummy_liquid = Item(liquid_name, 'liquid', liquid=True)

                from core.events.mouse_context_submenus import build_liquid_collect_submenu
                send_sub = build_liquid_collect_submenu(dummy_liquid, game)
                if send_sub and send_sub.get('sub') and send_sub['sub'] != ['no_container']:
                    options.append(send_sub)
                elif not has_fishing_rod:
                    if send_sub:
                        options.append(send_sub)
                    else:
                        display_message(f"{tr('msg', 'No suitable container to collect')} {tr('item', liquid_name)}.")
                        game.context_menu['active'] = False
                        return
            elif not has_fishing_rod:
                display_message(tr('msg', "Too far away to collect water."))
                game.context_menu['active'] = False
                return

            if not options:
                game.context_menu['active'] = False
                return

        is_maptile = False
        if isinstance(clicked_item, dict):
            if clicked_item.get('type') in ['maptile', 'maptile_container', 'map_tile', 'maptile_teleport']:
                is_maptile = True
        else:
            if getattr(clicked_item, 'type', None) in ['maptile', 'maptile_container', 'map_tile', 'maptile_teleport']:
                is_maptile = True
            if getattr(clicked_item, 'item_type', None) in ['maptile', 'maptile_container', 'map_tile', 'maptile_teleport']:
                is_maptile = True
                
        if click_source in ['container_map', 'map_tile']:
            is_maptile = True

        is_nearby = (click_modal_type == 'nearby') or (click_source == 'nearby')
        is_in_inv_or_gear_modal = click_modal_type in ('inventory', 'gear', 'belt')
        is_nested_in_player = (
            click_source == 'container' 
            and click_container_item 
            and (is_in_inv_or_gear_modal or click_modal_type == 'slots' or is_container_on_player(click_container_item, game.player))
        )
        is_player_item = is_in_inv_or_gear_modal or is_nested_in_player

        # Add 'liquid_source' here to prevent falling through to get_item_context_options:
        if click_source in ('map_tile', 'light_source', 'player_self', 'vehicle_equipment', 'vehicle_slot', 'npc', 'liquid_source'):
            pass

        elif getattr(clicked_item, 'item_type', '') == 'vehicle':
            # Vehicle must have key physically in equipment['key']
            if clicked_item.required_key_id and clicked_item.equipment.get('key') is None:
                display_message(tr('msg', "Need a vehicle key to interact."))
                if 'fail' in getattr(clicked_item, 'sounds', {}):
                    game.sound_manager.play_sound(
                        clicked_item.sounds['fail'],
                        subdir='vehicles',
                        game=game,
                        source_pos=clicked_item.rect.center,
                        base_volume=0.5,
                        is_critical=True
                    )
                game.context_menu['active'] = False
                return
            options = ['Vehicle options', 'Trunk']

        elif is_nearby:
            options = []
            # 'Use' is ONLY allowed on items inside the container
            if getattr(clicked_item, 'allow_use', False):
                options.append('Use')

            c_itype = getattr(clicked_item, 'item_type', '')
            is_openable_container = (
                (
                    c_itype in ('container', 'container_disposable', 'maptile_container')
                    or (c_itype == 'cloth' and (getattr(clicked_item, 'capacity', 0) or 0) > 0 and not getattr(clicked_item, 'hotbar', False))
                    or isinstance(clicked_item, Corpse)
                )
                and getattr(clicked_item, 'inventory', None) is not None
            )
            if is_openable_container:
                options.append('Open')

            if c_itype == 'weapon_ranged' and getattr(clicked_item, 'ammo_type', None) and (getattr(clicked_item, 'load', 0) or 0) > 0:
                options.append('Get bullets')

            is_item_liq = getattr(clicked_item, 'liquid', False) or c_itype in ('liquid', 'car_fuel') or getattr(clicked_item, 'name', '') == 'Fuel Unit'
            if not isinstance(clicked_item, Corpse) and getattr(clicked_item, 'type', None) not in ('animal', 'zombie'):
                if not is_item_liq:
                    options.append(build_grab_submenu(clicked_item))

            if getattr(clicked_item, 'allow_sleep', False) and getattr(click_container_item, 'item_type', '') == 'ground' and getattr(clicked_item, 'is_placed', False):
                options.insert(0, 'Sleep')
                _apply_sleep_option_state()
            
            if getattr(clicked_item, 'set_respawn', False) and getattr(click_container_item, 'item_type', '') == 'ground' and getattr(clicked_item, 'is_placed', False):
                _apply_set_respawn_option()

            # Toggle utility items on Nearby (Campfire, Lantern)
            item_state = getattr(clicked_item, 'state', None)
            if item_state in ('on', 'off'):
                is_restricted_toggle = any(name in getattr(clicked_item, 'name', '') for name in ["Campfire"])
                can_toggle = True
                if is_restricted_toggle:
                    is_on_ground = (click_source == 'ground') or (is_nearby and getattr(click_container_item, 'item_type', '') == 'ground')
                    if not is_on_ground or not getattr(clicked_item, 'is_placed', False):
                        can_toggle = False
                if can_toggle:
                    if item_state == 'on':
                        options.insert(0, 'Turn off')
                    elif item_state == 'off':
                        options.insert(0, 'Turn on')
                if getattr(clicked_item, 'fuel_type', None):
                    options.append('Reload')

            item_type = getattr(clicked_item, 'item_type', None)
            invalid_types = [None, 'vehicle', 'map_tile', 'maptile', 'maptile_container', 'maptile_teleport']
            if item_type not in invalid_types and not isinstance(clicked_item, Corpse) and not is_maptile:
                options.append('Send to')


        elif click_source == 'ground':
            options = []
            is_item_liq = getattr(clicked_item, 'liquid', False) or getattr(clicked_item, 'item_type', '') in ('liquid', 'car_fuel') or getattr(clicked_item, 'name', '') == 'Fuel Unit'
            g_itype = getattr(clicked_item, 'item_type', '')
            is_corpse = isinstance(clicked_item, Corpse) or getattr(clicked_item, 'is_corpse', False) or type(clicked_item).__name__ == 'Corpse'
            is_container = (
                is_corpse
                or g_itype in ('container', 'container_disposable')
                or (g_itype == 'cloth' and (getattr(clicked_item, 'capacity', 0) or 0) > 0 and not getattr(clicked_item, 'hotbar', False))
            )

            if is_container:
                # Corpses on ground only allow Open (never Grab); other containers allow Open and Grab
                options.append('Open')
                if not is_corpse:
                    options.append('Grab')
            else:
                if getattr(clicked_item, 'allow_use', False):
                    options.append('Use')

                if not is_item_liq:
                    if hasattr(clicked_item, 'is_stackable') and clicked_item.is_stackable() and getattr(clicked_item, 'load', 1) > 1:
                        options.append(build_grab_submenu(clicked_item))
                    else:
                        options.append('Grab')

                # Toggle utility items on the ground (Campfire, Lantern)
                item_state = getattr(clicked_item, 'state', None)
                if item_state in ('on', 'off'):
                    is_restricted_toggle = any(name in getattr(clicked_item, 'name', '') for name in ["Campfire"])
                    can_toggle = True
                    if is_restricted_toggle and not getattr(clicked_item, 'is_placed', False):
                        can_toggle = False
                    if can_toggle:
                        if item_state == 'on':
                            options.insert(0, 'Turn off')
                        elif item_state == 'off':
                            options.insert(0, 'Turn on')
                    if getattr(clicked_item, 'fuel_type', None):
                        options.append('Reload')

                options.append('Send to')

            if getattr(clicked_item, 'allow_sleep', False) and getattr(clicked_item, 'is_placed', False):
                options.insert(0, 'Sleep')
                _apply_sleep_option_state()
            
            if getattr(clicked_item, 'set_respawn', False) and getattr(clicked_item, 'is_placed', False):
                _apply_set_respawn_option()

        elif click_source == 'container_map':
            # Containers in the world only show Open (Use belongs to items inside)
            options = ['Open']
            if does_allow_delete(clicked_item) and getattr(clicked_item, 'is_opened', True):
                options.append('Delete all')
                if not getattr(clicked_item, 'inventory', []):
                    game.context_menu['colors']['Delete all'] = GRAY

        elif click_source == 'container':
            options = []
            # Items inside the container show Use if allow_use is set
            if getattr(clicked_item, 'allow_use', False):
                options.append('Use')

            c_itype = getattr(clicked_item, 'item_type', '')
            is_openable_container = (
                (
                    c_itype in ('container', 'container_disposable', 'maptile_container')
                    or (c_itype == 'cloth' and (getattr(clicked_item, 'capacity', 0) or 0) > 0 and not getattr(clicked_item, 'hotbar', False))
                    or isinstance(clicked_item, Corpse)
                )
                and getattr(clicked_item, 'inventory', None) is not None
            )
            if is_openable_container:
                options.append('Open')

            if c_itype == 'weapon_ranged' and getattr(clicked_item, 'ammo_type', None) and (getattr(clicked_item, 'load', 0) or 0) > 0:
                options.append('Get bullets')

            is_item_liq = getattr(clicked_item, 'liquid', False) or c_itype in ('liquid', 'car_fuel') or getattr(clicked_item, 'name', '') == 'Fuel Unit'
            if not is_item_liq:
                options.append(build_grab_submenu(clicked_item))
            options.append('Send to')

        elif click_source == 'ground':
            options = []
            is_item_liq = getattr(clicked_item, 'liquid', False) or getattr(clicked_item, 'item_type', '') in ('liquid', 'car_fuel') or getattr(clicked_item, 'name', '') == 'Fuel Unit'
            is_container = isinstance(clicked_item, Corpse) or getattr(clicked_item, 'item_type', '') in ('container', 'container_disposable', 'maptile_container') or hasattr(clicked_item, 'inventory')

            if is_container:
                # Containers on ground only allow Open
                options.append('Open')
            else:
                if getattr(clicked_item, 'allow_use', False):
                    options.append('Use')

                if not is_item_liq:
                    if hasattr(clicked_item, 'is_stackable') and clicked_item.is_stackable() and getattr(clicked_item, 'load', 1) > 1:
                        options.extend(['Grab One', 'Grab Half', 'Grab All'])
                    else:
                        options.append('Grab')

                # Toggle utility items on the ground (Campfire, Lantern)
                item_state = getattr(clicked_item, 'state', None)
                if item_state in ('on', 'off'):
                    is_restricted_toggle = any(name in getattr(clicked_item, 'name', '') for name in ["Campfire"])
                    can_toggle = True
                    if is_restricted_toggle and not getattr(clicked_item, 'is_placed', False):
                        can_toggle = False
                    if can_toggle:
                        if item_state == 'on':
                            options.insert(0, 'Turn off')
                        elif item_state == 'off':
                            options.insert(0, 'Turn on')
                    if getattr(clicked_item, 'fuel_type', None):
                        options.append('Reload')

                options.append('Send to')

        elif click_source == 'container_map':
            # Containers in the world only show Open (Use belongs to items inside)
            options = ['Open']

        #elif click_source == 'container':
        #    options = []
        #    # Items inside the container show Use if allow_use is set
        #    if getattr(clicked_item, 'allow_use', False):
        #        options.append('Use')

        #    is_item_liq = getattr(clicked_item, 'liquid', False) or getattr(clicked_item, 'item_type', '') in ('liquid', 'car_fuel') or getattr(clicked_item, 'name', '') == 'Fuel Unit'
        #    if not is_item_liq:
        #        if hasattr(clicked_item, 'is_stackable') and clicked_item.is_stackable() and getattr(clicked_item, 'load', 1) > 1:
        #            options.extend(['Grab One', 'Grab Half', 'Grab All'])
        #        else:
        #            options.append('Grab')
        #    options.append('Send to')

        else:
            options = game.player.get_item_context_options(clicked_item, click_source, click_container_item)

            if 'Send all to Inventory' in options:
                options.remove('Send all to Inventory')

            if click_source == 'belt':
                if 'Unequip' not in options: options.append('Unequip')
                options = [o for o in options if o != 'Equip']
            elif click_source == 'gear':
                if 'Unequip' not in options: options.append('Unequip')
                if not any(o == 'Drop' or (isinstance(o, dict) and o.get('label') == 'Drop') for o in options):
                    options.append('Drop')
                options = [o for o in options if o != 'Equip']

            if is_player_item:
                if (getattr(clicked_item, 'item_type', '') == 'text' and getattr(clicked_item, 'can_write', False)) or getattr(clicked_item, 'item_type', '') == 'map':
                    if 'Write' not in options:
                        options.append('Write')
                if 'Place' not in options: options.append('Place')
                if 'Send to' not in options and click_source != 'vehicle_equipment':
                    options.append('Send to')

                item_type = getattr(clicked_item, 'item_type', None)
                invalid_types = [None, 'vehicle', 'map_tile', 'maptile', 'maptile_container', 'maptile_teleport']
                if item_type not in invalid_types and not isinstance(clicked_item, Corpse) and not is_maptile:
                    item_name_to_check = getattr(clicked_item, 'name', '')
                    if item_name_to_check:
                        if not RecipeManager.RECIPES:
                            RecipeManager.load_recipes()
                        
                        has_crafts = any(is_recipe_relevant_to_item(r, item_name_to_check) for r in RecipeManager.RECIPES)
                        if has_crafts and 'Crafts' not in options:
                            options.append('Crafts')

                # TARGET ONLY THE OPENED VEHICLE MODAL HIGHLIGHTED BY THE PLAYER
                veh = None
                veh_modal = next((m for m in reversed(game.modals) if m.get('type') == 'vehicle'), None)
                if veh_modal and veh_modal.get('vehicle'):
                    veh = veh_modal.get('vehicle')
                elif getattr(game.player, 'vehicle', None):
                    veh = game.player.vehicle
                else:
                    for v in getattr(game, 'vehicles', []) + [c for c in game.containers if getattr(c, 'item_type', '') == 'vehicle']:
                        if math.hypot(game.player.rect.centerx - v.rect.centerx, game.player.rect.centery - v.rect.centery) <= TILE_SIZE * 2.5:
                            veh = v
                            break

                if veh:
                    has_veh_key = (not veh.required_key_id) or (veh.equipment.get('key') is not None)
                    is_key = veh.can_equip(clicked_item, 'key')
                    can_install = False

                    # Only show install option if it's the key or the vehicle already has its key inserted
                    if is_key or has_veh_key:
                        for slot in list(veh.equipment.keys()) + getattr(veh, 'required_tires', []):
                            if slot != 'key' and not has_veh_key:
                                continue
                            if veh.can_equip(clicked_item, slot):
                                can_install = True
                                break

                    if can_install and 'Install on Vehicle' not in options:
                        options.append('Install on Vehicle')

            elif click_source == 'container':
                options = []
                is_item_liq = getattr(clicked_item, 'liquid', False) or getattr(clicked_item, 'item_type', '') in ('liquid', 'car_fuel') or getattr(clicked_item, 'name', '') == 'Fuel Unit'
                if not is_item_liq:
                    if hasattr(clicked_item, 'is_stackable') and clicked_item.is_stackable() and getattr(clicked_item, 'load', 1) > 1:
                        options.extend(['Grab One', 'Grab Half', 'Grab All'])
                    else:
                        options.append('Grab')
                options.append('Send to')

        is_valid_alias_target = (
            is_player_item
            and click_source not in (
                'map_tile', 'light_source', 'player_self',
                'vehicle_equipment', 'vehicle_slot', 'npc',
                'liquid_source', 'container_map'
            )
            and not isinstance(clicked_item, dict)
            and not isinstance(clicked_item, Corpse)
            and not getattr(clicked_item, 'is_corpse', False)
            and not getattr(clicked_item, 'is_maptile', False)
            and getattr(clicked_item, 'item_type', '') not in ('vehicle', 'maptile', 'maptile_container', 'maptile_teleport', 'liquid', 'car_fuel')
            and not getattr(clicked_item, 'liquid', False)
        )

        if 'Write' in options:
            if not player_has_any_item(game.player, ('Pen', 'Pencil')):
                game.context_menu['tooltips']['Write'] = "Must have a: Pen, Pencil"
                game.context_menu['colors']['Write'] = GRAY
                
        if is_valid_alias_target:
            if getattr(clicked_item, 'alias', None):
                if 'Erase Alias' not in options:
                    options.append('Erase Alias')
                if not player_has_any_item(game.player, ('Eraser',)):
                    game.context_menu['tooltips']['Erase Alias'] = "Must have a: Eraser"
                    game.context_menu['colors']['Erase Alias'] = GRAY
            else:
                if 'Add Alias' not in options:
                    options.append('Add Alias')
                if not player_has_any_item(game.player, ('Pen', 'Pencil')):
                    game.context_menu['tooltips']['Add Alias'] = "Must have a: Pen, Pencil"
                    game.context_menu['colors']['Add Alias'] = GRAY

        new_options = []
        for opt in options:
            if isinstance(opt, dict):
                new_options.append(opt)
                continue

            if not isinstance(opt, str):
                continue

            if opt.startswith('Add to '): 
                continue 

            if opt == 'Install on Vehicle':
                from core.events.mouse_context_submenus import build_install_vehicle_submenu
                install_sub = build_install_vehicle_submenu(clicked_item, game)
                if install_sub:
                    new_options.append(install_sub)
                continue

            if opt == 'Destroy' or (opt == 'Equip' and getattr(clicked_item, 'destroy_tile', False)):
                if getattr(clicked_item, 'destroy_tile', False):
                    destroy_sub = {
                        'label': 'Destroy',
                        'sub': ['roof', 'map', 'ground'],
                        'display_names': {
                            'roof': 'Roof (R)',
                            'map': 'Map (M)',
                            'ground': 'Ground (G)'
                        },
                        'tooltips': {
                            'roof': tr('tooltip', "Destroy roof tile"),
                            'map': tr('tooltip', "Destroy map / object tile"),
                            'ground': tr('tooltip', "Destroy ground tile")
                        }
                    }
                    if not any(isinstance(o, dict) and o.get('label') == 'Destroy' for o in new_options):
                        new_options.append(destroy_sub)
                if opt == 'Destroy':
                    continue

            if opt == 'Pickup' or (opt == 'Equip' and getattr(clicked_item, 'pickup_maptile', False)):
                if getattr(clicked_item, 'pickup_maptile', False):
                    pickup_sub = {
                        'label': 'Pickup',
                        'sub': ['roof', 'map'],
                        'display_names': {
                            'roof': 'Roof (R)',
                            'map': 'Map (M)'
                        },
                        'tooltips': {
                            'roof': tr('tooltip', "Pickup roof tile"),
                            'map': tr('tooltip', "Pickup map / object tile")
                        }
                    }
                    if not any(isinstance(o, dict) and o.get('label') == 'Pickup' for o in new_options):
                        new_options.append(pickup_sub)
                if opt == 'Pickup':
                    continue

            elif opt == 'Send to':
                send_sub = build_send_to_submenu(clicked_item, click_source, click_container_item, game)
                if send_sub:
                    new_options.append(send_sub)
                continue

            elif opt == 'Remove fuel to':
                new_options.append(build_remove_fuel_submenu(game))
                continue

            elif opt == 'Crafts':
                new_options.append(build_crafts_submenu(clicked_item, game))
                continue

            else:
                new_options.append(opt)
                
        game.context_menu['options'] = new_options

        if game.game_state == 'PAUSED':
            forbidden_opts = [
                'Read', 'Write', 'Drink', 'Use', 'Eat', 'Turn on', 'Turn off', 
                'Toggle Light', 'Crafts', 'Travel to', 'Open door/window', 
                'Close door/window', 'Barricate', 'Unbarricade',
                'Add Alias', 'Erase Alias', 'Sleep', 'Set Respawn', 'Destroy', 'Pickup', 'Delete all',
                'Create soil', 'Plant'
            ]
            filtered_options = []
            for o in new_options:
                label = o if isinstance(o, str) else o.get('label')
                if label not in forbidden_opts:
                    filtered_options.append(o)
            game.context_menu['options'] = filtered_options
        else:
            game.context_menu['options'] = new_options
        
        game.context_menu['rects'] = []
        game.context_menu['action_map'] = []
        return