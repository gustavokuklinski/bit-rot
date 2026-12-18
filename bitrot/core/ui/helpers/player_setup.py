# core/ui/helpers/player_setup.py

import pygame
import json
import os
import random
from datetime import datetime
from faker import Faker
from types import SimpleNamespace

from core.data.config import *
import core.data.config
import core.data.player_json_parser  # Points to the updated parser
from core.entities.item.item import Item, ITEM_TEMPLATES
from core.entities.zombie.zombie import Zombie
from core.ui.tooltip import draw_tooltip
from core.entities.item.item_factory import get_tinted_sprite
from core.ui.helpers.trait_config_loader import _load_config_presets, save_config_json, load_config_data, TRAIT_DEFINITIONS
from core.ui.helpers.world import _draw_world_screen, handle_world_events
from core.data.localization import tr
from core.ui.modals import draw_scrollbar
from core.data.progression_loader import PROGRESSION_CONFIG
from core.ui.helpers.select_world import draw_select_world_screen, handle_select_world_events
from core.ui.helpers.select_character import draw_select_character_screen, handle_select_character_events
from core.systems.save_manager import delete_pending_world_save
from core.systems.mod_manager import mod_manager

fake = Faker()
_stat_icons_cache = {}

STARTING_POINTS = 6

VALID_COLOR_ITEMS = {
    'hair': ['Bald','Mowalk','Cut','Crew','Long'],
    'arms': ['Jacket'],
    'body': ['Tshirt', 'TShirt'],
    'feet': ['Sneakers'],
    'legs': ['Pants']
}
 
def _load_stat_icons():
    if _stat_icons_cache: 
        return
    
    scale = UI_SCALE
    icon_size = (int(20 * scale), int(20 * scale)) 
    icon_files = {
        "health": SPRITE_PATH + "ui/hp.png",
        "stamina": SPRITE_PATH + "ui/stamina.png",
        "water": SPRITE_PATH + "ui/water.png",
        "food": SPRITE_PATH + "ui/food.png",
        "anxiety": SPRITE_PATH + "ui/axiety.png", 
        "drugs": SPRITE_PATH + "ui/drugs.png", 
        "infection": SPRITE_PATH + "ui/infection.png",
        "defence": SPRITE_PATH + "ui/defence.png",
        "strength": SPRITE_PATH + "ui/strength.png",
        "fitness": SPRITE_PATH + "ui/fitness.png",
        "melee": SPRITE_PATH + "ui/melee.png",
        "maintenance": SPRITE_PATH + "ui/maintenance.png",
        "ranged": SPRITE_PATH + "ui/range.png",
        "lucky": SPRITE_PATH + "ui/lucky.png",
        "agility": SPRITE_PATH + "ui/agility.png",
        "intelligence": SPRITE_PATH + "ui/intelligence.png",
        "fishing": SPRITE_PATH + "ui/fishing.png",
        "cooking": SPRITE_PATH + "ui/cooking.png",
        "mechanics": SPRITE_PATH + "ui/mechanics.png",
        "weld": SPRITE_PATH + "ui/weld.png",
        "farming": SPRITE_PATH + "ui/farming.png",
        "builder": SPRITE_PATH + "ui/builder.png",
    }
    
    for key, path in icon_files.items():
        img = pygame.image.load(path).convert_alpha()
        _stat_icons_cache[key] = pygame.transform.scale(img, icon_size)


