# core/ui/mobile_apps_tab.py
import pygame
from core.data.config import *
from core.ui.tooltip import draw_tooltip
from core.data.localization import tr

APP_MODULE_NAMES = {
    'show_hostile_npc': ('Military Registry', ORANGE),
    'show_friendly_npc': ('Civilians Registry', ORANGE),
    'show_zombies': ('Vaccine Registry', RED),
    'show_animals': ('Next Petrol Fauna', YELLOW),
    'show_vehicles': ('Vehicle Registry', BLUE),
    'personal_data': ('Bio-Status Tracker', WHITE),
    'open_container_instant': ('Expanded Bright', CYAN),
    'welding_ght_49': ('Welding GHT-49', ORANGE),
    'gps_l1': ('GPS Map L1', LIGHT_GREEN),
    'gps_l2': ('GPS Map L2', LIGHT_GREEN),
    'gps_l3': ('GPS Map L3', LIGHT_GREEN)
}

def get_card_map_value(item):
    if not item: 
        return None
    val = getattr(item, 'map_value', None)
    if not val and hasattr(item, 'properties') and isinstance(item.properties, dict):
        val = item.properties.get('map', {}).get('value')
    return val.strip().lower() if val else None

def draw_apps_tab(surface, game, modal, assets):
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
        slots = mobile_item.app_slots
    else:
        slots = [None] * 5

    game.app_state = {'slots': slots}
    state = game.app_state

    y_offset = modal['rect'].y + 75
    center_x = modal['rect'].centerx

    mouse_pos = getattr(game, 'scaled_mouse_pos', pygame.mouse.get_pos())

    # Check top modal
    is_top_modal = True
    for m in reversed(game.modals):
        if m['rect'].collidepoint(mouse_pos):
            if m.get('id') != modal.get('id'):
                is_top_modal = False
            break

    modal['app_slot_rects'] = []
    hovered_item = None

    # Title
    title_surf = font_12.render("Installed Apps (5 Slots)", False, WHITE)
    surface.blit(title_surf, title_surf.get_rect(center=(center_x, y_offset)))
    y_offset += 20

    # 5 SD Card Slots
    slot_size = 40
    gap = 6
    total_width = (slot_size * 5) + (gap * 4)
    start_x = center_x - (total_width // 2)

    for i in range(5):
        slot_rect = pygame.Rect(start_x + i * (slot_size + gap), y_offset, slot_size, slot_size)
        modal['app_slot_rects'].append({'rect': slot_rect, 'index': i})

        # Constant background color
        pygame.draw.rect(surface, GRAY_40, slot_rect, 0, 3)
        # Default idle border
        pygame.draw.rect(surface, GRAY_60, slot_rect, 1, 3)

        item = state['slots'][i]
        if item:
            if getattr(item, 'image', None):
                surface.blit(pygame.transform.scale(item.image, (slot_size - 8, slot_size - 8)), slot_rect.move(4, 4))
            else:
                text_surf = font_12.render("SD", False, YELLOW)
                surface.blit(text_surf, text_surf.get_rect(center=slot_rect.center))

            if slot_rect.collidepoint(mouse_pos) and is_top_modal:
                hovered_item = item

    y_offset += slot_size + 10

    # Active Modules Dashboard
    panel_rect = pygame.Rect(start_x, y_offset, total_width, 80)
    pygame.draw.rect(surface, GRAY_25, panel_rect, border_radius=4)
    pygame.draw.rect(surface, GRAY_60, panel_rect, 1, border_radius=4)

    list_y = y_offset + 6
    heading = font_14.render("Active Modules:", False, LIGHT_GRAY)
    surface.blit(heading, (start_x + 8, list_y))
    list_y += 14

    active_count = 0
    for item in state['slots']:
        if not item: 
            continue
        map_val = get_card_map_value(item)
        if map_val and map_val in APP_MODULE_NAMES:
            label, color = APP_MODULE_NAMES[map_val]
            bullet = font_14.render(f"• {label}", False, color)
            surface.blit(bullet, (start_x + 8, list_y))
            list_y += 11 
            active_count += 1

    if active_count == 0:
        for line in ["No SD Cards active.", "Drag SD Cards into slots", "above to activate apps."]:
            surface.blit(font_14.render(line, False, GRAY), (start_x + 8, list_y))
            list_y += 12

    if hovered_item and not getattr(game, 'is_dragging', False):
        draw_tooltip(surface, hovered_item, mouse_pos)

    return []