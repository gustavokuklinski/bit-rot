# The S.C.A.R. System — Bit Rot RPG Architecture

**S.C.A.R.** (**S**kills, **C**onditions, **A**ugmentation, **R**esilience) is the RPG and survival ruleset powering **Bit Rot** on the **Rot Engine**. It blends **learn-by-doing skill progression (Level 0–10)**, **point-buy traits and professions**, **bio-survival conditions**, **modular Mobile/SD-Card augmentation**, and **durability-based armor resilience** across a persistent 3-layer world.

---

## 1. **S** — Skills (Learn-by-Doing Progression)

Characters do not spend arbitrary level-up points after starting a run. Instead, all 14 skills/attributes advance from **Level 0 to Level 10** through direct gameplay actions (`core/entities/player/player_progression.py`, `progression.json`).

### Skill List
- **Physical & Mobility**: `strength`, `fitness`, `agility`
- **Combat & Fortune**: `melee`, `ranged`, `lucky`
- **Craft, Survival & Trade**: `maintenance`, `intelligence`, `fishing`, `cooking`, `mechanics`, `weld`, `builder`, `farming`

### XP & Leveling Mechanics
- **Scaling Threshold**: Each level requires `base_xp * (current_level + 1)`, modified by percentage bonuses from traits, charms, and SD cards:
  $$\text{XP Required} = \text{base\_xp} \times (\text{level} + 1) \times \max(0.1,\ 1.0 - \frac{\text{bonus\%}}{100})$$
- **XP Multipliers**: Earned XP is scaled by derived `xp_gain` bonuses and active SD card `xp_boost` percentages.
- **Practical Training & Derived Effects**:
  - **Strength & Melee**: Earned by defeating enemies in melee/unarmed combat (`strength` gains `0.5×` melee kill XP). Higher `melee` raises the minimum damage floor toward the weapon's `max_damage`; higher `strength` multiplies melee/unarmed damage up to **2.0× at Level 10**.
  - **Ranged**: Earned from ranged kills. Improves aim reticle convergence speed, reduces bullet spread (`max(0.1, 1.0 - ranged * 0.05)`), and raises minimum ranged damage.
  - **Fitness**: Earned by sprinting (`stamina > 0`). Reduces sprinting stamina drain and unarmed melee stamina cost by **5% per level** (up to **50% reduction at Level 10**).
  - **Agility**: Earned by looting/transferring external items and opening containers. Shortens timed action duration (`base_seconds = 3.0 - 0.2 * agility`) and speeds up container opening/item transfer.
  - **Maintenance**: Earned when weapons break, or when repairing, dismantling, placing, picking up, or destroying maptiles. Scales dismantle salvage chances toward 100%, boosts repair durability restoration, and grants chances to avoid weapon durability loss.
  - **Intelligence**: Earned by reading recipe books/magazines and placing/destroying structures.
  - **Cooking, Fishing, Farming, Mechanics, Builder & Weld**: Trained directly by cooking seasoned meals, casting/catching fish, planting/fertilizing/harvesting crops, installing/refueling vehicle parts, and building/fortifying structures.
  - **Lucky**: Boosted via traits, charms, and rescuing survivors to the Lobby (`+100 XP`). Increases combat XP, rare container loot chances, crop harvest yields (`+5%` per level), and high-luck NPC dialogue checks.

---

## 2. **C** — Conditions (Bio-Survival, Environment & Noise)

Survival depends on managing interlocking biological conditions (`core/entities/player/player.py`, `player_stats.py`, `world_time.py`):

