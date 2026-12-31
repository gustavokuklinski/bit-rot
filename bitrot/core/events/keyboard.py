import pygame
import uuid
import math
import random 
import core.data.config
from core.data.config import *
from core.events.game_actions import try_grab_item
from core.ui.crafting_modal import CraftingModal
from core.data.localization import tr
from core.ui.helpers.keybinds import keybind_manager
from core.messages import display_message
from core.systems.utils import get_targeted_interactable
from core.map.world_layers import set_active_layer
from core.entities.item.item_helpers import has_app
from core.entities.vehicle.vehicle import Vehicle
from core.entities.vehicle.vehicle_data import VehicleData
from core.entities.player.player_movement import get_available_chunk_transition, perform_chunk_transition

def _focus_or_toggle_modal(game, modal_type, create_func):
    """If modal is open but not on top, bring to front. If already on top, close. If closed, open."""
    for modal in game.modals:
        if modal.get('type') == modal_type:
            if game.modals[-1] == modal:
                # Already on top -> close it
                if 'rect' in modal:
                    game.last_modal_positions[modal_type] = (modal['rect'].x, modal['rect'].y)
                game.modals.remove(modal)
            else:
                # Open but buried -> bring to top (focus)
                game.modals.remove(modal)
                game.modals.append(modal)
            return True
    return False
    
def toggle_inventory_modal(game):
    if _focus_or_toggle_modal(game, 'inventory', None):
        return
    pos = getattr(game, 'last_modal_positions', {}).get('inventory', (GAME_WIDTH - INVENTORY_MODAL_WIDTH, GEAR_MODAL_HEIGHT))
    new_modal = {
        'id': uuid.uuid4(),
        'type': 'inventory',
        'item': None,
        'position': pos,
        'is_dragging': False,
        'drag_offset': (0, 0),
        'rect': pygame.Rect(pos[0], pos[1], INVENTORY_MODAL_WIDTH, INVENTORY_MODAL_HEIGHT)
    }
    game.modals.append(new_modal)

def toggle_status_modal(game):
    if _focus_or_toggle_modal(game, 'status', None):
        return
    pos = getattr(game, 'last_modal_positions', {}).get('status', (0, 0))
    new_modal = {
        'id': uuid.uuid4(),
        'type': 'status',
        'item': None,
        'position': pos,
        'is_dragging': False,
        'drag_offset': (0, 0),
        'rect': pygame.Rect(pos[0], pos[1], STATUS_MODAL_WIDTH, STATUS_MODAL_HEIGHT)
    }
    game.modals.append(new_modal)

def toggle_nearby_modal(game):
    if _focus_or_toggle_modal(game, 'nearby', None):
        return
    pos = getattr(game, 'last_modal_positions', {}).get('nearby', (GAME_WIDTH - NEARBY_MODAL_WIDTH, GEAR_MODAL_HEIGHT + INVENTORY_MODAL_HEIGHT))
    new_modal = {
        'id': uuid.uuid4(),
        'type': 'nearby',
        'item': None,
        'position': pos,
        'is_dragging': False,
        'drag_offset': (0, 0),
        'rect': pygame.Rect(pos[0], pos[1], NEARBY_MODAL_WIDTH, NEARBY_MODAL_HEIGHT)
    }
    game.modals.append(new_modal)

def toggle_messages_modal(game):
    if _focus_or_toggle_modal(game, 'messages', None):
        return
    pos = getattr(game, 'last_modal_positions', {}).get('messages', (0, GAME_HEIGHT - MESSAGES_MODAL_HEIGHT))
    new_modal = {
        'id': uuid.uuid4(),
        'type': 'messages',
        'item': None,
        'position': pos,
        'is_dragging': False,
        'drag_offset': (0, 0),
        'rect': pygame.Rect(pos[0], pos[1], MESSAGES_MODAL_WIDTH, MESSAGES_MODAL_HEIGHT)
    }
    game.modals.append(new_modal)

def toggle_gear_modal(game):
    if _focus_or_toggle_modal(game, 'gear', None):
        return
    pos = getattr(game, 'last_modal_positions', {}).get('gear', (GAME_WIDTH - GEAR_MODAL_WIDTH, 0))
    new_modal = {
        'id': uuid.uuid4(),
        'type': 'gear',
        'item': None,
        'position': pos,
        'is_dragging': False,
        'drag_offset': (0, 0),
        'rect': pygame.Rect(pos[0], pos[1], GEAR_MODAL_WIDTH, GEAR_MODAL_HEIGHT)
    }
    game.modals.append(new_modal)

def toggle_crafting_modal(game):
    if _focus_or_toggle_modal(game, 'crafting', None):
        return
    for m in list(game.modals):
        if m.get('type') in ('big_map', 'help'):
            if 'rect' in m and hasattr(game, 'last_modal_positions'):
                game.last_modal_positions[m['type']] = (m['rect'].x, m['rect'].y)
            game.modals.remove(m)
    pygame.key.set_repeat()

    pos = getattr(game, 'last_modal_positions', {}).get('crafting', (STATUS_MODAL_WIDTH, 0))
    modal_data = {
        'id': uuid.uuid4(),
        'type': 'crafting',
        'position': pos,
        'is_dragging': False,
        'drag_offset': (0, 0),
        'rect': pygame.Rect(pos[0], pos[1], CRAFTING_MODAL_WIDTH, CRAFTING_MODAL_HEIGHT)
    }
    screen = getattr(game, 'screen', pygame.display.get_surface())
    assets = getattr(game, 'assets', {})
    modal_data['instance'] = CraftingModal(screen, modal_data, assets, game)
    game.modals.append(modal_data)

def toggle_slots_modal(game):
    if _focus_or_toggle_modal(game, 'slots', None):
        return
    pos = getattr(game, 'last_modal_positions', {}).get('slots', (MESSAGES_MODAL_WIDTH + STATUS_MODAL_WIDTH, GAME_HEIGHT - SLOTS_MODAL_HEIGHT))
    new_modal = {
        'id': uuid.uuid4(),
        'type': 'slots',
        'position': pos,
        'is_dragging': False,
        'drag_offset': (0, 0),
        'rect': pygame.Rect(pos[0], pos[1], SLOTS_MODAL_WIDTH, SLOTS_MODAL_HEIGHT)
    }
    game.modals.append(new_modal)


def toggle_help_modal(game):
    if _focus_or_toggle_modal(game, 'help', None):
        return
    for m in list(game.modals):
        if m.get('type') in ('crafting', 'big_map'):
            if 'rect' in m and hasattr(game, 'last_modal_positions'):
                game.last_modal_positions[m['type']] = (m['rect'].x, m['rect'].y)
            game.modals.remove(m)
    pygame.key.set_repeat()

    pos = getattr(game, 'last_modal_positions', {}).get('help', (STATUS_MODAL_WIDTH, 0))
    new_modal = {
        'id': uuid.uuid4(),
        'type': 'help',
        'position': pos,
        'is_dragging': False,
        'drag_offset': (0, 0),
        'rect': pygame.Rect(pos[0], pos[1], HELP_MODAL_WIDTH, HELP_MODAL_HEIGHT),
        'scroll_offset_y': 0
    }
    game.modals.append(new_modal)

