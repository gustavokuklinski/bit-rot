# core/ui/npc_dialog_modal.py

import pygame
from core.data.config import *
from core.ui.modals import BaseModal, draw_scrollbar
from core.data.localization import tr
from core.ui.tabs import Tabs
from core.ui.npc_special_dialogs_tab import draw_special_dialogs_tab
from core.ui.npc_trade_tab import draw_trade_tab

COL_1_WIDTH = 180  
PADDING = 20

def get_wrapped_lines(text, font_12, max_width):
    words = str(text).split(' ')
    lines = []
    current_line = []
    
    for word in words:
        current_line.append(word)
        test_surf = font_12.render(' '.join(current_line), True, WHITE)
        if test_surf.get_width() > max_width:
            if len(current_line) > 1: 
                current_line.pop()
                lines.append(' '.join(current_line))
                current_line = [word]
                
    if current_line:
        lines.append(' '.join(current_line))
    return lines

def get_npc_dialog_option_rect(modal_pos, index, dialogs, scroll_offset_y=0):
    x, y = modal_pos
    start_x = x + COL_1_WIDTH + PADDING
    start_y = y + 80 - scroll_offset_y  
    option_width = NPC_DIALOG_MODAL_WIDTH - COL_1_WIDTH - PADDING - 20
    
    extra_y = 0
    last_node = None
    if dialogs:
        for j in range(index + 1):
            node_id = dialogs[j].get('node_id')
            if node_id != last_node:
                extra_y += 25  
                last_node = node_id
            
            if j < index:
                q_text = f"- {dialogs[j]['q']}"
                lines = get_wrapped_lines(q_text, font_12, option_width - 20)
                extra_y += max(30, len(lines) * 20 + 10)
                
    current_q_text = f"- {dialogs[index]['q']}"
    current_lines = get_wrapped_lines(current_q_text, font_12, option_width - 20)
    current_height = max(30, len(current_lines) * 20 + 10)
                
    return pygame.Rect(start_x, start_y + extra_y, option_width, current_height)

def draw_tabs(surface, font_12, x, y, tabs, active_index, total_width, mouse_pos=None):
    """A standalone tab drawing function with hover highlights."""
    tab_rects = []
    tab_width = total_width // len(tabs)
    tab_height = 30
    
    for i, tab_name in enumerate(tabs):
        rect = pygame.Rect(x + (i * tab_width), y, tab_width, tab_height)
        is_hover = rect.collidepoint(mouse_pos) if mouse_pos else False
        if i == active_index:
            color = GRAY_60
        elif is_hover:
            color = GRAY_55
        else:
            color = DARK_GRAY

        pygame.draw.rect(surface, color, rect)
        pygame.draw.rect(surface, YELLOW if (is_hover and i != active_index) else WHITE, rect, 1)
        text_surf = font_12.render(tab_name, True, YELLOW if is_hover else WHITE)
        text_rect = text_surf.get_rect(center=rect.center)
        surface.blit(text_surf, text_rect)
        tab_rects.append(rect)
        
    return tab_rects