### Core Vitals (`0–100%`)
| Condition | Effect & Interactions |
| :--- | :--- |
| **Health (`HP`)** | Depletes only after worn armor durability fails, or passively when starving (`Food <= 20%`), dehydrated (`Water <= 20%`), infected (`Infection > 0%`), or exhausted (`Stamina <= 0%`). Death occurs at `HP <= 1`. |
| **Stamina (`STM`)** | Consumed by sprinting and unarmed attacks; regenerates while resting (accelerated **3.0×** on `bed` or `bench` tiles, which also halve zombie detection radius). Max stamina cap drops with infection: `max_stamina * (1 - infection / 100)`. At `0%`: movement drops to `1/3` speed, aim trembles, HP drains, and anxiety rises. |
| **Water (`WTR`) & Food (`FOD`)** | Decay every metabolism tick (`decay_rate_seconds`), modified by traits (e.g., *Camel*, *High Thirst*). `AUTO_DRINK` automatically consumes carried `Water Unit` stacks when thirsty. |
| **Infection (`INF`)** | Contracted from zombie bites (`ZOMBIE_INFECTION_CHANCE`) or standing outdoors in `RAIN` / `RAIN_FOG` without sufficient clothing defence (`>= 5` total defence grants full rain protection). Once `> 0%`, infection grows passively; reaching **100%** is fatal (zombification). |
| **Anxiety (`ANX`)** | Builds passively, surges near hordes (`> 10` zombies within detection radius) or while exhausted, and is soothed by reading/sleeping. Above `30%`, triggers CRT jitter/visual distortion and alert warnings. |
| **Drugs / Alcohol (`DRG`)** | Raised by alcohol/medications/traits and decays gradually over time. Above `30%`, causes progressive screen blur and camera sway (`effects.py`). |

### Time, Weather & Stealth
- **Dynamic World Cycle**: Cycles through `DAY`, `TRANSITION_TO_NIGHT`, `NIGHT`, and `TRANSITION_TO_DAY`, dynamically adjusting ambient light and `player_view_radius`.
- **Weather States**: `CLEAR`, `RAIN`, `FOG`, and `RAIN_FOG` shift visibility, ambient brightness, audio ambience, and crop growth speed (`RAIN +10%`, `FOG +5%`, `RAIN_FOG +15%`).
- **Stealth & Acoustic Propagation**: Aiming halves enemy detection radius (`0.5×`); sprinting expands it (`1.4×`). Gunshots, explosions, running vehicles, and radio transmissions emit noise (`emit_noise`) that attracts zombies and hostile NPCs.

---

## 3. **A** — Augmentation (Mobile Tech, SD Cards, Radio & Charms)

Beyond physical gear, **S.C.A.R.** integrates modular digital technology and passive talismans (`mobile_modal.py`, `mobile_apps_tab.py`, `item_helpers.py`, `network_manager.py`):

### The Mobile & 5-Slot SD Card System
Carrying a `Mobile` item unlocks live time/weather telemetry (`World Info`), the `Radio` log tab in `Messages`, and the live **GPS Minimap HUD** (with persistent per-map Fog-of-War tracking). Socketing `sd_card` items into the Mobile's **5 App Slots** enables active modules:

- **Entity Radar Modules**:
  - `show_zombies` (red markers), `show_animals` (yellow markers), `show_vehicles` (blue markers), `show_friendly_npc` / `show_static_npc` (orange markers), `show_hostile_npc` (crimson markers).
- **Bio-Status Tracker (`personal_data`)**: Unlocks the detailed `Status`, `Record` (Skills), and `Quests` tabs inside `Player Status`.
- **Field Utility Apps**: `open_container_instant` (bypasses container-opening timers), `welding_ght_49`.
- **Live Learning & Attribute Boosts**: SD Cards can grant instant skill level boosts, XP % multipliers, and interval-based passive XP ticks. **All SD card level/XP gains are strictly tied to hardware presence**—removing an SD card immediately reverts modified skills back to their saved baseline.

### Radio & LAN Radio Network
- **Frequency Band (`110.42–120.42 MHz`)**: Tune in `0.01 MHz` steps to receive scheduled broadcasts, random lore/status chatter, and incoming weather alerts (`Military` and civilian stations).
- **LAN Multiplayer Radio**: Host or join TCP sessions (`port 7170`) via the Mobile `Lan` tab or `%rot` commands to send frequency-locked radio messages, ping latency, and air-drop items across frequencies.

