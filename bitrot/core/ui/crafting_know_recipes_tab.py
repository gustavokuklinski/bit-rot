# core/ui/crafting_know_recipes_tab.py

from core.ui.crafting_craft_tab import CraftingCraftTab
from core.ui.crafting_repair_tab import CraftingRepairTab
from core.ui.crafting_dismantle_tab import CraftingDismantleTab
from core.ui.crafting_cooking_tab import CraftingCookingTab
from core.ui.crafting_build_tab import CraftingBuildTab
from core.data.localization import tr

class CraftingKnowRecipesTab:
    def __init__(self, modal):
        self.modal = modal
        self.craft_tab = CraftingCraftTab(modal)
        self.repair_tab = CraftingRepairTab(modal)
        self.dismantle_tab = getattr(modal, 'dismantle_tab', None) or CraftingDismantleTab(modal)
        self.cooking_tab = getattr(modal, 'cooking_tab', None) or CraftingCookingTab(modal)
        #self.cooking_tab = getattr(modal, 'cooking_tab', None) or CraftingCookingTab(modal)
        self.build_tab = getattr(modal, 'build_tab', None) or CraftingBuildTab(modal)
        
    def filter_recipes(self, recipes, search_text):
        filtered = []
        for r in recipes:
            knows_magazine = True
            if r.magazine:
                knows_magazine = r.magazine in self.modal.player.known_recipes
            skills_met = self.modal._check_skill_reqs(r)

            is_unlocked = True
            if r.magazine:
                if r.req_level:
                    if not knows_magazine and not skills_met:
                        is_unlocked = False
                else:
                    if not knows_magazine:
                        is_unlocked = False
            elif r.req_level:
                if not skills_met:
                    is_unlocked = False
            
            if not is_unlocked:
                continue
        
            if search_text:
                st = search_text.lower()
                matches_output = st in r.output_name.lower()
                matches_ing = any(any(st in n.lower() for n in ing['names']) for ing in r.ingredients)
                if not (matches_output or matches_ing):
                    continue
                    
            filtered.append(r)

        return filtered
        
    def draw_details(self, details_x, details_y, details_w, list_h, mouse_pos, click, nearby_containers, player_items, nearby_items):
        r = self.modal.selected_recipe
        craft_type = getattr(r, 'craft_type', 'create')
        if getattr(r, 'is_building', False) or getattr(r, 'recipe_type', '') in ('maptile', 'maptile_container') or getattr(r, 'map_location', None):
            return self.build_tab.draw_details(details_x, details_y, details_w, list_h, mouse_pos, click, nearby_containers, player_items, nearby_items)
        elif craft_type == 'repair':
            return self.repair_tab.draw_details(details_x, details_y, details_w, list_h, mouse_pos, click, nearby_containers, player_items, nearby_items)
        elif craft_type == 'dismantle':
            return self.dismantle_tab.draw_details(details_x, details_y, details_w, list_h, mouse_pos, click, nearby_containers, player_items, nearby_items)
        elif getattr(r, 'is_cooking', False):
            return self.cooking_tab.draw_details(details_x, details_y, details_w, list_h, mouse_pos, click, nearby_containers, player_items, nearby_items)
        else:
            return self.craft_tab.draw_details(details_x, details_y, details_w, list_h, mouse_pos, click, nearby_containers, player_items, nearby_items)

    def execute_craft(self, recipe, count=1):
        craft_type = getattr(recipe, 'craft_type', 'create')
        if getattr(recipe, 'is_building', False) or getattr(recipe, 'recipe_type', '') in ('maptile', 'maptile_container') or getattr(recipe, 'map_location', None):
            self.build_tab.execute_craft(recipe, count=count)
        elif craft_type == 'repair':
            self.repair_tab.execute_craft(recipe, count=count)
        elif craft_type == 'dismantle':
            self.dismantle_tab.execute_craft(recipe, count=count)
        elif getattr(recipe, 'is_cooking', False):
            self.cooking_tab.execute_cook(recipe, count=count)
        else:
            self.craft_tab.execute_craft(recipe, count=count)

    def handle_event(self, event, mouse_pos):
        if getattr(self.modal.selected_recipe, 'is_cooking', False):
            return self.cooking_tab.handle_event(event, mouse_pos)
        if getattr(self.modal.selected_recipe, 'craft_type', 'create') == 'dismantle':
            return self.dismantle_tab.handle_event(event, mouse_pos)
        return False