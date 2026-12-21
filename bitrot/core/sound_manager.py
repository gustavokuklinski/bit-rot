# sound_manager.py
import pygame
import os
import random
import math 
from core.data.config import *
import core.data.config
from core.systems.mod_manager import mod_manager

CATEGORY_TO_CONFIG_ATTR = {
    'ambient': 'VOLUME_ATMOSPHERIC',
    'ambience': 'VOLUME_ATMOSPHERIC',
    'weather': 'VOLUME_ATMOSPHERIC', 
    'cave': 'VOLUME_ATMOSPHERIC', 
    'atmosphere': 'VOLUME_ATMOSPHERIC', 
    'environment': 'VOLUME_ATMOSPHERIC', 
    'music': 'VOLUME_MUSIC', 
    'map': 'VOLUME_MAP', 
    'items': 'VOLUME_ITEMS', 
    'item': 'VOLUME_ITEMS', 
    'vehicles': 'VOLUME_VEHICLE', 
    'vehicle': 'VOLUME_VEHICLE', 
    'player': 'VOLUME_PLAYER', 
    'zombie': 'VOLUME_ZOMBIE', 
    'zombies': 'VOLUME_ZOMBIE', 
    'npc': 'VOLUME_NPC', 
    'npcs': 'VOLUME_NPC', 
    'animal': 'VOLUME_ANIMAL', 
    'animals': 'VOLUME_ANIMAL',
    'radio': 'VOLUME_ITEMS',
    'ui': 'VOLUME_UI',
    'craft': 'VOLUME_UI',
    'crafting': 'VOLUME_UI'
}

UI_ITEM_SOUNDS = {'equip_belt.ogg', 'equip_gear.ogg', 'drop.ogg', 'grab.ogg', 'place.ogg'}
UI_DIRECT_SOUNDS = {'hover.ogg', 'click.ogg', 'write.ogg', 'eraser.ogg', 'buy.ogg', 'notification.ogg', 'cancel.ogg'}
WORLD_SFX_ATTRS = {
    'VOLUME_MAP', 'VOLUME_ITEMS', 'VOLUME_VEHICLE',
    'VOLUME_PLAYER', 'VOLUME_ZOMBIE', 'VOLUME_NPC', 'VOLUME_ANIMAL'
}

