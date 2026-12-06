import pygame
import os
import xml.etree.ElementTree as ET
import core.data.config
from core.data.config import *
from datetime import datetime
from core.data.localization import tr
from core.systems.mod_manager import mod_manager

_logo_img = None
_language_cache = None
_help_img_menu = None
_controls_img_menu = None  # NEW: global for the controls icon

def get_available_languages():
    global _language_cache
    if _language_cache is not None:
        return _language_cache
    
    _language_cache = []
    xml_path = os.path.join(BASE_DIR, 'data.rot', 'lib', 'lang', 'languages.xml')
    
    if os.path.exists(xml_path):
        try:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            for lang_node in root.findall('language'):
                name = lang_node.get('name')
                props = lang_node.find('properties')
                if props is not None:
                    sprite_node = props.find('sprite')
                    wip_node = props.find('wip')
                    
                    sprite_file = sprite_node.get('file') if sprite_node is not None else None
                    wip_val = wip_node.get('value').lower() == 'true' if wip_node is not None else False
                    
                    if sprite_file:
                        full_path = os.path.join(BASE_DIR, 'data.rot', 'lib', 'sprites', 'ui', sprite_file)
                        _language_cache.append({'name': name, 'sprite_path': full_path, 'wip': wip_val, 'img': None})
        except Exception as e:
            print(f"Error parsing languages.xml: {e}")
    
    if not _language_cache:
        _language_cache = [
            {'name': 'en_US', 'sprite_path': os.path.join(BASE_DIR, 'data.rot', 'lib', 'sprites', 'ui', 'lang_en.png'), 'wip': False, 'img': None},
            {'name': 'pt_BR', 'sprite_path': os.path.join(BASE_DIR, 'data.rot', 'lib', 'sprites', 'ui', 'lang_pt_BR.png'), 'wip': True, 'img': None}
        ]
            
    for lang in _language_cache:
        try:
            o_path = mod_manager.get_override_path(lang['sprite_path'])
            if os.path.exists(o_path):
                img = pygame.image.load(o_path).convert_alpha()
                lang['img'] = pygame.transform.scale(img, (int(32 * UI_SCALE), int(24 * UI_SCALE)))
        except Exception:
            pass
            
    return _language_cache

def draw_btn(surface, rect, text, mouse_pos, enabled=True):
    is_hovered = rect.collidepoint(mouse_pos)
    
    if not enabled:
        bg_color = GRAY_40
        text_color = GRAY
    else:
        bg_color = GRAY_80 if is_hovered else GRAY_60
        text_color = WHITE

    pygame.draw.rect(surface, bg_color, rect, border_radius=6)

    txt_surf = font_16.render(text, False, text_color)
    txt_rect = txt_surf.get_rect(center=rect.center)
    surface.blit(txt_surf, txt_rect)