def draw_npc_dialog_modal(surface, modal, game):
    title_str = f"{tr('dialog', 'Talking to:')} {modal['npc'].name}"
    base = BaseModal(surface, modal, game.assets, title_str)
    base.draw_base()
    
    close_button = base.get_buttons()

    x, y = modal['position']
    width, height = modal['rect'].size
    npc = modal['npc']
    
    scale_factor = 10
    if hasattr(npc, 'image') and npc.image:
        portrait_size = (npc.image.get_width() * scale_factor, npc.image.get_height() * scale_factor)
        portrait_surf = pygame.Surface(npc.image.get_size(), pygame.SRCALPHA)
        portrait_surf.blit(npc.image, (0, 0))
        
        if hasattr(npc, 'clothes') and npc.clothes:
            clothes_iter = npc.clothes.values() if isinstance(npc.clothes, dict) else npc.clothes
            for item in clothes_iter:
                if item and hasattr(item, 'image') and item.image:
                    portrait_surf.blit(item.image, (0, 0))
        
        scaled_portrait = pygame.transform.scale(portrait_surf, portrait_size)
        portrait_x = x + (COL_1_WIDTH - portrait_size[0])  
        portrait_y = y + 50
        surface.blit(scaled_portrait, (portrait_x, portrait_y))
        pygame.draw.rect(surface, WHITE, (portrait_x, portrait_y, portrait_size[0], portrait_size[1]), 1)
    
    stats_start_y = y + (23 * scale_factor)
    line_height = 20
    stats_x = x + 20
    
    stats = [
        f"{tr('dialog', 'Name:')} {npc.name}"
    ]
    
    for i, stat in enumerate(stats):
        stat_surf = font_12.render(stat, True, WHITE)
        surface.blit(stat_surf, (stats_x, stats_start_y + (i * line_height)))

    # --- RESCUE BUTTON (Below HP) ---
    rescue_y = stats_start_y + (len(stats) * line_height) + 8
    rescue_w, rescue_h = 140, 26
    rescue_rect = pygame.Rect(stats_x, rescue_y, rescue_w, rescue_h)
    modal['rescue_button_rect'] = rescue_rect
    # Properly scaled mouse coordinates
    mouse_pos = game._get_scaled_mouse_pos() if hasattr(game, '_get_scaled_mouse_pos') else pygame.mouse.get_pos()

    is_rescued_lobby = getattr(npc, 'is_at_lobby', False) or getattr(npc, 'saved', False)
    is_rescued_port = getattr(npc, 'is_at_port', False)
    is_static = getattr(npc, 'is_static', False)

    is_rescue_hover = rescue_rect.collidepoint(mouse_pos)

    if is_rescued_lobby:
        btn_bg = DARK_MOSS_GREEN
        btn_border = GREEN
        btn_text = tr('ui', "Safe in Lobby")
        text_col = GREEN
    elif is_rescued_port:
        btn_bg = DARK_OLIVE_GOLD if is_rescue_hover else DARK_OLIVE
        btn_border = YELLOW if is_rescue_hover else OLIVE_GOLD
        btn_text = tr('ui', "Rescue to Lobby")
        text_col = YELLOW
    elif not is_static:
        btn_bg = DARK_GRAY
        btn_border = GRAY_60
        btn_text = tr('ui', "Cannot Rescue")
        text_col = GRAY_110
    else:
        btn_bg = GRAY_60 if is_rescue_hover else GRAY_40
        btn_border = YELLOW if is_rescue_hover else WHITE
        btn_text = tr('ui', "Save")
        text_col = YELLOW if is_rescue_hover else WHITE

    pygame.draw.rect(surface, btn_bg, rescue_rect, border_radius=4)
    pygame.draw.rect(surface, btn_border, rescue_rect, 1, border_radius=4)

    r_surf = font_12.render(btn_text, False, text_col)
    surface.blit(r_surf, r_surf.get_rect(center=rescue_rect.center))

    col2_x = x + COL_1_WIDTH + PADDING
    text_area_width = width - COL_1_WIDTH - PADDING - 20
    
    active_tab = modal.get('active_tab_index', 0)
    
    
    
    tabs = [tr('dialog', 'Current Dialog'), tr('dialog', 'Special Dialogs'), tr('dialog', 'Trade')]
    tab_rects = draw_tabs(surface, font_12, col2_x, y + 40, tabs, active_tab, text_area_width, mouse_pos=mouse_pos)
    modal['tab_rects'] = tab_rects
    
    content_y = tab_rects[0].bottom + 15
    dialogs = modal.get('dialogs', [])

    # Ensure NPC trade stock regenerates as Default whenever dialog opens
    if not modal.get('_trade_initialized', False):
        modal['_trade_initialized'] = True
        modal['trade_selected_type'] = 'Default'
        modal['trade_selected_index'] = -1
        modal['trade_type_dd_open'] = False
        modal['trade_message'] = ""
        npc.trade_stock_generated = False

    if active_tab == 0:
        active_index = modal.get('active_dialog_index', -1)
        
        if active_index >= len(dialogs):
            active_index = -1
            modal['active_dialog_index'] = -1
            
        viewport_height = height - (content_y - y) - PADDING
            
        if active_index == -1:
            opt_width = text_area_width - 20
            cache_key = f"dialog_list_{id(dialogs)}_{opt_width}"
            
            if modal.get('dialog_list_cache_key') != cache_key:
                total_height = 0
                layout_data = []
                last_node = None
                
                for option in dialogs:
                    node_id = option.get('node_id')
                    extra_y = 0
                    if node_id != last_node:
                        extra_y = 25
                        last_node = node_id
                        
                    q_text_str = f"- {option['q']}"
                    lines = get_wrapped_lines(q_text_str, font_12, opt_width)
                    current_height = max(30, len(lines) * 20 + 10)
                    
                    layout_data.append({
                        'y_offset': total_height + extra_y,
                        'height': current_height,
                        'lines': lines,
                        'node_id': node_id,
                        'is_new_node': extra_y > 0
                    })
                    total_height += extra_y + current_height
                    
                modal['dialog_list_cache_key'] = cache_key
                modal['dialog_list_layout'] = layout_data
                modal['dialog_total_height'] = total_height

            total_height = modal['dialog_total_height']
            layout_data = modal['dialog_list_layout']
            
            max_scroll = max(0, total_height - viewport_height)
            modal['max_scroll_offset'] = max_scroll

            mouse_pressed = pygame.mouse.get_pressed()[0]
            if not mouse_pressed:
                modal['is_dragging_scrollbar'] = False

            if modal.get('is_dragging_scrollbar') and max_scroll > 0:
                handle_h = max(20, (viewport_height / total_height) * viewport_height)
                rel_y = mouse_pos[1] - content_y - (handle_h / 2)
                pct = max(0.0, min(1.0, rel_y / (viewport_height - handle_h)))
                modal['scroll_offset_y'] = pct * max_scroll

            scroll_offset_y = max(0, min(modal.get('scroll_offset_y', 0), max_scroll))
            modal['scroll_offset_y'] = scroll_offset_y

            clip_rect = pygame.Rect(col2_x, content_y, text_area_width + 15, viewport_height)
            modal['content_rect'] = clip_rect
            modal['dialog_option_rects'] = []

            original_clip = surface.get_clip()
            surface.set_clip(clip_rect)

            for i, option in enumerate(dialogs):
                lay = layout_data[i]
                start_x = x + COL_1_WIDTH + PADDING
                # Align start_y with content_y to prevent clipping
                start_y = content_y - scroll_offset_y + lay['y_offset']
                rect = pygame.Rect(start_x, start_y, opt_width, lay['height'])
                
                # Cache clickable bounds
                if clip_rect.colliderect(rect):
                    modal['dialog_option_rects'].append({
                        'index': i,
                        'rect': rect,
                        'option': option
                    })

                if lay['is_new_node']:
                    title_map = {
                        'greeting': 'Greeting', 
                        'tips': 'Tips',
                        'lore_branch': 'Gossip',
                        'quest_branch': 'Quest'
                    }
                    node_key = str(lay['node_id'])
                    if node_key.startswith("Quest:"):
                        quest_raw = node_key[6:].strip()
                        raw_title = f"{tr('dialog', 'Quest')}: {tr('quest', quest_raw)}"
                    elif node_key.startswith("Unexpected:"):
                        raw_title = tr('quest', node_key)
                    else:
                        raw_title = title_map.get(node_key, node_key.replace('_', ' ').title())
                    title_surf = font_12.render(tr('dialog', raw_title), True, GRAY_170)
                    surface.blit(title_surf, (col2_x, rect.y - 20))
                    
                is_hovered = rect.collidepoint(mouse_pos) and clip_rect.collidepoint(mouse_pos)
                color = YELLOW if is_hovered else WHITE
                
                for line_idx, line in enumerate(lay['lines']):
                    q_line_surf = font_12.render(line, True, color)
                    surface.blit(q_line_surf, (rect.x + 10, rect.y + 5 + (line_idx * 20)))

            surface.set_clip(original_clip)
            
            bar_rect = pygame.Rect(col2_x + text_area_width + 2, content_y, 8, viewport_height)
            draw_scrollbar(surface, modal, bar_rect, viewport_height, total_height, scroll_offset_y)
                
        else:
            selected_opt = dialogs[active_index]
            
            cache_key = f"dialog_active_{id(selected_opt)}_{text_area_width}"
            if modal.get('dialog_active_cache_key') != cache_key:
                q_text_str = f"{tr('dialog', 'You:')} {selected_opt['q']}"
                q_lines = get_wrapped_lines(q_text_str, font_12, text_area_width)
                
                a_text_str = f"{npc.name}: {selected_opt['a']}"
                a_lines = get_wrapped_lines(a_text_str, font_12, text_area_width)
                
                total_height = (len(q_lines) * 20) + 10 + (len(a_lines) * 20) + 40
                
                modal['dialog_active_cache_key'] = cache_key
                modal['dialog_active_q_lines'] = q_lines
                modal['dialog_active_a_lines'] = a_lines
                modal['dialog_active_total_height'] = total_height

            q_lines = modal['dialog_active_q_lines']
            a_lines = modal['dialog_active_a_lines']
            total_height = modal['dialog_active_total_height']
            
            max_scroll = max(0, total_height - viewport_height)
            modal['max_scroll_offset'] = max_scroll
            
            mouse_pressed = pygame.mouse.get_pressed()[0]
            if not mouse_pressed:
                modal['is_dragging_scrollbar'] = False

            if modal.get('is_dragging_scrollbar') and max_scroll > 0:
                handle_h = max(20, (viewport_height / total_height) * viewport_height)
                rel_y = mouse_pos[1] - content_y - (handle_h / 2)
                pct = max(0.0, min(1.0, rel_y / (viewport_height - handle_h)))
                modal['scroll_offset_y'] = pct * max_scroll

            scroll_offset_y = max(0, min(modal.get('scroll_offset_y', 0), max_scroll))
            modal['scroll_offset_y'] = scroll_offset_y
            
            clip_rect = pygame.Rect(col2_x, content_y, text_area_width + 15, viewport_height)
            modal['content_rect'] = clip_rect
            original_clip = surface.get_clip()
            surface.set_clip(clip_rect)
            
            draw_y = content_y - scroll_offset_y
            
            for i, line in enumerate(q_lines):
                line_surf = font_12.render(line, True, GRAY)
                surface.blit(line_surf, (col2_x, draw_y + (i * 20)))
            
            start_text_y = draw_y + (len(q_lines) * 20) + 10
            for i, line in enumerate(a_lines):
                line_surf = font_12.render(line, True, WHITE)
                surface.blit(line_surf, (col2_x, start_text_y + (i * 20)))
                
            back_hint = font_12.render(tr('dialog', "[Click anywhere to go back]"), True, YELLOW)
            hint_y = start_text_y + (len(a_lines) * 20) + 20
            surface.blit(back_hint, (col2_x, hint_y))
            
            surface.set_clip(original_clip)
            
            bar_rect = pygame.Rect(col2_x + text_area_width + 2, content_y, 8, viewport_height)
            draw_scrollbar(surface, modal, bar_rect, viewport_height, total_height, scroll_offset_y)

    elif active_tab == 1:
        draw_special_dialogs_tab(surface, modal, game, col2_x, content_y, text_area_width, height - (content_y - y) - PADDING)
        
    elif active_tab == 2:
        draw_trade_tab(surface, modal, game, col2_x, content_y, text_area_width, height - (content_y - y) - PADDING)

    # --- Play sound on HOVER instead of on click ---
    hovered_elem_id = None

    # 1. Hover on tabs
    for i, tab_rect in enumerate(modal.get('tab_rects', [])):
        if tab_rect.collidepoint(mouse_pos):
            hovered_elem_id = f"tab_{i}"
            break

    # 2. Hover on dialogue options
    if hovered_elem_id is None and active_tab == 0 and modal.get('active_dialog_index', -1) == -1:
        clip_r = modal.get('content_rect')
        for opt_data in modal.get('dialog_option_rects', []):
            if opt_data['rect'].collidepoint(mouse_pos):
                if not clip_r or clip_r.collidepoint(mouse_pos):
                    hovered_elem_id = f"opt_{opt_data['index']}"
                    break

    # 3. Hover on trade items
    if hovered_elem_id is None and active_tab == 2:
        clip_r = modal.get('content_rect')
        for slot_info in modal.get('trade_slot_rects', []):
            if slot_info['rect'].collidepoint(mouse_pos):
                if not clip_r or clip_r.collidepoint(mouse_pos):
                    hovered_elem_id = f"trade_{slot_info['index']}"
                    break

    # Trigger hover audio when entering a new element
    if hovered_elem_id is not None and hovered_elem_id != modal.get('_last_hovered_dialog_id'):
        if hasattr(game, 'sound_manager'):
            game.sound_manager.play_ui_hover()
    modal['_last_hovered_dialog_id'] = hovered_elem_id

    return close_button