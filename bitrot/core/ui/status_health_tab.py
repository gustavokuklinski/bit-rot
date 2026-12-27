# core/ui/status_health_tab.py

import pygame
from core.data.config import *
from core.ui.tooltip import draw_tooltip
from core.entities.item.item_data import ITEM_TEMPLATES
from core.data.localization import tr
from core.ui.helpers.trait_config_loader import TRAIT_DEFINITIONS

class StatusTooltipItem:
    def __init__(self, name, text=None, tooltip_lines=None):
        self.name = name
        self.tooltip_text = text
        self.tooltip_lines = tooltip_lines or []
        self.item_type = None
        self.durability = None
        self.defence = None
        self.load = None
        self.capacity = None
        self.min_damage = None
        self.max_damage = None
        self.ammo_type = None

def _player_has_mobile(player):
    def search_inv(inventory):
        if not inventory: return False
        for item in inventory:
            if item:
                if 'Mobile' in getattr(item, 'name', ''):
                    return True
                if hasattr(item, 'inventory') and search_inv(item.inventory):
                    return True
        return False

    if search_inv(player.inventory): return True
    if search_inv(player.belt): return True
    if search_inv(list(player.clothes.values())): return True
    return False

def draw_health_tab(surface, player, modal, assets, game=None):
    padding = 15
    content_width = modal['rect'].width - (padding * 2)
    start_x = modal['rect'].x + padding
    current_y = modal['rect'].y + 70
    
    mouse_pos = game._get_scaled_mouse_pos() if (game and hasattr(game, '_get_scaled_mouse_pos')) else pygame.mouse.get_pos()
    active_tooltip_item = None

    # --- 1. PLAYER IMAGE ---
    def _get_player_face_surface(p):
        imgs = getattr(p, 'images', None)
        if not imgs or not imgs.get('face'):
            return None
        max_hp = float(getattr(p, 'max_health', 100.0) or 100.0)
        hp = float(getattr(p, 'health', max_hp))
        hp_pct = (hp / max_hp) * 100.0 if max_hp > 0 else 100.0

        if hp_pct <= 10.0:
            for k in ('face_10', 'face_30', 'face_50', 'face_70'):
                if imgs.get(k):
                    return imgs[k]
        elif hp_pct <= 30.0:
            for k in ('face_30', 'face_50', 'face_70'):
                if imgs.get(k):
                    return imgs[k]
        elif hp_pct <= 50.0:
            for k in ('face_50', 'face_70'):
                if imgs.get(k):
                    return imgs[k]
        elif hp_pct <= 70.0:
            if imgs.get('face_70'):
                return imgs['face_70']
        return imgs['face']

    face_base = _get_player_face_surface(player)
    if face_base or player.image:
        scale_factor = 6 
        new_w = TILE_SIZE * scale_factor
        new_h = TILE_SIZE * scale_factor

        hidden_slots = set()
        for slot in player.clothes_slots:
            item = player.clothes.get(slot)
            if item:
                template = ITEM_TEMPLATES.get(item.name) or ITEM_TEMPLATES.get(tr('item', item.name))
                if template and 'properties' in template and 'hide_cloth' in template['properties']:
                    hidden_slots.update(str(s).strip().lower() for s in template['properties']['hide_cloth'])
        hidden_slots.discard('hair')

        if face_base:
            big_sprite = pygame.Surface((new_w, new_h), pygame.SRCALPHA)
            big_sprite.blit(pygame.transform.scale(face_base, (new_w, new_h)), (0, 0))
            for slot in player.clothes_slots:
                if str(slot).lower() in hidden_slots: continue
                item = player.clothes.get(slot)
                face_img = getattr(item, 'face_image', None) if item else None
                if item and face_img:
                    if getattr(item, 'item_type', '') in ('container', 'container_disposable', 'artifact', 'charm'): continue
                    scaled_face = face_img if face_img.get_size() == (new_w, new_h) else pygame.transform.scale(face_img, (new_w, new_h))
                    big_sprite.blit(scaled_face, (0, 0))
        else:
            char_surface = pygame.Surface((TILE_SIZE, TILE_SIZE), pygame.SRCALPHA)
            char_surface.blit(player.image, (0, 0))
            for slot in player.clothes_slots:
                if str(slot).lower() in hidden_slots: continue
                item = player.clothes.get(slot)
                if item and item.image:
                    if getattr(item, 'item_type', '') in ('container', 'container_disposable', 'artifact', 'charm'): continue
                    char_surface.blit(item.image, (0, 0))
            big_sprite = pygame.transform.scale(char_surface, (new_w, new_h))
        
        sprite_x = start_x + (content_width - new_w) // 2
        surface.blit(big_sprite, (sprite_x, current_y))
        current_y += new_h + 10

    # --- 2. PLAYER NAME & TRAITS (Below image, above health status) ---
    traits_label = tr('ui', "Traits")
    traits_text_w = font_12.size(traits_label)[0]
    traits_box_w = traits_text_w + 10
    pair_gap = 8
    max_name_w = max(40, content_width - traits_box_w - pair_gap)

    disp_name = str(player.name)
    if font_12.size(disp_name)[0] > max_name_w:
        while len(disp_name) > 3 and font_12.size(disp_name + "..")[0] > max_name_w:
            disp_name = disp_name[:-1]
        disp_name += ".."

    name_surf = font_12.render(disp_name, False, WHITE)
    total_row_w = name_surf.get_width() + pair_gap + traits_box_w
    row_x = modal['rect'].x + (modal['rect'].width - total_row_w) // 2
    row_h = max(name_surf.get_height() + 4, 18)

    surface.blit(name_surf, (row_x, current_y + (row_h - name_surf.get_height()) // 2))

    traits_rect = pygame.Rect(row_x + name_surf.get_width() + pair_gap, current_y, traits_box_w, row_h)
    is_traits_hovered = traits_rect.collidepoint(mouse_pos)
    pygame.draw.rect(surface, GRAY_50 if is_traits_hovered else GRAY_35, traits_rect, border_radius=3)
    pygame.draw.rect(surface, YELLOW if is_traits_hovered else GRAY_60, traits_rect, 1, border_radius=3)

    traits_surf = font_12.render(traits_label, False, YELLOW if is_traits_hovered else LIGHT_GRAY)
    surface.blit(traits_surf, traits_surf.get_rect(center=traits_rect.center))

    if is_traits_hovered:
        player_traits = list(getattr(player, 'traits', []))
        trait_lines = []
        if not player_traits:
            trait_lines.append((tr('ui', "None"), GRAY))
        else:
            for t_id in player_traits:
                t_def = TRAIT_DEFINITIONS.get(t_id, {})
                base_name = t_def.get('name', str(t_id).capitalize())
                t_name = tr('trait', base_name)
                cost = t_def.get('cost', 0)
                if t_def.get('is_profession', False):
                    t_col = GOLD
                    prefix = "• "
                elif cost > 0:
                    t_col = PASTEL_GREEN
                    prefix = "+ "
                elif cost < 0:
                    t_col = SALMON_RED
                    prefix = "- "
                else:
                    t_col = WHITE
                    prefix = "• "
                trait_lines.append([(f"{prefix}{t_name}", t_col)])
        active_tooltip_item = StatusTooltipItem(tr('ui', "Traits"), tooltip_lines=trait_lines)

    current_y += row_h + 10

    # --- 3. PLAYER STATS ---
    stat_icons = {}
    icon_files = {
        "HP": SPRITE_PATH + "ui/hp.png", 
        "STM": SPRITE_PATH + "ui/stamina.png",
        "WTR": SPRITE_PATH + "ui/water.png", 
        "FOD": SPRITE_PATH + "ui/food.png", 
        "DEF": SPRITE_PATH + "ui/defence.png"
    }
    stat_names = { 
        "HP": "Health", 
        "STM": "Stamina", 
        "WTR": "Water",
        "FOD": "Food", 
        "DEF": "Defence" 
    }

    for k, path in icon_files.items():
        try:
            img = pygame.image.load(path).convert_alpha()
            stat_icons[k] = pygame.transform.scale(img, (24, 24))
        except: stat_icons[k] = None

    stats = [
        ("HP", player.health, player.max_health, GRAY),
        ("STM", player.stamina, player.max_stamina, GRAY),
        ("FOD", player.food, 100, GRAY),
        ("WTR", player.water, 100, GRAY),
        ("DEF", player.get_total_defence(), 100, GRAY)
    ]
    
    for i, (name, value, max_value, color) in enumerate(stats):
        y_pos = current_y + i * 27
        icon = stat_icons.get(name)
        if icon:
            surface.blit(icon, (start_x, y_pos - 4))
            label_x = start_x + 30
        else:
            text = font_12.render(f"{name}:", False, WHITE)
            surface.blit(text, (start_x, y_pos))
            label_x = start_x + 40
            
        bar_x = label_x + 5
        ratio = value / max_value if max_value > 0 else 0
        draw_color = color
            
        max_bar_width = int(content_width - (bar_x - start_x))
        bar_width = int(max_bar_width * min(1.0, ratio))
        
        bar_rect = pygame.Rect(bar_x, y_pos + 2, bar_width, 10)
        border_rect = pygame.Rect(bar_x, y_pos + 2, max_bar_width, 10)
        
        pygame.draw.rect(surface, draw_color, bar_rect)
        pygame.draw.rect(surface, WHITE, border_rect, 1)

        if border_rect.collidepoint(mouse_pos):
            translated_name = tr('tooltip', stat_names.get(name, name))
            val_str = f"{int(value)}%"
            active_tooltip_item = StatusTooltipItem(f"{translated_name}: {val_str}")
            
    current_y += len(stats) * 27 + 20

    # --- 4. OTHER INFO ---
    if game:
        player_has_mobile = _player_has_mobile(player)
        
        current_hour = game.world_time.current_hour
        mins = int((game.world_time.game_time_ms % (game.world_time.day_length_ms / 24)) / (game.world_time.day_length_ms / 24 / 60))
        mins = (mins // 10) * 10 
        time_ratio = (current_hour * 60 + mins) / 1440.0
        
        
        
        weather_state = getattr(game.world_time, 'weather', 'CLEAR')

        if player_has_mobile:
            time_str = f"{current_hour:02d}:{mins:02d}"
            time_color = WHITE
            timer_ms = getattr(game.world_time, 'weather_timer', 0)
            game_ms_per_minute = game.world_time.day_length_ms / (24 * 60)
            total_game_mins_left = int(timer_ms / game_ms_per_minute) if game_ms_per_minute > 0 else 0
            w_hours = total_game_mins_left // 60

            if weather_state == 'RAIN':
                weather_label = tr('ui', "Rain")
                weather_color = LIGHT_SKY_BLUE
            elif weather_state == 'FOG':
                weather_label = tr('ui', "Fog")
                weather_color = FOG_BLUE
            elif weather_state == 'RAIN_FOG':
                weather_label =  tr('ui', "Rain/Fog")
                weather_color = RAIN_FOG_BLUE
            else:
                weather_label = tr('ui', "Clear")
                weather_color = AMBER_ORANGE if w_hours <= 2 else WHITE
        else:
            time_str = tr('ui', "No Signal")
            time_color = MUTED_RED
            weather_label = tr('ui', "Offline")
            weather_color = GRAY_120

        world_state = getattr(game.world_time, 'state', 'DAY')
        weather_icon = SPRITE_PATH + "ui/night.png" if world_state in ['NIGHT', 'TRANSITION_TO_NIGHT'] else SPRITE_PATH + "ui/day.png"
        day_night_str = tr('ui', "Darkness") if world_state in ['NIGHT', 'TRANSITION_TO_NIGHT'] else tr('ui', "Daylight")

        combined_lines = [
            (SPRITE_PATH + "ui/clock.png", tr('ui', "Time"), f"{time_str}", time_color, time_ratio),
            (weather_icon, "", f"{day_night_str} - {weather_label}", weather_color, None),
        ]
        status_title = font_12.render(tr('ui', "World Info"), False, WHITE)
        surface.blit(status_title, (start_x, current_y - 16))
        
        text_y = current_y + 3
        tooltip_texts = ["Current time cycle", "Time of day and rain"]
        panel_width = content_width - 10
        
        for idx, (icon_path, label, val, val_color, bar_ratio) in enumerate(combined_lines):
            row_rect = pygame.Rect(start_x, text_y, panel_width, 24)
            if row_rect.collidepoint(mouse_pos):
                active_tooltip_item = StatusTooltipItem(tr('tooltip', tooltip_texts[idx]))

            if icon_path:
                try:
                    img = pygame.image.load(icon_path).convert_alpha()
                    img = pygame.transform.scale(img, (18, 18))
                    surface.blit(img, (start_x, text_y))
                except: pass
            
            current_x = start_x + 25 
            if label:
                lbl_surf = font_12.render(f"{label}: ", False, GRAY_160)
                surface.blit(lbl_surf, (current_x, text_y))
                current_x += lbl_surf.get_width()
                
            val_surf = font_12.render(val, False, val_color)
            surface.blit(val_surf, (current_x, text_y ))
            text_y += 24
            
            if bar_ratio is not None:
                bar_x = start_x + 25
                max_bar_width = panel_width - 25
                bar_width = int(max_bar_width * bar_ratio)
                pygame.draw.rect(surface, GRAY, pygame.Rect(bar_x, text_y + 2, bar_width, 10))
                pygame.draw.rect(surface, WHITE, pygame.Rect(bar_x, text_y + 2, max_bar_width, 10), 1)
                text_y += 18
            else:
                text_y += 6

    if active_tooltip_item:
        draw_tooltip(surface, active_tooltip_item, (mouse_pos[0], mouse_pos[1]))