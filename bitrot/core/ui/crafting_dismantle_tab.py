# core/ui/crafting_dismantle_tab.py
import pygame
import random
from core.data.config import *
from core.entities.item.item import Item
from core.messages import display_message
from core.data.localization import tr
from core.ui.notifications import check_milestone_progress
from core.ui.crafting_common import (
    draw_common_ingredients_grid, 
    draw_craft_action_footer, 
    player_has_at_least_one_ingredient, 
    add_craft_results_to_player
)

class CraftingDismantleTab:
    def __init__(self, modal):
        self.modal = modal

        self.yields_scroll_y = 0
        self.yields_max_scroll = 0
        self.is_dragging_scrollbar = False
        self.yields_box_rect = None

    def handle_event(self, event, mouse_pos):
        """Processes mouse wheel scrolling inside the dismantle yields list box."""
        if event.type == pygame.MOUSEWHEEL:
            if self.yields_box_rect and self.yields_box_rect.collidepoint(mouse_pos):
                scroll_amt = event.y * 28
                self.yields_scroll_y = max(0, min(self.yields_scroll_y - scroll_amt, self.yields_max_scroll))
                return True
        return False

    def filter_recipes(self, recipes, search_text):
        filtered = []
        for r in recipes:
            craft_type = getattr(r, 'craft_type', 'create')
            if craft_type != 'dismantle':
                continue
            if search_text:
                st = search_text.lower()
                if (st not in r.output_name.lower()) and (st not in tr('item', r.output_name).lower()):
                    continue
            filtered.append(r)
        return filtered

    def draw_details(self, details_x, details_y, details_w, list_h, mouse_pos, click, nearby_containers, player_items, nearby_items):
        r = self.modal.selected_recipe
        surface = self.modal.surface
        count = getattr(self.modal, 'craft_count', self.modal.modal.get('craft_count', 1))

        surface.blit(font_12.render(tr('item', r.output_name), False, WHITE), (details_x, details_y))

        sel_id = self.modal.selected_ingredients.get(0)
        if sel_id:
            locs = self.modal._get_all_item_locations(include_nearby=True, nearby_containers=nearby_containers)
            for _, _, item, _, _ in locs:
                if item.id == sel_id:
                    self.modal.result_image = item.image
                    break

        if self.modal.result_image:
            scaled_result = pygame.transform.scale(self.modal.result_image, (32, 32))
            surface.blit(scaled_result, (details_x + details_w - 40, details_y))

        pygame.draw.line(surface, GRAY, (details_x, details_y + 35), (details_x + details_w, details_y + 35), 1)

        if getattr(self.modal, '_last_dismantle_recipe', None) != r:
            self.modal._last_dismantle_recipe = r
            self.yields_scroll_y = 0

        can_craft, tooltips, after_ing_y = draw_common_ingredients_grid(
            self.modal, r, details_x, details_y + 45, details_w,
            mouse_pos, click, nearby_containers, player_items, nearby_items,
            count=count
        )

        # Reserve accurate footer space to avoid bottom overlaps
        footer_h = 135
        if getattr(r, 'req_level', None):
            footer_h += 25
        if getattr(r, 'magazine', None):
            footer_h += 22
        if getattr(self.modal, 'warning_message', None):
            footer_h += 20
        if getattr(self.modal.player, 'action_timer', 0) > 0:
            footer_h += 20
        footer_top = details_y + list_h - footer_h

        # Header above Yields Box
        header_y = after_ing_y + 6
        header_h = 20
        lbl_result = font_12.render(tr('ui', "Result:"), False, GOLD)
        surface.blit(lbl_result, (details_x, header_y + 2))

        # Bounded Yields Box
        box_x = details_x
        box_y = header_y + header_h + 4
        box_w = details_w
        box_h = max(60, footer_top - box_y - 8)
        box_rect = pygame.Rect(box_x, box_y, box_w, box_h)
        self.yields_box_rect = box_rect
        self.modal.modal['yields_box_rect'] = box_rect

        pygame.draw.rect(surface, GRAY_25, box_rect, border_radius=4)
        pygame.draw.rect(surface, GRAY_50, box_rect, 1, border_radius=4)

        # Column Sub-Header: Item | Yield
        col_hdr_h = 22
        col_hdr_rect = pygame.Rect(box_x, box_y, box_w, col_hdr_h)
        col_hdr_surf = font_12.render(tr('ui', "Result and Yield"), False, LIGHT_GRAY)
        surface.blit(col_hdr_surf, (col_hdr_rect.x + 10, col_hdr_rect.centery - (col_hdr_surf.get_height() // 2)))
        pygame.draw.line(surface, GRAY_50, (box_x + 4, col_hdr_rect.bottom), (box_rect.right - 4, col_hdr_rect.bottom), 1)

        list_box_rect = pygame.Rect(box_x, col_hdr_rect.bottom + 2, box_w, max(24, box_rect.bottom - col_hdr_rect.bottom - 4))
        results_list = getattr(r, 'results', []) or []

        card_h = 24
        card_gap = 3
        total_items_h = len(results_list) * (card_h + card_gap)
        max_scroll = max(0, total_items_h - list_box_rect.height)
        self.yields_max_scroll = max_scroll

        needs_scrollbar = total_items_h > list_box_rect.height
        bar_w = 8 if needs_scrollbar else 0
        card_w = list_box_rect.width - (bar_w + 14 if needs_scrollbar else 10)

        bar_rect = pygame.Rect(list_box_rect.right - bar_w - 2, list_box_rect.y + 2, bar_w, list_box_rect.height - 4) if needs_scrollbar else None
        self.modal.modal['yields_bar_rect'] = bar_rect

        mouse_pressed = pygame.mouse.get_pressed()[0]
        if not mouse_pressed:
            self.is_dragging_scrollbar = False

        if needs_scrollbar and bar_rect:
            handle_h = max(18, int((list_box_rect.height / float(total_items_h)) * bar_rect.height))
            track_avail = max(1, bar_rect.height - handle_h)

            if click and bar_rect.collidepoint(mouse_pos) and not self.modal.dropdown_state['active']:
                self.is_dragging_scrollbar = True
                rel_y = mouse_pos[1] - bar_rect.y - (handle_h // 2)
                pct = max(0.0, min(1.0, rel_y / track_avail))
                self.yields_scroll_y = int(pct * max_scroll)

            if mouse_pressed and self.is_dragging_scrollbar:
                rel_y = mouse_pos[1] - bar_rect.y - (handle_h // 2)
                pct = max(0.0, min(1.0, rel_y / track_avail))
                self.yields_scroll_y = int(pct * max_scroll)

        self.yields_scroll_y = max(0, min(self.yields_scroll_y, max_scroll))

        maint_level = self.modal.player.progression.get_maintenance(self.modal.player)
        maint_scale = min(10, maint_level) / 10.0

        old_clip = surface.get_clip()
        surface.set_clip(list_box_rect.inflate(-4, -2))

        if not results_list:
            no_res = font_12.render(tr('ui', "None"), False, GRAY)
            surface.blit(no_res, (list_box_rect.x + 10, list_box_rect.y + 8))
        else:
            for idx, res in enumerate(results_list):
                card_y = list_box_rect.y + 2 + (idx * (card_h + card_gap)) - self.yields_scroll_y
                if card_y + card_h < list_box_rect.y or card_y > list_box_rect.bottom:
                    continue

                card_rect = pygame.Rect(list_box_rect.x + 6, card_y, card_w, card_h)
                is_hover = card_rect.collidepoint(mouse_pos) and list_box_rect.collidepoint(mouse_pos)

                bg_col = GRAY_45 if is_hover else GRAY_32
                pygame.draw.rect(surface, bg_col, card_rect, border_radius=3)
                pygame.draw.rect(surface, GRAY_60, card_rect, 1, border_radius=3)

                names = res.get('names', [])
                primary_name = names[0] if names else "Unknown"
                if len(names) > 1:
                    name_display = " / ".join(tr('item', n) for n in names)
                else:
                    name_display = tr('item', primary_name)

                amt = int(res.get('amount', 1)) * count
                item_label = f"{name_display} x{amt}" if amt > 1 else name_display

                base_chance = float(res.get('chance', 1.0))
                effective_chance = min(1.0, base_chance + (1.0 - base_chance) * maint_scale)
                chance_pct = int(round(effective_chance * 100))

                if chance_pct >= 100:
                    chance_col = PASTEL_GREEN
                elif chance_pct >= 50:
                    chance_col = YELLOW
                else:
                    chance_col = AMBER_ORANGE

                cur_x = card_rect.x + 6
                icon_img = self.modal.yield_images.get(primary_name) or self.modal.get_preview_image(primary_name)
                if icon_img:
                    scaled_icon = pygame.transform.scale(icon_img, (18, 18))
                    surface.blit(scaled_icon, (cur_x, card_rect.centery - 9))
                    cur_x += 24

                name_surf = font_12.render(item_label, False, WHITE)
                sep_surf = font_12.render(" - ", False, GRAY_150)
                chance_surf = font_12.render(f"{chance_pct}% {tr('ui', 'chance')}", False, chance_col)

                text_y = card_rect.centery - (name_surf.get_height() // 2)
                surface.blit(name_surf, (cur_x, text_y))
                cur_x += name_surf.get_width()
                surface.blit(sep_surf, (cur_x, text_y))
                cur_x += sep_surf.get_width()
                surface.blit(chance_surf, (cur_x, text_y))

        surface.set_clip(old_clip)

        if needs_scrollbar and bar_rect:
            pygame.draw.rect(surface, GRAY_35, bar_rect, border_radius=3)
            handle_h = max(18, int((list_box_rect.height / float(total_items_h)) * bar_rect.height))
            track_avail = max(1, bar_rect.height - handle_h)
            scroll_pct = self.yields_scroll_y / max(1, max_scroll)
            handle_y = bar_rect.y + int(scroll_pct * track_avail)
            handle_rect = pygame.Rect(bar_rect.x, handle_y, bar_rect.width, handle_h)

            is_bar_hover = handle_rect.collidepoint(mouse_pos)
            h_col = GRAY_150 if (self.is_dragging_scrollbar or is_bar_hover) else GRAY_90
            pygame.draw.rect(surface, h_col, handle_rect, border_radius=3)

        draw_craft_action_footer(
            self.modal, r, details_x, details_y, details_w, list_h, can_craft,
            action_label="DISMANTLE", locked_label="LOCKED (MAG/SKILL)",
            on_execute=self.execute_craft, click=click, mouse_pos=mouse_pos
        )
        return tooltips

    def execute_craft(self, recipe, count=1):
        if self.modal.player.action_timer > 0:
            return

        count = max(1, int(count))

        if not player_has_at_least_one_ingredient(self.modal.player, self.modal.game, recipe):
            display_message(tr('msg', "At least one required item must be in your inventory."))
            return

        error = self.modal._validate_ingredients(recipe, count=count)
        if error:
            self.modal.warning_message = error
            return

        total_time = round(recipe.time_required * count, 1)

        def craft_complete():
            nearby = self.modal.game.find_nearby_containers()
            check_milestone_progress(self.modal.game, 'craft_dismantle', 'item')

            if recipe.gain_xp:
                for attr, amount in recipe.gain_xp.items():
                    if hasattr(self.modal.player.progression, 'add_xp'):
                        self.modal.player.progression.add_xp(self.modal.player, attr, amount * count)

            for r_idx, req in enumerate(recipe.ingredients):
                if not req['destroy']:
                    continue
                to_remove = req['amount'] * count
                valid_names = req['names']
                removed = 0

                locations = self.modal._get_all_item_locations(include_nearby=True, nearby_containers=nearby)
                pref_id = self.modal.selected_ingredients.get(r_idx)
                locations = self.modal.prioritize_locations(locations, pref_id)

                for container, key, item, ctype, _ in locations:
                    if removed >= to_remove:
                        break
                    if item.name in valid_names:
                        has_item_load = (item.load is not None)
                        item_qty = item.load if has_item_load else 1
                        take = min(to_remove - removed, item_qty)
                        if has_item_load:
                            item.load -= take
                        removed += take
                        if (has_item_load and item.load <= 0) or (not has_item_load and take > 0):
                            if hasattr(item, 'inventory') and item.inventory:
                                item.inventory.clear()

                            if ctype == 'list':
                                if item in container:
                                    container.remove(item)
                                elif key < len(container):
                                    container.pop(key)
                            elif ctype == 'fixed_list':
                                container[key] = None
                            elif ctype == 'dict':
                                container[key] = None
                            elif ctype == 'attr':
                                setattr(container, key, None)
                        if removed >= to_remove:
                            break

            add_craft_results_to_player(self.modal.player, self.modal.game, recipe, count=count)

        self.modal.player.start_action(
            f"Dismantling {recipe.output_name} x{count}",
            total_time,
            craft_complete,
            cancel_on_move=True,
            action_sound='dismantle.ogg',
            action_sound_subdir='craft'
        )