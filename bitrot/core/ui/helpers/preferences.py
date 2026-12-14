# core/ui/helpers/preferences.py
import pygame
import sys
import os
import subprocess
import core.data.config
from core.data.config import *
from core.data.localization import tr, load_language
from core.ui.modals import draw_scrollbar
from core.systems.mod_manager import mod_manager
from core.ui.helpers.trait_config_loader import sanitize_config_dict

_mod_logo_cache = {}

def _get_mod_logo(mod_info, size):
    """Loads, scales, and caches the mod logo as a square surface."""
    path_key = (mod_info["path"], size)
    if path_key in _mod_logo_cache:
        return _mod_logo_cache[path_key]

    cfg = mod_info.get("config", {})
    logo_file = cfg.get("logo")
    logo_surf = None

    if logo_file:
        clean_logo = logo_file.replace("./", "").replace("\\", "/")
        candidates = [
            os.path.join(mod_info["path"], clean_logo),
            os.path.join(mod_info["path"], logo_file),
            os.path.join(mod_info["path"], os.path.basename(clean_logo))
        ]
        for c in candidates:
            if os.path.exists(c):
                try:
                    raw_img = pygame.image.load(c).convert_alpha()
                    logo_surf = pygame.transform.smoothscale(raw_img, (size, size))
                    break
                except Exception as e:
                    print(f"[Preferences] Error loading mod logo {c}: {e}")

    if not logo_surf:
        # Fallback square placeholder
        logo_surf = pygame.Surface((size, size), pygame.SRCALPHA)
        logo_surf.fill(GRAY_25)
        pygame.draw.rect(logo_surf, GRAY_80, (0, 0, size, size), 1, border_radius=4)
        txt = font_12.render("MOD", False, GRAY_140)
        logo_surf.blit(txt, txt.get_rect(center=(size // 2, size // 2)))

    _mod_logo_cache[path_key] = logo_surf
    return logo_surf

def get_available_resolutions():
    """Returns sorted unique resolutions from 1280x720 up to the hardware max."""
    max_w, max_h = 1280, 720

    # 1. Query display video modes from the driver
    modes = []
    try:
        raw_modes = pygame.display.list_modes()
        if raw_modes and raw_modes != -1:
            modes = raw_modes
            for w, h in modes:
                if w > max_w: max_w = w
                if h > max_h: max_h = h
    except Exception:
        modes = []

    # 2. Query true physical desktop monitor dimensions
    if hasattr(pygame.display, 'get_desktop_sizes'):
        try:
            sizes = pygame.display.get_desktop_sizes()
            if sizes:
                for w, h in sizes:
                    if w > max_w: max_w = w
                    if h > max_h: max_h = h
        except Exception:
            pass

    res_set = set()

    for w, h in modes:
        if w >= 1280 and h >= 720 and w <= max_w and h <= max_h:
            res_set.add((w, h))

    standard_modes = [
        (1280, 720),
        (1360, 768),
        (1366, 768),
        (1440, 900),
        (1600, 900),
        (1680, 1050),
        (1920, 1080),
        (1920, 1200),
        (2560, 1080),
        (2560, 1440),
        (3440, 1440),
        (3840, 2160)
    ]
    for w, h in standard_modes:
        if 1280 <= w <= max_w and 720 <= h <= max_h:
            res_set.add((w, h))

    res_set.add((1280, 720))
    if max_w >= 1280 and max_h >= 720:
        res_set.add((max_w, max_h))

    sorted_modes = sorted(list(res_set), key=lambda r: (r[0], r[1]))
    return [f"{w}x{h}" for w, h in sorted_modes]

def _get_friendly_value_display(key, value):
    try:
        val_float = float(value)
    except Exception:
        return ""

    if 'seconds' in key or '_sec' in key: 
        if val_float >= 60:
            return f"({val_float/60:.1f} {tr('ui', 'min')})"
        return f"({tr('ui', 'sec')})"
        
    return ""

def load_preferences_data(filepath):
    if not os.path.exists(filepath):
        return {}
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            raw = json.load(f)
        return raw.get('preferences', raw)
    except Exception as e:
        print(f"Error loading preferences {filepath}: {e}")
        return {}

def save_preferences_json(data, filepath=None):
    if filepath is None:
        filepath = core.data.config.get_preferences_path(for_save=True)

    existing_prefs = {}
    if os.path.exists(filepath):
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                raw = json.load(f)
            existing_prefs = raw.get('preferences', raw)
        except Exception:
            existing_prefs = {}

    merged = dict(existing_prefs)
    merged.update(data)
    out = {"preferences": sanitize_config_dict(merged)}
    try:
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(out, f, indent=2)
    except Exception as e:
        print(f"Error saving preferences JSON: {e}")

class PreferencesMenuUI:
    def __init__(self):
        self.active = False
        self.active_tab = 'ui'
        self.scroll_offset_y = 0
        self.is_dragging_scrollbar = False
        self.is_scrolling_content = False
        self.content_drag_last_y = 0
        self.settings_data = {}
        self.active_setting = None
        self.item_height = int(45 * UI_SCALE)
        self.dragging_slider = None
        self.available_resolutions = []

        self.lang_dd_open = False
        self.lang_dd_scroll = 0
        self.lang_dd_rect = None
        self.lang_dd_popup_rect = None
        self.lang_dd_option_rects = []
        self.lang_dd_max_scroll = 0

    def _sync_language_with_enabled_mods(self, apply_live=False):
        enabled_langs = mod_manager.get_enabled_languages()
        enabled_codes = [l['code'] for l in enabled_langs]

        ui_lang_node = self.settings_data.get('ui', {}).get('language')
        if isinstance(ui_lang_node, dict):
            cur_val = str(ui_lang_node.get('value', 'en_US'))
            matched = next((c for c in enabled_codes if c.lower() == cur_val.lower()), None)
            ui_lang_node['value'] = matched if matched else 'en_US'

        if apply_live:
            cur_global = str(getattr(core.data.config, 'GAME_LANGUAGE', 'en_US'))
            if not any(c.lower() == cur_global.lower() for c in enabled_codes):
                core.data.config.save_language_to_config('en_US')
                load_language('en_US')

    def toggle(self):
        self.active = not self.active
        self.scroll_offset_y = 0
        self.dragging_slider = None
        self.active_setting = None
        self.lang_dd_open = False
        self.lang_dd_scroll = 0
        self.lang_dd_rect = None
        self.lang_dd_popup_rect = None
        self.lang_dd_option_rects = []
        if self.active:
            path = core.data.config.get_preferences_path()
            self.settings_data = load_preferences_data(path)
            self.available_resolutions = get_available_resolutions()
            ui_cfg = self.settings_data.setdefault('ui', {})
            if 'language' not in ui_cfg:
                ui_cfg['language'] = {
                    'value': getattr(core.data.config, 'GAME_LANGUAGE', 'en_US'),
                    'name': 'Language',
                    'default': 'en_US'
                }
            self._sync_language_with_enabled_mods(apply_live=True)
            player_cfg = self.settings_data.setdefault('player', {})
            if 'view_radius' not in player_cfg:
                cur_vr = int(getattr(core.data.config, 'BASE_PLAYER_VIEW_RADIUS', 12 * TILE_SIZE) // TILE_SIZE)
                player_cfg['view_radius'] = {
                    'value': cur_vr,
                    'name': 'View radius tiles',
                    'default': 12
                }

            if isinstance(player_cfg, dict) and 'zoom' not in player_cfg:
                if any(k in player_cfg for k in ('zoom_start', 'zoom_far', 'zoom_near')):
                    zoom_group = {'name': 'Scroll Zoom'}
                    defaults = {
                        'zoom_start': ('Zoom start', 3.0),
                        'zoom_far': ('Zoom max far', 2.0),
                        'zoom_near': ('Zoom max near', 3.5),
                    }
                    for sub_k, (sub_name, sub_def) in defaults.items():
                        old_entry = player_cfg.pop(sub_k, None)
                        if isinstance(old_entry, dict):
                            zoom_group[sub_k] = old_entry
                        else:
                            zoom_group[sub_k] = {'value': sub_def, 'name': sub_name, 'default': sub_def}
                    player_cfg['zoom'] = zoom_group

            if self.settings_data and self.active_tab not in self.settings_data:
                self.active_tab = list(self.settings_data.keys())[0]
            
            # Snapshot initial values to detect whether restart-tagged settings actually changed
            self.initial_values = {}
            for blk, settings in self.settings_data.items():
                if isinstance(settings, dict):
                    for k, s_obj in settings.items():
                        if isinstance(s_obj, dict):
                            self.initial_values[(blk, k)] = str(s_obj.get('value', ''))

    def _clamp_scroll(self):
        _, _, _, _, _, list_rect, _, _, _, _ = self.get_rects()
        total_h = self._get_total_content_height()
        max_scroll = max(0, total_h - list_rect.height)
        self.scroll_offset_y = max(0, min(self.scroll_offset_y, max_scroll))

    def _handle_scroll_drag(self, my):
        _, _, _, _, _, list_rect, bar_rect, _, _, _ = self.get_rects()
        total_h = self._get_total_content_height()
        visible_h = list_rect.height
        if total_h <= visible_h:
            self.scroll_offset_y = 0
            return
        thumb_h = max(20, (visible_h / total_h) * bar_rect.height)
        track_h = bar_rect.height - thumb_h
        rel_y = my - bar_rect.y - thumb_h / 2
        ratio = max(0.0, min(1.0, rel_y / track_h))
        self.scroll_offset_y = int(ratio * (total_h - visible_h))

    def _get_total_content_height(self):
        scale = UI_SCALE
        def S(val): return int(val * scale)
        if self.active_tab == 'mods':
            from core.systems.mod_manager import mod_manager
            mod_card_h = S(96)
            card_gap = S(8)
            return len(mod_manager.mods_order) * (mod_card_h + card_gap)
        settings = self.settings_data.get(self.active_tab, {})
        return len(settings) * self.item_height

    def _update_volume_setting(self, game, block, key, new_val):
        new_val = round(max(0.0, min(1.0, float(new_val))), 2)

        if block in self.settings_data and key in self.settings_data[block]:
            self.settings_data[block][key]['value'] = str(new_val)

        attr_name = key.upper()
        if hasattr(core.data.config, attr_name):
            setattr(core.data.config, attr_name, new_val)

        if key == 'volume_music':
            if pygame.mixer.get_init():
                pygame.mixer.music.set_volume(new_val)

        if key in ('volume_atmospheric', 'volume_background'):
            wt = getattr(game, 'world_time', None)
            if wt:
                vol_atm = getattr(core.data.config, 'VOLUME_ATMOSPHERIC', new_val)
                for ch in [
                    getattr(wt, 'day_channel', None),
                    getattr(wt, 'night_channel', None),
                    getattr(wt, 'cave_channel', None),
                    getattr(wt, 'rain_channel', None)
                ]:
                    if ch and ch.get_busy():
                        ch.set_volume(0.6 * vol_atm, 0.6 * vol_atm)

    ZOOM_MIN_PCT = 0.50
    ZOOM_MAX_PCT = 2.00

    @staticmethod
    def _get_zoom_percentage(zoom_node):
        if not isinstance(zoom_node, dict):
            return 1.0
        defaults = {'zoom_start': 3.0, 'zoom_far': 2.0, 'zoom_near': 3.5}
        ratios = []
        for sub_k, fallback_def in defaults.items():
            sub_obj = zoom_node.get(sub_k)
            if isinstance(sub_obj, dict):
                try:
                    d_val = float(sub_obj.get('default', fallback_def))
                    v_val = float(sub_obj.get('value', d_val))
                    if d_val > 0:
                        ratios.append(v_val / d_val)
                except (ValueError, TypeError):
                    pass
        if not ratios:
            return 1.0
        return max(PreferencesMenuUI.ZOOM_MIN_PCT, min(PreferencesMenuUI.ZOOM_MAX_PCT, sum(ratios) / len(ratios)))

    def _update_zoom_setting(self, game, block, key, pct):
        pct = round(max(self.ZOOM_MIN_PCT, min(self.ZOOM_MAX_PCT, float(pct))), 2)
        zoom_node = self.settings_data.get(block, {}).get(key)
        if not isinstance(zoom_node, dict):
            return

        defaults = {'zoom_start': 3.0, 'zoom_far': 2.0, 'zoom_near': 3.5}
        for sub_k, fallback_def in defaults.items():
            sub_obj = zoom_node.get(sub_k)
            if isinstance(sub_obj, dict):
                try:
                    d_val = float(sub_obj.get('default', fallback_def))
                except (ValueError, TypeError):
                    d_val = fallback_def
                sub_obj['value'] = round(d_val * pct, 2)

        if 'zoom_start' in zoom_node and isinstance(zoom_node['zoom_start'], dict):
            core.data.config.START_ZOOM = float(zoom_node['zoom_start'].get('value', 3.0))
        if 'zoom_far' in zoom_node and isinstance(zoom_node['zoom_far'], dict):
            core.data.config.FAR_ZOOM = float(zoom_node['zoom_far'].get('value', 2.0))
        if 'zoom_near' in zoom_node and isinstance(zoom_node['zoom_near'], dict):
            core.data.config.NEAR_ZOOM = float(zoom_node['zoom_near'].get('value', 3.5))

        if game and hasattr(game, 'zoom_level'):
            game.zoom_level = max(core.data.config.FAR_ZOOM, min(core.data.config.START_ZOOM, core.data.config.NEAR_ZOOM))

    def get_rects(self):
        scale = UI_SCALE
        def S(val): return int(val * scale)
        center_x = GAME_WIDTH // 2
        center_y = GAME_HEIGHT // 2
        w = S(900)
        h = S(480)
        
        bg_rect = pygame.Rect(center_x - w//2, center_y - h//2, w, h)
        header_rect = pygame.Rect(bg_rect.x, bg_rect.y, bg_rect.width, S(50))
        
        # Tabs placed flush under header (matching Keybinds / Controls modal)
        tab_h = S(38)
        tab_y = header_rect.bottom
        categories = list(self.settings_data.keys())
        
        if 'mods' not in categories:
            categories.append('mods')
            
        cat_order = ['ui', 'audio', 'player', 'mods']
        ordered_cats = [c for c in cat_order if c in categories]
        for c in categories:
            if c not in ordered_cats:
                ordered_cats.append(c)
        categories = ordered_cats

        total_tabs = max(1, len(categories))

        tab_w = bg_rect.width // total_tabs
        tab_rects = {}
        for i, cat in enumerate(categories):
            cur_w = tab_w if i < total_tabs - 1 else (bg_rect.width - (tab_w * i))
            tab_rects[cat] = pygame.Rect(bg_rect.x + (i * tab_w), tab_y, cur_w, tab_h)

        padding = S(20)
        list_y = tab_y + tab_h + padding
        list_height = bg_rect.bottom - list_y - padding
        
        scrollbar_width = S(12)
        list_rect = pygame.Rect(bg_rect.x + padding, list_y, bg_rect.width - (padding * 2) - scrollbar_width - S(10), list_height)
        bar_rect = pygame.Rect(list_rect.right + S(10), list_y, scrollbar_width, list_height)

        btn_width = S(200)
        btn_height = S(45)
        spacing = S(20)
        
        total_btn_width = (btn_width * 3) + (spacing * 2)
        start_btn_x = center_x - (total_btn_width // 2)
        
        apply_btn_rect = pygame.Rect(start_btn_x, bg_rect.bottom + S(20), btn_width, btn_height)
        reset_btn_rect = pygame.Rect(apply_btn_rect.right + spacing, bg_rect.bottom + S(20), btn_width, btn_height)
        back_btn_rect = pygame.Rect(reset_btn_rect.right + spacing, bg_rect.bottom + S(20), btn_width, btn_height)
        
        return center_x, center_y, bg_rect, header_rect, tab_rects, list_rect, bar_rect, apply_btn_rect, reset_btn_rect, back_btn_rect

    def handle_events(self, game, events):
        if not self.active: 
            return False

        scale = UI_SCALE
        def S(val): return int(val * scale)
        
        for event in events:
            mouse_pos = game._get_scaled_mouse_pos() if hasattr(game, '_get_scaled_mouse_pos') else (event.pos if hasattr(event, 'pos') else pygame.mouse.get_pos())

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    if self.lang_dd_open:
                        self.lang_dd_open = False
                    else:
                        self.active = False
                        self.dragging_slider = None
                    continue

                if self.active_setting:
                    block, key = self.active_setting
                    setting_obj = self.settings_data[block][key]
                    current_val = str(setting_obj['value'])
                    if event.key == pygame.K_BACKSPACE:
                        setting_obj['value'] = current_val[:-1]
                    elif event.key == pygame.K_RETURN: 
                        self.active_setting = None
                    else: 
                        setting_obj['value'] = current_val + event.unicode
                    continue

            if event.type == pygame.MOUSEWHEEL:
                if self.lang_dd_open and self.lang_dd_popup_rect and self.lang_dd_popup_rect.collidepoint(mouse_pos):
                    self.lang_dd_scroll = max(0, min(self.lang_dd_scroll - event.y, self.lang_dd_max_scroll))
                    continue
                self.scroll_offset_y -= event.y * int(30 * UI_SCALE)
                self._clamp_scroll()
                continue
                
            if event.type == pygame.MOUSEMOTION:
                if self.dragging_slider:
                    block, key = self.dragging_slider
                    _, _, _, _, _, list_rect, _, _, _, _ = self.get_rects()
                    input_w = S(250)
                    slider_track_x = list_rect.right - input_w + S(8)
                    slider_track_w = input_w - S(68)
                    pct = max(0.0, min(1.0, (mouse_pos[0] - slider_track_x) / max(1, slider_track_w)))
                    if block == 'player' and key == 'zoom':
                        zoom_pct = self.ZOOM_MIN_PCT + pct * (self.ZOOM_MAX_PCT - self.ZOOM_MIN_PCT)
                        self._update_zoom_setting(game, block, key, zoom_pct)
                    else:
                        self._update_volume_setting(game, block, key, pct)
                    continue

                if self.is_dragging_scrollbar:
                    self._handle_scroll_drag(mouse_pos[1])
                elif self.is_scrolling_content:
                    delta_y = mouse_pos[1] - self.content_drag_last_y
                    self.content_drag_last_y = mouse_pos[1]
                    self.scroll_offset_y -= delta_y 
                    self._clamp_scroll()
                continue 

            if event.type == pygame.MOUSEBUTTONUP and getattr(event, 'button', 1) == 1:
                if self.dragging_slider:
                    self.dragging_slider = None
                    save_preferences_json(self.settings_data, core.data.config.get_preferences_path(for_save=True))

                self.is_dragging_scrollbar = False
                self.is_scrolling_content = False
                continue

            if event.type == pygame.MOUSEBUTTONDOWN and getattr(event, 'button', 1) == 1:
                self.active_setting = None
                _, _, _, _, tab_rects, list_rect, bar_rect, apply_btn, reset_btn, back_btn = self.get_rects()

                if self.lang_dd_open and self.active_tab == 'ui':
                    picked_lang = None
                    for opt_code, opt_rect in self.lang_dd_option_rects:
                        if opt_rect.collidepoint(mouse_pos):
                            picked_lang = opt_code
                            break

                    if picked_lang:
                        self.settings_data.setdefault('ui', {}).setdefault('language', {})['value'] = picked_lang
                        self.lang_dd_open = False
                        if game and hasattr(game, 'sound_manager'):
                            game.sound_manager.play_ui_click()
                        continue

                    if self.lang_dd_popup_rect and self.lang_dd_popup_rect.collidepoint(mouse_pos):
                        continue

                    self.lang_dd_open = False
                    if self.lang_dd_rect and self.lang_dd_rect.collidepoint(mouse_pos):
                        if game and hasattr(game, 'sound_manager'):
                            game.sound_manager.play_ui_click()
                        continue
                    continue

                if back_btn.collidepoint(mouse_pos):
                    if game and hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    self.lang_dd_open = False
                    self.active = False
                    self.dragging_slider = None
                    continue

                if apply_btn.collidepoint(mouse_pos):
                    self.lang_dd_open = False
                    self._sync_language_with_enabled_mods(apply_live=False)
                    save_preferences_json(self.settings_data, core.data.config.get_preferences_path(for_save=True))

                    # Check if any setting marked restart=true changed value
                    needs_restart = False
                    for blk, settings in self.settings_data.items():
                        if isinstance(settings, dict):
                            for k, s_obj in settings.items():
                                if isinstance(s_obj, dict) and s_obj.get('restart') is True:
                                    init_v = self.initial_values.get((blk, k))
                                    if init_v is not None and str(s_obj.get('value', '')) != init_v:
                                        needs_restart = True
                                        break
                            if needs_restart:
                                break

                    if needs_restart:
                        pygame.quit()
                        if sys.argv[0].endswith('.py'):
                            subprocess.Popen([sys.executable] + sys.argv)
                        else:
                            executable_path = os.path.abspath(sys.argv[0])
                            subprocess.Popen([executable_path] + sys.argv[1:])
                        sys.exit(0)
                    else:
                        # Apply live runtime preferences without restarting
                        new_lang = self.settings_data.get('ui', {}).get('language', {}).get('value')
                        if new_lang and str(new_lang).lower() != str(core.data.config.GAME_LANGUAGE).lower():
                            core.data.config.save_language_to_config(new_lang)
                            load_language(new_lang)

                        vr_val = self.settings_data.get('player', {}).get('view_radius', {}).get('value')
                        if vr_val is not None:
                            try:
                                core.data.config.BASE_PLAYER_VIEW_RADIUS = int(vr_val) * TILE_SIZE
                                if game and hasattr(game, 'player_view_radius'):
                                    game.player_view_radius = core.data.config.BASE_PLAYER_VIEW_RADIUS
                            except (ValueError, TypeError):
                                pass

                        if game and hasattr(game, 'sound_manager'):
                            game.sound_manager.play_ui_click()

                        self.active = False
                        self.dragging_slider = None
                        continue

                if reset_btn.collidepoint(mouse_pos):
                    if game and hasattr(game, 'sound_manager'):
                        game.sound_manager.play_ui_click()
                    self.lang_dd_open = False
                    for block, settings in self.settings_data.items():
                        for key, setting_obj in settings.items():
                            if block == 'player' and key == 'zoom' and isinstance(setting_obj, dict):
                                for sub_k in ('zoom_start', 'zoom_far', 'zoom_near'):
                                    sub_obj = setting_obj.get(sub_k)
                                    if isinstance(sub_obj, dict) and 'default' in sub_obj:
                                        sub_obj['value'] = sub_obj['default']
                                self._update_zoom_setting(game, block, key, 1.0)
                            elif isinstance(setting_obj, dict) and 'default' in setting_obj:
                                setting_obj['value'] = setting_obj['default']
                                if key in ('ui_crt_filter', 'crt_filter'):
                                    bool_state = str(setting_obj['default']).lower() == 'true'
                                    setattr(core.data.config, 'UI_CRT_FILTER', bool_state)
                                    setattr(core.data.config, 'CRT_FILTER', bool_state)
                                if 'volume' in key:
                                    try:
                                        def_val = float(setting_obj['default'])
                                        self._update_volume_setting(game, block, key, def_val)
                                    except Exception:
                                        pass
                    save_preferences_json(self.settings_data, core.data.config.get_preferences_path(for_save=True))
                    def_lang = self.settings_data.get('ui', {}).get('language', {}).get('value', 'en_US')
                    if str(def_lang).lower() != str(core.data.config.GAME_LANGUAGE).lower():
                        core.data.config.save_language_to_config(def_lang)
                        load_language(def_lang)

                    continue

                # Category Tab Clicks (Exact keybinds tab pattern)
                tab_clicked = False
                for cat, r in tab_rects.items():
                    if r.collidepoint(mouse_pos):
                        if self.active_tab != cat:
                            self.active_tab = cat
                            self.scroll_offset_y = 0
                            self.dragging_slider = None
                            self.active_setting = None
                            self.lang_dd_open = False
                            if game and hasattr(game, 'sound_manager'):
                                game.sound_manager.play_ui_click()
                        tab_clicked = True
                        break
                if tab_clicked:
                    continue

                if bar_rect.collidepoint(mouse_pos):
                    self.is_dragging_scrollbar = True
                    self._handle_scroll_drag(mouse_pos[1])
                    continue

                clicked_input = False
                if list_rect.collidepoint(mouse_pos):
                    y_off = list_rect.y - self.scroll_offset_y
                    
                    if self.active_tab == 'mods':
                        from core.systems.mod_manager import mod_manager
                        mod_card_h = S(96)
                        card_gap = S(8)
                        cb_size = S(24)
                        btn_w = S(26)
                        btn_h = S(22)

                        for idx, mod_name in enumerate(mod_manager.mods_order):
                            if mod_name not in mod_manager.available_mods:
                                continue

                            row_rect = pygame.Rect(list_rect.x, y_off, list_rect.width, mod_card_h)
                            if row_rect.bottom > list_rect.top and row_rect.top < list_rect.bottom:
                                cb_rect = pygame.Rect(row_rect.right - cb_size - S(14), row_rect.centery - cb_size // 2, cb_size, cb_size)
                                btn_x = cb_rect.left - btn_w - S(12)
                                btn_up_rect = pygame.Rect(btn_x, row_rect.centery - btn_h - S(2), btn_w, btn_h)
                                btn_down_rect = pygame.Rect(btn_x, row_rect.centery + S(2), btn_w, btn_h)

                                # 1. Checkbox Toggle
                                if cb_rect.collidepoint(mouse_pos):
                                    mod_manager.toggle_mod_enabled(mod_name)
                                    self.settings_data['mods'] = {
                                        'enabled': mod_manager.enabled_mods,
                                        'order': mod_manager.mods_order
                                    }
                                    self._sync_language_with_enabled_mods(apply_live=True)
                                    if game and hasattr(game, 'sound_manager'):
                                        game.sound_manager.play_ui_click()
                                    clicked_input = True
                                    break

                                # 2. Move Up (Toward #1 top priority)
                                if idx > 0 and btn_up_rect.collidepoint(mouse_pos):
                                    mod_manager.move_mod_up(mod_name)
                                    self.settings_data['mods'] = {
                                        'enabled': mod_manager.enabled_mods,
                                        'order': mod_manager.mods_order
                                    }
                                    if game and hasattr(game, 'sound_manager'):
                                        game.sound_manager.play_ui_click()
                                    clicked_input = True
                                    break

                                # 3. Move Down (Toward bottom)
                                if idx < len(mod_manager.mods_order) - 1 and btn_down_rect.collidepoint(mouse_pos):
                                    mod_manager.move_mod_down(mod_name)
                                    self.settings_data['mods'] = {
                                        'enabled': mod_manager.enabled_mods,
                                        'order': mod_manager.mods_order
                                    }
                                    if game and hasattr(game, 'sound_manager'):
                                        game.sound_manager.play_ui_click()
                                    clicked_input = True
                                    break

                            y_off += mod_card_h + card_gap
                        if clicked_input:
                            continue

                    block = self.active_tab
                    settings = self.settings_data.get(block, {})

                    for key, val_data in settings.items():
                        row_rect = pygame.Rect(list_rect.x, y_off, list_rect.width, self.item_height)
                        if row_rect.collidepoint(mouse_pos) and row_rect.bottom > list_rect.top and row_rect.top < list_rect.bottom:
                            input_w = S(250)
                            input_rect = pygame.Rect(row_rect.right - input_w, row_rect.centery - S(15), input_w, S(30))
                            
                            if 'volume' in key or (block == 'player' and key == 'zoom'):
                                if input_rect.collidepoint(mouse_pos):
                                    self.dragging_slider = (block, key)
                                    slider_track_x = input_rect.x + S(8)
                                    slider_track_w = input_w - S(68)
                                    pct = max(0.0, min(1.0, (mouse_pos[0] - slider_track_x) / max(1, slider_track_w)))
                                    if block == 'player' and key == 'zoom':
                                        zoom_pct = self.ZOOM_MIN_PCT + pct * (self.ZOOM_MAX_PCT - self.ZOOM_MIN_PCT)
                                        self._update_zoom_setting(game, block, key, zoom_pct)
                                    else:
                                        self._update_volume_setting(game, block, key, pct)
                                    clicked_input = True
                                    break
                            elif input_rect.collidepoint(mouse_pos):
                                str_val = str(val_data.get('value')).lower()
                                is_bool = str_val in ('true', 'false')
                                is_cycle = (key in ['resolution', 'ui_resolution', 'window_mode', 'view_radius'])

                                dir_step = -1 if mouse_pos[0] < input_rect.centerx else 1

                                if key == 'language':
                                    self.lang_dd_open = not self.lang_dd_open
                                    self.lang_dd_scroll = 0
                                    if game and hasattr(game, 'sound_manager'):
                                        game.sound_manager.play_ui_click()
                                elif is_bool:
                                    new_val = "false" if str_val == "true" else "true"
                                    self.settings_data[block][key]['value'] = new_val

                                    if key in ('ui_crt_filter', 'crt_filter'):
                                        bool_state = (new_val == 'true')
                                        setattr(core.data.config, 'UI_CRT_FILTER', bool_state)
                                        setattr(core.data.config, 'CRT_FILTER', bool_state)

                                    if game and hasattr(game, 'sound_manager'):
                                        game.sound_manager.play_ui_click()
                                elif is_cycle:
                                    if key in ['resolution', 'ui_resolution']:
                                        res_list = self.available_resolutions or get_available_resolutions()
                                        self.available_resolutions = res_list
                                        current_val = str(val_data.get('value', '1280x720')).strip().lower()
                                        idx = 0
                                        for i, r_cand in enumerate(res_list):
                                            if r_cand.lower() == current_val:
                                                idx = i
                                                break
                                        new_idx = (idx + dir_step) % len(res_list)
                                        self.settings_data[block][key]['value'] = res_list[new_idx]
                                        if game and hasattr(game, 'sound_manager'):
                                            game.sound_manager.play_ui_click()

                                    elif key == 'window_mode':
                                        modes = ['windowed', 'fullscreen']
                                        current_val = str(val_data['value']).lower()
                                        idx = modes.index(current_val) if current_val in modes else 0
                                        self.settings_data[block][key]['value'] = modes[(idx + dir_step) % len(modes)]
                                        if game and hasattr(game, 'sound_manager'):
                                            game.sound_manager.play_ui_click()
                                    elif key == 'view_radius':
                                        try:
                                            cur_vr = int(float(val_data.get('value', 12)))
                                        except (ValueError, TypeError):
                                            cur_vr = 12
                                        new_vr = cur_vr + (1 * dir_step)
                                        if new_vr < 6:
                                            new_vr = 24
                                        elif new_vr > 24:
                                            new_vr = 6
                                        self.settings_data[block][key]['value'] = new_vr
                                        core.data.config.BASE_PLAYER_VIEW_RADIUS = new_vr * TILE_SIZE
                                        if game and hasattr(game, 'player_view_radius'):
                                            game.player_view_radius = core.data.config.BASE_PLAYER_VIEW_RADIUS
                                        if game and hasattr(game, 'sound_manager'):
                                            game.sound_manager.play_ui_click()
                                else:
                                    self.active_setting = (block, key)
                                clicked_input = True
                        y_off += self.item_height

                if list_rect.collidepoint(mouse_pos) and not clicked_input:
                    self.is_scrolling_content = True
                    self.content_drag_last_y = mouse_pos[1]

        return True

    def draw(self, screen, mouse_pos, game=None):
        if not self.active: 
            return

        def S(val): return int(val * UI_SCALE)
        center_x, center_y, bg_rect, header_rect, tab_rects, list_rect, bar_rect, apply_btn, reset_btn, back_btn = self.get_rects()

        screen.fill(DARK_GRAY)
        pygame.draw.rect(screen, GRAY_35, bg_rect, border_radius=10)
        pygame.draw.rect(screen, GRAY_80, bg_rect, width=2, border_radius=10)

        # Header Title
        pygame.draw.rect(screen, GRAY_45, header_rect, border_top_left_radius=10, border_top_right_radius=10)
        pygame.draw.line(screen, GRAY_80, header_rect.bottomleft, header_rect.bottomright, 2)
        title_surf = font_16.render(tr('ui', "Global Preferences"), False, WHITE)
        screen.blit(title_surf, (header_rect.x + 20, header_rect.centery - title_surf.get_height() // 2))

        # Category Tabs (Exact match with Controls / Keybinds modal tabs)
        hovered_pref_id = None
        for cat, r in tab_rects.items():
            is_active_tab = (cat == self.active_tab)
            tab_color = GRAY_35 if is_active_tab else GRAY_25
            if not is_active_tab and r.collidepoint(mouse_pos):
                tab_color = GRAY_45
                hovered_pref_id = f"tab_{cat}"

            pygame.draw.rect(screen, tab_color, r)
            pygame.draw.rect(screen, WHITE, r, width=1)

            display_tab = "UI" if cat.lower() == 'ui' else cat.capitalize()
            tab_surf = font_16.render(tr('ui', display_tab), False, WHITE)
            screen.blit(tab_surf, tab_surf.get_rect(center=r.center))

        old_clip = screen.get_clip()
        screen.set_clip(list_rect)
        self._clamp_scroll()

        # Render Active Tab Settings
        y_off = list_rect.y - self.scroll_offset_y
        
        if self.active_tab == 'mods':
            
            mod_card_h = S(96)
            card_gap = S(8)
            logo_size = S(76)
            cb_size = S(24)
            btn_w = S(26)
            btn_h = S(22)
            total_mods = len(mod_manager.mods_order)

            for idx, mod_name in enumerate(mod_manager.mods_order):
                if mod_name not in mod_manager.available_mods:
                    continue

                mod_info = mod_manager.available_mods[mod_name]
                cfg = mod_info.get('config', {})
                version = cfg.get('version', '1.0.0')
                author = cfg.get('author', 'Unknown')
                description = cfg.get('description', 'No description provided.')
                repo = cfg.get('repository', '')

                row_rect = pygame.Rect(list_rect.x, y_off, list_rect.width, mod_card_h)
                if row_rect.bottom > list_rect.top and row_rect.top < list_rect.bottom:
                    is_hovered = row_rect.collidepoint(mouse_pos)
                    pygame.draw.rect(screen, GRAY_45 if is_hovered else DARK_GRAY, row_rect, border_radius=6)
                    pygame.draw.rect(screen, GRAY_80 if is_hovered else GRAY_50, row_rect, 1, border_radius=6)

                    # 1. Square Logo
                    logo_surf = _get_mod_logo(mod_info, logo_size)
                    logo_rect = pygame.Rect(row_rect.x + S(10), row_rect.y + (mod_card_h - logo_size) // 2, logo_size, logo_size)
                    screen.blit(logo_surf, logo_rect)
                    pygame.draw.rect(screen, GRAY_70, logo_rect, 1, border_radius=4)

                    # 2. Checkbox (Enable / Disable)
                    is_enabled = mod_name in mod_manager.enabled_mods
                    cb_rect = pygame.Rect(row_rect.right - cb_size - S(14), row_rect.centery - cb_size // 2, cb_size, cb_size)

                    pygame.draw.rect(screen, GRAY_25, cb_rect, border_radius=4)
                    pygame.draw.rect(screen, WHITE if cb_rect.collidepoint(mouse_pos) else GRAY, cb_rect, 1, border_radius=4)
                    if is_enabled:
                        pygame.draw.rect(screen, GREEN, cb_rect.inflate(-S(8), -S(8)), border_radius=2)

                    # 3. Up and Down Arrow Reorder Buttons
                    btn_x = cb_rect.left - btn_w - S(12)
                    btn_up_rect = pygame.Rect(btn_x, row_rect.centery - btn_h - S(2), btn_w, btn_h)
                    btn_down_rect = pygame.Rect(btn_x, row_rect.centery + S(2), btn_w, btn_h)

                    can_up = (idx > 0)
                    can_down = (idx < total_mods - 1)

                    up_hover = btn_up_rect.collidepoint(mouse_pos) and can_up
                    down_hover = btn_down_rect.collidepoint(mouse_pos) and can_down

                    # Draw UP button
                    up_bg = GRAY_60 if up_hover else GRAY_35
                    up_border = YELLOW if up_hover else (WHITE if can_up else GRAY_50)
                    pygame.draw.rect(screen, up_bg, btn_up_rect, border_radius=3)
                    pygame.draw.rect(screen, up_border, btn_up_rect, 1, border_radius=3)
                    up_arrow_col = YELLOW if up_hover else (WHITE if can_up else GRAY_80)
                    pygame.draw.polygon(screen, up_arrow_col, [
                        (btn_up_rect.centerx, btn_up_rect.centery - S(4)),
                        (btn_up_rect.centerx - S(5), btn_up_rect.centery + S(4)),
                        (btn_up_rect.centerx + S(5), btn_up_rect.centery + S(4))
                    ])

                    # Draw DOWN button
                    down_bg = GRAY_60 if down_hover else GRAY_35
                    down_border = YELLOW if down_hover else (WHITE if can_down else GRAY_50)
                    pygame.draw.rect(screen, down_bg, btn_down_rect, border_radius=3)
                    pygame.draw.rect(screen, down_border, btn_down_rect, 1, border_radius=3)
                    down_arrow_col = YELLOW if down_hover else (WHITE if can_down else GRAY_80)
                    pygame.draw.polygon(screen, down_arrow_col, [
                        (btn_down_rect.centerx, btn_down_rect.centery + S(4)),
                        (btn_down_rect.centerx - S(5), btn_down_rect.centery - S(4)),
                        (btn_down_rect.centerx + S(5), btn_down_rect.centery - S(4))
                    ])

                    # 4. Text Information Area
                    text_x = logo_rect.right + S(12)
                    max_text_w = btn_x - text_x - S(10)

                    # Title, Version & Priority Badge (#1 Top, #2, etc.)
                    name_surf = font_16.render(mod_name, False, GREEN if is_enabled else WHITE)
                    screen.blit(name_surf, (text_x, row_rect.y + S(8)))

                    ver_surf = font_12.render(f"v{version}", False, GRAY_140)
                    screen.blit(ver_surf, (text_x + name_surf.get_width() + S(8), row_rect.y + S(11)))

                    badge_str = f"#{idx + 1} ({tr('ui', 'Top')})" if idx == 0 else f"#{idx + 1}"
                    badge_color = GOLD if idx == 0 else GRAY_170
                    badge_surf = font_12.render(badge_str, False, badge_color)
                    screen.blit(badge_surf, (text_x + name_surf.get_width() + ver_surf.get_width() + S(16), row_rect.y + S(11)))

                    # Author
                    author_str = f"{tr('ui', 'Author')}: {author}"
                    author_surf = font_12.render(author_str, False, WHEAT_GOLD)
                    screen.blit(author_surf, (text_x, row_rect.y + S(30)))

                    # Description
                    desc_str = description
                    while font_12.size(desc_str)[0] > max_text_w and len(desc_str) > 5:
                        desc_str = desc_str[:-4] + "..."
                    desc_surf = font_12.render(desc_str, False, LIGHT_GRAY)
                    screen.blit(desc_surf, (text_x, row_rect.y + S(50)))

                    # Repository
                    if repo:
                        repo_str = repo
                        while font_12.size(repo_str)[0] > max_text_w and len(repo_str) > 8:
                            repo_str = repo_str[:-4] + "..."
                        repo_surf = font_12.render(repo_str, False, CERULEAN_BLUE)
                        screen.blit(repo_surf, (text_x, row_rect.y + S(70)))

                y_off += mod_card_h + card_gap
        else:
            block = self.active_tab
            settings = self.settings_data.get(block, {})

            for key, val_data in settings.items():
                row_rect = pygame.Rect(list_rect.x, y_off, list_rect.width, self.item_height)
                if row_rect.bottom > list_rect.top and row_rect.top < list_rect.bottom:
                    pygame.draw.line(screen, GRAY_55, (row_rect.left, row_rect.bottom - 1), (row_rect.right, row_rect.bottom - 1), 1)

                    raw_label = val_data.get('name', key)
                    
                    display_label = tr('ui', raw_label)
                    lbl = font_12.render(display_label + ":", False, WHITE)
                    screen.blit(lbl, (row_rect.x + S(10), row_rect.centery - lbl.get_height()//2))

                    val = val_data.get('value')
                    input_w = S(250)
                    input_rect = pygame.Rect(row_rect.right - input_w, row_rect.centery - S(15), input_w, S(30))
                    
                    if input_rect.collidepoint(mouse_pos):
                        hovered_pref_id = f"{block}_{key}"

                    str_val = str(val).lower()
                    is_bool = str_val in ('true', 'false')
                    is_volume = 'volume' in key
                    is_lang_dd = (key == 'language')
                    is_cycle = (key in ['resolution', 'ui_resolution', 'window_mode', 'view_radius'])

                    is_zoom = (block == 'player' and key == 'zoom')

                    friendly_text = _get_friendly_value_display(key, val)
                    if friendly_text and not is_bool and not is_cycle and not is_lang_dd and not is_volume and not is_zoom:
                        info_surf = font_12.render(friendly_text, False, GRAY)
                        screen.blit(info_surf, (input_rect.x - info_surf.get_width() - S(15), row_rect.centery - info_surf.get_height()//2))

                    hovered = input_rect.collidepoint(mouse_pos)

                    # 1. Volume & Scroll Zoom Sliders
                    if is_volume or is_zoom:
                        if is_zoom:
                            pct_val = self._get_zoom_percentage(val_data)
                            slider_ratio = max(0.0, min(1.0, (pct_val - self.ZOOM_MIN_PCT) / (self.ZOOM_MAX_PCT - self.ZOOM_MIN_PCT)))
                            pct_text = f"{int(round(pct_val * 100))}%"
                        else:
                            try:
                                slider_ratio = max(0.0, min(1.0, float(val)))
                            except Exception:
                                slider_ratio = 0.50
                            pct_text = f"{int(round(slider_ratio * 100))}%"

                        is_active_slider = (self.dragging_slider == (block, key)) or hovered

                        slider_track_x = input_rect.x + S(8)
                        slider_track_w = input_w - S(68)
                        slider_track_h = S(8)
                        slider_track_y = input_rect.centery - slider_track_h // 2
                        track_rect = pygame.Rect(slider_track_x, slider_track_y, slider_track_w, slider_track_h)

                        pygame.draw.rect(screen, GRAY_40, track_rect, border_radius=S(4))
                        pygame.draw.rect(screen, GRAY_60, track_rect, 1, border_radius=S(4))

                        fill_w = max(0, min(slider_track_w, int(slider_ratio * slider_track_w)))
                        if fill_w > 0:
                            fill_rect = pygame.Rect(slider_track_x, slider_track_y, fill_w, slider_track_h)
                            pygame.draw.rect(screen, SLATE_CYAN, fill_rect, border_radius=S(4))

                        handle_w = S(12)
                        handle_h = S(20)
                        handle_x = slider_track_x + fill_w
                        handle_rect = pygame.Rect(handle_x - handle_w // 2, input_rect.centery - handle_h // 2, handle_w, handle_h)
                        handle_col = YELLOW if is_active_slider else WHITE
                        pygame.draw.rect(screen, handle_col, handle_rect, border_radius=S(3))
                        pygame.draw.rect(screen, GRAY, handle_rect, 1, border_radius=S(3))

                        txt_surf = font_12.render(pct_text, False, YELLOW if is_active_slider else WHITE)
                        txt_rect = txt_surf.get_rect(midleft=(track_rect.right + S(12), input_rect.centery))
                        screen.blit(txt_surf, txt_rect)

                    # 2. Carousels & Selectors (Resolution, Language, Window Mode, Booleans)
                    # Rendered with exact standard polygon arrows matching world.py and player_setup.py
                    elif is_lang_dd:
                        self.lang_dd_rect = input_rect
                        enabled_langs = mod_manager.get_enabled_languages()
                        matched_lang = next(
                            (l for l in enabled_langs if l['code'].lower() == str(val).lower()),
                            enabled_langs[0]
                        )
                        if matched_lang['code'].lower() != str(val).lower():
                            val_data['value'] = matched_lang['code']

                        bg_color = GRAY_70 if (hovered or self.lang_dd_open) else GRAY_50
                        border_col = YELLOW if self.lang_dd_open else WHITE
                        pygame.draw.rect(screen, bg_color, input_rect, border_radius=3)
                        pygame.draw.rect(screen, border_col, input_rect, 1, border_radius=3)

                        txt_surf = font_12.render(matched_lang['label'], False, YELLOW if self.lang_dd_open else WHITE)
                        screen.blit(txt_surf, (input_rect.centerx - txt_surf.get_width()//2, input_rect.centery - txt_surf.get_height()//2))

                        arrow_cx = input_rect.right - S(12)
                        if self.lang_dd_open:
                            pygame.draw.polygon(screen, YELLOW, [
                                (arrow_cx, input_rect.centery - S(3)),
                                (arrow_cx - S(5), input_rect.centery + S(3)),
                                (arrow_cx + S(5), input_rect.centery + S(3)),
                            ])
                        else:
                            pygame.draw.polygon(screen, WHITE, [
                                (arrow_cx, input_rect.centery + S(3)),
                                (arrow_cx - S(5), input_rect.centery - S(3)),
                                (arrow_cx + S(5), input_rect.centery - S(3)),
                            ])

                    elif is_bool or is_cycle:
                        bg_color = GRAY_70 if hovered else GRAY_50
                        pygame.draw.rect(screen, bg_color, input_rect, border_radius=3)
                        pygame.draw.rect(screen, WHITE, input_rect, 1, border_radius=3)

                        if is_bool:
                            label_str = tr('ui', "True") if str_val == "true" else tr('ui', "False")
                        elif key in ['resolution', 'ui_resolution']:
                            label_str = str(val)
                        elif key == 'window_mode':
                            label_str = tr('ui', str(val).capitalize())
                        elif key == 'view_radius':
                            label_str = f"{val} {tr('ui', 'tiles')}"
                        else:
                            label_str = str(val)

                        txt_surf = font_12.render(label_str, False, WHITE)
                        screen.blit(txt_surf, (input_rect.centerx - txt_surf.get_width()//2, input_rect.centery - txt_surf.get_height()//2))

                        # Standard right arrow polygon
                        pygame.draw.polygon(screen, WHITE, [
                            (input_rect.right - S(8), input_rect.centery),
                            (input_rect.right - S(14), input_rect.centery - S(4)),
                            (input_rect.right - S(14), input_rect.centery + S(4))
                        ])
                        # Standard left arrow polygon
                        pygame.draw.polygon(screen, WHITE, [
                            (input_rect.x + S(8), input_rect.centery),
                            (input_rect.x + S(14), input_rect.centery - S(4)),
                            (input_rect.x + S(14), input_rect.centery + S(4))
                        ])

                    # 3. Numeric / Text Inputs
                    else:
                        is_active = (self.active_setting == (block, key))
                        col = WHITE if is_active else GRAY
                        pygame.draw.rect(screen, GRAY_50, input_rect)
                        pygame.draw.rect(screen, col, input_rect, 1)
                        txt_surf = font_12.render(str(val), False, WHITE)
                        screen.blit(txt_surf, (input_rect.x + S(5), input_rect.centery - txt_surf.get_height()//2))

                y_off += self.item_height

        screen.set_clip(old_clip)
        draw_scrollbar(screen, {}, bar_rect, list_rect.height, self._get_total_content_height(), self.scroll_offset_y)

        self.lang_dd_popup_rect = None
        self.lang_dd_option_rects = []
        if self.active_tab == 'ui' and self.lang_dd_open and self.lang_dd_rect:
            enabled_langs = mod_manager.get_enabled_languages()
            cur_val = str(self.settings_data.get('ui', {}).get('language', {}).get('value', 'en_US'))
            opt_h = S(28)
            max_visible = 6
            self.lang_dd_max_scroll = max(0, len(enabled_langs) - max_visible)
            self.lang_dd_scroll = max(0, min(self.lang_dd_scroll, self.lang_dd_max_scroll))

            vis_count = min(len(enabled_langs), max_visible)
            popup_h = vis_count * opt_h
            if self.lang_dd_rect.bottom + popup_h + S(4) > bg_rect.bottom - S(10) and self.lang_dd_rect.top - popup_h - S(2) >= list_rect.top:
                popup_y = self.lang_dd_rect.top - popup_h - S(2)
            else:
                popup_y = self.lang_dd_rect.bottom + S(2)

            popup_rect = pygame.Rect(self.lang_dd_rect.x, popup_y, self.lang_dd_rect.width, popup_h)
            self.lang_dd_popup_rect = popup_rect

            pygame.draw.rect(screen, DARK_GRAY, popup_rect, border_radius=4)
            pygame.draw.rect(screen, WHITE, popup_rect, width=1, border_radius=4)

            needs_bar = len(enabled_langs) > max_visible
            opt_w = popup_rect.width - (S(10) if needs_bar else 0)

            for i in range(vis_count):
                idx = self.lang_dd_scroll + i
                if idx >= len(enabled_langs):
                    break
                entry = enabled_langs[idx]
                opt_rect = pygame.Rect(popup_rect.x, popup_rect.y + i * opt_h, opt_w, opt_h)
                is_opt_hover = opt_rect.collidepoint(mouse_pos)
                is_selected = (entry['code'].lower() == cur_val.lower())

                if is_opt_hover:
                    pygame.draw.rect(screen, GRAY_70, opt_rect, border_radius=3)
                    hovered_pref_id = f"lang_opt_{entry['code']}"

                txt_col = YELLOW if is_opt_hover else (LIGHT_GREEN if is_selected else WHITE)
                opt_surf = font_12.render(entry['label'], False, txt_col)
                screen.blit(opt_surf, (opt_rect.centerx - opt_surf.get_width() // 2, opt_rect.centery - opt_surf.get_height() // 2))
                self.lang_dd_option_rects.append((entry['code'], opt_rect))

            if needs_bar:
                b_x = popup_rect.right - S(8)
                b_track = pygame.Rect(b_x, popup_rect.y + S(3), S(5), popup_rect.height - S(6))
                pygame.draw.rect(screen, GRAY_40, b_track, border_radius=2)
                h_h = max(S(14), int((vis_count / len(enabled_langs)) * b_track.height))
                pct = self.lang_dd_scroll / max(1, self.lang_dd_max_scroll)
                h_y = b_track.y + int(pct * (b_track.height - h_h))
                pygame.draw.rect(screen, GRAY_150, pygame.Rect(b_x, h_y, S(5), h_h), border_radius=2)

        # Hover audio tracker
        if apply_btn.collidepoint(mouse_pos):
            hovered_pref_id = "btn_apply"
        elif reset_btn.collidepoint(mouse_pos):
            hovered_pref_id = "btn_reset"
        elif back_btn.collidepoint(mouse_pos):
            hovered_pref_id = "btn_back"

        if hovered_pref_id is not None and hovered_pref_id != getattr(self, '_last_hovered_id', None):
            if game and hasattr(game, 'sound_manager'):
                game.sound_manager.play_ui_hover()
        self._last_hovered_id = hovered_pref_id

        def _draw_btn(rect, text, col):
            hovered = rect.collidepoint(mouse_pos)
            color = (min(255, col[0]+30), min(255, col[1]+30), min(255, col[2]+30)) if hovered else col
            pygame.draw.rect(screen, color, rect, border_radius=4)
            t_surf = font_16.render(tr('ui', text), False, WHITE)
            screen.blit(t_surf, (rect.centerx - t_surf.get_width()//2, rect.centery - t_surf.get_height()//2))

        _draw_btn(apply_btn, "Apply", GRAY_80)
        _draw_btn(reset_btn, "Reset", GRAY_80)
        _draw_btn(back_btn, "Back", GRAY_80)

        if self.active_tab == 'mods' and hasattr(self, '_mod_tooltip') and self._mod_tooltip:
            name, desc, status, col = self._mod_tooltip
            lines = desc.split('\n')
            w = max(font_12.size(name)[0], font_12.size(status)[0], max([font_12.size(l)[0] for l in lines] + [0])) + 20
            h = 20 + 20 + len(lines)*15 + 10
            
            tt_x = min(mouse_pos[0] + 15, GAME_WIDTH - w - 5)
            tt_y = min(mouse_pos[1] + 15, GAME_HEIGHT - h - 5)
            
            tt_rect = pygame.Rect(tt_x, tt_y, w, h)
            pygame.draw.rect(screen, BLACK, tt_rect)
            pygame.draw.rect(screen, WHITE, tt_rect, 1)
            
            screen.blit(font_12.render(name, False, WHITE), (tt_rect.x+10, tt_rect.y+10))
            screen.blit(font_12.render(status, False, col), (tt_rect.x+10, tt_rect.y+30))
            cy = tt_rect.y+50
            for l in lines:
                screen.blit(font_12.render(l, False, GRAY), (tt_rect.x+10, cy))
                cy+=15
            self._mod_tooltip = None

preferences_ui = PreferencesMenuUI()