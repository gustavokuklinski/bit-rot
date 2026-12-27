import os
import json
from core.data.config import DATA_PATH, BASE_DIR
from core.systems.mod_manager import mod_manager

ITEM_TEMPLATES = {}

# In core/entities/item/item_data.py

def load_item_templates_data(items_dir=DATA_PATH + 'items/'):
    global ITEM_TEMPLATES
    if ITEM_TEMPLATES:
        return
    if not os.path.isdir(items_dir):
        print(f"Warning: Item templates directory not found at '{items_dir}'")
        return

    # --- 1. RECURSIVELY LOAD ITEMS (including subfolders) ---
   

    def _to_bool(val, default=False):
        if val is None:
            return default
        if isinstance(val, bool):
            return val
        return str(val).strip().lower() in ('true', '1')

    def _to_str_list(raw_val, lowercase=False):
        if not raw_val:
            return []
        if isinstance(raw_val, (list, tuple)):
            items = [str(t).strip() for t in raw_val if str(t).strip()]
        else:
            items = [t.strip() for t in str(raw_val).replace('[', '').replace(']', '').split(',') if t.strip()]
        return [t.lower() for t in items] if lowercase else items

    def _to_prop_str(val):
        if isinstance(val, bool):
            return 'true' if val else 'false'
        return str(val)

    # --- 1. RECURSIVELY LOAD ITEMS (including subfolders) ---
    for root_dir, _, full_paths in mod_manager.vfs_walk(items_dir):
        for filepath in full_paths:
            if not filepath.endswith('.json'):
                continue
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    raw_data = json.load(f)
            except Exception as e:
                print(f"Error parsing item JSON {filepath}: {e}")
                continue

            item_nodes = []
            if isinstance(raw_data, list):
                for entry in raw_data:
                    if isinstance(entry, dict):
                        item_nodes.append(entry.get('item', entry))
            elif isinstance(raw_data, dict):
                if 'item' in raw_data:
                    i_val = raw_data['item']
                    item_nodes = i_val if isinstance(i_val, list) else [i_val]
                elif 'items' in raw_data:
                    i_val = raw_data['items']
                    if isinstance(i_val, dict):
                        item_nodes = list(i_val.values())
                    elif isinstance(i_val, list):
                        item_nodes = i_val
                elif 'name' in raw_data or 'type' in raw_data:
                    item_nodes = [raw_data]

            for i_info in item_nodes:
                if not isinstance(i_info, dict):
                    continue

                name = i_info.get('name')
                ttype = i_info.get('type')
                if not name:
                    continue

                disposable = (ttype == 'container_disposable') or _to_bool(i_info.get('disposable'), False)
                liquid = (ttype in ('liquid', 'car_fuel')) or (name == 'Fuel Unit') or _to_bool(i_info.get('liquid'), False)

                allow_liquid = _to_bool(i_info.get('allow_liquid'), False)
                allow_type = _to_str_list(i_info.get('allow_type'), lowercase=True) or None
                disallow_type = _to_str_list(i_info.get('disallow_type'), lowercase=True) or None

                allow_belt = _to_bool(i_info.get('allow_belt'), False)
                allow_use = _to_bool(i_info.get('allow_use'), False)
                allow_sleep = _to_bool(i_info.get('allow_sleep'), False)
                set_respawn = _to_bool(i_info.get('set_respawn'), False)
                harvest_fertilizer = _to_bool(i_info.get('harvest_fertilizer'), False)

                spawn_amount_global = int(i_info.get('spawn_amount_global', 1))
                spawn_maptile = _to_str_list(i_info.get('spawn_maptile'))

                raw_spawn_layers = i_info.get('spawn_layer')
                spawn_layer = []
                for l_val in _to_str_list(raw_spawn_layers):
                    clean_num = l_val.upper().replace('L', '').strip()
                    if clean_num.isdigit():
                        spawn_layer.append(int(clean_num))

                state = i_info.get('state')
                tip = i_info.get('tip')
                consume_time = float(i_info.get('consume_time', 1.0))

                props_raw = i_info.get('properties', {}) or {}

                max_liquid = None
                if 'max_liquid' in props_raw and props_raw['max_liquid'] is not None:
                    ml_raw = props_raw['max_liquid']
                    ml_val = ml_raw.get('value', 0) if isinstance(ml_raw, dict) else ml_raw
                    try:
                        max_liquid = int(float(ml_val))
                    except (ValueError, TypeError):
                        max_liquid = None

                map_value = None
                if 'map' in props_raw and props_raw['map'] is not None:
                    m_raw = props_raw['map']
                    m_val = m_raw.get('value', '') if isinstance(m_raw, dict) else m_raw
                    map_value = str(m_val).strip() or None

                destroy_tile = _to_bool(i_info.get('destroy_maptile', i_info.get('destroy_tile')), False)
                if not destroy_tile:
                    d_raw = props_raw.get('destroy_maptile', props_raw.get('destroy_tile'))
                    if d_raw is not None:
                        destroy_tile = _to_bool(d_raw.get('value', True) if isinstance(d_raw, dict) else d_raw, False)

                pickup_maptile = _to_bool(i_info.get('pickup_maptile', i_info.get('pickup_tile')), False)
                if not pickup_maptile:
                    p_raw = props_raw.get('pickup_maptile', props_raw.get('pickup_tile'))
                    if p_raw is not None:
                        pickup_maptile = _to_bool(p_raw.get('value', True) if isinstance(p_raw, dict) else p_raw, False)

                template = {
                    'type': ttype,
                    'properties': {},
                    'state': state,
                    'disposable': disposable,
                    'liquid': liquid,
                    'allow_liquid': allow_liquid,
                    'allow_type': allow_type,
                    'disallow_type': disallow_type,
                    'allow_belt': allow_belt,
                    'allow_use': allow_use,
                    'allow_sleep': allow_sleep,
                    'set_respawn': set_respawn,
                    'destroy_tile': destroy_tile,
                    'pickup_maptile': pickup_maptile,
                    'harvest_fertilizer': harvest_fertilizer,
                    'consume_time': consume_time,
                    'tip': tip,
                    'max_liquid': max_liquid,
                    'map_value': map_value,
                    'spawn_amount_global': spawn_amount_global,
                    'spawn_maptile': spawn_maptile,
                    'spawn_layer': spawn_layer
                }

                # Normalize properties into the sub-dict shape expected by item_factory.py
                if props_raw:
                    for prop_key, prop_val in props_raw.items():
                        if prop_key in ('restore', 'reduce', 'harvest', 'remove', 'place', 'text'):
                            continue
                        if prop_val is None:
                            continue

                        if prop_key == 'sprite':
                            s_file = prop_val.get('file') if isinstance(prop_val, dict) else prop_val
                            template['properties']['sprite'] = {'file': str(s_file)}
                        elif prop_key in ('ammo', 'ammo_drop_capsule'):
                            t_val = prop_val.get('type') if isinstance(prop_val, dict) else prop_val
                            template['properties'][prop_key] = {'type': str(t_val)}
                        elif prop_key in ('fuel', 'require'):
                            if isinstance(prop_val, dict):
                                raw_t = prop_val.get('type')
                            else:
                                raw_t = prop_val
                            if isinstance(raw_t, (list, tuple)):
                                fmt_t = f"[{', '.join(str(x).strip() for x in raw_t)}]"
                            else:
                                fmt_t = str(raw_t)
                            template['properties'][prop_key] = {'type': fmt_t}
                            if prop_key == 'fuel':
                                template['properties']['fuel_type'] = fmt_t
                        elif prop_key == 'color':
                            if isinstance(prop_val, (list, tuple)) and len(prop_val) >= 3:
                                template['properties']['color'] = {'r': str(prop_val[0]), 'g': str(prop_val[1]), 'b': str(prop_val[2])}
                            elif isinstance(prop_val, dict):
                                template['properties']['color'] = {k: _to_prop_str(v) for k, v in prop_val.items()}
                        elif prop_key in ('durability', 'damage', 'light'):
                            if isinstance(prop_val, dict):
                                template['properties'][prop_key] = {k: _to_prop_str(v) for k, v in prop_val.items()}
                            else:
                                template['properties'][prop_key] = {'min': _to_prop_str(prop_val), 'max': _to_prop_str(prop_val)}
                        elif isinstance(prop_val, dict):
                            template['properties'][prop_key] = {k: _to_prop_str(v) for k, v in prop_val.items()}
                        else:
                            template['properties'][prop_key] = {'value': _to_prop_str(prop_val)}

                    # Text property
                    text_node = props_raw.get('text')
                    if text_node is not None:
                        if isinstance(text_node, dict):
                            raw_text = (text_node.get('content') or text_node.get('value') or text_node.get('text') or '').strip()
                            template['text'] = "\n".join(line.strip() for line in raw_text.split('\n')) if raw_text else ""
                            template['can_write'] = _to_bool(text_node.get('write'), False)
                            raw_len = text_node.get('lenght', text_node.get('length'))
                            try:
                                template['text_length'] = int(raw_len) if raw_len is not None else (128 if template['can_write'] else 0)
                            except (ValueError, TypeError):
                                template['text_length'] = 128 if template['can_write'] else 0
                        else:
                            raw_text = str(text_node).strip()
                            template['text'] = "\n".join(line.strip() for line in raw_text.split('\n')) if raw_text else ""
                            template['can_write'] = _to_bool(i_info.get('write'), False)
                            raw_len = i_info.get('lenght', i_info.get('length'))
                            try:
                                template['text_length'] = int(raw_len) if raw_len is not None else (128 if template['can_write'] else 0)
                            except (ValueError, TypeError):
                                template['text_length'] = 128 if template['can_write'] else 0
                    else:
                        template['text'] = None
                        template['can_write'] = False
                        template['text_length'] = 0

                    global_status = None
                    status_node = props_raw.get('status')
                    if status_node is not None:
                        global_status = status_node.get('value') if isinstance(status_node, dict) else str(status_node)

                    health_node = props_raw.get('health')
                    if health_node is not None:
                        if isinstance(health_node, dict):
                            template['health_min'] = int(health_node.get('min', 30))
                            template['health_max'] = int(health_node.get('max', 30))
                        else:
                            template['health_min'] = int(health_node)
                            template['health_max'] = int(health_node)

                    remove_node = props_raw.get('remove')
                    if isinstance(remove_node, dict):
                        template['remove_items'] = _to_str_list(remove_node.get('item'))
                        template['remove_time'] = float(remove_node.get('time', 1.5))

                    place_node = props_raw.get('place')
                    if isinstance(place_node, dict):
                        template['place_items'] = []
                        template['place_time'] = float(place_node.get('time', 1.5))
                        for p_item in place_node.get('items', place_node.get('item', [])) or []:
                            if not isinstance(p_item, dict):
                                continue
                            p_list = _to_str_list(p_item.get('item') or p_item.get('name'))
                            destroy_val = _to_bool(p_item.get('destroy'), False)
                            try:
                                amt = int(p_item.get('amount', 1))
                            except (ValueError, TypeError):
                                amt = 1
                            template['place_items'].append({
                                'items': p_list,
                                'destroy': destroy_val,
                                'amount': amt
                            })
                    else:
                        template['place_items'] = []
                        template['place_time'] = 1.5

                    # Harvest (farm_seed)
                    h_raw = props_raw.get('harvest')
                    if h_raw:
                        h_nodes = h_raw if isinstance(h_raw, list) else [h_raw]
                        h_dict = {}
                        for hn in h_nodes:
                            if not isinstance(hn, dict):
                                continue
                            if 'time' in hn and hn['time'] is not None:
                                raw_t = str(hn['time']).strip()
                                h_dict['raw_time'] = raw_t
                                if ':' in raw_t:
                                    parts = raw_t.split(':')
                                    h_dict['time_hours'] = float(parts[0]) + (float(parts[1]) / 60.0)
                                else:
                                    h_dict['time_hours'] = float(raw_t)
                            if 'maptile_plant' in hn and hn['maptile_plant']:
                                h_dict['maptile_plant'] = str(hn['maptile_plant']).strip()
                            if 'maptile_harvest' in hn and hn['maptile_harvest']:
                                h_dict['maptile_harvest'] = str(hn['maptile_harvest']).strip()
                            if 'item' in hn and hn['item']:
                                h_dict['item'] = str(hn['item']).strip()
                                h_dict['min'] = int(hn.get('min', 1))
                                h_dict['max'] = int(hn.get('max', 1))
                        if h_dict:
                            template['harvest'] = h_dict

                    # Restore & Reduce effects
                    template['effects'] = []
                    for eff_key in ('restore', 'reduce'):
                        eff_raw = props_raw.get(eff_key)
                        if eff_raw is None:
                            continue

                        eff_entries = eff_raw if isinstance(eff_raw, list) else [eff_raw]
                        for node in eff_entries:
                            if isinstance(node, dict):
                                raw_st = node.get('status')
                                targets = _to_str_list(raw_st) if raw_st else ([global_status] if global_status else [])
                                if 'min' in node or 'max' in node:
                                    template['properties'][eff_key] = {k: _to_prop_str(v) for k, v in node.items()}
                                elif not raw_st and global_status:
                                    template['properties'][eff_key] = {'value': _to_prop_str(node.get('value', 0))}
                                val = int(node.get('value', 0))
                                if targets and val:
                                    template['effects'].append({
                                        'type': eff_key,
                                        'targets': targets,
                                        'value': val
                                    })
                            else:
                                if global_status:
                                    val = int(node)
                                    template['properties'][eff_key] = {'value': _to_prop_str(val)}
                                    if val:
                                        template['effects'].append({
                                            'type': eff_key,
                                            'targets': [global_status],
                                            'value': val
                                        })

                    from core.entities.item.item_factory import consolidate_effects
                    template['effects'] = consolidate_effects(template['effects'])

                spawn_node = i_info.get('spawn')
                if spawn_node is not None:
                    if isinstance(spawn_node, dict):
                        template['spawn_chance'] = float(spawn_node.get('chance', 0))
                    else:
                        template['spawn_chance'] = float(spawn_node)

                repair_node = i_info.get('repair')
                if isinstance(repair_node, list):
                    template['repair_list'] = []
                    for repair_item in repair_node:
                        if isinstance(repair_item, dict):
                            r_name = repair_item.get('name') or repair_item.get('item')
                            if r_name:
                                template['repair_list'].append(r_name)
                        elif isinstance(repair_item, str) and repair_item.strip():
                            template['repair_list'].append(repair_item.strip())

                template['stats'] = None
                if ttype == 'charm':
                    template['attribute_modifiers'] = {}
                    attr_node = i_info.get('attributes')
                    if isinstance(attr_node, dict):
                        for attr_key, attr_val in attr_node.items():
                            val = attr_val.get('value', 0) if isinstance(attr_val, dict) else attr_val
                            template['attribute_modifiers'][attr_key] = float(val)

                loot_node = i_info.get('loot')
                if isinstance(loot_node, list):
                    template['loot'] = []
                    for loot_item_node in loot_node:
                        if not isinstance(loot_item_node, dict):
                            continue
                        loot_item_chance = float(loot_item_node.get('chance', 1.0))
                        loot_min = int(loot_item_node.get('min', 1))
                        loot_max = int(loot_item_node.get('max', 1))
                        if loot_item_node.get('type'):
                            entry = {
                                'type': str(loot_item_node['type']).strip(),
                                'min': loot_min,
                                'max': loot_max,
                                'chance': loot_item_chance
                            }
                            id_val = loot_item_node.get('id') or loot_item_node.get('slot')
                            if id_val:
                                entry['id'] = str(id_val).strip()
                            template['loot'].append(entry)
                        else:
                            loot_item_name = loot_item_node.get('name') or loot_item_node.get('item')
                            if loot_item_name is None:
                                print(f"Missing 'name' or 'type' attribute in loot for item: {name}")
                                continue
                            template['loot'].append({
                                'name': loot_item_name,
                                'min': loot_min,
                                'max': loot_max,
                                'chance': loot_item_chance
                            })

                template['sounds'] = {}
                sound_node = i_info.get('sound') or i_info.get('sounds')
                if isinstance(sound_node, dict):
                    for s_key, s_val in sound_node.items():
                        src = s_val.get('src') if isinstance(s_val, dict) else s_val
                        if src:
                            template['sounds'][s_key] = src

                ITEM_TEMPLATES[name] = template

    # --- 2. RECURSIVELY LOAD CLOTHES (including subfolders) ---
    clothes_dir = os.path.join(DATA_PATH, 'clothes')
    if not os.path.exists(clothes_dir):
        alt_clothes = os.path.join(BASE_DIR, 'data.rot', 'lib', 'clothes')
        if os.path.exists(alt_clothes):
            clothes_dir = alt_clothes

    for root_dir, _, full_paths in mod_manager.vfs_walk(clothes_dir):
        for filepath in full_paths:
            if not filepath.endswith('.json'):
                continue
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    raw_data = json.load(f)

                cloth_nodes = []
                if isinstance(raw_data, list):
                    for entry in raw_data:
                        if isinstance(entry, dict):
                            cloth_nodes.append(entry.get('cloth', entry))
                elif isinstance(raw_data, dict):
                    if 'cloth' in raw_data:
                        c_val = raw_data['cloth']
                        cloth_nodes = c_val if isinstance(c_val, list) else [c_val]
                    elif 'clothes' in raw_data:
                        c_val = raw_data['clothes']
                        if isinstance(c_val, dict):
                            cloth_nodes = list(c_val.values())
                        elif isinstance(c_val, list):
                            cloth_nodes = c_val
                    elif raw_data.get('type') == 'cloth' or 'id' in raw_data:
                        cloth_nodes = [raw_data]

                for c_info in cloth_nodes:
                    if not isinstance(c_info, dict):
                        continue

                    name = c_info.get('name')
                    if not name:
                        continue

                    cloth_id = c_info.get('id') or c_info.get('slot')

                    template = {
                        'type': c_info.get('type', 'cloth'),
                        'id': cloth_id,
                        'slot': cloth_id,
                        'properties': {},
                        'consume_time': float(c_info.get('consume_time', 1.0))
                    }

                    builder_val = c_info.get('builder', False)
                    template['builder'] = builder_val if isinstance(builder_val, bool) else (str(builder_val).lower() == 'true')

                    props_raw = c_info.get('properties', {}) or {}

                    hotbar_val = c_info.get('hotbar') if 'hotbar' in c_info else props_raw.get('hotbar')
                    if isinstance(hotbar_val, dict):
                        hotbar_val = hotbar_val.get('value', False)
                    template['hotbar'] = _to_bool(hotbar_val, False)

                    template['allow_liquid'] = _to_bool(
                        c_info.get('allow_liquid') if 'allow_liquid' in c_info else props_raw.get('allow_liquid'),
                        False
                    )
                    template['allow_type'] = _to_str_list(c_info.get('allow_type') or props_raw.get('allow_type'), lowercase=True) or None
                    template['disallow_type'] = _to_str_list(c_info.get('disallow_type') or props_raw.get('disallow_type'), lowercase=True) or None

                    max_liquid = None
                    if 'max_liquid' in props_raw and props_raw['max_liquid'] is not None:
                        ml_raw = props_raw['max_liquid']
                        ml_val = ml_raw.get('value', 0) if isinstance(ml_raw, dict) else ml_raw
                        try:
                            max_liquid = int(float(ml_val))
                        except (ValueError, TypeError):
                            max_liquid = None
                    template['max_liquid'] = max_liquid

                    hide_cloth_raw = c_info.get('hide_cloth') or props_raw.get('hide_cloth')
                    if hide_cloth_raw:
                        if isinstance(hide_cloth_raw, (list, tuple)):
                            template['properties']['hide_cloth'] = [str(t).strip() for t in hide_cloth_raw if str(t).strip()]
                        elif isinstance(hide_cloth_raw, str):
                            template['properties']['hide_cloth'] = [t.strip() for t in hide_cloth_raw.replace('[', '').replace(']', '').split(',') if t.strip()]

                    template['properties']['slot'] = {'value': cloth_id}

                    dur_node = props_raw.get('durability')
                    if dur_node is not None:
                        if isinstance(dur_node, dict):
                            template['properties']['durability'] = {k: str(v) for k, v in dur_node.items()}
                        else:
                            template['properties']['durability'] = {'min': str(dur_node), 'max': str(dur_node)}

                    def_node = props_raw.get('defence')
                    if def_node is not None:
                        def_val = def_node.get('value', 0) if isinstance(def_node, dict) else def_node
                        template['properties']['defence'] = {'value': str(def_val)}

                    spd_node = props_raw.get('speed')
                    if spd_node is not None:
                        spd_val = spd_node.get('value', 0) if isinstance(spd_node, dict) else spd_node
                        template['properties']['speed'] = {'value': str(spd_val)}

                    cap_node = props_raw.get('capacity')
                    if cap_node is not None:
                        cap_val = cap_node.get('value', 0) if isinstance(cap_node, dict) else cap_node
                        template['properties']['capacity'] = {'value': str(cap_val)}

                    spr_node = props_raw.get('sprite')
                    if spr_node is not None:
                        spr_val = spr_node.get('file') if isinstance(spr_node, dict) else spr_node
                        if spr_val:
                            template['properties']['sprite'] = {'file': str(spr_val)}

                    face_node = props_raw.get('face') if 'face' in props_raw else c_info.get('face')
                    if face_node is not None:
                        face_val = face_node.get('file') if isinstance(face_node, dict) else face_node
                        if face_val:
                            template['properties']['face'] = {'file': str(face_val)}

                    spawn_node = c_info.get('spawn')
                    if spawn_node is not None:
                        if isinstance(spawn_node, dict):
                            template['spawn_chance'] = float(spawn_node.get('chance', 1.0))
                        else:
                            template['spawn_chance'] = float(spawn_node)

                    loot_node = c_info.get('loot')
                    if isinstance(loot_node, list):
                        template['loot'] = []
                        for loot_item_node in loot_node:
                            if not isinstance(loot_item_node, dict):
                                continue
                            loot_item_chance = float(loot_item_node.get('chance', 1.0))
                            loot_min = int(loot_item_node.get('min', 1))
                            loot_max = int(loot_item_node.get('max', 1))
                            if loot_item_node.get('type'):
                                entry = {
                                    'type': str(loot_item_node['type']).strip(),
                                    'min': loot_min,
                                    'max': loot_max,
                                    'chance': loot_item_chance
                                }
                                id_val = loot_item_node.get('id') or loot_item_node.get('slot')
                                if id_val:
                                    entry['id'] = str(id_val).strip()
                                template['loot'].append(entry)
                            else:
                                loot_item_name = loot_item_node.get('name') or loot_item_node.get('item')
                                if loot_item_name is None:
                                    print(f"Missing 'name' or 'type' attribute in loot for cloth: {name}")
                                    continue
                                template['loot'].append({
                                    'name': loot_item_name,
                                    'min': loot_min,
                                    'max': loot_max,
                                    'chance': loot_item_chance
                                })

                    ITEM_TEMPLATES[name] = template

            except Exception as e:
                print(f"Error parsing cloth {filepath}: {e}")
    
    #print(f"Loaded {len(ITEM_TEMPLATES)} total item/cloth templates.")