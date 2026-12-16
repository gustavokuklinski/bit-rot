# In core/ui/mobile_modal.py:
import pygame
from core.data.config import *
from core.ui.modals import BaseModal
from core.ui.tabs import Tabs
from core.ui.mobile_clock_tab import draw_clock_tab
from core.ui.mobile_map_tab import draw_map_tab
from core.ui.mobile_apps_tab import draw_apps_tab
from core.ui.mobile_radio_tab import draw_radio_tab
from core.ui.mobile_lan_tab import draw_lan_tab

def draw_mobile_modal(surface, game, modal, assets):
    try:
        day_progress = game.world_time.game_time_ms / game.world_time.day_length_ms
        total_minutes_in_day = int(day_progress * 24 * 60)
        hour = (total_minutes_in_day // 60) % 24
        raw_minute = total_minutes_in_day % 60
        minute = raw_minute - (raw_minute % 10)
        time_str = f"{hour:02d}:{minute:02d}"
    except:
        time_str = "00:00"

    title = f"Mobile {time_str}"

    tabs_data = [
        {'label': 'Clock', 'icon_path': SPRITE_PATH + 'ui/clock.png'},
        {'label': 'Map', 'icon_path':  SPRITE_PATH + 'ui/map.png'},
        {'label': 'Apps', 'icon_path':  SPRITE_PATH + 'ui/sd_card.png'},
        {'label': 'Radio', 'icon_path': SPRITE_PATH + 'ui/radio.png'},
        {'label': 'Lan', 'icon_path': SPRITE_PATH + 'ui/lan_radio.png'},
    ]
    modal['tabs_data'] = tabs_data

    mobile_item = modal.get('item')
    if not mobile_item and getattr(game, 'player', None):
        from core.entities.item.item_helpers import get_player_mobile
        mobile_item = get_player_mobile(game.player)
        modal['item'] = mobile_item

    if mobile_item:
        if not hasattr(mobile_item, 'app_slots') or mobile_item.app_slots is None:
            mobile_item.app_slots = [None] * 5
        while len(mobile_item.app_slots) < 5:
            mobile_item.app_slots.append(None)
        game.app_state = {'slots': mobile_item.app_slots}
        if hasattr(mobile_item, 'mobile_active_tab') and mobile_item.mobile_active_tab in {t['label'] for t in tabs_data} and 'active_tab' not in modal:
            modal['active_tab'] = mobile_item.mobile_active_tab

    if 'active_tab' not in modal or modal['active_tab'] not in {t['label'] for t in tabs_data}:
        modal['active_tab'] = 'Clock'

    if mobile_item:
        mobile_item.mobile_active_tab = modal['active_tab']

    base_modal = BaseModal(surface, modal, assets, title)
    base_modal.draw_base()
    close_button = base_modal.get_buttons()

    mouse_pos = game._get_scaled_mouse_pos() if hasattr(game, '_get_scaled_mouse_pos') else pygame.mouse.get_pos()
    tabs = Tabs(surface, modal, tabs_data, assets)
    tabs.draw(game, mouse_pos)

    if modal['active_tab'] == 'Clock':
        draw_clock_tab(surface, game, modal, assets)
    elif modal['active_tab'] == 'Map':
        draw_map_tab(surface, game, modal, assets)
    elif modal['active_tab'] == 'Apps':
        draw_apps_tab(surface, game, modal, assets)
    elif modal['active_tab'] == 'Radio':
        draw_radio_tab(surface, game, modal, assets)
    elif modal['active_tab'] == 'Lan':
        draw_lan_tab(surface, game, modal, assets)

    return [close_button]