class SoundManager:
    def __init__(self):
        self.sounds = {}
        
        # 512 buffer size prevents latency without underruns
        if not pygame.mixer.get_init():
            pygame.mixer.pre_init(22050, -16, 2, 512)
            pygame.mixer.init()
            
        # 32 channels is optimal for 2D games and uses 75% less RAM than 128
        pygame.mixer.set_num_channels(32)
        
        # Channels 0..3: Ambient loops (day, night, rain, cave)
        # Channels 4..9: Critical/priority gameplay sounds (weapons, hits, radio, notifications)
        # Channel 10: Dedicated UI hover channel
        # Channel 11: Dedicated UI click channel
        # Channels 12..31: Dynamic channels for entity/spatial SFX
        pygame.mixer.set_reserved(12)
        
        self.ambient_channels = [0, 1, 2, 3]
        self.critical_channels = [4, 5, 6, 7, 8, 9]
        self.ui_hover_channel = 10
        self.ui_click_channel = 11
        self.current_critical_idx = 0
        self._last_hover_time = 0

    @staticmethod
    def get_volume_modifier(subdir, name=""):
        name_lower = os.path.basename((name or "").lower())
        subdir_lower = (subdir or "").lower()

        if subdir_lower in ('items', 'item', '') and name_lower in UI_ITEM_SOUNDS:
            return float(getattr(core.data.config, 'VOLUME_UI', 0.5))

        if not subdir_lower and name_lower in UI_DIRECT_SOUNDS:
            return float(getattr(core.data.config, 'VOLUME_UI', 0.5))

        attr_name = CATEGORY_TO_CONFIG_ATTR.get(subdir_lower)
        if not attr_name:
            return float(getattr(core.data.config, 'VOLUME_BACKGROUND', 1.0))

        vol = float(getattr(core.data.config, attr_name, 1.0))
        if attr_name in WORLD_SFX_ATTRS:
            vol *= float(getattr(core.data.config, 'VOLUME_BACKGROUND', 1.0))
        return vol

    @staticmethod
    def calculate_zoom_multiplier(game):
        if not game:
            return 1.0
        near = core.data.config.NEAR_ZOOM
        far = core.data.config.FAR_ZOOM
        zoom_range = near - far
        current_zoom = max(far, min(game.zoom_level, near))
        progress = (current_zoom - far) / zoom_range if zoom_range != 0 else 1.0
        return 0.75 + (progress * 0.25)

    @staticmethod
    def get_max_audible_distance(game, subdir="", name=""):
        """
        Only plays environment sounds within the player's view radius plus a small margin.
        Explosions and heavy gunfire carry across the chunk.
        """
        if not game or not hasattr(game, 'player') or not game.player:
            return float('inf')

        name_lower = (name or "").lower()
        if any(k in name_lower for k in ('explode', 'explosion', 'bomb', 'grenade', 'blast')):
            return GAME_WIDTH * 0.85

        # Dynamic view radius from world time, weather, and health
        view_radius = getattr(game, 'player_view_radius', 12 * TILE_SIZE)
        tile_margin = 4 * TILE_SIZE  # 4 tiles (~64px) buffer
        return view_radius + tile_margin

    @staticmethod
    def calculate_spatial_audio(source_pos, player_pos, max_dist, base_volume, zoom_mult, vol_mod):
        dx = source_pos[0] - player_pos[0]
        dy = source_pos[1] - player_pos[1]
        distance = math.hypot(dx, dy)

        if distance >= max_dist:
            return 0.0, 0.0

        # Smooth S-curve (cosine) fade: 1.0 near player -> 0.0 at max_dist
        norm_dist = max(0.0, min(1.0, distance / max_dist))
        volume_falloff = 0.5 * (1.0 + math.cos(math.pi * norm_dist))

        final_volume = min(1.0, base_volume * volume_falloff * zoom_mult * vol_mod)
        if final_volume <= 0.001:
            return 0.0, 0.0

        # Equal-power circular stereo panning
        pan_range = TILE_SIZE * 15
        pan_factor = max(-1.0, min(1.0, dx / pan_range))
        angle = (pan_factor + 1.0) * (math.pi / 4.0)
        
        left_vol = min(1.0, max(0.0, final_volume * math.cos(angle)))
        right_vol = min(1.0, max(0.0, final_volume * math.sin(angle)))
        
        return left_vol, right_vol

    def load_sound(self, name, sound_path):
        if name in self.sounds:
            return True
        
        full_path = mod_manager.get_override_path(os.path.join(SOUND_PATH, sound_path))
        if not os.path.exists(full_path):
            filename = os.path.basename(sound_path)
            for candidate_subdir in ['map', 'ui', 'items', 'craft', 'npc', 'zombie', 'animals', '']:
                alt_path = os.path.join(SOUND_PATH, candidate_subdir, filename) if candidate_subdir else os.path.join(SOUND_PATH, filename)
                alt_path = mod_manager.get_override_path(alt_path)
                if os.path.exists(alt_path):
                    full_path = alt_path
                    break
        try:
            self.sounds[name] = pygame.mixer.Sound(full_path)
            return True
        except (pygame.error, FileNotFoundError, OSError) as e:
            print(f"Warning: Could not load sound '{name}' from '{full_path}': {e}")
            return False

    def get_pitched_sound(self, sound_key, base_sound, pitch_factor):
        """
        Backwards-compatible pass-through. 
        
        """
        return base_sound

    def play_sound(self, name, subdir=None, game=None, source_pos=None, base_volume=1.0, loops=0, pitch_variance=0.0, force=False, is_critical=False, fade_ms=0):
        if not name: 
            return None
            
        sound_key = f"{subdir}/{name}" if subdir else name
        name_lower = name.lower()
        subdir_lower = (subdir or "").lower()

        volume_modifier = self.get_volume_modifier(subdir, name=name)
        if volume_modifier <= 0.0 or base_volume <= 0.0:
            return None

        # VIP routing for explosives/guns
        if not is_critical and any(k in name_lower for k in ('explode', 'explosion', 'bomb', 'grenade', 'blast', 'shot', 'gun', 'fire')):
            is_critical = True
            force = True

        # Check distance early for spatial sounds to avoid wasting channel/loading resources
        is_player = False
        if game and source_pos and game.player:
            is_player = (subdir_lower == 'player') or (
                source_pos == game.player.rect.center and subdir_lower not in ('zombie', 'zombies', 'npc', 'npcs', 'animal', 'animals', 'map', 'vehicles', 'vehicle')
            )
            if not is_player:
                dx = source_pos[0] - game.player.rect.centerx
                dy = source_pos[1] - game.player.rect.centery
                dist = math.hypot(dx, dy)
                max_dist = self.get_max_audible_distance(game, subdir=subdir_lower, name=name_lower)
                if dist >= max_dist:
                    return None

        # Load sound
        if sound_key not in self.sounds:
            sound_path = os.path.join(subdir, name) if subdir else name
            if not self.load_sound(sound_key, sound_path):
                return None
                
        sound = self.sounds[sound_key]
        
        if pitch_variance > 0:
            volume_jitter = random.uniform(1.0 - (pitch_variance * 0.4), 1.0 + (pitch_variance * 0.4))
            base_volume = max(0.01, min(1.0, base_volume * volume_jitter))

        zoom_multiplier = self.calculate_zoom_multiplier(game)

        # Select playback channel safely
        channel = None
        is_ambient_loop = (loops == -1 and any(k in subdir_lower for k in ('ambient', 'ambience', 'weather', 'cave', 'atmosphere')))
        
        if is_ambient_loop:
            # Pick from dedicated ambient channels (0..3)
            for ch_idx in self.ambient_channels:
                c = pygame.mixer.Channel(ch_idx)
                if not c.get_busy():
                    channel = c
                    break
            if not channel:
                channel = pygame.mixer.Channel(self.ambient_channels[0])
        elif subdir_lower == 'ui' and name_lower == 'hover.ogg':
            channel = pygame.mixer.Channel(self.ui_hover_channel)
        elif subdir_lower == 'ui' and name_lower == 'click.ogg':
            channel = pygame.mixer.Channel(self.ui_click_channel)
        elif is_critical:
            # Pick from critical channels (4..9) without stealing ambient or UI channels
            for ch_idx in self.critical_channels:
                c = pygame.mixer.Channel(ch_idx)
                if not c.get_busy():
                    channel = c
                    break
            if not channel:
                channel = pygame.mixer.Channel(self.critical_channels[self.current_critical_idx])
                self.current_critical_idx = (self.current_critical_idx + 1) % len(self.critical_channels)
        else:
            # Dynamic general SFX channel (12..31)
            channel = pygame.mixer.find_channel(False)
            if not channel:
                # Pygame's find_channel(True) ignores reserved channels and steals ambience.
                # We manually rotate through safe channels 12..31
                if not hasattr(self, 'current_sfx_idx') or self.current_sfx_idx < 12:
                    self.current_sfx_idx = 12
                channel = pygame.mixer.Channel(self.current_sfx_idx)
                self.current_sfx_idx += 1
                if self.current_sfx_idx > 31:
                    self.current_sfx_idx = 12

        if not channel:
            return None

        # Pre-calculate volume before stopping/playing on the channel
        is_spatial_stereo = False
        mono_vol = 0.0
        left_vol = 0.0
        right_vol = 0.0

        if game and source_pos and game.player:
            if is_player:
                mono_vol = min(1.0, base_volume * zoom_multiplier * volume_modifier)
            else:
                max_dist = self.get_max_audible_distance(game, subdir=subdir_lower, name=name_lower)
                left_vol, right_vol = self.calculate_spatial_audio(
                    source_pos, game.player.rect.center, max_dist, 
                    base_volume, zoom_multiplier, volume_modifier
                )
                if left_vol <= 0.0 and right_vol <= 0.0:
                    return None
                is_spatial_stereo = True
        else:
            mono_vol = min(1.0, base_volume * zoom_multiplier * volume_modifier)

        if channel.get_busy():
            channel.stop()
        if subdir_lower == 'ui':
            channel.unpause()

        channel.play(sound, loops=loops, fade_ms=fade_ms)

        # Apply volume/panning AFTER play() so SDL_mixer does not reset or unregister it
        if is_spatial_stereo:
            channel.set_volume(left_vol, right_vol)
        else:
            channel.set_volume(mono_vol)

        return channel


    def play_ui_hover(self):
        """Plays the UI button hover sound."""
        now = pygame.time.get_ticks()
        if now - self._last_hover_time < 35:
            return
        self._last_hover_time = now
        self.play_sound('hover.ogg', subdir='ui', base_volume=0.1, is_critical=True)
    
    def play_ui_click(self):
        """Plays the UI button click sound."""
        self.play_sound('click.ogg', subdir='ui', base_volume=0.4, is_critical=True)

    def play_music(self, path, volume=1.0, loops=-1):
        if core.data.config.VOLUME_MUSIC <= 0.0 or volume <= 0.0:
            if pygame.mixer.music.get_busy():
                pygame.mixer.music.stop()
            return
            
        try:
            if path.startswith('./'):
                path = path[2:]
            if not os.path.isabs(path):
                path = os.path.join(core.data.config.BASE_DIR, path)

            if os.path.exists(path):
                pygame.mixer.music.load(path)
                pygame.mixer.music.set_volume(volume * core.data.config.VOLUME_MUSIC)
                pygame.mixer.music.play(loops)
            else:
                print(f"Warning: Music file not found at '{path}'")
        except pygame.error as e:
            print(f"Warning: Could not load music '{path}': {e}")

    def update_spatial_volume(self, channel, source_pos, game, base_volume=1.0, subdir=None, name=None):
        if not channel or not game or not game.player:
            return

        volume_modifier = self.get_volume_modifier(subdir, name=name)
        zoom_multiplier = self.calculate_zoom_multiplier(game)
        max_dist = self.get_max_audible_distance(game, subdir=subdir, name=name)

        left_vol, right_vol = self.calculate_spatial_audio(
            source_pos, game.player.rect.center, max_dist, 
            base_volume, zoom_multiplier, volume_modifier
        )
        channel.set_volume(left_vol, right_vol)