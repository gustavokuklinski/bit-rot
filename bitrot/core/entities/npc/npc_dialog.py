# core/entities/npc/npc_dialog.py

import os
import json
import random
from core.data.config import DATA_PATH
from core.data.localization import tr

class NPCDialog:
    NPC_DIALOGS = None
    MILESTONES = None # Class variable for Milestones

    QUEST_META = {}
    DYNAMIC_QUEST_TEMPLATES = []
    NPC_HEADLINES = {}

    @staticmethod
    def load_dialogs(game=None):
        if NPCDialog.NPC_DIALOGS is not None and NPCDialog.MILESTONES is not None: 
            return
        
        from core.systems.mod_manager import mod_manager

        NPCDialog.NPC_DIALOGS = {} 
        NPCDialog.MILESTONES = []
        NPCDialog.QUEST_META = {}
        NPCDialog.DYNAMIC_QUEST_TEMPLATES = []
        NPCDialog.NPC_HEADLINES = {}
        
        # 1. Load Milestones JSON
        milestones_path = mod_manager.get_override_path(os.path.join(DATA_PATH, 'player', 'milestones.json'))
        if os.path.exists(milestones_path):
            try:
                with open(milestones_path, 'r', encoding='utf-8') as f:
                    ms_data = json.load(f)
                    for ms in ms_data.get('milestones', []):
                        NPCDialog.MILESTONES.append({
                            'is_milestone': True,
                            'type': ms.get('type'),
                            'entity': ms.get('entity'),
                            'name': ms.get('name'),
                            'number': int(ms.get('number', 1)),
                            'message': ms.get('message')
                        })
            except Exception as e:
                print(f"NPC Error: Could not load milestones.json: {e}")

        def _normalize_item_spec(val):
            if isinstance(val, (list, tuple)):
                return f"[{', '.join(str(x).strip() for x in val if str(x).strip())}]"
            return val

        def _normalize_gain_xp(val):
            if isinstance(val, (int, float)):
                return f"[lucky:{int(val)}]"
            if isinstance(val, dict):
                return f"[{', '.join(f'{k}:{v}' for k, v in val.items())}]"
            return val

        # Helper to process mapped options for dialogues and quests
        def process_options(node_id, options_list, quest_lucky=None, quest_tip=None):
            if node_id not in NPCDialog.NPC_DIALOGS:
                NPCDialog.NPC_DIALOGS[node_id] = []
            is_quest = str(node_id).startswith("Quest:")

            for opt in options_list:
                question = opt.get('player_question')
                answer = opt.get('npc_answer')
                if question and answer:
                    try:
                        priority = int(opt.get('priority', 100))
                    except (ValueError, TypeError):
                        priority = 100

                    stage = opt.get('stage')
                    unlock_flag = opt.get('unlock_flag') or (node_id if (is_quest and stage == 'offer') else None)
                    complete_flag = opt.get('complete_flag') or (node_id if (is_quest and stage == 'turn_in') else None)
                    req_level = opt.get('req_level')
                    if req_level is None and stage == 'offer' and quest_lucky is not None:
                        req_level = quest_lucky

                    NPCDialog.NPC_DIALOGS[node_id].append({
                        'q': question,
                        'a': answer,
                        'priority': priority,
                        'stage': stage,
                        'tip': opt.get('tip') or quest_tip,
                        'unlock_flag': unlock_flag,
                        'award_item': _normalize_item_spec(opt.get('award_item')),
                        'rqst_item': _normalize_item_spec(opt.get('rqst_item') or opt.get('take_item')),
                        'complete_flag': complete_flag,
                        'req_item': _normalize_item_spec(opt.get('req_item')),
                        'req_level': req_level,
                        'gain_xp': _normalize_gain_xp(opt.get('gain_xp')),
                        'dialog_type': opt.get('dialog_type') or ('once' if is_quest else None),
                        'node_id': node_id
                    })

        # 2. Load Quests JSON
        quests_path = mod_manager.get_override_path(os.path.join(DATA_PATH, 'player', 'quests.json'))
        if os.path.exists(quests_path):
            try:
                with open(quests_path, 'r', encoding='utf-8') as f:
                    q_data = json.load(f)
                    for q_root in q_data.get('quests', []):
                        if 'dynamic_options' in q_root and isinstance(q_root['dynamic_options'], list):
                            NPCDialog.DYNAMIC_QUEST_TEMPLATES = q_root['dynamic_options']
                        for quest_node in q_root.get('options', []):
                            node_id = quest_node.get('id')
                            options = quest_node.get('options', [])
                            if node_id and options:
                                if str(node_id).startswith("Quest:") and node_id in NPCDialog.NPC_DIALOGS:
                                    continue
                                if str(node_id).startswith("Quest:"):
                                    NPCDialog.QUEST_META[node_id] = {
                                        'saved': bool(quest_node.get('saved', False)),
                                        'assign_npc': quest_node.get('assign_npc'),
                                        'lucky': quest_node.get('lucky', quest_node.get('req_level'))
                                    }
                                process_options(
                                    node_id,
                                    options,
                                    quest_lucky=quest_node.get('lucky', quest_node.get('req_level')),
                                    quest_tip=quest_node.get('tip')
                                )
            except Exception as e:
                print(f"NPC Error: Could not load quests.json: {e}")

        # 3. Load arbitrary dialogs (tips, chats, lore, etc.)
        dialogs_dir = os.path.join(DATA_PATH, 'npc_dialogs')
        if os.path.exists(dialogs_dir):
            for root_dir, _, full_paths in mod_manager.vfs_walk(dialogs_dir):
                for filepath in full_paths:
                    if filepath.endswith('.json'):
                        filename = os.path.basename(filepath)
                    try:
                        with open(filepath, 'r', encoding='utf-8') as f:
                            dialog_data = json.load(f)
                            # Iterate through root objects mapping to our config format
                            for root_key, nodes in dialog_data.items():
                                if root_key == 'npc_headlines' and isinstance(nodes, list):
                                    for h_node in nodes:
                                        if not isinstance(h_node, dict):
                                            continue
                                        h_id = h_node.get('id', 'headline')
                                        entry = NPCDialog.NPC_HEADLINES.setdefault(h_id, {'option_lobby': [], 'option_island': []})
                                        opt_lobby = h_node.get('option_lobby', [])
                                        opt_island = h_node.get('option_island', [])
                                        if isinstance(opt_lobby, list):
                                            entry['option_lobby'].extend(str(x) for x in opt_lobby if x)
                                        if isinstance(opt_island, list):
                                            entry['option_island'].extend(str(x) for x in opt_island if x)
                                    continue
                                if isinstance(nodes, list):
                                    for node in nodes:
                                        if not isinstance(node, dict):
                                            continue
                                        node_id = node.get('id')
                                        options = node.get('options', [])
                                        if node_id and options:
                                            process_options(node_id, options)
                    except Exception as e:
                        print(f"NPC Error: Could not load dialog file {filename}: {e}")

        if not NPCDialog.NPC_HEADLINES:
            headlines_path = mod_manager.get_override_path(os.path.join(DATA_PATH, 'player', 'npc_headlines.json'))
            if os.path.exists(headlines_path):
                try:
                    with open(headlines_path, 'r', encoding='utf-8') as f:
                        h_data = json.load(f)
                        for h_node in h_data.get('npc_headlines', []):
                            if not isinstance(h_node, dict):
                                continue
                            h_id = h_node.get('id', 'headline')
                            entry = NPCDialog.NPC_HEADLINES.setdefault(h_id, {'option_lobby': [], 'option_island': []})
                            opt_lobby = h_node.get('option_lobby', [])
                            opt_island = h_node.get('option_island', [])
                            if isinstance(opt_lobby, list):
                                entry['option_lobby'].extend(str(x) for x in opt_lobby if x)
                            if isinstance(opt_island, list):
                                entry['option_island'].extend(str(x) for x in opt_island if x)
                except Exception as e:
                    print(f"NPC Error: Could not load npc_headlines.json: {e}")

    def _is_lobby_npc(self):
        if getattr(self, 'is_at_lobby', False) or getattr(self, 'saved', False):
            return True
        gen = getattr(self.game, 'generator', None)
        lobby_chunk = getattr(gen, 'lobby_chunk', None) if gen else None
        if lobby_chunk is not None and getattr(self, 'layer', 1) == 1 and getattr(self, 'is_friendly', False):
            lobby_map = f"map_L1_{lobby_chunk[0]}_{lobby_chunk[1]}_map.csv"
            cur_map = getattr(self.game.map_manager, 'current_map_filename', '')
            npc_map = getattr(self, 'map_filename', '') or cur_map
            if npc_map == lobby_map:
                return True
        return False

    def get_dialog_headline(self):
        if NPCDialog.NPC_DIALOGS is None:
            NPCDialog.load_dialogs(getattr(self, 'game', None))

        headlines_map = getattr(NPCDialog, 'NPC_HEADLINES', None) or {}
        node = headlines_map.get('headline') or next(iter(headlines_map.values()), None)
        if not node:
            return None

        is_lobby = self._is_lobby_npc()
        pool = node.get('option_lobby' if is_lobby else 'option_island', [])
        if not pool:
            pool = node.get('option_island' if is_lobby else 'option_lobby', [])
        if not pool:
            return None

        raw_headline = random.choice(pool)
        headline = tr('dialog', raw_headline)
        player_name = getattr(getattr(self.game, 'player', None), 'name', 'Survivor') or 'Survivor'
        npc_name = getattr(self, 'name', 'Survivor')
        resolved = (
            headline
            .replace('[PLAYER_NAME]', str(player_name))
            .replace('[PLAYER NAME]', str(player_name))
            .replace('[NPC_NAME_HERE]', str(npc_name))
        )
        return f"{npc_name}: {resolved}"

    def get_dialog_options(self):
        if NPCDialog.NPC_DIALOGS is None:
            NPCDialog.load_dialogs(getattr(self, 'game', None))
        
        options = []
        is_lobby_npc = self._is_lobby_npc()
        completed_quests = getattr(self.game.player, 'completed_quests', [])
        active_quests = getattr(self.game.player, 'quests', [])
        quest_assignments = getattr(self.game.player, 'quest_assignments', {})

        def _quest_belongs_to_self(q_node_id):
            q_title = str(q_node_id)[6:].strip() if str(q_node_id).startswith("Quest:") else str(q_node_id)
            info = quest_assignments.get(q_node_id) or quest_assignments.get(q_title)
            if info:
                assigned_id = info.get('npc_id')
                assigned_name = info.get('npc_name')
                if assigned_id:
                    return getattr(self, 'id', None) == assigned_id
                if assigned_name and assigned_name != "[NPC_NAME_HERE]":
                    return getattr(self, 'name', None) == assigned_name
            meta = NPCDialog.QUEST_META.get(q_node_id, {})
            static_npc = meta.get('assign_npc')
            if static_npc and str(static_npc).strip() not in ("", "[NPC_NAME_HERE]"):
                return getattr(self, 'name', None) == str(static_npc).strip()
            return True

        # Next Petrol main quest active check (1 at a time)
        has_active_main_quest = any(
            str(q).startswith("Quest:") and q not in completed_quests and str(q)[6:].strip() not in completed_quests
            for q in active_quests
        )

        # Unexpected side quest active check (1 at a time)
        has_active_dynamic_quest = any(
            str(q).startswith("Unexpected:") and q not in completed_quests
            for q in active_quests
        )

        if is_lobby_npc:
            mandatory_nodes = {"greeting", "tips", "lore_branch"}
            active_nodes = mandatory_nodes.union(self.dialog_flags)

            # Only show quest_branch if no main quest is currently active
            if not has_active_main_quest:
                active_nodes.add("quest_branch")

            if active_quests:
                active_nodes.update(active_quests)

            # Include uncompleted Quest nodes
            for n_id in NPCDialog.NPC_DIALOGS.keys():
                if str(n_id).startswith("Quest:"):
                    quest_title = str(n_id)[6:].strip()
                    is_done = (n_id in completed_quests or quest_title in completed_quests)
                    is_active = (n_id in active_quests or quest_title in active_quests)
                    if not is_done:
                        if is_active and _quest_belongs_to_self(n_id):
                            active_nodes.add(n_id)
                        elif not has_active_main_quest and _quest_belongs_to_self(n_id):
                            active_nodes.add(n_id)
        else:
            # World NPCs are only for Save, Trade, Gossip and Tips (no main Next Petrol quests)
            mandatory_nodes = {"greeting", "tips", "lore_branch"}
            active_nodes = mandatory_nodes.union(
                f for f in self.dialog_flags
                if not str(f).startswith("Quest:") and str(f) != "quest_branch"
            )
        
        sorted_nodes = sorted(list(active_nodes))
        player_lucky = self.game.player.progression.get_lucky(self.game.player)

        def is_dialog_item_match(it_name, target):
            it_name = it_name.strip().lower()
            target = target.strip().lower()
            if it_name == target:
                return True
            if target == "id":
                return it_name.startswith("id:") or it_name.startswith("id ") or it_name == "id card"
            # Support Mobile on/off interchangeably for quest checks
            if target in ("mobile", "mobile off", "mobile on") and "mobile" in it_name:
                return True
            if target in it_name and len(target) >= 3:
                return True
            return False

        def player_has_item(item_name):
            target = item_name.strip().lower()
            def check_list(items):
                if not items: return False
                for it in items:
                    if not it: continue
                    it_name = getattr(it, 'name', '').strip().lower()
                    if is_dialog_item_match(it_name, target):
                        return True
                    if hasattr(it, 'inventory') and it.inventory:
                        if check_list(it.inventory):
                            return True
                return False

            if check_list(self.game.player.inventory): return True
            if check_list(self.game.player.belt): return True
            if check_list(list(self.game.player.clothes.values())): return True
            return False

        for node_id in sorted_nodes:
            node_options = NPCDialog.NPC_DIALOGS.get(node_id)
            if not node_options: 
                continue

            is_quest_node = str(node_id).startswith("Quest:")
            quest_name = str(node_id)[6:].strip() if is_quest_node else ""
            is_quest_active = is_quest_node and ((node_id in active_quests) or (quest_name in active_quests))
            is_quest_completed = is_quest_node and ((node_id in completed_quests) or (quest_name in completed_quests))

            if is_quest_completed:
                continue
                
            if is_quest_node and not _quest_belongs_to_self(node_id):
                continue

            valid_options = []
            for opt in node_options:
                stage = opt.get('stage')

                # Stage lifecycle:
                # - When quest is NOT active: only show stage="offer"
                # - When quest IS active: only show stage="turn_in"
                if is_quest_node:
                    if not is_quest_active:
                        if stage == 'turn_in':
                            continue
                        if stage is None and (opt.get('complete_flag') or opt.get('rqst_item')):
                            continue
                    else:
                        if stage == 'offer':
                            continue
                        if stage is None and opt.get('unlock_flag') and not opt.get('complete_flag'):
                            continue

                if opt.get('dialog_type') == 'once':
                    dialog_key = f"{node_id}_{opt['q']}"
                    if hasattr(self.game.player, 'dialog_history') and dialog_key in self.game.player.dialog_history:
                        continue

                req = opt.get('req_level')
                if req is not None:
                    try:
                        if isinstance(req, (int, float)):
                            if player_lucky < float(req):
                                continue
                        elif isinstance(req, dict):
                            failed_req = False
                            for attr_k, lvl_v in req.items():
                                cur_lvl = player_lucky if attr_k == 'lucky' else self.game.player.progression.get_level(attr_k)
                                if cur_lvl < float(lvl_v):
                                    failed_req = True
                                    break
                            if failed_req:
                                continue
                        elif isinstance(req, str) and "[lucky:" in req:
                            req_val = float(req.split(':')[1].replace(']', ''))
                            if player_lucky < req_val:
                                continue
                        elif isinstance(req, str) and req.strip().isdigit():
                            if player_lucky < float(req.strip()):
                                continue
                    except Exception:
                        pass

                req_item = opt.get('req_item')
                if req_item:
                    item_names = [i.strip() for i in req_item.replace('[', '').replace(']', '').split(',') if i.strip()]
                    if not any(player_has_item(name) for name in item_names):
                        continue

                rqst_item = opt.get('rqst_item')
                if rqst_item:
                    item_names = [i.strip() for i in rqst_item.replace('[', '').replace(']', '').split(',') if i.strip()]
                    if not any(player_has_item(name) for name in item_names):
                        continue
                
                valid_options.append(opt)

            if not valid_options:
                if is_quest_active and any(
                    o.get('stage') == 'turn_in' or o.get('complete_flag') or o.get('rqst_item') or o.get('req_item')
                    for o in node_options
                ):
                    options.append({
                        'q': "Find the item to unlock dialog",
                        'a': "",
                        'priority': 1100,
                        'node_id': node_id,
                        'disabled': True
                    })
                continue

            if is_quest_node:
                for opt in valid_options:
                    c_opt = opt.copy()
                    # Turn-in options get highest priority (1100); offer options keep their JSON priority
                    if c_opt.get('stage') == 'turn_in' or c_opt.get('complete_flag'):
                        c_opt['priority'] = max(1100, int(opt.get('priority', 1100)))
                    else:
                        c_opt['priority'] = int(opt.get('priority', 100))
                    options.append(c_opt)
                    
            elif str(node_id) == "quest_branch":
                story_starters = [
                    o for o in valid_options
                    if o.get('unlock_flag') not in completed_quests
                    and o.get('unlock_flag') not in active_quests
                    and _quest_belongs_to_self(o.get('unlock_flag', ''))
                ]
                if story_starters:
                    weights = [int(o.get('priority', 100)) for o in story_starters]
                    chosen_story = random.choices(weights, weights=weights, k=1)[0].copy() if False else random.choice(story_starters).copy()
                    chosen_story['priority'] = 1000  
                    options.append(chosen_story)
                    
            elif node_id == "greeting":
                weights = [int(opt.get('priority', 100)) for opt in valid_options]
                chosen_opt = random.choices(valid_options, weights=weights, k=1)[0].copy()
                chosen_opt['priority'] = 100
                options.append(chosen_opt)

            elif node_id in ("lore_branch", "tips"):
                pool = list(valid_options)
                pool_weights = [max(1, int(opt.get('priority', 100))) for opt in pool]
                pick_count = min(3, len(pool))
                for _ in range(pick_count):
                    picked = random.choices(pool, weights=pool_weights, k=1)[0]
                    idx = pool.index(picked)
                    pool.pop(idx)
                    pool_weights.pop(idx)
                    chosen_opt = picked.copy()
                    chosen_opt['priority'] = 80 if node_id == "lore_branch" else 40
                    options.append(chosen_opt)
            else:
                for opt in valid_options:
                    c_opt = opt.copy()
                    c_opt['priority'] = c_opt.get('priority', 90)
                    options.append(c_opt)

        dynamic_opt_to_inject = self._resolve_dynamic_quest_option(
            has_active_dynamic_quest, active_quests, completed_quests, quest_assignments, player_has_item
        )
        if dynamic_opt_to_inject:
            options.append(dynamic_opt_to_inject)

        inv_str = ", ".join([tr('item', i.name) for i in self.inventory]) if self.inventory else tr('dialog', "nothing")
        cloth_str = ", ".join([tr('cloth', i.name) if tr('cloth', i.name) != i.name else tr('item', i.name) for i in self.clothes.values()]) if self.clothes else tr('dialog', "ragged clothes")
        player_name_str = str(getattr(getattr(self.game, 'player', None), 'name', 'Survivor') or 'Survivor')
        
        for opt in options:
            npc_name_str = getattr(self, 'name', 'Survivor')
            if opt.get('q'):
                raw_q = opt['q']
                tr_q = tr('dialog', raw_q)
                opt['q'] = tr_q.replace('[NPC_NAME_HERE]', npc_name_str).replace('[PLAYER_NAME]', player_name_str).replace('[PLAYER NAME]', player_name_str)
            if opt.get('a'):
                raw_a = opt['a']
                tr_a = tr('dialog', raw_a)
                opt['a'] = tr_a.replace('[inventory_list]', inv_str).replace('[clothes_list]', cloth_str).replace('[NPC_NAME_HERE]', npc_name_str).replace('[PLAYER_NAME]', player_name_str).replace('[PLAYER NAME]', player_name_str)
            if opt.get('tip'):
                raw_tip = opt['tip']
                tr_tip = tr('dialog', raw_tip)
                if tr_tip == raw_tip:
                    tr_tip = tr('quest', raw_tip)
                opt['tip'] = tr_tip.replace('[NPC_NAME_HERE]', npc_name_str).replace('[PLAYER_NAME]', player_name_str).replace('[PLAYER NAME]', player_name_str)

        def _dialog_sort_key(opt):
            n_id = str(opt.get('node_id', ''))
            if n_id == 'greeting':
                group = 0
            elif n_id == 'quest_branch' or n_id.startswith('Quest:'):
                group = 1
            elif n_id.startswith('Unexpected:'):
                group = 2
            elif n_id == 'lore_branch':
                group = 3
            elif n_id == 'tips':
                group = 4
            else:
                group = 5
            return (group, -int(opt.get('priority', 100)))

        options.sort(key=_dialog_sort_key)
        self.current_headline = self.get_dialog_headline()
        return options

    def _resolve_dynamic_quest_option(self, has_active_dynamic, active_quests, completed_quests, quest_assignments, player_has_item_func):
        """Builds or manages the single active Unexpected side quest option for this NPC."""
        from core.entities.item.item_data import ITEM_TEMPLATES
        from core.data.progression_loader import PROGRESSION_CONFIG

        # 1. If player has an active Unexpected quest, check if it belongs to this NPC for turn-in
        if has_active_dynamic:
            active_dyn_id = next((q for q in active_quests if str(q).startswith("Unexpected:") and q not in completed_quests), None)
            if active_dyn_id:
                info = quest_assignments.get(active_dyn_id, {})
                assigned_id = info.get('npc_id')
                assigned_name = info.get('npc_name')
                my_id = getattr(self, 'id', None)
                my_name = getattr(self, 'name', None)

                belongs = False
                if assigned_id and my_id and assigned_id == my_id:
                    belongs = True
                elif assigned_name and my_name and assigned_name == my_name:
                    belongs = True
                elif not assigned_id and not assigned_name:
                    belongs = True

                if belongs:
                    req_item = info.get('req_item') or info.get('item') or active_dyn_id[11:].strip()
                    # CRITICAL: ONLY display turn-in option if player actually carries the item!
                    if not player_has_item_func(req_item):
                        return {
                            'q': "Find the item to unlock dialog",
                            'a': "",
                            'stage': 'locked',
                            'node_id': active_dyn_id,
                            'priority': 1100,
                            'disabled': True
                        }

                    template_turn_in = None
                    for tmpl in getattr(NPCDialog, 'DYNAMIC_QUEST_TEMPLATES', []):
                        for sub in tmpl.get('options', []):
                            if sub.get('stage') == 'turn_in':
                                template_turn_in = sub
                                break
                        if template_turn_in:
                            break

                    raw_q = template_turn_in.get('player_question', "")
                    raw_a = template_turn_in.get('npc_answer', "")
                    tip_txt = template_turn_in.get('tip', "")

                    q_txt = tr('dialog', raw_q)
                    reward_label = f"200 {tr('item', 'Money WBRL')}"
                    a_txt = tr('dialog', raw_a).replace('[RANDOM_AWARD_ITEM_NAME]', reward_label).replace('[RANDOM_ITEM_NAME]', tr('item', req_item))

                    return {
                        'q': q_txt,
                        'a': a_txt,
                        'stage': 'turn_in',
                        'req_item': f"[{req_item}]",
                        'rqst_item': f"[{req_item}]",
                        'award_item': "[Money WBRL:200]",
                        'gain_xp': "[lucky:500]",
                        'complete_flag': active_dyn_id,
                        'node_id': active_dyn_id,
                        'dialog_type': 'once',
                        'priority': 1100,
                        'tip': tip_txt
                    }
            return None

        # 2. Player has 0 active Unexpected quests: offer a new one!
        if not getattr(NPCDialog, 'DYNAMIC_QUEST_TEMPLATES', []):
            return None

        template_offer = None
        for tmpl in NPCDialog.DYNAMIC_QUEST_TEMPLATES:
            for sub in tmpl.get('options', []):
                if sub.get('stage') == 'offer':
                    template_offer = sub
                    break
            if template_offer:
                break

        if not template_offer:
            return None

        artifact_items = sorted([
            name for name, d in ITEM_TEMPLATES.items()
            if str(d.get('type', '')).strip().lower() == 'artifact'
        ])
        if not artifact_items:
            return None

        uncompleted_candidates = [it for it in artifact_items if f"Unexpected: {it}" not in completed_quests]
        if not uncompleted_candidates:
            # All artifact items have been completed once -> reset cycle to loop over artifacts again
            player_completed = getattr(getattr(self, 'game', None), 'player', None)
            target_completed = getattr(player_completed, 'completed_quests', completed_quests) if player_completed else completed_quests
            for it in artifact_items:
                q_key = f"Unexpected: {it}"
                while q_key in target_completed:
                    target_completed.remove(q_key)
                while q_key in completed_quests:
                    completed_quests.remove(q_key)
                if getattr(self, 'game', None) and hasattr(self.game, 'processed_quest_marker_ids'):
                    self.game.processed_quest_marker_ids.discard(q_key)
            uncompleted_candidates = list(artifact_items)

        # Clear cached offer if it was already completed or is no longer a valid candidate
        if getattr(self, '_offered_dynamic_quest', None):
            if self._offered_dynamic_quest.get('req_item') not in uncompleted_candidates:
                self._offered_dynamic_quest = None

        # Retrieve or generate the persistent offered quest item for this NPC
        if not hasattr(self, '_offered_dynamic_quest') or not self._offered_dynamic_quest:
            req_item = random.choice(uncompleted_candidates)
            self._offered_dynamic_quest = {
                'req_item': req_item,
                'award_item': 'Money WBRL',
                'attr': 'lucky'
            }

        dyn_data = self._offered_dynamic_quest
        req_item = dyn_data['req_item']
        award_item = dyn_data['award_item']
        rand_attr = dyn_data['attr']
        dyn_id = f"Unexpected: {req_item}"

        if dyn_id in completed_quests:
            return None

        raw_q = template_offer.get('player_question', "")
        raw_a = template_offer.get('npc_answer', "")

        q_txt = tr('dialog', raw_q)
        a_txt = tr('dialog', raw_a).replace('[RANDOM_ITEM_NAME]', tr('item', req_item))

        raw_offer_xp = template_offer.get('gain_xp', '[lucky:1]')
        if isinstance(raw_offer_xp, (int, float)):
            offer_gain_xp = f"[lucky:{int(raw_offer_xp)}]"
        else:
            offer_gain_xp = raw_offer_xp

        return {
            'q': q_txt,
            'a': a_txt,
            'stage': 'offer',
            'unlock_flag': dyn_id,
            'node_id': dyn_id,
            'dialog_type': 'once',
            'priority': 100,
            'gain_xp': offer_gain_xp,
            'dynamic_payload': {
                'req_item': req_item,
                'award_item': award_item,
                'item': req_item,
                'attr': rand_attr
            }
        }

    def unlock_node(self, node_id):
        if node_id:
            self.dialog_flags.add(node_id)
            print(f"NPC Dialog unlocked: {node_id}")
            
            if hasattr(self.game.player, 'quests'):
                if node_id not in self.game.player.quests:
                    self.game.player.quests.append(node_id)