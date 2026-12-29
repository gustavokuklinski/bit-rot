# core/ui/helpers/keybinds.py
import json
import pygame
import os
import core.data.config as config
from core.ui.modals import draw_scrollbar
from core.data.localization import tr

# Keyboard / Mouse uses positive integers for keys, negative for mouse buttons.
DEFAULT_KB_MOUSE_BINDS = {
    'move_up': {'val': pygame.K_w, 'name': 'Move Up'},
    'move_down': {'val': pygame.K_s, 'name': 'Move Down'},
    'move_left': {'val': pygame.K_a, 'name': 'Move Left'},
    'move_right': {'val': pygame.K_d, 'name': 'Move Right'},
    'run': {'val': pygame.K_LSHIFT, 'name': 'Run'},
    'aim': {'val': pygame.K_LCTRL, 'name': 'Aim'},
    'interact': {'val': pygame.K_e, 'name': 'Interact'},
    'chat': {'val': pygame.K_t, 'name': 'Messages'},
    
    # --- Function Keys F1 - F10 ---
    'help': {'val': pygame.K_F1, 'name': 'Help and Tutorial'},
    'pause': {'val': pygame.K_F2, 'name': 'Pause'},
    'toggle_menu': {'val': pygame.K_F3, 'name': 'Toggle UI Menus'},
    'reset_modals': {'val': pygame.K_F4, 'name': 'Reset Modals'},
    'toggle_status': {'val': pygame.K_F5, 'name': 'Toggle Status'},
    'toggle_inventory': {'val': pygame.K_F6, 'name': 'Toggle Inventory'},
    'toggle_gear': {'val': pygame.K_F7, 'name': 'Toggle Gear'},
    'toggle_nearby': {'val': pygame.K_F8, 'name': 'Toggle Nearby'},
    'toggle_slots': {'val': pygame.K_F9, 'name': 'Toggle Slots'},
    'toggle_messages': {'val': pygame.K_F10, 'name': 'Toggle Messages'},

    'toggle_crafting': {'val': pygame.K_c, 'name': 'Toggle Crafting'},
    'reload': {'val': pygame.K_r, 'name': 'Reload Weapon'},
    'vehicle_engine': {'val': pygame.K_v, 'name': 'Toggle Engine'},
    'shout': {'val': pygame.K_q, 'name': 'Shout'},
    'action_shove': {'val': pygame.K_SPACE, 'name': 'Shove / Brake'},
    'toggle_modals': {'val': pygame.K_TAB, 'name': 'Toggle Modals'},
    
    'shoot': {'val': -1, 'name': 'Shoot / Attack'},
    'aim_trigger': {'val': -3, 'name': 'Aim Weapon'}
}

# Joystick uses button integers directly (0, 1, 2, 3...)
DEFAULT_JOYSTICK_BINDS = {
    'move_up': {'val': 11, 'name': 'Move Up'},
    'move_down': {'val': 12, 'name': 'Move Down'},
    'move_left': {'val': 13, 'name': 'Move Left'},
    'move_right': {'val': 14, 'name': 'Move Right'},
    'interact': {'val': 0, 'name': 'Interact'},
    'run': {'val': 1, 'name': 'Run'},
    'reload': {'val': 3, 'name': 'Reload Weapon'},
    'vehicle_engine': {'val': 4, 'name': 'Toggle Engine'},
    'action_shove': {'val': 5, 'name': 'Shove / Brake'},
    
    # ---> ADDED: System Controls for Joystick <---
    'toggle_modals': {'val': 7, 'name': 'Toggle Modals'},
    'pause': {'val': 8, 'name': 'Pause Game'},
    'reset_modals': {'val': 9, 'name': 'Reset Modals'},
    
    # Fake IDs for Triggers so they display in UI
    'shoot': {'val': 15, 'name': 'Shoot / Attack'},
    'aim_trigger': {'val': 16, 'name': 'Aim Weapon'}
}

JOYSTICK_BTN_NAMES = {
    0: 'A',
    1: 'B',
    2: 'X',
    3: 'Y',
    4: 'LB',
    5: 'RB',
    6: 'SELECT',
    7: 'START',
    8: 'L3',
    9: 'R3',
    11: 'D-PAD UP',
    12: 'D-PAD DOWN',
    13: 'D-PAD LEFT',
    14: 'D-PAD RIGHT',
    15: 'LT',
    16: 'RT'
}

