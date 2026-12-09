import pygame
import os
import json
import xml.etree.ElementTree as ET
from editor.config import TILE_SIZE, ICON_SIZE

def create_placeholder(name, size=TILE_SIZE):
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    surf.fill((80, 60, 70, 220)) 
    pygame.draw.rect(surf, (200, 150, 160), surf.get_rect(), 2)
    
    font = pygame.font.Font(None, max(18, int(size * 0.6)))
    initials = name[:2].upper() if name else "?"
    text = font.render(initials, True, (255, 220, 220))
    text_rect = text.get_rect(center=(size//2, size//2))
    surf.blit(text, text_rect)
    
    return surf

def load_sprite_images(path):
    sprites = {}
    if not os.path.exists(path):
        return sprites
             
    for root_dir, dirs, files in os.walk(path):
        for filename in files:
            if filename.lower().endswith(".png"):
                full_path = os.path.join(root_dir, filename)
                try:
                    image = pygame.image.load(full_path).convert_alpha()
                    image = pygame.transform.scale(image, (TILE_SIZE, TILE_SIZE))
                except Exception:
                    continue
                name = os.path.splitext(filename)[0]
                sprites[name] = image
                rel_path = os.path.relpath(full_path, path).replace('\\', '/')
                rel_stem = os.path.splitext(rel_path)[0]
                sprites[rel_stem] = image
                sprites[rel_path] = image
                sprites[filename] = image
    return sprites

def load_editor_icons(path):
    icons = {}
    if not os.path.exists(path):
        return icons
    for filename in os.listdir(path):
        if filename.endswith(".png"):
            name = os.path.splitext(filename)[0]
            image = pygame.image.load(os.path.join(path, filename)).convert_alpha()
            image = pygame.transform.scale(image, (ICON_SIZE, ICON_SIZE))
            icons[name] = image
    return icons

def _resolve_sprite_surface(sprite_images, sprite_file, rel_sub="", fallback_stem=None):
    if sprite_file:
        sf = str(sprite_file).replace('\\', '/')
        sprite_base = os.path.splitext(os.path.basename(sf))[0]
        sprite_stem = os.path.splitext(sf)[0]
        sub_sprite_key = f"{rel_sub}/{sprite_base}" if rel_sub else sprite_base
        sub_sprite_stem = f"{rel_sub}/{sprite_stem}" if rel_sub else sprite_stem
        for k in (sf, sprite_stem, sprite_base, sub_sprite_key, sub_sprite_stem):
            if k in sprite_images:
                return sprite_images[k]

    if fallback_stem:
        sub_stem = f"{rel_sub}/{fallback_stem}" if rel_sub else fallback_stem
        for k in (fallback_stem, sub_stem, f"{fallback_stem}.png", f"{sub_stem}.png"):
            if k in sprite_images:
                return sprite_images[k]
    return None

def load_map_tiles_from_xml(xml_dir, sprite_dir):
    map_tiles = {}
    sprite_images = load_sprite_images(sprite_dir)
    if not os.path.exists(xml_dir):
        return map_tiles

    for root_dir, dirs, files in os.walk(xml_dir):
        rel_sub = os.path.relpath(root_dir, xml_dir).replace('\\', '/')
        if rel_sub == '.':
            rel_sub = ''

        # Parse XML first, then JSON so JSON overrides any legacy XML with the same char
        sorted_files = sorted(files)
        ordered_files = [f for f in sorted_files if f.endswith(".xml")] + [f for f in sorted_files if f.endswith(".json")]

        for filename in ordered_files:
            filepath = os.path.join(root_dir, filename)
            stem = os.path.splitext(filename)[0]
            if filename.endswith(".xml"):
                try:
                    tree = ET.parse(filepath)
                    root = tree.getroot()
                    if root.tag == 'map' and 'char' in root.attrib:
                        char_id = root.attrib['char']
                        sprite_element = root.find('visuals/sprite')
                        sp_file = sprite_element.attrib.get('file') if sprite_element is not None else None
                        img = _resolve_sprite_surface(sprite_images, sp_file, rel_sub)
                        map_tiles[char_id] = img if img else create_placeholder(char_id)
                except Exception:
                    pass
            elif filename.endswith(".json"):
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        raw_data = json.load(f)

                    map_nodes = []
                    if isinstance(raw_data, list):
                        for entry in raw_data:
                            if isinstance(entry, dict):
                                map_nodes.append(entry.get('map', entry))
                    elif isinstance(raw_data, dict):
                        if 'map' in raw_data:
                            m_val = raw_data['map']
                            map_nodes = m_val if isinstance(m_val, list) else [m_val]
                        elif 'maps' in raw_data:
                            m_val = raw_data['maps']
                            map_nodes = list(m_val.values()) if isinstance(m_val, dict) else (m_val if isinstance(m_val, list) else [])
                        elif 'char' in raw_data:
                            map_nodes = [raw_data]

                    for m_info in map_nodes:
                        if not isinstance(m_info, dict) or 'char' not in m_info:
                            continue
                        char_id = m_info['char']
                        state = m_info.get('state')
                        sp_file = None
                        visuals = m_info.get('visuals', {}) or {}
                        if isinstance(visuals, dict):
                            sprites_list = visuals.get('sprites')
                            if isinstance(sprites_list, list) and sprites_list:
                                chosen = next((s for s in sprites_list if isinstance(s, dict) and state and s.get('id') == state), None)
                                if chosen is None:
                                    chosen = sprites_list[0]
                                sp_file = chosen.get('file') if isinstance(chosen, dict) else chosen
                            elif 'sprite' in visuals:
                                sp = visuals['sprite']
                                sp_file = sp.get('file') if isinstance(sp, dict) else sp
                            elif 'file' in visuals:
                                sp_file = visuals['file']

                        img = _resolve_sprite_surface(sprite_images, sp_file, rel_sub, fallback_stem=stem)
                        map_tiles[char_id] = img if img else create_placeholder(char_id)
                except Exception:
                    pass

    if 'bg' not in map_tiles and 'bg' in sprite_images:
        map_tiles['bg'] = sprite_images['bg']
    return map_tiles

def load_items_from_xml(xml_dir, sprite_dir):
    sprites = load_sprite_images(sprite_dir)
    items = {}

    if not os.path.exists(xml_dir):
        return items

    for root_dir, dirs, files in os.walk(xml_dir):
        rel_sub = os.path.relpath(root_dir, xml_dir).replace('\\', '/')
        if rel_sub == '.':
            rel_sub = ''

        sorted_files = sorted(files)
        ordered_files = [f for f in sorted_files if f.endswith(".xml")] + [f for f in sorted_files if f.endswith(".json")]

        for filename in ordered_files:
            filepath = os.path.join(root_dir, filename)
            stem = os.path.splitext(filename)[0]
            if filename.endswith(".xml"):
                try:
                    tree = ET.parse(filepath)
                    root = tree.getroot()
                    if root.tag in ['item', 'cloth'] and 'name' in root.attrib:
                        name = root.attrib['name']
                        sprite_node = root.find(".//sprite")
                        sp_file = sprite_node.attrib.get('file') if sprite_node is not None else None
                        img = _resolve_sprite_surface(sprites, sp_file, rel_sub, fallback_stem=stem)
                        items[name] = img if img else create_placeholder(name)
                except Exception:
                    pass
            elif filename.endswith(".json"):
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        raw_data = json.load(f)

                    nodes = []
                    if isinstance(raw_data, list):
                        for entry in raw_data:
                            if isinstance(entry, dict):
                                nodes.append(entry.get('item', entry.get('cloth', entry)))
                    elif isinstance(raw_data, dict):
                        for root_key in ('item', 'items', 'cloth', 'clothes'):
                            if root_key in raw_data:
                                val = raw_data[root_key]
                                if isinstance(val, list):
                                    nodes.extend(val)
                                elif isinstance(val, dict):
                                    nodes.extend([val] if ('name' in val or 'type' in val) else val.values())
                                break
                        else:
                            if 'name' in raw_data:
                                nodes = [raw_data]

                    for node in nodes:
                        if not isinstance(node, dict) or not node.get('name'):
                            continue
                        name = node['name']
                        props = node.get('properties', {}) or {}
                        sp_raw = props.get('sprite') if isinstance(props, dict) else None
                        sp_file = sp_raw.get('file') if isinstance(sp_raw, dict) else sp_raw

                        if not sp_file and isinstance(node.get('visuals'), dict):
                            vis = node['visuals']
                            sp_list = vis.get('sprites')
                            if isinstance(sp_list, list) and sp_list:
                                first = sp_list[0]
                                sp_file = first.get('file') if isinstance(first, dict) else first
                            elif 'sprite' in vis:
                                sp_v = vis['sprite']
                                sp_file = sp_v.get('file') if isinstance(sp_v, dict) else sp_v

                        img = _resolve_sprite_surface(sprites, sp_file, rel_sub, fallback_stem=stem)
                        items[name] = img if img else create_placeholder(name)
                except Exception:
                    pass

    return items