def find_closest_vehicle(game):
    closest_vehicle = None
    closest_dist_sq = float('inf')
    if not game.player: return None

    for entity in game.containers:
        if hasattr(entity, 'item_type') and entity.item_type == 'vehicle':
            dx = game.player.rect.centerx - entity.rect.centerx
            dy = game.player.rect.centery - entity.rect.centery
            dist_sq = dx*dx + dy*dy
            if dist_sq < closest_dist_sq:
                closest_dist_sq = dist_sq
                closest_vehicle = entity

    if closest_vehicle and closest_dist_sq <= (TILE_SIZE * 1.5) ** 2:
        return closest_vehicle
    return None

def toggle_pause(game):
    current_time = pygame.time.get_ticks()
    if current_time - getattr(game, '_last_pause_toggle_time', 0) < 250:
        return
    game._last_pause_toggle_time = current_time

    if game.game_state == 'PLAYING':
        game.game_state = 'PAUSED'
        game.capture_pause_screen()
    elif game.game_state == 'PAUSED':
        game.game_state = 'PLAYING'


def process_chat_command(game, text):
    """Processes debug cheat commands and LAN radio commands entered in chat."""
    import re
    text = text.strip()
    if not (text.startswith("%rot ") or text.startswith("/rot ") or text == "%rot server"):
        return False
        
    raw_command = text[5:].strip() if (text.startswith("%rot ") or text.startswith("/rot ")) else text.strip()
    command = raw_command.lower()

    net = getattr(game, 'network_manager', None)

    if command == "debug":
        game.debug_tab_unlocked = not getattr(game, 'debug_tab_unlocked', False)
        # Find or open messages modal
        msg_modal = next((m for m in getattr(game, 'modals', []) if m.get('type') == 'messages'), None)
        if not msg_modal:
            toggle_messages_modal(game)
            msg_modal = next((m for m in getattr(game, 'modals', []) if m.get('type') == 'messages'), None)
        
        if msg_modal:
            msg_modal['active_tab'] = 'Debug' if game.debug_tab_unlocked else 'All'

        status_str = "Unlocked" if game.debug_tab_unlocked else "Locked"
        display_message(game, f"[Debug] Debug tab {status_str} in Messages modal.")
        return True

    if command in ("profile", "perf", "profiler"):
        game.enable_profiler = not getattr(game, 'enable_profiler', False)
        game._prof_samples = []
        state_lbl = "ON" if game.enable_profiler else "OFF"
        display_message(game, f"[Debug] Frame profiler: {state_lbl}")
        return True

    # --- TELEPORT COMMAND: %rot teleport [MAP_COORD] ---
    if command == "teleport" or command.startswith("teleport "):
        arg = raw_command[len("teleport"):].strip()
        if not arg:
            display_message(game, "[Debug] Usage: %rot teleport [MAP_COORD] (e.g. 0_1 or L2 0_1)")
            return True

        dest_layer = getattr(game, 'current_layer_index', 1)
        rest = arg

        layer_match = re.match(r'^l(\d+)[\s_:,]+(.+)$', rest, re.IGNORECASE)
        if layer_match:
            dest_layer = int(layer_match.group(1))
            rest = layer_match.group(2).strip()

        coord_match = re.match(r'^\(?\s*(\d+)\s*[,_\s\-:]+\s*(\d+)\s*\)?$', rest)
        if not coord_match:
            display_message(game, f"[Debug] Invalid map coordinates '{arg}'. Example: %rot teleport 0_1")
            return True

        dest_gx = int(coord_match.group(1))
        dest_gy = int(coord_match.group(2))

        if dest_layer not in (1, 2, 3):
            display_message(game, f"[Debug] Invalid layer {dest_layer}. Must be 1, 2, or 3.")
            return True

        target_map = f"map_L{dest_layer}_{dest_gx}_{dest_gy}_map.csv"
        gen = getattr(game, 'generator', None)
        chunk_exists = (
            target_map in getattr(game.map_manager, 'map_files', {})
            or (gen and (dest_gx, dest_gy) in getattr(gen, 'active_chunks', set()))
        )
        if not chunk_exists:
            display_message(game, f"[Debug] Map sector ({dest_gx}_{dest_gy}) on L{dest_layer} does not exist.")
            return True

        if getattr(game, 'player', None) and getattr(game.player, 'vehicle', None):
            game.player.exit_vehicle(game)

        from core.systems.utils import teleport_player_to_chunk
        teleport_player_to_chunk(game, dest_gx, dest_gy, dest_layer=dest_layer)
        display_message(game, f"[Debug] Teleported to L{dest_layer} ({dest_gx}_{dest_gy}).")
        return True

    # --- LAN COMMANDS ---
    # 1. %rot server (info report)
    if command == "server":
        if not net or not net.is_connected:
            display_message(game, "[LAN RADIO] Server is not open. Type '%rot server open' to start.")
            return True

        with net.peer_lock:
            cur_peers = len(net.connected_peers)
            ping_str = f"{net.last_ping_rtt:.0f}ms" if net.last_ping_rtt > 0 else "0ms"
            
            lines = [
                f"Server {net.server_ip}:{net.server_port} - Max peers: {cur_peers}/{net.max_peers}",
                f"Ping: {ping_str}",
                "Connected:"
            ]
            for p in net.connected_peers:
                role = p.get('role', 'C')
                lines.append(f" - [{role}] {p['ip']} : {p['freq']:.2f}mhz")

        for l in lines:
            display_message(game, l)
        return True

    # 2. %rot server open / %rot server port <PORT> / %rot server peer <N>
    if command.startswith("server "):
        sub = raw_command[7:].strip()
        sub_low = sub.lower()

        if sub_low == "open":
            if net:
                net.open_server(port=7170, max_peers=4)
            return True

        port_match = re.match(r'port\s+(\d+)(?:\s+(\d+))?', sub_low)
        if port_match:
            port = int(port_match.group(1))
            peers = int(port_match.group(2)) if port_match.group(2) else (net.max_peers if net else 4)
            if net:
                net.open_server(port=port, max_peers=peers)
            return True

        peer_match = re.match(r'peer\s+(\d+)', sub_low)
        if peer_match:
            peers = int(peer_match.group(1))
            port = net.server_port if (net and net.server_port) else 7170
            if net:
                net.open_server(port=port, max_peers=peers)
            return True

    # 3. %rot <FREQUENCY> send "<ITEM_NAME>"
    send_match = re.match(r'(\d+(?:\.\d+)?)\s+send\s+"([^"]+)"', raw_command, re.IGNORECASE)
    if send_match:
        freq_val = float(send_match.group(1))
        item_name = send_match.group(2).strip()
        if net:
            net.send_item(freq_val, item_name)
        return True

    # 4. %rot <FREQUENCY> ping
    ping_match = re.match(r'(\d+(?:\.\d+)?)\s+ping', raw_command, re.IGNORECASE)
    if ping_match:
        freq_val = float(ping_match.group(1))
        if net:
            net.send_ping(freq_val)
        return True

    # 5. %rot <FREQUENCY> "<DIRECT_MESSAGE>"
    msg_match = re.match(r'(\d+(?:\.\d+)?)\s+"([^"]+)"', raw_command)
    if msg_match:
        freq_val = float(msg_match.group(1))
        direct_msg = msg_match.group(2).strip()
        if net:
            net.send_radio_message(freq_val, direct_msg)
        return True

    

    # --- WEATHER COMMANDS ---
    if command.startswith("weather "):
        w_type = command.split(" ", 1)[1].strip().lower()
        wt = getattr(game, 'world_time', None)
        if wt:
            if w_type == "rain":
                wt.weather = "RAIN"
                wt.weather_timer = 180000
                if hasattr(game, 'sound_manager'):
                    if not getattr(wt, 'rain_channel', None):
                        wt.rain_channel = game.sound_manager.play_sound(
                            "rain.ogg", "ambience", loops=-1, base_volume=0.6, is_critical=True, fade_ms=1000
                        )
                display_message(game, "[Debug] Weather set to: Raining")
                return True

            elif w_type == "fog":
                wt.weather = "FOG"
                wt.weather_timer = 180000
                if getattr(wt, 'rain_channel', None):
                    wt.rain_channel.fadeout(1000)
                    wt.rain_channel = None
                display_message(game, "[Debug] Weather set to: Fog")
                return True

            elif w_type in ("rain_fog", "rainfog", "fog_rain"):
                wt.weather = "RAIN_FOG"
                wt.weather_timer = 180000
                if hasattr(game, 'sound_manager'):
                    if not getattr(wt, 'rain_channel', None):
                        wt.rain_channel = game.sound_manager.play_sound(
                            "rain.ogg", "ambience", loops=-1, base_volume=0.6, is_critical=True, fade_ms=1000
                        )
                display_message(game, "[Debug] Weather set to: Raining with Fog")
                return True

            elif w_type in ("clear", "clear_sky"):
                wt.weather = "CLEAR"
                wt.weather_timer = 180000
                if getattr(wt, 'rain_channel', None):
                    wt.rain_channel.fadeout(1000)
                    wt.rain_channel = None
                display_message(game, "[Debug] Weather set to: Clear")
                return True


    # --- TIME COMMANDS ---
    if command.startswith("time "):
        t_type = command.split(" ", 1)[1].strip().lower()
        wt = getattr(game, 'world_time', None)
        if wt:
            if t_type in ("sun", "day", "daylight"):
                target_hour = 12.0
                wt.game_time_ms = (target_hour / 24.0) * wt.day_length_ms
                wt.state = "DAY"
                wt.current_ambient_light = wt.day_ambient
                wt.game.player_view_radius = wt.day_radius
                
                if getattr(wt, 'night_channel', None):
                    wt.night_channel.fadeout(1000)
                    wt.night_channel = None
                if not getattr(wt, 'day_channel', None) and hasattr(game, 'sound_manager'):
                    wt.day_channel = game.sound_manager.play_sound(
                        "day.ogg", "ambience", loops=-1, base_volume=0.6, is_critical=True, fade_ms=1000
                    )
                display_message(game, "[Debug] Time set to: Sun / Daylight (12:00)")
                return True

            elif t_type in ("night", "darkness"):
                target_hour = 0.0
                wt.game_time_ms = (target_hour / 24.0) * wt.day_length_ms
                wt.state = "NIGHT"
                wt.current_ambient_light = wt.night_ambient
                wt.game.player_view_radius = wt.night_radius
                
                if getattr(wt, 'day_channel', None):
                    wt.day_channel.fadeout(1000)
                    wt.day_channel = None
                if not getattr(wt, 'night_channel', None) and hasattr(game, 'sound_manager'):
                    wt.night_channel = game.sound_manager.play_sound(
                        "night.ogg", "ambience", loops=-1, base_volume=0.6, is_critical=True, fade_ms=1000
                    )
                display_message(game, "[Debug] Time set to: Night (00:00)")
                return True

    if command == "god":
        if game.player:
            game.player.health = 100.0
            game.player.max_health = 100.0
            game.player.water = 100.0
            game.player.food = 100.0
            game.player.stamina = 100.0
            game.player.max_stamina = 100.0
            game.player.infection = 0.0
            game.player.anxiety = 0.0
            game.player.drugs = 0.0

            for part in getattr(game.player, 'body_parts', {}).values():
                part['value'] = 100.0

            if hasattr(game.player, 'attributes'):
                for attr in game.player.attributes.keys():
                    game.player.progression.add_xp(game.player, attr, 999999)

            game.player.god_mode = True
            display_message(game, tr('msg', "GOD Mode Activated: Invincible."))
        return True

    # --- REMOVE COMMANDS ---
    if command in ("remove zombies", "remove zombie"):
        count = len(getattr(game, 'zombies', []))
        game.zombies.clear()
        if hasattr(game, 'active_zombies'):
            game.active_zombies.clear()
        if hasattr(game, 'layer_zombies'):
            curr_layer = getattr(game, 'current_layer_index', 1)
            game.layer_zombies[curr_layer] = []
        if hasattr(game, 'spatial_manager'):
            game.spatial_manager.rebuild_zombie_grid()
        display_message(game, f"[Debug] Removed {count} zombies.")
        return True

    if command in ("remove npc", "remove npcs"):
        count = len(getattr(game, 'npcs', []))
        if hasattr(game.npcs, 'empty'):
            game.npcs.empty()
        else:
            game.npcs = [n for n in game.npcs if False]
        if hasattr(game, 'active_npcs'):
            game.active_npcs.clear()
        if hasattr(game, 'layer_npcs'):
            curr_layer = getattr(game, 'current_layer_index', 1)
            game.layer_npcs[curr_layer] = []
        display_message(game, f"[Debug] Removed {count} NPCs.")
        return True

    if command in ("remove animals", "remove animal"):
        from core.entities.animal.animal import Animal
        removed_count = 0
        if hasattr(game, 'items_on_ground'):
            animals_to_del = [item for item in game.items_on_ground if isinstance(item, Animal) or getattr(item, 'type', '') == 'animal']
            removed_count = len(animals_to_del)
            game.items_on_ground = [item for item in game.items_on_ground if item not in animals_to_del]
        if hasattr(game, 'active_animals'):
            game.active_animals.clear()
        if hasattr(game, 'spatial_manager'):
            game.spatial_manager.rebuild_zombie_grid()
            game.spatial_manager.rebuild_item_grid(force=True)
        display_message(game, f"[Debug] Removed {removed_count} animals.")
        return True

    # --- SPAWN / RESPAWN ON MARKERS COMMANDS ---
    if command in ("spawn zombies", "spawn zombie", "respawn zombies", "respawn zombie"):
        from core.map.spawn_manager import spawn_initial_zombies
        spawns = list(getattr(game, 'current_zombie_spawns', []))
        if not spawns and getattr(game, 'spawn_data', None):
            for y, row in enumerate(game.spawn_data):
                for x, char in enumerate(row):
                    if char == 'Z':
                        spawns.append((x * TILE_SIZE, y * TILE_SIZE))
        
        if spawns:
            new_zombies = spawn_initial_zombies(
                game.obstacles,
                spawns,
                game.items_on_ground + [game.player],
                limit=core.data.config.MAX_ZOMBIES_GLOBAL,
                spawns_per_marker=core.data.config.ZOMBIES_PER_SPAWN,
                map_width_px=getattr(game, 'map_width_pixels', None),
                map_height_px=getattr(game, 'map_height_pixels', None),
                player=game.player,
                game=game
            )
            game.zombies.extend(new_zombies)
            if hasattr(game, 'spatial_manager'):
                game.spatial_manager.rebuild_zombie_grid()
            display_message(game, f"[Debug] Spawned {len(new_zombies)} zombies on markers.")
        else:
            display_message(game, "[Debug] No zombie spawn markers found on this chunk.")
        return True

    if command in ("spawn npc", "spawn npcs", "respawn npc", "respawn npcs"):
        from core.entities.npc.npc import NPC
        from core.placement import find_free_tile
        npc_spawns = list(getattr(game, 'npc_spawn_points', []))
        if not npc_spawns and getattr(game, 'spawn_data', None):
            for y, row in enumerate(game.spawn_data):
                for x, char in enumerate(row):
                    if char.strip() in ['HNPC', 'FNPC']:
                        npc_spawns.append((x * TILE_SIZE, y * TILE_SIZE, char.strip()))
        
        spawned_npcs = 0
        curr_layer = getattr(game, 'current_layer_index', 1)
        for spawn_data in npc_spawns:
            nx, ny = spawn_data[0], spawn_data[1]
            npc_type = spawn_data[2] if len(spawn_data) == 3 else 'HNPC'
            is_static = (npc_type == 'FNPC')
            npc = NPC(nx, ny, game, is_static=is_static, layer=curr_layer)
            npc.is_friendly = is_static
            blocked_obstacles = list(game.obstacles) + [n.rect for n in game.npcs]
            free_pos = find_free_tile(npc.rect, blocked_obstacles, max_radius=15, initial_pos=(nx, ny))
            if free_pos:
                npc.rect.topleft = free_pos
                npc.x, npc.y = free_pos
                game.npcs.add(npc)
                spawned_npcs += 1

        display_message(game, f"[Debug] Spawned {spawned_npcs} NPCs on markers.")
        return True

    if command in ("spawn animals", "spawn animal", "respawn animals", "respawn animal"):
        from core.map.spawn_manager import spawn_animals
        curr_layer = getattr(game, 'current_layer_index', 1)
        old_count = sum(1 for item in getattr(game, 'items_on_ground', []) if getattr(item, 'type', '') == 'animal')
        spawn_animals(game, target_layer=curr_layer)
        if hasattr(game, 'spatial_manager'):
            game.spatial_manager.rebuild_zombie_grid()
            game.spatial_manager.rebuild_item_grid(force=True)
        new_count = sum(1 for item in getattr(game, 'items_on_ground', []) if getattr(item, 'type', '') == 'animal')
        display_message(game, f"[Debug] Spawned {max(0, new_count - old_count)} animals on markers.")
        return True

    # --- ITEM SPAWN (Uses raw_command to keep original case) ---
    item_match = re.match(r'item\s+"([^"]+)"(?:\s+(\d+))?', raw_command, re.IGNORECASE)
    if item_match:
        item_name = item_match.group(1).strip()
        qty = int(item_match.group(2)) if item_match.group(2) else 1
        
        from core.entities.item.item import Item
        spawned = 0
        for _ in range(qty):
            new_item = Item.create_from_name(item_name)
            if new_item:
                if len(game.player.inventory) < game.player.base_inventory_slots:
                    game.player.inventory.append(new_item)
                    spawned += 1
                else:
                    break
        
        if spawned > 0:
            display_message(game, f"{tr('msg', 'Spawned')} {spawned}x '{new_item.name}' {tr('msg', 'into inventory.')}")
        else:
            display_message(game, f"{tr('msg', 'Could not spawn item')} '{item_name}'.")
        return True

    # --- CLOTH SPAWN (Uses raw_command) ---
    cloth_match = re.match(r'cloth\s+"([^"]+)"(?:\s+(\d+))?', raw_command, re.IGNORECASE)
    if cloth_match:
        cloth_name = cloth_match.group(1).strip()
        qty = int(cloth_match.group(2)) if cloth_match.group(2) else 1
        
        from core.entities.item.item import Item
        spawned = 0
        for _ in range(qty):
            new_cloth = Item.create_from_name(cloth_name)
            if new_cloth:
                if len(game.player.inventory) < game.player.base_inventory_slots:
                    game.player.inventory.append(new_cloth)
                    spawned += 1
                else:
                    break
        
        if spawned > 0:
            display_message(game, f"Spawned {spawned}x '{new_cloth.name}' into inventory.")
        else:
            display_message(game, f"Could not spawn cloth '{cloth_name}'.")
        return True
        
     # --- VEHICLE SPAWN (Uses raw_command) ---
    veh_match = re.match(r'vehicle\s+"([^"]+)"', raw_command, re.IGNORECASE)
    if veh_match:
        veh_name = veh_match.group(1).strip()

        if not VehicleData.VEHICLE_TEMPLATES:
            VehicleData.load_templates()

        veh_def = VehicleData.get_definition_by_name(veh_name)

        if veh_def and game.player:
            images = veh_def.get('images', {})
            facing = 'right'
            base_img = images.get(facing) or (next(iter(images.values())) if images else None)
            w = base_img.get_width() if base_img else TILE_SIZE * 2
            h = base_img.get_height() if base_img else TILE_SIZE * 2

            directions = [(1, 0), (-1, 0), (0, 1), (0, -1)]
            dx, dy = random.choice(directions)
            spawn_x = game.player.rect.centerx + (dx * TILE_SIZE * 2) - (w // 2)
            spawn_y = game.player.rect.centery + (dy * TILE_SIZE * 2) - (h // 2)

            # Avoid spawning inside walls/obstacles
            test_rect = pygame.Rect(spawn_x, spawn_y, w, h)
            if any(test_rect.colliderect(ob) for ob in game.obstacles):
                placed = False
                for r in range(1, 6):
                    for ox in (-r, 0, r):
                        for oy in (-r, 0, r):
                            cand_x = game.player.rect.centerx + (ox * TILE_SIZE) - (w // 2)
                            cand_y = game.player.rect.centery + (oy * TILE_SIZE) - (h // 2)
                            cand_rect = pygame.Rect(cand_x, cand_y, w, h)
                            if not any(cand_rect.colliderect(ob) for ob in game.obstacles):
                                spawn_x, spawn_y = cand_x, cand_y
                                placed = True
                                break
                        if placed:
                            break

            new_vehicle = Vehicle(
                name=veh_def['name'],
                x=spawn_x,
                y=spawn_y,
                width=w,
                height=h,
                image=images,
                stats=veh_def.get('stats', {}),
                capacity=veh_def.get('capacity', 20),
                loot_table=veh_def.get('loot_table', []),
                facing=facing
            )

            if not hasattr(game, 'vehicles'):
                game.vehicles = []
            if new_vehicle not in game.vehicles:
                game.vehicles.append(new_vehicle)

            if hasattr(game, 'map_manager') and hasattr(game.map_manager, 'vehicles'):
                if new_vehicle not in game.map_manager.vehicles:
                    game.map_manager.vehicles.append(new_vehicle)

            if new_vehicle not in game.containers:
                game.containers.append(new_vehicle)

            if new_vehicle.rect not in game.obstacles:
                game.obstacles.append(new_vehicle.rect)

            if hasattr(game, 'spatial_manager'):
                game.spatial_manager.rebuild_container_grid()

            display_message(game, f"Spawned vehicle '{veh_def['name']}' nearby.")
        else:
            display_message(game, f"{tr('msg', 'Could not find vehicle')} '{veh_name}'.")
        return True

    if command.startswith("radius"):
        sub = command.replace("radius", "").strip()
        if sub in ("all", ""):
            if getattr(game, 'debug_radius_mode', None) == 'all':
                game.debug_radius_mode = None
                display_message(game, "[Debug] Detection radius display: OFF")
            else:
                game.debug_radius_mode = 'all'
                display_message(game, "[Debug] Detection radius display: ALL (Zombies & Hostile NPCs)")
            return True
        elif sub in ("hostilenpc", "npc", "hostile"):
            if getattr(game, 'debug_radius_mode', None) == 'hostilenpc':
                game.debug_radius_mode = None
                display_message(game, "[Debug] Detection radius display: OFF")
            else:
                game.debug_radius_mode = 'hostilenpc'
                display_message(game, "[Debug] Detection radius display: Hostile NPCs only")
            return True
        elif sub in ("off", "none", "disable"):
            game.debug_radius_mode = None
            display_message(game, "[Debug] Detection radius display: OFF")
            return True
            
    return False

DEFAULT_MODAL_POSITIONS = {
    'gear': (GAME_WIDTH - GEAR_MODAL_WIDTH, 0),
    'inventory': (GAME_WIDTH - INVENTORY_MODAL_WIDTH, GEAR_MODAL_HEIGHT),
    'nearby': (GAME_WIDTH - NEARBY_MODAL_WIDTH, GEAR_MODAL_HEIGHT + INVENTORY_MODAL_HEIGHT),
    'messages': (0, GAME_HEIGHT - MESSAGES_MODAL_HEIGHT),
    'status': (0, 0),
    'slots': (MESSAGES_MODAL_WIDTH + STATUS_MODAL_WIDTH, GAME_HEIGHT - SLOTS_MODAL_HEIGHT),
    'container': (MESSAGES_MODAL_WIDTH + STATUS_MODAL_WIDTH, GAME_HEIGHT - SLOTS_MODAL_HEIGHT - CONTAINER_MODAL_HEIGHT),
    'text': (MESSAGES_MODAL_WIDTH, GAME_HEIGHT - SLOTS_MODAL_HEIGHT),
    'mobile': (MESSAGES_MODAL_WIDTH, GAME_HEIGHT - SLOTS_MODAL_HEIGHT),
    'vehicle': (MESSAGES_MODAL_WIDTH, GAME_HEIGHT - MESSAGES_MODAL_HEIGHT),
    'crafting': (STATUS_MODAL_WIDTH, 0),
    'help': (STATUS_MODAL_WIDTH, 0),
}

def reset_modal_positions(game):
    if hasattr(game, 'last_modal_positions'):
        game.last_modal_positions.update(DEFAULT_MODAL_POSITIONS)
    
    # Close main UI panels and reopen them at factory default positions
    MAIN_PANEL_TYPES = {'gear', 'inventory', 'nearby', 'messages', 'status', 'slots'}
    game.modals = [m for m in game.modals if m.get('type') not in MAIN_PANEL_TYPES]
    if hasattr(game, 'saved_modals'):
        game.saved_modals.clear()
    toggle_default_ui(game)

def toggle_default_ui(game):
    current_time = pygame.time.get_ticks()
    if current_time - getattr(game, '_last_ui_toggle_time', 0) < 250:
        return
    game._last_ui_toggle_time = current_time

    if hasattr(game, 'notifications'):
        game.notifications = [n for n in game.notifications if not n.get('persistent')]
        
    MAIN_PANEL_TYPES = {'gear', 'inventory', 'nearby', 'messages', 'status', 'slots'}
    HIDE_ON_TAB_TYPES = MAIN_PANEL_TYPES | {'big_map', 'crafting', 'help', 'mobile'}
    is_main_ui_open = any(m.get('type') in MAIN_PANEL_TYPES for m in getattr(game, 'modals', []))

    if is_main_ui_open:
        # Hide standard panels plus crafting, big_map, help, and mobile; keep Vehicle, NPC dialogs, etc. open
        for m in getattr(game, 'modals', []):
            m_type = m.get('type')
            if m_type in HIDE_ON_TAB_TYPES and 'rect' in m and hasattr(game, 'last_modal_positions'):
                game.last_modal_positions[m_type] = (m['rect'].x, m['rect'].y)
        game.modals = [m for m in game.modals if m.get('type') not in HIDE_ON_TAB_TYPES]
        pygame.key.set_repeat()
        if hasattr(game, 'saved_modals'):
            game.saved_modals.clear()
    else:
        # Check if a standalone container modal is open and dock it into Nearby
        open_container_modal = next((m for m in game.modals if m.get('type') == 'container'), None)
        container_to_dock = open_container_modal.get('item') if open_container_modal else None
        if container_to_dock and open_container_modal in game.modals:
            game.modals.remove(open_container_modal)

        # Open each default panel if it isn't already active (preserving current positions)
        if not any(m.get('type') == 'gear' for m in game.modals):
            toggle_gear_modal(game)
        if not any(m.get('type') == 'inventory' for m in game.modals):
            toggle_inventory_modal(game)
        if not any(m.get('type') == 'nearby' for m in game.modals):
            toggle_nearby_modal(game)
        if not any(m.get('type') == 'messages' for m in game.modals):
            toggle_messages_modal(game)
        if not any(m.get('type') == 'status' for m in game.modals):
            toggle_status_modal(game)
        if not any(m.get('type') == 'slots' for m in game.modals):
            toggle_slots_modal(game)

        # Place the previously opened container into Nearby
        if container_to_dock:
            nearby_modal = next((m for m in game.modals if m.get('type') == 'nearby'), None)
            if nearby_modal:
                nearby_modal['active_tab'] = getattr(container_to_dock, 'name', 'Ground')


def send_chat_message(game, text):
    """
    Submits a chat message. If connected to a LAN network and tuned to a radio frequency,
    it transmits across that frequency. Otherwise, it sends locally.
    """
    clean_text = text.strip()
    if not clean_text:
        return

    # Record into chat history
    if not hasattr(game, 'chat_history'):
        game.chat_history = []
    game.chat_history.append(clean_text)
    game.chat_history_index = len(game.chat_history)

    # Check for %rot command syntax
    if process_chat_command(game, clean_text):
        return

    net_mgr = getattr(game, 'network_manager', None)
    cur_freq = getattr(game, 'current_radio_freq', None)

    # When connected and tuned to a radio frequency, transmit over that frequency
    if net_mgr and getattr(net_mgr, 'is_connected', False) and cur_freq is not None:
        net_mgr.send_radio_message(cur_freq, clean_text)
        if getattr(game, 'player', None):
            game.player.chat_text = clean_text
            game.player.chat_timer = getattr(game.player, 'chat_duration', 300)
    else:
        # Local speech
        if getattr(game, 'player', None):
            game.player.chat_text = clean_text
            game.player.chat_timer = getattr(game.player, 'chat_duration', 300)
            display_message(game, f"[{game.player.name}]: {clean_text}")
        else:
            display_message(game, clean_text)

def handle_keyboard_events(game, event, action_triggered=None):
    
    # --- 1. KEYBOARD-ONLY UI & CHAT HANDLING (Strictly KEYDOWN) ---
    if event.type == pygame.KEYDOWN:

        # ---> FIX: Process active search input in Crafting modal FIRST before any shortcuts
        for modal in reversed(game.modals):
            if modal.get('type') == 'big_map' and modal.get('map_text_active', False):
                cur_text = modal.get('map_text_input', '')
                if event.key == pygame.K_BACKSPACE:
                    modal['map_text_input'] = cur_text[:-1]
                elif event.key in (pygame.K_RETURN, pygame.K_ESCAPE):
                    modal['map_text_active'] = False
                    pygame.key.set_repeat()
                elif len(cur_text) < 32 and getattr(event, 'unicode', '') and event.unicode.isprintable():
                    modal['map_text_input'] = cur_text + event.unicode
                return

            if modal.get('type') == 'write_text':
                if event.key == pygame.K_ESCAPE:
                    if modal in game.modals:
                        game.modals.remove(modal)
                    pygame.key.set_repeat()
                    return

                if modal.get('is_editing', False) and modal.get('input_active', False):
                    target_item = modal.get('item')
                    if not getattr(target_item, 'can_write', False):
                        return
                    max_len = getattr(target_item, 'text_length', 128) or 128
                    cur_text = modal.get('input_text', '')

                    if event.key == pygame.K_BACKSPACE:
                        modal['input_text'] = cur_text[:-1]
                        modal['_scroll_to_bottom'] = True
                    elif event.key == pygame.K_RETURN:
                        if len(cur_text) < max_len:
                            modal['input_text'] = cur_text + '\n'
                            modal['_scroll_to_bottom'] = True
                    elif len(cur_text) < max_len and getattr(event, 'unicode', '') and event.unicode.isprintable():
                        modal['input_text'] = cur_text + event.unicode
                        modal['_scroll_to_bottom'] = True
                    return

            if modal.get('type') == 'alias_prompt' and modal.get('input_active', True):
                cur_text = modal.get('input_text', '')
                if event.key == pygame.K_BACKSPACE:
                    modal['input_text'] = cur_text[:-1]
                elif event.key == pygame.K_RETURN:
                    cleaned = cur_text.strip()[:32]
                    target_item = modal.get('item')
                    if target_item:
                        target_item.alias = cleaned if cleaned else None
                        if cleaned:
                            display_message(game, f"{tr('msg', 'Alias added:')} {cleaned}")
                            if hasattr(game, 'sound_manager'):
                                game.sound_manager.play_sound(
                                    'write.ogg', subdir='ui', game=game,
                                    source_pos=None, base_volume=0.5, is_critical=True
                                )
                    if modal in game.modals:
                        game.modals.remove(modal)
                    pygame.key.set_repeat()
                elif event.key == pygame.K_ESCAPE:
                    if modal in game.modals:
                        game.modals.remove(modal)
                    pygame.key.set_repeat()
                elif len(cur_text) < 32 and getattr(event, 'unicode', '') and event.unicode.isprintable():
                    modal['input_text'] = cur_text + event.unicode
                return

            if modal.get('type') == 'crafting':
                inst = modal.get('instance')
                cooking_tab = getattr(inst, 'cooking_tab', None)
                seasoning_active = getattr(cooking_tab, 'seasoning_search_active', False)
                if inst and (getattr(inst, 'search_active', False) or modal.get('search_active', False) or seasoning_active):
                    if inst.handle_event(event):
                        return

            if modal.get('type') == 'mobile' and modal.get('active_tab') == 'LAN' and modal.get('lan_input_active'):
                if event.key == pygame.K_BACKSPACE:
                    modal['lan_input_text'] = modal.get('lan_input_text', '')[:-1]
                elif event.key in (pygame.K_RETURN, pygame.K_ESCAPE):
                    modal['lan_input_active'] = False
                    modal['lan_dropdown_open'] = False
                elif len(modal.get('lan_input_text', '')) < 26 and event.unicode.isprintable():
                    modal['lan_input_text'] = modal.get('lan_input_text', '') + event.unicode
                return

            # Search typing in Messages -> Debug dropdowns
            if modal.get('type') == 'messages' and modal.get('active_tab') == 'Debug':
                from core.ui.messages_debug_tab import handle_messages_debug_key
                if handle_messages_debug_key(game, modal, event):
                    return
        
        # When typing in chat, all other shortcuts are completely disabled
        if getattr(game, 'chat_active', False):
            if event.key == pygame.K_RETURN:
                if getattr(game, 'chat_input_text', '').strip():
                    send_chat_message(game, game.chat_input_text)
                
                game.chat_input_text = ""
                game.chat_active = False
                return

            elif event.key == pygame.K_BACKSPACE:
                if len(getattr(game, 'chat_input_text', '')) > 0:
                    game.chat_input_text = game.chat_input_text[:-1]
            
            elif event.key == pygame.K_ESCAPE:
                game.chat_active = False
                
            elif event.key == pygame.K_UP:
                if hasattr(game, 'chat_history') and game.chat_history:
                    if not hasattr(game, 'chat_history_index'):
                        game.chat_history_index = len(game.chat_history)
                    game.chat_history_index = max(0, game.chat_history_index - 1)
                    game.chat_input_text = game.chat_history[game.chat_history_index]
                    
            elif event.key == pygame.K_DOWN:
                if hasattr(game, 'chat_history') and game.chat_history:
                    if not hasattr(game, 'chat_history_index'):
                        game.chat_history_index = len(game.chat_history)
                    game.chat_history_index = min(len(game.chat_history), game.chat_history_index + 1)
                    if game.chat_history_index < len(game.chat_history):
                        game.chat_input_text = game.chat_history[game.chat_history_index]
                    else:
                        game.chat_input_text = ""
            else:
                if len(getattr(game, 'chat_input_text', '')) < 50 and getattr(event, 'unicode', ''):
                    game.chat_input_text += event.unicode
            return 

        # --- STOP IN-PROGRESS ACTION ON SPACE ---
        if getattr(game, 'player', None) and game.player.action_timer > 0:
            if event.key == pygame.K_SPACE:
                game.player.cancel_action()
                return

        # Chat activation via 'T' key (only triggers when not typing in an active text input)
        if event.key == pygame.K_t:
            game.chat_active = True
            if not any(m['type'] == 'messages' for m in game.modals):
                toggle_messages_modal(game)
            return
            
        # System & Modal Function Keys
        if event.key == pygame.K_F1:
            toggle_help_modal(game)
            return

        if event.key == pygame.K_ESCAPE:
            if getattr(game, 'item_to_place', None) or getattr(game, 'item_to_destroy', None) or getattr(game, 'item_to_pickup', None) or getattr(game, 'item_to_plant', None) or getattr(game, 'item_to_create_soil', None):
                game.item_to_place = None
                game.item_to_destroy = None
                game.item_to_pickup = None
                game.item_to_plant = None
                game.item_to_create_soil = None
                return
            if getattr(game, 'context_menu', {}).get('active', False):
                game.context_menu['active'] = False
                return
            toggle_pause(game)
            return

        if event.key == pygame.K_F2:
            toggle_pause(game)
            return

        if event.key == pygame.K_F3:
            game.show_hud_menus = not getattr(game, 'show_hud_menus', False)
            return
        
        if event.key == pygame.K_F4:
            reset_modal_positions(game)
            return

        if event.key == pygame.K_F5:
            toggle_status_modal(game)
            return

        if event.key == pygame.K_F6:
            toggle_inventory_modal(game)
            return

        if event.key == pygame.K_F7:
            toggle_gear_modal(game)
            return

        if event.key == pygame.K_F8:
            toggle_nearby_modal(game)
            return

        if event.key == pygame.K_F9:
            toggle_slots_modal(game)
            return

        if event.key == pygame.K_F10:
            toggle_messages_modal(game)
            return

        if event.key == pygame.K_TAB:
            if getattr(game, 'item_to_destroy', None) or getattr(game, 'item_to_pickup', None):
                is_destroy = getattr(game, 'item_to_destroy', None) is not None
                mode_dict = game.item_to_destroy if is_destroy else game.item_to_pickup
                cur_layer = mode_dict.get('target_layer', 'map')
                cycle = ['ground', 'map', 'roof'] if is_destroy else ['map', 'roof']
                next_layer = cycle[(cycle.index(cur_layer) + 1) % len(cycle)] if cur_layer in cycle else ('map' if not is_destroy else 'ground')
                mode_dict['target_layer'] = next_layer
                layer_lbl = {'roof': 'Roof [R]', 'map': 'Map [M]', 'ground': 'Ground [G]'}.get(next_layer, next_layer.capitalize())
                mode_name = tr('ui', 'Destroy') if is_destroy else tr('ui', 'Pickup')
                display_message(game, f"{mode_name} {tr('ui', 'layer:')} {layer_lbl}")
                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_ui_hover()
                return

            toggle_default_ui(game)
            return

        if game.modals and not getattr(game, 'hide_modals', False):
            top_modal = game.modals[-1]
            if 'instance' in top_modal and hasattr(top_modal['instance'], 'handle_event'):
                if top_modal['instance'].handle_event(event):
                    return

        if event.key == pygame.K_F11:
            pygame.display.toggle_fullscreen()
            return


        # Hardcoded Hotbar & Zoom bindings
        if game.game_state == 'PLAYING' and getattr(game, 'player', None):
            belt_len = len(game.player.belt)
            slot_index = None

            # Keys 1 through 9
            if pygame.K_1 <= event.key <= pygame.K_9:
                idx = event.key - pygame.K_1
                if idx < belt_len:
                    slot_index = idx
            # Key 0 for slot 10
            elif event.key == pygame.K_0 and belt_len >= 10:
                slot_index = 9

            if slot_index is not None:
                item = game.player.belt[slot_index]
                if item:
                    if item.item_type.startswith('consumable'):
                        game.player.consume_item(item, 'belt', slot_index, game=game)
                    elif item.item_type in ['weapon_melee', 'weapon_ranged', 'weapon_throw', 'tool']:
                        if game.player.active_weapon == item:
                            game.player.active_weapon = None
                            print(f"Unequipped {tr('item', item.name)}.")
                        else:
                            game.player.active_weapon = item
                            print(f"Equipped {tr('item', item.name)}.")
                else:
                    game.player.active_weapon = None
                    print(f"Belt slot {slot_index + 1} is empty. Unequipped.")

            zoom_step = 0.1
            if event.key == pygame.K_EQUALS or event.key == pygame.K_PLUS: 
                game.zoom_level += zoom_step
                game.zoom_level = min(game.zoom_level, NEAR_ZOOM) 
            elif event.key == pygame.K_MINUS: 
                game.zoom_level -= zoom_step
                game.zoom_level = max(FAR_ZOOM, game.zoom_level)

    # --- 2. UNIFIED GAMEPLAY ACTIONS (Any Input Device) ---
    if action_triggered and game.game_state == 'PLAYING' and not getattr(game, 'chat_active', False):
        
        if action_triggered == 'chat':
            game.chat_active = True
            if not any(m['type'] == 'messages' for m in game.modals):
                toggle_messages_modal(game)
            return
        elif action_triggered == 'help': toggle_help_modal(game)
        elif action_triggered == 'pause': toggle_pause(game)
        elif action_triggered == 'toggle_menu': game.show_hud_menus = not getattr(game, 'show_hud_menus', False)
        elif action_triggered == 'reset_modals': reset_modal_positions(game)
        elif action_triggered == 'toggle_status': toggle_status_modal(game)
        elif action_triggered == 'toggle_inventory': toggle_inventory_modal(game)
        elif action_triggered == 'toggle_gear': toggle_gear_modal(game)
        elif action_triggered == 'toggle_nearby': toggle_nearby_modal(game)
        elif action_triggered == 'toggle_slots': toggle_slots_modal(game)
        elif action_triggered == 'toggle_modals':
            if getattr(game, 'item_to_destroy', None) or getattr(game, 'item_to_pickup', None):
                is_destroy = getattr(game, 'item_to_destroy', None) is not None
                mode_dict = game.item_to_destroy if is_destroy else game.item_to_pickup
                cur_layer = mode_dict.get('target_layer', 'map')
                cycle = ['ground', 'map', 'roof'] if is_destroy else ['map', 'roof']
                next_layer = cycle[(cycle.index(cur_layer) + 1) % len(cycle)] if cur_layer in cycle else ('map' if not is_destroy else 'ground')
                mode_dict['target_layer'] = next_layer
                layer_lbl = {'roof': 'Roof [R]', 'map': 'Map [M]', 'ground': 'Ground [G]'}.get(next_layer, next_layer.capitalize())
                mode_name = tr('ui', 'Destroy') if is_destroy else tr('ui', 'Pickup')
                display_message(game, f"{mode_name} {tr('ui', 'layer:')} {layer_lbl}")
                if hasattr(game, 'sound_manager'):
                    game.sound_manager.play_ui_hover()
                return
            toggle_default_ui(game)
        elif action_triggered == 'toggle_messages':
            # Only F10 / action toggles messages; never let 'M' trigger it
            if not (event.type == pygame.KEYDOWN and event.key == pygame.K_m):
                toggle_messages_modal(game)
        elif action_triggered == 'toggle_crafting': toggle_crafting_modal(game)
        elif action_triggered == 'reload':
            if game.player:
                game.player.reload_active_weapon(game=game)
                
        elif action_triggered == 'vehicle_engine':
            vehicle_found = find_closest_vehicle(game)
            for modal in game.modals:
                if modal['type'] == 'vehicle':
                    vehicle_found = modal['vehicle']
                    break
            if vehicle_found:
                vehicle_found.toggle_engine()
            else:
                print("No vehicle nearby.")
                
        elif action_triggered == 'shout':
            if getattr(game, 'player', None) and not getattr(game.player, 'is_dead', False):
                now_ms = pygame.time.get_ticks()
                if now_ms - getattr(game, '_last_shout_time', 0) >= 800:
                    game._last_shout_time = now_ms
                    veh = getattr(game.player, 'vehicle', None)
                    if veh is not None:
                        if hasattr(veh, 'honk'):
                            veh.honk(game=game)
                    else:
                        if hasattr(game, 'sound_manager'):
                            game.sound_manager.play_sound(
                                'shout.ogg',
                                subdir='player',
                                game=game,
                                source_pos=game.player.rect.center,
                                base_volume=0.7,
                                is_critical=True
                            )
                        if hasattr(game, 'emit_noise'):
                            game.emit_noise(game.player.rect.center, radius=TILE_SIZE * 20, source_type="shout")
                        display_message(game, f"{game.player.name} {tr('msg', 'shouted!')}")

        elif action_triggered == 'action_shove':
            if game.player and game.player.action_timer > 0:
                game.player.cancel_action()
                return

            if getattr(game.player, 'vehicle', None):
                game.player.vehicle.brake(brake_force=0.6, game=game)
            
            elif game.player and game.player.stamina > 0 and not getattr(game.player, 'is_reloading', False):
                shove_range = TILE_SIZE * 1.5
                closest_enemy = None
                min_dist = shove_range

                curr_layer = getattr(game, 'current_layer_index', 1)
                potential_targets = [
                    z for z in getattr(game, 'active_zombies', game.zombies)
                    if not getattr(z, 'is_dead', False) and getattr(z, 'layer', 1) == curr_layer
                ] + [
                    n for n in getattr(game, 'active_npcs', getattr(game, 'npcs', []))
                    if not getattr(n, 'is_dead', False) and not getattr(n, 'is_friendly', True) and getattr(n, 'layer', 1) == curr_layer
                ]

                for enemy in potential_targets:
                    dist = math.hypot(enemy.rect.centerx - game.player.rect.centerx, enemy.rect.centery - game.player.rect.centery)
                    if dist <= min_dist:
                        min_dist = dist
                        closest_enemy = enemy

                if closest_enemy:
                    dx_kb = closest_enemy.rect.centerx - game.player.rect.centerx
                    dy_kb = closest_enemy.rect.centery - game.player.rect.centery
                    kb_angle = math.atan2(dy_kb, dx_kb)

                    force = 10
                    closest_enemy.knockback_velocity = [math.cos(kb_angle) * force, math.sin(kb_angle) * force]
                    closest_enemy.knockback_timer = 300

                    game.player.stamina = max(0.0, game.player.stamina - 2.0)
                    game.player.melee_swing_timer = 10
                    game.player.melee_swing_angle = kb_angle

                    print("You pushed the enemy!")
                    display_message(game, f"{tr('msg', 'You pushed an enemy away!')}")

        elif action_triggered == 'interact':
            # 1. Chunk boundary manual transition via 'E'
            chunk_trans = get_available_chunk_transition(game)
            if chunk_trans:
                perform_chunk_transition(game, *chunk_trans)
                return

            # 2. Stairs manual transition: triggers when player touches or stands on the stair tile
            p_gx = int(game.player.rect.centerx // TILE_SIZE)
            p_gy = int(game.player.rect.centery // TILE_SIZE)
            stair_tile = game.map_manager.get_tile_at(p_gx, p_gy)
            
            if not (stair_tile and stair_tile.get('is_stair')):
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        cand = game.map_manager.get_tile_at(p_gx + dx, p_gy + dy)
                        if cand and cand.get('is_stair'):
                            tile_r = pygame.Rect((p_gx + dx) * TILE_SIZE, (p_gy + dy) * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                            if game.player.rect.colliderect(tile_r):
                                stair_tile = cand
                                break
                    if stair_tile and stair_tile.get('is_stair'):
                        break

            if stair_tile and stair_tile.get('is_stair'):
                
                if getattr(game.player, 'vehicle', None):
                    display_message(tr('msg', "Exit the vehicle to use the stair"))
                    return

                target_layer = stair_tile.get('target_layer')
                if target_layer and target_layer != game.current_layer_index:
                    if game.player.layer_switch_cooldown <= 0:
                        if set_active_layer(game, target_layer):
                            game.player.layer_switch_cooldown = 45
                    return

            # 3. Vehicle exit
            if getattr(game.player, 'vehicle', None):
                game.player.exit_vehicle(game)
                return

            # 4. Standard interactables (NPCs, containers, vehicle entry, doors, boats)
            target = get_targeted_interactable(game)
            if target and target.get('type') == 'maptile_teleport' and getattr(game.player, 'vehicle', None):
                display_message(tr('msg', "Exit the vehicle to use the boat"))
                return

            # 3. Vehicle exit
            if getattr(game.player, 'vehicle', None):
                game.player.exit_vehicle(game)
                return
                
            if target:
                if target['type'] == 'npc':
                    found_npc = target['entity']
                    if not any(m['type'] == 'npc_dialog' for m in game.modals):
                        pos_x = STATUS_MODAL_WIDTH
                        pos_y = 0
                        game.modals.append({
                            'id': str(uuid.uuid4()),
                            'type': 'npc_dialog',
                            'npc': found_npc,
                            'dialogs': found_npc.get_dialog_options(), 
                            'active_dialog_index': -1,                 
                            'position': (pos_x, pos_y),
                            'rect': pygame.Rect(pos_x, pos_y, NPC_DIALOG_MODAL_WIDTH, NPC_DIALOG_MODAL_HEIGHT),
                            'is_dragging': False,
                            'drag_offset': (0, 0)
                        })
                elif target['type'] == 'vehicle':
                    found_vehicle = target['entity']
                    game.player.enter_vehicle(found_vehicle, game)
                    if not any(m['type'] == 'vehicle' for m in game.modals):
                        default_pos = (GAME_WIDTH // 2 - 200, GAME_HEIGHT // 2 + 120)
                        pos = getattr(game, 'last_modal_positions', {}).get('vehicle', default_pos)
                        new_modal = {
                            'id': str(uuid.uuid4()),
                            'type': 'vehicle',
                            'vehicle': found_vehicle,
                            'position': pos,
                            'rect': pygame.Rect(pos[0], pos[1], VEHICLE_MODAL_WIDTH, VEHICLE_MODAL_HEIGHT),
                            'is_dragging': False, 
                            'drag_offset': (0, 0), 
                            'active_tab': 'Info'
                        }
                        game.modals.append(new_modal)
                elif target['type'] == 'tile':
                    tx, ty = target['entity']
                    tile = game.map_manager.get_tile_at(tx, ty)
                    if tile and tile.get('is_statable') and tile.get('type') == 'maptile':
                        game.map_manager.toggle_door_state(tx, ty)
                elif target['type'] == 'maptile_teleport':
                    tx, ty = target['entity']
                    zoom = getattr(game, 'zoom_level', 1.0)
                    screen_x = int(((tx * TILE_SIZE + TILE_SIZE/2 + game.offset_x) * zoom) + GAME_OFFSET_X + game.viewport_left_offset)
                    screen_y = int(((ty * TILE_SIZE + TILE_SIZE/2 + game.offset_y) * zoom))
                    from core.events.mouse_context import handle_right_click
                    handle_right_click(game, (screen_x, screen_y))
                elif target['type'] == 'container':
                    found_container = target['entity']
                    is_closed_target = (
                        (
                            getattr(found_container, 'item_type', '') == 'maptile_container'
                            or getattr(found_container, 'is_corpse', False)
                            or type(found_container).__name__ == 'Corpse'
                        )
                        and not getattr(found_container, 'is_opened', False)
                    )
                    def open_and_show_modal():
                        if hasattr(found_container, 'open'):
                            found_container.open(game)
                        else:
                            found_container.is_opened = True
                        
                        if getattr(found_container, 'is_player_corpse', False) and hasattr(game, 'claim_player_corpse_marker'):
                            game.claim_player_corpse_marker(found_container)

                        nearby_modal = next((m for m in game.modals if m['type'] == 'nearby'), None)
                        if nearby_modal:
                            nearby_modal['pending_focus_container'] = found_container
                            nearby_modal['active_tab'] = "Corpse" if type(found_container).__name__ == 'Corpse' else found_container.name
                            game.modals.remove(nearby_modal)
                            game.modals.append(nearby_modal)
                        else:
                            modal_exists = any(m['type'] == 'container' and m.get('item') == found_container for m in game.modals)
                            if not modal_exists:
                                # When modals are hidden, center the container so it does not snap to the right dock
                                target_pos = (
                                    GAME_WIDTH - CONTAINER_MODAL_WIDTH - 5,
                                    GAME_HEIGHT - CONTAINER_MODAL_HEIGHT - 5
                                )
                                new_modal = {
                                    'id': uuid.uuid4(),
                                    'type': 'container',
                                    'item': found_container,
                                    'position': target_pos,
                                    'rect': pygame.Rect(target_pos[0], target_pos[1], CONTAINER_MODAL_WIDTH, CONTAINER_MODAL_HEIGHT),
                                    'is_dragging': False,
                                    'drag_offset': (0, 0)
                                }
                                game.modals.append(new_modal)

                    if is_closed_target:
                        if getattr(core.data.config, 'ALL_VISIBLE', False) or has_app(game, 'open_container_instant'):
                            open_and_show_modal()
                        else:
                            from core.entities.item.item_helpers import get_open_container_time
                            open_time = get_open_container_time(game.player)
                            found_container.is_opening = True
                            def cancel_open():
                                found_container.is_opening = False
                            game.player.start_action(f"{game.player.name} {tr('ui', 'Opening')}", open_time, open_and_show_modal, xp_reward=1.5, cancel_on_move=True, on_cancel=cancel_open)
                    else:
                        open_and_show_modal()