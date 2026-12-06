# In core/states/menu.py

import random
import os
import glob
import pygame
import core.data.config
import core.data.localization
from core.data.config import get_writable_dir
from core.ui.helpers.main_menu import draw_menu
from core.ui.helpers.keybinds import keybinds_ui
from core.ui.helpers.preferences import preferences_ui
from core.ui.helpers.help_menu import help_ui
from core.ui.helpers.trait_config_loader import load_config_data

def run_menu(game):
    if hasattr(game, 'discord_rpc'):
        game.discord_rpc.update_presence(state="Main Menu", details="Browsing menus")
        
    events = game.get_events()
    mouse_pos = game._get_scaled_mouse_pos()
    save_dir = os.path.join(get_writable_dir(), "data.rot", "save", "game")
    saves = sorted(glob.glob(os.path.join(save_dir, "save_*"))) if os.path.exists(save_dir) else []
    has_save = len(saves) > 0

    is_sub_menu_open = (
        getattr(keybinds_ui, 'active', False) or 
        getattr(preferences_ui, 'active', False) or 
        getattr(help_ui, 'active', False)
    )
    if is_sub_menu_open:
        game._menu_lang_dd_open = False

    lang_dd_open = getattr(game, '_menu_lang_dd_open', False)
    lang_dd_scroll = getattr(game, '_menu_lang_dd_scroll', 0)

    start_btn, sandbox_btn, load_btn, settings_btn, quit_btn, lang_dd_info, help_rect, controls_rect = draw_menu(
        game.game_screen,
        mouse_pos,
        has_save,
        lang_dd_open=lang_dd_open,
        lang_dd_scroll=lang_dd_scroll
    )

    if not is_sub_menu_open:
        menu_buttons = [
            b for b in [
                start_btn, sandbox_btn, load_btn if has_save else None,
                settings_btn, quit_btn, help_rect, controls_rect,
                lang_dd_info.get('button_rect')
            ] if b is not None
        ]
        if lang_dd_open:
            for _, opt_rect in lang_dd_info.get('option_rects', []):
                menu_buttons.append(opt_rect)

        hovered_idx = None
        for idx, b_rect in enumerate(menu_buttons):
            if b_rect.collidepoint(mouse_pos):
                hovered_idx = idx
                break

        if hovered_idx is not None and hovered_idx != getattr(game, '_menu_hovered_btn_idx', None):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_hover()
        game._menu_hovered_btn_idx = hovered_idx
    else:
        game._menu_hovered_btn_idx = None

    if getattr(keybinds_ui, 'active', False):
        keybinds_ui.handle_events(events)
        keybinds_ui.draw(game.game_screen, mouse_pos, game=game)
        game._update_screen()
        return

    if getattr(preferences_ui, 'active', False):
        preferences_ui.handle_events(game, events)
        preferences_ui.draw(game.game_screen, mouse_pos, game=game)
        game._update_screen()
        return

    # Draw Help UI when active
    if getattr(help_ui, 'active', False):
        help_ui.handle_events(game, events)
        help_ui.draw(game.game_screen, mouse_pos, game=game)
        game._update_screen()
        return

    for event in events:
        if getattr(game, 'joystick_handler', None):
            game.joystick_handler.process_event(event)

        if event.type == pygame.QUIT:
            game.running = False
            return
        if event.type == pygame.KEYDOWN and event.key == pygame.K_F11:
            pygame.display.toggle_fullscreen()

        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            if getattr(game, '_menu_lang_dd_open', False):
                game._menu_lang_dd_open = False
                continue

        if event.type == pygame.MOUSEWHEEL and getattr(game, '_menu_lang_dd_open', False):
            popup_rect = lang_dd_info.get('popup_rect')
            if popup_rect and popup_rect.collidepoint(mouse_pos):
                max_s = lang_dd_info.get('max_scroll', 0)
                cur_s = getattr(game, '_menu_lang_dd_scroll', 0)
                game._menu_lang_dd_scroll = max(0, min(cur_s - event.y, max_s))
                continue

        if event.type == pygame.MOUSEBUTTONDOWN and getattr(event, 'button', 1) == 1:
            mouse_pos = game._get_scaled_mouse_pos()

            if getattr(game, '_menu_lang_dd_open', False):
                dd_btn_rect = lang_dd_info.get('button_rect')
                popup_rect = lang_dd_info.get('popup_rect')
                selected_code = None
                for opt_code, opt_rect in lang_dd_info.get('option_rects', []):
                    if opt_rect.collidepoint(mouse_pos):
                        selected_code = opt_code
                        break

                if selected_code:
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_hover()
                    core.data.config.save_language_to_config(selected_code)
                    core.data.localization.load_language(selected_code)
                    game._menu_lang_dd_open = False
                    continue

                game._menu_lang_dd_open = False
                if (dd_btn_rect and dd_btn_rect.collidepoint(mouse_pos)) or (popup_rect and popup_rect.collidepoint(mouse_pos)):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_hover()
                    continue

            dd_btn_rect = lang_dd_info.get('button_rect')
            if dd_btn_rect and dd_btn_rect.collidepoint(mouse_pos):
                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_ui_hover()
                game._menu_lang_dd_open = True
                game._menu_lang_dd_scroll = 0
                continue

            # Toggle Help Menu
            if help_rect and help_rect.collidepoint(mouse_pos):
                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_ui_hover()
                game._menu_lang_dd_open = False
                help_ui.toggle()
                continue

            if controls_rect and controls_rect.collidepoint(mouse_pos):
                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_ui_hover()
                game._menu_lang_dd_open = False
                keybinds_ui.toggle()
                continue
            
            if start_btn.collidepoint(mouse_pos):
                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_ui_hover()
                game.player_setup_state = {}
                game.world_setup_state = {}
                game.game_mode = None
                game.game_state = 'PLAYER_SETUP'
                game.player_setup_state['current_tab'] = 'SelectWorld'
                
            elif sandbox_btn.collidepoint(mouse_pos):
                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_ui_hover()
                game.player_setup_state = {}
                game.world_setup_state = {}
                game.game_mode = 'sandbox'
                game.game_state = 'PLAYER_SETUP'
                game.player_setup_state['chosen_mode'] = 'sandbox'
                game.world_setup_state['chosen_mode'] = 'sandbox'

                path = core.data.config.get_world_config_path('world')
                world_data = load_config_data(path)
                game.world_setup_state['world_data'] = world_data
                game.player_setup_state['world_data'] = world_data
                game.world_setup_state['world_preset_name'] = ''
                game.world_setup_state['selected_config_preset'] = 'world'
                game.player_setup_state['selected_config_preset'] = 'world'

                seed_str = "".join(str(random.randint(0, 9)) for _ in range(12))
                game.world_setup_state['world_seed'] = seed_str
                game.player_setup_state['world_seed'] = seed_str
                game.player_setup_state['current_tab'] = 'World'

            elif has_save and load_btn.collidepoint(mouse_pos):
                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_ui_hover()
                game.game_state = 'LOAD_GAME_MENU'
                if 'save_list' in game.load_game_state:
                     del game.load_game_state['save_list']
                     
            elif settings_btn.collidepoint(mouse_pos):
                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_ui_hover()
                preferences_ui.toggle() 
                
            elif quit_btn.collidepoint(mouse_pos):
                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_ui_hover()
                game.running = False
                return
                
    game._update_screen()