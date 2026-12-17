import pygame
import os
import core.data.config
from datetime import datetime
from core.data.localization import tr
from core.data.config import *

_logo_img = None

_game_over_overlay = None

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

def draw_game_over(screen, zombies_killed, days_survived, mouse_pos):
    global _logo_img, _game_over_overlay
    scale = UI_SCALE
    def S(val): return int(val * scale)

    center_offset_x = (GAME_WIDTH - S(1280)) // 2
    center_offset_y = (GAME_HEIGHT - S(720)) // 2

    # Draw dark semi-transparent overlay over the visible world
    if _game_over_overlay is None or _game_over_overlay.get_size() != screen.get_size():
        _game_over_overlay = pygame.Surface(screen.get_size(), pygame.SRCALPHA)
        _game_over_overlay.fill(GRAY_10_OVERLAY_220)

    screen.blit(_game_over_overlay, (0, 0))
    
    global _logo_img
    try:
        if _logo_img is None:
            logo_path = os.path.join(BASE_DIR, 'data.rot', 'icons', 'logo.png')
            _logo_img = pygame.image.load(logo_path).convert_alpha()
            logo_w = S(500)
            logo_h = int(_logo_img.get_height() * (logo_w / _logo_img.get_width()))
            _logo_img = pygame.transform.scale(_logo_img, (logo_w, logo_h))
    except Exception:
        _logo_img = None

    center_x = GAME_WIDTH // 2

    if _logo_img:
        title_rect = _logo_img.get_rect(center=(center_x, center_offset_y + S(180)))
        screen.blit(_logo_img, title_rect)
    else:
        title_text = font_16.render(tr('ui', "YOU ROTTED"), False, RED)
        title_rect = title_text.get_rect(center=(center_x, center_offset_y + S(180)))
        screen.blit(title_text, title_rect)

    score_text = font_16.render(f"{tr('ui', 'Rotters Dead:')} {zombies_killed}", False, WHITE)
    score_rect = score_text.get_rect(center=(center_x, center_offset_y + S(324)))
    screen.blit(score_text, score_rect)
    
    days_text = font_16.render(f"{tr('ui', 'Days Survived:')} {days_survived}", False, WHITE)
    days_rect = days_text.get_rect(center=(center_x, center_offset_y + S(350)))
    screen.blit(days_text, days_rect)

    btn_width = S(400)
    btn_height = S(50)
    spacing = S(15)
    start_y = center_offset_y + S(390)

    can_respawn = not getattr(core.data.config, 'PERMADEATH', False)
    respawn_rect = pygame.Rect(center_x - btn_width // 2, start_y, btn_width, btn_height)
    draw_btn(screen, respawn_rect, tr('ui', "New Character"), mouse_pos, enabled=can_respawn)

    menu_rect = pygame.Rect(center_x - btn_width // 2, respawn_rect.bottom + spacing, btn_width, btn_height)
    draw_btn(screen, menu_rect, tr('ui', "Back to Menu"), mouse_pos)

    current_year = datetime.now().year
    footer_str = f"Bit Rot - All Rights Reserved - 2025 - {current_year} | version: {GAME_VERSION}"
    footer_text = font_12.render(footer_str, False, GRAY)
    footer_rect = footer_text.get_rect(center=(center_x, center_offset_y + S(700)))
    screen.blit(footer_text, footer_rect)

    return respawn_rect, menu_rect