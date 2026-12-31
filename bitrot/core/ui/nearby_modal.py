# core/ui/nearby_modal.py
import pygame
import core.data.config
from core.data.config import *
from core.ui.modals import BaseModal
from core.ui.tabs import Tabs
from core.ui.container_modal import draw_container_content
from core.entities.zombie.corpse import Corpse
from core.entities.item.item import Container
from core.data.localization import tr
from core.ui.helpers.keybinds import keybind_manager
from core.messages import display_message
from core.entities.item.item_helpers import has_app, is_container_closed_or_locked

def get_key_name(action):
    val = keybind_manager.kb_binds.get(action)
    if val is None: return ""
    if val < 0:
        btn_num = -val
        if btn_num == 1: return "LMB"
        elif btn_num == 2: return "MMB"
        elif btn_num == 3: return "RMB"
        else: return f"MB{btn_num}"
    name = pygame.key.name(val).upper()
    return name

class VirtualGroundContainer:
    def __init__(self, items):
        self.name = tr('ui', "Ground")
        self.inventory = items
        self.capacity = 20
        self.item_type = 'ground'
        self.image = None 

def _draw_closed_container_view(surface, game, container, content_rect, mouse_pos, modal):
    center_x = content_rect.centerx
    area_top = content_rect.top + 30
    area_center_y = area_top + (content_rect.height - 30) // 2
    
    if hasattr(container, 'image') and container.image:
        faded_img = container.image.copy()
        faded_img.fill(WHITE_ALPHA_140, special_flags=pygame.BLEND_RGBA_MULT)
        img_scaled = pygame.transform.scale(faded_img, (48, 48))
        surface.blit(img_scaled, img_scaled.get_rect(center=(center_x, area_center_y - 25)))

    is_veh = getattr(container, 'item_type', '') == 'vehicle'
    title_str = tr('ui', "Trunk is locked") if is_veh else tr('ui', "Closed container")
    title_surf = font_12.render(title_str, False, WHITE)
    surface.blit(title_surf, title_surf.get_rect(center=(center_x, area_center_y + 15)))

    if is_veh:
        # Vehicles require the vehicle key to open the trunk
        msg_surf = font_12.render(tr('msg', "Requires vehicle key to open."), False, GRAY_180)
        surface.blit(msg_surf, msg_surf.get_rect(center=(center_x, area_center_y + 40)))
        return
        
    btn_w, btn_h = 130, 30
    btn_rect = pygame.Rect(center_x - btn_w // 2, area_center_y + 40, btn_w, btn_h)
    
    is_hovered = btn_rect.collidepoint(mouse_pos)
    btn_color = GRAY_60 if not is_hovered else GRAY_80
    pygame.draw.rect(surface, btn_color, btn_rect, border_radius=4)
    pygame.draw.rect(surface, WHITE if is_hovered else GRAY, btn_rect, 1, border_radius=4)
    
    btn_txt = font_12.render(f"{tr('ui', 'Open')} [{get_key_name('interact')}]", False, YELLOW if is_hovered else WHITE)
    surface.blit(btn_txt, btn_txt.get_rect(center=btn_rect.center))
    
    mouse_pressed = pygame.mouse.get_pressed()[0]
    prev_pressed = modal.get('_closed_open_btn_pressed', False)
    mouse_just_pressed = mouse_pressed and not prev_pressed
    modal['_closed_open_btn_pressed'] = mouse_pressed
    if is_hovered and mouse_just_pressed and not getattr(game, 'is_dragging', False):
        if game.player.action_timer > 0:
            display_message(tr('msg', "Busy..."))
        else:
            def do_open_container():
                if hasattr(container, 'open'):
                    container.open(game)
                    modal['pending_focus_container'] = container
                    modal['active_tab'] = "Corpse" if isinstance(container, Corpse) else container.name

            if getattr(core.data.config, 'ALL_VISIBLE', False) or has_app(game, 'open_container_instant'):
                do_open_container()
            else:
                from core.entities.item.item_helpers import get_open_container_time
                open_time = get_open_container_time(game.player)
                if hasattr(container, 'is_opening'):
                    container.is_opening = True
                def cancel_open():
                    if hasattr(container, 'is_opening'):
                        container.is_opening = False
                game.player.start_action(f"{game.player.name} {tr('ui', 'Opening')}", open_time, do_open_container, xp_reward=1.5, cancel_on_move=True, on_cancel=cancel_open)

def draw_nearby_modal(surface, game, modal, assets, mouse_pos):
    base_modal = BaseModal(surface, modal, assets, tr('ui', "Nearby"))
    modal['rect'] = base_modal.modal_rect
    base_modal.draw_base()
    close_button = base_modal.get_buttons()

    raw_nearby_objects = game.find_nearby_containers()
    
    nearby_containers = []
    ground_items = []

    if raw_nearby_objects:
        for obj in raw_nearby_objects:
            is_independent_container = False
            
            if isinstance(obj, Corpse):
                is_independent_container = True
            elif hasattr(obj, 'inventory') and obj.inventory is not None:
                if getattr(obj, 'item_type', '') == 'cloth':
                    # Only treat as a container if it has real capacity (>0) and is not a hotbar item
                    if (getattr(obj, 'capacity', 0) or 0) > 0 and not getattr(obj, 'hotbar', False):
                        is_independent_container = True
                elif getattr(obj, 'item_type', '') in ['container', 'container_disposable', 'vehicle']:
                    is_independent_container = True
                elif getattr(obj, 'item_type', '') == 'maptile_container':
                    # Only an openable container tab if placed as a map container, NOT if dropped as a loose item
                    if obj in getattr(game, 'containers', []) and obj not in getattr(game, 'items_on_ground', []):
                        is_independent_container = True
            
            if is_independent_container:
                nearby_containers.append(obj)

            should_show_on_ground = True
            if not getattr(obj, 'item_type', None):
                should_show_on_ground = False

            if is_independent_container:
                itype = getattr(obj, 'item_type', '')
                # Hide Vehicles, Corpses, and Map-Tiles from the Ground item list
                if itype == 'vehicle':
                    should_show_on_ground = False
                elif isinstance(obj, Corpse) or getattr(obj, 'is_corpse', False):
                    should_show_on_ground = False
                elif itype == 'maptile_container' or getattr(obj, 'is_maptile', False) or isinstance(obj, Container):
                    should_show_on_ground = False
                # Note: We purposely leave 'cloth', 'container', and 'container_disposable' as True 
                # so they remain in the Ground tab and can be picked up.
            
            if should_show_on_ground:
                ground_items.append(obj)
    
    if ground_items:
        nearby_containers.insert(0, VirtualGroundContainer(ground_items))

    if not nearby_containers:
        modal['content_rect'] = None
        modal['tabs_data'] = []
        modal['tab_rects'] = []
        return close_button

    tabs_data = []
    current_tab_labels = set() 
    for container in nearby_containers:
        is_closed_maptile = (getattr(container, 'item_type', '') == 'maptile_container' and not getattr(container, 'is_opened', False))
        is_closed_corpse = (isinstance(container, Corpse) and not getattr(container, 'is_opened', False))
        is_closed_box = is_closed_maptile or is_closed_corpse
        is_locked_vehicle = (getattr(container, 'item_type', '') == 'vehicle' and hasattr(container, 'has_key_access') and not container.has_key_access(game.player))

        if is_closed_box or is_locked_vehicle:
            label = tr('ui', "Closed container") if is_closed_box else f"{container.name} ({tr('ui', 'Locked')})"
            icon = None
            icon_path = None
            if hasattr(container, 'image') and container.image:
                faded_icon = container.image.copy()
                faded_icon.fill(WHITE_ALPHA_110, special_flags=pygame.BLEND_RGBA_MULT)
                icon = faded_icon
            else:
                icon_path = SPRITE_PATH + 'ui/inventory.png'
        elif isinstance(container, Corpse):
            label = "Corpse" 
            icon_path = SPRITE_PATH + 'zombie/dead.png'
            icon = None
        elif getattr(container, 'item_type', '') == 'ground':
            label = container.name
            icon_path = SPRITE_PATH + 'ui/ground.png' 
            icon = None
        elif hasattr(container, 'image') and container.image:
            label = container.name
            icon = container.image 
            icon_path = None
        else:
            label = container.name
            icon = None
            icon_path = None

        original_label = label
        count = 1
        while label in current_tab_labels:
            count += 1
            label = f"{original_label} ({count})"

        current_tab_labels.add(label)

        tab_info = {
            'label': label,
            'container': container
        }
        if is_closed_box:
            tab_info['tooltip'] = tr('ui', "Closed container")

        if icon:
            tab_info['icon'] = icon
        elif icon_path:
            tab_info['icon_path'] = icon_path

        tabs_data.append(tab_info)

    modal['tabs_data'] = tabs_data

    pending_focus = modal.pop('pending_focus_container', None)
    if pending_focus is not None:
        matched_tab = next((t for t in tabs_data if t.get('container') is pending_focus), None)
        if matched_tab:
            modal['active_tab'] = matched_tab['label']

    if modal.get('active_tab') not in current_tab_labels:
        modal['active_tab'] = tabs_data[0]['label'] if tabs_data else None

    tabs = Tabs(surface, modal, tabs_data, assets)
    tabs.draw(game, mouse_pos) 

    active_tab_label_to_draw = modal.get('active_tab')
    active_tab_data = None
    if active_tab_label_to_draw:
        active_tab_data = next((tab for tab in tabs_data if tab['label'] == active_tab_label_to_draw), None)

    content_rect = pygame.Rect(
        modal['position'][0],
        modal['position'][1] + base_modal.header_h,
        modal['rect'].width,
        modal['rect'].height - base_modal.header_h
    )
    modal['content_rect'] = content_rect

    if active_tab_data:
        container = active_tab_data['container']
        container_modal_view = {'rect': content_rect}

        if is_container_closed_or_locked(container, game.player):
            _draw_closed_container_view(surface, game, container, content_rect, mouse_pos, modal)
        else:
            if getattr(container, 'is_player_corpse', False) and hasattr(game, 'claim_player_corpse_marker'):
                game.claim_player_corpse_marker(container)
            draw_container_content(surface, game, container, container_modal_view, assets, mouse_pos)

    return close_button