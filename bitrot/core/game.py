import pygame
import os
import math
import random
import core.data.config
from core.data.config import *
from core.ui.assets import load_assets
from core.map.tile_manager import TileManager
from core.map.map_manager import MapManager
from core.sound_manager import SoundManager
from core.messages import init_messages
from core.logger import GameLogger
from core.systems.quadtree import Quadtree
from core.systems.save_manager import save_game, flush_pending_save
from core.systems.load_manager import load_game, start_new_game, load_map, respawn_player_in_world
from core.systems.utils import (
    capture_pause_screen, get_scaled_mouse_pos, find_interactable_tile, 
    find_nearby_containers, screen_to_world, get_player_facing_tile
)
from core.data.localization import load_language
from core.map.world_time import WorldTime
from core.events.joystick import JoystickHandler
from core.ui.helpers.player_setup import run_player_setup

# The newly refactored systems
from core.systems.spatial_manager import SpatialManager
from core.systems.discord_manager import DiscordManager
from core.states.splash import run_splash
from core.states.menu import run_menu
from core.states.load_game_menu import run_load_game_menu
from core.states.loading import run_loading
from core.states.playing import run_playing
from core.states.paused import run_paused
from core.states.game_over import run_game_over
from core.states.chunk_loading import run_chunk_loading
from core.systems.network_manager import NetworkManager
from pygame._sdl2 import Window