def draw_menu(screen, mouse_pos, has_save=False, lang_dd_open=False, lang_dd_scroll=0):
    scale = UI_SCALE
    def S(val): return int(val * scale)

    center_offset_x = (GAME_WIDTH - S(1280)) // 2
    center_offset_y = (GAME_HEIGHT - S(720)) // 2

    global _logo_img, _help_img_menu, _controls_img_menu
    screen.fill(DARK_GRAY)

    
    try:
        if _logo_img is None:
            logo_path = mod_manager.get_override_path(os.path.join(BASE_DIR, 'data.rot', 'icons', 'logo.png'))
            _logo_img = pygame.image.load(logo_path).convert_alpha()
            target_w = S(500)
            scale_factor = target_w / _logo_img.get_width()
            target_h = int(_logo_img.get_height() * scale_factor)
            _logo_img = pygame.transform.scale(_logo_img, (target_w, target_h))
    except Exception:
        _logo_img = None
        
    try:
        if _help_img_menu is None:
            help_path = mod_manager.get_override_path(os.path.join(BASE_DIR, 'data.rot', 'lib', 'sprites', 'ui', 'help.png'))
            _help_img_menu = pygame.image.load(help_path).convert_alpha()
            _help_img_menu = pygame.transform.scale(_help_img_menu, (S(32), S(32)))
    except Exception as e:
        pass

    try:
        if _controls_img_menu is None:
            controls_path = mod_manager.get_override_path(os.path.join(BASE_DIR, 'data.rot', 'lib', 'sprites', 'ui', 'controls.png'))
            _controls_img_menu = pygame.image.load(controls_path).convert_alpha()
            _controls_img_menu = pygame.transform.scale(_controls_img_menu, (S(32), S(32)))
    except Exception as e:
        pass

    center_x = GAME_WIDTH // 2

    if _logo_img:
        logo_rect = _logo_img.get_rect(center=(center_x, center_offset_y + S(216)))
        screen.blit(_logo_img, logo_rect)
    else:
        title_text = font_16.render("Bit Rot", False, RED)
        title_rect = title_text.get_rect(center=(center_x, center_offset_y + S(180)))
        screen.blit(title_text, title_rect)

    btn_width = S(400)
    btn_height = S(50)
    spacing = S(20)
    
    start_y = center_offset_y + S(396) 

    load_rect = pygame.Rect(center_x - btn_width // 2, start_y, btn_width, btn_height)
    draw_btn(screen, load_rect, tr('ui', "Load Game"), mouse_pos, enabled=has_save)

    split_width = (btn_width - spacing) // 2

    start_rect = pygame.Rect(center_x - btn_width // 2, load_rect.bottom + spacing, split_width, btn_height)
    sandbox_rect = pygame.Rect(start_rect.right + spacing, load_rect.bottom + spacing, split_width, btn_height)

    draw_btn(screen, start_rect, tr('ui', "New Game"), mouse_pos)
    draw_btn(screen, sandbox_rect, tr('ui', "Sandbox"), mouse_pos)

    settings_rect = pygame.Rect(center_x - btn_width // 2, start_rect.bottom + spacing, split_width, btn_height)
    quit_rect = pygame.Rect(settings_rect.right + spacing, start_rect.bottom + spacing, split_width, btn_height)

    draw_btn(screen, settings_rect, tr('ui', "Preferences"), mouse_pos)
    draw_btn(screen, quit_rect, tr('ui', "Quit"), mouse_pos)

    current_year = datetime.now().year
    footer_str = f"Bit Rot - All Rights Reserved - 2025 - {current_year} | version: {GAME_VERSION}"
    footer_text = font_12.render(footer_str, False, GRAY)
    footer_rect = footer_text.get_rect(center=(center_x, center_offset_y + S(700)))
    screen.blit(footer_text, footer_rect)

    help_rect = None
    controls_rect = None

    # Draw Help Icon
    if _help_img_menu:
        help_bg_rect = pygame.Rect(0, 0, S(48), S(48))
        help_bg_rect.bottomleft = (center_offset_x + S(20), center_offset_y + S(700)) 
        
        is_hovered_help = help_bg_rect.collidepoint(mouse_pos)
        bg_color = GRAY_80 if is_hovered_help else GRAY_60
        
        pygame.draw.rect(screen, bg_color, help_bg_rect, border_radius=6)
        pygame.draw.rect(screen, GRAY_40, help_bg_rect, width=1, border_radius=6)
        
        img_rect = _help_img_menu.get_rect(center=help_bg_rect.center)
        screen.blit(_help_img_menu, img_rect)
        
        help_rect = help_bg_rect 

    # Draw Controls Icon next to Help Icon
    if _controls_img_menu:
        controls_bg_rect = pygame.Rect(0, 0, S(48), S(48))
        if help_rect:
            controls_bg_rect.bottomleft = (help_rect.right + S(10), help_rect.bottom)
        else:
            controls_bg_rect.bottomleft = (center_offset_x + S(20), center_offset_y + S(700))
            
        is_hovered_controls = controls_bg_rect.collidepoint(mouse_pos)
        bg_color = GRAY_80 if is_hovered_controls else GRAY_60
        
        pygame.draw.rect(screen, bg_color, controls_bg_rect, border_radius=6)
        pygame.draw.rect(screen, GRAY_40, controls_bg_rect, width=1, border_radius=6)
        
        img_rect = _controls_img_menu.get_rect(center=controls_bg_rect.center)
        screen.blit(_controls_img_menu, img_rect)
        
        controls_rect = controls_bg_rect

    enabled_langs = mod_manager.get_enabled_languages()
    cur_lang = core.data.config.GAME_LANGUAGE
    active_lang_entry = next(
        (l for l in enabled_langs if l['code'].lower() == str(cur_lang).lower()),
        enabled_langs[0]
    )
    if active_lang_entry['code'].lower() != str(cur_lang).lower():
        core.data.config.save_language_to_config(active_lang_entry['code'])
        import core.data.localization as localization
        localization.load_language(active_lang_entry['code'])

    dd_w, dd_h = S(150), S(32)
    dd_rect = pygame.Rect(0, 0, dd_w, dd_h)
    dd_rect.topright = (center_offset_x + S(1260), center_offset_y + S(20))

    lbl_surf = font_12.render(f"{tr('ui', 'Language')}:", False, GRAY_180)
    screen.blit(lbl_surf, lbl_surf.get_rect(midright=(dd_rect.left - S(10), dd_rect.centery)))

    is_dd_hover = dd_rect.collidepoint(mouse_pos)
    dd_bg = GRAY_80 if (is_dd_hover or lang_dd_open) else GRAY_60
    dd_border = YELLOW if lang_dd_open else (WHITE if is_dd_hover else GRAY_40)
    pygame.draw.rect(screen, dd_bg, dd_rect, border_radius=6)
    pygame.draw.rect(screen, dd_border, dd_rect, width=1, border_radius=6)

    cur_txt_surf = font_12.render(active_lang_entry['label'], False, YELLOW if lang_dd_open else WHITE)
    cur_txt_rect = cur_txt_surf.get_rect(midleft=(dd_rect.x + S(12), dd_rect.centery))
    screen.blit(cur_txt_surf, cur_txt_rect)

    arrow_cx = dd_rect.right - S(14)
    if lang_dd_open:
        pygame.draw.polygon(screen, YELLOW, [
            (arrow_cx, dd_rect.centery - S(3)),
            (arrow_cx - S(5), dd_rect.centery + S(3)),
            (arrow_cx + S(5), dd_rect.centery + S(3)),
        ])
    else:
        pygame.draw.polygon(screen, WHITE, [
            (arrow_cx, dd_rect.centery + S(3)),
            (arrow_cx - S(5), dd_rect.centery - S(3)),
            (arrow_cx + S(5), dd_rect.centery - S(3)),
        ])

    popup_rect = None
    option_rects = []
    max_visible = 6
    max_scroll = max(0, len(enabled_langs) - max_visible)
    clamped_scroll = max(0, min(lang_dd_scroll, max_scroll))

    if lang_dd_open and enabled_langs:
        opt_h = S(30)
        vis_count = min(len(enabled_langs), max_visible)
        popup_h = vis_count * opt_h
        popup_rect = pygame.Rect(dd_rect.x, dd_rect.bottom + S(4), dd_rect.width, popup_h)

        pygame.draw.rect(screen, DARK_GRAY, popup_rect, border_radius=4)
        pygame.draw.rect(screen, WHITE, popup_rect, width=1, border_radius=4)

        needs_bar = len(enabled_langs) > max_visible
        opt_w = popup_rect.width - (S(10) if needs_bar else 0)

        for i in range(vis_count):
            idx = clamped_scroll + i
            if idx >= len(enabled_langs):
                break
            entry = enabled_langs[idx]
            opt_rect = pygame.Rect(popup_rect.x, popup_rect.y + i * opt_h, opt_w, opt_h)
            is_opt_hover = opt_rect.collidepoint(mouse_pos)
            is_selected = (entry['code'].lower() == active_lang_entry['code'].lower())

            if is_opt_hover:
                pygame.draw.rect(screen, GRAY_70, opt_rect, border_radius=3)

            txt_col = YELLOW if is_opt_hover else (LIGHT_GREEN if is_selected else WHITE)
            opt_surf = font_12.render(entry['label'], False, txt_col)
            screen.blit(opt_surf, opt_surf.get_rect(midleft=(opt_rect.x + S(12), opt_rect.centery)))
            option_rects.append((entry['code'], opt_rect))

        if needs_bar:
            bar_x = popup_rect.right - S(8)
            bar_track = pygame.Rect(bar_x, popup_rect.y + S(3), S(5), popup_rect.height - S(6))
            pygame.draw.rect(screen, GRAY_40, bar_track, border_radius=2)
            handle_h = max(S(14), int((vis_count / len(enabled_langs)) * bar_track.height))
            pct = clamped_scroll / max(1, max_scroll)
            handle_y = bar_track.y + int(pct * (bar_track.height - handle_h))
            pygame.draw.rect(screen, GRAY_150, pygame.Rect(bar_x, handle_y, S(5), handle_h), border_radius=2)

    lang_dd_info = {
        'button_rect': dd_rect,
        'popup_rect': popup_rect,
        'option_rects': option_rects,
        'max_scroll': max_scroll
    }

    return start_rect, sandbox_rect, load_rect, settings_rect, quit_rect, lang_dd_info, help_rect, controls_rect