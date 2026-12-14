import pygame
from core.data.config import GAME_WIDTH, WHITE, GOLD, GRAY_150, DARK_GRAY_OVERLAY_220, GRAY_50_OVERLAY_240, font_12
from core.entities.npc.npc_dialog import NPCDialog
import core.messages
from core.data.localization import tr

def add_notification(game, title, message, duration=5000, target_tab='Quests', play_sound=True, persistent=False):
    if not hasattr(game, 'notifications'): 
        game.notifications = []

    # Prevent duplicate persistent notifications from stacking
    if persistent:
        for n in game.notifications:
            if n.get('persistent') and n.get('message') == message:
                return
        
    game.notifications.append({
        'title': title,
        'message': message,
        'remaining_time': duration if duration is not None else 999999999,
        'rect': None,
        'target_tab': target_tab,
        'persistent': persistent
    })

    if play_sound:
        sound_mgr = getattr(game, 'sound_manager', None)
        if not sound_mgr and getattr(core.messages, '_game_instance', None):
            sound_mgr = getattr(core.messages._game_instance, 'sound_manager', None)
            
        if sound_mgr:
            sound_mgr.play_sound(
                "notification.ogg",
                subdir="ui",
                game=game,
                source_pos=None,
                base_volume=0.8,
                is_critical=True
            )

def draw_notifications(surface, game):
    if not hasattr(game, 'notifications') or not game.notifications: 
        return
    
    mouse_pos = game._get_scaled_mouse_pos()
    active_notifications = []
    
    dynamic_w = getattr(game, 'dynamic_w', GAME_WIDTH)
    viewport_left = getattr(game, 'viewport_left_offset', 0)
    anchor_x = viewport_left + dynamic_w
    start_y = 60 
    
    for notif in game.notifications:
        title_surf = font_12.render(notif['title'], True, GOLD)
        
        lines = notif['message'].split('\n')
        max_msg_w = max([font_12.render(line, True, WHITE).get_width() for line in lines] + [0])
        
        width = max(title_surf.get_width(), max_msg_w) + 30
        height = 35 + (len(lines) * 15)
        
        # Position relative to the active game viewport anchor (No animation)
        x = anchor_x - width - 20
        
        chip_rect = pygame.Rect(x, start_y, width, height)
        notif['rect'] = chip_rect  # Save the rect so mouse.py can detect clicks
        
        # Check hover state
        is_hovered = chip_rect.collidepoint(mouse_pos)

        if not is_hovered and not notif.get('persistent', False):
            notif['remaining_time'] -= getattr(game, 'dt_ms', 16)
        
        # Only tick down the timer if the mouse is NOT hovering over it
        if not is_hovered:
            notif['remaining_time'] -= getattr(game, 'dt_ms', 16)
            
        if notif['remaining_time'] > 0:
            chip_surface = pygame.Surface((width, height), pygame.SRCALPHA)
            
            # Highlight background and border slightly if hovered
            bg_color = GRAY_50_OVERLAY_240 if is_hovered else DARK_GRAY_OVERLAY_220
            border_color = GOLD if is_hovered else GRAY_150
            
            chip_surface.fill(bg_color)
            pygame.draw.rect(chip_surface, border_color, chip_surface.get_rect(), 1, border_radius=6)
            
            surface.blit(chip_surface, (x, start_y))
            surface.blit(title_surf, (x + 15, start_y + 8))
            
            msg_y = start_y + 25
            for line in lines:
                line_surf = font_12.render(line, True, WHITE)
                surface.blit(line_surf, (x + 15, msg_y))
                msg_y += 15
            
            start_y += height + 10
            active_notifications.append(notif)
            
    game.notifications = active_notifications

def check_milestone_progress(game, m_type, entity):
    """
    Call this function whenever a milestone-related event occurs in the game.
    Example inside Zombie Death: check_milestone_progress(game, 'kill', 'zombie')
    """
    player = getattr(game, 'player', None)
    if not player: return
    
    if not hasattr(player, 'completed_milestones'):
        player.completed_milestones = []
    if not hasattr(player, 'milestone_progress'):
        player.milestone_progress = {}
        
    key = f"{m_type}_{entity}"
    player.milestone_progress[key] = player.milestone_progress.get(key, 0) + 1

    npc_curr_saved, npc_world_total = 0, 0
    if key == 'kill_zombie':
        # take_damage triggers this before die() increments game.zombies_killed, so we add 1
        global_zombie_kills = getattr(game, 'zombies_killed', 0) + 1
        if global_zombie_kills > player.milestone_progress[key]:
            player.milestone_progress[key] = global_zombie_kills
            
    elif key == 'days_world_day':
        global_days = getattr(game.world_time, 'day_count', 0)
        if global_days > player.milestone_progress[key]:
            player.milestone_progress[key] = global_days

    elif key == 'save_npc':
        from core.systems.utils import get_world_npc_save_counts
        npc_curr_saved, npc_world_total = get_world_npc_save_counts(game)
        if npc_curr_saved > 0:
            player.milestone_progress[key] = npc_curr_saved
        else:
            npc_curr_saved = player.milestone_progress[key]
        npc_world_total = max(npc_world_total, npc_curr_saved)

    current_val = player.milestone_progress[key]
    
    if NPCDialog.MILESTONES is None:
        NPCDialog.load_dialogs(game)
        
    milestones = NPCDialog.MILESTONES or []
    
    for ms in milestones:
        if ms['type'] == m_type and ms['entity'] == entity:
            ms_name = ms.get('name', '').strip() # Clean string
            raw_msg = ms.get('message', '') or ''
            is_repeatable_save = (
                key == 'save_npc'
                and ('[NPC_CURR_NUMBER]' in raw_msg or '[NPC_WORLD_TOTAL]' in raw_msg)
            )

            should_notify = (
                (current_val >= ms['number'])
                if is_repeatable_save
                else (ms_name not in player.completed_milestones and current_val >= ms['number'])
            )

            if should_notify:
                if ms_name not in player.completed_milestones:
                    player.completed_milestones.append(ms_name)
                ms_title = tr('milestone', ms_name)
                ms_msg = tr('milestone', raw_msg)
                if key == 'save_npc':
                    ms_msg = ms_msg.replace('[NPC_CURR_NUMBER]', str(npc_curr_saved)).replace('[NPC_WORLD_TOTAL]', str(npc_world_total))
                check_tab_txt = tr('ui', "Check your quest tab")
                add_notification(game, ms_title, f"{ms_msg}\n{check_tab_txt}", target_tab='Quests')