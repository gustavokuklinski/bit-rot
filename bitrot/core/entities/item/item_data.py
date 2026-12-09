import os
import json
import xml.etree.ElementTree as ET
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
   

    for root_dir, _, full_paths in mod_manager.vfs_walk(items_dir):
        for filepath in full_paths:
            if not filepath.endswith('.xml'):
                continue
            try:
                tree = ET.parse(filepath)
                root = tree.getroot()
            except Exception as e:
                print(f"Error parsing item XML {filepath}: {e}")
                continue

            name = root.attrib.get('name')
            ttype = root.attrib.get('type')

            # Derive disposable directly from type="container_disposable"
            disposable = (ttype == 'container_disposable')

            # Derive liquid directly from item type and special resource name
            liquid = (ttype in ('liquid', 'car_fuel')) or (name == 'Fuel Unit')

            allow_liquid_str = root.attrib.get('allow_liquid', 'false')
            allow_liquid = (allow_liquid_str.lower() == 'true')

            # Parse allow_type="[type1, type2]"
            allow_type_str = root.attrib.get('allow_type')
            allow_type = [t.strip().lower() for t in allow_type_str.replace('[', '').replace(']', '').split(',') if t.strip()] if allow_type_str else None

            # Parse disallow_type="[type1, type2]"
            disallow_type_str = root.attrib.get('disallow_type')
            disallow_type = [t.strip().lower() for t in disallow_type_str.replace('[', '').replace(']', '').split(',') if t.strip()] if disallow_type_str else None

            allow_belt_str = root.attrib.get('allow_belt', 'false')
            allow_belt = (allow_belt_str.lower() == 'true')

            allow_use_str = root.attrib.get('allow_use', 'false')
            allow_use = (allow_use_str.lower() == 'true')

            allow_sleep_str = root.attrib.get('allow_sleep', 'false')
            allow_sleep = (allow_sleep_str.lower() in ('true', '1'))

            set_respawn_str = root.attrib.get('set_respawn', 'false')
            set_respawn = (set_respawn_str.lower() in ('true', '1'))

            harvest_fertilizer_str = root.attrib.get('harvest_fertilizer', 'false')
            harvest_fertilizer = (harvest_fertilizer_str.lower() == 'true')

            spawn_amount_str = root.attrib.get('spawn_amount_global', '1')
            spawn_amount_global = int(spawn_amount_str)

            spawn_maptile_str = root.attrib.get('spawn_maptile')
            spawn_maptile = [t.strip() for t in spawn_maptile_str.replace('[', '').replace(']', '').split(',')] if spawn_maptile_str else []

            spawn_layer_str = root.attrib.get('spawn_layer')
            spawn_layer = [int(t.strip()) for t in spawn_layer_str.replace('[', '').replace(']', '').split(',')] if spawn_layer_str else []

            state = root.attrib.get('state')
            tip = root.attrib.get('tip')
            consume_time_str = root.attrib.get('consume_time', '1.0')
            consume_time = float(consume_time_str)
            
            max_liquid = None
            props_node = root.find('properties')
            if props_node is not None:
                max_liq_node = props_node.find('max_liquid')
                if max_liq_node is not None:
                    try:
                        max_liquid = int(float(max_liq_node.get('value', '0')))
                    except (ValueError, TypeError):
                        max_liquid = None
            
            map_value = None
            props_node = root.find('properties')
            if props_node is not None:
                map_node = props_node.find('map')
                if map_node is not None:
                    map_value = map_node.get('value', '').strip()

            destroy_tile_str = root.attrib.get('destroy_maptile') or root.attrib.get('destroy_tile') or 'false'
            destroy_tile = (destroy_tile_str.lower() in ('true', '1'))
            if not destroy_tile:
                props_node = root.find('properties')
                if props_node is not None:
                    d_node = props_node.find('destroy_maptile') or props_node.find('destroy_tile')
                    if d_node is not None:
                        destroy_tile = d_node.get('value', 'true').lower() in ('true', '1')

            pickup_tile_str = root.attrib.get('pickup_maptile') or root.attrib.get('pickup_tile') or 'false'
            pickup_maptile = (pickup_tile_str.lower() in ('true', '1'))
            if not pickup_maptile:
                props_node = root.find('properties')
                if props_node is not None:
                    p_node = props_node.find('pickup_maptile') or props_node.find('pickup_tile')
                    if p_node is not None:
                        pickup_maptile = p_node.get('value', 'true').lower() in ('true', '1')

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

            props_node = root.find('properties')
            if props_node is not None:
                for prop in props_node:
                    template['properties'][prop.tag] = {k: v for k, v in prop.attrib.items()}
                
                text_node = props_node.find('text')
                if text_node is not None:
                    raw_text = (text_node.text or '').strip()
                    template['text'] = "\n".join(line.strip() for line in raw_text.split('\n')) if raw_text else ""
                    template['can_write'] = (text_node.get('write', 'false').lower() == 'true')
                    raw_len = text_node.get('lenght') or text_node.get('length')
                    try:
                        template['text_length'] = int(raw_len) if raw_len is not None else (128 if template['can_write'] else 0)
                    except (ValueError, TypeError):
                        template['text_length'] = 128 if template['can_write'] else 0
                else:
                    template['text'] = None
                    template['can_write'] = False
                    template['text_length'] = 0

                template['effects'] = []

                def parse_status_list(s):
                    if not s: return []
                    return [t.strip() for t in s.replace('[', '').replace(']', '').split(',')]

                global_status = None
                status_node = props_node.find('status')
                if status_node is not None:
                    global_status = status_node.get('value')
                    template['properties']['status'] = {'value': global_status}
                
                require_node = props_node.find('require')
                if require_node is not None:
                    template['properties']['require'] = {k: v for k, v in require_node.attrib.items()}

                max_liq_node = props_node.find('max_liquid')
                if max_liq_node is not None:
                    template['properties']['max_liquid'] = {'value': max_liq_node.get('value', '0')}

                fuel_node = props_node.find('fuel')
                if fuel_node is not None:
                    template['properties']['fuel_type'] = fuel_node.attrib.get('type')
                
                health_node = props_node.find('health')
                if health_node is not None:
                    template['health_min'] = int(health_node.get('min', '30'))
                    template['health_max'] = int(health_node.get('max', '30'))

                remove_node = props_node.find('remove')
                if remove_node is not None:
                    raw_items = remove_node.get('item', '')
                    items_list = [t.strip() for t in raw_items.replace('[', '').replace(']', '').split(',') if t.strip()]
                    template['remove_items'] = items_list
                    template['remove_time'] = float(remove_node.get('time', '1.5'))
                
                # Parse <place> node
                place_node = props_node.find('place')
                if place_node is not None:
                    template['place_items'] = []
                    template['place_time'] = float(place_node.get('time', '1.5'))
                    for p_item in place_node.findall('item'):
                        raw_items = p_item.get('item') or p_item.get('name') or ''
                        p_list = [t.strip() for t in raw_items.replace('[', '').replace(']', '').split(',') if t.strip()]
                        destroy_val = p_item.get('destroy', 'false').lower() == 'true'
                        try:
                            amt = int(p_item.get('amount', '1'))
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
                
                # --- Parse <harvest> nodes for type="farm_seed" ---
                h_nodes = props_node.findall('harvest')
                if h_nodes:
                    h_dict = {}
                    for hn in h_nodes:
                        if 'time' in hn.attrib:
                            raw_t = hn.attrib['time'].strip()
                            h_dict['raw_time'] = raw_t
                            if ':' in raw_t:
                                parts = raw_t.split(':')
                                h_dict['time_hours'] = float(parts[0]) + (float(parts[1]) / 60.0)
                            else:
                                h_dict['time_hours'] = float(raw_t)
                        if 'maptile_plant' in hn.attrib:
                            h_dict['maptile_plant'] = hn.attrib['maptile_plant'].strip()
                        if 'maptile_harvest' in hn.attrib:
                            h_dict['maptile_harvest'] = hn.attrib['maptile_harvest'].strip()
                        if 'item' in hn.attrib:
                            h_dict['item'] = hn.attrib['item'].strip()
                            h_dict['min'] = int(hn.attrib.get('min', 1))
                            h_dict['max'] = int(hn.attrib.get('max', 1))
                    if h_dict:
                        template['harvest'] = h_dict

                for node in props_node.findall('restore'):
                    status_str = node.get('status')
                    targets = parse_status_list(status_str) if status_str else ([global_status] if global_status else [])
                    
                    if targets:
                        template['effects'].append({
                            'type': 'restore',
                            'targets': targets,
                            'value': int(node.get('value', '0'))
                        })
                    
                    if not status_str and global_status:
                        template['properties']['restore'] = {
                            'value': node.get('value', '0')
                        }

                for node in props_node.findall('reduce'):
                    status_str = node.get('status')
                    targets = parse_status_list(status_str) if status_str else ([global_status] if global_status else [])
                    
                    if targets:
                        template['effects'].append({
                            'type': 'reduce',
                            'targets': targets,
                            'value': int(node.get('value', '0'))
                        })
                    
                    if not status_str and global_status:
                        template['properties']['reduce'] = {
                            'value': node.get('value', '0')
                        }

                # Net-calculate all restore and reduce effects for this item template
                from core.entities.item.item_factory import consolidate_effects
                template['effects'] = consolidate_effects(template['effects'])
                    
            spawn_node = root.find('spawn')
            if spawn_node is not None:
                template['spawn_chance'] = float(spawn_node.attrib.get('chance', '0'))

            repair_node = root.find('repair')
            if repair_node is not None:
                template['repair_list'] = []
                for repair_item in repair_node.findall('item'):
                    template['repair_list'].append(repair_item.get('name'))

            template['stats'] = None
            if ttype == 'charm':
                template['attribute_modifiers'] = {}
                attr_node = root.find('attributes')
                if attr_node is not None:
                    for attr in attr_node:
                        template['attribute_modifiers'][attr.tag] = float(attr.get('value', 0))

            loot_node = root.find('loot')
            if loot_node is not None:
                template['loot'] = []
                for loot_item_node in loot_node.findall('item'):
                    loot_item_name = loot_item_node.attrib.get('name')
                    if loot_item_name is None:
                        print(f"Missing 'name' attribute in loot for item: {name}")
                    loot_item_chance = float(loot_item_node.attrib.get('chance', '1.0'))
                    template['loot'].append({'name': loot_item_name, 'chance': loot_item_chance})
            
            template['sounds'] = {}
            sound_node = root.find('sound')
            if sound_node is not None:
                shoot_node = sound_node.find('shoot')
                if shoot_node is not None:
                    template['sounds']['shoot'] = shoot_node.get('src')
                
                reload_node = sound_node.find('reload')
                if reload_node is not None:
                    template['sounds']['reload'] = reload_node.get('src')
                
                noammo_node = sound_node.find('noammo')
                if noammo_node is not None:
                    template['sounds']['noammo'] = noammo_node.get('src')
                
                swing_node = sound_node.find('swing') 
                if swing_node is not None:
                    template['sounds']['swing'] = swing_node.get('src')

                explosion_node = sound_node.find('explosion')
                if explosion_node is not None:
                    template['sounds']['explosion'] = explosion_node.get('src')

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

                    hotbar_val = c_info.get('hotbar', False)
                    template['hotbar'] = hotbar_val if isinstance(hotbar_val, bool) else (str(hotbar_val).lower() == 'true')

                    props_raw = c_info.get('properties', {}) or {}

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
                            loot_item_name = loot_item_node.get('name') or loot_item_node.get('item')
                            if loot_item_name is None:
                                print(f"Missing 'name' attribute in loot for cloth: {name}")
                                continue
                            loot_item_chance = float(loot_item_node.get('chance', 1.0))
                            template['loot'].append({'name': loot_item_name, 'chance': loot_item_chance})

                    ITEM_TEMPLATES[name] = template

            except Exception as e:
                print(f"Error parsing cloth {filepath}: {e}")
    
    #print(f"Loaded {len(ITEM_TEMPLATES)} total item/cloth templates.")