class Game:
    def __init__(self, debug_config=None):
        os.environ['SDL_RENDER_SCALE_QUALITY'] = '0'
        pygame.mixer.pre_init(22050, -16, 2, 512)
        pygame.init()

        if WINDOW_MODE.lower() == "fullscreen":
            display_flags = pygame.SCALED | pygame.DOUBLEBUF | pygame.FULLSCREEN
            self.game_screen = pygame.display.set_mode((GAME_WIDTH, GAME_HEIGHT), display_flags)
            self.display_screen = self.game_screen
        else:
            display_flags = pygame.DOUBLEBUF | pygame.RESIZABLE
            self.display_screen = pygame.display.set_mode((GAME_WIDTH, GAME_HEIGHT), display_flags)
            self.game_screen = pygame.Surface((GAME_WIDTH, GAME_HEIGHT)).convert()

        pygame.display.set_caption("Bit Rot - v." + GAME_VERSION)
        icon_image = pygame.image.load(os.path.join(BASE_DIR, "data.rot", "icons", "favicon.png")).convert_alpha()
        pygame.display.set_icon(icon_image)

        if WINDOW_MODE.lower() != "fullscreen":
            try:
                Window.from_display_module().maximize()
                pygame.event.pump()
            except Exception as e:
                print(f"Could not maximize window: {e}")

        self.logger = GameLogger()
        self.logger.info("Bit Rot - Developed by Gustavo Kuklinski")
        self.logger.info("Initializing Rot Engine...")
        
        self.joystick_handler = JoystickHandler(logger=self.logger)
        self.logger.info("PC detected: Hardware Joystick enabled.")

        try:
            cursor_surface = pygame.image.load(SPRITE_PATH + 'ui/cursor.png').convert_alpha()
            custom_cursor = pygame.cursors.Cursor((0, 0), cursor_surface)
            pygame.mouse.set_cursor(custom_cursor)
        except Exception as e:
            print(f"Could not load custom cursor: {e}")

        init_messages(self)
        load_language(core.data.config.GAME_LANGUAGE)

        self.clock = pygame.time.Clock()
        self.dt_ms = 16 
        self.dt_mult = 1.0
        self.zoom_level = getattr(core.data.config, 'START_ZOOM', 1.0)
        self.assets = load_assets()

        self.game_state = 'SPLASH'
        self.running = True
        
        self.CHUNK_SIZE = CHUNK_SIZE if 'CHUNK_SIZE' in globals() else 128

        self.map_manager = MapManager(self)
        self.tile_manager = TileManager()
        
        c_size = getattr(core.data.config, 'CHUNK_SIZE', 128)
        m_chunks = getattr(core.data.config, 'MAP_CHUNKS', 3) 
        t_size = getattr(core.data.config, 'TILE_SIZE', 16)
        
        total_world_size = m_chunks * c_size * t_size
        self.quadtree = Quadtree(pygame.Rect(0, 0, total_world_size, total_world_size))

        self.player = None
        self.zombies = []
        self.items_on_ground = []

        self.active_zombies = []
        self.active_npcs = []
        self.visible_items = []
        self.visible_containers = []

        self.zombie_grid = {}
        self.item_grid = {}
        self.container_grid = {}
        
        self.GRID_CELL_SIZE = max(512, min(2048, c_size * t_size * 3))
        self.last_zombie_grid_positions = {}  
        self.last_item_grid_positions = {}
        self.last_container_grid_positions = {}
        self.GRID_REBUILD_THRESHOLD = self.GRID_CELL_SIZE // 4  

        # Initializes the spatial logic that used to live in here
        self.spatial_manager = SpatialManager(self)
        self.discord_rpc = DiscordManager()
        self.frame_count = 0
        self.npcs = pygame.sprite.Group()
        self.npc_spawn_timer = 0 

        self.projectiles = []
        self.obstacles = []
        self.renderable_tiles = []
        self.containers = []
        self.corpses = []
        self.splashes = []
        self.blood_stains = []
        self.ground_trails = [] 
        self.rain_particles = []
        self.map_lights = [] 
        self.all_light_layers = {} 
        self.light_data = []
        self.zombies_killed = 0

        self.modals = []
        self.saved_modals = [] 

        right_panel_x = GAME_WIDTH - 256
        messages_panel_y = GAME_HEIGHT - 256
        
        self.last_modal_positions = {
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
        if UI_SHOW_TUTORIAL_DEFAULT:
            help_pos = self.last_modal_positions['help']
            self.modals.append({
                'type': 'help',
                'rect': pygame.Rect(help_pos[0], help_pos[1], HELP_MODAL_WIDTH, HELP_MODAL_HEIGHT)
            })

        self.modals.append({
            'type': 'belt',
            'rect': pygame.Rect(GAME_WIDTH // 2 - 150, GAME_HEIGHT - 60, 300, 60),
            'id': 'belt_hud' 
        })

        self.context_menu = {
            'active': False,
            'item': None,
            'source': None,
            'index': -1,
            'options': [],
            'rects': [],
            'position': (0, 0)
        }

        self.is_dragging = False
        self.dragged_item = None
        self.drag_origin = None
        self.drag_offset = (0, 0)
        self.drag_candidate = None
        self.drag_start_pos = (0, 0)
        self.DRAG_THRESHOLD = 5

        self.pause_button_rect = None
        self.status_button_rect = None
        self.inventory_button_rect = None
        self.nearby_button_rect = None
        self.messages_button_rect = None
        self.crafting_button_rect = None
        self.slots_button_rect = None
        self.help_button_rect = None
        self.gear_button_rect = None
        self.camera = None
        self.map_states = {}
        self.layer_items = {}
        self.layer_zombies = {}
        self.player_name = ""
        self.name_input_active = False

        self.hovered_item = None
        self.hovered_container = None
        self.hovered_npc = None
        self.hovered_interactable_tile_rect = None

        self.current_layer_index = 1
        self.all_map_layers = {} 
        self.all_ground_layers = {}
        self.all_spawn_layers = {}
        self.all_roof_layers = {}
        self.layer_spawn_triggers = {} 
        self.triggered_spawns = set()
        
        self.current_zombie_spawns = []
        self.roof_data = []
        self.roof_tiles = []
        self.npc_spawn_points = [] 
        self.spawn_point_grid = {}
        self.animal_spawn_point_grid = {}
        self.SPAWN_GRID_SIZE = 512

        self.player_setup_state = {}
        self.load_game_state = {} 

        self.player_view_radius = BASE_PLAYER_VIEW_RADIUS
        self.sound_manager = SoundManager()
        
        #if core.data.config.UI_BACKGROUND_MUSIC:
        #    self.sound_manager.play_music('data.rot/lib/sfx/ui/music.ogg', volume=core.data.config.VOLUME_MUSIC)

        self.world_min_x = 0
        self.world_min_y = 0
        self.is_giant_map = False
        self.paused_surface = None
        self.current_save_folder_name = None
        self.game_mode = None

        self.is_aiming = False
        self.camera_pan_x = 0
        self.camera_pan_y = 0

        self.message_logs = {
            'All': [],
            'Radio': [],
            'Chat': [],
            'Player': [],
            'Zombie': []
        }
        self.message_log = self.message_logs['All']

        self.chat_active = False
        self.chat_input_text = ""

        self.loading_data = None
        self.loading_done = False
        self.loading_saved_game_folder = None
        
        self.world_time = WorldTime(self)

        self.viewport_left_offset = 0
        self.dynamic_w = GAME_WIDTH
        self.dynamic_h = GAME_HEIGHT

        self.network_manager = NetworkManager(self)

        self.quest_markers = []
        self.processed_quest_marker_ids = set()

        self.player_corpse_markers = []

        if debug_config and debug_config.get('debug'):
            from core.systems.load_manager import prepare_debug_game
            prepare_debug_game(self, debug_config)

    def respawn_player_in_world(self, player_data, save_folder_name):
        return respawn_player_in_world(self, player_data, save_folder_name)

    def _get_present_metrics(self):
        display_surf = pygame.display.get_surface() or getattr(self, 'display_screen', None)
        if not display_surf or self.game_screen is display_surf:
            return 1.0, 0, 0, GAME_WIDTH, GAME_HEIGHT
        win_w, win_h = display_surf.get_size()
        if win_w <= 0 or win_h <= 0:
            return 1.0, 0, 0, GAME_WIDTH, GAME_HEIGHT
        scale = min(win_w / GAME_WIDTH, win_h / GAME_HEIGHT)
        if scale <= 0:
            return 1.0, 0, 0, GAME_WIDTH, GAME_HEIGHT
        scaled_w = max(1, int(GAME_WIDTH * scale))
        scaled_h = max(1, int(GAME_HEIGHT * scale))
        blit_x = (win_w - scaled_w) // 2
        blit_y = (win_h - scaled_h) // 2
        return scale, blit_x, blit_y, scaled_w, scaled_h

    def get_events(self):
        events = pygame.event.get()
        display_surf = pygame.display.get_surface() or getattr(self, 'display_screen', None)
        if not display_surf or self.game_screen is display_surf:
            return events

        scale, blit_x, blit_y, _, _ = self._get_present_metrics()
        if scale == 1.0 and blit_x == 0 and blit_y == 0:
            return events

        scaled_events = []
        for ev in events:
            if ev.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEWHEEL) and not getattr(ev, 'from_joystick', False):
                ev_dict = dict(ev.__dict__)
                if 'pos' in ev_dict:
                    px, py = ev_dict['pos']
                    ev_dict['pos'] = (int((px - blit_x) / scale), int((py - blit_y) / scale))
                if 'rel' in ev_dict:
                    rx, ry = ev_dict['rel']
                    ev_dict['rel'] = (int(rx / scale), int(ry / scale))
                scaled_events.append(pygame.event.Event(ev.type, ev_dict))
            else:
                scaled_events.append(ev)
        return scaled_events

    def save_game(self):
        return save_game(self)

    def load_game(self, save_folder_name):
        return load_game(self, save_folder_name)

    def start_new_game(self, player_data, save_dir_name=None):
        return start_new_game(self, player_data, save_dir_name)

    def load_map(self, map_filename):
        flush_pending_save()
        result = load_map(self, map_filename)
        if self.map_manager:
            self.map_manager.clear_cache()
            if hasattr(self, 'map_width_pixels') and hasattr(self, 'map_height_pixels'):
                self.quadtree = Quadtree(pygame.Rect(0, 0, self.map_width_pixels, self.map_height_pixels))
        
        self.zombie_grid = {}
        self.item_grid = {}
        self.container_grid = {}
        self.spatial_manager.rebuild_zombie_grid()
        self.spatial_manager.rebuild_item_grid()
        self.spatial_manager.rebuild_container_grid()

        self.cached_obstacle_grid = {}
        self.cached_obstacle_count = -1

        self.sync_quest_containers_for_current_map()

        return result

    def get_quest_item_name(self, quest_id):
        if not quest_id:
            return None
        from core.entities.item.item_data import ITEM_TEMPLATES
        if hasattr(self, 'player') and hasattr(self.player, 'quest_assignments'):
            info = self.player.quest_assignments.get(quest_id, {})
            req = info.get('req_item') or info.get('item')
            if req and req in ITEM_TEMPLATES:
                return req

        from core.entities.npc.npc_dialog import NPCDialog
        if getattr(NPCDialog, 'NPC_DIALOGS', None) and quest_id in NPCDialog.NPC_DIALOGS:
            for opt in NPCDialog.NPC_DIALOGS[quest_id]:
                raw = opt.get('rqst_item') or opt.get('take_item') or opt.get('req_item')
                if raw:
                    clean = str(raw).replace('[', '').replace(']', '').split(',')[0].split(':')[0].strip()
                    if clean in ITEM_TEMPLATES:
                        return clean

        clean_title = quest_id[6:].strip() if str(quest_id).startswith("Quest:") else (
            quest_id[11:].strip() if str(quest_id).startswith("Unexpected:") else quest_id
        )
        if clean_title in ITEM_TEMPLATES:
            return clean_title

        low_title = clean_title.lower()
        for t_name in ITEM_TEMPLATES:
            if t_name.lower() == low_title:
                return t_name
        return None

    def update_quest_markers(self):
        if not getattr(self, 'player', None):
            return
        if not hasattr(self, 'quest_markers'):
            self.quest_markers = []
        if not hasattr(self, 'processed_quest_marker_ids'):
            self.processed_quest_marker_ids = set()

        completed = set(getattr(self.player, 'completed_quests', []))
        active = set(getattr(self.player, 'quests', []))

        for m in list(self.quest_markers):
            qid = m.get('quest_id')
            if qid in completed or (qid and str(qid).startswith("Quest:") and qid[6:].strip() in completed):
                self.quest_markers.remove(m)

        for qid in active:
            if qid in completed or qid in self.processed_quest_marker_ids:
                continue
            self.processed_quest_marker_ids.add(qid)
            item_name = self.get_quest_item_name(qid)
            if item_name:
                self.spawn_quest_item_containers(qid, item_name)

    def spawn_quest_item_containers(self, quest_id, item_name):
        from core.entities.item.item_data import ITEM_TEMPLATES, load_item_templates_data
        if not ITEM_TEMPLATES:
            load_item_templates_data()
        tmpl = ITEM_TEMPLATES.get(item_name)
        if not tmpl:
            return

        raw_maptiles = tmpl.get('spawn_maptile', [])
        raw_layers = tmpl.get('spawn_layer', [])
        if not raw_maptiles or not raw_layers:
            return

        if isinstance(raw_maptiles, str):
            raw_maptiles = [s.strip() for s in raw_maptiles.replace('[', '').replace(']', '').split(',') if s.strip()]
        target_maptiles = {str(m).strip().lower() for m in raw_maptiles if str(m).strip()}

        target_layers = set()
        if isinstance(raw_layers, (int, str)):
            raw_layers = [raw_layers]
        for l in raw_layers:
            try:
                target_layers.add(int(str(l).upper().replace('L', '').strip()))
            except (ValueError, TypeError):
                pass

        if not target_maptiles or not target_layers:
            return

        amount_global = int(tmpl.get('spawn_amount_global', 1) or 1)

        if not hasattr(self.map_manager, 'map_files') or not self.map_manager.map_files:
            self.map_manager.refresh_maps()

        candidates = []
        fallback_candidates = []
        from core.map.map_loader import load_map_from_file

        for filename, minfo in self.map_manager.map_files.items():
            l_num = minfo.get('layer', 1)
            if l_num not in target_layers:
                continue
            gx = minfo.get('gx', 0)
            gy = minfo.get('gy', 0)

            cur_l = getattr(self, 'current_layer_index', 1)
            cur_map = getattr(self.map_manager, 'current_map_filename', '')
            if filename == cur_map and l_num == cur_l and getattr(self, 'map_data', None):
                grid = self.map_data
            else:
                fpath = os.path.join(self.map_manager.map_folder, filename)
                grid = load_map_from_file(fpath)

            if not grid:
                continue

            for ty in range(len(grid)):
                for tx in range(len(grid[ty])):
                    cell = str(grid[ty][tx]).strip()
                    if not cell or cell == ' ':
                        continue

                    t_def = self.tile_manager.definitions.get(cell) if hasattr(self, 'tile_manager') else None
                    t_name = str(t_def.get('name', '')).strip().lower() if t_def else ''
                    t_type = str(t_def.get('type', '')).strip().lower() if t_def else ''

                    cell_low = cell.lower()
                    matches = (cell_low in target_maptiles or t_name in target_maptiles or any(target in cell_low or target in t_name for target in target_maptiles))
                    is_container = (t_type == 'maptile_container') or (t_def and t_def.get('type') == 'maptile_container')

                    px = tx * TILE_SIZE
                    py = ty * TILE_SIZE

                    is_opened = False
                    if filename == cur_map and l_num == cur_l:
                        for c in getattr(self, 'containers', []):
                            if hasattr(c, 'rect') and c.rect.x == px and c.rect.y == py:
                                if getattr(c, 'is_opened', False):
                                    is_opened = True
                                break
                    elif filename in self.map_states and 'containers' in self.map_states[filename]:
                        for c in self.map_states[filename]['containers']:
                            if hasattr(c, 'rect') and c.rect.x == px and c.rect.y == py:
                                if getattr(c, 'is_opened', False):
                                    is_opened = True
                                break

                    if not is_opened:
                        cand_entry = {
                            'filename': filename,
                            'layer': l_num,
                            'gx': gx,
                            'gy': gy,
                            'tx': tx,
                            'ty': ty
                        }
                        if matches:
                            candidates.append(cand_entry)
                        elif is_container:
                            fallback_candidates.append(cand_entry)

        chosen = []
        if candidates:
            k = min(len(candidates), amount_global)
            chosen = random.sample(candidates, k)
        elif fallback_candidates:
            k = min(len(fallback_candidates), amount_global)
            chosen = random.sample(fallback_candidates, k)

        for cand in chosen:
            marker_id = str(uuid.uuid4())
            marker = {
                'id': marker_id,
                'quest_id': quest_id,
                'item_name': item_name,
                'map_filename': cand['filename'],
                'layer': cand['layer'],
                'gx': cand['gx'],
                'gy': cand['gy'],
                'tx': cand['tx'],
                'ty': cand['ty'],
                'x': cand['tx'] * TILE_SIZE,
                'y': cand['ty'] * TILE_SIZE
            }
            self.quest_markers.append(marker)
            self._inject_quest_item_into_container(marker)

    def _inject_quest_item_into_container(self, marker):
        item_name = marker['item_name']
        cur_map = getattr(self.map_manager, 'current_map_filename', '')
        cur_layer = getattr(self, 'current_layer_index', 1)

        # 1. Current active chunk
        if marker['map_filename'] == cur_map and marker['layer'] == cur_layer:
            for c in getattr(self, 'containers', []):
                if hasattr(c, 'rect') and c.rect.x == marker['x'] and c.rect.y == marker['y']:
                    c._quest_marker_id = marker['id']
                    has_item = any(
                        getattr(it, 'name', '') == item_name
                        for it in getattr(c, 'pre_loot', []) + getattr(c, 'inventory', [])
                    )
                    if not has_item:
                        from core.entities.item.item import Item
                        new_item = Item.create_from_name(item_name)
                        if new_item:
                            c.pre_loot.append(new_item)
                    return

        # 2. Visited map states
        if marker['map_filename'] in self.map_states and 'containers' in self.map_states[marker['map_filename']]:
            for c in self.map_states[marker['map_filename']]['containers']:
                if hasattr(c, 'rect') and c.rect.x == marker['x'] and c.rect.y == marker['y']:
                    c._quest_marker_id = marker['id']
                    has_item = any(
                        getattr(it, 'name', '') == item_name
                        for it in getattr(c, 'pre_loot', []) + getattr(c, 'inventory', [])
                    )
                    if not has_item:
                        from core.entities.item.item import Item
                        new_item = Item.create_from_name(item_name)
                        if new_item:
                            c.pre_loot.append(new_item)
                    return

    def sync_quest_containers_for_current_map(self):
        if not hasattr(self, 'quest_markers') or not self.quest_markers:
            return
        cur_map = getattr(self.map_manager, 'current_map_filename', '')
        cur_layer = getattr(self, 'current_layer_index', 1)

        for marker in list(self.quest_markers):
            if marker.get('map_filename') == cur_map and marker.get('layer', 1) == cur_layer:
                self._inject_quest_item_into_container(marker)

    def on_container_opened(self, container):
        if getattr(container, 'is_player_corpse', False):
            self.claim_player_corpse_marker(container)
        if not hasattr(self, 'quest_markers') or not self.quest_markers:
            return
        marker_id = getattr(container, '_quest_marker_id', None)
        cur_map = getattr(self.map_manager, 'current_map_filename', '')
        cur_layer = getattr(self, 'current_layer_index', 1)

        ctx = container.rect.x // TILE_SIZE if hasattr(container, 'rect') else -1
        cty = container.rect.y // TILE_SIZE if hasattr(container, 'rect') else -1

        for marker in list(self.quest_markers):
            if marker_id and marker.get('id') == marker_id:
                self.quest_markers.remove(marker)
                return
            if (
                marker.get('layer', 1) == cur_layer
                and marker.get('map_filename') == cur_map
                and marker.get('tx') == ctx
                and marker.get('ty') == cty
            ):
                self.quest_markers.remove(marker)
                return
    
    def get_current_game_hours(self):
        wt = getattr(self, 'world_time', None)
        if wt and getattr(wt, 'day_length_ms', 0) > 0:
            return (getattr(wt, 'day_count', 0) * 24.0) + ((getattr(wt, 'game_time_ms', 0) / float(wt.day_length_ms)) * 24.0)
        return 0.0

    def claim_player_corpse_marker(self, corpse):
        if not corpse or not hasattr(self, 'player_corpse_markers') or not self.player_corpse_markers:
            return
        corpse_id = getattr(corpse, 'id', None)
        cur_map = getattr(self.map_manager, 'current_map_filename', '')
        cur_layer = getattr(self, 'current_layer_index', 1)
        c_layer = getattr(corpse, 'layer', cur_layer)
        c_map = getattr(corpse, 'map_filename', None) or cur_map
        ctx = corpse.rect.centerx // TILE_SIZE if hasattr(corpse, 'rect') else -1
        cty = corpse.rect.centery // TILE_SIZE if hasattr(corpse, 'rect') else -1

        for marker in list(self.player_corpse_markers):
            if corpse_id and marker.get('id') == corpse_id:
                self.player_corpse_markers.remove(marker)
                continue
            if (
                marker.get('layer', 1) == c_layer
                and marker.get('map_filename') == c_map
                and marker.get('tx') == ctx
                and marker.get('ty') == cty
            ):
                self.player_corpse_markers.remove(marker)

    def prune_expired_player_corpse_markers(self):
        if not hasattr(self, 'player_corpse_markers') or not self.player_corpse_markers:
            return
        cur_game_h = self.get_current_game_hours()
        self.player_corpse_markers = [
            m for m in self.player_corpse_markers
            if (cur_game_h - m.get('spawn_game_hours', cur_game_h)) < m.get('decay_hours', 48.0)
        ]

    def capture_pause_screen(self):
        capture_pause_screen(self)

    def _get_scaled_mouse_pos(self):
        return get_scaled_mouse_pos(self)

    def get_player_facing_tile(self):
        return get_player_facing_tile(self)

    def find_interactable_tile(self):
        return find_interactable_tile(self)

    def find_nearby_containers(self):
        return find_nearby_containers(self)

    def screen_to_world(self, screen_pos):
        return screen_to_world(self, screen_pos)

    def _cleanup_modals(self):
        modals_to_remove = []
        if not self.player: return

        def is_item_in_inventory(target, inventory):
            if not inventory: return False
            if target in inventory: return True
            for item in inventory:
                if hasattr(item, 'inventory') and item.inventory:
                    if is_item_in_inventory(target, item.inventory):
                        return True
            return False

        for modal in self.modals:
            MAX_DISTANCE = TILE_SIZE * 2 

            if modal['type'] == 'vehicle':
                vehicle = modal['vehicle']
                dist = math.hypot(self.player.rect.centerx - vehicle.rect.centerx, self.player.rect.centery - vehicle.rect.centery)
                if dist > MAX_DISTANCE: 
                    modals_to_remove.append(modal)

            elif modal['type'] == 'npc_dialog':
                npc = modal['npc']
                dist = math.hypot(self.player.rect.centerx - npc.rect.centerx, self.player.rect.centery - npc.rect.centery)
                if npc.is_dead or dist > MAX_DISTANCE:
                    modals_to_remove.append(modal)

            elif modal['type'] == 'mobile':
                # Keep mobile modal open while performing actions as long as player has a mobile phone
                from core.entities.item.item_helpers import player_has_mobile
                if not player_has_mobile(self.player):
                    modals_to_remove.append(modal)
                continue

            elif modal['type'] in ('container', 'text', 'big_map'):
                container_item = modal.get('item')
                if container_item:
                    if getattr(container_item, 'item_type', '') == 'vehicle':
                        if container_item.required_key_id and container_item.equipment.get('key') is None:
                            modals_to_remove.append(modal)
                            continue
                    is_equipped = False
                    if is_item_in_inventory(container_item, self.player.inventory):
                        is_equipped = True
                    if not is_equipped:
                        belt_items = [i for i in self.player.belt if i]
                        if is_item_in_inventory(container_item, belt_items):
                            is_equipped = True
                    if not is_equipped:
                        equipped_roots = []
                        if self.player.clothes: 
                            equipped_roots.extend([c for c in self.player.clothes.values() if c])
                        for item in equipped_roots:
                            if item == container_item:
                                is_equipped = True
                                break
                            if hasattr(item, 'inventory') and is_item_in_inventory(container_item, item.inventory):
                                is_equipped = True
                                break

                    if is_equipped: continue 

                    world_root = None
                    if hasattr(container_item, 'rect') and (container_item in self.items_on_ground or container_item in self.containers):
                        world_root = container_item
                    
                    if not world_root:
                        potential_roots = self.items_on_ground + self.containers + self.zombies + self.npcs.sprites()
                        for root in potential_roots:
                            if hasattr(root, 'inventory') and is_item_in_inventory(container_item, root.inventory):
                                world_root = root
                                break
                    
                    if world_root and hasattr(world_root, 'rect'):
                        dist = math.hypot(self.player.rect.centerx - world_root.rect.centerx, 
                                        self.player.rect.centery - world_root.rect.centery)
                        if dist > MAX_DISTANCE:
                            modals_to_remove.append(modal)
                    else:
                        if hasattr(container_item, 'name') and container_item.name != "Ground":
                            modals_to_remove.append(modal)
            
        for modal in modals_to_remove:
            self.modals.remove(modal)

    def run_player_setup(self):
        run_player_setup(self)
    
    def emit_noise(self, source_pos, radius, source_type="noise"):
        """Alerts nearby zombies and NPCs to investigate a sound source."""
        if not source_pos:
            return
        rad_sq = radius * radius
        for z in getattr(self, 'active_zombies', []) + getattr(self, 'zombies', []):
            if getattr(z, 'is_dead', False):
                continue
            dx = z.rect.centerx - source_pos[0]
            dy = z.rect.centery - source_pos[1]
            if (dx * dx + dy * dy) <= rad_sq:
                if hasattr(z, 'alert_to_noise'):
                    z.alert_to_noise(source_pos, source_type=source_type)

        for npc in getattr(self, 'active_npcs', []):
            if getattr(npc, 'is_dead', False):
                continue
            if not getattr(npc, 'is_friendly', True) and not getattr(npc, 'is_static', False):
                dx = npc.rect.centerx - source_pos[0]
                dy = npc.rect.centery - source_pos[1]
                if (dx * dx + dy * dy) <= rad_sq:
                    if hasattr(npc, 'alert_to_noise'):
                        npc.alert_to_noise(source_pos, source_type=source_type)

    def run(self):
        self.logger.info("Entering Main Game Loop")
        try:
            while self.running:
                if getattr(self, 'joystick_handler', None):
                    self.joystick_handler.update_cursor(self)
                if self.game_state == 'SPLASH':
                    run_splash(self)
                elif self.game_state == 'MENU':
                    run_menu(self)
                elif self.game_state == 'LOAD_GAME_MENU':
                    run_load_game_menu(self)
                elif self.game_state == 'PLAYER_SETUP':
                    self.run_player_setup()
                elif self.game_state == 'LOADING':
                    run_loading(self)
                elif self.game_state == 'PLAYING':
                    run_playing(self)
                elif self.game_state == 'CHUNK_LOADING':
                    run_chunk_loading(self)
                elif self.game_state == 'PAUSED':
                    run_paused(self)
                elif self.game_state == 'GAME_OVER':
                    run_game_over(self)

        except Exception as e:
            self.logger.crash("CRITICAL GAME CRASH DETECTED", e)
            self.running = False
            raise e
        finally:
            if hasattr(self, 'network_manager') and self.network_manager:
                self.network_manager.disconnect()
            flush_pending_save()
            self.logger.info("Game Execution Ended safely.")

    def _draw_crt_filter(self):
        """Draws the CRT overlay across the entire display screen."""
        screen_w, screen_h = self.game_screen.get_size()

        # Cache/rescale CRT overlay whenever resolution changes
        if (not hasattr(self, '_crt_overlay_surface') or 
            self._crt_overlay_surface is None or 
            self._crt_overlay_surface.get_size() != (screen_w, screen_h)):
            
            raw_texture = self.assets.get('ui_crt_texture') if hasattr(self, 'assets') and self.assets else None
            if raw_texture:
                self._crt_overlay_surface = pygame.transform.scale(raw_texture, (screen_w, screen_h)).convert_alpha()
            else:
                self._crt_overlay_surface = self._create_fallback_crt_surface(screen_w, screen_h)

        if self._crt_overlay_surface:
            self.game_screen.blit(self._crt_overlay_surface, (0, 0))

    def _create_fallback_crt_surface(self, width, height):
        """Procedural CRT scanlines and vignette fallback if texture asset is missing."""
        surf = pygame.Surface((width, height), pygame.SRCALPHA)
        # Scanlines (alternating subtle dark lines)
        scanline_color = CRT_SCANLINE_COLOR
        for y in range(0, height, 2):
            pygame.draw.line(surf, scanline_color, (0, y), (width, y), 1)
        # Vignette edge darkening
        vignette_color = CRT_VIGNETTE_COLOR
        pygame.draw.rect(surf, vignette_color, (0, 0, width, height), 4)
        return surf

    def _update_screen(self):
        # Draw CRT filter if enabled in preferences
        if getattr(core.data.config, 'UI_CRT_FILTER', getattr(core.data.config, 'CRT_FILTER', True)):
            if self.game_state != 'SPLASH':
                self._draw_crt_filter()

        display_surf = pygame.display.get_surface() or getattr(self, 'display_screen', None)
        if display_surf and self.game_screen is not display_surf:
            _, blit_x, blit_y, scaled_w, scaled_h = self._get_present_metrics()
            display_surf.fill(BLACK)
            if scaled_w == GAME_WIDTH and scaled_h == GAME_HEIGHT:
                display_surf.blit(self.game_screen, (blit_x, blit_y))
            else:
                if not hasattr(self, '_scaled_present_surface') or self._scaled_present_surface.get_size() != (scaled_w, scaled_h):
                    self._scaled_present_surface = pygame.Surface((scaled_w, scaled_h)).convert()
                pygame.transform.scale(self.game_screen, (scaled_w, scaled_h), self._scaled_present_surface)
                display_surf.blit(self._scaled_present_surface, (blit_x, blit_y))

        pygame.display.flip()
        self.dt_ms = self.clock.tick(60)
        if self.dt_ms > 100: 
            self.dt_ms = 100 
        self.dt_mult = (self.dt_ms / 1000.0) * 60.0