def _draw_player_build_screen(game, state, mouse_pos):
    
    clickable_rects = {
        "add_trait": [], 
        "remove_trait": [],
        "start_button": None,
        "gear_cycle_buttons": {}, 
        "slot_color_buttons": {}, 
        "name_input": None,
        "save_button": None,
        "delete_button": None,
        "load_dropdown_button": None,
        "load_dropdown_options": [],          
        "random_button": None
    }
    
    scale = UI_SCALE
    def S(val): return int(val * scale)

    header_height = S(30)
    border_radius = S(4)

    _load_stat_icons()
    icon_padding = S(24)

    center_offset_x = (GAME_WIDTH - S(1280)) // 2
    center_offset_y = (GAME_HEIGHT - S(720)) // 2
    
    col1_x = S(170) + center_offset_x
    base_y = S(30) + center_offset_y
    
    col1_width = S(270)
    col2_x = col1_x + col1_width + S(20)
    col2_width = S(225)
    col3_x = col2_x + col2_width + S(20)
    col3_width = S(225)
    col4_x = col3_x + col3_width + S(20)
    col4_width = S(275)

    padding = S(10)
    
    preset_rect = pygame.Rect(col1_x, base_y, col1_width, S(260))

    preset_header_rect = pygame.Rect(preset_rect.x, preset_rect.y, preset_rect.width, header_height)
    preset_body_rect = pygame.Rect(preset_rect.x, preset_rect.y + header_height, preset_rect.width, preset_rect.height - header_height)
    
    pygame.draw.rect(game.game_screen, DARK_GRAY, preset_body_rect, border_bottom_left_radius=border_radius, border_bottom_right_radius=border_radius)
    pygame.draw.rect(game.game_screen, GRAY_60, preset_header_rect, border_top_left_radius=border_radius, border_top_right_radius=border_radius)
    pygame.draw.rect(game.game_screen, WHITE, preset_rect, 1, border_radius=border_radius)
    game.game_screen.blit(font_12.render(tr('ui', "Preset"), False, WHITE), (preset_header_rect.x + S(10), preset_header_rect.y + S(7)))

    game.game_screen.blit(font_12.render(tr('ui', "Player Name:"), False, WHITE), (preset_body_rect.x + padding, preset_body_rect.y + S(10)))
    name_input_rect = pygame.Rect(preset_body_rect.x + padding, preset_body_rect.y + S(35), preset_body_rect.width - padding*2, S(30))
    pygame.draw.rect(game.game_screen, GRAY_50, name_input_rect)
    pygame.draw.rect(game.game_screen, WHITE, name_input_rect, 1)
    
    name_text = state.get('player_name', tr('ui', "Survivor"))
    text_surf = font_12.render(name_text, False, WHITE)
    game.game_screen.blit(text_surf, (name_input_rect.x + S(5), name_input_rect.y + S(5)))
    
    if state.get('name_input_active') and int(pygame.time.get_ticks() / 500) % 2 == 0:
        cursor_x = name_input_rect.x + S(5) + text_surf.get_width()
        pygame.draw.line(game.game_screen, WHITE, (cursor_x, name_input_rect.y + S(5)), (cursor_x, name_input_rect.bottom - S(5)), S(2))
    
    clickable_rects['name_input'] = name_input_rect

    buttons_y = preset_body_rect.y + S(80)
    btn_width = S(77)
    btn_gap = S(10)
    
    total_buttons_width = (btn_width * 3) + (btn_gap * 2)
    start_btn_x = preset_body_rect.x + (preset_body_rect.width - total_buttons_width) // 2
    
    # Save Button
    save_btn_rect = pygame.Rect(start_btn_x, buttons_y, btn_width, S(30))
    is_save_hovered = save_btn_rect.collidepoint(mouse_pos)
    save_col = GRAY_80 if is_save_hovered else GRAY_60
    pygame.draw.rect(game.game_screen, save_col, save_btn_rect, border_radius=4)
    save_text = font_12.render(tr('ui', "Save"), False, WHITE)
    game.game_screen.blit(save_text, save_text.get_rect(center=save_btn_rect.center))
    clickable_rects['save_button'] = save_btn_rect
    
    # Random Button
    random_btn_rect = pygame.Rect(save_btn_rect.right + btn_gap, buttons_y, btn_width, S(30))
    is_rand_hovered = random_btn_rect.collidepoint(mouse_pos)
    rand_col = GRAY_80 if is_rand_hovered else GRAY_60
    pygame.draw.rect(game.game_screen, rand_col, random_btn_rect, border_radius=4)
    random_text = font_12.render(tr('ui', "Random"), False, WHITE)
    game.game_screen.blit(random_text, random_text.get_rect(center=random_btn_rect.center))
    clickable_rects['random_button'] = random_btn_rect

    # Delete Button
    delete_btn_rect = pygame.Rect(random_btn_rect.right + btn_gap, buttons_y, btn_width, S(30))
    is_del_hovered = delete_btn_rect.collidepoint(mouse_pos)
    del_col = GRAY_80 if is_del_hovered else GRAY_60
    pygame.draw.rect(game.game_screen, del_col, delete_btn_rect, border_radius=4)
    delete_text = font_12.render(tr('ui', "Delete"), False, WHITE)
    game.game_screen.blit(delete_text, delete_text.get_rect(center=delete_btn_rect.center))
    clickable_rects['delete_button'] = delete_btn_rect
    
    load_dd_rect = pygame.Rect(preset_body_rect.x + padding, preset_body_rect.y + S(125), preset_body_rect.width - padding*2, S(30))
    clickable_rects['load_dropdown_button'] = load_dd_rect
    pygame.draw.rect(game.game_screen, GRAY_50, load_dd_rect)
    pygame.draw.rect(game.game_screen, WHITE, load_dd_rect, 1)
    selected_preset = state.get('selected_preset', "None")
    game.game_screen.blit(font_12.render(selected_preset, False, WHITE), (load_dd_rect.x + S(5), load_dd_rect.y + S(5)))
    pygame.draw.polygon(game.game_screen, WHITE, [(load_dd_rect.right - S(15), load_dd_rect.y + S(10)), (load_dd_rect.right - S(5), load_dd_rect.y + S(10)), (load_dd_rect.right - S(10), load_dd_rect.y + S(15))])
    
    sex_y = load_dd_rect.bottom + S(10)
    game.game_screen.blit(font_12.render(tr('ui', "Sex:"), False, WHITE), (preset_body_rect.x + padding, sex_y))
    
    sex_btn_width = (preset_body_rect.width - (padding * 3)) // 2
    sex_gap = padding
    
    total_sex_width = (sex_btn_width * 2) + sex_gap
    start_sex_x = preset_body_rect.x + (preset_body_rect.width - total_sex_width) // 2
    
    male_btn_rect = pygame.Rect(start_sex_x, sex_y + S(25), sex_btn_width, S(30))
    female_btn_rect = pygame.Rect(male_btn_rect.right + sex_gap, sex_y + S(25), sex_btn_width, S(30))
    
    current_sex = state['base_data'].get('sex', 'Male')
    
    if current_sex == 'Male':
        pygame.draw.rect(game.game_screen, GRAY_80, male_btn_rect, 0, border_radius=3)
        pygame.draw.rect(game.game_screen, WHITE, male_btn_rect, 2, border_radius=3)
    else:
        pygame.draw.rect(game.game_screen, GRAY_50, male_btn_rect, 0, border_radius=3)
        pygame.draw.rect(game.game_screen, WHITE, male_btn_rect, 1, border_radius=3)
        
    male_text = font_12.render(tr('ui', "Male"), False, WHITE)
    game.game_screen.blit(male_text, male_text.get_rect(center=male_btn_rect.center))
    
    if current_sex == 'Female':
        pygame.draw.rect(game.game_screen, GRAY_80, female_btn_rect, 0, border_radius=3)
        pygame.draw.rect(game.game_screen, WHITE, female_btn_rect, 2, border_radius=3)
    else:
        pygame.draw.rect(game.game_screen, GRAY_50, female_btn_rect, 0, border_radius=3)
        pygame.draw.rect(game.game_screen, WHITE, female_btn_rect, 1, border_radius=3)
        
    female_text = font_12.render(tr('ui', "Female"), False, WHITE)
    game.game_screen.blit(female_text, female_text.get_rect(center=female_btn_rect.center))
    
    clickable_rects['sex_buttons'] = {'Male': male_btn_rect, 'Female': female_btn_rect}
 
    gear_rect = pygame.Rect(col1_x, preset_rect.bottom + S(20), col1_width, S(360)) 

    gear_header_rect = pygame.Rect(gear_rect.x, gear_rect.y, gear_rect.width, header_height)
    gear_body_rect = pygame.Rect(gear_rect.x, gear_rect.y + header_height, gear_rect.width, gear_rect.height - header_height)

    pygame.draw.rect(game.game_screen, DARK_GRAY, gear_body_rect, border_bottom_left_radius=border_radius, border_bottom_right_radius=border_radius)
    pygame.draw.rect(game.game_screen, GRAY_60, gear_header_rect, border_top_left_radius=border_radius, border_top_right_radius=border_radius)
    pygame.draw.rect(game.game_screen, WHITE, gear_rect, 1, border_radius=border_radius)
    game.game_screen.blit(font_12.render(tr('ui', "Clothes"), False, WHITE), (gear_header_rect.x + S(10), gear_header_rect.y + S(7)))

    gear_content_rect = pygame.Rect(
        gear_rect.x + padding,
        gear_rect.y + S(40), 
        gear_rect.width - (padding * 2),
        gear_rect.height - (padding * 2) - S(30)
    )

    drawable_gear_rect = game.game_screen.get_rect().clip(gear_content_rect)
    
    if drawable_gear_rect.width > 0 and drawable_gear_rect.height > 0:
        gear_content_surface = game.game_screen.subsurface(drawable_gear_rect)
        gear_content_surface.fill(DARK_GRAY)
        label_width = S(50)
        color_btn_w = S(25)
        base_cycle_width = col1_width - label_width - (padding * 3) - S(10)
        y_offset = 0
        
        for slot_name in state['clothes_slots']:
            selected_item = state['chosen_clothes'].get(slot_name, "None")
            show_color_box = (slot_name in VALID_COLOR_ITEMS and selected_item in VALID_COLOR_ITEMS[slot_name])
            
            cycle_width = base_cycle_width
            if show_color_box:
                cycle_width -= (color_btn_w + S(5))
            
            cycle_rect_abs = pygame.Rect(gear_content_rect.x + label_width + (padding * 2), gear_content_rect.y + y_offset, cycle_width, S(25))
            
            if cycle_rect_abs.bottom > gear_content_rect.top and cycle_rect_abs.top < gear_content_rect.bottom:
                gear_content_surface.blit(font_12.render(f"{tr('ui', slot_name.capitalize())}:", False, WHITE), (0, y_offset + S(5)))
                
                cycle_rect_rel = pygame.Rect(cycle_rect_abs.x - gear_content_rect.x, y_offset, cycle_width, S(25))
                
                hovered = cycle_rect_abs.collidepoint(mouse_pos)
                bg_color = GRAY_70 if hovered else GRAY_50
                
                pygame.draw.rect(gear_content_surface, bg_color, cycle_rect_rel, border_radius=3)
                pygame.draw.rect(gear_content_surface, WHITE, cycle_rect_rel, 1, border_radius=3)
                
                display_item_name = selected_item
                if selected_item == "None":
                    display_item_name = tr('ui', "None")
                else:
                    display_item_name = tr('cloth', selected_item)
                    if display_item_name == selected_item:
                        display_item_name = tr('item', selected_item)

                text = font_12.render(display_item_name, False, WHITE)
                text_x = cycle_rect_rel.x + (cycle_rect_rel.width - text.get_width()) // 2
                text_y = cycle_rect_rel.y + (cycle_rect_rel.height - text.get_height()) // 2
                gear_content_surface.blit(text, (text_x, text_y))
                
                pygame.draw.polygon(gear_content_surface, WHITE, [(cycle_rect_rel.right - S(8), cycle_rect_rel.centery), (cycle_rect_rel.right - S(14), cycle_rect_rel.centery - S(4)), (cycle_rect_rel.right - S(14), cycle_rect_rel.centery + S(4))])
                pygame.draw.polygon(gear_content_surface, WHITE, [(cycle_rect_rel.x + S(8), cycle_rect_rel.centery), (cycle_rect_rel.x + S(14), cycle_rect_rel.centery - S(4)), (cycle_rect_rel.x + S(14), cycle_rect_rel.centery + S(4))])
                
                clickable_rects['gear_cycle_buttons'][slot_name] = cycle_rect_abs
                
                if show_color_box:
                    color_rect_abs = pygame.Rect(cycle_rect_abs.right + S(5), cycle_rect_abs.y, color_btn_w, S(25))
                    color_rect_rel = pygame.Rect(cycle_rect_rel.right + S(5), y_offset, color_btn_w, S(25))
                    current_color = state['clothes_colors'].get(slot_name, WHITE)
                    
                    pygame.draw.rect(gear_content_surface, current_color, color_rect_rel, border_radius=3)
                    pygame.draw.rect(gear_content_surface, WHITE, color_rect_rel, 1, border_radius=3)
                    
                    clickable_rects['slot_color_buttons'][slot_name] = color_rect_abs
                
            y_offset += S(35)
    
    prof_rect = pygame.Rect(col2_x, base_y, col2_width, S(310))
    prof_header_rect = pygame.Rect(prof_rect.x, prof_rect.y, prof_rect.width, header_height)
    prof_body_rect = pygame.Rect(prof_rect.x, prof_rect.y + header_height, prof_rect.width, prof_rect.height - header_height)
    
    pygame.draw.rect(game.game_screen, DARK_GRAY, prof_body_rect, border_bottom_left_radius=border_radius, border_bottom_right_radius=border_radius)
    pygame.draw.rect(game.game_screen, GRAY_60, prof_header_rect, border_top_left_radius=border_radius, border_top_right_radius=border_radius)
    pygame.draw.rect(game.game_screen, WHITE, prof_rect, 1, border_radius=border_radius)
    game.game_screen.blit(font_12.render(tr('ui', "Professions"), False, WHITE), (prof_header_rect.x + S(10), prof_header_rect.y + S(7)))
    
    prof_content_rect = pygame.Rect(prof_rect.x + padding, prof_rect.y + header_height + padding, prof_rect.width - (padding * 2) - S(10), prof_rect.height - header_height - (padding * 2))
    state['prof_content_rect'] = prof_content_rect
    line_height = S(35)
    
    total_prof_items = len(state.get('available_professions', []))
    total_prof_text_height = total_prof_items * line_height
    prof_max_scroll = max(0, total_prof_text_height - prof_content_rect.height)
    state['prof_max_scroll'] = prof_max_scroll
    prof_scroll_y = max(0, min(state.get('prof_scroll_offset_y', 0), prof_max_scroll))
    state['prof_scroll_offset_y'] = prof_scroll_y
    
    drawable_prof_rect = game.game_screen.get_rect().clip(prof_content_rect)
    hovered_trait_id = None
    
    if drawable_prof_rect.width > 0 and drawable_prof_rect.height > 0:
        prof_surface = game.game_screen.subsurface(drawable_prof_rect)
        prof_surface.fill(DARK_GRAY)
        y_off = 0 - prof_scroll_y
        for p_id in state.get('available_professions', []):
            row_rect_rel = pygame.Rect(0, y_off, prof_content_rect.width, S(30))
            row_rect_abs = pygame.Rect(prof_content_rect.x, prof_content_rect.y + y_off, prof_content_rect.width, S(30))
            add_btn_rect_rel = pygame.Rect(row_rect_rel.right - S(25), row_rect_rel.y, S(25), S(25))
            add_btn_rect_abs = pygame.Rect(prof_content_rect.x + add_btn_rect_rel.x, prof_content_rect.y + add_btn_rect_rel.y, S(25), S(25))
            
            if row_rect_rel.bottom > 0 and row_rect_rel.top < prof_content_rect.height:
                if row_rect_abs.collidepoint(mouse_pos): hovered_trait_id = p_id
                trait_cost = TRAIT_DEFINITIONS.get(p_id, {}).get('cost', 0)
                cost_color = LIGHT_GREEN if trait_cost > 0 else LIGHT_CORAL if trait_cost < 0 else WHITE
                base_name = TRAIT_DEFINITIONS[p_id].get('name', p_id)
                name_surf = font_12.render(tr('trait', base_name), False, WHITE)
                cost_surf = font_12.render(f"({trait_cost:+})", False, cost_color)
                
                prof_surface.blit(name_surf, (row_rect_rel.x, row_rect_rel.y))
                prof_surface.blit(cost_surf, (row_rect_rel.x + name_surf.get_width() + S(5), row_rect_rel.y))
                pygame.draw.rect(prof_surface, GREEN, add_btn_rect_rel, border_radius=4)
                prof_surface.blit(font_12.render(">", False, WHITE), (add_btn_rect_rel.x + S(7), add_btn_rect_rel.y + S(2)))
                
            clickable_rects["add_trait"].append((p_id, add_btn_rect_abs))
            y_off += line_height

    if total_prof_text_height > prof_content_rect.height:
        bar_rect = pygame.Rect(prof_content_rect.right + S(2), prof_content_rect.top, 8, prof_content_rect.height)
        draw_scrollbar(game.game_screen, state, bar_rect, prof_content_rect.height, total_prof_text_height, prof_scroll_y)
        state['prof_scrollbar_handle_rect'] = state['scrollbar_handle_rect']
    else: 
        state['prof_scrollbar_handle_rect'] = None

    available_rect = pygame.Rect(col2_x, prof_rect.bottom + S(20), col2_width, S(640 - 310 - 20))
    avail_header_rect = pygame.Rect(available_rect.x, available_rect.y, available_rect.width, header_height)
    avail_body_rect = pygame.Rect(available_rect.x, available_rect.y + header_height, available_rect.width, available_rect.height - header_height)
    pygame.draw.rect(game.game_screen, DARK_GRAY, avail_body_rect, border_bottom_left_radius=border_radius, border_bottom_right_radius=border_radius)
    pygame.draw.rect(game.game_screen, GRAY_60, avail_header_rect, border_top_left_radius=border_radius, border_top_right_radius=border_radius)
    pygame.draw.rect(game.game_screen, WHITE, available_rect, 1, border_radius=border_radius)
    game.game_screen.blit(font_12.render(tr('ui', "Traits"), False, WHITE), (avail_header_rect.x + S(10), avail_header_rect.y + S(7)))
    
    traits_content_rect = pygame.Rect(available_rect.x + padding, available_rect.y + header_height + padding, available_rect.width - (padding * 2) - S(10), available_rect.height - header_height - (padding * 2))
    state['traits_content_rect'] = traits_content_rect
    
    state['traits_line_height'] = line_height
    total_items = len(state['available_traits'])
    total_text_height = total_items * line_height
    visible_height = traits_content_rect.height
    max_scroll_offset = max(0, total_text_height - visible_height)
    state['traits_max_scroll'] = max_scroll_offset
    scroll_offset_y = max(0, min(state.get('traits_scroll_offset_y', 0), max_scroll_offset))
    state['traits_scroll_offset_y'] = scroll_offset_y
    drawable_traits_rect = game.game_screen.get_rect().clip(traits_content_rect)
    
    if drawable_traits_rect.width > 0 and drawable_traits_rect.height > 0:
        content_surface = game.game_screen.subsurface(drawable_traits_rect)
        content_surface.fill(DARK_GRAY)
    else: content_surface = None
    
    y_offset = 0 - scroll_offset_y
    if content_surface:
        for i, trait_name in enumerate(state['available_traits']):
            row_rect_rel = pygame.Rect(0, y_offset, traits_content_rect.width, S(30))
            row_rect_abs = pygame.Rect(traits_content_rect.x, traits_content_rect.y + y_offset, traits_content_rect.width, S(30))
            add_btn_rect_rel = pygame.Rect(row_rect_rel.right - S(25), row_rect_rel.y, S(25), S(25))
            add_btn_rect_abs = pygame.Rect(traits_content_rect.x + add_btn_rect_rel.x, traits_content_rect.y + add_btn_rect_rel.y, S(25), S(25))
            
            if row_rect_rel.bottom > 0 and row_rect_rel.top < traits_content_rect.height:
                if row_rect_abs.collidepoint(mouse_pos):
                    hovered_trait_id = trait_name
                trait_cost = TRAIT_DEFINITIONS.get(trait_name, {}).get('cost', 0)
                cost_color = LIGHT_GREEN if trait_cost > 0 else LIGHT_CORAL if trait_cost < 0 else WHITE
                base_name = TRAIT_DEFINITIONS.get(trait_name, {}).get('name', trait_name.capitalize())
                name_surf = font_12.render(tr('trait', base_name), False, WHITE)
                cost_surf = font_12.render(f"({trait_cost:+})", False, cost_color)
                
                content_surface.blit(name_surf, (row_rect_rel.x, row_rect_rel.y))
                content_surface.blit(cost_surf, (row_rect_rel.x + name_surf.get_width() + S(5), row_rect_rel.y))
                pygame.draw.rect(content_surface, GREEN, add_btn_rect_rel, border_radius=4)
                content_surface.blit(font_12.render(">", False, WHITE), (add_btn_rect_rel.x + S(7), add_btn_rect_rel.y + S(2)))
                
            clickable_rects["add_trait"].append((trait_name, add_btn_rect_abs))
            y_offset += line_height

    if total_text_height > visible_height:
        bar_rect = pygame.Rect(traits_content_rect.right + S(2), traits_content_rect.top, 8, traits_content_rect.height)
        draw_scrollbar(game.game_screen, state, bar_rect, visible_height, total_text_height, scroll_offset_y)
        state['traits_scrollbar_handle_rect'] = state['scrollbar_handle_rect']
    else: 
        state['traits_scrollbar_handle_rect'] = None

    chosen_rect = pygame.Rect(col3_x, base_y, col3_width, S(640))
    header_rect = pygame.Rect(chosen_rect.x, chosen_rect.y, chosen_rect.width, header_height)
    body_rect = pygame.Rect(chosen_rect.x, chosen_rect.y + header_height, chosen_rect.width, chosen_rect.height - header_height)
    pygame.draw.rect(game.game_screen, DARK_GRAY, body_rect, border_bottom_left_radius=border_radius, border_bottom_right_radius=border_radius)
    pygame.draw.rect(game.game_screen, GRAY_60, header_rect, border_top_left_radius=border_radius, border_top_right_radius=border_radius)
    pygame.draw.rect(game.game_screen, WHITE, chosen_rect, 1, border_radius=border_radius)
    game.game_screen.blit(font_12.render(tr('ui', ""), False, WHITE), (header_rect.x + S(10), header_rect.y + S(7)))
    total_cost = sum(TRAIT_DEFINITIONS.get(t, {}).get('cost', 0) for t in state['chosen_traits'])
    state['total_trait_cost'] = total_cost
    
    points_remaining = STARTING_POINTS - total_cost
    cost_text = f"{tr('ui', 'Points:')} {points_remaining}"
    cost_color = LIGHT_GREEN if points_remaining >= 0 else LIGHT_CORAL
    
    cost_surf = font_12.render(cost_text, False, cost_color)
    cost_rect = cost_surf.get_rect(right=header_rect.right - padding, centery=header_rect.centery)
    game.game_screen.blit(cost_surf, cost_rect)
    
    chosen_content_rect = pygame.Rect(chosen_rect.x + padding, chosen_rect.y + header_height + padding, chosen_rect.width - (padding * 2) - S(10), chosen_rect.height - header_height - (padding * 2))
    state['chosen_content_rect'] = chosen_content_rect 

    line_height = S(35)
    total_items = len(state['chosen_traits'])
    total_text_height = total_items * line_height
    visible_height = chosen_content_rect.height
    
    max_scroll_offset = max(0, total_text_height - visible_height)
    state['chosen_max_scroll'] = max_scroll_offset
    
    scroll_offset_y = max(0, min(state.get('chosen_scroll_offset_y', 0), max_scroll_offset))
    state['chosen_scroll_offset_y'] = scroll_offset_y
    
    drawable_chosen_rect = game.game_screen.get_rect().clip(chosen_content_rect)
    if drawable_chosen_rect.width > 0 and drawable_chosen_rect.height > 0:
        content_surface = game.game_screen.subsurface(drawable_chosen_rect)
        content_surface.fill(DARK_GRAY)
    else:
        content_surface = None

    y_offset = 0 - scroll_offset_y
    
    if content_surface:
        for i, trait_name in enumerate(state['chosen_traits']):
            row_rect_rel = pygame.Rect(0, y_offset, chosen_content_rect.width, S(30))
            row_rect_abs = pygame.Rect(chosen_content_rect.x, chosen_content_rect.y + y_offset, chosen_content_rect.width, S(30))
            
            remove_btn_rect_rel = pygame.Rect(0, row_rect_rel.y, S(25), S(25))
            remove_btn_rect_abs = pygame.Rect(chosen_content_rect.x, chosen_content_rect.y + y_offset, S(25), S(25))

            if row_rect_rel.bottom > 0 and row_rect_rel.top < chosen_content_rect.height:
                if row_rect_abs.collidepoint(mouse_pos):
                    hovered_trait_id = trait_name
                pygame.draw.rect(content_surface, RED, remove_btn_rect_rel, border_radius=4)
                content_surface.blit(font_12.render("<", False, WHITE), (remove_btn_rect_rel.x + S(7), remove_btn_rect_rel.y + S(2)))
                
                display_name = TRAIT_DEFINITIONS.get(trait_name, {}).get('name', trait_name.capitalize())
                content_surface.blit(font_12.render(tr('trait', display_name), False, WHITE), (remove_btn_rect_rel.right + S(10), row_rect_rel.y))

            clickable_rects["remove_trait"].append((trait_name, remove_btn_rect_abs))
            y_offset += S(35)
            
    if total_text_height > visible_height:
        bar_rect = pygame.Rect(chosen_content_rect.right + S(2), chosen_content_rect.top, 8, chosen_content_rect.height)
        draw_scrollbar(game.game_screen, state, bar_rect, visible_height, total_text_height, scroll_offset_y)
        state['chosen_scrollbar_handle_rect'] = state['scrollbar_handle_rect']
    else:
        state['chosen_scrollbar_handle_rect'] = None

    box_gap = S(11)
    box_w = (col4_width - box_gap) // 2
    box_h = box_w
    face_rect_container = pygame.Rect(col4_x, base_y, box_w, box_h)
    sprite_rect_container = pygame.Rect(face_rect_container.right + box_gap, base_y, col4_width - box_w - box_gap, box_h)

    pygame.draw.rect(game.game_screen, DARK_GRAY, face_rect_container, border_radius=border_radius)
    pygame.draw.rect(game.game_screen, WHITE, face_rect_container, 1, border_radius=border_radius)
    pygame.draw.rect(game.game_screen, DARK_GRAY, sprite_rect_container, border_radius=border_radius)
    pygame.draw.rect(game.game_screen, WHITE, sprite_rect_container, 1, border_radius=border_radius)

    hidden_slots = set()
    for slot in state['clothes_slots']:
        item_name = state['chosen_clothes'].get(slot)
        if item_name and item_name != "None":
            template = ITEM_TEMPLATES.get(item_name)
            if template and 'properties' in template and 'hide_cloth' in template['properties']:
                hidden_slots.update(str(s).strip().lower() for s in template['properties']['hide_cloth'])

    preview_slot_order = ['hair', 'feet', 'legs', 'body', 'util', 'arms', 'hands', 'facial', 'head']
    ordered_slots = [s for s in preview_slot_order if s in state['clothes_slots']]
    ordered_slots.extend(s for s in state['clothes_slots'] if s not in ordered_slots)

    # Left Box: Player Face + Clothing Face Overlays
    face_base = state.get('player_face_large') or state.get('player_sprite_large')
    if face_base:
        face_rect = face_base.get_rect(center=face_rect_container.center)
        game.game_screen.blit(face_base, face_rect)

        face_sprites = state.get('clothing_face_sprites', {})
        for slot in ordered_slots:
            if str(slot).strip().lower() in hidden_slots:
                continue
            item_name = state['chosen_clothes'].get(slot)
            if item_name and item_name != "None":
                face_img = face_sprites.get(item_name)
                if face_img:
                    tint_color = state.get('clothes_colors', {}).get(slot, WHITE)
                    if tint_color != WHITE:
                        face_img = get_tinted_sprite(face_img, f"{item_name}__setup_face_{face_img.get_width()}", tint_color)
                    game.game_screen.blit(face_img, face_img.get_rect(center=face_rect_container.center))

    # Right Box: Player Character + Clothing Overlays
    if state.get('player_sprite_large'):
        sprite_rect = state['player_sprite_large'].get_rect(center=sprite_rect_container.center)
        game.game_screen.blit(state['player_sprite_large'], sprite_rect)

        for slot in ordered_slots:
            if str(slot).strip().lower() in hidden_slots:
                continue
            item_name = state['chosen_clothes'].get(slot)
            if item_name and item_name != "None":
                clothing_img = state['clothing_sprites'].get(item_name)
                if clothing_img:
                    tint_color = state.get('clothes_colors', {}).get(slot, WHITE)
                    if tint_color != WHITE:
                        clothing_img = get_tinted_sprite(clothing_img, f"{item_name}__setup_{clothing_img.get_width()}", tint_color)
                    game.game_screen.blit(clothing_img, sprite_rect)

    stats_y = face_rect_container.bottom + S(20)
    stats_h = (base_y + S(570)) - stats_y
    stats_rect = pygame.Rect(col4_x, stats_y, col4_width, stats_h)
    stats_header_rect = pygame.Rect(stats_rect.x, stats_rect.y, stats_rect.width, header_height)
    stats_body_rect = pygame.Rect(stats_rect.x, stats_rect.y + header_height, stats_rect.width, stats_rect.height - header_height)
    pygame.draw.rect(game.game_screen, DARK_GRAY, stats_body_rect, border_bottom_left_radius=border_radius, border_bottom_right_radius=border_radius)
    pygame.draw.rect(game.game_screen, GRAY_60, stats_header_rect, border_top_left_radius=border_radius, border_top_right_radius=border_radius)
    pygame.draw.rect(game.game_screen, WHITE, stats_rect, 1, border_radius=border_radius)
    game.game_screen.blit(font_12.render(tr('ui', "Current Stats"), False, WHITE), (stats_header_rect.x + S(10), stats_header_rect.y + S(7)))
    stats_content_rect = pygame.Rect(stats_rect.x + padding, stats_rect.y + S(40), stats_rect.width - (padding * 2) - S(10), stats_rect.height - (padding * 2) - S(30))
    state['stats_content_rect'] = stats_content_rect

    current_stats = state['base_data']['stats'].copy()
    current_attrs = {k: (v.copy() if isinstance(v, dict) else v) for k, v in state['base_data']['attributes'].items()}

    display_modifiers = {}
    level_modifiers = {}
    
    for trait_name in state['chosen_traits']:
        effects = TRAIT_DEFINITIONS.get(trait_name, {})
        if "stats" in effects:
            for stat, value in effects["stats"].items():
                display_modifiers[stat] = display_modifiers.get(stat, 0) + value
        if "attributes" in effects:
            for attr, value in effects["attributes"].items():
                display_modifiers[attr] = display_modifiers.get(attr, 0) + value

        if "starting_levels" in effects:
            for attr, value in effects["starting_levels"].items():
                level_modifiers[attr] = level_modifiers.get(attr, 0) + value
                if attr in current_attrs:
                    curr_val = current_attrs[attr]
                    if isinstance(curr_val, dict):
                        curr_val['level'] = max(0, curr_val.get('level', 0) + value)
                    else:
                        current_attrs[attr] = max(0, curr_val + value)

    total_defence = 0
    for slot, item_name in state['chosen_clothes'].items():
        if item_name != "None":
            template = ITEM_TEMPLATES.get(item_name, {})
            props = template.get('properties', {})
            
            if 'defence' in props:
                def_str = str(props['defence'].get('value', '0')).replace('%', '')
                try: total_defence += int(float(def_str))
                except ValueError: pass

    current_stats['defence'] = min(100, total_defence + display_modifiers.get('defence', 0))

    state['final_stats'] = current_stats
    state['final_attrs'] = current_attrs
    line_height = S(25)
    state['stats_line_height'] = line_height
    total_items = len(current_stats) + len(current_attrs)
    total_text_height = total_items * line_height
    visible_height = stats_content_rect.height
    max_scroll_offset = max(0, total_text_height - visible_height)
    state['stats_max_scroll'] = max_scroll_offset
    scroll_offset_y = max(0, min(state.get('stats_scroll_offset_y', 0), max_scroll_offset))
    state['stats_scroll_offset_y'] = scroll_offset_y
    drawable_stats_rect = game.game_screen.get_rect().clip(stats_content_rect)
    if drawable_stats_rect.width > 0 and drawable_stats_rect.height > 0:
        content_surface = game.game_screen.subsurface(drawable_stats_rect)
        content_surface.fill(DARK_GRAY)
        y_offset = 0 - scroll_offset_y
        for stat, value in current_stats.items():
            icon = _stat_icons_cache.get(stat)
            if icon:
                content_surface.blit(icon, (0, y_offset + (line_height - icon.get_height()) // 2))
                text_x = icon_padding
            else: text_x = 0

            if stat == 'defence':
                text_surf = font_12.render(f"{tr('ui', 'Defence')}:", False, WHITE)
                val_surf = font_12.render(f"{int(value)}%", False, WHITE)
                
                content_surface.blit(text_surf, (text_x, y_offset + S(3)))
                content_surface.blit(val_surf, (text_x + text_surf.get_width() + S(5), y_offset + S(3)))
                y_offset += line_height
                continue
                
            

            base_value = state['base_data']['stats'].get(stat, 100.0)
            trait_mod = display_modifiers.get(stat, 0)
            stat_name_str = f"{tr('ui', stat.capitalize())}:"
            trait_str = f"{int(trait_mod):+}%"
            
            mod_color = WHITE
            if trait_mod > 0: mod_color = LIGHT_GREEN 
            elif trait_mod < 0: mod_color = LIGHT_CORAL

            text_surf = font_12.render(stat_name_str, False, WHITE)
            content_surface.blit(text_surf, (text_x, y_offset + S(3)))
            
            if trait_mod != 0:
                mod_surf = font_12.render(trait_str, False, mod_color)
                content_surface.blit(mod_surf, (text_x + text_surf.get_width() + S(5), y_offset + S(3)))
                
            y_offset += line_height

        for attr, value_obj in current_attrs.items():
            icon = _stat_icons_cache.get(attr)
            if icon:
                content_surface.blit(icon, (0, y_offset + (line_height - icon.get_height()) // 2))
                text_x = icon_padding
            else: text_x = 0

            if isinstance(value_obj, dict):
                current_level = max(0, value_obj.get('level', 0))
            else:
                current_level = max(0, int(value_obj))

            xp_mod = display_modifiers.get(attr, 0)   
            lvl_mod = level_modifiers.get(attr, 0)    
            
            attr_config = PROGRESSION_CONFIG.attributes.get(attr, {})
            attr_name = attr_config.get('name', attr.capitalize())
            
            stat_name_str = f"{tr('ui', attr_name)}:"
            
            text_surf = font_12.render(stat_name_str, False, WHITE)
            content_surface.blit(text_surf, (text_x, y_offset + S(3)))
            
            current_draw_x = text_x + text_surf.get_width() + S(5)
            
            if lvl_mod > 0:
                lvl_surf = font_12.render(f"+{lvl_mod}Lv", False, LIGHT_GREEN) 
                content_surface.blit(lvl_surf, (current_draw_x, y_offset + S(3)))
                current_draw_x += lvl_surf.get_width() + S(5)
            
            if xp_mod != 0:
                mod_color = LIGHT_GREEN if xp_mod > 0 else LIGHT_CORAL
                mod_surf = font_12.render(f"{int(xp_mod):+}% {tr('ui', 'XP')}", False, mod_color)
                content_surface.blit(mod_surf, (current_draw_x, y_offset + S(3)))
            
            y_offset += line_height

    if total_text_height > visible_height:
        bar_rect = pygame.Rect(stats_content_rect.right + S(2), stats_content_rect.top, 8, stats_content_rect.height)
        draw_scrollbar(game.game_screen, state, bar_rect, visible_height, total_text_height, scroll_offset_y)
        state['stats_scrollbar_handle_rect'] = state['scrollbar_handle_rect']
    else: 
        state['stats_scrollbar_handle_rect'] = None

    start_btn_rect = pygame.Rect(col4_x, stats_rect.bottom + S(20), col4_width, S(70))
    is_balanced = (state.get('total_trait_cost', 0) <= STARTING_POINTS)
    btn_label = tr('ui', "START GAME")
    if is_balanced:
        pygame.draw.rect(game.game_screen, DEEP_GREEN, start_btn_rect, border_radius=border_radius)
        if start_btn_rect.collidepoint(mouse_pos):
            pygame.draw.rect(game.game_screen, EMERALD_GREEN, start_btn_rect.inflate(-S(4), -S(4)), border_radius=border_radius)
        start_text = font_16.render(btn_label, True, WHITE)
    else:
        pygame.draw.rect(game.game_screen, GRAY_50, start_btn_rect, border_radius=border_radius)
        pygame.draw.rect(game.game_screen, GRAY, start_btn_rect, 1, border_radius=border_radius)
        start_text = font_12.render(btn_label, False, GRAY)
    text_rect = start_text.get_rect(center=start_btn_rect.center)
    game.game_screen.blit(start_text, text_rect)
    clickable_rects["start_button"] = start_btn_rect

    active_preset_dropdown = state.get('preset_dropdown_active', False)
    
    if active_preset_dropdown:
        options = state.get('preset_list', ["None"])
        option_height = S(25)
        
        max_visible = 10
        visible_count = min(len(options), max_visible)
        list_height = visible_count * option_height
        total_height = len(options) * option_height
        
        list_rect = pygame.Rect(load_dd_rect.x, load_dd_rect.bottom, load_dd_rect.width, list_height)
        state['preset_list_rect'] = list_rect
        
        pygame.draw.rect(game.game_screen, DARK_GRAY, list_rect)
        pygame.draw.rect(game.game_screen, WHITE, list_rect, 1)
        
        max_scroll = max(0, total_height - list_height)
        state['preset_max_scroll'] = max_scroll
        scroll_y = max(0, min(state.get('preset_scroll_y', 0), max_scroll))
        state['preset_scroll_y'] = scroll_y
        
        drawable_list_rect = game.game_screen.get_rect().clip(list_rect)
        clickable_rects["load_dropdown_options"] = []
        
        if drawable_list_rect.width > 0 and drawable_list_rect.height > 0:
            list_surface = game.game_screen.subsurface(drawable_list_rect)
            
            y_offset = 0 - scroll_y
            for option_name in options:
                row_rect_rel = pygame.Rect(0, y_offset, list_rect.width, option_height)
                row_rect_abs = pygame.Rect(list_rect.x, list_rect.y + y_offset, list_rect.width, option_height)
                
                if row_rect_rel.bottom > 0 and row_rect_rel.top < list_rect.height:
                    if row_rect_abs.collidepoint(mouse_pos):
                        pygame.draw.rect(list_surface, GRAY_70, row_rect_rel)
                    list_surface.blit(font_12.render(option_name, False, WHITE), (row_rect_rel.x + S(5), row_rect_rel.y + S(2)))
                    clickable_rects["load_dropdown_options"].append((option_name, row_rect_abs))
                    
                y_offset += option_height
                
        if total_height > list_height:
            bar_rect = pygame.Rect(list_rect.right - S(8), list_rect.top, S(8), list_rect.height)
            draw_scrollbar(game.game_screen, state, bar_rect, list_height, total_height, scroll_y)
            state['preset_scrollbar_handle_rect'] = state['scrollbar_handle_rect']
        else:
            state['preset_scrollbar_handle_rect'] = None

    if hovered_trait_id:
        trait_data = TRAIT_DEFINITIONS.get(hovered_trait_id)
        if trait_data and trait_data.get('tooltip'):
            t_item = SimpleNamespace(
                name=tr('trait', trait_data.get('name', hovered_trait_id)),
                tooltip_text=tr('trait_tooltip', trait_data.get('tooltip')),
                item_type=None,
                durability=None,
                defence=None,
                load=None,
                min_damage=None,
                max_damage=None,
                ammo_type=None
            )
            draw_tooltip(game.game_screen, t_item, mouse_pos)

    return clickable_rects

def _update_available_traits(state):
    all_defs = state['all_traits']
    chosen = state['chosen_traits']
    
    disabled_ids = set()
    for t_id in chosen:
        t_def = all_defs.get(t_id)
        if t_def and 'conflicts' in t_def:
            for conflict_id in t_def['conflicts']:
                disabled_ids.add(conflict_id)
    
    valid_traits = []
    valid_profs = []
    
    for t_id in all_defs.keys():
        if t_id in chosen: continue        
        if t_id in disabled_ids: continue  
        
        if all_defs[t_id].get('is_profession', False):
            valid_profs.append(t_id)
        else:
            valid_traits.append(t_id)

    pos_traits = sorted(
        [t for t in valid_traits if all_defs[t].get('cost', 0) > 0], 
        key=lambda t: (all_defs[t].get('cost', 0), t)
    )
    neg_traits = sorted(
        [t for t in valid_traits if all_defs[t].get('cost', 0) < 0], 
        key=lambda t: (abs(all_defs[t].get('cost', 0)), t)
    )
    
    state['available_professions'] = sorted(valid_profs, key=lambda t: all_defs[t].get('name', t))
    state['available_traits'] = pos_traits + neg_traits

def handle_player_events(game, state, event, mouse_pos, clickable_rects):
    scale = UI_SCALE
    def S(val): return int(val * scale)

    if event.type == pygame.MOUSEWHEEL:
        stats_rect = state.get('stats_content_rect')
        chosen_rect = state.get('chosen_content_rect')
        if state.get('preset_dropdown_active') and state.get('preset_list_rect') and state['preset_list_rect'].collidepoint(mouse_pos):
             state['preset_scroll_y'] = max(0, min(state.get('preset_scroll_y', 0) - event.y * S(25), state.get('preset_max_scroll', 0)))
        elif state.get('traits_content_rect') and state['traits_content_rect'].collidepoint(mouse_pos):
             state['traits_scroll_offset_y'] = max(0, min(state['traits_scroll_offset_y'] - event.y * S(70), state.get('traits_max_scroll', 0)))
        elif state.get('prof_content_rect') and state['prof_content_rect'].collidepoint(mouse_pos):
             state['prof_scroll_offset_y'] = max(0, min(state.get('prof_scroll_offset_y', 0) - event.y * S(70), state.get('prof_max_scroll', 0)))
        elif stats_rect and stats_rect.collidepoint(mouse_pos):
             state['stats_scroll_offset_y'] = max(0, min(state['stats_scroll_offset_y'] - event.y * S(50), state.get('stats_max_scroll', 0)))
        elif chosen_rect and chosen_rect.collidepoint(mouse_pos):
             state['chosen_scroll_offset_y'] = max(0, min(state['chosen_scroll_offset_y'] - event.y * S(70), state.get('chosen_max_scroll', 0)))

    elif event.type == pygame.KEYDOWN:
        if state.get('name_input_active'):
            if event.key == pygame.K_BACKSPACE: 
                state['player_name'] = state['player_name'][:-1]
            elif event.key == pygame.K_RETURN: 
                state['name_input_active'] = False
            elif len(state['player_name']) <= 20: 
                state['player_name'] += event.unicode
            
    elif event.type == pygame.MOUSEBUTTONDOWN and getattr(event, 'button', 1) == 1:
        dropdown_clicked = False
        scrollbar_clicked = False

        if state.get('preset_dropdown_active') and state.get('preset_scrollbar_handle_rect') and state['preset_scrollbar_handle_rect'].collidepoint(mouse_pos):
            state['is_dragging_preset_scrollbar'] = True; state['preset_scroll_drag_last_y'] = mouse_pos[1]; scrollbar_clicked = True
        if not scrollbar_clicked and state.get('stats_scrollbar_handle_rect') and state['stats_scrollbar_handle_rect'].collidepoint(mouse_pos):
            state['is_dragging_stats_scrollbar'] = True; state['stats_scroll_drag_last_y'] = mouse_pos[1]; scrollbar_clicked = True
        if not scrollbar_clicked and state.get('traits_scrollbar_handle_rect') and state['traits_scrollbar_handle_rect'].collidepoint(mouse_pos):
            state['is_dragging_traits_scrollbar'] = True; state['traits_scroll_drag_last_y'] = mouse_pos[1]; scrollbar_clicked = True
        if state.get('prof_scrollbar_handle_rect') and state['prof_scrollbar_handle_rect'].collidepoint(mouse_pos):
            state['is_dragging_prof_scrollbar'] = True; state['prof_scroll_drag_last_y'] = mouse_pos[1]; scrollbar_clicked = True
        if not scrollbar_clicked and state.get('chosen_scrollbar_handle_rect') and state['chosen_scrollbar_handle_rect'].collidepoint(mouse_pos):
             state['is_dragging_chosen_scrollbar'] = True; state['chosen_scroll_drag_last_y'] = mouse_pos[1]; scrollbar_clicked = True

        if scrollbar_clicked: return

        if state.get('preset_dropdown_active'):
            if state.get('preset_list_rect') and state['preset_list_rect'].collidepoint(mouse_pos):
                if state.get('preset_max_scroll', 0) > 0:
                    state['is_scrolling_preset_content'] = True
                    state['preset_content_drag_start_y'] = mouse_pos[1]
                    state['preset_content_drag_last_y'] = mouse_pos[1]
                return 
                
            elif clickable_rects.get('load_dropdown_button') and clickable_rects['load_dropdown_button'].collidepoint(mouse_pos):
                state['preset_dropdown_active'] = False
                return 
                
            else:
                state['preset_dropdown_active'] = False
                
        elif clickable_rects.get('load_dropdown_button') and clickable_rects['load_dropdown_button'].collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            state['preset_dropdown_active'] = True
            return

        stats_rect = state.get('stats_content_rect')
        traits_rect = state.get('traits_content_rect')
        chosen_rect = state.get('chosen_content_rect')
        prof_rect = state.get('prof_content_rect')

        if stats_rect and stats_rect.collidepoint(mouse_pos) and state.get('stats_max_scroll', 0) > 0:
            state['is_scrolling_stats_content'] = True
            state['stats_content_drag_last_y'] = mouse_pos[1]
        elif traits_rect and traits_rect.collidepoint(mouse_pos) and state.get('traits_max_scroll', 0) > 0:
            state['is_scrolling_traits_content'] = True
            state['traits_content_drag_last_y'] = mouse_pos[1]
        elif chosen_rect and chosen_rect.collidepoint(mouse_pos) and state.get('chosen_max_scroll', 0) > 0:
            state['is_scrolling_chosen_content'] = True
            state['chosen_content_drag_last_y'] = mouse_pos[1]
        elif prof_rect and prof_rect.collidepoint(mouse_pos) and state.get('prof_max_scroll', 0) > 0:
            state['is_scrolling_prof_content'] = True
            state['prof_content_drag_last_y'] = mouse_pos[1]

        if clickable_rects.get('name_input') and clickable_rects['name_input'].collidepoint(mouse_pos): state['name_input_active'] = True
        else: state['name_input_active'] = False

        if clickable_rects.get('slot_color_buttons'):
            for slot_name, rect in clickable_rects['slot_color_buttons'].items():
                if rect.collidepoint(mouse_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    current_color = state['clothes_colors'].get(slot_name, WHITE)                    
                    try:
                        c_idx = CLOTHING_COLORS.index(current_color)
                        state['clothes_colors'][slot_name] = CLOTHING_COLORS[(c_idx + 1) % len(CLOTHING_COLORS)]
                    except ValueError:
                        state['clothes_colors'][slot_name] = CLOTHING_COLORS[0]
                    dropdown_clicked = True
                    break
            if dropdown_clicked: return

        if clickable_rects.get('gear_cycle_buttons'):
            for slot_name, rect in clickable_rects['gear_cycle_buttons'].items():
                if rect.collidepoint(mouse_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    options = state['available_clothes'].get(slot_name, [])
                    if options:
                        current_item = state['chosen_clothes'].get(slot_name, "None")
                        try:
                            current_index = options.index(current_item)
                        except ValueError:
                            current_index = 0
                            
                        next_index = (current_index + 1) % len(options)
                        new_item = options[next_index]
                        state['chosen_clothes'][slot_name] = new_item
                        
                        if slot_name not in VALID_COLOR_ITEMS or new_item not in VALID_COLOR_ITEMS[slot_name]:
                            state['clothes_colors'][slot_name] = WHITE
                    dropdown_clicked = True
                    break
            if dropdown_clicked: return

        if clickable_rects.get("start_button") and clickable_rects["start_button"].collidepoint(mouse_pos):
            if state.get('total_trait_cost', 0) <= STARTING_POINTS:
                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_ui_click()
                final_player_data = state['base_data'].copy()
                final_player_data['player_id'] = str(uuid.uuid4())

                # Enforce minimum of 0 across all attributes
                cleaned_attrs = {}
                for k, v in state['final_attrs'].items():
                    if isinstance(v, dict):
                        c = v.copy()
                        c['level'] = max(0, c.get('level', 0))
                        cleaned_attrs[k] = c
                    else:
                        cleaned_attrs[k] = max(0, int(v))
                final_player_data['attributes'] = cleaned_attrs
                final_player_data['clothes'] = state['chosen_clothes']
                final_player_data['clothes_colors'] = state.get('clothes_colors', {})
                final_player_data['name'] = state.get('player_name', "Player")
                final_player_data['sex'] = state['base_data'].get('sex', 'Male')
                final_player_data['traits'] = state['chosen_traits']
                base_vis = state.get('base_data', {}).get('visuals', {})
                final_player_data['visuals'] = {
                    'center': base_vis.get('center', 'player.png'),
                    'left': base_vis.get('left', 'player_left.png'),
                    'right': base_vis.get('right', 'player_right.png')
                }
                if base_vis.get('face'):
                    final_player_data['visuals']['face'] = base_vis['face']
                final_player_data['sounds'] = { 'steps': 'steps.ogg' }
                
                if 'stats' not in final_player_data:
                    final_player_data['stats'] = {}

                for t_name in final_player_data['traits']:
                    t_def = TRAIT_DEFINITIONS.get(t_name, {})
                    t_stats = t_def.get('stats', {})
                    if 'drugs' in t_stats:
                        final_player_data['stats']['drugs'] = max(
                            float(final_player_data['stats'].get('drugs', 0.0)),
                            float(t_stats['drugs'])
                        )
                

                # Normal single player logic below...
                w_state = getattr(game, 'world_setup_state', {})
                final_mode = state.get('chosen_mode') or w_state.get('chosen_mode') or getattr(game, 'game_mode', None) or 'sandbox'
                final_world_data = w_state.get('world_data') or state.get('world_data') or {}
                final_player_data['game_mode'] = final_mode
                final_player_data['game_settings'] = final_world_data

                save_folder = state.get('respawn_save_folder') or state.get('save_folder_name') or w_state.get('save_folder_name') or getattr(game, 'current_save_folder_name', None)

                if not save_folder and not state.get('respawn_save_folder'):
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    save_folder = f"save_{final_mode}_{timestamp}"
                    save_path = os.path.join(get_writable_dir(), "data.rot", "save", "game", save_folder)
                    os.makedirs(save_path, exist_ok=True)
                    world_json_path = os.path.join(save_path, "world.json")
                    save_config_json(final_world_data, world_json_path)
                elif save_folder:
                    save_path = os.path.join(get_writable_dir(), "data.rot", "save", "game", save_folder)
                    world_json_path = os.path.join(save_path, "world.json")
                else:
                    world_json_path = None

                if world_json_path and os.path.exists(world_json_path):
                    core.data.config.load_settings(world_json_path)

                game.current_save_folder_name = save_folder
                final_player_data['save_folder_name'] = save_folder

                if state.get('respawn_save_folder'):
                    final_player_data['respawn_save_folder'] = state['respawn_save_folder']

                raw_seed = state.get('world_seed', "").strip()
                chunks = core.data.config.MAP_CHUNKS
                if not raw_seed.startswith(f"{chunks}-"):
                    world_seed = f"{chunks}-{raw_seed}"
                else:
                    world_seed = raw_seed

                final_player_data['world_seed'] = world_seed

                game.loading_data = final_player_data
                game.game_state = 'LOADING'
                game.loading_done = False
                return

        if 'sex_buttons' in clickable_rects:
            for sex, rect in clickable_rects['sex_buttons'].items():
                if rect.collidepoint(mouse_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    state['base_data']['sex'] = sex
                    if state['player_name'] == "Survivor" or not state['player_name']:
                         state['player_name'] = fake.name_male() if sex == 'Male' else fake.name_female()
                    break

        for trait_name, rect in clickable_rects.get("add_trait", []):
            if rect.collidepoint(mouse_pos):
                if trait_name in state['available_traits'] or trait_name in state.get('available_professions', []):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    state['chosen_traits'].append(trait_name)
                    _update_available_traits(state) 
                    break
        
        for trait_name, rect in clickable_rects.get("remove_trait", []):
            if rect.collidepoint(mouse_pos):
                if trait_name in state['chosen_traits']:
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    state['chosen_traits'].remove(trait_name)
                    _update_available_traits(state) 
                    break
        
        if clickable_rects.get('save_button') and clickable_rects['save_button'].collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            _save_preset(state)
        if clickable_rects.get('random_button') and clickable_rects['random_button'].collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            _randomize_character(state)
            _update_available_traits(state)
        if clickable_rects.get('delete_button') and clickable_rects['delete_button'].collidepoint(mouse_pos):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_click()
            _delete_preset(state)

    elif event.type == pygame.MOUSEBUTTONUP:
        if event.button == 1:

            was_scrolling_preset = False
            if state.get('is_scrolling_preset_content'):
                drag_dist = abs(mouse_pos[1] - state.get('preset_content_drag_start_y', mouse_pos[1]))
                if drag_dist > S(5): 
                    was_scrolling_preset = True
            
            if state.get('preset_dropdown_active') and not was_scrolling_preset:
                if state.get('preset_list_rect') and state['preset_list_rect'].collidepoint(mouse_pos):
                    for option_name, option_rect in clickable_rects.get("load_dropdown_options", []):
                        if option_rect.collidepoint(mouse_pos):
                            if hasattr(game, 'sound_manager'):
                                game.sound_manager.play_ui_click()
                            state['selected_preset'] = option_name
                            state['preset_dropdown_active'] = False
                            _load_preset(state)
                            break

        state['is_dragging_preset_scrollbar'] = False
        state['is_dragging_stats_scrollbar'] = False
        state['is_dragging_traits_scrollbar'] = False
        state['is_dragging_chosen_scrollbar'] = False
        state['is_dragging_prof_scrollbar'] = False

        state['is_scrolling_preset_content'] = False
        state['is_scrolling_stats_content'] = False
        state['is_scrolling_traits_content'] = False
        state['is_scrolling_chosen_content'] = False
        state['is_scrolling_prof_content'] = False

    elif event.type == pygame.MOUSEMOTION:
        if state.get('is_dragging_preset_scrollbar'):
            mouse_delta_y = mouse_pos[1] - state['preset_scroll_drag_last_y']; state['preset_scroll_drag_last_y'] = mouse_pos[1]
            track_height = state['preset_list_rect'].height - state['preset_scrollbar_handle_rect'].height
            if track_height > 0:
                state['preset_scroll_y'] = max(0, min(state.get('preset_scroll_y', 0) + (mouse_delta_y * (state['preset_max_scroll'] / track_height)), state['preset_max_scroll']))

        elif state.get('is_dragging_stats_scrollbar'):
            mouse_delta_y = mouse_pos[1] - state['stats_scroll_drag_last_y']; state['stats_scroll_drag_last_y'] = mouse_pos[1]
            track_height = state['stats_content_rect'].height - state['stats_scrollbar_handle_rect'].height
            if track_height > 0:
                state['stats_scroll_offset_y'] = max(0, min(state.get('stats_scroll_offset_y', 0) + (mouse_delta_y * (state['stats_max_scroll'] / track_height)), state['stats_max_scroll']))
        
        elif state.get('is_dragging_traits_scrollbar'):
            mouse_delta_y = mouse_pos[1] - state['traits_scroll_drag_last_y']; state['traits_scroll_drag_last_y'] = mouse_pos[1]
            track_height = state['traits_content_rect'].height - state['traits_scrollbar_handle_rect'].height
            if track_height > 0:
                state['traits_scroll_offset_y'] = max(0, min(state.get('traits_scroll_offset_y', 0) + (mouse_delta_y * (state['traits_max_scroll'] / track_height)), state['traits_max_scroll']))

        elif state.get('is_dragging_chosen_scrollbar'):
            mouse_delta_y = mouse_pos[1] - state['chosen_scroll_drag_last_y']; state['chosen_scroll_drag_last_y'] = mouse_pos[1]
            track_height = state['chosen_content_rect'].height - state['chosen_scrollbar_handle_rect'].height
            if track_height > 0:
                 state['chosen_scroll_offset_y'] = max(0, min(state.get('chosen_scroll_offset_y', 0) + (mouse_delta_y * (state['chosen_max_scroll'] / track_height)), state['chosen_max_scroll']))
        
        elif state.get('is_dragging_prof_scrollbar'):
            mouse_delta_y = mouse_pos[1] - state['prof_scroll_drag_last_y']; state['prof_scroll_drag_last_y'] = mouse_pos[1]
            track_height = state['prof_content_rect'].height - state['prof_scrollbar_handle_rect'].height
            if track_height > 0:
                 state['prof_scroll_offset_y'] = max(0, min(state.get('prof_scroll_offset_y', 0) + (mouse_delta_y * (state['prof_max_scroll'] / track_height)), state['prof_max_scroll']))

        elif state.get('is_scrolling_preset_content'):
            mouse_delta_y = mouse_pos[1] - state['preset_content_drag_last_y']
            state['preset_content_drag_last_y'] = mouse_pos[1]
            new_offset = state.get('preset_scroll_y', 0) - mouse_delta_y
            state['preset_scroll_y'] = max(0, min(new_offset, state.get('preset_max_scroll', 0)))

        elif state.get('is_scrolling_stats_content'):
            mouse_delta_y = mouse_pos[1] - state['stats_content_drag_last_y']
            state['stats_content_drag_last_y'] = mouse_pos[1]
            new_offset = state.get('stats_scroll_offset_y', 0) - mouse_delta_y
            state['stats_scroll_offset_y'] = max(0, min(new_offset, state.get('stats_max_scroll', 0)))

        elif state.get('is_scrolling_traits_content'):
            mouse_delta_y = mouse_pos[1] - state['traits_content_drag_last_y']
            state['traits_content_drag_last_y'] = mouse_pos[1]
            new_offset = state.get('traits_scroll_offset_y', 0) - mouse_delta_y
            state['traits_scroll_offset_y'] = max(0, min(new_offset, state.get('traits_max_scroll', 0)))

        elif state.get('is_scrolling_chosen_content'):
            mouse_delta_y = mouse_pos[1] - state['chosen_content_drag_last_y']
            state['chosen_content_drag_last_y'] = mouse_pos[1]
            new_offset = state.get('chosen_scroll_offset_y', 0) - mouse_delta_y
            state['chosen_scroll_offset_y'] = max(0, min(new_offset, state.get('chosen_max_scroll', 0)))

        elif state.get('is_scrolling_prof_content'):
            mouse_delta_y = mouse_pos[1] - state['prof_content_drag_last_y']
            state['prof_content_drag_last_y'] = mouse_pos[1]
            new_offset = state.get('prof_scroll_offset_y', 0) - mouse_delta_y
            state['prof_scroll_offset_y'] = max(0, min(new_offset, state.get('prof_max_scroll', 0)))

def run_player_setup(game):
    scale = UI_SCALE
    def S(val): return int(val * scale)

    if 'base_data' not in game.player_setup_state:
        state = game.player_setup_state
        try:
            state['base_data'], trait_names = core.data.player_json_parser.parse_player_data()
        except Exception as e:
            print(f"FATAL: Could not parse player.json: {e}")
            game.running = False
            return
        state['all_traits'] = TRAIT_DEFINITIONS
        state['chosen_traits'] = []
        _update_available_traits(state)
        state['final_stats'] = state['base_data']['stats'].copy()
        state['final_attrs'] = state['base_data']['attributes'].copy()
        
        state['stats_scroll_offset_y'] = 0; state['stats_content_rect'] = None; state['stats_line_height'] = S(25); state['stats_max_scroll'] = 0
        state['traits_scroll_offset_y'] = 0; state['traits_content_rect'] = None; state['traits_line_height'] = S(35); state['traits_max_scroll'] = 0
        state['chosen_scroll_offset_y'] = 0; state['chosen_content_rect'] = None; state['chosen_max_scroll'] = 0; state['is_dragging_chosen_scrollbar'] = False; state['chosen_scroll_drag_last_y'] = 0
        state['is_dragging_stats_scrollbar'] = False; state['stats_scroll_drag_last_y'] = 0
        state['is_dragging_traits_scrollbar'] = False; state['traits_scroll_drag_last_y'] = 0
        state['total_trait_cost'] = 0
        state['is_scrolling_stats_content'] = False; state['stats_content_drag_last_y'] = 0
        state['is_scrolling_traits_content'] = False; state['traits_content_drag_last_y'] = 0
        state['is_scrolling_chosen_content'] = False; state['chosen_content_drag_last_y'] = 0
        state['is_scrolling_prof_content'] = False; state['prof_content_drag_last_y'] = 0

        Item.load_item_templates()
        Zombie.load_templates()

        state['clothes_slots'] = ['hair', 'head','legs', 'feet', 'body','util','arms', 'hands', 'facial']
        state['clothes_colors'] = {slot: WHITE for slot in state['clothes_slots']}
        state['available_clothes'] = {slot: [] for slot in state['clothes_slots']}
        state['chosen_clothes'] = {slot: "None" for slot in state['clothes_slots']}
        state['clothing_sprites'] = {}

        state['clothing_face_sprites'] = {}
        preview_s = S(112)

        for item_name, template in ITEM_TEMPLATES.items():
            if template.get('type') == 'cloth':
                slot = template.get('properties', {}).get('slot', {}).get('value')
                if slot == 'hand': slot = 'hands'
                if slot in state['available_clothes']:
                    if template.get('builder', False) and not item_name.startswith("Empty"):
                        state['available_clothes'][slot].append(item_name)

                    sprite_file = template.get('properties', {}).get('sprite', {}).get('file')
                    if sprite_file:
                        try:
                            primary_path = os.path.join(SPRITE_PATH, "clothes", sprite_file)
                            path = mod_manager.get_override_path(primary_path)
                            if os.path.exists(path):
                                img = pygame.image.load(path).convert_alpha()
                                state['clothing_sprites'][item_name] = pygame.transform.scale(img, (preview_s, preview_s))
                        except Exception as e:
                            print(f"Error loading cloth {item_name}: {e}")

                    face_file = template.get('properties', {}).get('face', {}).get('file')
                    if face_file:
                        try:
                            clean_f = str(face_file).replace("../", "").replace("\\", "/").lstrip("/")
                            f_path = mod_manager.get_override_path(os.path.join(SPRITE_PATH, "clothes", clean_f))
                            if not os.path.exists(f_path):
                                f_path = mod_manager.get_override_path(os.path.join(SPRITE_PATH, clean_f))
                            if os.path.exists(f_path):
                                f_img = pygame.image.load(f_path).convert_alpha()
                                state['clothing_face_sprites'][item_name] = pygame.transform.scale(f_img, (preview_s, preview_s))
                        except Exception as e:
                            print(f"Error loading cloth face {item_name}: {e}")

        for slot in state['available_clothes']: state['available_clothes'][slot].insert(0, "None")

        try:
            sprite_path = state['base_data']['visuals']['sprite']
            sprite_img = pygame.image.load(mod_manager.get_override_path(SPRITE_PATH + sprite_path)).convert_alpha()
            state['player_sprite_large'] = pygame.transform.scale(sprite_img, (preview_s, preview_s))
        except Exception:
            state['player_sprite_large'] = pygame.Surface((preview_s, preview_s), pygame.SRCALPHA); state['player_sprite_large'].fill(BLUE)

        face_spec = state.get('base_data', {}).get('visuals', {}).get('face') or 'player_face.png'
        clean_face = str(face_spec).replace("\\", "/").lstrip("/")
        if clean_face.startswith("player/"):
            clean_face = clean_face[len("player/"):]
        face_candidates = [
            mod_manager.get_override_path(os.path.join(SPRITE_PATH, "player", clean_face)),
            mod_manager.get_override_path(os.path.join(SPRITE_PATH, clean_face)),
            mod_manager.get_override_path(os.path.join(SPRITE_PATH, "player", "player_face.png")),
        ]
        state['player_face_large'] = None
        for fpath in face_candidates:
            if os.path.exists(fpath):
                try:
                    f_img = pygame.image.load(fpath).convert_alpha()
                    state['player_face_large'] = pygame.transform.scale(f_img, (preview_s, preview_s))
                    break
                except Exception as e:
                    print(f"Error loading player face sprite {fpath}: {e}")
        if state['player_face_large'] is None:
            state['player_face_large'] = state['player_sprite_large']
            
        state['player_name'] = fake.name()
        state['name_input_active'] = False
        # state['world_seed'] = "".join(str(random.randint(0, 9)) for _ in range(12))

        state['seed_input_active'] = False
        state['preset_list'] = ["None"]
        state['selected_preset'] = "None"
        state['preset_dropdown_active'] = False
        state['preset_scroll_y'] = 0
        state['preset_max_scroll'] = 0
        state['is_dragging_preset_scrollbar'] = False
        state['preset_scroll_drag_last_y'] = 0
        state['preset_list_rect'] = None
        _load_presets(state)

        # CHANGED: Default tab is now World!
        if 'current_tab' not in state:
            #state['current_tab'] = 'World'
            state['current_tab'] = 'SelectWorld'

        if not getattr(game, 'is_client', False):
            respawn_folder = state.get('respawn_save_folder')
            if respawn_folder:
                respawn_world_path = os.path.join(get_writable_dir(), "data.rot", "save", "game", respawn_folder, "world.json")
                if os.path.exists(respawn_world_path):
                    state['world_data'] = load_config_data(respawn_world_path)
                else:
                    state['world_data'] = load_config_data(core.data.config.get_world_config_path("world"))
            else:
                state['world_data'] = load_config_data(core.data.config.get_world_config_path("world"))
        else:
            state['world_data'] = {}
        state['world_scroll_y'] = 0
        state['world_max_scroll'] = 0
        state['is_dragging_world_scrollbar'] = False 
        state['world_scroll_drag_last_y'] = 0        
        state['active_setting'] = None
        state['config_dd_active'] = False
        
        state['prof_scroll_offset_y'] = 0 
        state['prof_content_rect'] = None 
        state['prof_max_scroll'] = 0 
        state['is_dragging_prof_scrollbar'] = False 
        state['prof_scroll_drag_last_y'] = 0

        state['config_preset_list'] = ["world"] 
        state['selected_config_preset'] = 'world'
        state['world_preset_name'] = 'world'
        from core.ui.helpers.world import _load_world_presets
        _load_world_presets(state)

    state = game.player_setup_state
    mouse_pos = game._get_scaled_mouse_pos()
    
    game.game_screen.fill(DARK_GRAY)
    
    sidebar_width = S(150)
    btn_h = S(40)
    
    center_offset_x = (GAME_WIDTH - S(1280)) // 2
    center_offset_y = (GAME_HEIGHT - S(720)) // 2
    
    base_x = S(10) + center_offset_x
    base_y = S(30) + center_offset_y
    
    # REORDERED BUTTONS
    world_btn = pygame.Rect(base_x, base_y, sidebar_width, btn_h)
    player_btn = pygame.Rect(base_x, base_y + S(60), sidebar_width, btn_h)
    back_btn = pygame.Rect(base_x, GAME_HEIGHT - S(91) - center_offset_y, sidebar_width, btn_h)

    is_respawn = bool(state.get('respawn_save_folder'))
    if state['current_tab'] not in ('SelectWorld', 'SelectCharacter'):
        is_client = getattr(game, 'is_client', False)

        if not is_client and not is_respawn:
            is_world_active = (state['current_tab'] == 'World')
            is_world_hovered = world_btn.collidepoint(mouse_pos)
            s_col = GRAY_80 if (is_world_active or is_world_hovered) else GRAY_60
            pygame.draw.rect(game.game_screen, s_col, world_btn, border_radius=4)
            world_txt = font_12.render(tr('tab', "World"), False, WHITE)
            game.game_screen.blit(world_txt, world_txt.get_rect(center=world_btn.center))

        is_player_active = (state['current_tab'] == 'Player')
        is_player_hovered = player_btn.collidepoint(mouse_pos)
        p_col = GRAY_80 if (is_player_active or is_player_hovered) else GRAY_60
        pygame.draw.rect(game.game_screen, p_col, player_btn, border_radius=4)
        player_txt = font_12.render(tr('tab', "Player"), False, WHITE)
        game.game_screen.blit(player_txt, player_txt.get_rect(center=player_btn.center))

        is_back_hovered = back_btn.collidepoint(mouse_pos)
        b_col = GRAY_80 if is_back_hovered else GRAY_60
        pygame.draw.rect(game.game_screen, b_col, back_btn, border_radius=4)
        back_txt = font_12.render(tr('ui', "Back"), False, WHITE)
        txt_rect = back_txt.get_rect(center=back_btn.center)
        game.game_screen.blit(back_txt, txt_rect)

    clickable_rects = {}
    if state['current_tab'] == 'SelectWorld':
        clickable_rects = draw_select_world_screen(game, state, mouse_pos)
    elif state['current_tab'] == 'SelectCharacter':
        clickable_rects = draw_select_character_screen(game, state, mouse_pos)
    elif state['current_tab'] == 'Player':
        clickable_rects = _draw_player_build_screen(game, state, mouse_pos)
    else:
        clickable_rects = _draw_world_screen(game, state, mouse_pos)

    # --- BUTTON HOVER SOUND TRACKER FOR SETUP SCREENS ---
    if state['current_tab'] not in ('SelectWorld', 'SelectCharacter'):
        setup_buttons = [player_btn, back_btn]
        if not getattr(game, 'is_client', False) and not is_respawn:
            setup_buttons.append(world_btn)

        for k in ['start_button', 'save_button', 'delete_button', 'random_button', 'load_dropdown_button', 'next_tab']:
            b = clickable_rects.get(k)
            if b: setup_buttons.append(b)

        if 'sex_buttons' in clickable_rects:
            setup_buttons.extend(clickable_rects['sex_buttons'].values())

        if 'gear_cycle_buttons' in clickable_rects:
            setup_buttons.extend(clickable_rects['gear_cycle_buttons'].values())

        if 'slot_color_buttons' in clickable_rects:
            setup_buttons.extend(clickable_rects['slot_color_buttons'].values())

        for item in clickable_rects.get('add_trait', []):
            setup_buttons.append(item[1])
        for item in clickable_rects.get('remove_trait', []):
            setup_buttons.append(item[1])
        for item in clickable_rects.get('world_bools', []):
            setup_buttons.append(item[2])
        for item in clickable_rects.get('world_cycles', []):
            setup_buttons.append(item[2])

        setup_buttons = [b for b in setup_buttons if b is not None]
        hovered_idx = None
        for idx, b_rect in enumerate(setup_buttons):
            if b_rect.collidepoint(mouse_pos):
                hovered_idx = idx
                break

        if hovered_idx is not None and hovered_idx != getattr(game, '_setup_hovered_btn_idx', None):
            if hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_hover()
        game._setup_hovered_btn_idx = hovered_idx
    # ----------------------------------------------------
    
    for event in game.get_events():
        event_pos = mouse_pos
        if hasattr(event, 'pos'):
            event_pos = event.pos
            
        if getattr(game, 'joystick_handler', None):
            game.joystick_handler.process_event(event)
            
        if event.type == pygame.QUIT:
            delete_pending_world_save(game, state)
            game.running = False
            return
            
        if event.type == pygame.MOUSEBUTTONDOWN and getattr(event, 'button', 1) == 1:
            if state['current_tab'] not in ('SelectWorld', 'SelectCharacter'):
                if not is_client and not is_respawn and world_btn.collidepoint(event_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    state['current_tab'] = 'World'
                    continue

                if player_btn.collidepoint(event_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    state['current_tab'] = 'Player'
                    continue

                if back_btn.collidepoint(event_pos):
                    if hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    if is_respawn:
                        game.current_save_folder_name = None
                        game.game_state = 'MENU'
                    elif state['current_tab'] == 'Player' and state.get('chosen_mode') == 'sandbox':
                        state['current_tab'] = 'World'
                    elif state['current_tab'] == 'World':
                        delete_pending_world_save(game, state)
                        if state.get('chosen_mode') == 'sandbox':
                            game.game_state = 'MENU'
                        else:
                            state['current_tab'] = 'SelectWorld'
                    else:
                        state['current_tab'] = 'SelectCharacter'
                    continue

        if state['current_tab'] == 'SelectWorld':
            handle_select_world_events(game, state, event, event_pos, clickable_rects)
        elif state['current_tab'] == 'SelectCharacter':
            handle_select_character_events(game, state, event, event_pos, clickable_rects)
        elif state['current_tab'] == 'World':
            handle_world_events(game, state, event, event_pos, clickable_rects)
        else:
            handle_player_events(game, state, event, event_pos, clickable_rects)

    game._update_screen()

def _load_presets(state):
    preset_dir = os.path.join(get_writable_dir(), "data.rot", "save", "player")
    if not os.path.exists(preset_dir):
        os.makedirs(preset_dir, exist_ok=True)
    
    presets = ["None"]
    try:
        files = [f for f in os.listdir(preset_dir) if f.endswith('.json')]
        presets.extend([f[:-5] for f in sorted(files)])
    except Exception as e:
        print(f"Error loading presets: {e}")
        
    state['preset_list'] = presets

def _save_preset(state):
    player_name = state.get('player_name')
    if not player_name or player_name == "Survivor" or player_name == tr('ui', 'Survivor'):
        print("Cannot save preset with default name.")
        return 

    preset_dir = os.path.join(get_writable_dir(), "data.rot", "save", "player")
    os.makedirs(preset_dir, exist_ok=True)
    filepath = os.path.join(preset_dir, f"{player_name}.json")

    preset_dict = {
        "preset": {
            "name": player_name,
            "sex": state['base_data'].get('sex', 'Male'),
            "traits": list(state.get('chosen_traits', [])),
            "clothes": dict(state.get('chosen_clothes', {})),
            "clothes_colors": {
                slot: list(col) for slot, col in state.get('clothes_colors', {}).items()
            }
        }
    }

    try:
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(preset_dict, f, indent=2)
            
        print(f"Preset saved: {filepath}")
        _load_presets(state) 
        state['selected_preset'] = player_name 
    except Exception as e:
        print(f"Error saving preset: {e}")

def _load_preset(state):
    preset_name = state.get('selected_preset')
    if not preset_name or preset_name == "None":
        return

    filepath = os.path.join(get_writable_dir(), "data.rot", "save", "player", f"{preset_name}.json")
    if not os.path.exists(filepath):
        print(f"Error: Preset file not found: {filepath}")
        return

    try:
        with open(filepath, "r", encoding="utf-8") as f:
            raw = json.load(f)
        p_data = raw.get('preset', raw)

        if 'name' in p_data:
            state['player_name'] = p_data['name']
        if 'sex' in p_data:
            state['base_data']['sex'] = p_data['sex']
        if 'traits' in p_data:
            state['chosen_traits'] = list(p_data['traits'])
            _update_available_traits(state)

        if 'clothes' in p_data:
            for slot, item_name in p_data['clothes'].items():
                if slot in state['chosen_clothes']:
                    state['chosen_clothes'][slot] = item_name

        if 'clothes_colors' in p_data:
            for slot, col in p_data['clothes_colors'].items():
                if isinstance(col, (list, tuple)) and len(col) >= 3:
                    state['clothes_colors'][slot] = tuple(int(c) for c in col[:3])

        print(f"Preset loaded: {preset_name}")
    except Exception as e:
        print(f"Error parsing preset JSON {filepath}: {e}")

def _delete_preset(state):
    preset_name = state.get('selected_preset')
    if not preset_name or preset_name == "None":
        print("No preset selected to delete.")
        return

    filepath = os.path.join(get_writable_dir(), "data.rot", "save", "player", f"{preset_name}.json")
    if not os.path.exists(filepath):
        print(f"Error: Preset file not found: {filepath}")
        return
        
    try:
        os.remove(filepath)
        print(f"Preset deleted: {preset_name}")
        _load_presets(state) 
        state['selected_preset'] = "None"
    except Exception as e:
        print(f"Error deleting preset: {e}")

def _randomize_character(state):
    print("Generating random character...")
    
    state['base_data']['sex'] = random.choice(['Male', 'Female'])
    if state['base_data']['sex'] == 'Male':
        state['player_name'] = fake.name_male()
    else:
        state['player_name'] = fake.name_female()
 
    all_profs = [t for t in state['all_traits'] if state['all_traits'][t].get('is_profession')]
    all_traits = [t for t in state['all_traits'] if not state['all_traits'][t].get('is_profession')]
    
    new_traits = []
    
    if all_profs:
        chosen_prof = random.choice(all_profs)
        new_traits.append(chosen_prof)
        disabled_ids = state['all_traits'][chosen_prof].get('conflicts', [])
        all_traits = [t for t in all_traits if t not in disabled_ids]
    
    pos_traits = [t for t in all_traits if state['all_traits'][t]['cost'] > 0]
    neg_traits = [t for t in all_traits if state['all_traits'][t]['cost'] < 0]
    
    num_pos = random.randint(1, 2)
    num_neg = random.randint(0, 1)
    
    if pos_traits: new_traits.extend(random.sample(pos_traits, min(num_pos, len(pos_traits))))
    if neg_traits: new_traits.extend(random.sample(neg_traits, min(num_neg, len(neg_traits))))
    
    state['chosen_traits'] = new_traits
    _update_available_traits(state)
    
    available_clothes = state['available_clothes']
    chosen_clothes = {}
    available_colors = list(CLOTHING_COLORS)
    random.shuffle(available_colors)
    
    for slot, options in available_clothes.items():
        if options:
            if slot == 'facial' and state['base_data']['sex'] == 'Female':
                chosen_item = "None"
            else:
                valid_options = options
                if slot in ['body', 'legs', 'feet']:
                    valid_options = [opt for opt in options if opt != "None"]
                    if not valid_options: valid_options = options
                        
                chosen_item = random.choice(valid_options)
                
            chosen_clothes[slot] = chosen_item
            
            if slot in VALID_COLOR_ITEMS and chosen_item in VALID_COLOR_ITEMS[slot]:
                if available_colors:
                    state['clothes_colors'][slot] = available_colors.pop()
                else:
                    state['clothes_colors'][slot] = random.choice(CLOTHING_COLORS)
            else:
                state['clothes_colors'][slot] = WHITE
        else:
            chosen_clothes[slot] = "None"
            state['clothes_colors'][slot] = WHITE
            
    state['chosen_clothes'] = chosen_clothes
    state['selected_preset'] = "None"