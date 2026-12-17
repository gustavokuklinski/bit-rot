# core/states/game_over.py

import pygame
import core.data.config
from core.ui.helpers.game_over import draw_game_over
from core.systems.load_manager import handle_player_death
from core.draw import draw_game

def _redirect_to_respawn_setup(game):
    save_folder = game.current_save_folder_name
    game_mode = getattr(game, 'game_mode', None)
    is_sandbox = (
        str(game_mode).lower() == 'sandbox'
        or str(save_folder).lower().startswith('save_sandbox_')
    )
    game.world_setup_state = {}
    game.player_setup_state = {}
    game.player_setup_state['respawn_save_folder'] = save_folder
    if is_sandbox:
        game.player_setup_state['chosen_mode'] = 'sandbox'
        game.player_setup_state['current_tab'] = 'Player'
    else:
        game.player_setup_state['chosen_mode'] = game_mode or 'new_game'
        game.player_setup_state['current_tab'] = 'SelectCharacter'
    game.game_state = 'PLAYER_SETUP'

def run_game_over(game):
    
    if hasattr(game, 'world_time') and game.world_time:
        game.world_time.stop_all_sounds()
    
    # Preserve world state and create corpse of dead player if not done yet
    handle_player_death(game)

    # Render world and corpse in the background
    draw_game(game)

    pygame.mouse.set_visible(True)
    pygame.mouse.set_cursor(game.assets.get('custom_cursor') or pygame.cursors.arrow)
    mouse_pos = game._get_scaled_mouse_pos()
    
    days_survived = game.world_time.day_count if hasattr(game, 'world_time') and game.world_time else 0
    
    respawn_btn, menu_btn = draw_game_over(game.game_screen, game.zombies_killed, days_survived, mouse_pos)

    # --- BUTTON HOVER SOUND TRACKER ---
    go_buttons = [b for b in [respawn_btn, menu_btn] if b is not None]
    hovered_idx = None
    for idx, b_rect in enumerate(go_buttons):
        if b_rect.collidepoint(mouse_pos):
            hovered_idx = idx
            break

    if hovered_idx is not None and hovered_idx != getattr(game, '_go_hovered_btn_idx', None):
        if hasattr(game, 'sound_manager'):
            game.sound_manager.play_ui_hover()
    game._go_hovered_btn_idx = hovered_idx
    # -----------------------------------

    for event in game.get_events():
        if getattr(game, 'joystick_handler', None):
            game.joystick_handler.process_event(event)

        if event.type == pygame.QUIT:
            game.running = False
            return

        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                if not getattr(core.data.config, 'PERMADEATH', False) and getattr(game, 'current_save_folder_name', None):
                    _redirect_to_respawn_setup(game)
                    return
                else:
                    game.current_save_folder_name = None
                    game.game_state = 'MENU'
                    if pygame.mixer.get_init() and getattr(core.data.config, 'UI_BACKGROUND_MUSIC', False):
                        game.sound_manager.play_music('data.rot/lib/sfx/ui/music.ogg', volume=getattr(core.data.config, 'VOLUME_MUSIC', 0.5))
                    return
            elif event.key == pygame.K_ESCAPE:
                game.current_save_folder_name = None
                game.game_state = 'MENU'
                if pygame.mixer.get_init() and getattr(core.data.config, 'UI_BACKGROUND_MUSIC', False):
                    game.sound_manager.play_music('data.rot/lib/sfx/ui/music.ogg', volume=getattr(core.data.config, 'VOLUME_MUSIC', 0.5))
                return

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            mouse_pos = game._get_scaled_mouse_pos()
            
            if respawn_btn.collidepoint(mouse_pos):
                if not getattr(core.data.config, 'PERMADEATH', False) and getattr(game, 'current_save_folder_name', None):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    _redirect_to_respawn_setup(game)
                    return
            elif menu_btn.collidepoint(mouse_pos):
                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_ui_click()
                game.current_save_folder_name = None
                game.game_state = 'MENU'
                if pygame.mixer.get_init() and getattr(core.data.config, 'UI_BACKGROUND_MUSIC', False):
                    game.sound_manager.play_music('data.rot/lib/sfx/ui/music.ogg', volume=getattr(core.data.config, 'VOLUME_MUSIC', 0.5))
                return

    game._update_screen()