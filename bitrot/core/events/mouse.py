# core/events/mouse.py
import pygame
import uuid
import random
import math
import time
from core.data.config import *
from core.entities.item.item import Item
from core.ui.inventory_modal import get_belt_hud_slot_rect
from core.ui.npc_dialog_modal import get_npc_dialog_option_rect
from core.messages import display_message
from core.events.keyboard import toggle_messages_modal, toggle_status_modal, toggle_inventory_modal, toggle_nearby_modal, toggle_gear_modal, toggle_crafting_modal, toggle_pause, toggle_help_modal, toggle_slots_modal
# Imports from split files
from core.events.mouse_context import handle_context_menu_click, handle_right_click
from core.events.mouse_drag import handle_mouse_up, handle_mouse_motion, handle_left_click_drag_candidate
from core.events.mouse_combat import handle_attack
from core.data.localization import tr
from core.ui.notifications import add_notification
from core.placement import find_free_tile

def is_valid_terrain_for_soil(game, tx, ty):
    """Checks if tile has bg_grass or dirty terrain suitable for creating farm_soil."""
    gd = getattr(game, 'ground_data', None)
    if not gd or not (0 <= ty < len(gd) and 0 <= tx < len(gd[0])):
        return False

    g_char = str(gd[ty][tx]).strip().lower()
    if g_char == 'farm_soil':
        return False

    bd = getattr(game, 'map_data', None)
    if bd and 0 <= ty < len(bd) and 0 <= tx < len(bd[0]):
        b_char = str(bd[ty][tx]).strip()
        if b_char and b_char != ' ':
            return False

    t_def = game.map_manager.get_tile_at(tx, ty)
    t_name = str(t_def.get('name', '')).lower() if t_def else ''

    return (
        g_char == 'bg_grass' or g_char.startswith('dirty') or
        'grass' in t_name or 'dirty' in t_name
    )

def is_valid_soil_tile(game, tx, ty):
    """Checks if tile has prepared farm_soil ready for planting."""
    gd = getattr(game, 'ground_data', None)
    if not gd or not (0 <= ty < len(gd) and 0 <= tx < len(gd[0])):
        return False
    g_char = str(gd[ty][tx]).strip().lower()

    bd = getattr(game, 'map_data', None)
    if bd and 0 <= ty < len(bd) and 0 <= tx < len(bd[0]):
        b_char = str(bd[ty][tx]).strip()
        if b_char and b_char != ' ':
            return False

    return g_char == 'farm_soil'