### Charms & Seasoned Crafting
- **Charms (`type="charm"`)**: Passively boost attributes while carried in inventory, belt, or gear, and can be expended (with Fuel) to evacuate/rescue static survivors to the Port or Lobby.
- **Seasoned Cooking**: Recipes support optional `extra_ingredient` seasonings/add-ins, dynamically combining item names and net-consolidating `restore`/`reduce` effects (`consolidate_effects`).

---

## 4. **R** — Resilience (Armor Pool, Traits, Loadout & Persistence)

Resilience governs how a survivor withstands damage, configures their build, manages gear, and persists in the world (`player_stats.py`, `player_inventory.py`, `player_setup.py`, `load_manager.py`):

### Clothing Durability as Armor
- **Defence Calculation**: `get_total_defence()` sums each worn clothing piece's `defence * (durability / max_durability)` up to `100%`.
- **Armor Absorption Pool**: Physical damage targets **worn clothing durability first** before touching `health`. Each hit damages a worn item's durability until absorbed or broken (`0` durability); only unabsorbed overflow damage reaches `HP` (further reduced by health trait bonuses).

### Origins, Professions & Point-Buy Traits
- **Origin Selection & Sandbox Setup**: Choose an origin preset (`player_builds/`) or customize a build using a **6-point budget** (`STARTING_POINTS = 6`):
  - **Positive Traits** cost points; **Negative Traits** refund points; **Professions** provide themed loadouts, starting skill levels, and recipe unlocks; conflicting traits are mutually excluded (`disable`).
  - Traits can also modify global world rules per character (`PLAYER_SPEED`, `BASE_PLAYER_VIEW_RADIUS`, `ZOMBIE_MAX_CHUNK`) and starting vitals (e.g., `drugs`).

### Modular Loadout & World Interaction
- **Storage Architecture**:
  - **15** base inventory slots.
  - **11** gear slots (`head`, `hair`, `facial`, `body`, `arms`, `hands`, `legs`, `feet`, `util`, `util2`, `util3`).
  - **Dynamic Belt HUD**: Starts at **2** hotbar slots and expands automatically when equipping `hotbar="true"` utility items in `util` slots.
  - **Nested Containers**: Backpacks, disposable containers, and pocketed clothing (`arms`, `legs`, `util`) appear as tabs and in `Slots Overview` (`F9`).
- **3-Layer Persistent World**:
  - **L1 (Surface)** + **L2 & L3 (Underground Caves, Bunkers & Dungeons)** linked by stairs, bridges, sandbars, and boats (`tp_boat` + `Fuel Unit` + `Cartography Sector` maps).
  - **Base & Vehicle Resilience**: Vehicles require functional parts (`key`, `motor`, `battery`, `fuel`, `tire_*`); doors/windows can be barricaded and repaired; maptiles can be built, picked up, or destroyed; `allow_delete` containers (like `Trashcan`) support instant cleanup (`Delete all`).
- **Death & Corpse Recovery**:
  - With `PERMADEATH` disabled, dying preserves the world and spawns a **yellow player corpse** (`30-minute` decay timer) containing the fallen survivor's inventory, belt, and utility gear—allowing a newly rolled character to recover the lost loadout. With `PERMADEATH` enabled, the save is permanently deleted on death.

---

## Summary Loop

$$\text{Act (Skills)} \longrightarrow \text{Endure (Conditions)} \longrightarrow \text{Adapt (Augmentation)} \longrightarrow \text{Survive (Resilience)}$$

Every action trains a **Skill**, exposes you to **Conditions**, leverages **Augmentation** for tactical awareness and edge, and relies on **Resilience**—from armor durability and trait trade-offs to corpse recovery—to outlast the outbreak.