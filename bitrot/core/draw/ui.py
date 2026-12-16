# core/draw/ui.py

import pygame
import math
import re
import os
from core.data.config import *
import core.data.config
from core.entities.animal.animal import Animal
from core.ui.inventory_modal import draw_inventory_modal, get_inventory_slot_rect, get_belt_slot_rect_in_modal, draw_belt_hud, get_belt_hud_slot_rect
from core.ui.container_modal import draw_container_view, get_container_slot_rect
from core.ui.status_modal import draw_status_modal
from core.ui.dropdown import draw_context_menu
from core.ui.nearby_modal import draw_nearby_modal
from core.ui.helpers.buttons import draw_inventory_button, draw_status_button, draw_pause_button, draw_nearby_button, draw_messages_button, draw_gear_button, draw_crafting_button, draw_help_button, draw_slots_button
from core.ui.tooltip import draw_tooltip
from core.ui.help_modal import draw_help_modal
from core.ui.gear_modal import draw_gear_modal
from core.ui.messages_modal import draw_messages_modal
from core.ui.text_modal import draw_text_modal
from core.ui.mobile_modal import draw_mobile_modal
from core.ui.alerts import draw_player_alerts
from core.ui.vehicle_modal import draw_vehicle_modal
from core.ui.crafting_modal import CraftingModal
from core.ui.mobile_map_tab import draw_big_map_modal
from core.ui.npc_dialog_modal import draw_npc_dialog_modal
from core.ui.slots_modal import draw_slots_modal
from core.ui.alias_modal import draw_alias_modal
from core.ui.write_modal import draw_write_modal
from core.systems.utils import get_player_facing_tile, get_targeted_interactable, find_nearby_containers
from core.data.localization import tr
from core.ui.helpers.keybinds import keybind_manager
from core.ui.notifications import draw_notifications
from core.events.mouse_drag import check_recursive_containment
from core.entities.item.item_helpers import (
    does_allow_liquid, get_container_available_liquid, is_container_closed_or_locked,
    get_container_liquid_capacity_units, player_has_mobile, has_app, get_active_sd_cards
)
from core.ui.mobile_map_tab import (
    generate_minimap_cache, get_fogged_minimap_surface,
    MINIMAP_PLAYER_COLOR, MINIMAP_COLORS
)

# Hardcoded default English fallbacks for interaction tooltips
DEFAULT_TOOLTIPS = {
    'inspect_container': "Open [{key}]",
    'generic_interact': "Interact [{key}]",
    'stair_interact': "Climb [{key}]",
    'interact_npc': "Talk [{key}]",
    'interact_vehicle': "Enter/Exit [{key}]",
    'engine_vehicle': "Toggle Engine [{key}]",
    'vehicle_options_rmb': "Vehicle Options [RMB]",
}

def get_topmost_modal_at(game, mouse_pos):
    """Returns the single top-most modal under mouse_pos based on z-order."""
    for modal in reversed(getattr(game, 'modals', [])):
        if modal.get('rect') and modal['rect'].collidepoint(mouse_pos):
            return modal
    return None

def is_item_allowed_in_slot(item, slot_type, index_or_name, target_obj=None):
    """Accurately checks whether an item can be legally dropped into a given slot."""
    if not item:
        return False

    is_maptile = getattr(item, 'is_maptile', False) or getattr(item, 'item_type', '') in ('maptile', 'maptile_container')
    if is_maptile:
        if slot_type == 'inventory':
            return True
        if slot_type == 'container' and target_obj and (getattr(target_obj, 'item_type', '') == 'maptile_container' or getattr(target_obj, 'is_maptile', False)):
            return True
        return False

    is_liquid = bool(getattr(item, 'liquid', False))

    if slot_type == 'belt':
        return bool(getattr(item, 'allow_belt', False)) and not is_liquid

    elif slot_type == 'inventory':
        # Liquids spill without an appropriate container
        return not is_liquid

    elif slot_type == 'gear':
        slot_name = index_or_name
        if is_liquid:
            return False
        item_slot = getattr(item, 'slot', None)
        if item_slot == 'hand':
            item_slot = 'hands'

        is_util_slot = slot_name in ['util', 'util2', 'util3']
        is_util_item = item_slot in ['util', 'util1', 'util2', 'util3']

        # Util slots ONLY accept items with id="util"
        if is_util_slot:
            return is_util_item

        # Items with id="util" cannot be placed in non-util slots
        if is_util_item:
            return False

        return item_slot == slot_name

    elif slot_type == 'container':
        if not target_obj:
            return True
        from core.entities.item.item_helpers import can_container_accept_item
        if not can_container_accept_item(target_obj, item):
            return False
        if is_liquid and does_allow_liquid(target_obj):
            avail = get_container_liquid_capacity_units(target_obj, item)
            if avail <= 0:
                return False
        return True

    elif slot_type == 'vehicle_equipment':
        if target_obj and hasattr(target_obj, 'can_equip'):
            return target_obj.can_equip(item, index_or_name)
        return False

    elif slot_type == 'npc_trade_offer':
        # Cannot trade spilled liquid or containers that have items inside them
        if getattr(item, 'liquid', False):
            return False
        if getattr(item, 'item_type', '') in ('container', 'container_disposable') or getattr(item, 'slot', '') in ['head', 'body', 'legs', 'feet', 'arms', 'hands']:
            if hasattr(item, 'inventory') and len(item.inventory) > 0:
                return False
        return True

    elif slot_type == 'npc_trade_item':
        # Player cannot drop items directly into the NPC's stock list
        return False

    elif slot_type == 'app':
        item_type = getattr(item, 'type', None) or getattr(item, 'item_type', None)
        if not item_type:
            from core.entities.item.item_data import ITEM_TEMPLATES
            tmpl = ITEM_TEMPLATES.get(getattr(item, 'name', ''))
            if tmpl:
                item_type = tmpl.get('type')
        return item_type == 'sd_card'

    return False

def get_targeted_slot_info(game, mouse_pos, dynamic_h=GAME_HEIGHT):
    """
    Finds the active slot under the mouse, strictly respecting modal z-order.
    Returns: (slot_rect, slot_type, index_or_name, target_obj) or (None, None, None, None)
    """
    top_modal = get_topmost_modal_at(game, mouse_pos)

    # 1. If mouse is over a modal, ONLY check slots inside that specific top modal
    if top_modal:
        m_type = top_modal.get('type')

        if m_type == 'inventory':
            active_tab = top_modal.get('active_tab', 'Inventory')
            if active_tab == 'Inventory':
                for i in range(15):
                    slot = get_inventory_slot_rect(i, top_modal['position'])
                    if slot.collidepoint(mouse_pos):
                        return slot, 'inventory', i, None
            elif active_tab in top_modal.get('container_mapping', {}):
                c = top_modal['container_mapping'][active_tab]
                if c:
                    pos = (top_modal['rect'].x, top_modal['rect'].y + 40)
                    for i in range(c.capacity or 0):
                        slot = get_container_slot_rect(pos, i)
                        if slot.collidepoint(mouse_pos):
                            return slot, 'container', i, c

        elif m_type == 'gear':
            active_tab = top_modal.get('active_tab', 'Gear')
            if active_tab == 'Gear':
                for slot_name, slot in top_modal.get('gear_slot_rects', {}).items():
                    if slot.collidepoint(mouse_pos):
                        return slot, 'gear', slot_name, None
            elif active_tab in top_modal.get('container_mapping', {}):
                c = top_modal['container_mapping'][active_tab]
                if c:
                    pos = (top_modal['rect'].x, top_modal['rect'].y + 40)
                    for i in range(c.capacity or 0):
                        slot = get_container_slot_rect(pos, i)
                        if slot.collidepoint(mouse_pos):
                            return slot, 'container', i, c

        elif m_type == 'container':
            c = top_modal.get('item')
            if c:
                is_closed = (getattr(c, 'item_type', '') == 'maptile_container' and not getattr(c, 'is_opened', False))
                if not is_closed:
                    for i in range(c.capacity or 0):
                        slot = get_container_slot_rect(top_modal['position'], i)
                        if slot.collidepoint(mouse_pos):
                            return slot, 'container', i, c

        elif m_type == 'nearby':
            active_tab = top_modal.get('active_tab')
            c = None
            for tab_data in top_modal.get('tabs_data', []):
                if tab_data.get('label') == active_tab:
                    c = tab_data.get('container')
                    break
            content_rect = top_modal.get('content_rect')
            if c and content_rect:
                is_closed = is_container_closed_or_locked(c, game.player)
                if not is_closed:
                    for i in range(c.capacity or 0):
                        slot = get_container_slot_rect(content_rect.topleft, i)
                        if slot.collidepoint(mouse_pos):
                            return slot, 'container', i, c

        elif m_type == 'vehicle':
            active_tab = top_modal.get('active_tab')
            if active_tab == 'Mechanics':
                for slot_name, slot in top_modal.get('equipment_rects', {}).items():
                    if slot.collidepoint(mouse_pos):
                        return slot, 'vehicle_equipment', slot_name, top_modal.get('vehicle')

        elif m_type == 'npc_dialog':
            if top_modal.get('active_tab_index') == 2:  # Trade Tab
                drop_zone = top_modal.get('trade_drop_zone_rect')
                if drop_zone and drop_zone.collidepoint(mouse_pos):
                    return drop_zone, 'npc_trade_offer', 0, None

                content_rect = top_modal.get('content_rect')
                if content_rect and content_rect.collidepoint(mouse_pos):
                    for slot_info in top_modal.get('trade_slot_rects', []):
                        if slot_info['rect'].collidepoint(mouse_pos):
                            return slot_info['rect'], 'npc_trade_item', slot_info['index'], slot_info['item']

        elif m_type == 'mobile':
            if top_modal.get('active_tab') == 'Apps':
                for slot_data in top_modal.get('app_slot_rects', []):
                    if slot_data['rect'].collidepoint(mouse_pos):
                        return slot_data['rect'], 'app', slot_data['index'], None
        
        elif m_type == 'slots':
            for slot_data in top_modal.get('slot_rects', []):
                if slot_data['rect'].collidepoint(mouse_pos):
                    return slot_data['rect'], 'container', slot_data['index'], slot_data['container']

        # If mouse is over ANY top modal, NEVER fall through to the belt HUD underneath
        return None, None, None, None

    # 2. If NO modal is under the cursor, check the Belt HUD at the bottom of the screen
    belt_count = len(game.player.belt) if getattr(game, 'player', None) else 3
    for i in range(belt_count):
        slot = get_belt_hud_slot_rect(i, game=game, dynamic_h=dynamic_h)
        if slot.collidepoint(mouse_pos):
            return slot, 'belt', i, None

    return None, None, None, None

def get_tooltip_tr(key, default=None):
    """Returns the translation from the JSON if present, otherwise falls back to the hardcoded English text."""
    translated = tr('tooltip', key)
    if translated == key:
        return default if default is not None else DEFAULT_TOOLTIPS.get(key, key)
    return translated

def get_key_name(action):
    val = keybind_manager.kb_binds.get(action)
    if val is None: return ""
    if val < 0:
        btn_num = -val
        if btn_num == 1: return "LMB"
        elif btn_num == 2: return "MMB"
        elif btn_num == 3: return "RMB"
        else: return f"MB{btn_num}"
    else:
        name = pygame.key.name(val).upper()
        if name == "SPACE": return "SPACE"
        if name == "LEFT SHIFT": return "LSHIFT"
        if name == "LEFT CTRL": return "LCTRL"
        if name == "RETURN": return "ENTER"
        return name

