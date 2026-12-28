# core/entities/player/player_progression.py

import random
import math
import core.data.config
from core.data.config import *
from core.ui.helpers.trait_config_loader import TRAIT_DEFINITIONS
from core.messages import display_message
import core.messages
from core.ui.notifications import add_notification
from core.data.progression_loader import PROGRESSION_CONFIG
from core.data.localization import tr

class PlayerProgression:
    def __init__(self, player_data):
        self.config = PROGRESSION_CONFIG
        self.attributes = {}
        self.player = None
        self.initial_traits = player_data.get('traits', [])

        for attr_id in self.config.attributes.keys():
            self.attributes[attr_id] = self._create_attribute(player_data, attr_id)

    # --- GENERIC GETTERS ---

    def get_level(self, attr_id):
        """Returns the current level of an attribute."""
        return max(0, self.attributes.get(attr_id, {}).get('level', 0))

    def get_derived_bonus(self, target_effect):
        total_mult = 0.0
        total_flat = 0.0

        for attr_id, attr_data in self.attributes.items():
            effect = self.config.get_attr_effect(attr_id, target_effect)
            if effect:
                lvl = attr_data['level']
                val = effect['value']
                if effect['type'] == 'multiplier_add':
                    total_mult += (lvl * val)
                elif effect['type'] == 'flat':
                    total_flat += (lvl * val)

        return total_mult, total_flat

    # --- COMPATIBILITY GETTERS (Wrappers) ---
    def get_strength(self, player): return self.get_level('strength')
    def get_fitness(self, player): return self.get_level('fitness')
    def get_melee(self, player): return self.get_level('melee')
    def get_ranged(self, player): return self.get_level('ranged')
    def get_maintenance(self, player): return self.get_level('maintenance')
    def get_fishing(self, player): return self.get_level('fishing')
    def get_cooking(self, player): return self.get_level('cooking')
    def get_mechanics(self, player): return self.get_level('mechanics')
    def get_weld(self, player): return self.get_level('weld')
    def get_farming(self, player): return self.get_level('farming')
    def get_builder(self, player): return self.get_level('builder')
    
    def get_lucky(self, player):
        base = self.get_level('lucky')
        bonus_perc = self.get_total_attribute_bonus(player, 'lucky')
        return base * (1 + (bonus_perc / 100.0))

    def get_agility(self, player):
        base = self.get_level('agility')
        bonus_perc = self.get_total_attribute_bonus(player, 'agility')
        return base * (1 + (bonus_perc / 100.0))
        
    def get_intelligence(self, player):
        base = self.get_level('intelligence')
        bonus_perc = self.get_total_attribute_bonus(player, 'intelligence')
        return base * (1 + (bonus_perc / 100.0))

    # --- BONUS CALCULATORS (Traits & Items) ---

    def get_total_attribute_bonus(self, player, attr_name):
        """Calculates percentage bonus from Traits, Charms, and Active Mobile SD Cards."""
        total_bonus = 0.0
        
        def check_item(item):
            bonus = 0.0
            if not item: return bonus
            if item.item_type == 'charm' and item.attribute_modifiers:
                bonus += item.attribute_modifiers.get(attr_name, 0.0)
            if hasattr(item, 'inventory') and item.inventory:
                for sub_item in item.inventory:
                    bonus += check_item(sub_item)
            return bonus

        for item in player.inventory: total_bonus += check_item(item)
        for item in player.belt: total_bonus += check_item(item)
        for item in player.clothes.values(): total_bonus += check_item(item)

        for trait in player.traits:
            t_def = TRAIT_DEFINITIONS.get(trait)
            if t_def:
                total_bonus += t_def.get('attributes', {}).get(attr_name, 0.0)
                total_bonus += t_def.get('stats', {}).get(attr_name, 0.0)

        # Include Active SD Card XP % Boost
        from core.entities.item.item_helpers import get_sd_card_attr_info
        boost_info = get_sd_card_attr_info(player, attr_name)
        total_bonus += boost_info.get('xp_boost', 0.0)

        return total_bonus

    def get_stamina_bonus(self, player): return self.get_total_attribute_bonus(player, 'stamina')
    def get_anxiety_bonus(self, player): return self.get_total_attribute_bonus(player, 'anxiety')
    def get_infection_bonus(self, player): return self.get_total_attribute_bonus(player, 'infection')
    def get_health_bonus(self, player): return self.get_total_attribute_bonus(player, 'health')
    def get_food_bonus(self, player): return self.get_total_attribute_bonus(player, 'food')
    def get_water_bonus(self, player): return self.get_total_attribute_bonus(player, 'water')

    # --- XP & LEVELING ---

    def _create_attribute(self, player_data, attr_id):
        raw = player_data.get('attributes', {}).get(attr_id, 0.0)
        level = raw.get('level', 0) if isinstance(raw, dict) else int(raw)
        level = max(0, level)  # Ensure attribute level never starts negative
        xp = raw.get('xp', 0) if isinstance(raw, dict) else 0

        xp_req = self._calc_xp_req(attr_id, level, traits=self.initial_traits)
        return {
            "name": attr_id,
            "level": level,
            "xp": xp,
            "xp_to_next_level": xp_req
        }

    def _calc_xp_req(self, attr_id, current_level, player=None, traits=None):
        if current_level >= 10: return 999999
        attr_def = self.config.attributes.get(attr_id)
        base_xp = attr_def['base_xp'] if attr_def else 100
        base_req = base_xp * (current_level + 1)

        bonus_perc = 0.0
        if player:
            bonus_perc = self.get_total_attribute_bonus(player, attr_id)
        elif traits:
             for trait in traits:
                t_def = TRAIT_DEFINITIONS.get(trait)
                if t_def:
                     bonus_perc += t_def.get('attributes', {}).get(attr_id, 0.0)
                     bonus_perc += t_def.get('stats', {}).get(attr_id, 0.0)

        modifier = max(0.1, 1.0 - (bonus_perc / 100.0))
        return base_req * modifier

    def add_xp(self, player, attr_id, amount):
        if attr_id not in self.attributes: return
        attr = self.attributes[attr_id]
        if attr['level'] >= 10: return

        mult_bonus, _ = self.get_derived_bonus('xp_gain')
        
        # Apply SD card XP % boost
        from core.entities.item.item_helpers import get_sd_card_attr_info
        card_info = get_sd_card_attr_info(player, attr_id)
        card_xp_perc = card_info.get('xp_boost', 0.0)
        
        final_multiplier = 1.0 + mult_bonus + (card_xp_perc / 100.0)
        final_gain = max(0, amount * final_multiplier)

        attr['xp'] += final_gain
        
        if attr['xp'] >= attr['xp_to_next_level']:
            self._level_up(player, attr)

    def _level_up(self, player, attr):
        attr['level'] = min(10, attr['level'] + 1)
        attr['xp'] = 0
        attr['xp_to_next_level'] = self._calc_xp_req(attr['name'], attr['level'], player=player)
        
        display_name = self.config.attributes.get(attr['name'], {}).get('name', attr['name'])
        display_message(f"{tr('msg', 'Leveled up')} {display_name} {tr('msg', 'to level')} {attr['level']}!")

        target_game = getattr(player, 'game', None) or getattr(core.messages, '_game_instance', None)
        if target_game:
            add_notification(
                target_game, 
                tr('ui', 'Skill up!'), 
                f"{tr('ui', display_name)}: {attr['level']}", 
                target_tab='Record'
            )

    def add_agility_xp(self, player, amount):
        self.add_xp(player, 'agility', amount)

    def process_kill(self, player, weapon, zombie):
        xp_val = zombie.xp_value
        lucky_mod = 1 + (self.get_lucky(player) * 0.01)
        base_xp = xp_val * lucky_mod

        if weapon and getattr(weapon, 'item_type', '') == 'weapon_ranged' and getattr(weapon, 'ammo_type', None):
            self.add_xp(player, 'ranged', base_xp)
        else:
            self.add_xp(player, 'melee', base_xp)
            self.add_xp(player, 'strength', base_xp * 0.5)

    def get_action_xp(self, attr_id, target, fallback=0.0):
        """Retrieves the configured action XP value from progression.json for a specific attribute target."""
        return self.config.get_target_value(attr_id, target, default=fallback)

    def award_action_xp(self, player, attr_id, target, fallback=0.0):
        """Awards configured XP to player from progression.json, falling back to a default value if unset."""
        amount = self.get_action_xp(attr_id, target, fallback=fallback)
        if amount > 0:
            self.add_xp(player, attr_id, amount)
        return amount

    def update(self, player, is_moving, game):
        self.player = player
        self.update_stamina(player, is_moving)
        self.update_infection(player)
        self.update_anxiety(player, game)
        
        for attr_id, attr_data in self.attributes.items():
            attr_data['xp_to_next_level'] = self._calc_xp_req(attr_id, attr_data['level'], player=player)

        if is_moving and player.is_running and player.stamina > 0:
            running_xp = self.get_action_xp('fitness', 'running', fallback=0.002)
            self.add_xp(player, 'fitness', running_xp)

        # --- LIVE SD CARD PROGRESSION: Interval points & Auto-Reset on removal ---
        from core.entities.item.item_helpers import update_sd_card_progression
        update_sd_card_progression(player, game)

    def update_stamina(self, player, is_moving):
        stamina_cap = player.max_stamina * (1 - player.infection / 100)
        if is_moving and player.stamina > 0:
            consumption = self.get_stamina_consumption(player.is_running, player)
            player.stamina = max(0, player.stamina - consumption)
        elif not is_moving and player.stamina < stamina_cap:
            regeneration = self.get_stamina_regeneration(player)
            player.stamina = min(stamina_cap, player.stamina + regeneration)

    def update_anxiety(self, player, game):
        nearby_zombies = 0
        det_radius_sq = core.data.config.ZOMBIE_DETECTION_RADIUS ** 2
        for zombie in getattr(game, 'active_zombies', getattr(game, 'zombies', [])):
            dx = player.rect.centerx - zombie.rect.centerx
            dy = player.rect.centery - zombie.rect.centery
            if (dx*dx + dy*dy) < det_radius_sq:
                nearby_zombies += 1
        
        horde_gain = self.config.get_stat('anxiety', 'horde_gain', 0.005)
        passive_gain = self.config.get_stat('anxiety', 'passive_gain', 0.001)
        base = horde_gain if nearby_zombies > 10 else passive_gain
        bonus_perc = self.get_anxiety_bonus(player)

        # Drugs soothe anxiety: 0% drugs -> max 100% anxiety; 100% drugs -> max 10% anxiety
        #drugs_val = max(0.0, min(100.0, float(getattr(player, 'drugs', 0.0))))
        #drugs_ratio = drugs_val / 100.0
        max_anxiety = 100.0

        dt = getattr(game, 'dt_mult', 1.0)
        if player.anxiety > max_anxiety:
            relief_speed = (0.05 + 0.15) * dt
            player.anxiety = max(max_anxiety, player.anxiety - relief_speed)
        else:
            gain_scale = max(0.05, 1.0)
            anxiety_gain = base * (1.0 + (bonus_perc / 100.0)) * gain_scale * dt
            player.anxiety = min(max_anxiety, player.anxiety + anxiety_gain)

    def reduce_anxiety_on_kill(self, player):
        if not player:
            return
        kill_reduce = self.config.get_stat('anxiety', 'kill_reduce', 0.0)
        if kill_reduce > 0:
            player.anxiety = max(0.0, float(getattr(player, 'anxiety', 0.0)) - kill_reduce)

    def update_infection(self, player):
        if player.infection > 0:
            cap = self.config.get_stat('infection', 'death_threshold', 100.0)
            if player.infection >= cap:
                player.health = 1

    def handle_melee_attack(self, player, weapon=None):
        if weapon and getattr(weapon, 'item_type', '') in ['weapon_melee', 'tool']:
            stamina_cost = 0.0
        else:
            base_cost = self.config.get_stat('stamina', 'melee_cost', 0.02)
            # Higher fitness level reduces melee stamina consumption (up to 50% reduction at Lv 10)
            fitness_lvl = min(10, self.get_fitness(player))
            fitness_reduction = 1.0 - (fitness_lvl * 0.05)
            stamina_cost = max(0.005, base_cost * fitness_reduction)

        if player.stamina > 0 and stamina_cost > 0:
            player.stamina = max(0.0, player.stamina - stamina_cost)
        return True

    def get_melee_damage_multiplier(self, player):
        mult_bonus, flat_bonus = self.get_derived_bonus('melee_damage')
        stamina_mod = 0.5 + (0.5 * (player.stamina / player.max_stamina))
        return ((1.0 + mult_bonus) * stamina_mod) + flat_bonus

    def get_unarmed_damage(self, player):
        mult_bonus, flat_bonus = self.get_derived_bonus('unarmed_damage')
        stamina_mod = player.stamina / player.max_stamina
        return ((1.0 + mult_bonus) * stamina_mod) + flat_bonus

    def get_ranged_damage_multiplier(self, player):
        mult_bonus, flat_bonus = self.get_derived_bonus('ranged_damage')
        stamina_mod = player.stamina / player.max_stamina
        return (1.0 + mult_bonus) * stamina_mod

    def get_headshot_chance(self, player):
        mult_bonus, flat_bonus = self.get_derived_bonus('headshot_chance')
        return 0.1 + flat_bonus

    def get_stamina_consumption(self, is_running, player):
        base_run_cost = self.config.get_stat('stamina', 'run_cost_base', 0.08)
        base = base_run_cost if is_running else 0.0

        # 1. Base flat reduction from Agility / traits ('stamina_consumption_reduction')
        _, flat_red = self.get_derived_bonus('stamina_consumption_reduction')

        # 2. Higher Fitness level directly reduces stamina consumption (5% per level, up to 50% at Lv 10)
        fitness_lvl = min(10, self.get_fitness(player))
        fitness_mult = max(0.5, 1.0 - (fitness_lvl * 0.05))

        modifier = max(0.05, (1.0 - flat_red) * fitness_mult)
        return base * modifier

    def get_stamina_regeneration(self, player):
        base_regen = self.config.get_stat('stamina', 'regen_base', 0.03)
        _, flat = self.get_derived_bonus('stamina_regen')
        # Clamp multiplier to at least 10% so stamina recovery never completely halts
        trait_mod = max(0.1, 1.0 + (self.get_stamina_bonus(player) / 100.0))
        return max(0, (base_regen + flat) * trait_mod)

    def get_weapon_durability_loss(self, player):
        _, save_chance = self.get_derived_bonus('durability_save_chance')
        if random.uniform(0, 100) < save_chance: return 0
        _, minor_save = self.get_derived_bonus('durability_save_chance_minor')
        if random.uniform(0, 100) < minor_save: return 0.5
        return 1.0

    def get_ranged_durability_loss(self, player):
        _, save_chance = self.get_derived_bonus('durability_save_chance')
        if random.uniform(0, 100) < save_chance: return 0
        return 0.5