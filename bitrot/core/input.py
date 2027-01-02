import pygame
import sys
import math
import uuid
from core.data.config import *
import core.data.config
from core.systems.utils import get_player_facing_tile
from core.events.keyboard import handle_keyboard_events
from core.events.mouse import handle_mouse_down, handle_mouse_up, handle_mouse_motion
from core.ui.helpers.trait_config_loader import TRAIT_DEFINITIONS
from core.ui.helpers.keybinds import keybind_manager

keys_held = {}

def is_action_held(game, action, keys, mouse_buttons):
    """Safely checks continuous input across Keyboard, Mouse, and Joystick."""
    kb_val = keybind_manager.kb_binds.get(action)
    
    if kb_val is not None:
        if kb_val < 0:  # It's a mouse button
            btn_idx = (-kb_val) - 1
            if 0 <= btn_idx < len(mouse_buttons) and mouse_buttons[btn_idx]:
                return True
        else:  # It's a normal keyboard key
            try:
                if keys[kb_val]:
                    return True
            except IndexError:
                pass

    joy_val = keybind_manager.joy_binds.get(action)
    if joy_val is not None and getattr(game, 'joystick_handler', None) and game.joystick_handler.active_controller:
        try:
            if game.joystick_handler.active_controller.get_button(joy_val):
                return True
        except pygame.error:
            pass

    return False

def handle_movement(game):
    keys = pygame.key.get_pressed()
    mouse_buttons = pygame.mouse.get_pressed()

    # ---> 1. FETCH JOYSTICK DATA <---
    joy_lx, joy_ly = 0, 0
    joy_aim = False
    
    if getattr(game, 'joystick_handler', None):
        joy_lx, joy_ly = game.joystick_handler.get_movement_axes()
        if hasattr(game.joystick_handler, 'is_rt_pressed'):
            joy_aim = game.joystick_handler.is_rt_pressed()

    kb_dx, kb_dy = 0, 0
    if is_action_held(game, 'move_up', keys, mouse_buttons): kb_dy -= 1
    if is_action_held(game, 'move_down', keys, mouse_buttons): kb_dy += 1
    if is_action_held(game, 'move_left', keys, mouse_buttons): kb_dx -= 1
    if is_action_held(game, 'move_right', keys, mouse_buttons): kb_dx += 1

    is_trying_to_move = (kb_dx != 0 or kb_dy != 0 or abs(joy_lx) > 0.15 or abs(joy_ly) > 0.15)

    if game.player.action_timer > 0:
        if getattr(game.player, 'action_allow_walk', False):
            # Allowed to walk while using food, drink, drugs, meds, liquid
            pass
        elif is_trying_to_move and getattr(game.player, 'action_cancel_on_move', False):
            game.player.cancel_action()
        else:
            game.player.vx = 0
            game.player.vy = 0
            game.player.is_running = False
            return
    
    if getattr(game, 'chat_active', False):
        game.player.vx = 0
        game.player.vy = 0
        game.player.is_running = False
        return

    for modal in game.modals:
        if (modal.get('type') == 'alias_prompt' and modal.get('input_active', True)) or \
           (modal.get('type') == 'write_text' and modal.get('input_active', False)) or \
           (modal.get('type') == 'big_map' and modal.get('map_text_active', False)):
            game.player.vx = 0
            game.player.vy = 0
            game.player.is_running = False
            return
            
        if 'instance' in modal:
            if getattr(modal['instance'], 'search_active', False):
                game.player.vx = 0
                game.player.vy = 0
                game.player.is_running = False
                return

    # --- Dynamic Speed Calculation using JSON Config ---
    base_move_speed = core.data.config.PLAYER_SPEED
    speed_multiplier = 0.8

    if game.player:
        for trait_id in game.player.traits:
            t_def = TRAIT_DEFINITIONS.get(trait_id)
            if t_def and 'config_modifiers' in t_def:
                mod = t_def['config_modifiers'].get('PLAYER_SPEED')
                if mod is not None:
                    speed_multiplier *= mod

    final_base_speed = base_move_speed * speed_multiplier
    current_speed = 0

    # ---> 2. APPLY RUNNING AND AIMING <---
    wants_run = (is_action_held(game, 'run', keys, mouse_buttons) or keys[pygame.K_RSHIFT])
    # Disable running while performing a walkable action
    if game.player.action_timer > 0 and getattr(game.player, 'action_allow_walk', False):
        wants_run = False

    mouse_pos = game._get_scaled_mouse_pos()
    is_over_ui = game.context_menu.get('active', False)
    if not is_over_ui:
        for modal in game.modals:
            if modal.get('rect') and modal['rect'].collidepoint(mouse_pos):
                is_over_ui = True
                break

    game.player.is_aiming = (is_action_held(game, 'aim', keys, mouse_buttons) or keys[pygame.K_RCTRL] or mouse_buttons[2] or joy_aim) and not is_over_ui
    is_running = wants_run and not game.player.is_aiming
    game.player.is_running = is_running

    if game.player.stamina <= 0:
        current_speed = final_base_speed / 3
    elif wants_run and game.player.is_aiming:
        current_speed = final_base_speed / 2
    elif is_running:
        current_speed = final_base_speed
    elif game.player.is_aiming:
        current_speed = final_base_speed / 3.5
    else:
        current_speed = final_base_speed / 2

    # 4. Apply the correct Math based on the input device
    if kb_dx != 0 or kb_dy != 0:
        dx, dy = kb_dx, kb_dy
        if dx != 0 and dy != 0:
            dx /= math.sqrt(2)
            dy /= math.sqrt(2)
    else:
        dx, dy = joy_lx, joy_ly
        magnitude = math.sqrt(dx**2 + dy**2)
        if magnitude > 1.0:
            dx /= magnitude
            dy /= magnitude
        dx *= 1.25
        dy *= 1.25

    # 5. Smooth Facing Direction
    if abs(dx) > 0.15 or abs(dy) > 0.15:
        new_facing = None
        if abs(dx) > abs(dy): 
            new_facing = (1, 0) if dx > 0 else (-1, 0)
        else: 
            new_facing = (0, 1) if dy > 0 else (0, -1)
        
        if new_facing is not None and new_facing != game.player.facing_direction:
            game.player.facing_direction = new_facing

    # 6. TELL THE ANIMATION ENGINE WE ARE MOVING
    if dx != 0 or dy != 0:
        game.player.is_moving = True
    else:
        game.player.is_moving = False

    # 7. Apply Final Velocity
    game.player.vx = dx * current_speed
    game.player.vy = dy * current_speed