def handle_mouse_down(game, event, mouse_pos):
    if event.button == 1:

        if getattr(game, 'item_to_plant', None):
            adjusted_mouse_pos = (mouse_pos[0] - game.viewport_left_offset, mouse_pos[1])
            world_pos = game.screen_to_world(adjusted_mouse_pos)
            mouse_tx = int(world_pos[0]) // TILE_SIZE
            mouse_ty = int(world_pos[1]) // TILE_SIZE

            p_tx = int(game.player.rect.centerx // TILE_SIZE)
            p_ty = int(game.player.rect.centery // TILE_SIZE)

            in_range = abs(mouse_tx - p_tx) <= 1 and abs(mouse_ty - p_ty) <= 1
            is_soil = is_valid_soil_tile(game, mouse_tx, mouse_ty)

            test_rect = pygame.Rect(mouse_tx * TILE_SIZE, mouse_ty * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            is_free = not any(ob.colliderect(test_rect) for ob in getattr(game, 'obstacles', []))

            if not in_range:
                display_message(tr('msg', "Too far to plant seed!"))
            elif __import__('core.systems.utils', fromlist=['is_lobby_protected_tile']).is_lobby_protected_tile(game, mouse_tx, mouse_ty):
                display_message(tr('msg', "Cannot plant in the Lobby!"))
            elif not is_soil:
                display_message(tr('msg', "Seeds can only be planted on farm soil!"))
            elif not is_free:
                display_message(tr('msg', "Cannot plant here, blocked by obstacle!"))
            else:
                plant_info = game.item_to_plant
                seed_item = plant_info['item']
                source = plant_info['source']
                index = plant_info['index']
                container = plant_info['container']

                success = game.map_manager.plant_seed(mouse_tx, mouse_ty, seed_item)
                if success:
                    has_load = hasattr(seed_item, 'load') and seed_item.load is not None
                    if has_load and seed_item.load > 1:
                        seed_item.load -= 1
                    else:
                        from core.events.mouse_context_actions import remove_from_source
                        remove_from_source(game, seed_item, source, index, container)

                    xp_amt = game.player.progression.award_action_xp(game.player, 'farming', 'to_plant', fallback=1.0)
                    display_message(f"{tr('ui', 'Planted')} {tr('item', seed_item.name)}. (+{xp_amt:.1f} XP Farming)")
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_sound('place.ogg', subdir='items', game=game, is_critical=True)

            game.item_to_plant = None
            return

        if getattr(game, 'item_to_create_soil', None):
            adjusted_mouse_pos = (mouse_pos[0] - game.viewport_left_offset, mouse_pos[1])
            world_pos = game.screen_to_world(adjusted_mouse_pos)
            mouse_tx = int(world_pos[0]) // TILE_SIZE
            mouse_ty = int(world_pos[1]) // TILE_SIZE

            p_tx = int(game.player.rect.centerx // TILE_SIZE)
            p_ty = int(game.player.rect.centery // TILE_SIZE)

            soil_info = game.item_to_create_soil
            tool_item = soil_info.get('item')

            from core.events.mouse_context_helpers import find_player_shovel
            if not tool_item or (hasattr(tool_item, 'durability') and tool_item.durability is not None and tool_item.durability <= 0):
                tool_item = find_player_shovel(game.player)
                if not tool_item:
                    display_message(tr('msg', "Requires a Shovel to create farm soil!"))
                    game.item_to_create_soil = None
                    return
                soil_info['item'] = tool_item

            in_range = abs(mouse_tx - p_tx) <= 1 and abs(mouse_ty - p_ty) <= 1
            is_valid_terrain = is_valid_terrain_for_soil(game, mouse_tx, mouse_ty)

            from core.systems.utils import is_door_or_window_tile
            test_rect = pygame.Rect(mouse_tx * TILE_SIZE, mouse_ty * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            is_free = (
                not any(ob.colliderect(test_rect) for ob in getattr(game, 'obstacles', []))
                and not is_door_or_window_tile(game, mouse_tx, mouse_ty)
                and not any(hasattr(c, 'rect') and c.rect.colliderect(test_rect) for c in getattr(game, 'containers', []))
            )

            if not in_range:
                display_message(tr('msg', "Too far away to create farm soil!"))
            elif __import__('core.systems.utils', fromlist=['is_lobby_protected_tile']).is_lobby_protected_tile(game, mouse_tx, mouse_ty):
                display_message(tr('msg', "Cannot create farm soil in the Lobby!"))
            elif not is_valid_terrain:
                display_message(tr('msg', "Farm soil can only be created on grass or dirt!"))
            elif not is_free:
                display_message(tr('msg', "Cannot create farm soil here, blocked by obstacle!"))
            else:
                if game.map_manager.create_farm_soil(mouse_tx, mouse_ty):
                    if hasattr(tool_item, 'durability') and tool_item.durability is not None:
                        tool_item.durability = max(0, tool_item.durability - 1)
                        if tool_item.durability <= 0:
                            if getattr(game.player, 'active_weapon', None) == tool_item:
                                game.player.active_weapon = None
                            display_message(f"{tr('item', tool_item.name)} {tr('msg', 'broke!')}")
                            game.item_to_create_soil = None

                    xp_amt = game.player.progression.award_action_xp(game.player, 'farming', 'create_soil', fallback=0.5)
                    display_message(f"{tr('msg', 'Created farm soil.')} (+{xp_amt:.1f} XP Farming)")
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_sound('place.ogg', subdir='items', game=game, is_critical=True)
            return

        if getattr(game, 'item_to_place', None):
            adjusted_mouse_pos = (mouse_pos[0] - game.viewport_left_offset, mouse_pos[1])
            world_pos = game.screen_to_world(adjusted_mouse_pos)
            
            mouse_tx = int(world_pos[0]) // TILE_SIZE
            mouse_ty = int(world_pos[1]) // TILE_SIZE
            
            p_tx = int(game.player.rect.centerx // TILE_SIZE)
            p_ty = int(game.player.rect.centery // TILE_SIZE)
            
            snap_x = mouse_tx * TILE_SIZE
            snap_y = mouse_ty * TILE_SIZE
            
            in_range = abs(mouse_tx - p_tx) <= 1 and abs(mouse_ty - p_ty) <= 1
            
            item_data = game.item_to_place
            item = item_data['item']
            source = item_data['source']
            index = item_data['index']
            container_item = item_data['container']

            is_maptile = getattr(item, 'is_maptile', False) or getattr(item, 'item_type', '') in ('maptile', 'maptile_container')

            if is_maptile:
                if not in_range:
                    display_message(tr('msg', "Too far away to place tile!"))
                    game.item_to_place = None
                    return

                from core.systems.utils import is_lobby_protected_tile
                if is_lobby_protected_tile(game, mouse_tx, mouse_ty):
                    display_message(tr('msg', "Cannot build tiles in the Lobby!"))
                    game.item_to_place = None
                    return

                map_loc = getattr(item, 'map_location', '_map')
                tile_char = getattr(item, 'tile_char', None) or item.name

                if hasattr(game, 'tile_manager') and hasattr(game.tile_manager, 'definitions'):
                    for ck, td in game.tile_manager.definitions.items():
                        if ck.lower() == item.name.lower() or td.get('name', '').lower() == item.name.lower():
                            tile_char = ck
                            break

                tile_def = game.tile_manager.definitions.get(tile_char, {}) if hasattr(game, 'tile_manager') else {}

                # 1. Place Roof Tile
                if map_loc == '_roof':
                    if hasattr(game, 'roof_data') and 0 <= mouse_ty < len(game.roof_data) and 0 <= mouse_tx < len(game.roof_data[0]):
                        if game.roof_data[mouse_ty][mouse_tx] != ' ':
                            display_message(tr('msg', "There is already a roof here!"))
                            return

                        game.roof_data[mouse_ty][mouse_tx] = tile_char
                        if hasattr(game, 'all_roof_layers') and game.current_layer_index in game.all_roof_layers:
                            if 0 <= mouse_ty < len(game.all_roof_layers[game.current_layer_index]) and 0 <= mouse_tx < len(game.all_roof_layers[game.current_layer_index][0]):
                                game.all_roof_layers[game.current_layer_index][mouse_ty][mouse_tx] = tile_char

                        game.map_manager.invalidate_chunk(mouse_tx, mouse_ty)
                        if hasattr(item, 'load') and item.load is not None and item.load > 1:
                            item.load -= 1
                        else:
                            from core.events.mouse_context_actions import remove_from_source
                            remove_from_source(game, item, source, index, container_item)
                        if hasattr(game, 'sound_manager'):
                            game.sound_manager.play_sound('place.ogg', subdir='items', game=game, is_critical=True)
                        display_message(f"{tr('msg', 'Placed')} {tr('item', item.name)}.")
                        if hasattr(game.player, 'progression'):
                            game.player.progression.award_action_xp(game.player, 'builder', 'place', fallback=1.0)
                            game.player.progression.award_action_xp(game.player, 'intelligence', 'place', fallback=1.0)
                            game.player.progression.award_action_xp(game.player, 'maintenance', 'place', fallback=1.0)
                        game.item_to_place = None
                        return

                # 2. Place Base Map Tile / Container
                else:
                    test_rect = pygame.Rect(snap_x, snap_y, TILE_SIZE, TILE_SIZE)
                    from core.systems.utils import is_door_or_window_tile
                    is_door_win = is_door_or_window_tile(game, mouse_tx, mouse_ty)
                    is_free = not any(ob.colliderect(test_rect) for ob in getattr(game, 'obstacles', [])) and not is_door_win
                    on_player = test_rect.colliderect(game.player.rect)

                    if on_player:
                        display_message(tr('msg', "Cannot place building tile on yourself!"))
                    elif is_door_win:
                        display_message(tr('msg', "Cannot place item in a doorway or window!"))
                    elif not is_free:
                        display_message(tr('msg', "Cannot place item here, blocked by obstacle!"))
                    else:
                        if 0 <= mouse_ty < len(game.map_data) and 0 <= mouse_tx < len(game.map_data[0]):
                            game.map_data[mouse_ty][mouse_tx] = tile_char
                            if hasattr(game, 'all_map_layers') and game.current_layer_index in game.all_map_layers:
                                if 0 <= mouse_ty < len(game.all_map_layers[game.current_layer_index]) and 0 <= mouse_tx < len(game.all_map_layers[game.current_layer_index][0]):
                                    game.all_map_layers[game.current_layer_index][mouse_ty][mouse_tx] = tile_char

                            if tile_def.get('is_obstacle', False):
                                if test_rect not in game.obstacles:
                                    game.obstacles.append(test_rect)
                                    game.cached_obstacle_sig = None

                            is_container = (
                                getattr(item, 'item_type', '') == 'maptile_container' or 
                                tile_def.get('type') == 'maptile_container'
                            )
                            if is_container:
                                from core.entities.item.item import Container
                                cap = getattr(item, 'capacity', None) or tile_def.get('capacity', 20)
                                container = Container(name=tile_def.get('name', item.name), items=[], capacity=cap)
                                container.rect = test_rect
                                container.image = tile_def.get('image', item.image)
                                container.is_maptile = True
                                container.item_type = 'maptile_container'
                                container.is_opened = True
                                container.allow_liquid = tile_def.get('allow_liquid', False)
                                container.allow_delete = bool(tile_def.get('allow_delete', False))
                                container.tile_def = tile_def
                                container.layer = getattr(game, 'current_layer_index', 1)
                                container.map_filename = getattr(game.map_manager, 'current_map_filename', '')
                                game.containers.append(container)
                                if hasattr(game, 'spatial_manager'):
                                    game.spatial_manager.rebuild_container_grid()

                            game.map_manager.invalidate_chunk(mouse_tx, mouse_ty)
                            if hasattr(item, 'load') and item.load is not None and item.load > 1:
                                item.load -= 1
                            else:
                                from core.events.mouse_context_actions import remove_from_source
                                remove_from_source(game, item, source, index, container_item)
                            if hasattr(game, 'sound_manager'):
                                game.sound_manager.play_sound('place.ogg', subdir='items', game=game, is_critical=True)
                            display_message(f"{tr('msg', 'Placed')} {tr('item', item.name)}.")
                            if hasattr(game.player, 'progression'):
                                game.player.progression.award_action_xp(game.player, 'builder', 'place', fallback=1.0)
                                game.player.progression.award_action_xp(game.player, 'intelligence', 'place', fallback=1.0)
                                game.player.progression.award_action_xp(game.player, 'maintenance', 'place', fallback=1.0)
                game.item_to_place = None
                return

            # Normal non-maptile item placement fallback (unchanged)
            if in_range:
                from core.systems.utils import is_door_or_window_tile
                test_rect = pygame.Rect(snap_x, snap_y, TILE_SIZE, TILE_SIZE)
                is_free = not any(ob.colliderect(test_rect) for ob in getattr(game, 'obstacles', []))
                is_door_win = is_door_or_window_tile(game, mouse_tx, mouse_ty)

                if is_door_win:
                    display_message(tr('msg', "Cannot place item in a doorway or window!"))
                elif not is_free:
                    display_message(tr('msg', "Cannot place item here, blocked by obstacle!"))
                else:
                    item_data = game.item_to_place
                    item = item_data['item']
                    source = item_data['source']
                    index = item_data['index']
                    container_item = item_data['container']
                    
                    if getattr(item, 'liquid', False):
                        display_message(tr('msg', "Cannot place liquid directly."))
                    else:
                        dropped_item = None
                        if source == 'gear':
                            item_to_drop = game.player.clothes.get(index)
                            if item_to_drop and item_to_drop == item:
                                dropped_item = game.player.drop_item(game, source, index, container_item)
                        else:
                            dropped_item = game.player.drop_item(game, source, index, container_item)
                            
                        if not dropped_item and game.items_on_ground:
                            if game.items_on_ground[-1].name == item.name:
                                dropped_item = game.items_on_ground[-1]
                                
                        if dropped_item:
                            dropped_item.rect.topleft = (snap_x, snap_y)
                            dropped_item.x, dropped_item.y = snap_x, snap_y
                            dropped_item.is_placed = True
                            dropped_item.layer = getattr(game, 'current_layer_index', 1)
                            dropped_item.map_filename = getattr(game.map_manager, 'current_map_filename', '')
                            
                            if game and hasattr(game, 'sound_manager'):
                                game.sound_manager.play_sound(
                                    'place.ogg',
                                    subdir='items',
                                    game=game,
                                    source_pos=dropped_item.rect.center,
                                    base_volume=0.5,
                                    pitch_variance=0.1,
                                    is_critical=True
                                )
            else:
                display_message(tr('msg', "Too far to place item!"))
                
            game.item_to_place = None
            return

        if getattr(game, 'item_to_destroy', None):
            adjusted_mouse_pos = (mouse_pos[0] - game.viewport_left_offset, mouse_pos[1])
            world_pos = game.screen_to_world(adjusted_mouse_pos)

            mouse_tx = int(world_pos[0]) // TILE_SIZE
            mouse_ty = int(world_pos[1]) // TILE_SIZE
            p_tx = int(game.player.rect.centerx // TILE_SIZE)
            p_ty = int(game.player.rect.centery // TILE_SIZE)

            snap_x = mouse_tx * TILE_SIZE
            snap_y = mouse_ty * TILE_SIZE
            in_range = abs(mouse_tx - p_tx) <= 1 and abs(mouse_ty - p_ty) <= 1

            if not in_range:
                display_message(tr('msg', "Too far away to destroy tile!"))
                return

            d_info = game.item_to_destroy
            target_layer = d_info.get('target_layer', 'map')
            from core.systems.utils import (
                is_lobby_protected_tile, is_boat_teleport_tile,
                is_lobby_destructible_garden_tile, can_destroy_tile_at
            )
            if is_lobby_protected_tile(game, mouse_tx, mouse_ty):
                if not (target_layer == 'map' and is_lobby_destructible_garden_tile(game, mouse_tx, mouse_ty)):
                    display_message(tr('msg', "Cannot destroy tiles in the Lobby!"))
                    return

            if target_layer != 'roof' and is_boat_teleport_tile(game, mouse_tx, mouse_ty):
                display_message(tr('msg', "Cannot destroy boat!"))
                return

            if not can_destroy_tile_at(game, mouse_tx, mouse_ty, target_layer=target_layer):
                display_message(tr('msg', "Cannot destroy this tile!"))
                return
            target_layer = d_info.get('target_layer', 'map')
            tool_item = d_info.get('item')
            curr_layer = getattr(game, 'current_layer_index', 1)

            def _damage_tool_and_fx():
                if tool_item and hasattr(tool_item, 'durability') and tool_item.durability is not None:
                    tool_item.durability = max(0, tool_item.durability - 1)
                    if tool_item.durability <= 0:
                        if getattr(game.player, 'active_weapon', None) == tool_item:
                            game.player.active_weapon = None
                        display_message(f"{tr('item', tool_item.name)} {tr('msg', 'broke!')}")
                        game.item_to_destroy = None

                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_sound('place.ogg', subdir='items', game=game, is_critical=True)
                if hasattr(game, 'splashes'):
                    game.splashes.append({
                        'pos': (snap_x + TILE_SIZE // 2, snap_y + TILE_SIZE // 2),
                        'time': pygame.time.get_ticks(),
                        'duration': 300,
                        'radius': 4,
                        'type': 'hit_puff'
                    })
                if hasattr(game.player, 'progression'):
                    game.player.progression.award_action_xp(game.player, 'builder', 'destroy', fallback=1.0)
                    game.player.progression.award_action_xp(game.player, 'intelligence', 'destroy', fallback=1.0)
                    game.player.progression.award_action_xp(game.player, 'maintenance', 'destroy', fallback=1.0)

            # 1. Destroy Roof
            if target_layer == 'roof':
                if hasattr(game, 'roof_data') and 0 <= mouse_ty < len(game.roof_data) and 0 <= mouse_tx < len(game.roof_data[0]):
                    if game.roof_data[mouse_ty][mouse_tx] == ' ':
                        display_message(tr('msg', "No roof tile here to destroy."))
                        return

                    game.roof_data[mouse_ty][mouse_tx] = ' '
                    if hasattr(game, 'all_roof_layers') and curr_layer in game.all_roof_layers:
                        if 0 <= mouse_ty < len(game.all_roof_layers[curr_layer]) and 0 <= mouse_tx < len(game.all_roof_layers[curr_layer][0]):
                            game.all_roof_layers[curr_layer][mouse_ty][mouse_tx] = ' '

                    from core.systems.utils import clear_respawn_if_matches_tile
                    clear_respawn_if_matches_tile(game, mouse_tx, mouse_ty)

                    game.map_manager.invalidate_chunk(mouse_tx, mouse_ty)
                    _damage_tool_and_fx()
                    display_message(tr('msg', "Roof tile destroyed."))
                    return

            # 2. Destroy Ground
            elif target_layer == 'ground':
                if hasattr(game, 'ground_data') and 0 <= mouse_ty < len(game.ground_data) and 0 <= mouse_tx < len(game.ground_data[0]):
                    if game.ground_data[mouse_ty][mouse_tx] == ' ':
                        display_message(tr('msg', "No ground tile here to destroy."))
                        return

                    game.ground_data[mouse_ty][mouse_tx] = ' '
                    if hasattr(game, 'all_ground_layers') and curr_layer in game.all_ground_layers:
                        if 0 <= mouse_ty < len(game.all_ground_layers[curr_layer]) and 0 <= mouse_tx < len(game.all_ground_layers[curr_layer][0]):
                            game.all_ground_layers[curr_layer][mouse_ty][mouse_tx] = ' '

                    from core.systems.utils import clear_respawn_if_matches_tile
                    clear_respawn_if_matches_tile(game, mouse_tx, mouse_ty)

                    game.map_manager.invalidate_chunk(mouse_tx, mouse_ty)
                    _damage_tool_and_fx()
                    display_message(tr('msg', "Ground tile destroyed."))
                    return

            # 3. Destroy Base Map Tile / Container
            else:
                if hasattr(game, 'map_data') and 0 <= mouse_ty < len(game.map_data) and 0 <= mouse_tx < len(game.map_data[0]):
                    if game.map_data[mouse_ty][mouse_tx] == ' ':
                        display_message(tr('msg', "No map tile here to destroy."))
                        return

                    tile_rect = pygame.Rect(snap_x, snap_y, TILE_SIZE, TILE_SIZE)

                    # Only allow destroying container if it is completely empty
                    cont = next((c for c in getattr(game, 'containers', []) if hasattr(c, 'rect') and c.rect.colliderect(tile_rect)), None)
                    if cont:
                        if hasattr(cont, 'inventory') and len(cont.inventory) > 0:
                            display_message(tr('msg', "Cannot destroy: Container is not empty!"))
                            return
                        if cont in game.containers:
                            game.containers.remove(cont)
                        if hasattr(game, 'on_container_opened'):
                            game.on_container_opened(cont)
                        game.modals = [m for m in game.modals if m.get('item') != cont]
                        if hasattr(game, 'spatial_manager'):
                            game.spatial_manager.rebuild_container_grid()

                    game.obstacles = [ob for ob in game.obstacles if ob != tile_rect]
                    game.map_data[mouse_ty][mouse_tx] = ' '
                    if hasattr(game, 'all_map_layers') and curr_layer in game.all_map_layers:
                        if 0 <= mouse_ty < len(game.all_map_layers[curr_layer]) and 0 <= mouse_tx < len(game.all_map_layers[curr_layer][0]):
                            game.all_map_layers[curr_layer][mouse_ty][mouse_tx] = ' '

                    if hasattr(game.map_manager, 'remove_barricade'):
                        game.map_manager.remove_barricade(mouse_tx, mouse_ty)

                    from core.systems.utils import clear_respawn_if_matches_tile
                    clear_respawn_if_matches_tile(game, mouse_tx, mouse_ty)

                    game.map_manager.invalidate_chunk(mouse_tx, mouse_ty)
                    _damage_tool_and_fx()
                    display_message(tr('msg', "Map tile destroyed."))
                    return


        if getattr(game, 'item_to_pickup', None):
            adjusted_mouse_pos = (mouse_pos[0] - game.viewport_left_offset, mouse_pos[1])
            world_pos = game.screen_to_world(adjusted_mouse_pos)

            mouse_tx = int(world_pos[0]) // TILE_SIZE
            mouse_ty = int(world_pos[1]) // TILE_SIZE
            p_tx = int(game.player.rect.centerx // TILE_SIZE)
            p_ty = int(game.player.rect.centery // TILE_SIZE)

            snap_x = mouse_tx * TILE_SIZE
            snap_y = mouse_ty * TILE_SIZE
            in_range = abs(mouse_tx - p_tx) <= 1 and abs(mouse_ty - p_ty) <= 1

            if not in_range:
                display_message(tr('msg', "Too far away to pickup tile!"))
                return

            p_info = game.item_to_pickup
            target_layer = p_info.get('target_layer', 'map')
            from core.systems.utils import (
                is_lobby_protected_tile, is_boat_teleport_tile, can_pickup_tile_at
            )
            if is_lobby_protected_tile(game, mouse_tx, mouse_ty):
                display_message(tr('msg', "Cannot pickup tiles in the Lobby!"))
                return

            if target_layer != 'roof' and is_boat_teleport_tile(game, mouse_tx, mouse_ty):
                display_message(tr('msg', "Cannot pickup boat!"))
                return

            if not can_pickup_tile_at(game, mouse_tx, mouse_ty, target_layer=target_layer):
                display_message(tr('msg', "Cannot pickup this tile!"))
                return
            target_layer = p_info.get('target_layer', 'map')
            tool_item = p_info.get('item')
            curr_layer = getattr(game, 'current_layer_index', 1)

            def _is_stair_tile_char(t_char):
                if not t_char or t_char == ' ':
                    return False
                t_def_chk = game.tile_manager.definitions.get(t_char, {}) if hasattr(game, 'tile_manager') else {}
                if t_def_chk.get('is_stair', False):
                    return True
                return 'stair' in str(t_char).lower() or 'stair' in str(t_def_chk.get('name', '')).lower()

            def _damage_pickup_tool_and_fx():
                if tool_item and hasattr(tool_item, 'durability') and tool_item.durability is not None:
                    tool_item.durability = max(0, tool_item.durability - 1)
                    if tool_item.durability <= 0:
                        if getattr(game.player, 'active_weapon', None) == tool_item:
                            game.player.active_weapon = None
                        display_message(f"{tr('item', tool_item.name)} {tr('msg', 'broke!')}")
                        game.item_to_pickup = None

                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_sound('place.ogg', subdir='items', game=game, is_critical=True)
                if hasattr(game, 'splashes'):
                    game.splashes.append({
                        'pos': (snap_x + TILE_SIZE // 2, snap_y + TILE_SIZE // 2),
                        'time': pygame.time.get_ticks(),
                        'duration': 300,
                        'radius': 4,
                        'type': 'hit_puff'
                    })

                if hasattr(game.player, 'progression'):
                    game.player.progression.award_action_xp(game.player, 'builder', 'pickup', fallback=1.0)
                    game.player.progression.award_action_xp(game.player, 'intelligence', 'pickup', fallback=1.0)
                    game.player.progression.award_action_xp(game.player, 'maintenance', 'pickup', fallback=1.0)

            def _give_maptile_item(tile_char, layer_type):
                t_def = game.tile_manager.definitions.get(tile_char, {}) if hasattr(game, 'tile_manager') else {}
                item_name = t_def.get('name', tile_char) if t_def else tile_char

                picked_item = Item.create_from_name(item_name)
                t_type = t_def.get('type') if t_def else 'maptile'
                itype = 'maptile_container' if t_type == 'maptile_container' else 'maptile'

                if not picked_item:
                    picked_item = Item(item_name, item_type=itype)

                picked_item.is_maptile = True
                picked_item.tile_char = tile_char
                picked_item.tile_def = t_def
                picked_item.map_location = '_roof' if layer_type == 'roof' else ('_ground' if layer_type == 'ground' else '_map')
                if not getattr(picked_item, 'image', None) and t_def.get('image'):
                    picked_item.image = t_def['image']

                if itype == 'maptile_container':
                    picked_item.item_type = 'maptile_container'
                    picked_item.capacity = t_def.get('capacity', 20)
                    picked_item.inventory = []
                else:
                    picked_item.capacity = 50
                    picked_item.load = 1

                if itype != 'maptile_container' and hasattr(game.player, 'stack_item_in_inventory'):
                    game.player.stack_item_in_inventory(picked_item)

                load_val = getattr(picked_item, 'load', None)
                if load_val is None or load_val > 0:
                    if len(game.player.inventory) < game.player.get_total_inventory_slots():
                        game.player.inventory.append(picked_item)
                    else:
                        picked_item.rect.center = game.player.rect.center
                        picked_item.x, picked_item.y = picked_item.rect.topleft
                        picked_item.layer = curr_layer
                        picked_item.map_filename = getattr(game.map_manager, 'current_map_filename', '')
                        game.items_on_ground.append(picked_item)
                        display_message(tr('msg', "Inventory full. Dropped item on ground."))

                display_message(f"{tr('msg', 'Picked up')} {tr('item', picked_item.name)}.")

            # 1. Pickup Roof
            if target_layer == 'roof':
                if hasattr(game, 'roof_data') and 0 <= mouse_ty < len(game.roof_data) and 0 <= mouse_tx < len(game.roof_data[0]):
                    tile_char = game.roof_data[mouse_ty][mouse_tx]
                    if not tile_char or tile_char == ' ':
                        display_message(tr('msg', "No roof tile here to pickup."))
                        return
                    if _is_stair_tile_char(tile_char):
                        display_message(tr('msg', "Cannot pickup stair tile!"))
                        return

                    game.roof_data[mouse_ty][mouse_tx] = ' '
                    if hasattr(game, 'all_roof_layers') and curr_layer in game.all_roof_layers:
                        if 0 <= mouse_ty < len(game.all_roof_layers[curr_layer]) and 0 <= mouse_tx < len(game.all_roof_layers[curr_layer][0]):
                            game.all_roof_layers[curr_layer][mouse_ty][mouse_tx] = ' '

                    game.map_manager.invalidate_chunk(mouse_tx, mouse_ty)
                    _give_maptile_item(tile_char, 'roof')
                    _damage_pickup_tool_and_fx()
                    return

            # 2. Pickup Base Map Tile / Container
            elif target_layer == 'map':
                if hasattr(game, 'map_data') and 0 <= mouse_ty < len(game.map_data) and 0 <= mouse_tx < len(game.map_data[0]):
                    tile_char = game.map_data[mouse_ty][mouse_tx]
                    if not tile_char or tile_char == ' ':
                        display_message(tr('msg', "No map tile here to pickup."))
                        return
                    if _is_stair_tile_char(tile_char):
                        display_message(tr('msg', "Cannot pickup stair tile!"))
                        return

                    tile_rect = pygame.Rect(snap_x, snap_y, TILE_SIZE, TILE_SIZE)

                    # Only allow picking up container if it is opened and completely empty
                    cont = next((c for c in getattr(game, 'containers', []) if hasattr(c, 'rect') and c.rect.colliderect(tile_rect)), None)
                    t_def = game.tile_manager.definitions.get(tile_char, {}) if hasattr(game, 'tile_manager') else {}
                    is_maptile_cont = (cont and getattr(cont, 'item_type', '') == 'maptile_container') or (t_def.get('type') == 'maptile_container')
                    if is_maptile_cont:
                        if not cont or not getattr(cont, 'is_opened', False):
                            display_message(tr('msg', "Open first to pickup"))
                            return
                    if cont:
                        if hasattr(cont, 'inventory') and len(cont.inventory) > 0:
                            display_message(tr('msg', "Cannot pickup: Container is not empty!"))
                            return
                        if cont in game.containers:
                            game.containers.remove(cont)
                        game.modals = [m for m in game.modals if m.get('item') != cont]
                        if hasattr(game, 'spatial_manager'):
                            game.spatial_manager.rebuild_container_grid()

                    game.obstacles = [ob for ob in game.obstacles if ob != tile_rect]
                    game.map_data[mouse_ty][mouse_tx] = ' '
                    if hasattr(game, 'all_map_layers') and curr_layer in game.all_map_layers:
                        if 0 <= mouse_ty < len(game.all_map_layers[curr_layer]) and 0 <= mouse_tx < len(game.all_map_layers[curr_layer][0]):
                            game.all_map_layers[curr_layer][mouse_ty][mouse_tx] = ' '

                    if hasattr(game.map_manager, 'remove_barricade'):
                        game.map_manager.remove_barricade(mouse_tx, mouse_ty)

                    game.map_manager.invalidate_chunk(mouse_tx, mouse_ty)
                    _give_maptile_item(tile_char, 'map')
                    _damage_pickup_tool_and_fx()
                    return
            else:
                
                if hasattr(game, 'map_data') and 0 <= mouse_ty < len(game.map_data) and 0 <= mouse_tx < len(game.map_data[0]):
                    tile_char = game.map_data[mouse_ty][mouse_tx]
                    if not tile_char or tile_char == ' ':
                        display_message(tr('msg', "No map tile here to pickup."))
                        return
                    if _is_stair_tile_char(tile_char):
                        display_message(tr('msg', "Cannot pickup stair tile!"))
                        return

                    tile_rect = pygame.Rect(snap_x, snap_y, TILE_SIZE, TILE_SIZE)

                    # Only allow picking up container if it is opened and completely empty
                    cont = next((c for c in getattr(game, 'containers', []) if hasattr(c, 'rect') and c.rect.colliderect(tile_rect)), None)
                    t_def = game.tile_manager.definitions.get(tile_char, {}) if hasattr(game, 'tile_manager') else {}
                    is_maptile_cont = (cont and getattr(cont, 'item_type', '') == 'maptile_container') or (t_def.get('type') == 'maptile_container')
                    if is_maptile_cont:
                        if not cont or not getattr(cont, 'is_opened', False):
                            display_message(tr('msg', "Open first to pickup"))
                            return
                    if cont:
                        if hasattr(cont, 'inventory') and len(cont.inventory) > 0:
                            display_message(tr('msg', "Cannot pickup: Container is not empty!"))
                            return
                        if cont in game.containers:
                            game.containers.remove(cont)
                        game.modals = [m for m in game.modals if m.get('item') != cont]
                        if hasattr(game, 'spatial_manager'):
                            game.spatial_manager.rebuild_container_grid()

                    game.obstacles = [ob for ob in game.obstacles if ob != tile_rect]
                    game.map_data[mouse_ty][mouse_tx] = ' '
                    if hasattr(game, 'all_map_layers') and curr_layer in game.all_map_layers:
                        if 0 <= mouse_ty < len(game.all_map_layers[curr_layer]) and 0 <= mouse_tx < len(game.all_map_layers[curr_layer][0]):
                            game.all_map_layers[curr_layer][mouse_ty][mouse_tx] = ' '

                    if hasattr(game.map_manager, 'remove_barricade'):
                        game.map_manager.remove_barricade(mouse_tx, mouse_ty)

                    game.map_manager.invalidate_chunk(mouse_tx, mouse_ty)
                    _give_maptile_item(tile_char, 'map')
                    _damage_pickup_tool_and_fx()
                    return

        if game.context_menu['active']:
            menu_clicked = False
            for rect in game.context_menu.get('rects', []):
                if rect.collidepoint(mouse_pos):
                    handle_context_menu_click(game, mouse_pos)
                    return 
            game.context_menu['active'] = False

        if getattr(game, 'notifications', None):
            clicked_notif = False
            for notif in game.notifications:
                if notif.get('rect') and notif['rect'].collidepoint(mouse_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    if notif.get('persistent'):
                        from core.events.keyboard import toggle_default_ui
                        toggle_default_ui(game)
                        if notif in game.notifications:
                            game.notifications.remove(notif)
                    else:
                        status_modal = next((m for m in game.modals if m['type'] == 'status'), None)
                        target_tab = notif.get('target_tab', 'Quests')
                        if status_modal:
                            status_modal['active_tab'] = target_tab
                            game.modals.remove(status_modal)
                            game.modals.append(status_modal)
                        else:
                            toggle_status_modal(game)
                            game.modals[-1]['active_tab'] = target_tab
                            
                        if notif in game.notifications:
                            game.notifications.remove(notif)

                    clicked_notif = True
                    break
                    
            if clicked_notif:
                return

        # 1. Detect topmost modal, also checking if mouse collides with an open debug dropdown popup
        topmost_modal = None
        for modal in reversed(game.modals):
            dd_popup = modal.get('debug_dd_popup_rect')
            if modal['rect'].collidepoint(mouse_pos) or (dd_popup and dd_popup.collidepoint(mouse_pos)):
                topmost_modal = modal
                break
        
        if topmost_modal:
            if topmost_modal.get('type') == 'write_text':
                close_rect = topmost_modal.get('close_button_rect')
                input_rect = topmost_modal.get('input_rect')
                save_rect = topmost_modal.get('save_btn_rect')
                edit_rect = topmost_modal.get('edit_btn_rect')
                cancel_rect = topmost_modal.get('cancel_btn_rect')
                target_item = topmost_modal.get('item')

                if (close_rect and close_rect.collidepoint(mouse_pos)) or (cancel_rect and cancel_rect.collidepoint(mouse_pos)):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    if topmost_modal in game.modals:
                        game.modals.remove(topmost_modal)
                    pygame.key.set_repeat()
                    return

                modal_header_rect = pygame.Rect(topmost_modal['position'][0], topmost_modal['position'][1], topmost_modal['rect'].width, 35)
                if modal_header_rect.collidepoint(mouse_pos):
                    topmost_modal['is_dragging'] = True
                    topmost_modal['drag_offset'] = (mouse_pos[0] - topmost_modal['position'][0], mouse_pos[1] - topmost_modal['position'][1])
                    return

                if save_rect and save_rect.collidepoint(mouse_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    if topmost_modal.get('is_editing', False) and getattr(target_item, 'can_write', False):
                        from core.entities.item.item_helpers import player_has_any_item
                        max_len = getattr(target_item, 'text_length', 128) or 128
                        new_text = topmost_modal.get('input_text', '')[:max_len]
                        if new_text.strip() and not player_has_any_item(game.player, ('Pen', 'Pencil')):
                            display_message(tr('msg', "Must have a: Pen, Pencil"))
                            return
                        target_item.text = new_text
                        target_item.original_text = new_text
                        target_item.is_written = bool(new_text.strip())
                        if new_text.strip():
                            display_message(game, tr('msg', "Text saved."))
                            if hasattr(game, 'sound_manager'):
                                game.sound_manager.play_sound(
                                    'write.ogg', subdir='ui', game=game,
                                    source_pos=None, base_volume=0.5, is_critical=True
                                )
                        if topmost_modal in game.modals:
                            game.modals.remove(topmost_modal)
                        pygame.key.set_repeat()
                    return

                if edit_rect and edit_rect.collidepoint(mouse_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    if not getattr(target_item, 'can_write', False):
                        display_message(tr('msg', "This item cannot be edited."))
                        return
                    if not topmost_modal.get('is_editing', False):
                        from core.entities.item.item_helpers import player_has_any_item
                        if not player_has_any_item(game.player, ('Eraser',)):
                            display_message(tr('msg', "Must have a: Eraser"))
                            return
                        if hasattr(game, 'sound_manager'):
                            game.sound_manager.play_sound(
                                'eraser.ogg', subdir='ui', game=game,
                                source_pos=None, base_volume=0.5, is_critical=True
                            )
                        topmost_modal['is_editing'] = True
                        topmost_modal['input_active'] = True
                        pygame.key.set_repeat(400, 40)
                    return

                if input_rect and input_rect.collidepoint(mouse_pos) and topmost_modal.get('is_editing', False):
                    topmost_modal['input_active'] = True
                    pygame.key.set_repeat(400, 40)
                else:
                    topmost_modal['input_active'] = False
                    pygame.key.set_repeat()
                return

            if topmost_modal.get('type') == 'alias_prompt':
                close_rect = topmost_modal.get('close_button_rect')
                input_rect = topmost_modal.get('input_rect')
                save_rect = topmost_modal.get('save_btn_rect')
                cancel_rect = topmost_modal.get('cancel_btn_rect')

                if (close_rect and close_rect.collidepoint(mouse_pos)) or (cancel_rect and cancel_rect.collidepoint(mouse_pos)):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    if topmost_modal in game.modals:
                        game.modals.remove(topmost_modal)
                    pygame.key.set_repeat()
                    return

                if save_rect and save_rect.collidepoint(mouse_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    cleaned = topmost_modal.get('input_text', '').strip()[:32]
                    target_item = topmost_modal.get('item')
                    if target_item:
                        target_item.alias = cleaned if cleaned else None
                        if cleaned:
                            display_message(game, f"{tr('msg', 'Alias added:')} {cleaned}")
                            if hasattr(game, 'sound_manager'):
                                game.sound_manager.play_sound(
                                    'write.ogg', subdir='ui', game=game,
                                    source_pos=None, base_volume=0.5, is_critical=True
                                )
                    if topmost_modal in game.modals:
                        game.modals.remove(topmost_modal)
                    pygame.key.set_repeat()
                    return

                if input_rect and input_rect.collidepoint(mouse_pos):
                    topmost_modal['input_active'] = True
                    pygame.key.set_repeat(400, 40)
                else:
                    topmost_modal['input_active'] = False
                    pygame.key.set_repeat()
                return

            # PRIORITY 0: Check NPC Trade Type dropdown popup clicks FIRST
            if topmost_modal.get('type') == 'npc_dialog' and topmost_modal.get('trade_type_dd_open'):
                dd_pop = topmost_modal.get('trade_type_dd_popup_rect')
                if dd_pop and dd_pop.collidepoint(mouse_pos):
                    # Intercept click so it NEVER triggers dragging or selects slots underneath
                    for opt_rect, opt_val in topmost_modal.get('trade_type_dd_opt_rects', []):
                        if opt_rect.collidepoint(mouse_pos):
                            topmost_modal['trade_selected_type'] = opt_val
                            topmost_modal['trade_type_dd_open'] = False
                            if hasattr(game, 'sound_manager'):
                                game.sound_manager.play_ui_click()
                            return
                    return

            # PRIORITY 0: If Messages modal has an active Debug dropdown popup open, check its clicks FIRST!
            # This ensures that options drawn on top of the title bar, close button, or subtabs can be selected without dragging.
            if topmost_modal.get('type') == 'messages' and topmost_modal.get('active_tab') == 'Debug':
                dd_popup = topmost_modal.get('debug_dd_popup_rect')
                if dd_popup and dd_popup.collidepoint(mouse_pos):
                    from core.ui.messages_debug_tab import handle_messages_debug_click
                    if handle_messages_debug_click(game, topmost_modal, mouse_pos):
                        return

            # 1. Direct close button click
            if topmost_modal.get('close_button_rect') and topmost_modal['close_button_rect'].collidepoint(mouse_pos):
                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_ui_click()
                if topmost_modal.get('type') == 'messages':
                    game.chat_active = False
                game.modals.remove(topmost_modal)
                return

            # 2. Immediately bring clicked modal to the very top (focus it)
            if game.modals[-1] != topmost_modal:
                game.modals.remove(topmost_modal)
                game.modals.append(topmost_modal)

            # 2.5 Delegate Messages -> Debug tab interactions before chat buttons, scrollbars, or drag handlers
            if topmost_modal.get('type') == 'messages' and topmost_modal.get('active_tab') == 'Debug':
                for tab_rect in topmost_modal.get('tab_rects', []):
                    if tab_rect.collidepoint(mouse_pos):
                        break
                else:
                    modal_header_rect = pygame.Rect(topmost_modal['position'][0], topmost_modal['position'][1], topmost_modal['rect'].width, 35)
                    if not modal_header_rect.collidepoint(mouse_pos):
                        from core.ui.messages_debug_tab import handle_messages_debug_click
                        if handle_messages_debug_click(game, topmost_modal, mouse_pos):
                            return
                        return
                        
            flat_buttons = []
            def _flatten_buttons(items):
                if isinstance(items, dict):
                    flat_buttons.append(items)
                elif isinstance(items, (list, tuple)):
                    for i in items:
                        _flatten_buttons(i)
            
            _flatten_buttons(getattr(game, 'modal_buttons', []))

            # 3. Check specific topmost modal buttons
            for button in flat_buttons:
                if 'id' not in button or 'rect' not in button:
                    continue

                if button.get('id') == topmost_modal.get('id') and button['rect'].collidepoint(mouse_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    if button.get('type') == 'close':
                        if topmost_modal.get('type') == 'messages':
                            game.chat_active = False
                        game.modals.remove(topmost_modal)
                        return
                    elif button.get('type') in ['map_zoom_in', 'map_zoom_out']:
                        current_zoom = float(topmost_modal.get('map_zoom', 4))
                        is_image_mode = topmost_modal.get('full_map_image') is not None
                        if is_image_mode:
                            step = max(0.2, current_zoom * 0.2)
                            if button.get('type') == 'map_zoom_in':
                                topmost_modal['map_zoom'] = min(50.0, current_zoom + step)
                            else:
                                topmost_modal['map_zoom'] = max(0.2, current_zoom - step)
                        else:
                            current_zoom = int(current_zoom)
                            if button.get('type') == 'map_zoom_in':
                                topmost_modal['map_zoom'] = min(32, current_zoom + 1)
                            else:
                                topmost_modal['map_zoom'] = max(2, current_zoom - 1)
                        return
                    elif button.get('type') == 'send_msg':
                        if getattr(game, 'chat_input_text', '').strip():
                            from core.events.keyboard import send_chat_message
                            send_chat_message(game, game.chat_input_text)
                            game.chat_input_text = ""
                            game.chat_active = False
                        return
                    elif button.get('type') == 'chat_input':
                        game.chat_active = True
                        return

            if 'instance' in topmost_modal and hasattr(topmost_modal['instance'], 'close_button_rect'):
                if topmost_modal['instance'].close_button_rect.collidepoint(mouse_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    if topmost_modal.get('type') == 'messages':
                        game.chat_active = False
                    game.modals.remove(topmost_modal)
                    return

            # 4. Dragging and modal controls (safe against dropdown interference)
            modal_header_rect = pygame.Rect(topmost_modal['position'][0], topmost_modal['position'][1], topmost_modal['rect'].width, 35)
            if modal_header_rect.collidepoint(mouse_pos):
                topmost_modal['is_dragging'] = True
                topmost_modal['drag_offset'] = (mouse_pos[0] - topmost_modal['position'][0], mouse_pos[1] - topmost_modal['position'][1])
                return

            if topmost_modal.get('type') == 'crafting':
                # Bypass modal scrollbar drag if clicking anywhere in the seasonings area or search box
                s_box = topmost_modal.get('seasoning_box_rect')
                s_search = topmost_modal.get('seasoning_search_rect')
                s_bar = topmost_modal.get('seasoning_bar_rect')
                y_box = topmost_modal.get('yields_box_rect')
                y_bar = topmost_modal.get('yields_bar_rect')
                if (
                    (s_box and s_box.collidepoint(mouse_pos))
                    or (s_search and s_search.collidepoint(mouse_pos))
                    or (s_bar and s_bar.collidepoint(mouse_pos))
                    or (y_box and y_box.collidepoint(mouse_pos))
                    or (y_bar and y_bar.collidepoint(mouse_pos))
                ):
                    pass
                else:
                    handle_rect = topmost_modal.get('crafting_handle_rect')
                    track_rect = topmost_modal.get('crafting_track_rect')
                    if handle_rect and handle_rect.collidepoint(mouse_pos):
                        topmost_modal['is_dragging_scrollbar'] = True
                        topmost_modal['scrollbar_click_offset_y'] = mouse_pos[1] - handle_rect.y
                        return
                    elif track_rect and track_rect.collidepoint(mouse_pos):
                        topmost_modal['is_dragging_scrollbar'] = True
                        topmost_modal['scrollbar_click_offset_y'] = (handle_rect.height // 2) if handle_rect else 10
                        return
            else:
                scrollbar_rect = topmost_modal.get('scrollbar_handle_rect')
                if scrollbar_rect and scrollbar_rect.collidepoint(mouse_pos):
                    topmost_modal['is_dragging_scrollbar'] = True
                    topmost_modal['scrollbar_drag_last_y'] = mouse_pos[1] 
                    return

            # Only enable content drag scrolling if clicking inside the left recipe list area!
            if topmost_modal.get('type') == 'crafting':
                craft_list_rect = pygame.Rect(
                    topmost_modal['position'][0] + 15,
                    topmost_modal['position'][1] + 65,
                    260,
                    topmost_modal['rect'].height - 85
                )
                track_rect = topmost_modal.get('crafting_track_rect')
                if craft_list_rect.collidepoint(mouse_pos) and (not track_rect or not track_rect.collidepoint(mouse_pos)):
                    total = topmost_modal.get('crafting_total_items', 0)
                    visible = topmost_modal.get('crafting_visible_items', 14)
                    max_scroll = max(0, total - visible)
                    if max_scroll > 0:
                        topmost_modal['is_scrolling_content'] = True
                        topmost_modal['content_drag_last_y'] = mouse_pos[1]
            else:
                max_scroll = topmost_modal.get('max_scroll_offset', 0)
                if max_scroll > 0:
                    topmost_modal['is_scrolling_content'] = True
                    topmost_modal['content_drag_last_y'] = mouse_pos[1]
                
            if 'instance' in topmost_modal and hasattr(topmost_modal['instance'], 'handle_event'):
                if topmost_modal['instance'].handle_event(event): 
                    return
            
            if topmost_modal.get('type') in ['nearby', 'status', 'inventory', 'mobile', 'messages', 'vehicle', 'gear'] and 'tab_rects' in topmost_modal:
                prev_rect = topmost_modal.get('tab_carousel_prev_rect')
                next_rect = topmost_modal.get('tab_carousel_next_rect')
                tabs_data_list = topmost_modal.get('tabs_data', [])
                if prev_rect and prev_rect.collidepoint(mouse_pos):
                    topmost_modal['is_scrolling_content'] = False
                    cur_off = int(topmost_modal.get('tab_scroll_offset', 0))
                    if cur_off > 0:
                        topmost_modal['tab_scroll_offset'] = cur_off - 1
                        if hasattr(game, 'sound_manager'):
                            game.sound_manager.play_ui_click()
                    return
                if next_rect and next_rect.collidepoint(mouse_pos):
                    topmost_modal['is_scrolling_content'] = False
                    max_off = max(0, len(tabs_data_list) - 5)
                    cur_off = int(topmost_modal.get('tab_scroll_offset', 0))
                    if cur_off < max_off:
                        topmost_modal['tab_scroll_offset'] = cur_off + 1
                        if hasattr(game, 'sound_manager'):
                            game.sound_manager.play_ui_click()
                    return

                for i, tab_rect in enumerate(topmost_modal.get('tab_rects', [])):
                    if tab_rect.collidepoint(mouse_pos):
                        tabs_data = topmost_modal.get('tabs_data', [])
                        if not tabs_data and topmost_modal.get('type') == 'vehicle':
                            tabs_data = [{'label': 'Vehicle'}, {'label': 'Mechanics'}]
                             
                        if i < len(tabs_data):
                            if hasattr(game, 'sound_manager'):
                                game.sound_manager.play_ui_click()
                            topmost_modal['active_tab'] = tabs_data[i]['label']
                            return

            # Messages Modal: Debug tab interaction delegation
            if topmost_modal.get('type') == 'messages' and topmost_modal.get('active_tab') == 'Debug':
                from core.ui.messages_debug_tab import handle_messages_debug_click
                if handle_messages_debug_click(game, topmost_modal, mouse_pos):
                    return

            # --- [FIX] NPC DIALOG MODAL TABS & DIALOGUE CLICK HANDLER ---
            if topmost_modal.get('type') == 'npc_dialog':
                rescue_btn = topmost_modal.get('rescue_button_rect')
                if rescue_btn and rescue_btn.collidepoint(mouse_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    from core.events.mouse_context_actions import handle_npc_save
                    npc = topmost_modal.get('npc')
                    if npc:
                        was_at_port = getattr(npc, 'is_at_port', False)
                        was_at_lobby = getattr(npc, 'is_at_lobby', False)
                        handle_npc_save(game, npc)
                        # If rescued to a new location, close the dialog modal
                        if getattr(npc, 'is_at_lobby', False) != was_at_lobby or getattr(npc, 'is_at_port', False) != was_at_port:
                            if topmost_modal in game.modals:
                                game.modals.remove(topmost_modal)
                    return

                if 'tab_rects' in topmost_modal:
                    for i, tab_rect in enumerate(topmost_modal['tab_rects']):
                        if tab_rect.collidepoint(mouse_pos):
                            if hasattr(game, 'sound_manager'):
                                game.sound_manager.play_ui_click()
                            topmost_modal['active_tab_index'] = i
                            topmost_modal['scroll_offset_y'] = 0
                            topmost_modal['active_dialog_index'] = -1
                            npc = topmost_modal.get('npc')
                            if npc and i == 0:
                                topmost_modal['dialogs'] = npc.get_dialog_options()
                            return

                if topmost_modal.get('active_tab_index', 0) == 0:
                    active_idx = topmost_modal.get('active_dialog_index', -1)
                    if active_idx == -1:
                        for opt_data in topmost_modal.get('dialog_option_rects', []):
                            if opt_data['rect'].collidepoint(mouse_pos):
                                opt = opt_data['option']
                                if opt.get('disabled', False):
                                    return
                                if hasattr(game, 'sound_manager'):
                                    game.sound_manager.play_ui_click()
                                clicked_idx = opt_data['index']
                                npc = topmost_modal.get('npc')

                                topmost_modal['active_dialog_index'] = clicked_idx
                                topmost_modal['scroll_offset_y'] = 0

                                gain_xp = opt.get('gain_xp')
                                if gain_xp:
                                    clean_xp = gain_xp.replace('[', '').replace(']', '').strip()
                                    for part in clean_xp.split(','):
                                        if ':' in part:
                                            skill, amt = part.split(':', 1)
                                            try:
                                                if hasattr(game.player, 'progression'):
                                                    amt_val = float(amt.strip())
                                                    game.player.progression.add_xp(game.player, skill.strip().lower(), amt_val)
                                                    display_message(game, f"+{int(amt_val)} XP {skill.strip().capitalize()}")
                                            except ValueError:
                                                pass

                                rqst = opt.get('rqst_item')
                                if rqst:
                                    clean_rqst = rqst.replace('[', '').replace(']', '').strip()
                                    candidate_names = [x.strip() for x in clean_rqst.split(',') if x.strip()]

                                    def is_deduct_match(it_name, target):
                                        it_name = it_name.strip().lower()
                                        target = target.strip().lower()
                                        if it_name == target:
                                            return True
                                        if target == 'id':
                                            return it_name.startswith('id:') or it_name.startswith('id ') or it_name == 'id card'
                                        if target in it_name and len(target) >= 3:
                                            return True
                                        return False

                                    def deduct_candidate(target):
                                        for inv_list in [game.player.inventory, game.player.belt]:
                                            for slot_i, it in enumerate(inv_list):
                                                if it and is_deduct_match(it.name, target):
                                                    if hasattr(it, 'load') and it.load is not None and it.load > 1:
                                                        it.load -= 1
                                                    else:
                                                        if inv_list is game.player.belt:
                                                            game.player.belt[slot_i] = None
                                                        else:
                                                            inv_list.pop(slot_i)
                                                    display_message(game, f"{tr('msg', 'Gave:')} {tr('item', it.name)}")
                                                    return True
                                                if it and hasattr(it, 'inventory') and it.inventory:
                                                    for c_i, c_it in enumerate(it.inventory):
                                                        if c_it and is_deduct_match(c_it.name, target):
                                                            if hasattr(c_it, 'load') and c_it.load is not None and c_it.load > 1:
                                                                c_it.load -= 1
                                                            else:
                                                                it.inventory.pop(c_i)
                                                            display_message(game, f"{tr('msg', 'Gave:')} {tr('item', c_it.name)}")
                                                            return True

                                        if hasattr(game.player, 'clothes'):
                                            for slot_k, it in game.player.clothes.items():
                                                if it and is_deduct_match(it.name, target):
                                                    game.player.clothes[slot_k] = None
                                                    display_message(game, f"{tr('msg', 'Gave:')} {tr('item', it.name)}")
                                                    return True
                                                if it and hasattr(it, 'inventory') and it.inventory:
                                                    for c_i, c_it in enumerate(it.inventory):
                                                        if c_it and is_deduct_match(c_it.name, target):
                                                            if hasattr(c_it, 'load') and c_it.load is not None and c_it.load > 1:
                                                                c_it.load -= 1
                                                            else:
                                                                it.inventory.pop(c_i)
                                                            display_message(game, f"{tr('msg', 'Gave:')} {tr('item', c_it.name)}")
                                                            return True
                                        return False

                                    deducted = False
                                    for cand in candidate_names:
                                        if deduct_candidate(cand):
                                            deducted = True
                                            break

                                    # ABORT if player does not actually carry the required item
                                    if not deducted:
                                        display_message(game, f"{tr('msg', 'Missing required item:')} {clean_rqst}")
                                        return

                                award = opt.get('award_item')
                                if award:
                                    clean_award = award.replace('[', '').replace(']', '').strip()
                                    for entry in [x.strip() for x in clean_award.split(',') if x.strip()]:
                                        qty = 1
                                        iname = entry
                                        if ':' in entry:
                                            parts = entry.split(':', 1)
                                            iname = parts[0].strip()
                                            try:
                                                qty = int(parts[1].strip())
                                            except ValueError:
                                                qty = 1

                                        cand_names = [
                                            iname,
                                            iname.replace(" off", "").replace(" on", "").strip(),
                                            f"{iname} off",
                                            f"{iname} on",
                                            iname.replace(" phone", "").strip()
                                        ]
                                        new_it = None
                                        for cand in cand_names:
                                            new_it = Item.create_from_name(cand)
                                            if new_it:
                                                if cand.endswith(" off"):
                                                    new_it.state = "off"
                                                elif cand.endswith(" on"):
                                                    new_it.state = "on"
                                                break

                                        if not new_it and iname.lower() in ("money wbrl", "money"):
                                            new_it = Item.create_from_name("Money WBRL")

                                        if new_it:
                                            if hasattr(new_it, 'load') and qty > 1:
                                                new_it.load = qty

                                            if len(game.player.inventory) < game.player.get_total_inventory_slots():
                                                game.player.inventory.append(new_it)
                                                if hasattr(game.player, 'stack_item_in_inventory'):
                                                    game.player.stack_item_in_inventory(new_it)
                                            else:
                                                new_it.rect.center = game.player.rect.center
                                                new_it.x, new_it.y = new_it.rect.topleft
                                                game.items_on_ground.append(new_it)
                                            display_message(game, f"{tr('msg', 'Received:')} {tr('item', new_it.name)}")

                                unlock = opt.get('unlock_flag')
                                opt_node_id = opt.get('node_id', '')
                                is_offer_quest = (opt.get('stage') == 'offer' and str(opt_node_id).startswith("Quest:"))
                                is_offer_dynamic = (opt.get('stage') == 'offer' and str(opt_node_id).startswith("Unexpected:"))
                                is_quest_offer = is_offer_quest or is_offer_dynamic
                                quest_unlock_key = unlock if (unlock and (str(unlock).startswith("Quest:") or str(unlock).startswith("Unexpected:"))) else (opt_node_id if is_quest_offer else None)

                                if unlock and npc:
                                    npc.unlock_node(unlock)
                                elif is_quest_offer and npc:
                                    npc.unlock_node(opt_node_id)

                                if quest_unlock_key and npc:
                                    if not hasattr(game.player, 'quest_assignments'):
                                        game.player.quest_assignments = {}
                                    is_new_assignment = quest_unlock_key not in game.player.quest_assignments

                                    payload = opt.get('dynamic_payload', {})
                                    assign_data = {
                                        'npc_id': getattr(npc, 'id', None),
                                        'npc_name': npc.name,
                                        'saved': bool(getattr(npc, 'saved', False) or getattr(npc, 'is_at_lobby', False)),
                                        'dynamic': bool(is_offer_dynamic or str(quest_unlock_key).startswith("Unexpected:"))
                                    }
                                    assign_data.update(payload)
                                    game.player.quest_assignments[quest_unlock_key] = assign_data

                                    if hasattr(game, 'update_quest_markers'):
                                        game.update_quest_markers()

                                    if is_new_assignment or str(unlock).startswith("Quest:") or str(unlock).startswith("Unexpected:"):
                                        from core.ui.notifications import add_notification
                                        if str(quest_unlock_key).startswith("Quest:"):
                                            display_quest_name = str(quest_unlock_key)[6:].strip()
                                        else:
                                            display_quest_name = str(quest_unlock_key)
                                        tr_q_name = tr('quest', display_quest_name)
                                        add_notification(game, tr('ui', 'New Quest!'), tr_q_name, target_tab='Quests')
                                        display_message(game, f"{tr('msg', 'New Quest:')} {tr_q_name}")

                                complete = opt.get('complete_flag')
                                if not complete and opt.get('stage') == 'turn_in' and (
                                    str(opt_node_id).startswith("Quest:") or str(opt_node_id).startswith("Unexpected:")
                                ):
                                    complete = opt_node_id
                                if complete:
                                    if npc and hasattr(game.player, 'quest_assignments'):
                                        for k_q in (complete, opt_node_id):
                                            if k_q and k_q in game.player.quest_assignments:
                                                game.player.quest_assignments[k_q]['saved'] = bool(getattr(npc, 'saved', False) or getattr(npc, 'is_at_lobby', False))
                                                game.player.quest_assignments[k_q]['npc_name'] = npc.name
                                    if complete not in game.player.completed_quests:
                                        game.player.completed_quests.append(complete)
                                    clean_q = complete[6:].strip() if str(complete).startswith("Quest:") else complete
                                    if clean_q not in game.player.completed_quests:
                                        game.player.completed_quests.append(clean_q)

                                    if hasattr(game.player, 'quests'):
                                        for q_entry in (complete, clean_q, f"Quest: {clean_q}"):
                                            if q_entry in game.player.quests:
                                                game.player.quests.remove(q_entry)

                                    if str(complete).startswith("Unexpected:"):
                                        if hasattr(game, 'processed_quest_marker_ids'):
                                            game.processed_quest_marker_ids.discard(complete)
                                            game.processed_quest_marker_ids.discard(clean_q)
                                        if npc and hasattr(npc, '_offered_dynamic_quest'):
                                            npc._offered_dynamic_quest = None

                                    from core.ui.notifications import add_notification
                                    display_quest_name = str(complete)[6:].strip() if str(complete).startswith("Quest:") else str(complete)
                                    tr_q_name = tr('quest', display_quest_name)
                                    add_notification(game, tr('ui', 'Quest Completed!'), tr_q_name, target_tab='Quests')
                                    display_message(game, f"{tr('msg', 'Quest Completed:')} {tr_q_name}")

                                d_type = opt.get('dialog_type', '')
                                if d_type == 'once':
                                    dialog_key = f"{opt.get('node_id')}_{opt['q']}"
                                    if hasattr(game.player, 'dialog_history'):
                                        if dialog_key not in game.player.dialog_history:
                                            game.player.dialog_history.append(dialog_key)

                                if d_type in ('once', 'special'):
                                    if not hasattr(game.player, 'special_dialogs'):
                                        game.player.special_dialogs = []
                                    game.player.special_dialogs.append({
                                        'q': opt['q'],
                                        'a': opt['a'],
                                        'npc_name': npc.name if npc else 'Survivor'
                                    })

                                return
                    else:
                        if topmost_modal.get('rect') and topmost_modal['rect'].collidepoint(mouse_pos):
                            if hasattr(game, 'sound_manager'):
                                game.sound_manager.play_ui_click()
                            npc = topmost_modal.get('npc')
                            if npc and not getattr(npc, 'is_friendly', True):
                                game.modals.remove(topmost_modal)
                                return

                            topmost_modal['active_dialog_index'] = -1
                            topmost_modal['scroll_offset_y'] = 0
                            topmost_modal['dialog_list_cache_key'] = None
                            if npc:
                                topmost_modal['dialogs'] = npc.get_dialog_options()
                            return

            if hasattr(topmost_modal, 'handle_event'):
                if topmost_modal.handle_event(event): return

            if topmost_modal.get('type') == 'vehicle' and topmost_modal.get('active_tab') == 'Vehicle':
                rects = topmost_modal.get('rects', {})
                veh = topmost_modal['vehicle']
                if 'engine_on' in rects and rects['engine_on'].collidepoint(mouse_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    if not veh.active: veh.toggle_engine()
                    return
                if 'engine_off' in rects and rects['engine_off'].collidepoint(mouse_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    if veh.active: veh.toggle_engine()
                    return
                if 'lights_on' in rects and rects['lights_on'].collidepoint(mouse_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    if veh.lights != 'on': veh.toggle_lights()
                    return
                if 'lights_off' in rects and rects['lights_off'].collidepoint(mouse_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    if veh.lights == 'on': veh.toggle_lights()
                    return

            if topmost_modal.get('type') in ['big_map', 'mobile']:
                if topmost_modal.get('type') == 'mobile' and topmost_modal.get('active_tab', '') != 'Map':
                    pass
                else:
                    dd_rect = topmost_modal.get('map_dropdown_rect')
                    dd_popup = topmost_modal.get('map_dropdown_popup_rect')
                    if dd_rect and dd_rect.collidepoint(mouse_pos):
                        return
                    if dd_popup and dd_popup.collidepoint(mouse_pos):
                        return

                    map_rect = topmost_modal.get('map_area_rect')
                    if map_rect and map_rect.collidepoint(mouse_pos):
                        if topmost_modal.get('type') == 'big_map' and (
                            topmost_modal.get('map_draw_mode', False)
                            or topmost_modal.get('map_tool', 'pan') in ('draw', 'erase', 'text')
                        ):
                            return
                        topmost_modal['is_dragging_map'] = True
                        topmost_modal['last_drag_pos'] = mouse_pos
                        return

            # Do NOT initiate dragging if the trade dropdown popup was clicked
            if not (topmost_modal.get('type') == 'npc_dialog' and topmost_modal.get('trade_type_dd_open') and topmost_modal.get('trade_type_dd_popup_rect') and topmost_modal['trade_type_dd_popup_rect'].collidepoint(mouse_pos)):
                handle_left_click_drag_candidate(game, mouse_pos)
            return

        if game.chat_active:
            game.chat_active = False

        # Close open debug dropdowns when clicking outside modals
        for m in game.modals:
            if m.get('type') == 'messages':
                m['debug_open_dropdown'] = None
                m['debug_active_input'] = None

        if getattr(game, 'mini_gps_rect', None) and game.mini_gps_rect.collidepoint(mouse_pos):
            from core.entities.item.item_helpers import player_has_mobile
            if player_has_mobile(game.player):
                mobile_item = None
                for it_list in [game.player.inventory, game.player.belt, list(game.player.clothes.values())]:
                    for it in it_list:
                        if it and 'Mobile' in getattr(it, 'name', ''):
                            mobile_item = it
                            break
                    if mobile_item:
                        break

                if mobile_item:
                    pos = getattr(game, 'last_modal_positions', {}).get(
                        'mobile', (MESSAGES_MODAL_WIDTH, GAME_HEIGHT - SLOTS_MODAL_HEIGHT)
                    )
                    new_mobile = {
                        'id': uuid.uuid4(),
                        'type': 'mobile',
                        'item': mobile_item,
                        'position': pos,
                        'rect': pygame.Rect(pos[0], pos[1], MOBILE_MODAL_WIDTH, MOBILE_MODAL_HEIGHT),
                        'is_dragging': False,
                        'drag_offset': (0, 0),
                        'active_tab': 'Map'
                    }
                    game.modals.append(new_mobile)
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
            return

        if game.pause_button_rect and game.pause_button_rect.collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            toggle_pause(game); return
        
        if getattr(game, 'menu_hud_button_rect', None) and game.menu_hud_button_rect.collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            game.show_hud_menus = not getattr(game, 'show_hud_menus', False)
            return
        
        if getattr(game, 'modals_all_button_rect', None) and game.modals_all_button_rect.collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            from core.events.keyboard import toggle_default_ui
            toggle_default_ui(game)
            return

        if game.status_button_rect and game.status_button_rect.collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            toggle_status_modal(game); return
        if game.inventory_button_rect and game.inventory_button_rect.collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            toggle_inventory_modal(game); return
        if game.nearby_button_rect and game.nearby_button_rect.collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            toggle_nearby_modal(game); return
        if game.gear_button_rect and game.gear_button_rect.collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            toggle_gear_modal(game); return
        if game.slots_button_rect and game.slots_button_rect.collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            toggle_slots_modal(game); return
        if game.messages_button_rect and game.messages_button_rect.collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            toggle_messages_modal(game); return
        if game.crafting_button_rect and game.crafting_button_rect.collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            if game.game_state != 'PAUSED': toggle_crafting_modal(game)
            return
        if game.help_button_rect and game.help_button_rect.collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            if game.game_state != 'PAUSED': toggle_help_modal(game)
            return
            
        if getattr(game.player, 'is_aiming', False):
            if getattr(game, 'game_state', None) == 'PLAYING':
                handle_attack(game, mouse_pos)
            return

    elif event.button in (4, 5):
        topmost_modal = None
        for modal in reversed(game.modals):
            dd_popup = modal.get('debug_dd_popup_rect')
            if (modal.get('rect') and modal['rect'].collidepoint(mouse_pos)) or (dd_popup and dd_popup.collidepoint(mouse_pos)):
                topmost_modal = modal
                break

        if topmost_modal:
            tab_bar_rect = topmost_modal.get('tab_bar_rect')
            tabs_data = topmost_modal.get('tabs_data', [])
            if (
                tab_bar_rect
                and tab_bar_rect.collidepoint(mouse_pos)
                and len(tabs_data) > 5
                and topmost_modal.get('rect')
                and topmost_modal['rect'].width < 512
            ):
                if getattr(game, '_tab_wheel_handled', False):
                    game._tab_wheel_handled = False
                    return
                dy = -1 if event.button == 4 else 1
                max_s = len(tabs_data) - 5
                cur_s = int(topmost_modal.get('tab_scroll_offset', 0))
                new_s = max(0, min(cur_s + dy, max_s))
                if new_s != cur_s:
                    topmost_modal['tab_scroll_offset'] = new_s
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_hover()
                return

        if topmost_modal and topmost_modal.get('type') == 'messages':
            open_dd = topmost_modal.get('debug_open_dropdown')
            dd_pop = topmost_modal.get('debug_dd_popup_rect')
            if open_dd and dd_pop and dd_pop.collidepoint(mouse_pos):
                cur_s = topmost_modal.get(f'debug_dd_scroll_{open_dd}', 0)
                pool_len = len(topmost_modal.get('debug_dd_filtered', []))
                max_s = max(0, pool_len - 6)
                dy = -1 if event.button == 4 else 1
                topmost_modal[f'debug_dd_scroll_{open_dd}'] = max(0, min(cur_s + dy, max_s))
                return

        if topmost_modal:
            topmost_modal['scroll_dy'] = 1 if event.button == 4 else -1
        if topmost_modal and topmost_modal['type'] == 'crafting':
            s_box = topmost_modal.get('seasoning_box_rect')
            y_box = topmost_modal.get('yields_box_rect')
            inst = topmost_modal.get('instance')
            sel_rec = getattr(inst, 'selected_recipe', None) if inst else None
            is_dismantle_view = bool(sel_rec and getattr(sel_rec, 'craft_type', 'create') == 'dismantle')
            if s_box and s_box.collidepoint(mouse_pos):
                cooking_tab = getattr(inst, 'cooking_tab', None)
                if cooking_tab:
                    dy = -25 if event.button == 4 else 25
                    cooking_tab.seasoning_scroll_y = max(0, min(cooking_tab.seasoning_scroll_y + dy, cooking_tab.seasoning_max_scroll))
                    return
            elif is_dismantle_view and y_box and y_box.collidepoint(mouse_pos):
                dismantle_tab = getattr(inst, 'dismantle_tab', None)
                if dismantle_tab:
                    dy = -25 if event.button == 4 else 25
                    dismantle_tab.yields_scroll_y = max(0, min(dismantle_tab.yields_scroll_y + dy, dismantle_tab.yields_max_scroll))
                    return

            offset = topmost_modal.get('crafting_scroll_offset', 0)
            total = topmost_modal.get('crafting_total_items', 0)
            visible = topmost_modal.get('crafting_visible_items', 14)
            max_scroll = max(0, total - visible)
            
            if event.button == 4:
                topmost_modal['crafting_scroll_offset'] = max(0, offset - 1)
            elif event.button == 5:
                topmost_modal['crafting_scroll_offset'] = min(max_scroll, offset + 1)
            return

        if topmost_modal and topmost_modal.get('type') == 'npc_dialog' and topmost_modal.get('active_tab_index') == 2 and topmost_modal.get('trade_type_dd_open'):
            dd_pop = topmost_modal.get('trade_type_dd_popup_rect')
            if dd_pop and dd_pop.collidepoint(mouse_pos):
                cur_s = topmost_modal.get('trade_dd_scroll', 0)
                max_s = topmost_modal.get('trade_dd_max_scroll', 0)
                dy = -1 if event.button == 4 else 1
                topmost_modal['trade_dd_scroll'] = max(0, min(cur_s + dy, max_s))
                return

        if topmost_modal and topmost_modal['type'] in ['text', 'help', 'slots', 'npc_dialog', 'write_text']:
            offset = topmost_modal.get('scroll_offset_y', 0)
            max_scroll = topmost_modal.get('max_scroll_offset', 0)
            
            if event.button == 4:
                topmost_modal['scroll_offset_y'] = max(0, offset - 30)
            elif event.button == 5:
                topmost_modal['scroll_offset_y'] = min(max_scroll, offset + 30)
            return

    elif event.button == 3:
        if getattr(game, 'item_to_destroy', None):
            game.item_to_destroy = None
            return
        
        if getattr(game, 'item_to_pickup', None):
            game.item_to_pickup = None
            return

        if getattr(game, 'item_to_plant', None):
            game.item_to_plant = None
            return
            
        if getattr(game, 'item_to_create_soil', None):
            game.item_to_create_soil = None
            return

        if getattr(game, 'item_to_place', None):
            game.item_to_place = None
            return
            
        if game.context_menu['active']:
            game.context_menu['active'] = False
            return

        handle_right_click(game, mouse_pos)
        return
    
    is_over_any_modal = any(modal.get('rect') and modal['rect'].collidepoint(mouse_pos) for modal in game.modals)
    if hasattr(game, 'dynamic_h') and not is_over_any_modal:
        belt_count = len(game.player.belt) if getattr(game, 'player', None) else 3
        for i in range(belt_count):
            slot_rect = get_belt_hud_slot_rect(i, game=game, dynamic_h=game.dynamic_h)
            
            if event.button == 1 and slot_rect.collidepoint(mouse_pos):
                if game.player.belt[i] is not None:
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    game.drag_candidate = (game.player.belt[i], (i, 'belt')) 
                    game.drag_start_pos = mouse_pos
                    game.drag_origin = (i, 'belt')
                    return