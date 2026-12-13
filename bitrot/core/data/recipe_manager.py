# core/data/recipe_manager.py

import json
import os
from core.data.config import DATA_PATH
from core.systems.mod_manager import mod_manager

class Recipe:
    def __init__(self, output_name, magazine, time_required, ingredients, output_amount=1, 
                 craft_type="create", req_level=None, gain_xp=None, results=None,
                 extra_ingredients=None, recipe_type="", is_cooking=False, effects=None,
                 map_location=None, is_building=False):
        self.output_name = output_name
        self.magazine = magazine
        self.time_required = float(time_required)
        self.ingredients = ingredients 
        self.output_amount = int(output_amount)
        self.craft_type = craft_type 
        self.req_level = req_level if req_level else {}
        self.gain_xp = gain_xp if gain_xp else {}
        self.results = results if results else []
        self.extra_ingredients = extra_ingredients if extra_ingredients else []
        self.recipe_type = recipe_type
        self.is_cooking = is_cooking
        self.effects = effects if effects else []
        self.map_location = map_location
        self.is_building = is_building

class RecipeManager:
    RECIPES = []

    @staticmethod
    def parse_attribute_dict(raw_val):
        result = {}
        if not raw_val:
            return result
        if isinstance(raw_val, dict):
            for key, val in raw_val.items():
                try:
                    result[str(key).strip()] = float(val)
                except (ValueError, TypeError):
                    pass
            return result

        text_str = str(raw_val).strip()
        if not text_str.startswith('[') or not text_str.endswith(']'):
            return result

        content = text_str[1:-1].strip()
        if not content:
            return result

        for pair in content.split(','):
            if ':' in pair:
                try:
                    key, val = pair.split(':', 1)
                    result[key.strip()] = float(val.strip())
                except ValueError:
                    pass
        return result

    @staticmethod
    def _parse_names(raw_name):
        """Normalizes a string, '[A, B]' string, or list into a list of names."""
        if not raw_name:
            return []
        if isinstance(raw_name, (list, tuple)):
            return [str(n).strip() for n in raw_name if str(n).strip()]
        raw_clean = str(raw_name).strip()
        if 'baseitem' in raw_clean.lower():
            return [raw_clean]
        if raw_clean.startswith('[') and raw_clean.endswith(']'):
            return [n.strip() for n in raw_clean[1:-1].split(',') if n.strip()]
        return [raw_clean]

    @staticmethod
    def _format_wildcard_output(raw_output):
        """Converts structured JSON wildcard output (e.g. [{'baseItem': 'Cup'}, {'loot': {'Dirty Water Unit': 2}}]) into canonical spec string."""
        base_item = None
        loot_entries = []

        nodes = raw_output if isinstance(raw_output, list) else [raw_output]
        for node in nodes:
            if not isinstance(node, dict):
                continue
            for k, v in node.items():
                k_low = str(k).strip().lower()
                if k_low == 'baseitem' and v:
                    base_item = str(v).strip()
                elif k_low == 'loot' and v:
                    if isinstance(v, dict):
                        for lk, lv in v.items():
                            loot_entries.append(f"{str(lk).strip()}:{lv}")
                    elif isinstance(v, list):
                        for l_entry in v:
                            if isinstance(l_entry, dict):
                                lname = l_entry.get('name') or l_entry.get('item')
                                lamt = l_entry.get('amount', 1)
                                if lname:
                                    loot_entries.append(f"{str(lname).strip()}:{lamt}")
                            elif isinstance(l_entry, str) and l_entry.strip():
                                loot_entries.append(l_entry.strip())
                    elif isinstance(v, str) and v.strip():
                        loot_entries.append(v.strip())

        if not base_item:
            return None
        if loot_entries:
            return f"[{{baseItem:{base_item}}}, {{loot:[{', '.join(loot_entries)}]}}]".replace("{{", "{").replace("}}", "}")
        return f"[{{baseItem:{base_item}}}]"

    @staticmethod
    def _parse_bool(val, default=True):
        if val is None:
            return default
        if isinstance(val, bool):
            return val
        if isinstance(val, str):
            return val.strip().lower() in ('true', '1')
        return bool(val)

    @staticmethod
    def _parse_extra_ingredient_entry(extra_node):
        if not isinstance(extra_node, dict):
            return None
        names_list = RecipeManager._parse_names(extra_node.get('name'))
        if not names_list:
            return None
        extra_req_level = RecipeManager.parse_attribute_dict(extra_node.get('req_level'))
        extra_mag = extra_node.get('magazine') or None
        extra_destroy = RecipeManager._parse_bool(extra_node.get('destroy'), default=True)
        try:
            extra_amt = int(extra_node.get('amount', 1))
        except (ValueError, TypeError):
            extra_amt = 1

        return {
            'names': names_list,
            'amount': extra_amt,
            'destroy': extra_destroy,
            'req_level': extra_req_level,
            'magazine': extra_mag
        }

    @staticmethod
    def _resolve_extra_file_path(ref_file, base_file_path="", vfs_file_map=None):
        clean_ref = str(ref_file).strip().lstrip('./\\')
        if not clean_ref:
            return None

        candidates = []
        if base_file_path:
            same_dir = os.path.normpath(os.path.join(os.path.dirname(base_file_path), clean_ref))
            try:
                is_in_data = os.path.commonpath([os.path.abspath(same_dir), os.path.abspath(DATA_PATH)]) == os.path.abspath(DATA_PATH)
            except ValueError:
                is_in_data = False
            if is_in_data:
                candidates.append(mod_manager.get_override_path(same_dir))
                candidates.append(same_dir)

        if vfs_file_map:
            ref_key = os.path.basename(clean_ref).lower()
            if ref_key in vfs_file_map:
                candidates.append(vfs_file_map[ref_key])

        if base_file_path:
            candidates.append(os.path.normpath(os.path.join(os.path.dirname(base_file_path), clean_ref)))

        craft_fallback = os.path.normpath(os.path.join(DATA_PATH, 'craft', clean_ref))
        candidates.append(mod_manager.get_override_path(craft_fallback))
        candidates.append(craft_fallback)

        for cand in candidates:
            if cand and os.path.isfile(cand):
                return os.path.normpath(cand)
        return None

    @staticmethod
    def _load_extra_ingredients_file(ref_file, base_file_path="", vfs_file_map=None, seasoning_cache=None, visited_files=None):
        resolved_path = RecipeManager._resolve_extra_file_path(ref_file, base_file_path, vfs_file_map)
        if not resolved_path:
            print(f"Warning: Extra ingredients file '{ref_file}' not found (referenced from '{base_file_path}').")
            return []

        if visited_files is None:
            visited_files = set()
        if resolved_path in visited_files:
            print(f"Warning: Circular extra_ingredients file reference detected: '{resolved_path}'.")
            return []

        if seasoning_cache is not None and resolved_path in seasoning_cache:
            return [
                {
                    'names': list(it['names']),
                    'amount': it['amount'],
                    'destroy': it['destroy'],
                    'req_level': dict(it['req_level']),
                    'magazine': it['magazine']
                }
                for it in seasoning_cache[resolved_path]
            ]

        visited_files = visited_files | {resolved_path}

        try:
            with open(resolved_path, 'r', encoding='utf-8') as f:
                raw_data = json.load(f)
        except Exception as e:
            print(f"Error loading extra_ingredients file {resolved_path}: {e}")
            return []

        entries = []
        if isinstance(raw_data, list):
            entries = raw_data
        elif isinstance(raw_data, dict):
            for key in ('seasoning', 'seasonings', 'extra_ingredients', 'ingredients'):
                if key in raw_data:
                    val = raw_data[key]
                    if isinstance(val, list):
                        entries = val
                    elif isinstance(val, dict):
                        entries = [val]
                    break
            else:
                if 'name' in raw_data or 'file' in raw_data:
                    entries = [raw_data]

        parsed_list = []
        for node in entries:
            if not isinstance(node, dict):
                continue
            if node.get('file'):
                parsed_list.extend(
                    RecipeManager._load_extra_ingredients_file(
                        node['file'],
                        base_file_path=resolved_path,
                        vfs_file_map=vfs_file_map,
                        seasoning_cache=seasoning_cache,
                        visited_files=visited_files
                    )
                )
            else:
                parsed = RecipeManager._parse_extra_ingredient_entry(node)
                if parsed:
                    parsed_list.append(parsed)

        if seasoning_cache is not None:
            seasoning_cache[resolved_path] = parsed_list

        return [
            {
                'names': list(it['names']),
                'amount': it['amount'],
                'destroy': it['destroy'],
                'req_level': dict(it['req_level']),
                'magazine': it['magazine']
            }
            for it in parsed_list
        ]

    @staticmethod
    def _process_recipe_dict(recipe_data, is_cooking_dir=False, is_building_dir=False, file_path="",
                             vfs_file_map=None, seasoning_cache=None):
        if not isinstance(recipe_data, dict):
            return

        raw_output = recipe_data.get('output')
        raw_output_name = None
        is_structured_wildcard = (
            isinstance(raw_output, dict)
            or (isinstance(raw_output, list) and any(isinstance(x, dict) for x in raw_output))
        )
        if is_structured_wildcard:
            raw_output_name = RecipeManager._format_wildcard_output(raw_output)
        elif isinstance(raw_output, list):
            raw_output_name = str(raw_output[0]).strip() if raw_output else None
        elif raw_output is not None:
            raw_output_name = str(raw_output).strip()

        magazine = recipe_data.get('magazine') or None
        time_required = recipe_data.get('time', 1.0)
        output_amount = recipe_data.get('amount', 1)
        craft_type = recipe_data.get('craft', 'create')
        recipe_type = recipe_data.get('type', '')
        map_location = recipe_data.get('map_location', None)

        req_level = RecipeManager.parse_attribute_dict(recipe_data.get('req_level'))
        gain_xp = RecipeManager.parse_attribute_dict(recipe_data.get('gain_xp'))

        # --- Parse Required Ingredients ---
        ingredients = []
        first_ingredient_name = "Unknown"

        for ing_node in recipe_data.get('ingredients', []) or []:
            if not isinstance(ing_node, dict):
                continue
            names_list = RecipeManager._parse_names(ing_node.get('name'))
            if first_ingredient_name == "Unknown" and names_list:
                first_ingredient_name = names_list[0]

            ingredients.append({
                'names': names_list,
                'amount': int(ing_node.get('amount', 1)),
                'destroy': RecipeManager._parse_bool(ing_node.get('destroy'), default=True)
            })

        # --- Parse Optional Extra Ingredients (Seasonings & Add-ins) ---
        extra_ingredients = []
        for extra_node in recipe_data.get('extra_ingredients', []) or []:
            if not isinstance(extra_node, dict):
                continue
            if extra_node.get('file'):
                extra_ingredients.extend(
                    RecipeManager._load_extra_ingredients_file(
                        extra_node['file'],
                        base_file_path=file_path,
                        vfs_file_map=vfs_file_map,
                        seasoning_cache=seasoning_cache
                    )
                )
            else:
                parsed_extra = RecipeManager._parse_extra_ingredient_entry(extra_node)
                if parsed_extra:
                    extra_ingredients.append(parsed_extra)

        # --- Check for Wildcard Specification ---
        parsed_wildcard = None
        if raw_output_name and 'baseitem' in raw_output_name.lower():
            from core.entities.item.item_factory import parse_wildcard_spec
            parsed_wildcard = parse_wildcard_spec(raw_output_name)

        # --- Parse Results ---
        results = []
        for res_node in recipe_data.get('results', []) or []:
            if not isinstance(res_node, dict):
                continue
            r_name = res_node.get('name')
            r_amount = int(res_node.get('amount', 1))
            r_chance = float(res_node.get('chance', 1.0))

            results.append({
                'names': RecipeManager._parse_names(r_name),
                'amount': r_amount,
                'chance': r_chance
            })

        if not results and raw_output is not None:
            if not is_structured_wildcard and isinstance(raw_output, list):
                out_names = RecipeManager._parse_names(raw_output)
            else:
                out_names = RecipeManager._parse_names(raw_output_name)
            if out_names:
                results.append({
                    'names': out_names,
                    'amount': int(output_amount),
                    'chance': 1.0
                })

        # --- Determine Display Name ---
        if parsed_wildcard:
            display_name = parsed_wildcard['friendly_name']
        else:
            display_name = raw_output_name

        if not display_name:
            if craft_type == 'dismantle':
                display_name = f"Dismantle {first_ingredient_name}"
            elif results and results[0].get('names'):
                display_name = results[0]['names'][0]
            else:
                display_name = "Unknown Recipe"

        # --- Parse Optional Recipe-Level Effects (restore / reduce / effects) ---
        recipe_effects = []
        for eff_key in ('restore', 'reduce'):
            raw_eff = recipe_data.get(eff_key)
            if isinstance(raw_eff, dict):
                for st_name, st_val in raw_eff.items():
                    try:
                        val = int(st_val)
                    except (ValueError, TypeError):
                        val = 0
                    if st_name and val:
                        recipe_effects.append({'type': eff_key, 'targets': [str(st_name).strip().lower()], 'value': val})
            elif isinstance(raw_eff, list):
                for entry in raw_eff:
                    if not isinstance(entry, dict):
                        continue
                    targets = [t.strip().lower() for t in RecipeManager._parse_names(entry.get('status')) if t.strip()]
                    try:
                        val = int(entry.get('value', 0))
                    except (ValueError, TypeError):
                        val = 0
                    if targets and val:
                        recipe_effects.append({'type': eff_key, 'targets': targets, 'value': val})

        for entry in recipe_data.get('effects', []) or []:
            if isinstance(entry, dict) and entry.get('type') in ('restore', 'reduce'):
                targets = [str(t).strip().lower() for t in (entry.get('targets') or []) if str(t).strip()]
                try:
                    val = int(entry.get('value', 0))
                except (ValueError, TypeError):
                    val = 0
                if targets and val:
                    recipe_effects.append({'type': entry['type'], 'targets': targets, 'value': val})

        is_cooking = (
            is_cooking_dir or
            craft_type == 'cook' or
            recipe_type in ('consumable_food', 'consumable_drink') or
            len(extra_ingredients) > 0
        )

        is_building = (
            is_building_dir or
            'building' in file_path.replace('\\', '/').split('/') or
            recipe_type in ('maptile', 'maptile_container') or
            str(recipe_type).startswith('maptile') or
            map_location in ('_map', '_roof', '_ground')
        )

        recipe = Recipe(
            display_name, magazine, time_required, ingredients, output_amount,
            craft_type, req_level, gain_xp, results,
            extra_ingredients=extra_ingredients, recipe_type=recipe_type,
            is_cooking=is_cooking, effects=recipe_effects,
            map_location=map_location, is_building=is_building
        )

        if parsed_wildcard:
            recipe.base_item = parsed_wildcard['base_item']
            recipe.raw_output = raw_output_name
            recipe.wildcard_loot = parsed_wildcard['loot']
            recipe.is_wildcard = True

        RecipeManager.RECIPES.append(recipe)

    @staticmethod
    def load_recipes():
        """Loads crafting, cooking, and building recipes from JSON files."""
        building_folder = os.path.join(DATA_PATH, 'craft', 'building')
        if not os.path.exists(building_folder):
            try:
                os.makedirs(building_folder, exist_ok=True)
            except OSError:
                pass

        recipe_directories = [
            (os.path.join(DATA_PATH, 'craft'), False, False),
            (building_folder, False, True)
        ]

        RecipeManager.RECIPES.clear()
        parsed_files = set()

        seasoning_cache = {}
        vfs_file_map = {}
        discovered_files = []

        for folder_path, is_cooking_dir, is_building_dir in recipe_directories:
            if not os.path.exists(folder_path):
                continue

            for root_dir, _, full_paths in mod_manager.vfs_walk(folder_path):
                for file_path in full_paths:
                    if not file_path.endswith('.json'):
                        continue
                    norm_path = os.path.normpath(file_path)
                    fname_key = os.path.basename(norm_path).lower()
                    if fname_key not in vfs_file_map:
                        vfs_file_map[fname_key] = norm_path
                    if norm_path in parsed_files:
                        continue
                    parsed_files.add(norm_path)
                    discovered_files.append((norm_path, is_cooking_dir, is_building_dir))

        for norm_path, is_cooking_dir, is_building_dir in discovered_files:
            path_parts = norm_path.replace('\\', '/').split('/')
            is_b = is_building_dir or ('building' in path_parts)
            is_c = is_cooking_dir or ('cooking' in path_parts)

            try:
                with open(norm_path, 'r', encoding='utf-8') as f:
                    raw_data = json.load(f)

                if isinstance(raw_data, dict) and any(k in raw_data for k in ('seasoning', 'seasonings')) and not any(
                    k in raw_data for k in ('craft', 'crafts', 'recipe', 'recipes', 'ingredients', 'output', 'results')
                ):
                    continue

                recipe_nodes = []
                if isinstance(raw_data, list):
                    for entry in raw_data:
                        if isinstance(entry, dict):
                            recipe_nodes.append(entry.get('craft', entry.get('recipe', entry)))
                elif isinstance(raw_data, dict):
                    for root_key in ('craft', 'crafts', 'recipe', 'recipes'):
                        if root_key in raw_data:
                            node_val = raw_data[root_key]
                            if isinstance(node_val, list):
                                recipe_nodes.extend(node_val)
                            elif isinstance(node_val, dict):
                                if any(k in node_val for k in ('ingredients', 'output', 'results', 'craft', 'type')):
                                    recipe_nodes.append(node_val)
                                else:
                                    recipe_nodes.extend(v for v in node_val.values() if isinstance(v, dict))
                            break
                    else:
                        if any(k in raw_data for k in ('ingredients', 'output', 'results')):
                            recipe_nodes.append(raw_data)

                for recipe_node in recipe_nodes:
                    RecipeManager._process_recipe_dict(
                        recipe_node,
                        is_cooking_dir=is_c,
                        is_building_dir=is_b,
                        file_path=norm_path,
                        vfs_file_map=vfs_file_map,
                        seasoning_cache=seasoning_cache
                    )
            except Exception as e:
                print(f"Error loading recipe file {norm_path}: {e}")

        print(f"Loaded {len(RecipeManager.RECIPES)} total recipes (Craft & Cooking).")

    @staticmethod
    def get_recipes_by_magazine(magazine_name):
        taught_recipes = []
        for r in RecipeManager.RECIPES:
            if r.magazine == magazine_name:
                taught_recipes.append(r)
                continue
            for extra in getattr(r, 'extra_ingredients', []):
                if extra.get('magazine') == magazine_name:
                    taught_recipes.append(r)
                    break
        return taught_recipes

    @staticmethod
    def get_known_recipes(known_list):
        return [r for r in RecipeManager.RECIPES if r.magazine in known_list or not r.magazine]