def draw_btn(surface, rect, text, mouse_pos, enabled=True, base_color=config.GRAY_60):
    is_hovered = rect.collidepoint(mouse_pos)
    
    if not enabled:
        bg_color = config.GRAY_40
        text_color = config.GRAY
    else:
        bg_color = (min(255, base_color[0]+30), min(255, base_color[1]+30), min(255, base_color[2]+30)) if is_hovered else base_color
        text_color = config.WHITE

    pygame.draw.rect(surface, bg_color, rect, border_radius=4)

    translated_text = tr('ui', text)
    txt_surf = config.font_16.render(translated_text, False, text_color)
    txt_rect = txt_surf.get_rect(center=rect.center)
    surface.blit(txt_surf, txt_rect)


def get_action_bind_labels(action):
    """Returns a tuple (keyboard_button_name, joystick_button_name) for a given action."""
    # 1. Keyboard / Mouse
    kb_val = keybind_manager.kb_binds.get(action)
    if kb_val is None:
        kb_name = "TAB"
    elif kb_val < 0:
        btn_num = -kb_val
        if btn_num == 1: kb_name = "LMB"
        elif btn_num == 2: kb_name = "MMB"
        elif btn_num == 3: kb_name = "RMB"
        else: kb_name = f"MB{btn_num}"
    else:
        name = pygame.key.name(kb_val).upper()
        special_names = {
            "SPACE": "SPACE",
            "LEFT SHIFT": "LSHIFT",
            "RIGHT SHIFT": "RSHIFT",
            "LEFT CTRL": "LCTRL",
            "RIGHT CTRL": "RCTRL",
            "RETURN": "ENTER",
            "TAB": "TAB"
        }
        kb_name = special_names.get(name, name)

    # 2. Joystick Controller
    joy_val = keybind_manager.joy_binds.get(action)
    if joy_val is not None:
        joy_name = JOYSTICK_BTN_NAMES.get(joy_val, f"BTN {joy_val}")
    else:
        joy_name = "START"

    return kb_name, joy_name

def get_open_ui_prompt_text():
    """Generates the localized, dynamic 'Press [KEY/JOY] to open UI' string."""
    kb_btn, joy_btn = get_action_bind_labels('toggle_modals')
    ctrl_str = f"{kb_btn}/{joy_btn}"
    
    template = tr('msg', "Press [{controls}] to open UI")
    if '{controls}' in template:
        return template.replace('{controls}', ctrl_str)
    if '[TAB]' in template:
        return template.replace('[TAB]', f"[{ctrl_str}]")
    return f"Press [{ctrl_str}] to open UI"


class KeybindManager:
    def __init__(self):
        self.kb_binds = {k: v['val'] for k, v in DEFAULT_KB_MOUSE_BINDS.items()}
        self.joy_binds = {k: v['val'] for k, v in DEFAULT_JOYSTICK_BINDS.items()}
        self.filepath = os.path.join(config.get_writable_dir(), "data.rot", "save", "config", "keybinds.json")
        self.load()

    def load(self):
        if not os.path.exists(self.filepath):
            self.save()
            return
        try:
            with open(self.filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)

            kb_data = data.get('keybinds', {}).get('keyboard_mouse', {})
            for action, info in kb_data.items():
                if action in self.kb_binds and 'key' in info:
                    self.kb_binds[action] = int(info['key'])

            joy_data = data.get('keybinds', {}).get('joystick', {})
            for action, info in joy_data.items():
                if action in self.joy_binds and 'key' in info:
                    self.joy_binds[action] = int(info['key'])

            # Auto-migrate legacy keybinds
            needs_save = False
            if self.kb_binds.get('toggle_messages') in (pygame.K_m, pygame.K_F9):
                self.kb_binds['toggle_messages'] = pygame.K_F10
                needs_save = True
            if self.kb_binds.get('toggle_slots') in (pygame.K_y,):
                self.kb_binds['toggle_slots'] = pygame.K_F9
                needs_save = True

            if 'shout' not in kb_data:
                if self.kb_binds.get('vehicle_engine') == pygame.K_q:
                    self.kb_binds['vehicle_engine'] = pygame.K_v
                needs_save = True

            if needs_save:
                self.save()
        except Exception as e:
            print(f"Error loading keybinds: {e}")

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.filepath), exist_ok=True)
            out = {
                "keybinds": {
                    "keyboard_mouse": {},
                    "joystick": {}
                }
            }

            for action, key in self.kb_binds.items():
                default_key = DEFAULT_KB_MOUSE_BINDS.get(action, {}).get('val', key)
                out["keybinds"]["keyboard_mouse"][action] = {
                    "key": key,
                    "default": default_key
                }

            for action, key in self.joy_binds.items():
                default_key = DEFAULT_JOYSTICK_BINDS.get(action, {}).get('val', key)
                out["keybinds"]["joystick"][action] = {
                    "key": key,
                    "default": default_key
                }

            with open(self.filepath, 'w', encoding='utf-8') as f:
                json.dump(out, f, indent=2)
        except Exception as e:
            print(f"Error saving keybinds: {e}")

    def get_kb_action_for_key(self, key):
        for action, bound_key in self.kb_binds.items():
            if bound_key == key: return action
        return None

    def get_joy_action_for_key(self, key):
        for action, bound_key in self.joy_binds.items():
            if bound_key == key: return action
        return None