def handle_input(game):
    if getattr(game, 'joystick_handler', None):
        game.joystick_handler.update_cursor(game)

    mouse_pos = game._get_scaled_mouse_pos()

    # --- LONG PRESS TRACKER ---
    if not hasattr(game, '_touch_start_time'):
        game._touch_start_time = 0
        game._touch_start_pos = (0, 0)
        game._long_press_triggered = False

    mouse_pressed = pygame.mouse.get_pressed()
    if mouse_pressed[0] and getattr(game, 'joystick_handler', None) and not game._long_press_triggered:
        current_time = pygame.time.get_ticks()
        if current_time - game._touch_start_time > 500: 
            mx, my = mouse_pos
            dist = math.hypot(mx - game._touch_start_pos[0], my - game._touch_start_pos[1])
            if dist < 15 and not getattr(game, 'is_dragging', False):  
                game._long_press_triggered = True
                game.drag_candidate = None 
                v_event = pygame.event.Event(pygame.MOUSEBUTTONDOWN, {'button': 3, 'pos': mouse_pos})
                handle_mouse_down(game, v_event, mouse_pos)
    # -------------------------------

    # FIXED: Continuous physics updating MUST run independently of the event queue!
    if game.game_state == 'PLAYING':
        handle_movement(game)

    game._tab_wheel_handled = False
    for event in game.get_events():
        if getattr(game, 'joystick_handler', None):
            game.joystick_handler.process_event(event)

        if event.type == pygame.QUIT:
            pygame.quit()
            sys.exit()

        if event.type == pygame.MOUSEWHEEL:
            is_over_modal = False
            topmost_modal = None

            for modal in reversed(game.modals):
                dd_popup = modal.get('debug_dd_popup_rect')
                if (modal.get('rect') and modal['rect'].collidepoint(mouse_pos)) or (dd_popup and dd_popup.collidepoint(mouse_pos)):
                    is_over_modal = True
                    topmost_modal = modal
                    break
            
            if not is_over_modal:
                if not getattr(event, 'from_dpad', False):
                    if event.y > 0:
                        game.zoom_level += 0.1
                    elif event.y < 0:
                        game.zoom_level -= 0.1
                    game.zoom_level = max(core.data.config.FAR_ZOOM, min(game.zoom_level, core.data.config.NEAR_ZOOM))
            else:
                modal = topmost_modal
                tab_bar_rect = modal.get('tab_bar_rect')
                tabs_data = modal.get('tabs_data', [])
                if (
                    tab_bar_rect
                    and tab_bar_rect.collidepoint(mouse_pos)
                    and len(tabs_data) > 5
                    and modal.get('rect')
                    and modal['rect'].width < 512
                ):
                    max_s = len(tabs_data) - 5
                    cur_s = int(modal.get('tab_scroll_offset', 0))
                    new_s = max(0, min(cur_s - event.y, max_s))
                    if new_s != cur_s:
                        modal['tab_scroll_offset'] = new_s
                        if hasattr(game, 'sound_manager'):
                            game.sound_manager.play_ui_hover()
                    game._tab_wheel_handled = True
                elif modal.get('type') == 'messages':
                    # Scroll open debug dropdown list
                    open_dd = modal.get('debug_open_dropdown')
                    dd_pop = modal.get('debug_dd_popup_rect')
                    if open_dd and dd_pop and dd_pop.collidepoint(mouse_pos):
                        cur_s = modal.get(f'debug_dd_scroll_{open_dd}', 0)
                        pool_len = len(modal.get('debug_dd_filtered', []))
                        max_s = max(0, pool_len - 6)
                        modal[f'debug_dd_scroll_{open_dd}'] = max(0, min(cur_s - event.y, max_s))
                    else:
                        content_rect = modal.get('content_rect') 
                        if content_rect and content_rect.collidepoint(mouse_pos):
                            active_tab = modal.get('active_tab', 'All')
                            scroll_key = f"scroll_offset_y_{active_tab}"
                            
                            line_height = font_12.get_height() + 4
                            current_offset = modal.get(scroll_key, modal.get('scroll_offset_y', 0))
                            max_scroll_offset = modal.get('max_scroll_offset', 0)

                            scroll_amount = event.y * line_height * 3 
                            new_offset = max(0, min(current_offset - scroll_amount, max_scroll_offset))
                            modal[scroll_key] = new_offset
                            modal['scroll_offset_y'] = new_offset

                elif modal.get('type') == 'crafting':
                    s_box = modal.get('seasoning_box_rect')
                    y_box = modal.get('yields_box_rect')
                    inst = modal.get('instance')
                    sel_rec = getattr(inst, 'selected_recipe', None) if inst else None
                    is_dismantle_view = bool(sel_rec and getattr(sel_rec, 'craft_type', 'create') == 'dismantle')
                    if s_box and s_box.collidepoint(mouse_pos):
                        cooking_tab = getattr(inst, 'cooking_tab', None)
                        if cooking_tab:
                            scroll_amt = event.y * 25
                            cooking_tab.seasoning_scroll_y = max(0, min(cooking_tab.seasoning_scroll_y - scroll_amt, cooking_tab.seasoning_max_scroll))
                    elif is_dismantle_view and y_box and y_box.collidepoint(mouse_pos):
                        dismantle_tab = getattr(inst, 'dismantle_tab', None)
                        if dismantle_tab:
                            scroll_amt = event.y * 25
                            dismantle_tab.yields_scroll_y = max(0, min(dismantle_tab.yields_scroll_y - scroll_amt, dismantle_tab.yields_max_scroll))
                    else:
                        cur_off = modal.get('crafting_scroll_offset', 0)
                        tot = modal.get('crafting_total_items', 0)
                        vis = modal.get('crafting_visible_items', 14)
                        max_s = max(0, tot - vis)
                        modal['crafting_scroll_offset'] = max(0, min(cur_off - event.y, max_s))

                elif modal.get('type') == 'text':
                    content_rect = modal.get('content_rect')
                    if content_rect and content_rect.collidepoint(mouse_pos):
                        max_scroll_offset = modal.get('max_scroll_offset', 0) 
                        current_offset = modal.get('scroll_offset_y', 0)
                        
                        line_height = font_12.get_height() + 2
                        scroll_amount = event.y * line_height * 3 
                        new_offset = current_offset - scroll_amount 

                        modal['scroll_offset_y'] = max(0, min(new_offset, max_scroll_offset))
                        
                elif modal.get('type') == 'write_text':
                    input_rect = modal.get('input_rect')
                    if input_rect and input_rect.collidepoint(mouse_pos):
                        max_scroll_offset = modal.get('max_scroll_offset', 0)
                        current_offset = modal.get('scroll_offset_y', 0)
                        line_height = font_12.get_height() + 4
                        scroll_amount = event.y * line_height * 2
                        modal['scroll_offset_y'] = max(0, min(current_offset - scroll_amount, max_scroll_offset))

                elif modal.get('type') == 'npc_dialog' and modal.get('active_tab_index') == 2 and modal.get('trade_type_dd_open'):
                    dd_pop = modal.get('trade_type_dd_popup_rect')
                    if dd_pop and dd_pop.collidepoint(mouse_pos):
                        cur_s = modal.get('trade_dd_scroll', 0)
                        max_s = modal.get('trade_dd_max_scroll', 0)
                        modal['trade_dd_scroll'] = max(0, min(cur_s - event.y, max_s))
                    else:
                        offset = modal.get('scroll_offset_y', 0)
                        max_scroll = modal.get('max_scroll_offset', 0)
                        modal['scroll_offset_y'] = max(0, min(offset - (event.y * 30), max_scroll))

                elif modal.get('type') == 'mobile' and modal.get('active_tab') == 'Map':
                    dd_popup = modal.get('map_dropdown_popup_rect')
                    # Scroll through the dropdown list if open and hovered
                    if modal.get('mobile_map_dd_open') and dd_popup and dd_popup.collidepoint(mouse_pos):
                        cur_scroll = modal.get('mobile_map_dd_scroll_y', 0.0)
                        max_s = modal.get('mobile_map_dd_max_scroll', 0)
                        modal['mobile_map_dd_scroll_y'] = max(0.0, min(cur_scroll - event.y * 20, float(max_s)))
                    else:
                        map_area = modal.get('map_area_rect')
                        if map_area and map_area.collidepoint(mouse_pos):
                            current_zoom = modal.get('map_zoom', 4)
                            if event.y > 0: 
                                modal['map_zoom'] = min(16, current_zoom + 1)
                            elif event.y < 0: 
                                modal['map_zoom'] = max(2, current_zoom - 1)
                
                elif modal.get('type') == 'big_map':
                    map_area = modal.get('map_area_rect')
                    if map_area and map_area.collidepoint(mouse_pos):
                        current_zoom = modal.get('map_zoom', 6)
                        if event.y > 0: 
                            modal['map_zoom'] = min(32, current_zoom + 1)
                        elif event.y < 0: 
                            modal['map_zoom'] = max(2, current_zoom - 1)

        # --- UNIFIED ACTION DISPATCHER ---
        action_triggered = None
        if event.type == pygame.KEYDOWN:
            for action, val in keybind_manager.kb_binds.items():
                if val == event.key: action_triggered = action
        elif event.type == pygame.MOUSEBUTTONDOWN:
            mouse_val = -event.button
            for action, val in keybind_manager.kb_binds.items():
                if val == mouse_val: action_triggered = action
        elif event.type == pygame.JOYBUTTONDOWN:
            for action, val in keybind_manager.joy_binds.items():
                if val == getattr(event, 'button', None): action_triggered = action

        if game.game_state == 'PLAYING':
            handle_keyboard_events(game, event, action_triggered) 

            if event.type == pygame.MOUSEBUTTONDOWN:
                ignore = False
                if getattr(game, 'joystick_handler', None) and not getattr(event, 'v_btn', False):
                    if hasattr(event, 'pos') and hasattr(game.joystick_handler, 'is_over_controller'):
                        if game.joystick_handler.is_over_controller(event.pos):
                            ignore = True
                
                if not ignore:
                    game._touch_start_time = pygame.time.get_ticks()
                    game._touch_start_pos = getattr(event, 'pos', mouse_pos)
                    game._long_press_triggered = False
                    
                    handle_mouse_down(game, event, mouse_pos)
                    
            elif event.type == pygame.MOUSEBUTTONUP:
                ignore = False
                if getattr(game, 'joystick_handler', None) and not getattr(event, 'v_btn', False):
                    if hasattr(event, 'pos') and hasattr(game.joystick_handler, 'is_over_controller'):
                        if game.joystick_handler.is_over_controller(event.pos):
                            ignore = True
                        
                if not ignore:
                    handle_mouse_up(game, event, mouse_pos)

                    if getattr(game, 'player', None) and getattr(game.player, 'active_weapon', None):
                        if game.player.active_weapon not in game.player.belt:
                            game.player.active_weapon = None
                    
            elif event.type == pygame.MOUSEMOTION:
                handle_mouse_motion(game, event, mouse_pos)
                
        elif game.game_state == 'PAUSED':
            handle_keyboard_events(game, event, action_triggered)