def _draw_tt(game, tip, x, y, center_align=False, dynamic_h=GAME_HEIGHT):
    """Helper to render interaction tooltips"""
    if isinstance(tip, str):
        lines = tip.split('\n')
        max_w = max((font_12.render(line, False, WHITE).get_width() for line in lines), default=0)
        tt_w, tt_h = max_w + 10, len(lines) * 20 + 10
        if center_align: 
            x -= tt_w // 2
        else: 
            x, y = min(x, GAME_WIDTH - tt_w - 5), min(y, dynamic_h - tt_h - 5)
        
        tip_bg = pygame.Surface((tt_w, tt_h), pygame.SRCALPHA)
        tip_bg.fill(BLACK_OVERLAY_220)
        game.game_screen.blit(tip_bg, (x, y))
        pygame.draw.rect(game.game_screen, WHITE, pygame.Rect(x, y, tt_w, tt_h), 1)
        for i, line in enumerate(lines):
            ls = font_12.render(line, False, WHITE)
            lx = x + (tt_w//2 - ls.get_width()//2 if center_align else 5)
            game.game_screen.blit(ls, (lx, y + 5 + i*20))
            
    elif isinstance(tip, dict) and tip.get('type') == 'vehicle':
        if not hasattr(game, 'vehicle_icons'):
            game.vehicle_icons = {}
            icon_paths = {
                'fuel': SPRITE_PATH + '/items/car_fuel/car_fuel_unit.png',
                'motor': SPRITE_PATH + '/items/car_motor/car_motor.png',
                'power': SPRITE_PATH + '/items/car_battery/car_battery.png',
                'tires': SPRITE_PATH + '/items/car_tire/car_tire.png',
                'key': SPRITE_PATH + '/items/car_key/car_key_pickup.png'
            }
            for k, path in icon_paths.items():
                try: game.vehicle_icons[k] = pygame.transform.scale(pygame.image.load(path).convert_alpha(), (16, 16))
                except: game.vehicle_icons[k] = None
        
        lines = tip['text_lines']
        stats_w = sum((20 if game.vehicle_icons.get(s['icon']) else font_12.render(s['text'] + ": ", False, WHITE).get_width()) + font_12.render(s['val'], False, WHITE).get_width() + 10 for s in tip['stats']) - 10
        tt_w = max(max((font_12.render(line, False, WHITE).get_width() for line in lines), default=0), stats_w) + 10
        tt_h = len(lines) * 20 + 30
        if center_align: 
            x -= tt_w // 2
        else: 
            x, y = min(x, GAME_WIDTH - tt_w - 5), min(y, dynamic_h - tt_h - 5)
        
        tip_bg = pygame.Surface((tt_w, tt_h), pygame.SRCALPHA)
        tip_bg.fill(BLACK_OVERLAY_220)
        game.game_screen.blit(tip_bg, (x, y))
        pygame.draw.rect(game.game_screen, WHITE, pygame.Rect(x, y, tt_w, tt_h), 1)
        for i, line in enumerate(lines):
            ls = font_12.render(line, False, WHITE)
            lx = x + (tt_w//2 - ls.get_width()//2 if center_align else 5)
            game.game_screen.blit(ls, (lx, y + 5 + i*20))
        
        curr_x, curr_y = x + (tt_w//2 - stats_w//2 if center_align else 5), y + 5 + len(lines)*20
        for stat in tip['stats']:
            if game.vehicle_icons.get(stat['icon']):
                game.game_screen.blit(game.vehicle_icons[stat['icon']], (curr_x, curr_y)); curr_x += 20
            else:
                ts = font_12.render(stat['text'] + ": ", False, WHITE)
                game.game_screen.blit(ts, (curr_x, curr_y + 2)); curr_x += ts.get_width()
            vs = font_12.render(stat['val'], False, WHITE)
            game.game_screen.blit(vs, (curr_x, curr_y + 2)); curr_x += vs.get_width() + 10
            
def _get_tile_border_kind(game, gx, gy):
    """Returns 'stair' or 'door_window' if tile at (gx, gy) is a stair, door, or window; else None."""
    if not game or not getattr(game, 'map_data', None):
        return None
    if not (0 <= gy < len(game.map_data) and 0 <= gx < len(game.map_data[0])):
        return None

    t_def = game.map_manager.get_tile_at(gx, gy) if hasattr(game, 'map_manager') else None
    if not t_def:
        return None
    if t_def.get('type') == 'maptile_container':
        return None
    if t_def.get('is_stair', False):
        return 'stair'

    char = str(game.map_data[gy][gx]).lower()
    name = str(t_def.get('name', '')).lower()
    if 'stair' in name or 'stair' in char:
        return 'stair'
    if (t_def.get('is_window', False) or t_def.get('is_statable', False) or
            'door' in name or 'window' in name or 'door' in char or 'window' in char):
        return 'door_window'
    return None

def _get_hovered_enemy(game, world_mouse_pos, view_radius_sq):
    """Finds a visible, alive enemy (Zombie, Animal, or Hostile NPC) under world_mouse_pos."""
    if not getattr(game, 'player', None):
        return None
    curr_layer = getattr(game, 'current_layer_index', 1)
    p_cx, p_cy = game.player.rect.center

    for z in getattr(game, 'active_zombies', game.zombies):
        if getattr(z, 'is_dead', False) or getattr(z, 'health', 0) <= 0 or getattr(z, 'type', '') == 'animal':
            continue
        if getattr(z, 'layer', 1) != curr_layer:
            continue
        if z.rect.collidepoint(world_mouse_pos):
            dx = z.rect.centerx - p_cx
            dy = z.rect.centery - p_cy
            if (dx * dx + dy * dy) <= view_radius_sq:
                return z

    animal_candidates = getattr(game, 'active_animals', [])
    if not animal_candidates:
        animal_candidates = [it for it in getattr(game, 'items_on_ground', []) if getattr(it, 'type', '') == 'animal']
    for a in animal_candidates:
        if getattr(a, 'is_dead', False) or getattr(a, 'health', 0) <= 0:
            continue
        if getattr(a, 'layer', 1) != curr_layer:
            continue
        if a.rect.collidepoint(world_mouse_pos):
            dx = a.rect.centerx - p_cx
            dy = a.rect.centery - p_cy
            if (dx * dx + dy * dy) <= view_radius_sq:
                return a

    for n in getattr(game, 'npcs', []):
        if getattr(n, 'is_dead', False) or getattr(n, 'health', 0) <= 0 or getattr(n, 'is_friendly', True):
            continue
        if getattr(n, 'layer', 1) != curr_layer:
            continue
        if n.rect.collidepoint(world_mouse_pos):
            dx = n.rect.centerx - p_cx
            dy = n.rect.centery - p_cy
            if (dx * dx + dy * dy) <= view_radius_sq:
                return n

    return None

def draw_hovers(game, surface, offset_x, offset_y, screen_rect, zoom):
    view_radius_sq = (game.player_view_radius + TILE_SIZE) ** 2
    mouse_pos = game._get_scaled_mouse_pos()
    world_mouse_pos = game.screen_to_world((mouse_pos[0] - game.viewport_left_offset, mouse_pos[1]))

    # Only draw yellow hover border for containers that are NOT vehicles
    if game.hovered_container and getattr(game.hovered_container, 'item_type', '') != 'vehicle':
        dx = game.hovered_container.rect.centerx - game.player.rect.centerx
        dy = game.hovered_container.rect.centery - game.player.rect.centery
        if (dx * dx + dy * dy) <= view_radius_sq:
            pygame.draw.rect(surface, YELLOW, game.hovered_container.rect.move(offset_x, offset_y), 1)

    is_over_ui = game.context_menu.get('active', False) or any(
        m.get('rect') and m['rect'].collidepoint(mouse_pos) for m in getattr(game, 'modals', [])
    )

    facing_x, facing_y = get_player_facing_tile(game)
    highlighted_tiles = set()

    # Show border for Window, Door, and Stair ONLY when player is facing it or hovering over it in visible radius
    if facing_x is not None:
        facing_kind = _get_tile_border_kind(game, facing_x, facing_y)
        if facing_kind:
            f_rect = pygame.Rect(facing_x * TILE_SIZE, facing_y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            f_col = PURE_ORANGE if facing_kind == 'stair' else MINT_GREEN
            pygame.draw.rect(surface, f_col, f_rect.move(offset_x, offset_y), 1)
            highlighted_tiles.add((facing_x, facing_y))

    if not is_over_ui and getattr(game, 'player', None):
        tile_gx = int(world_mouse_pos[0] // TILE_SIZE)
        tile_gy = int(world_mouse_pos[1] // TILE_SIZE)
        if (tile_gx, tile_gy) not in highlighted_tiles:
            hover_kind = _get_tile_border_kind(game, tile_gx, tile_gy)
            if hover_kind:
                tile_cx = tile_gx * TILE_SIZE + TILE_SIZE // 2
                tile_cy = tile_gy * TILE_SIZE + TILE_SIZE // 2
                dx = tile_cx - game.player.rect.centerx
                dy = tile_cy - game.player.rect.centery
                if (dx * dx + dy * dy) <= view_radius_sq:
                    h_rect = pygame.Rect(tile_gx * TILE_SIZE, tile_gy * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                    h_col = PURE_ORANGE if hover_kind == 'stair' else MINT_GREEN
                    pygame.draw.rect(surface, h_col, h_rect.move(offset_x, offset_y), 1)
                    highlighted_tiles.add((tile_gx, tile_gy))

    target = get_targeted_interactable(game)
    target_world_rect = None

    if target:
        if target['type'] in ['npc', 'vehicle', 'container', 'maptile_teleport']:
            if target['type'] == 'maptile_teleport':
                target_world_rect = pygame.Rect(target['entity'][0] * TILE_SIZE, target['entity'][1] * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            else:
                target_world_rect = target['entity'].rect
            pygame.draw.rect(surface, MINT_GREEN, target_world_rect.move(offset_x, offset_y), 1)
        elif target['type'] in ['tile', 'stair']:
            tx, ty = target['entity']
            if (tx, ty) == (facing_x, facing_y):
                target_world_rect = pygame.Rect(tx * TILE_SIZE, ty * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                if (tx, ty) not in highlighted_tiles:
                    pygame.draw.rect(surface, MINT_GREEN, target_world_rect.move(offset_x, offset_y), 1)

    return target_world_rect


def _get_mini_tile_sprite(game, char, tm_defs, tile_px=4):
    cache = getattr(game, '_hud_mini_tile_cache', None)
    if cache is None:
        cache = {}
        game._hud_mini_tile_cache = cache
    key = (char, tile_px)
    if key in cache:
        return cache[key]
    defn = tm_defs.get(char)
    if not defn or not defn.get('image'):
        cache[key] = None
        return None
    scaled = pygame.transform.smoothscale(defn['image'], (tile_px, tile_px))
    cache[key] = scaled
    return scaled

def _build_hud_gps_chunk_surface(game, chunk_w, chunk_h, ground_data, base_data, light_data, roof_data, layer_idx, map_name=None, tile_px=4):
    from core.draw.world import _is_transparent_overlay
    surf = pygame.Surface((chunk_w * tile_px, chunk_h * tile_px)).convert()
    bg_fill = MINIMAP_COLORS['void_l1'] if layer_idx == 1 else MINIMAP_COLORS['void_caves']
    surf.fill(bg_fill)

    tm_defs = game.tile_manager.definitions
    map_mgr = game.map_manager
    fallback_key = 'dirty_01' if layer_idx in (2, 3) else 'bg_grass'

    for y in range(chunk_h):
        row_g = ground_data[y] if ground_data and y < len(ground_data) else None
        row_b = base_data[y] if base_data and y < len(base_data) else None
        row_l = light_data[y] if light_data and y < len(light_data) else None
        row_r = roof_data[y] if roof_data and y < len(roof_data) else None
        py = y * tile_px

        for x in range(chunk_w):
            px = x * tile_px
            pos = (px, py)

            g_char = row_g[x] if row_g and x < len(row_g) else ''
            if g_char and g_char != ' ':
                if _is_transparent_overlay(g_char) and ground_data:
                    bg_tile = map_mgr._get_adjacent_bg(ground_data, x, y)
                    bg_img = _get_mini_tile_sprite(game, bg_tile, tm_defs, tile_px)
                    if bg_img:
                        surf.blit(bg_img, pos)
                g_img = _get_mini_tile_sprite(game, g_char, tm_defs, tile_px)
                if g_img:
                    surf.blit(g_img, pos)
                else:
                    fb_img = _get_mini_tile_sprite(game, fallback_key, tm_defs, tile_px)
                    if fb_img:
                        surf.blit(fb_img, pos)
            else:
                fb_img = _get_mini_tile_sprite(game, fallback_key, tm_defs, tile_px)
                if fb_img:
                    surf.blit(fb_img, pos)

            b_char = row_b[x] if row_b and x < len(row_b) else ''
            if b_char and b_char != ' ':
                b_img = _get_mini_tile_sprite(game, b_char, tm_defs, tile_px)
                if b_img:
                    surf.blit(b_img, pos)

            l_char = row_l[x] if row_l and x < len(row_l) else ''
            if l_char and l_char != ' ':
                l_img = _get_mini_tile_sprite(game, l_char, tm_defs, tile_px)
                if l_img:
                    surf.blit(l_img, pos)

            r_char = row_r[x] if row_r and x < len(row_r) else ''
            if r_char and r_char != ' ':
                r_img = _get_mini_tile_sprite(game, r_char, tm_defs, tile_px)
                if r_img:
                    surf.blit(r_img, pos)

    if map_name and map_name in getattr(game, 'map_states', {}) and 'barricades' in game.map_states[map_name]:
        for (gx, gy), b_data in list(game.map_states[map_name]['barricades'].items()):
            if 0 <= gx < chunk_w and 0 <= gy < chunk_h:
                b_sprite = b_data.get('sprite')
                if b_sprite:
                    scaled_b = pygame.transform.smoothscale(b_sprite, (tile_px, tile_px))
                    surf.blit(scaled_b, (gx * tile_px, gy * tile_px))

    return surf

def _get_hud_gps_world_chunk_surface(game, cgx, cgy, current_layer, chunk_sz, tile_px=4):
    from core.map.map_loader import load_map_from_file
    if not hasattr(game, '_hud_gps_world_chunk_cache'):
        game._hud_gps_world_chunk_cache = {}
    cache = game._hud_gps_world_chunk_cache
    map_folder = getattr(game.map_manager, 'map_folder', '')
    key = (map_folder, current_layer, cgx, cgy)
    if key in cache:
        return cache[key]

    prefix = f"map_L{current_layer}_{cgx}_{cgy}"
    b_file = os.path.join(map_folder, f"{prefix}_map.csv")
    g_file = os.path.join(map_folder, f"{prefix}_ground.csv")
    l_file = os.path.join(map_folder, f"{prefix}_light.csv")
    r_file = os.path.join(map_folder, f"{prefix}_roof.csv")

    b_data = load_map_from_file(b_file) if os.path.exists(b_file) else []
    g_data = load_map_from_file(g_file) if os.path.exists(g_file) else []
    l_data = load_map_from_file(l_file) if os.path.exists(l_file) else []
    r_data = load_map_from_file(r_file) if os.path.exists(r_file) else []

    if not b_data and not g_data:
        cache[key] = None
        return None

    surf = _build_hud_gps_chunk_surface(
        game, chunk_sz, chunk_sz, g_data, b_data, l_data, r_data,
        current_layer, map_name=f"{prefix}_map.csv", tile_px=tile_px
    )
    if len(cache) >= 16:
        oldest_key = next(iter(cache))
        del cache[oldest_key]
    cache[key] = surf
    return surf

def draw_mini_gps_hud(surface, game, view_right, dynamic_h, mouse_pos):
    """
    Renders an enlarged, zoomed-in live GPS minimap displaying the current game map tiles
    at the bottom right when the player carries a mobile phone and the mobile modal is closed.
    """
    player = getattr(game, 'player', None)
    if not player or not player_has_mobile(player):
        game.mini_gps_rect = None
        return None

    # Do not render if the full mobile modal is currently open
    is_mobile_modal_open = any(m.get('type') == 'mobile' for m in getattr(game, 'modals', []))
    if is_mobile_modal_open:
        game.mini_gps_rect = None
        return None

    current_layer = getattr(game, 'current_layer_index', 1)
    current_map_file = getattr(game.map_manager, 'current_map_filename', '')
    map_revision = getattr(game.map_manager, 'map_revision', 0)

    has_gps_full = has_app(game, f'gps_l{current_layer}')
    is_giant = getattr(game, 'is_giant_map', False)
    tile_px = 4

    base_data = getattr(game, 'map_data', None) or getattr(game, 'all_map_layers', {}).get(current_layer, [])
    if not base_data:
        game.mini_gps_rect = None
        return None

    cur_map_h = len(base_data)
    cur_map_w = len(base_data[0]) if cur_map_h > 0 else 0
    if cur_map_w == 0 or cur_map_h == 0:
        game.mini_gps_rect = None
        return None

    # Cache the live current chunk/map tile surface and invalidate on chunk, layer, or tile edits
    if (getattr(game, '_hud_gps_cache', None) is None or
        getattr(game, '_hud_gps_layer', None) != current_layer or
        getattr(game, '_hud_gps_map_file', None) != current_map_file or
        getattr(game, '_hud_gps_revision', None) != map_revision):

        ground_data = getattr(game, 'ground_data', None) or getattr(game, 'all_ground_layers', {}).get(current_layer, [])
        light_data = getattr(game, 'light_data', None) or getattr(game, 'all_light_layers', {}).get(current_layer, [])
        roof_data = getattr(game, 'roof_data', None) or getattr(game, 'all_roof_layers', {}).get(current_layer, [])

        game._hud_gps_cache = _build_hud_gps_chunk_surface(
            game, cur_map_w, cur_map_h,
            ground_data, base_data, light_data, roof_data,
            current_layer, map_name=current_map_file, tile_px=tile_px
        )
        game._hud_gps_layer = current_layer
        game._hud_gps_map_file = current_map_file
        game._hud_gps_revision = map_revision

    cur_chunk_surf = getattr(game, '_hud_gps_cache', None)
    if not cur_chunk_surf:
        game.mini_gps_rect = None
        return None

    # --- Enlarged Geometry (160x160 map area, 168x188 box) ---
    map_size = 160
    box_pad = 4
    header_h = 20
    box_w = map_size + (box_pad * 2)
    box_h = header_h + map_size + (box_pad * 2)

    start_x = view_right - box_w - 15
    start_y = dynamic_h - box_h - 22  # Leaves breathing room for the FPS counter below

    box_rect = pygame.Rect(start_x, start_y, box_w, box_h)
    map_rect = pygame.Rect(start_x + box_pad, start_y + header_h + box_pad, map_size, map_size)
    game.mini_gps_rect = box_rect

    is_hovered = box_rect.collidepoint(mouse_pos)

    # 1. Background Box & Border (Opaque solid panel, no per-frame alpha surface)
    pygame.draw.rect(surface, PANEL_COLOR, box_rect, border_radius=4)

    border_color = YELLOW if is_hovered else GRAY_70
    pygame.draw.rect(surface, border_color, box_rect, 1, border_radius=4)

    # 2. Header Bar with Signal LED & Layer
    match = re.search(r'map_L\d+_(\d+)_(\d+)_map\.csv', current_map_file)
    try:
        wt = getattr(game, 'world_time', None)
        if wt and getattr(wt, 'day_length_ms', 0) > 0:
            day_progress = wt.game_time_ms / wt.day_length_ms
            total_minutes_in_day = int(day_progress * 24 * 60)
            hour = (total_minutes_in_day // 60) % 24
            raw_minute = total_minutes_in_day % 60
            minute = raw_minute - (raw_minute % 10)
            time_str = f"{hour:02d}:{minute:02d}"
        else:
            time_str = "00:00"
    except Exception:
        time_str = "00:00"

    header_text = f"GPS L{current_layer} - {time_str}"

    pygame.draw.circle(surface, BRIGHT_GREEN, (start_x + 10, start_y + 10), 3)

    title_surf = font_12.render(header_text, False, WHITE)
    surface.blit(title_surf, (start_x + 18, start_y + 4))

    # --- 3. Zoomed & Centered Current Game Map Viewport ---
    map_zoom = float(tile_px)
    tiles_in_view = map_size / map_zoom  # 40x40 tiles at 4px/tile

    chunk_sz = getattr(game, 'CHUNK_SIZE', 128)
    cur_gx, cur_gy = (int(match.group(1)), int(match.group(2))) if match else (0, 0)
    gx_offset, gy_offset = 0, 0
    world_w_tiles, world_h_tiles = cur_map_w, cur_map_h
    max_gx, max_gy = 0, 0

    if has_gps_full and not is_giant and match:
        gx_offset = cur_gx * chunk_sz
        gy_offset = cur_gy * chunk_sz
        max_gx, max_gy = cur_gx, cur_gy
        pattern = re.compile(rf'map_L{current_layer}_(\d+)_(\d+)_map\.csv')
        for fname in getattr(getattr(game, 'map_manager', None), 'map_files', {}):
            m_f = pattern.match(fname)
            if m_f:
                max_gx = max(max_gx, int(m_f.group(1)))
                max_gy = max(max_gy, int(m_f.group(2)))
        if hasattr(game, 'generator'):
            max_gx = max(max_gx, getattr(game.generator, 'grid_w', 1) - 1)
            max_gy = max(max_gy, getattr(game.generator, 'grid_h', 1) - 1)
        world_w_tiles = (max_gx + 1) * chunk_sz
        world_h_tiles = (max_gy + 1) * chunk_sz

    p_tile_x = (player.rect.centerx / float(TILE_SIZE)) + gx_offset
    p_tile_y = (player.rect.centery / float(TILE_SIZE)) + gy_offset

    src_x = max(0.0, min(p_tile_x - (tiles_in_view / 2.0), max(0.0, world_w_tiles - tiles_in_view)))
    src_y = max(0.0, min(p_tile_y - (tiles_in_view / 2.0), max(0.0, world_h_tiles - tiles_in_view)))

    src_x_px = int(round(src_x * tile_px))
    src_y_px = int(round(src_y * tile_px))

    old_clip = surface.get_clip()
    surface.set_clip(map_rect)

    bg_fill = MINIMAP_COLORS['void_l1'] if current_layer == 1 else MINIMAP_COLORS['void_caves']
    pygame.draw.rect(surface, BLACK if not has_gps_full else bg_fill, map_rect)

    if has_gps_full and not is_giant and match:
        active_chunks = (
            getattr(game.generator, 'active_chunks', None)
            if hasattr(game, 'generator') and game.generator
            else None
        )
        min_cgx = max(0, int(src_x // chunk_sz))
        max_cgx = min(max_gx, int((src_x + tiles_in_view) // chunk_sz))
        min_cgy = max(0, int(src_y // chunk_sz))
        max_cgy = min(max_gy, int((src_y + tiles_in_view) // chunk_sz))

        for cgx in range(min_cgx, max_cgx + 1):
            for cgy in range(min_cgy, max_cgy + 1):
                if active_chunks is not None and (cgx, cgy) not in active_chunks:
                    continue
                if cgx == cur_gx and cgy == cur_gy:
                    c_surf = cur_chunk_surf
                else:
                    c_surf = _get_hud_gps_world_chunk_surface(game, cgx, cgy, current_layer, chunk_sz, tile_px=tile_px)
                if not c_surf:
                    continue

                chunk_origin_x = cgx * chunk_sz * tile_px
                chunk_origin_y = cgy * chunk_sz * tile_px
                view_local_rect = pygame.Rect(
                    src_x_px - chunk_origin_x,
                    src_y_px - chunk_origin_y,
                    map_size,
                    map_size
                ).clip(c_surf.get_rect())

                if view_local_rect.width > 0 and view_local_rect.height > 0:
                    dest_x = map_rect.x + (chunk_origin_x + view_local_rect.x - src_x_px)
                    dest_y = map_rect.y + (chunk_origin_y + view_local_rect.y - src_y_px)
                    surface.blit(c_surf, (dest_x, dest_y), area=view_local_rect)
    else:
        view_local_rect = pygame.Rect(src_x_px, src_y_px, map_size, map_size).clip(cur_chunk_surf.get_rect())
        if view_local_rect.width > 0 and view_local_rect.height > 0:
            dest_x = map_rect.x + (view_local_rect.x - src_x_px)
            dest_y = map_rect.y + (view_local_rect.y - src_y_px)
            surface.blit(cur_chunk_surf, (dest_x, dest_y), area=view_local_rect)

        # Apply Fog of War over unexplored tiles without disturbing Mobile's pending reveal queue
        if not has_gps_full:
            gps_explored = getattr(game, 'gps_explored_tiles', None)
            if isinstance(gps_explored, (bytearray, bytes)) and len(gps_explored) == (cur_map_w * cur_map_h):
                t_start_x = max(0, int(src_x))
                t_end_x = min(cur_map_w, int(math.ceil(src_x + tiles_in_view)) + 1)
                t_start_y = max(0, int(src_y))
                t_end_y = min(cur_map_h, int(math.ceil(src_y + tiles_in_view)) + 1)

                for ty in range(t_start_y, t_end_y):
                    row_off = ty * cur_map_w
                    draw_y = map_rect.y + (ty * tile_px) - src_y_px
                    in_fog = False
                    fog_start = t_start_x
                    for tx in range(t_start_x, t_end_x):
                        if gps_explored[row_off + tx] == 0:
                            if not in_fog:
                                in_fog = True
                                fog_start = tx
                        else:
                            if in_fog:
                                draw_x = map_rect.x + (fog_start * tile_px) - src_x_px
                                pygame.draw.rect(surface, BLACK, (draw_x, draw_y, (tx - fog_start) * tile_px, tile_px))
                                in_fog = False
                    if in_fog:
                        draw_x = map_rect.x + (fog_start * tile_px) - src_x_px
                        pygame.draw.rect(surface, BLACK, (draw_x, draw_y, (t_end_x - fog_start) * tile_px, tile_px))

    # --- 4. Entity Radar Dots (Active SD Card Apps) ---
    active_caps = set()
    for card in get_active_sd_cards(game):
        map_val = getattr(card, 'map_value', None)
        if not map_val and hasattr(card, 'properties') and isinstance(card.properties, dict):
            map_val = card.properties.get('map', {}).get('value')
        if not map_val and hasattr(card, 'name') and card.name in ITEM_TEMPLATES:
            map_val = ITEM_TEMPLATES[card.name].get('properties', {}).get('map', {}).get('value')
        if map_val: active_caps.add(map_val.strip().lower())

    def draw_zoomed_dot(tile_x, tile_y, color):
        dx = map_rect.x + int(round(tile_x * tile_px)) - src_x_px
        dy = map_rect.y + int(round(tile_y * tile_px)) - src_y_px
        if map_rect.collidepoint(dx, dy):
            pygame.draw.circle(surface, color, (dx, dy), 2)

    if 'show_zombies' in active_caps:
        for z in getattr(game, 'active_zombies', game.zombies):
            if not getattr(z, 'is_dead', False) and getattr(z, 'layer', 1) == current_layer:
                draw_zoomed_dot((z.rect.centerx / float(TILE_SIZE)) + gx_offset, (z.rect.centery / float(TILE_SIZE)) + gy_offset, RADAR_RED)

    if 'show_animals' in active_caps:
        for a in getattr(game, 'active_animals', []):
            if not getattr(a, 'is_dead', False) and getattr(a, 'layer', 1) == current_layer:
                draw_zoomed_dot((a.rect.centerx / float(TILE_SIZE)) + gx_offset, (a.rect.centery / float(TILE_SIZE)) + gy_offset, ANIMAL_YELLOW)

    if 'show_vehicles' in active_caps:
        for v in getattr(game, 'vehicles', []):
            draw_zoomed_dot((v.rect.centerx / float(TILE_SIZE)) + gx_offset, (v.rect.centery / float(TILE_SIZE)) + gy_offset, RADAR_BLUE)

    if 'show_friendly_npc' in active_caps or 'show_static_npc' in active_caps:
        for n in getattr(game, 'npcs', []):
            if not getattr(n, 'is_dead', False) and getattr(n, 'is_friendly', True) and getattr(n, 'layer', 1) == current_layer:
                draw_zoomed_dot((n.rect.centerx / float(TILE_SIZE)) + gx_offset, (n.rect.centery / float(TILE_SIZE)) + gy_offset, ORANGE)

    if 'show_hostile_npc' in active_caps:
        for n in getattr(game, 'npcs', []):
            if not getattr(n, 'is_dead', False) and not getattr(n, 'is_friendly', True) and getattr(n, 'layer', 1) == current_layer:
                draw_zoomed_dot((n.rect.centerx / float(TILE_SIZE)) + gx_offset, (n.rect.centery / float(TILE_SIZE)) + gy_offset, BRIGHT_RED)

    # --- 5. Live Player Marker ---
    px = map_rect.x + int(round(p_tile_x * tile_px)) - src_x_px
    py = map_rect.y + int(round(p_tile_y * tile_px)) - src_y_px

    p_dot = pygame.Rect(px - 2, py - 2, 5, 5)
    if map_rect.colliderect(p_dot):
        pygame.draw.rect(surface, MINIMAP_PLAYER_COLOR, p_dot)
        pygame.draw.rect(surface, BLACK, p_dot, 1)

    surface.set_clip(old_clip)

    # Frame outline around the map display
    pygame.draw.rect(surface, GRAY_50, map_rect, 1)

    # Show chunk coordinates at the top-right of mini GPS map in small font (font_14)
    hud_coord = f"L{current_layer} {match.group(1)}_{match.group(2)}" if match else f"L{current_layer}"
    hc_surf = font_14.render(hud_coord, False, YELLOW)
    hc_w = hc_surf.get_width() + 6
    hc_h = hc_surf.get_height() + 4
    hc_x = map_rect.right - hc_w - 2
    hc_y = map_rect.y + 2
    hc_rect = pygame.Rect(hc_x, hc_y, hc_w, hc_h)
    pygame.draw.rect(surface, GRAY_25, hc_rect, border_radius=2)
    surface.blit(hc_surf, (hc_x + 3, hc_y + 2))

    return (box_rect, f"{tr('ui', 'GPS Minimap')} ({tr('ui', 'Click to open')})")

def draw_ui(game, offset_x, offset_y, zoom, dynamic_h, screen_rect, target_world_rect):
    from core.draw.camera import update_messages_modal_elastic_width
    update_messages_modal_elastic_width(game)

    mouse_pos = game._get_scaled_mouse_pos()

    _mini_status_icons = {}

    def _get_mini_status_icon(name, filename, size=(16, 16)):
        if name not in _mini_status_icons:
            try:
                path = SPRITE_PATH + filename
                img = pygame.image.load(path).convert_alpha()
                _mini_status_icons[name] = pygame.transform.scale(img, size)
            except Exception:
                surf = pygame.Surface(size, pygame.SRCALPHA)
                surf.fill(LIGHT_GRAY)
                _mini_status_icons[name] = surf
        return _mini_status_icons[name]

    def draw_mini_status_hud(surface, game, view_left):
        player = getattr(game, 'player', None)
        if not player:
            return [], 35

        start_y = 34
        box_x = view_left + 10
        bar_w = 48
        bar_h = 8

        stats = [
            ('hp', 'ui/hp.png', player.health, player.max_health, 'Health'),
            ('stm', 'ui/stamina.png', player.stamina, player.max_stamina, 'Stamina'),
            ('fod', 'ui/food.png', getattr(player, 'food', 100.0), 100.0, 'Food'),
            ('wtr', 'ui/water.png', getattr(player, 'water', 100.0), 100.0, 'Water'),
            ('def', 'ui/defence.png', player.get_total_defence(), 100.0, 'Defence')
        ]

        hover_items = []
        curr_y = start_y

        for key, icon_file, val, max_val, label_key in stats:
            # 1. Icon on the left
            icon = _get_mini_status_icon(key, icon_file, (16, 16))
            surface.blit(icon, (box_x, curr_y))

            # 2. Standard pattern bar at the side of the icon
            bar_x = box_x + 22
            bar_y = curr_y + 4
            border_rect = pygame.Rect(bar_x, bar_y, bar_w, bar_h)

            ratio = max(0.0, min(1.0, (val / max_val))) if max_val > 0 else 0.0
            fill_w = int(bar_w * ratio)

            bar_color = GRAY

            # Standard bar pattern: DARK_GRAY background, color fill, 1px white border
            pygame.draw.rect(surface, DARK_GRAY, border_rect)
            if fill_w > 0:
                fill_rect = pygame.Rect(bar_x, bar_y, fill_w, bar_h)
                pygame.draw.rect(surface, bar_color, fill_rect)
            pygame.draw.rect(surface, WHITE, border_rect, 1)

            row_rect = pygame.Rect(box_x, curr_y, 22 + bar_w, 16)
            if key in ('def', 'fod', 'wtr'):
                tooltip_text = f"{tr('ui', label_key)}: {int(val)}%"
            else:
                tooltip_text = f"{tr('ui', label_key)}: {int(val)}/{int(max_val)}"
            hover_items.append((row_rect, tooltip_text))

            curr_y += 22

        # Return hover items and the bottom Y coordinate where the HUD ends
        return hover_items, curr_y
    
    def draw_mini_messages_hud(surface, game, view_left, dynamic_h):
        """Renders the last 3 messages in the bottom-left corner when Messages modal is closed."""
        is_messages_modal_open = any(m.get('type') == 'messages' for m in getattr(game, 'modals', []))
        if is_messages_modal_open:
            return

        active_log = game.message_logs.get('All', []) if hasattr(game, 'message_logs') else []
        if not active_log:
            return

        recent_messages = active_log[-3:] if len(active_log) >= 3 else active_log

        from core.data.radio_manager import RadioManager
        radio_stations = list(RadioManager.STATIONS.keys()) if hasattr(RadioManager, 'STATIONS') else []

        max_w = 420
        line_h = font_12.get_height() + 3
        wrapped_lines = []

        for msg in recent_messages:
            color = WHITE
            if msg.startswith("[Radio "):
                color = RADIO_CYAN  # Cyan Radio Color
            elif msg.startswith("[") and "]: " in msg:
                color = YELLOW
            else:
                for st_name in radio_stations:
                    if msg.startswith(st_name + ":"):
                        if "Exxoil" in st_name:
                            color = PURE_ORANGE
                        elif "Military" in st_name:
                            color = LIGHT_SKY_BLUE
                        else:
                            color = LIGHT_GREEN
                        break

            words = str(msg).split(' ')
            curr_line = []
            for word in words:
                test_line = ' '.join(curr_line + [word]) if curr_line else word
                if font_12.size(test_line)[0] <= max_w:
                    curr_line.append(word)
                else:
                    if curr_line:
                        wrapped_lines.append((' '.join(curr_line), color))
                        curr_line = [word]
                    else:
                        wrapped_lines.append((word, color))
                        curr_line = []
            if curr_line:
                wrapped_lines.append((' '.join(curr_line), color))

        if not wrapped_lines:
            return

        if len(wrapped_lines) > 5:
            wrapped_lines = wrapped_lines[-5:]

        total_h = len(wrapped_lines) * line_h
        start_x = view_left + 15
        start_y = dynamic_h - total_h - 15

        pad = 3
        max_text_w = max((font_12.size(txt)[0] for txt, _ in wrapped_lines), default=100)
        bg_rect = pygame.Rect(start_x - pad, start_y - pad, max_text_w + (pad * 2), total_h + (pad * 2))

        pygame.draw.rect(surface, PANEL_COLOR, bg_rect, border_radius=4)
        pygame.draw.rect(surface, GRAY_60, bg_rect, 1, border_radius=4)

        curr_y = start_y
        for txt, color in wrapped_lines:
            shadow_surf = font_12.render(txt, False, BLACK)
            text_surf = font_12.render(txt, False, color)
            surface.blit(shadow_surf, (start_x + 1, curr_y + 1))
            surface.blit(text_surf, (start_x, curr_y))
            curr_y += line_h

    # --- LAYER 1: World Space Indicators ---
    interactables = []
    for npc in game.npcs:
        if npc.is_friendly and npc.aggro_timer <= 0 and screen_rect.colliderect(npc.rect) and math.hypot(game.player.rect.centerx - npc.rect.centerx, game.player.rect.centery - npc.rect.centery) < TILE_SIZE * 1.5:
            tip_text = get_tooltip_tr('interact_npc', "Talk [{key}]").replace('{key}', get_key_name('interact'))
            interactables.append({'rect': npc.rect, 'tip': tip_text})
                
    for obj in game.containers:
        if getattr(obj, 'item_type', '') == 'vehicle' and getattr(game.player, 'vehicle', None) != obj and screen_rect.colliderect(obj.rect):
            if math.hypot(game.player.rect.centerx - obj.rect.centerx, game.player.rect.centery - obj.rect.centery) < TILE_SIZE * 2.0:
                equip = getattr(obj, 'equipment', {})
                req_tires = getattr(obj, 'required_tires', [])
                tires_count = sum(1 for t in req_tires if equip.get(t) and getattr(equip.get(t), 'durability', 0) > 0)
                key_status = tr('tooltip', "Not Req") if not getattr(obj, 'required_key_id', None) else (tr('tooltip', "Yes") if equip.get('key') else tr('tooltip', "Missing"))
                interactables.append({'rect': obj.rect, 'tip': {
                    'type': 'vehicle',
                    'text_lines': [
                        get_tooltip_tr('interact_vehicle', "Enter/Exit [{key}]").replace('{key}', get_key_name('interact')), 
                        get_tooltip_tr('engine_vehicle', "Toggle Engine [{key}]").replace('{key}', get_key_name('vehicle_engine')), 
                        get_tooltip_tr('vehicle_options_rmb', "Vehicle Options [RMB]"), 
                        ""
                    ],
                    'stats': [
                        {'icon': 'motor', 'text': tr('tooltip', "Motor"), 'val': f"{int(getattr(obj, 'motor', 0.0) * 100)}%"},
                        {'icon': 'fuel', 'text': tr('tooltip', "Fuel"), 'val': f"{int(getattr(obj, 'fuel', 0))}"},
                        {'icon': 'power', 'text': tr('tooltip', "Power"), 'val': f"{int(getattr(obj, 'battery', 0))}"},
                        {'icon': 'tires', 'text': tr('tooltip', "Tires"), 'val': f"{tires_count}/{len(req_tires) if req_tires else 4}"},
                        {'icon': 'key', 'text': tr('tooltip', "Key"), 'val': key_status}
                    ]
                }})

    # 1. Stairs Interaction: ONLY displayed when standing directly on top of the stair tile
    p_grid_x = int(game.player.rect.centerx // TILE_SIZE)
    p_grid_y = int(game.player.rect.centery // TILE_SIZE)
    stair_t = game.map_manager.get_tile_at(p_grid_x, p_grid_y)
    if stair_t and stair_t.get('is_stair'):
        tip_text = get_tooltip_tr('stair_interact', "Climb [{key}]").replace('{key}', get_key_name('interact'))
        interactables.append({
            'rect': pygame.Rect(p_grid_x * TILE_SIZE, p_grid_y * TILE_SIZE, TILE_SIZE, TILE_SIZE),
            'tip': tip_text
        })

    # 2. Facing Tile Interactions: for doors, windows, and interactables (excluding stairs)
    fx, fy = get_player_facing_tile(game)
    if fx is not None:
        t = game.map_manager.get_tile_at(fx, fy)
        if t and t.get('is_statable') and not t.get('is_stair') and math.hypot(
            game.player.rect.centerx - (fx * TILE_SIZE + TILE_SIZE / 2),
            game.player.rect.centery - (fy * TILE_SIZE + TILE_SIZE / 2)
        ) < TILE_SIZE * 1.5:
            tip_text = get_tooltip_tr('generic_interact', "Interact [{key}]").replace('{key}', get_key_name('interact'))
            interactables.append({'rect': pygame.Rect(fx * TILE_SIZE, fy * TILE_SIZE, TILE_SIZE, TILE_SIZE), 'tip': tip_text})

    # 3. Chunk Boundary Travel Indicator: shows when ready to switch chunks
    from core.entities.player.player_movement import get_available_chunk_transition
    chunk_trans = get_available_chunk_transition(game)
    if chunk_trans:
        target_obj = game.player.vehicle if getattr(game.player, 'vehicle', None) else game.player
        tip_text = get_tooltip_tr('chunk_travel', "Go to sector [{key}]").replace('{key}', get_key_name('interact'))
        interactables.append({'rect': target_obj.rect, 'tip': tip_text})

    for obj in find_nearby_containers(game):
        if getattr(obj, 'item_type', '') != 'vehicle' and (getattr(obj, 'item_type', '') in ['container', 'maptile_container', 'corpse'] or type(obj).__name__ == 'Corpse') and screen_rect.colliderect(obj.rect):
            # Dropped maptile_containers cannot be opened as containers
            if getattr(obj, 'item_type', '') == 'maptile_container' and obj in getattr(game, 'items_on_ground', []):
                continue
            tip_text = get_tooltip_tr('inspect_container', "Open [{key}]").replace('{key}', get_key_name('interact'))
            interactables.append({'rect': obj.rect, 'tip': tip_text})

    p_grid_x = int(game.player.rect.centerx // TILE_SIZE)
    p_grid_y = int(game.player.rect.centery // TILE_SIZE)
    for dy in range(-1, 2):
        for dx in range(-1, 2):
            tx, ty = p_grid_x + dx, p_grid_y + dy
            t_def = game.map_manager.get_tile_at(tx, ty)
            char = ""
            try: char = game.map_data[ty][tx]
            except: pass
            
            is_boat = (
                (t_def and (t_def.get('type') == 'maptile_teleport' or t_def.get('name') in ('tp_boat', 'teleport_boat'))) or
                char in ('tp_boat', 'teleport_boat')
            )
            if is_boat:
                tip_text = tr('tooltip', "Right click to navigate")
                world_rect = pygame.Rect(tx * TILE_SIZE, ty * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                interactables.append({'rect': world_rect, 'tip': tip_text})

    tooltip_to_draw = None
    focused_tip = None 
    for item in interactables:
        world_rect = item['rect']
        if target_world_rect and world_rect == target_world_rect: focused_tip = item['tip']
        box_rect = pygame.Rect(0, 0, 20, 20)
        box_rect.center = (((world_rect.centerx + offset_x) * zoom) + GAME_OFFSET_X + game.viewport_left_offset, ((world_rect.top + offset_y) * zoom) - 5)
        pygame.draw.rect(game.game_screen, BLACK, box_rect)
        pygame.draw.rect(game.game_screen, WHITE, box_rect, 1)
        game.game_screen.blit(font_12.render("!", False, WHITE), font_12.render("!", False, WHITE).get_rect(center=box_rect.center))
        if box_rect.collidepoint(mouse_pos): tooltip_to_draw = item['tip']

    # --- 1-TILE HARVEST HOVER TOOLTIP ---
    if not tooltip_to_draw and getattr(game, 'player', None):
        adj_mouse = (mouse_pos[0] - game.viewport_left_offset, mouse_pos[1])
        world_mouse_pos = game.screen_to_world(adj_mouse)
        m_gx = int(world_mouse_pos[0] // TILE_SIZE)
        m_gy = int(world_mouse_pos[1] // TILE_SIZE)

        p_gx = int(game.player.rect.centerx // TILE_SIZE)
        p_gy = int(game.player.rect.centery // TILE_SIZE)
        is_near_tile = abs(m_gx - p_gx) <= 1 and abs(m_gy - p_gy) <= 1

        if is_near_tile:
            crop = game.map_manager.get_crop(m_gx, m_gy)
            if crop:
                rem_h = crop.get('remaining_hours', 0.0)
                tot_h = max(0.01, crop.get('total_hours', 1.0))
                if rem_h <= 0:
                    crop_item = crop.get('item', 'Crop')
                    tip_str = f"{tr('item', crop_item)}\n{tr('ui', 'Ready to Harvest [RMB]')}"
                else:
                    pct = int(max(0, min(100, (1.0 - (rem_h / tot_h)) * 100)))
                    rem_mins = int(round(rem_h * 60))
                    crop_item = crop.get('item', 'Crop')
                    tip_str = f"{tr('item', crop_item)}\n{tr('ui', 'Growing')}: {rem_mins}m ({pct}%)"
                _draw_tt(game, tip_str, mouse_pos[0] + 15, mouse_pos[1] + 15, dynamic_h=dynamic_h)
                
    # --- RENDER INTERACTION TOOLTIPS ---
    if tooltip_to_draw:
        _draw_tt(game, tooltip_to_draw, mouse_pos[0] + 15, mouse_pos[1] + 15, dynamic_h=dynamic_h)

    # --- LAYER 2: UI Buttons & Basic HUD ---
    if game.game_state in ['PLAYING', 'PAUSED']:
        view_left, view_right = game.viewport_left_offset, game.viewport_left_offset + game.dynamic_w
        game.pause_button_rect = draw_pause_button(game.game_screen, view_left, view_right, dynamic_h)
        
        game.menu_hud_button_rect = pygame.Rect(
            game.pause_button_rect.x + 25,
            game.pause_button_rect.y,
            game.pause_button_rect.width,
            game.pause_button_rect.height
        )
        
        if getattr(game, 'assets', None) and game.assets.get('menu_hud_icon'):
            icon_rect = game.assets['menu_hud_icon'].get_rect(center=game.menu_hud_button_rect.center)
            game.game_screen.blit(game.assets['menu_hud_icon'], icon_rect)

        # New Modals All button placed beside Toggle Menus
        game.modals_all_button_rect = pygame.Rect(
            game.menu_hud_button_rect.x + 25,
            game.menu_hud_button_rect.y,
            game.menu_hud_button_rect.width,
            game.menu_hud_button_rect.height
        )

        if getattr(game, 'assets', None) and game.assets.get('modals_all_icon'):
            icon_rect = game.assets['modals_all_icon'].get_rect(center=game.modals_all_button_rect.center)
            game.game_screen.blit(game.assets['modals_all_icon'], icon_rect)
        
            
        # 1. Display mini status bars when the Player Status modal is closed
        is_status_modal_open = any(m.get('type') == 'status' for m in getattr(game, 'modals', []))
        mini_status_hover_items = []
        mini_hud_bottom_y = 35

        if not is_status_modal_open:
            mini_status_hover_items, mini_hud_bottom_y = draw_mini_status_hud(game.game_screen, game, view_left)

        # 2. Display mini messages HUD when the Messages modal is closed
        draw_mini_messages_hud(game.game_screen, game, view_left, dynamic_h)

        # 3. Display mini GPS minimap when Mobile modal is closed and player has mobile
        mini_gps_item = draw_mini_gps_hud(game.game_screen, game, view_right, dynamic_h, mouse_pos)

        # 4. When menu is opened, position it below the mini HUD if active
        show_hud_menus = getattr(game, 'show_hud_menus', False)
         
        if show_hud_menus:
            menu_start_y = (mini_hud_bottom_y + 10) if not is_status_modal_open else 40

            game.status_button_rect = draw_status_button(game.game_screen, view_left, view_right, dynamic_h, top_y=menu_start_y)
            game.inventory_button_rect = draw_inventory_button(game.game_screen, view_left, view_right, dynamic_h, top_y=menu_start_y + 50)
            game.gear_button_rect = draw_gear_button(game.game_screen, view_left, view_right, dynamic_h, top_y=menu_start_y + 100)
            game.slots_button_rect = draw_slots_button(game.game_screen, view_left, view_right, dynamic_h, top_y=menu_start_y + 150)
            game.nearby_button_rect = draw_nearby_button(game.game_screen, view_left, view_right, dynamic_h, top_y=menu_start_y + 200)
            game.messages_button_rect = draw_messages_button(game.game_screen, view_left, view_right, dynamic_h, top_y=menu_start_y + 250)
            game.crafting_button_rect = draw_crafting_button(game.game_screen, view_left, view_right, dynamic_h, top_y=menu_start_y + 300)
            game.help_button_rect = draw_help_button(game.game_screen, view_left, view_right, dynamic_h, top_y=menu_start_y + 350)
        else:
            game.status_button_rect = None
            game.inventory_button_rect = None
            game.nearby_button_rect = None
            game.gear_button_rect = None
            game.slots_button_rect = None
            game.messages_button_rect = None
            game.crafting_button_rect = None
            game.help_button_rect = None

        tooltip_targets = [
            (game.pause_button_rect, f"{tr('ui', 'Pause')} ({get_key_name('pause') or 'F2'})"), 
            (game.menu_hud_button_rect, f"{tr('ui', 'Toggle UI Menus')} ({get_key_name('toggle_menu') or 'F3'})"),
            (game.modals_all_button_rect, f"{tr('ui', 'Toggle UI')} ({get_key_name('toggle_modals') or 'TAB'})"),
            (getattr(game, 'status_button_rect', None), f"{tr('ui', 'Player Status')} ({get_key_name('toggle_status') or 'F5'})"),
            (getattr(game, 'inventory_button_rect', None), f"{tr('ui', 'Inventory')} ({get_key_name('toggle_inventory') or 'F6'})"),
            (getattr(game, 'gear_button_rect', None), f"{tr('ui', 'Gear')} ({get_key_name('toggle_gear') or 'F7'})"),
            (getattr(game, 'slots_button_rect', None), f"{tr('ui', 'Slots Overview')} ({get_key_name('toggle_slots') or 'F9'})"),
            (getattr(game, 'nearby_button_rect', None), f"{tr('ui', 'Nearby')} ({get_key_name('toggle_nearby') or 'F8'})"),
            (getattr(game, 'messages_button_rect', None), f"{tr('ui', 'Messages')} ({get_key_name('toggle_messages') or 'F10'})"),
            (getattr(game, 'crafting_button_rect', None), f"{tr('ui', 'Crafting')} ({get_key_name('toggle_crafting') or 'C'})"),
            (getattr(game, 'help_button_rect', None), f"{tr('ui', 'Help and Tutorial')} ({get_key_name('help') or 'F1'})")
        ]
        tooltip_targets.extend(mini_status_hover_items)
        if mini_gps_item:
            tooltip_targets.append(mini_gps_item)

        for rect, label in tooltip_targets:
            if rect and rect.collidepoint(mouse_pos):
                text_surf = font_12.render(label, True, WHITE)
                tip_x, tip_y = min(mouse_pos[0] + 10, GAME_WIDTH - text_surf.get_width() - 21), min(mouse_pos[1] + 10, GAME_HEIGHT - text_surf.get_height() - 21)
                pygame.draw.rect(game.game_screen, BLACK_OVERLAY_220, pygame.Rect(tip_x, tip_y, text_surf.get_width() + 16, text_surf.get_height() + 16))
                pygame.draw.rect(game.game_screen, WHITE, pygame.Rect(tip_x, tip_y, text_surf.get_width() + 16, text_surf.get_height() + 16), 1)
                game.game_screen.blit(text_surf, (tip_x + 8, tip_y + 8))

    draw_belt_hud(game.game_screen, game, game.player, mouse_pos, dynamic_h)
    alert_tooltip = draw_player_alerts(game.game_screen, game.player, mouse_pos=mouse_pos)
    if alert_tooltip: game.hovered_item = alert_tooltip

    # --- LAYER 3: Modals (Sits on top of Buttons and HUD) ---
    top_tooltip = None
    game.hovered_tab_tooltip = None
    game.modal_buttons = []
    topmost_modal_id = game.modals[-1]['id'] if game.modals else None

    for modal in game.modals:
        modal['is_active'] = (modal['id'] == topmost_modal_id)
        if modal['type'] == 'status': game.modal_buttons.extend(draw_status_modal(game.game_screen, game.player, modal, game.assets, game.zombies_killed, mouse_pos, game))
        elif modal['type'] == 'inventory':
            tooltip, *buttons = draw_inventory_modal(game.game_screen, game, game.player, modal, game.assets, mouse_pos)
            top_tooltip = tooltip or top_tooltip
            game.modal_buttons.extend(buttons)
        elif modal['type'] == 'gear': game.modal_buttons.extend(draw_gear_modal(game.game_screen, game, game.player, modal, game.assets, mouse_pos))
        elif modal['type'] == 'container': game.modal_buttons.extend(draw_container_view(game.game_screen, game, modal['item'], modal, game.assets, mouse_pos))
        elif modal['type'] == 'nearby': game.modal_buttons.extend(draw_nearby_modal(game.game_screen, game, modal, game.assets, mouse_pos))
        elif modal['type'] == 'slots': game.modal_buttons.extend(draw_slots_modal(game.game_screen, game, game.player, modal, game.assets, mouse_pos))
        elif modal['type'] == 'messages':
            result = draw_messages_modal(game.game_screen, game, modal, game.assets)
            if len(result) == 4:
                if result[2]: game.modal_buttons.append(result[2])
                if result[3]: game.modal_buttons.append(result[3])
                if result[1]: game.modal_buttons.extend(result[1])
            else:
                if result[1]: game.modal_buttons.extend(result[1]) 
        elif modal['type'] == 'text':
            _, close_button = draw_text_modal(game.game_screen, game, modal, game.assets)
            if close_button: game.modal_buttons.extend(close_button)
        elif modal['type'] == 'mobile': game.modal_buttons.extend(draw_mobile_modal(game.game_screen, game, modal, game.assets))
        elif modal['type'] == 'vehicle': game.modal_buttons.extend(draw_vehicle_modal(game.game_screen, game, modal, game.assets, mouse_pos))
        elif modal['type'] == 'big_map': game.modal_buttons.extend(draw_big_map_modal(game.game_screen, game, modal, game.assets))
        elif modal['type'] == 'npc_dialog': game.modal_buttons.extend(draw_npc_dialog_modal(game.game_screen, modal, game))
        elif modal['type'] == 'help': 
            _, close_button = draw_help_modal(game.game_screen, game, modal, game.assets)
            if close_button: game.modal_buttons.extend(close_button)
        elif modal['type'] == 'alias_prompt':
            game.modal_buttons.extend(draw_alias_modal(game.game_screen, game, modal, game.assets, mouse_pos))
        elif modal['type'] == 'write_text':
            game.modal_buttons.extend(draw_write_modal(game.game_screen, game, modal, game.assets, mouse_pos))
        elif modal['type'] == 'crafting':
            if 'instance' not in modal: modal['instance'] = CraftingModal(game.game_screen, modal, game.assets, game)
            modal['instance'].surface = game.game_screen
            _, *buttons = modal['instance'].draw()
            game.modal_buttons.extend(buttons)

    # --- LAYER 4: Overlays & Tooltips (Absolute Top) ---
    slot_rect, slot_type, slot_idx, target_obj = get_targeted_slot_info(game, mouse_pos, dynamic_h)

    is_dragging = bool((game.is_dragging and game.dragged_item) or (game.drag_candidate and game.drag_candidate[0]))
    preview_item = game.dragged_item if game.is_dragging else (game.drag_candidate[0] if game.drag_candidate else None)

    if slot_rect:
        if is_dragging and preview_item:
            allowed = is_item_allowed_in_slot(preview_item, slot_type, slot_idx, target_obj)
            # Allowed = Green Border (2px) | Not Allowed = Red Border (2px)
            border_col = GREEN if allowed else RED
            pygame.draw.rect(game.game_screen, border_col, slot_rect, 2, border_radius=3)
        else:
            # Normal hover over slot without dragging: Gray border (2px)
            pygame.draw.rect(game.game_screen, GRAY_170, slot_rect, 2, border_radius=3)

    # Draw floating dragged item under the cursor
    if is_dragging and preview_item:
        if getattr(preview_item, 'image', None):
            size = int(slot_rect.height * 0.9) if slot_rect else 40
            img = pygame.transform.scale(preview_item.image, (size, size))
            game.game_screen.blit(img, (mouse_pos[0] - game.drag_offset[0], mouse_pos[1] - game.drag_offset[1]))
        else:
            size = int(slot_rect.width * 0.8) if slot_rect else 40
            s = pygame.Surface((size, size), pygame.SRCALPHA)
            s.fill((*getattr(preview_item, 'color', WHITE), 180))
            game.game_screen.blit(s, (mouse_pos[0] - size // 2, mouse_pos[1] - size // 2))

    if top_tooltip:
        tip_rect, item, frac, bar_color = top_tooltip['rect'], top_tooltip['item'], top_tooltip['frac'], top_tooltip['bar']
        tip_s = pygame.Surface((tip_rect.width, tip_rect.height), pygame.SRCALPHA)
        tip_s.fill(GRAY_10_OVERLAY_220)
        game.game_screen.blit(tip_s, tip_rect.topleft)
        pygame.draw.rect(game.game_screen, WHITE, tip_rect, 1)
        game.game_screen.blit(font_12.render(f"{tr('item', item.name)}", True, WHITE), (tip_rect.x + 8, tip_rect.y + 6))
        game.game_screen.blit(font_12.render(f"Type: {item.item_type}", True, GRAY), (tip_rect.x + 8, tip_rect.y + 26))
        bar_x, bar_y, bar_w, bar_h = tip_rect.x + 8, tip_rect.y + 42, tip_rect.width - 16, 10
        pygame.draw.rect(game.game_screen, DARK_GRAY, (bar_x, bar_y, bar_w, bar_h))
        pygame.draw.rect(game.game_screen, bar_color, (bar_x, bar_y, int(max(0.0, min(1.0, frac)) * bar_w), bar_h))
        pygame.draw.rect(game.game_screen, WHITE, (bar_x, bar_y, bar_w, bar_h), 1)

    if getattr(game, 'hovered_tab_tooltip', None):
        _draw_tt(game, game.hovered_tab_tooltip, mouse_pos[0] + 15, mouse_pos[1] + 15)

    # --- LAYER 4.5: Action Progress Bar (Above FoW for Local and Remote Players) ---
    if game.player.action_timer > 0 and game.player.action_total_time > 0:
        progress = 1.0 - (game.player.action_timer / game.player.action_total_time)
        bar_total_width = int(TILE_SIZE * zoom)
        bar_h = max(1, int(5 * zoom))
        
        if getattr(game.player, 'vehicle', None):
            veh = game.player.vehicle
            screen_x = ((veh.rect.centerx + offset_x) * zoom) + GAME_OFFSET_X + game.viewport_left_offset
            screen_y = ((veh.rect.top + offset_y) * zoom) - (10 * zoom)
        else:
            screen_x = ((game.player.rect.centerx + offset_x) * zoom) + GAME_OFFSET_X + game.viewport_left_offset
            screen_y = ((game.player.rect.top + offset_y) * zoom) - (10 * zoom)

        bar_x = screen_x - (bar_total_width / 2)
        bar_y = screen_y

        pygame.draw.rect(game.game_screen, DARK_GRAY, pygame.Rect(bar_x, bar_y, bar_total_width, bar_h))
        bar_progress_width = int(bar_total_width * progress)
        if bar_progress_width > 0:
            pygame.draw.rect(game.game_screen, GREEN, pygame.Rect(bar_x, bar_y, bar_progress_width, bar_h))

    

    # --- LAYER 5: Combat HUD (Reticle & Ammo) ---
    if getattr(game.player, 'is_aiming', False):
        pygame.mouse.set_visible(False) 
        if game.assets.get('aim_reticle'):
            scale_mult = 2.5 + (game.player.current_aim_factor * (getattr(game.player.active_weapon, 'distance', 10) / 1.5 if game.player.active_weapon and game.player.active_weapon.item_type == 'weapon_ranged' else 5))
            ret_img = pygame.transform.scale(game.assets.get('aim_reticle'), (max(1, int(game.assets.get('aim_reticle').get_width() * scale_mult)), max(1, int(game.assets.get('aim_reticle').get_height() * scale_mult)),))
            view_radius_sq = (game.player_view_radius + TILE_SIZE) ** 2
            world_mouse_pos = game.screen_to_world((mouse_pos[0] - game.viewport_left_offset, mouse_pos[1]))
            hovered_enemy = _get_hovered_enemy(game, world_mouse_pos, view_radius_sq)

            reticle_color = None
            if hovered_enemy:
                p_cx, p_cy = game.player.rect.center
                dist = math.hypot(hovered_enemy.rect.centerx - p_cx, hovered_enemy.rect.centery - p_cy)
                weapon = getattr(game.player, 'active_weapon', None)
                is_ranged = bool(weapon and getattr(weapon, 'item_type', '') == 'weapon_ranged')
                close_dist = TILE_SIZE * 4.0 if is_ranged else TILE_SIZE * 1.8
                mid_dist = TILE_SIZE * 8.0 if is_ranged else TILE_SIZE * 3.2
                in_los = getattr(hovered_enemy, 'cached_los_draw_result', True)

                if not in_los or dist > mid_dist:
                    dist_tier = 2
                elif dist > close_dist:
                    dist_tier = 1
                else:
                    dist_tier = 0

                aim_factor = getattr(game.player, 'current_aim_factor', 1.0)
                if aim_factor > 0.70:
                    focus_tier = 2
                elif aim_factor > 0.35:
                    focus_tier = 1
                else:
                    focus_tier = 0

                tier = max(dist_tier, focus_tier)
                #reticle_color = (LIME_GREEN, PURE_ORANGE, BRIGHT_RED)[tier]
                reticle_color = (WHITE, WHITE, WHITE)[tier]

            if reticle_color is not None:
                ret_img.fill((*reticle_color, 255), special_flags=pygame.BLEND_RGBA_MULT)

            rect = ret_img.get_rect(center=mouse_pos)
            game.game_screen.blit(ret_img, rect)

            if game.player.active_weapon and game.player.active_weapon.item_type == 'weapon_ranged':
                ammo_in_gun = getattr(game.player.active_weapon, 'load', 0) or 0
                ammo_type = getattr(game.player.active_weapon, 'ammo_type', None)
                
                def _count_in_list(item_list):
                    count = 0
                    for item in item_list:
                        if not item: continue
                        if item.name == ammo_type:
                            count += getattr(item, 'load', 1) or 1
                        if hasattr(item, 'inventory') and item.inventory:
                            count += _count_in_list(item.inventory)
                    return count
                
                reserve_ammo = 0
                if ammo_type:
                    reserve_ammo = _count_in_list(game.player.belt) + _count_in_list(game.player.inventory) + _count_in_list(game.player.clothes.values())
                
                max_cap = getattr(game.player.active_weapon, 'capacity', 1) or 1
                text_color = BRIGHT_RED if ammo_in_gun == 0 else (AMMO_YELLOW if (ammo_in_gun / max_cap) <= 0.25 else WHITE)
                text_surf = font_12.render(f"{int(ammo_in_gun)} / {int(reserve_ammo)}", True, text_color)
                bg_rect = text_surf.get_rect(topleft=(min(rect.right + 12, game.game_screen.get_width() - 5 - text_surf.get_width() - 12) if rect.right + 12 + text_surf.get_width() + 12 > game.game_screen.get_width() - 5 else rect.right + 12, rect.centery - text_surf.get_height() // 2))
                pill = pygame.Surface(bg_rect.inflate(12, 6).size, pygame.SRCALPHA)
                pygame.draw.rect(pill, BLACK_OVERLAY_160, pill.get_rect(), border_radius=4)
                pygame.draw.rect(pill, GRAY_150_OVERLAY_100, pill.get_rect(), 1, border_radius=4)
                game.game_screen.blit(pill, bg_rect.inflate(12, 6).topleft)
                game.game_screen.blit(text_surf, bg_rect)
    else:
        if getattr(game, 'item_to_place', None):
            pygame.mouse.set_visible(False)
            item = getattr(game, 'item_to_place')['item']
            
            p_tx = int(game.player.rect.centerx // TILE_SIZE)
            p_ty = int(game.player.rect.centery // TILE_SIZE)
            
            adj_mouse = (mouse_pos[0] - game.viewport_left_offset, mouse_pos[1])
            world_mouse_pos = game.screen_to_world(adj_mouse)
            mouse_tx = int(world_mouse_pos[0] // TILE_SIZE)
            mouse_ty = int(world_mouse_pos[1] // TILE_SIZE)

            snap_x = mouse_tx * TILE_SIZE
            snap_y = mouse_ty * TILE_SIZE
            in_range = abs(mouse_tx - p_tx) <= 1 and abs(mouse_ty - p_ty) <= 1

            is_maptile = getattr(item, 'is_maptile', False) or getattr(item, 'item_type', '') in ('maptile', 'maptile_container')
            map_loc = getattr(item, 'map_location', '_map')

            if is_maptile and map_loc == '_roof':
                has_roof = False
                if getattr(game, 'roof_data', None) and 0 <= mouse_ty < len(game.roof_data) and 0 <= mouse_tx < len(game.roof_data[0]):
                    has_roof = (game.roof_data[mouse_ty][mouse_tx] != ' ')
                can_place = in_range and not has_roof
            else:
                from core.systems.utils import is_door_or_window_tile
                is_door_win = is_door_or_window_tile(game, mouse_tx, mouse_ty)
                test_rect = pygame.Rect(snap_x, snap_y, TILE_SIZE, TILE_SIZE)
                is_free = not any(ob.colliderect(test_rect) for ob in game.obstacles) and not is_door_win
                on_player = test_rect.colliderect(game.player.rect)
                can_place = in_range and is_free and not on_player

            screen_snap_x = ((snap_x + offset_x) * zoom) + GAME_OFFSET_X + game.viewport_left_offset
            screen_snap_y = ((snap_y + offset_y) * zoom)
            grid_rect = pygame.Rect(screen_snap_x, screen_snap_y, max(1, int(TILE_SIZE * zoom)), max(1, int(TILE_SIZE * zoom)))

            border_col = LIME_GREEN if can_place else BRIGHT_RED
            fill_col = (*LIME_GREEN, 60) if can_place else (*BRIGHT_RED, 60)
            grid_surf = pygame.Surface((grid_rect.width, grid_rect.height), pygame.SRCALPHA)
            grid_surf.fill(fill_col)
            game.game_screen.blit(grid_surf, grid_rect.topleft)
            pygame.draw.rect(game.game_screen, border_col, grid_rect, 2)

            if getattr(item, 'image', None):
                preview_img = pygame.transform.scale(item.image, (max(1, int(TILE_SIZE * zoom)), max(1, int(TILE_SIZE * zoom))))
                game.game_screen.blit(preview_img, (screen_snap_x, screen_snap_y))
                tint = pygame.Surface((preview_img.get_width(), preview_img.get_height()), pygame.SRCALPHA)
                tint.fill((*PURE_GREEN, 80) if can_place else (*PURE_RED, 80))
                game.game_screen.blit(tint, (screen_snap_x, screen_snap_y))
            else:
                preview_rect = pygame.Rect(screen_snap_x, screen_snap_y, max(1, int(TILE_SIZE * zoom)), max(1, int(TILE_SIZE * zoom)))
                pygame.draw.rect(game.game_screen, getattr(item, 'color', WHITE), preview_rect)
                pygame.draw.rect(game.game_screen, PURE_GREEN if can_place else PURE_RED, preview_rect, 2)

            # Show [R], [M], [G] layer indicators directly on the cursor tile
            has_r = bool(getattr(game, 'roof_data', None) and 0 <= mouse_ty < len(game.roof_data) and 0 <= mouse_tx < len(game.roof_data[0]) and game.roof_data[mouse_ty][mouse_tx] != ' ')
            has_m = bool(getattr(game, 'map_data', None) and 0 <= mouse_ty < len(game.map_data) and 0 <= mouse_tx < len(game.map_data[0]) and game.map_data[mouse_ty][mouse_tx] != ' ')
            has_g = bool(getattr(game, 'ground_data', None) and 0 <= mouse_ty < len(game.ground_data) and 0 <= mouse_tx < len(game.ground_data[0]) and game.ground_data[mouse_ty][mouse_tx] != ' ')

            focus_layer = 'roof' if map_loc == '_roof' else ('ground' if map_loc == '_ground' else 'map')

            tags = []
            if has_r:
                tags.append(('[R]' if focus_layer == 'roof' else 'R', GOLD))
            elif focus_layer == 'roof':
                tags.append(('[R]', MUTED_GOLD))

            if has_m:
                tags.append(('[M]' if focus_layer == 'map' else 'M', GRAY_220))
            elif focus_layer == 'map':
                tags.append(('[M]', GRAY))

            if has_g:
                tags.append(('[G]' if focus_layer == 'ground' else 'G', SOFT_GREEN))
            elif focus_layer == 'ground':
                tags.append(('[G]', MUTED_GREEN))

            if tags:
                total_tw = sum(font_14.size(ch)[0] for ch, _ in tags) + (len(tags) - 1)
                cur_tx = grid_rect.centerx - (total_tw // 2)
                cur_ty = grid_rect.centery - (font_14.get_height() // 2)
                for ch, col in tags:
                    sh = font_14.render(ch, False, BLACK)
                    ts = font_14.render(ch, False, col)
                    game.game_screen.blit(sh, (cur_tx + 1, cur_ty + 1))
                    game.game_screen.blit(ts, (cur_tx, cur_ty))
                    cur_tx += ts.get_width() + 1

        elif getattr(game, 'item_to_pickup', None):
            pygame.mouse.set_visible(False)
            p_info = getattr(game, 'item_to_pickup')
            target_layer = p_info.get('target_layer', 'map')

            p_tx = int(game.player.rect.centerx // TILE_SIZE)
            p_ty = int(game.player.rect.centery // TILE_SIZE)

            adj_mouse = (mouse_pos[0] - game.viewport_left_offset, mouse_pos[1])
            world_mouse_pos = game.screen_to_world(adj_mouse)
            mouse_tx = int(world_mouse_pos[0] // TILE_SIZE)
            mouse_ty = int(world_mouse_pos[1] // TILE_SIZE)

            in_range = abs(mouse_tx - p_tx) <= 1 and abs(mouse_ty - p_ty) <= 1
            snap_x = mouse_tx * TILE_SIZE
            snap_y = mouse_ty * TILE_SIZE

            has_target_tile = False
            can_pickup = False

            if target_layer == 'roof':
                has_target_tile = bool(getattr(game, 'roof_data', None) and 0 <= mouse_ty < len(game.roof_data) and 0 <= mouse_tx < len(game.roof_data[0]) and game.roof_data[mouse_ty][mouse_tx] != ' ')
                r_char = game.roof_data[mouse_ty][mouse_tx] if has_target_tile else ''
                r_def = game.tile_manager.definitions.get(r_char, {}) if hasattr(game, 'tile_manager') else {}
                is_stair_tile = bool(r_def.get('is_stair', False)) or ('stair' in str(r_char).lower()) or ('stair' in str(r_def.get('name', '')).lower())
                can_pickup = in_range and has_target_tile and not is_stair_tile
            elif target_layer == 'map':
                has_target_tile = bool(getattr(game, 'map_data', None) and 0 <= mouse_ty < len(game.map_data) and 0 <= mouse_tx < len(game.map_data[0]) and game.map_data[mouse_ty][mouse_tx] != ' ')
                tile_rect = pygame.Rect(snap_x, snap_y, TILE_SIZE, TILE_SIZE)
                cont = next((c for c in getattr(game, 'containers', []) if hasattr(c, 'rect') and c.rect.colliderect(tile_rect)), None)
                tile_char = game.map_data[mouse_ty][mouse_tx] if (has_target_tile and 0 <= mouse_ty < len(game.map_data) and 0 <= mouse_tx < len(game.map_data[0])) else ''
                t_def = game.tile_manager.definitions.get(tile_char, {}) if hasattr(game, 'tile_manager') else {}
                is_stair_tile = bool(t_def.get('is_stair', False)) or ('stair' in str(tile_char).lower()) or ('stair' in str(t_def.get('name', '')).lower())
                is_maptile_cont = (cont and getattr(cont, 'item_type', '') == 'maptile_container') or (t_def.get('type') == 'maptile_container')
                is_valid_open = not is_maptile_cont or (cont and getattr(cont, 'is_opened', False))
                is_empty_or_no_cont = (cont is None) or (not hasattr(cont, 'inventory')) or (len(cont.inventory) == 0)
                can_pickup = in_range and has_target_tile and not is_stair_tile and is_empty_or_no_cont and is_valid_open

            screen_snap_x = ((snap_x + offset_x) * zoom) + GAME_OFFSET_X + game.viewport_left_offset
            screen_snap_y = ((snap_y + offset_y) * zoom)
            hover_rect = pygame.Rect(screen_snap_x, screen_snap_y, max(1, int(TILE_SIZE * zoom)), max(1, int(TILE_SIZE * zoom)))

            border_col = LIME_GREEN if can_pickup else (BRIGHT_RED if in_range else GRAY_140)
            fill_col = (*LIME_GREEN, 60) if can_pickup else ((*BRIGHT_RED, 60) if in_range else GRAY_120_OVERLAY_60)
            h_surf = pygame.Surface((hover_rect.width, hover_rect.height), pygame.SRCALPHA)
            h_surf.fill(fill_col)
            game.game_screen.blit(h_surf, hover_rect.topleft)
            pygame.draw.rect(game.game_screen, border_col, hover_rect, 2)

            # Show [R], [M] layer indicators directly on the cursor tile
            has_r = bool(getattr(game, 'roof_data', None) and 0 <= mouse_ty < len(game.roof_data) and 0 <= mouse_tx < len(game.roof_data[0]) and game.roof_data[mouse_ty][mouse_tx] != ' ')
            has_m = bool(getattr(game, 'map_data', None) and 0 <= mouse_ty < len(game.map_data) and 0 <= mouse_tx < len(game.map_data[0]) and game.map_data[mouse_ty][mouse_tx] != ' ')

            tags = []
            if has_r:
                tags.append(('[R]' if target_layer == 'roof' else 'R', GOLD))
            elif target_layer == 'roof':
                tags.append(('[R]', MUTED_GOLD))

            if has_m:
                tags.append(('[M]' if target_layer == 'map' else 'M', GRAY_220))
            elif target_layer == 'map':
                tags.append(('[M]', GRAY))

            if tags:
                total_tw = sum(font_14.size(ch)[0] for ch, _ in tags) + (len(tags) - 1)
                cur_tx = hover_rect.centerx - (total_tw // 2)
                cur_ty = hover_rect.centery - (font_14.get_height() // 2)
                for ch, col in tags:
                    sh = font_14.render(ch, False, BLACK)
                    ts = font_14.render(ch, False, col)
                    game.game_screen.blit(sh, (cur_tx + 1, cur_ty + 1))
                    game.game_screen.blit(ts, (cur_tx, cur_ty))
                    cur_tx += ts.get_width() + 1

        elif getattr(game, 'item_to_destroy', None):
            pygame.mouse.set_visible(False)
            d_info = getattr(game, 'item_to_destroy')
            target_layer = d_info.get('target_layer', 'map')

            p_tx = int(game.player.rect.centerx // TILE_SIZE)
            p_ty = int(game.player.rect.centery // TILE_SIZE)

            adj_mouse = (mouse_pos[0] - game.viewport_left_offset, mouse_pos[1])
            world_mouse_pos = game.screen_to_world(adj_mouse)
            mouse_tx = int(world_mouse_pos[0] // TILE_SIZE)
            mouse_ty = int(world_mouse_pos[1] // TILE_SIZE)

            in_range = abs(mouse_tx - p_tx) <= 1 and abs(mouse_ty - p_ty) <= 1
            snap_x = mouse_tx * TILE_SIZE
            snap_y = mouse_ty * TILE_SIZE

            has_target_tile = False
            can_destroy = False

            if target_layer == 'roof':
                has_target_tile = bool(getattr(game, 'roof_data', None) and 0 <= mouse_ty < len(game.roof_data) and 0 <= mouse_tx < len(game.roof_data[0]) and game.roof_data[mouse_ty][mouse_tx] != ' ')
                can_destroy = in_range and has_target_tile
            elif target_layer == 'ground':
                has_target_tile = bool(getattr(game, 'ground_data', None) and 0 <= mouse_ty < len(game.ground_data) and 0 <= mouse_tx < len(game.ground_data[0]) and game.ground_data[mouse_ty][mouse_tx] != ' ')
                can_destroy = in_range and has_target_tile
            else:  # 'map'
                has_target_tile = bool(getattr(game, 'map_data', None) and 0 <= mouse_ty < len(game.map_data) and 0 <= mouse_tx < len(game.map_data[0]) and game.map_data[mouse_ty][mouse_tx] != ' ')
                tile_rect = pygame.Rect(snap_x, snap_y, TILE_SIZE, TILE_SIZE)
                cont = next((c for c in getattr(game, 'containers', []) if hasattr(c, 'rect') and c.rect.colliderect(tile_rect)), None)
                is_empty_or_no_cont = (cont is None) or (not hasattr(cont, 'inventory')) or (len(cont.inventory) == 0)
                can_destroy = in_range and has_target_tile and is_empty_or_no_cont

            screen_snap_x = ((snap_x + offset_x) * zoom) + GAME_OFFSET_X + game.viewport_left_offset
            screen_snap_y = ((snap_y + offset_y) * zoom)
            hover_rect = pygame.Rect(screen_snap_x, screen_snap_y, max(1, int(TILE_SIZE * zoom)), max(1, int(TILE_SIZE * zoom)))

            border_col = LIME_GREEN if can_destroy else (BRIGHT_RED if in_range else GRAY_140)
            fill_col = (*LIME_GREEN, 60) if can_destroy else ((*BRIGHT_RED, 60) if in_range else GRAY_120_OVERLAY_60)
            h_surf = pygame.Surface((hover_rect.width, hover_rect.height), pygame.SRCALPHA)
            h_surf.fill(fill_col)
            game.game_screen.blit(h_surf, hover_rect.topleft)
            pygame.draw.rect(game.game_screen, border_col, hover_rect, 2)

            # Show [R], [M], [G] layer indicators directly on the cursor tile
            has_r = bool(getattr(game, 'roof_data', None) and 0 <= mouse_ty < len(game.roof_data) and 0 <= mouse_tx < len(game.roof_data[0]) and game.roof_data[mouse_ty][mouse_tx] != ' ')
            has_m = bool(getattr(game, 'map_data', None) and 0 <= mouse_ty < len(game.map_data) and 0 <= mouse_tx < len(game.map_data[0]) and game.map_data[mouse_ty][mouse_tx] != ' ')
            has_g = bool(getattr(game, 'ground_data', None) and 0 <= mouse_ty < len(game.ground_data) and 0 <= mouse_tx < len(game.ground_data[0]) and game.ground_data[mouse_ty][mouse_tx] != ' ')

            tags = []
            if has_r:
                tags.append(('[R]' if target_layer == 'roof' else 'R', GOLD))
            elif target_layer == 'roof':
                tags.append(('[R]', MUTED_GOLD))

            if has_m:
                tags.append(('[M]' if target_layer == 'map' else 'M', GRAY_220))
            elif target_layer == 'map':
                tags.append(('[M]', GRAY))

            if has_g:
                tags.append(('[G]' if target_layer == 'ground' else 'G', SOFT_GREEN))
            elif target_layer == 'ground':
                tags.append(('[G]', MUTED_GREEN))

            if tags:
                total_tw = sum(font_14.size(ch)[0] for ch, _ in tags) + (len(tags) - 1)
                cur_tx = hover_rect.centerx - (total_tw // 2)
                cur_ty = hover_rect.centery - (font_14.get_height() // 2)
                for ch, col in tags:
                    sh = font_14.render(ch, False, BLACK)
                    ts = font_14.render(ch, False, col)
                    game.game_screen.blit(sh, (cur_tx + 1, cur_ty + 1))
                    game.game_screen.blit(ts, (cur_tx, cur_ty))
                    cur_tx += ts.get_width() + 1

        elif getattr(game, 'item_to_plant', None):
            pygame.mouse.set_visible(False)
            seed = getattr(game, 'item_to_plant')['item']

            p_tx = int(game.player.rect.centerx // TILE_SIZE)
            p_ty = int(game.player.rect.centery // TILE_SIZE)

            adj_mouse = (mouse_pos[0] - game.viewport_left_offset, mouse_pos[1])
            world_mouse_pos = game.screen_to_world(adj_mouse)
            mouse_tx = int(world_mouse_pos[0] // TILE_SIZE)
            mouse_ty = int(world_mouse_pos[1] // TILE_SIZE)

            from core.events.mouse import is_valid_soil_tile

            in_range = abs(mouse_tx - p_tx) <= 1 and abs(mouse_ty - p_ty) <= 1
            is_soil = is_valid_soil_tile(game, mouse_tx, mouse_ty)
            test_rect = pygame.Rect(mouse_tx * TILE_SIZE, mouse_ty * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            is_free = not any(ob.colliderect(test_rect) for ob in getattr(game, 'obstacles', []))
            can_plant = in_range and is_soil and is_free

            snap_x = mouse_tx * TILE_SIZE
            snap_y = mouse_ty * TILE_SIZE
            screen_snap_x = ((snap_x + offset_x) * zoom) + GAME_OFFSET_X + game.viewport_left_offset
            screen_snap_y = ((snap_y + offset_y) * zoom)
            grid_rect = pygame.Rect(screen_snap_x, screen_snap_y, max(1, int(TILE_SIZE * zoom)), max(1, int(TILE_SIZE * zoom)))

            col = (*LIME_GREEN, 80) if can_plant else (*BRIGHT_RED, 80)
            grid_surf = pygame.Surface((grid_rect.width, grid_rect.height), pygame.SRCALPHA)
            grid_surf.fill(col)
            game.game_screen.blit(grid_surf, grid_rect.topleft)
            pygame.draw.rect(game.game_screen, (col[0], col[1], col[2]), grid_rect, 2)

        elif getattr(game, 'item_to_create_soil', None):
            pygame.mouse.set_visible(False)

            p_tx = int(game.player.rect.centerx // TILE_SIZE)
            p_ty = int(game.player.rect.centery // TILE_SIZE)

            adj_mouse = (mouse_pos[0] - game.viewport_left_offset, mouse_pos[1])
            world_mouse_pos = game.screen_to_world(adj_mouse)
            mouse_tx = int(world_mouse_pos[0] // TILE_SIZE)
            mouse_ty = int(world_mouse_pos[1] // TILE_SIZE)

            from core.events.mouse import is_valid_terrain_for_soil
            from core.systems.utils import is_door_or_window_tile

            for dx in range(-1, 2):
                for dy in range(-1, 2):
                    tx = p_tx + dx
                    ty = p_ty + dy
                    t_rect = pygame.Rect(tx * TILE_SIZE, ty * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                    t_valid = (
                        is_valid_terrain_for_soil(game, tx, ty)
                        and not any(ob.colliderect(t_rect) for ob in getattr(game, 'obstacles', []))
                        and not is_door_or_window_tile(game, tx, ty)
                        and not any(hasattr(c, 'rect') and c.rect.colliderect(t_rect) for c in getattr(game, 'containers', []))
                    )
                    sx = ((tx * TILE_SIZE + offset_x) * zoom) + GAME_OFFSET_X + game.viewport_left_offset
                    sy = ((ty * TILE_SIZE + offset_y) * zoom)
                    g_rect = pygame.Rect(sx, sy, max(1, int(TILE_SIZE * zoom)), max(1, int(TILE_SIZE * zoom)))
                    g_col = (*LIME_GREEN, 45) if t_valid else (*BRIGHT_RED, 45)
                    g_surf = pygame.Surface((g_rect.width, g_rect.height), pygame.SRCALPHA)
                    g_surf.fill(g_col)
                    game.game_screen.blit(g_surf, g_rect.topleft)
                    pygame.draw.rect(game.game_screen, (g_col[0], g_col[1], g_col[2]), g_rect, 1)

            in_range = abs(mouse_tx - p_tx) <= 1 and abs(mouse_ty - p_ty) <= 1
            test_rect = pygame.Rect(mouse_tx * TILE_SIZE, mouse_ty * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            is_valid_terrain = is_valid_terrain_for_soil(game, mouse_tx, mouse_ty)
            is_free = (
                not any(ob.colliderect(test_rect) for ob in getattr(game, 'obstacles', []))
                and not is_door_or_window_tile(game, mouse_tx, mouse_ty)
                and not any(hasattr(c, 'rect') and c.rect.colliderect(test_rect) for c in getattr(game, 'containers', []))
            )
            can_create = in_range and is_valid_terrain and is_free

            snap_x = mouse_tx * TILE_SIZE
            snap_y = mouse_ty * TILE_SIZE
            screen_snap_x = ((snap_x + offset_x) * zoom) + GAME_OFFSET_X + game.viewport_left_offset
            screen_snap_y = ((snap_y + offset_y) * zoom)
            tile_px_w = max(1, int(TILE_SIZE * zoom))
            tile_px_h = max(1, int(TILE_SIZE * zoom))

            soil_def = game.tile_manager.definitions.get('farm_soil') if hasattr(game, 'tile_manager') else None
            if soil_def and soil_def.get('image'):
                preview_img = pygame.transform.scale(soil_def['image'], (tile_px_w, tile_px_h))
                game.game_screen.blit(preview_img, (screen_snap_x, screen_snap_y))
                tint = pygame.Surface((tile_px_w, tile_px_h), pygame.SRCALPHA)
                tint.fill((*PURE_GREEN, 80) if can_create else (*PURE_RED, 80))
                game.game_screen.blit(tint, (screen_snap_x, screen_snap_y))
            else:
                preview_rect = pygame.Rect(screen_snap_x, screen_snap_y, tile_px_w, tile_px_h)
                col = (*LIME_GREEN, 80) if can_create else (*BRIGHT_RED, 80)
                p_surf = pygame.Surface((preview_rect.width, preview_rect.height), pygame.SRCALPHA)
                p_surf.fill(col)
                game.game_screen.blit(p_surf, preview_rect.topleft)
                pygame.draw.rect(game.game_screen, PURE_GREEN if can_create else PURE_RED, preview_rect, 2)

        else:
            pygame.mouse.set_visible(True)
            pygame.mouse.set_cursor(game.assets.get('aim_cursor') if (pygame.key.get_pressed()[pygame.K_LCTRL] or pygame.key.get_pressed()[pygame.K_RCTRL]) else (game.assets.get('custom_cursor') or pygame.cursors.arrow))
    
    if hasattr(game, 'clock'):
        fps_surf = font_14.render(f"FPS: {int(game.clock.get_fps())} | Build: {getattr(core.data.config, 'GAME_VERSION', 'Unknown')}", False, WHITE)
        game.game_screen.blit(fps_surf, fps_surf.get_rect(bottomright=(game.game_screen.get_width() - 5, game.game_screen.get_height() - 5)))

    
    draw_notifications(game.game_screen, game)