keybind_manager = KeybindManager()

class KeybindsMenuUI:
    def __init__(self):
        self.active = False
        self.active_tab = 'keyboard_mouse' 
        self.waiting_for_key = None
        self.error_message = ""
        self.error_timer = 0
        self.scroll_offset_y = 0
        self.is_dragging_scrollbar = False
        self.is_scrolling_content = False
        self.content_drag_last_y = 0

        self.item_height = int(45 * config.UI_SCALE)
        self.modal_state = {}

    def toggle(self):
        self.active = not self.active
        self.waiting_for_key = None
        self.error_message = ""
        self.scroll_offset_y = 0
        self.is_dragging_scrollbar = False

    def _play_click(self):
        g = getattr(self, '_game', None)
        if not g:
            import core.messages
            g = getattr(core.messages, '_game_instance', None)
        if g and hasattr(g, 'sound_manager'):
            g.sound_manager.play_ui_click()

    def _clamp_scroll(self):
        _, _, _, _, _, list_rect, _, _, _ = self.get_rects()
        binds = DEFAULT_KB_MOUSE_BINDS if self.active_tab == 'keyboard_mouse' else DEFAULT_JOYSTICK_BINDS
        total_h = len(binds) * self.item_height
        max_scroll = max(0, total_h - list_rect.height)
        self.scroll_offset_y = max(0, min(self.scroll_offset_y, max_scroll))

    def _handle_scroll_drag(self, my):
        _, _, _, _, _, list_rect, bar_rect, _, _ = self.get_rects()
        binds = DEFAULT_KB_MOUSE_BINDS if self.active_tab == 'keyboard_mouse' else DEFAULT_JOYSTICK_BINDS
        total_h = len(binds) * self.item_height
        visible_h = list_rect.height
        
        if total_h <= visible_h:
            self.scroll_offset_y = 0
            return
            
        thumb_h = max(20, (visible_h / total_h) * bar_rect.height)
        track_h = bar_rect.height - thumb_h
        rel_y = my - bar_rect.y - thumb_h / 2
        ratio = max(0.0, min(1.0, rel_y / track_h))
        self.scroll_offset_y = int(ratio * (total_h - visible_h))

    def handle_events(self, events):
        if not self.active: return False

        for event in events:
            if self.waiting_for_key:
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        self.waiting_for_key = None
                        continue

                    if self.active_tab == 'keyboard_mouse':
                        conflict = keybind_manager.get_kb_action_for_key(event.key)
                        self._attempt_bind(event.key, conflict)
                    continue

                elif event.type == pygame.MOUSEBUTTONDOWN:
                    if self.active_tab == 'keyboard_mouse':
                        mouse_val = -event.button
                        conflict = keybind_manager.get_kb_action_for_key(mouse_val)
                        self._attempt_bind(mouse_val, conflict)
                    continue

                elif event.type == pygame.JOYBUTTONDOWN:
                    if self.active_tab == 'joystick':
                        conflict = keybind_manager.get_joy_action_for_key(event.button)
                        self._attempt_bind(event.button, conflict)
                    continue
                continue

            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self.active = False
                continue

            if event.type == pygame.MOUSEWHEEL:
                self.scroll_offset_y -= event.y * int(30 * config.UI_SCALE)
                self._clamp_scroll()
                continue
                
            if event.type == pygame.MOUSEMOTION:
                if self.is_dragging_scrollbar:
                    self._handle_scroll_drag(event.pos[1])
                    continue 

                elif self.is_scrolling_content:
                    delta_y = event.pos[1] - self.content_drag_last_y
                    self.content_drag_last_y = event.pos[1]
                    self.scroll_offset_y -= delta_y 
                    self._clamp_scroll()
                    continue 

            if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                self.is_dragging_scrollbar = False
                self.is_scrolling_content = False
                continue

            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                _, _, _, tab_kb_rect, tab_joy_rect, list_rect, bar_rect, reset_btn_rect, back_btn_rect = self.get_rects()
                mouse_pos = event.pos

                if back_btn_rect.collidepoint(mouse_pos):
                    self._play_click()
                    self.active = False
                    continue

                if reset_btn_rect.collidepoint(mouse_pos):
                    self._play_click()
                    if self.active_tab == 'keyboard_mouse':
                        for action, data in DEFAULT_KB_MOUSE_BINDS.items():
                            keybind_manager.kb_binds[action] = data['val']
                    else:
                        for action, data in DEFAULT_JOYSTICK_BINDS.items():
                            keybind_manager.joy_binds[action] = data['val']
                    keybind_manager.save()
                    continue

                if bar_rect.collidepoint(mouse_pos):
                    self.is_dragging_scrollbar = True
                    self._handle_scroll_drag(mouse_pos[1])
                    continue
                
                if tab_kb_rect.collidepoint(mouse_pos):
                    self._play_click()
                    self.active_tab = 'keyboard_mouse'
                    self.scroll_offset_y = 0
                    continue

                if tab_joy_rect.collidepoint(mouse_pos):
                    self._play_click()
                    self.active_tab = 'joystick'
                    self.scroll_offset_y = 0
                    continue

                clicked_button = False
                if list_rect.collidepoint(mouse_pos):
                    y_offset = list_rect.y - self.scroll_offset_y
                    binds = DEFAULT_KB_MOUSE_BINDS if self.active_tab == 'keyboard_mouse' else DEFAULT_JOYSTICK_BINDS

                    for action in binds:
                        row_rect = pygame.Rect(list_rect.x, y_offset, list_rect.width, self.item_height)
                        if row_rect.collidepoint(mouse_pos) and row_rect.bottom > list_rect.top and row_rect.top < list_rect.bottom:
                            btn_w = int(250 * config.UI_SCALE)
                            btn_h = int(35 * config.UI_SCALE)
                            key_btn_rect = pygame.Rect(row_rect.right - btn_w, row_rect.centery - btn_h//2, btn_w, btn_h)
                            
                            if key_btn_rect.collidepoint(mouse_pos):
                                self._play_click()
                                self.waiting_for_key = action
                                clicked_button = True
                                break
                        y_offset += self.item_height

                if list_rect.collidepoint(mouse_pos) and not clicked_button:
                    self.is_scrolling_content = True
                    self.content_drag_last_y = mouse_pos[1]

        return True

    def _attempt_bind(self, new_val, conflict_action):
        binds_ref = DEFAULT_KB_MOUSE_BINDS if self.active_tab == 'keyboard_mouse' else DEFAULT_JOYSTICK_BINDS
        manager_binds = keybind_manager.kb_binds if self.active_tab == 'keyboard_mouse' else keybind_manager.joy_binds

        if conflict_action and conflict_action != self.waiting_for_key:
            conflict_name = binds_ref[conflict_action]['name']
            self.error_message = f"{tr('ui', 'Key in use for:')} {tr('ui', conflict_name)}"
            self.error_timer = pygame.time.get_ticks()
        else:
            manager_binds[self.waiting_for_key] = new_val
            keybind_manager.save()
            self.error_message = ""

        self.waiting_for_key = None

    def get_rects(self):
        scale = config.UI_SCALE
        def S(val): return int(val * scale)
        
        center_x = config.GAME_WIDTH // 2
        center_y = config.GAME_HEIGHT // 2
        
        w = S(900)
        h = S(480)
        
        bg_rect = pygame.Rect(center_x - w//2, center_y - h//2, w, h)
        header_rect = pygame.Rect(bg_rect.x, bg_rect.y, bg_rect.width, S(50))
        
        tab_h = S(38)
        tab_y = header_rect.bottom
        tab_w = bg_rect.width // 2
        tab_kb_rect = pygame.Rect(bg_rect.x, tab_y, tab_w, tab_h)
        tab_joy_rect = pygame.Rect(tab_kb_rect.right, tab_y, tab_w, tab_h)
        
        padding = S(20)
        list_y = tab_kb_rect.bottom + padding
        list_height = bg_rect.bottom - list_y - padding
        
        scrollbar_width = S(12)
        list_rect = pygame.Rect(bg_rect.x + padding, list_y, bg_rect.width - (padding * 2) - scrollbar_width - S(10), list_height)
        bar_rect = pygame.Rect(list_rect.right + S(10), list_y, scrollbar_width, list_height)

        # Reorder buttons: Reset on the left, Back on the right
        btn_width = S(200)
        btn_height = S(45)
        spacing = S(20)
        
        # Center the 2 buttons exactly
        total_btn_width = (btn_width * 2) + spacing
        start_btn_x = center_x - (total_btn_width // 2)
        
        reset_btn_rect = pygame.Rect(start_btn_x, bg_rect.bottom + S(20), btn_width, btn_height)
        back_btn_rect = pygame.Rect(reset_btn_rect.right + spacing, bg_rect.bottom + S(20), btn_width, btn_height)
        
        return center_x, center_y, bg_rect, tab_kb_rect, tab_joy_rect, list_rect, bar_rect, reset_btn_rect, back_btn_rect

    def draw(self, screen, mouse_pos, game=None):
        if game is not None:
            self._game = game
        if not self.active: return

        center_x, center_y, bg_rect, tab_kb_rect, tab_joy_rect, list_rect, bar_rect, reset_btn_rect, back_btn_rect = self.get_rects()

        screen.fill(config.DARK_GRAY)

        pygame.draw.rect(screen, config.GRAY_35, bg_rect, border_radius=10)
        pygame.draw.rect(screen, config.GRAY_80, bg_rect, width=2, border_radius=10)

        header_rect = pygame.Rect(bg_rect.x, bg_rect.y, bg_rect.width, int(50 * config.UI_SCALE))
        pygame.draw.rect(screen, config.GRAY_45, header_rect, border_top_left_radius=10, border_top_right_radius=10)
        pygame.draw.line(screen, config.GRAY_80, header_rect.bottomleft, header_rect.bottomright, 2)
        
        title_surf = config.font_16.render(tr('ui', "Controls Configuration"), False, config.WHITE)
        screen.blit(title_surf, (header_rect.x + 20, header_rect.centery - title_surf.get_height() // 2))

        kb_is_active = self.active_tab == 'keyboard_mouse'
        joy_is_active = self.active_tab == 'joystick'

        kb_color = config.GRAY_35 if kb_is_active else config.GRAY_25
        joy_color = config.GRAY_35 if joy_is_active else config.GRAY_25

        if not kb_is_active and tab_kb_rect.collidepoint(mouse_pos): kb_color = config.GRAY_45
        if not joy_is_active and tab_joy_rect.collidepoint(mouse_pos): joy_color = config.GRAY_45

        pygame.draw.rect(screen, kb_color, tab_kb_rect)
        pygame.draw.rect(screen, joy_color, tab_joy_rect)

        pygame.draw.rect(screen, config.WHITE, tab_kb_rect, width=1)
        pygame.draw.rect(screen, config.WHITE, tab_joy_rect, width=1)

        kb_surf = config.font_16.render(tr('ui', "Keyboard and Mouse"), False, config.WHITE)
        joy_surf = config.font_16.render(tr('ui', "Controller Joystick"), False, config.WHITE)
        screen.blit(kb_surf, kb_surf.get_rect(center=tab_kb_rect.center))
        screen.blit(joy_surf, joy_surf.get_rect(center=tab_joy_rect.center))

        hovered_key_id = None
        if tab_kb_rect.collidepoint(mouse_pos):
            hovered_key_id = "tab_kb"
        elif tab_joy_rect.collidepoint(mouse_pos):
            hovered_key_id = "tab_joy"

        old_clip = screen.get_clip()
        screen.set_clip(list_rect)

        self._clamp_scroll()
        y_offset = list_rect.y - self.scroll_offset_y

        binds_ref = DEFAULT_KB_MOUSE_BINDS if self.active_tab == 'keyboard_mouse' else DEFAULT_JOYSTICK_BINDS
        manager_binds = keybind_manager.kb_binds if self.active_tab == 'keyboard_mouse' else keybind_manager.joy_binds

        for action, data in binds_ref.items():
            name = data['name']
            current_key = manager_binds[action]

            if self.active_tab == 'keyboard_mouse':
                if current_key < 0:
                    btn_num = -current_key
                    if btn_num == 1: key_name = tr('ui', "LEFT CLICK")
                    elif btn_num == 2: key_name = tr('ui', "MIDDLE CLICK")
                    elif btn_num == 3: key_name = tr('ui', "RIGHT CLICK")
                    else: key_name = f"{tr('ui', 'MOUSE BTN')} {btn_num}"
                else:
                    raw_k = pygame.key.name(current_key).upper()
                    key_name = tr('ui', raw_k)
            else:
                raw_joy = JOYSTICK_BTN_NAMES.get(current_key, f"JOY BUTTON {current_key}")
                key_name = tr('ui', raw_joy)

            row_rect = pygame.Rect(list_rect.x, y_offset, list_rect.width, self.item_height)
            
            if row_rect.bottom > list_rect.top and row_rect.top < list_rect.bottom:
                pygame.draw.line(screen, config.GRAY_55, (row_rect.left, row_rect.bottom - 1), (row_rect.right, row_rect.bottom - 1), 1)

                name_surf = config.font_16.render(tr('ui', name), False, config.WHITE)
                screen.blit(name_surf, (row_rect.x + int(10 * config.UI_SCALE), row_rect.centery - name_surf.get_height() // 2))
                
                btn_w = int(250 * config.UI_SCALE)
                btn_h = int(35 * config.UI_SCALE)
                key_btn_rect = pygame.Rect(row_rect.right - btn_w, row_rect.centery - btn_h//2, btn_w, btn_h)

                if key_btn_rect.collidepoint(mouse_pos):
                    hovered_key_id = f"bind_{action}"
                
                display_text = tr('ui', "PRESS ANY KEY...") if self.waiting_for_key == action else key_name
                draw_btn(screen, key_btn_rect, display_text, mouse_pos, enabled=True, base_color=config.GRAY_50)
                
                if self.waiting_for_key == action:
                    pygame.draw.rect(screen, config.BLUE, key_btn_rect, border_radius=4)
                    active_surf = config.font_16.render(display_text, False, config.WHITE)
                    screen.blit(active_surf, active_surf.get_rect(center=key_btn_rect.center))

            y_offset += self.item_height

        screen.set_clip(old_clip)

        total_h = len(binds_ref) * self.item_height
        draw_scrollbar(screen, self.modal_state, bar_rect, list_rect.height, total_h, self.scroll_offset_y)

        if reset_btn_rect.collidepoint(mouse_pos):
            hovered_key_id = "btn_reset"
        elif back_btn_rect.collidepoint(mouse_pos):
            hovered_key_id = "btn_back"

        # Trigger hover sound across tabs, keybind rows, reset, and back buttons
        if hovered_key_id is not None and hovered_key_id != getattr(self, '_last_hovered_id', None):
            if game and hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_hover()
        self._last_hovered_id = hovered_key_id

        draw_btn(screen, reset_btn_rect, "Reset Default", mouse_pos, base_color=config.GRAY_80)
        draw_btn(screen, back_btn_rect, "Back", mouse_pos, base_color=config.GRAY_80)

        if self.error_message:
            if pygame.time.get_ticks() - self.error_timer < 3000:
                err_surf = config.font_16.render(self.error_message, False, config.RED)
                err_bg = pygame.Rect(0, 0, err_surf.get_width() + 40, err_surf.get_height() + 20)
                err_bg.center = (center_x, back_btn_rect.bottom + int(30 * config.UI_SCALE)) 
                
                pygame.draw.rect(screen, config.DARK_GRAY, err_bg, border_radius=6)
                pygame.draw.rect(screen, config.WHITE, err_bg, width=1, border_radius=6)
                screen.blit(err_surf, err_surf.get_rect(center=err_bg.center))
            else:
                self.error_message = ""

keybinds_ui = KeybindsMenuUI()