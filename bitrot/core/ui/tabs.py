import pygame
from core.data.config import *
from core.ui.modals import BaseModal
from core.data.localization import tr

class Tabs:
    def __init__(self, surface, modal, tabs_data, assets):
        self.surface = surface
        self.modal = modal
        self.tabs_data = tabs_data
        self.assets = assets
        self.base_modal = BaseModal(surface, modal, assets, "") # assets and title are not needed here
        self.tab_rects = []

        # Ensure initial active tab is set correctly
        if 'active_tab' not in self.modal or self.modal['active_tab'] not in {tab['label'] for tab in self.tabs_data}:
            self.modal['active_tab'] = self.tabs_data[0]['label'] if self.tabs_data else None

    def _load_tab_icons(self):
        for tab in self.tabs_data:
            if 'icon_loaded' in tab and tab['icon_loaded']: # Avoid reloading/rescaling
                 continue
            try:
                if 'icon' in tab and isinstance(tab['icon'], pygame.Surface):
                    # If icon surface is passed directly, scale it
                    tab['icon'] = pygame.transform.scale(tab['icon'], (24, 24))
                elif 'icon_path' in tab:
                    # Load from path if path is provided
                    img = pygame.image.load(tab['icon_path']).convert_alpha()
                    tab['icon'] = pygame.transform.scale(img, (24, 24))
                else:
                    tab['icon'] = None
                tab['icon_loaded'] = True # Mark as loaded
            except Exception as e:
                print(f"Error loading tab icon: {e}")
                tab['icon'] = None
                tab['icon_loaded'] = False # Mark as failed

    def draw(self, game=None, mouse_pos=None):
        # Update base_modal's position to reflect the current modal's position
        self.base_modal.modal_x = self.modal['position'][0]
        self.base_modal.modal_y = self.modal['position'][1]
        self.base_modal.modal_w = self.modal['rect'].width
        self.base_modal.modal_h = self.modal['rect'].height

        self._load_tab_icons() # Ensure icons are loaded/scaled
        self.tab_rects = []

        if not self.tabs_data: # Handle case with no tabs
             self.modal['tab_rects'] = [] # Store empty list
             self.modal['tab_bar_rect'] = None
             return

        # Calculate tab widths dynamically; enable 5-tab carousel on narrow modals when > 5 tabs exist
        total_tabs = len(self.tabs_data)
        tab_height = 30 # Hardcoded tab height
        tab_y = self.base_modal.modal_y + self.base_modal.header_h
        self.modal['tab_bar_rect'] = pygame.Rect(self.base_modal.modal_x, tab_y, self.base_modal.modal_w, tab_height)
        current_active_label = self.modal.get('active_tab', 'NONE SET')

        max_visible = 5
        use_carousel = (total_tabs > max_visible and self.base_modal.modal_w < 512)

        if use_carousel:
            max_scroll = total_tabs - max_visible
            scroll_offset = max(0, min(int(self.modal.get('tab_scroll_offset', 0)), max_scroll))

            if self.modal.get('_last_active_tab_for_scroll') != current_active_label:
                active_idx = next((idx for idx, t in enumerate(self.tabs_data) if t.get('label') == current_active_label), None)
                if active_idx is not None:
                    if active_idx < scroll_offset:
                        scroll_offset = active_idx
                    elif active_idx >= scroll_offset + max_visible:
                        scroll_offset = active_idx - max_visible + 1
                self.modal['_last_active_tab_for_scroll'] = current_active_label

            scroll_offset = max(0, min(scroll_offset, max_scroll))
            self.modal['tab_scroll_offset'] = scroll_offset

            arrow_w = 18
            prev_rect = pygame.Rect(self.base_modal.modal_x, tab_y, arrow_w, tab_height)
            next_rect = pygame.Rect(self.base_modal.modal_x + self.base_modal.modal_w - arrow_w, tab_y, arrow_w, tab_height)
            self.modal['tab_carousel_prev_rect'] = prev_rect
            self.modal['tab_carousel_next_rect'] = next_rect

            usable_w = self.base_modal.modal_w - (arrow_w * 2)
            current_x = self.base_modal.modal_x + arrow_w
            vis_start = scroll_offset
            vis_end = scroll_offset + max_visible
        else:
            self.modal['tab_scroll_offset'] = 0
            self.modal['tab_carousel_prev_rect'] = None
            self.modal['tab_carousel_next_rect'] = None
            self.modal['_last_active_tab_for_scroll'] = current_active_label
            prev_rect = None
            next_rect = None
            usable_w = self.base_modal.modal_w
            current_x = self.base_modal.modal_x
            vis_start = 0
            vis_end = total_tabs

        visible_count = max(1, vis_end - vis_start)

        # 1. Calculate Rects First (1-to-1 with tabs_data; hidden tabs get offscreen rects)
        for i, tab in enumerate(self.tabs_data):
            if vis_start <= i < vis_end:
                vis_i = i - vis_start
                tab_width = usable_w // visible_count
                if vis_i < usable_w % visible_count:
                    tab_width += 1
                tab_rect = pygame.Rect(current_x, tab_y, tab_width, tab_height)
                self.tab_rects.append(tab_rect)
                current_x += tab_width
            else:
                self.tab_rects.append(pygame.Rect(-9999, -9999, 0, 0))

        # Check if cursor is over this modal and modal is topmost
        is_top_at_cursor = True
        if game and mouse_pos and hasattr(game, 'modals'):
            if getattr(game, 'context_menu', {}).get('active', False):
                is_top_at_cursor = False
            else:
                for m in reversed(game.modals):
                    if m.get('rect') and m['rect'].collidepoint(mouse_pos):
                        is_top_at_cursor = (m is self.modal)
                        break

        # 2. Draw Inactive Visible Tabs
        for i in range(vis_start, vis_end):
            tab = self.tabs_data[i]
            if tab['label'] != current_active_label:
                rect = self.tab_rects[i]
                is_hovered = bool(game and mouse_pos and is_top_at_cursor and rect.collidepoint(mouse_pos))
                is_drag_target = bool(game and game.dragged_item and mouse_pos and rect.collidepoint(mouse_pos))
                self._draw_single_tab(tab, rect, is_active=False, is_hovered=is_hovered, is_drag_target=is_drag_target)

        # 3. Draw Active Tab (Last, so it stays on top if visible)
        for i in range(vis_start, vis_end):
            tab = self.tabs_data[i]
            if tab['label'] == current_active_label:
                rect = self.tab_rects[i]
                is_hovered = bool(game and mouse_pos and is_top_at_cursor and rect.collidepoint(mouse_pos))
                is_drag_target = bool(game and game.dragged_item and mouse_pos and rect.collidepoint(mouse_pos))
                self._draw_single_tab(tab, rect, is_active=True, is_hovered=is_hovered, is_drag_target=is_drag_target)

        # 3.5 Draw Carousel '<' and '>' Buttons when > 5 tabs
        if use_carousel:
            can_prev = scroll_offset > 0
            can_next = scroll_offset < (total_tabs - max_visible)
            for arrow_rect, glyph, enabled in ((prev_rect, "<", can_prev), (next_rect, ">", can_next)):
                is_ahov = bool(enabled and mouse_pos and is_top_at_cursor and arrow_rect.collidepoint(mouse_pos))
                bg_col = GRAY_48 if is_ahov else (DARK_GRAY if enabled else GRAY_25)
                bd_col = LIGHT_GRAY if is_ahov else (WHITE if enabled else GRAY_60)
                tx_col = YELLOW if is_ahov else (WHITE if enabled else GRAY_80)
                pygame.draw.rect(self.surface, bg_col, arrow_rect)
                pygame.draw.rect(self.surface, bd_col, arrow_rect, 1)
                a_surf = font_12.render(glyph, False, tx_col)
                self.surface.blit(a_surf, a_surf.get_rect(center=arrow_rect.center))

        # Store calculated rects for click detection
        self.modal['tab_rects'] = self.tab_rects
        
        # 4. Check for Tab & Carousel Arrow Hovers, construct tooltip, and play hover sound
        hovered_tab_id = None
        if game and mouse_pos and is_top_at_cursor:
            if use_carousel and prev_rect and prev_rect.collidepoint(mouse_pos) and scroll_offset > 0:
                hovered_tab_id = ('carousel_prev',)
            elif use_carousel and next_rect and next_rect.collidepoint(mouse_pos) and scroll_offset < (total_tabs - max_visible):
                hovered_tab_id = ('carousel_next',)
            else:
                for i in range(vis_start, vis_end):
                    if self.tab_rects[i].collidepoint(mouse_pos):
                        tab = self.tabs_data[i]
                        if self.modal.get('is_active', True):
                            game.hovered_tab_tooltip = self._get_tab_tooltip(tab)
                        hovered_tab_id = (i, tab.get('label'))
                        break

        if game:
            if hovered_tab_id is not None and hovered_tab_id != self.modal.get('_last_hovered_tab_id'):
                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_ui_hover()
            self.modal['_last_hovered_tab_id'] = hovered_tab_id

    def _draw_single_tab(self, tab, rect, is_active, is_hovered=False, is_drag_target=False):
        if is_active: 
            bg_color = GRAY_68 if is_hovered else GRAY_60  # Active color
        elif is_hovered or is_drag_target:
            bg_color = GRAY_48  # Hover highlight color
        else:
            bg_color = DARK_GRAY  # Inactive color

        pygame.draw.rect(self.surface, bg_color, rect)
        
        # Draw Border
        if is_drag_target:
            pygame.draw.rect(self.surface, YELLOW, rect, 2)  # Highlight
        elif is_hovered and not is_active:
            pygame.draw.rect(self.surface, LIGHT_GRAY, rect, 1)  # Subtle border highlight
        else:
            pygame.draw.rect(self.surface, WHITE, rect, 1)  # Normal Border

        # Draw icon or fallback text
        if tab.get('icon'): 
            icon_rect = tab['icon'].get_rect(center=rect.center)
            self.surface.blit(tab['icon'], icon_rect)
        else:
            # Fallback to text if icon fails to load or not provided
            if tab.get('display'):
                display_text = str(tab['display'])
            else:
                raw_label = tab.get('label', '')
                display_text = tr('tab', raw_label)
                if display_text == raw_label:
                    display_text = tr('ui', raw_label)
                if display_text == raw_label:
                    display_text = tr('item', raw_label)
            text_color = YELLOW if (is_hovered and not is_active) else WHITE
            text = font_12.render(display_text, False, text_color)
            text_rect = text.get_rect(center=rect.center)
            self.surface.blit(text, text_rect)

    def _get_tab_tooltip(self, tab):
        """Constructs the tooltip string to show based on the Tab's parent modal."""
        # Check if tab has an explicit tooltip overriding everything
        if 'tooltip' in tab:
            return tr('tooltip', tab['tooltip'])
            
        label = tab.get('label', '')
        modal_type = self.modal.get('type', '')
        
        # Inventory / Gear item names from a linked entity
        if 'item' in tab and tab['item']:
            return tr('item', getattr(tab['item'], 'name', label))
            
        # Determine tooltip text mapping based on Modal Type
        if modal_type == 'status':
            if label == 'Health': return tr('tooltip', 'Overview')
            if label == 'Status': return tr('tooltip', 'Player Status')
            if label == 'Record': return tr('tooltip', 'Skills')
            if label == 'Quests': return tr('tooltip', 'Quests')
        
        if modal_type == 'mobile':
            if label == 'Clock': return tr('tooltip', 'Clock')
            if label == 'Map': return tr('tooltip', 'Chunk map')
            if label == 'Apps': return tr('tooltip', 'Mobile Apps - Insert SD Cards')

        if modal_type in ['inventory', 'gear', 'slots']:
            if label == 'Inventory':
                return tr('tab', 'Inventory') if tr('tab', 'Inventory') != 'Inventory' else tr('ui', 'Inventory')
            if label == 'Gear':
                return tr('tab', 'Gear') if tr('tab', 'Gear') != 'Gear' else tr('ui', 'Gear')
            return tr('item', label)

        if modal_type == 'vehicle':
            return tr('tab', label)
            
        # Generic fallback
        translated = tr('tab', label)
        if translated != label: return translated
        translated = tr('ui', label)
        if translated != label: return translated
        return tr('tooltip', label)

    # check_click is kept but might not be used directly by handle_mouse_down anymore
    def check_click(self, scaled_mouse_pos):
        prev_rect = self.modal.get('tab_carousel_prev_rect')
        next_rect = self.modal.get('tab_carousel_next_rect')
        max_scroll = max(0, len(self.tabs_data) - 5)
        if prev_rect and prev_rect.collidepoint(scaled_mouse_pos):
            self.modal['tab_scroll_offset'] = max(0, int(self.modal.get('tab_scroll_offset', 0)) - 1)
            return True
        if next_rect and next_rect.collidepoint(scaled_mouse_pos):
            self.modal['tab_scroll_offset'] = min(max_scroll, int(self.modal.get('tab_scroll_offset', 0)) + 1)
            return True

        for i, tab_rect in enumerate(self.tab_rects):
            if tab_rect.collidepoint(scaled_mouse_pos):
                if i < len(self.tabs_data): # Ensure index is valid
                    self.modal['active_tab'] = self.tabs_data[i]['label']
                    return True
        return False