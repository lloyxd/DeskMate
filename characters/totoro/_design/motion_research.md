# Totoro Motion Research & Animation Blueprint

Actionable motion, physics, and timing spec for four LinkClick desktop companions drawn from *My Neighbor Totoro* (Studio Ghibli, 1988):

| Pack id | Character | Reference |
|---|---|---|
| `totoro` | Oh-Totoro / Big Totoro | `Totoro/1.jpg` |
| `chu_totoro` | Chu-Totoro / Medium Blue Totoro | `Totoro/companions for totoro.jpg` |
| `chibi_totoro` | Chibi-Totoro / Small White Totoro | `Totoro/companions for totoro.jpg` |
| `susuwatari` | Susuwatari / Soot Sprites | `Totoro/companions for totoro.jpg` |

This document is the motion source of truth for SVG/sprite artists and for a fluid 2D sprite + procedural-layer engine. It maps Google [`<model-viewer>` animation concepts](https://modelviewer.dev/examples/animation/) onto LinkClick’s nine core states plus specialized `custom_states`.

**Do not treat this as a license to freeze a character.** Every looping state keeps at least one living channel moving: breath, ear, whisker, sack, bristle, or pupil.

---

## 1. Research basis

### 1.1 What the film actually does

Studio Ghibli’s *My Neighbor Totoro* sells mass, softness, and presence through **timing and volume**, not through busy acting.

- **Miyazaki wanted Totoro massive.** In *The Art of My Neighbor Totoro*: “I wanted Totoro to be massive. It wouldn’t work if he had a long neck, so we made him pudgy. He’s not a spirit; he’s only an animal.” Volume is the character. Movement must prove a child can lie on him.
- **Supervising animator Yoshiharu Sato** reduced character lines so mistakes could not hide. Weight, skeleton, and gravity had to be drawn honestly. The opening walk is staged with almost no background so center of gravity and footwork carry the shot.
- **Breathing is structural.** Mei finds the sleeping giant as “a gargantuan ball of gray fur… its round form rising with every breath,” climbs the belly, and later sleeps on that heave. Scale is communicated by how slowly and deeply the mass moves.
- **Bus-stop acting is micro-acting plus ma.** Totoro arrives with a leaf on his head, takes Satsuki’s umbrella, hears one fat drop, whiskers twitch, eyes widen, then he jumps and the tree dumps water. Jennifer Yuh Nelson: “His whiskers move a little bit, and his eyes widen. It’s so subtle, but it captures the wonder of hearing the water.” The joke needs the pause *before* the jump.
- **Chibi-Totoro’s gait is deliberately odd.** Makiko Futaki animated the small Totoro fleeing Mei. Production note archived from Ghibli staff: Miyazaki suggested that stretching and compressing **every third step** would be interesting, and the creature received that strange walk.
- **Chu-Totoro is the busy middle.** Blue-gray, simplified chevrons, tan acorn sack with a leak. He hurries Mei through garden, porch, and camphor tunnel with Chibi, glancing and darting rather than posing.
- **Soot sprites are subtractive design.** Miyazaki had director’s assistants draw them so they stayed soft. Construction: white eyes first, black body, then cotton-swab tapping on the cel back for fuzz. Emotion lives in the eyes. They hover, scatter from light into dark, and vanish. Wikipedia / film: golf-ball size, thin extendable limbs, dissolve to powder if crushed. Konpeito feeding is the later *Spirited Away* boiler-room beat; it is fair companion flavor, not a *Totoro* plot requirement.
- **Flight uses the umbrella as a parachute.** After the germination drum-dance, Totoro puffs his chest, the others cling on, he holds the umbrella overhead and rides a spinning top across the night. For LinkClick `fall`, the leaf/umbrella is the readable “this heavy thing is floating” cue.
- **Rescue roar is inhale then blast.** Totoro holds Satsuki, leaps the camphor, takes a deep breath, then roars for the Catbus. Belly inflates *before* the mouth opens wide.

### 1.2 Timing culture to steal

- Feature film is 24 fps. Ghibli often works **on twos or threes** (12 or 8 drawings/sec). A Sakugabooru timing study reports Miyazaki averaging ~13 new drawings/sec while something moves, with heavy use of threes. Threes read as **weight**; ones read as speed.
- Miyazaki’s running lecture (from *Starting Point*): three meaningful poses — coiled spring, stretch, kick-up. Formula without purpose looks stiff.
- **Ma** is the held interval. The bus stop is long stillness with tiny living motion. Desktop idle must feel occupied, not looping-busy.
- Overlapping action: ears, whiskers, leaf, sack, and soot bristles **arrive late** and keep moving after the body stops. Disney’s rule still applies: things do not stop all at once.

### 1.3 LinkClick engine constraints this blueprint must respect

Current runtime (read-only observation; this research does not change `app/`):

- Overlay loop ~**30 FPS**. Sprite clips are horizontal RGBA strips.
- Schema 1.0 core states: `idle`, `walk`, `sit`, `grab`, `fall`, `land`, `peek`, `react`, `sleep`.
- Each state: `frames`, `fps`, `loop`, `directional`.
- Extensions: `custom_states`, `app_triggers`, `idle_weights`.
- One-shots (`land`, `react`, non-looping customs) currently return toward idle / previous posture.
- Global `WALK_SPEED = 58` px/s, `GRAVITY = 1600`, land squash when impact ≥ 120.

The **target** fluid engine should keep that schema for art packs, then add model-viewer-like playback: autoplay living loops, named clips, `timeScale`, one-shot `finished` chains, crossfade, and weighted append layers. Specs below are written so artists can ship 8–12 frame strips now, and so the engine can later layer procedural motion without redrawing every secondary action into every frame.

Recommended canvas (source pixels, one cell):

| Character | `frame_size` | Why |
|---|---|---|
| `totoro` | `[256, 256]` | Leaf overhead + belly mass; Link’s 192 is tight |
| `chu_totoro` | `[192, 192]` | Sack over shoulder needs side room |
| `chibi_totoro` | `[160, 160]` | Walking-head silhouette; keep readable at desktop scale |
| `susuwatari` | `[96, 96]` | Golf-ball sprite; optional 2–3 bodies in one cell for cluster idle |

`facing_default`: `right` for all four. Walk/peek `directional: true`.

---

## 2. Shared animation grammar

Every clip is planned as a **body arc** plus **late secondaries**.

### 2.1 Walk / hop phases (use these names in exposure sheets)

1. **Anticipation** — weight sinks or coils opposite the coming step.
2. **Contact** — leading foot (or body) meets ground; silhouette widest or lowest for heavy characters.
3. **Down** — mass continues down after contact; squash.
4. **Passing** — support under center; tallest or most upright.
5. **Up** — push off; stretch.
6. **Overshoot** — head/ears/sack pass the intended pose.
7. **Follow-through** — secondaries settle 1–3 frames after the body.

### 2.2 Volume rule

Squash on one axis, stretch on the other. Belly, sack, and soot ball keep approximate area. Totoro’s cream belly is the volume meter: if the belly does not change, the pose is a sticker.

### 2.3 Living holds

A “held” Ghibli pose still has:

- breath at 0.25–0.4 Hz for Oh-Totoro,
- ear micro-tilt every 1.5–4 s,
- blink every 2.5–6 s (soot: independent lids),
- whisker or bristle idle quiver.

Never ship a 1-frame idle.

### 2.4 Desktop readability

At 50–100% scale on a taskbar, acting must read in silhouette: ear angle, belly height, sack bounce, eye whites. Interior line acting is secondary.

---

## 3. Oh-Totoro (`totoro`) — heavy plush mass

Reference: `Totoro/1.jpg` — pear body, cream belly with three chevrons, tall ears, long whiskers, stubby clawed feet, leaf umbrella, crescent grin.

**Personality of motion:** slow, curious, delighted by small physical discoveries (rain on a leaf, a yawn, a hop). Heavy bottom, low center of gravity, delayed secondaries.

### 3.1 Body mechanics

**Breathing & belly.** Standing idle: slow nasal breath, belly +3–6% height, chest/shoulders +1–2%, ears lag 2 frames. Sleeping: deeper heave, belly +8–12%, as if a child could ride the rise. Inhale eases out; exhale is slightly longer (Ghibli rest). Never a linear sine that pops.

**Ears & whiskers.** Ears are independent pendulums with a soft spring. Head turn: near ear leads, far ear follows 2–3 frames later. Whiskers quiver on steps, rain hits, and roars; they are hair, not rigid sticks. Curious perk: both ears rise, then one tilts.

**Walk / waddle.** Tiny feet, huge torso. Each step is a weight transfer around the belly, not a human stride. Contact squashes the pear; passing rises. Torso sways opposite the stance foot, 4–7°. Tail nub counter-sways and drags a half-beat late. Footfalls are deliberate and plush — little bounce, lots of settle.

**Leaf umbrella.** Default companion prop, matching `Totoro/1.jpg`. Stem gripped in the raised paw. Leaf lags the paw by 2–4 frames, overshoots, then damps. Raindrops: leaf dips 2–4 px, stem bows, then returns. Excited hop: leaf becomes a parachute on the way down.

**Expressions.** Default: small closed smile or the wide crescent grin. Yawn/roar: inhale (belly max), mouth cavern, eyes squeeze, then exhale. Sleep: lids shut, mouth slack, belly is the star.

**Grab.** Grab point is high on the chest/scruff under the chin, not the belly (belly is too soft and would feel wrong). Heavy teardrop inertia: body lags the cursor, legs kick gently, ears flop back, leaf wobbles on a longer spring.

### 3.2 Core state specs

Primary loops use **8–12 frames**. FPS is sprite playback, not the 30 FPS overlay.

| State | Frames | FPS | Loop | Dir | Duration | Intent |
|---|---|---|---|---|---|---|
| `idle` | 10 | 6 | yes | no | 1.67 s | Standing breath + micro ear |
| `walk` | 12 | 8 | yes | yes | 1.50 s / cycle | Heavy waddle, 2 steps |
| `sit` | 10 | 5 | yes | no | 2.00 s | Ledge sit, belly over edge, slow breath |
| `grab` | 8 | 8 | yes | no | 1.00 s | Dangle, kick, ear flop |
| `fall` | 10 | 8 | yes | no | 1.25 s | Leaf parachute descent |
| `land` | 8 | 10 | no | no | 0.80 s | Heavy squash → settle |
| `peek` | 8 | 5 | yes | yes | 1.60 s | Ear + eye around a window edge |
| `react` | 10 | 10 | no | no | 1.00 s | Happy hop / crescent grin |
| `sleep` | 12 | 4 | yes | no | 3.00 s | Sprawled belly heave |

#### `idle` — 10 frames @ 6 fps

| Fr | Phase | Body | Secondaries |
|---|---|---|---|
| 1 | rest low | belly at min, feet planted | ears neutral, whiskers still |
| 2 | inhale start | belly +2% | whiskers drift out |
| 3 | inhale | belly +4%, chest lift | ears rise 2° |
| 4 | inhale peak | belly +6% | leaf stem straightens |
| 5 | hold | peak, tiny overshoot | ear tips continue 1° |
| 6 | exhale start | belly −1% | whiskers settle |
| 7 | exhale | belly −3% | ears drop |
| 8 | exhale late | near rest | leaf lags down |
| 9 | settle | rest + micro sway | one ear twitches |
| 10 | blink window | rest | lids close 1 frame if blink scheduled; else hold |

Blink is **not** baked every loop. Engine or a 2-frame overlay blink every 3–5 s. If blinks must live in the strip, put a closed-lid drawing on frame 10 only every other artist pass — better as a procedural layer.

#### `walk` — 12 frames @ 8 fps (two steps)

Cycle = right contact → left contact. Body Y: contact/down lowest, passing highest. Amplitude small: ~4–6% of frame height.

| Fr | Phase | Stance | Body | Secondaries |
|---|---|---|---|---|
| 1 | contact R | right foot plants, left trailing | squash, sway left | ears dip, leaf dips |
| 2 | down R | weight fully on R | lowest, belly spreads | tail nub lags left |
| 3 | passing | left foot swings under | rise, torso upright | ears start up |
| 4 | up | push from R | stretch tall | whiskers bounce |
| 5 | overshoot | left reaching | slight forward lean | leaf overshoots forward |
| 6 | contact L | left plants | squash, sway right | ears dip opposite |
| 7 | down L | weight on L | lowest | tail lags right |
| 8 | passing | right swings under | rise | ears recover |
| 9 | up | push from L | stretch | whisker bounce |
| 10 | overshoot | right reaching | lean | leaf follow-through |
| 11 | pre-contact | right almost down | start sink | ears anticipate |
| 12 | settle to loop | match frame 1 energy | near contact | secondaries mid-lag |

Artist note: feet never “march.” They **place**. The comedy is the delay between foot plant and belly arrival.

#### `sit` — 10 frames @ 5 fps

Hips on `sit_y`, stubby legs dangling. Breath slower than idle. Dangling feet pendulum 1–2 px, opposite the belly. Leaf rests against the shoulder or stays overhead; stem has a lazy sway.

#### `grab` — 8 frames @ 8 fps

| Fr | Action |
|---|---|
| 1 | Pickup shock: body stretches down from grab point |
| 2 | Overshoot stretch, ears flatten back |
| 3 | Legs kick forward |
| 4 | Body swings through |
| 5 | Legs kick back, belly lags |
| 6 | Leaf wobble max |
| 7 | Damp swing |
| 8 | Soft hang, ready to loop to 3 (loop frames 3–8 after the pickup accent; if the engine cannot split, bake a looping dangle and let the grab layer add cursor lag) |

#### `fall` — 10 frames @ 8 fps

Leaf held overhead like the night-flight umbrella. Body is a slow pendulum, not a flail. Descent feels parachuted: slight horizontal sway, feet dangling, belly round. Leaf canopy cups air: wider on the down-sway, narrower on the up-sway.

#### `land` — 8 frames @ 10 fps, one-shot

| Fr | Phase |
|---|---|
| 1 | pre-contact stretch (feet reach) |
| 2 | contact, feet plant |
| 3 | max squash, belly spreads, ears slam down |
| 4 | squash hold (weight) |
| 5 | rebound stretch, shorter than fall stretch |
| 6 | overshoot up, leaf pops |
| 7 | settle squash 50% |
| 8 | rest pose matching idle frame 1 |

Chain: `land` → optional `settle` custom → `idle`.

#### `peek` — 8 frames @ 5 fps

Only the leading ear, eye, whiskers, and a crescent of belly show past `peek_edge_x`. Ear leads the peek, eye follows, blink once per loop. Curious, not sneaky-ninja.

#### `react` — 10 frames @ 10 fps, one-shot

Happy hop: anticipation squash (fr 1–2), launch (3–4), air crescent grin (5–6), land squash (7–8), settle (9–10). Ears fling up on launch and slap down on land.

#### `sleep` — 12 frames @ 4 fps

Sprawled or seated-asleep. Belly is the only large motion. Frames 1–6 inhale, 7–12 exhale, with a 1-frame hold at peak (ma). Occasional ear flick on frame 11. No walking feet. This is the Mei-on-the-belly loop: huge, slow, safe.

### 3.3 Signature `custom_states`

| Name | Frames | FPS | Loop | Role |
|---|---|---|---|---|
| `yawn_roar` | 12 | 8 | no | Inhale belly → cavern yawn/roar → exhale. Name-origin gag. |
| `rain_listen` | 10 | 6 | yes | Leaf overhead, whisker twitch, eyes widen on a phantom drop; optional micro-hop on frame 8 |
| `happy_bounce` | 10 | 10 | no | Bus-stop joy hop; heavier than `react`, leaf shakes “rain” |

**`yawn_roar` keys:** 1–3 settle, 4–6 inhale (belly max, shoulders rise), 7–8 mouth open / roar, 9–10 hold the open shape (weight), 11–12 close and deflate. Chain option: `yawn_roar` → `sleep`.

**`rain_listen` keys:** idle-like breath, then on frames 5–6 whiskers snap forward and eyes widen (the drop), frames 7–8 tiny delighted hop, 9–10 recover. This is the bus-stop beat without needing rain VFX; a 1–2 px leaf dip sells the drop.

**`happy_bounce` keys:** deeper anticipation than `react`, higher air, leaf flings droplets (optional 2–3 px white ticks), land with a proud grin.

### 3.4 Oh-Totoro secondary delays (frames at the state’s FPS)

| Channel | Delay after body | Spring |
|---|---|---|
| Ears | 2 | soft, 15–25° max flop |
| Whiskers | 1–2 | high frequency, low amplitude |
| Leaf | 2–4 | medium, visible overshoot |
| Tail nub | 2 | small counter-sway |
| Belly | 0 (primary) | volume squash |

---

## 4. Chu-Totoro (`chu_totoro`) — eager waddle-trot

Reference: medium blue body, cream belly, tan acorn sack over the shoulder/back.

**Personality of motion:** busy, helpful, slightly anxious. Faster than Oh-Totoro, still plush. The sack is a second character.

### 4.1 Body mechanics

Brisk waddle-trot, shorter cycle, more vertical bob. Head bobs on each step. Quick over-shoulder glances — he is used to being followed (Mei) and to checking the leaking sack. Sack follow-through: on contact it slaps the back; on up it lifts and swings. Occasional hop over a desktop “obstacle” (window lip) with sack lag.

Classic chase energy: hurry, leak, startle, dart. Startle is a freeze-and-look, then a burst — less statue-like than Chibi, more “oh no, acorns.”

### 4.2 Core state specs

| State | Frames | FPS | Loop | Dir | Intent |
|---|---|---|---|---|---|
| `idle` | 8 | 8 | yes | no | Alert breath, sack settle, glance chance |
| `walk` | 10 | 12 | yes | yes | Waddle-trot with sack bounce |
| `sit` | 8 | 6 | yes | no | Sack beside hip, foot swing |
| `grab` | 8 | 10 | yes | no | Lighter dangle, sack swings wide |
| `fall` | 8 | 10 | yes | no | Sack becomes a drag chute |
| `land` | 6 | 12 | no | no | Compact squash, sack slap |
| `peek` | 8 | 6 | yes | yes | Head-bob peek, sack hidden |
| `react` | 8 | 12 | no | no | Startle hop + grin |
| `sleep` | 10 | 4 | yes | no | Curled around sack, small breath |

#### `walk` — 10 frames @ 12 fps

| Fr | Phase | Body | Sack / head |
|---|---|---|---|
| 1 | contact R | squash | sack slaps back, head down |
| 2 | down | lowest | sack compresses |
| 3 | passing | rise | sack starts up, head bob up |
| 4 | up | stretch | sack airborne |
| 5 | contact L | squash | sack slaps, glance optional |
| 6 | down | lowest | sack compress |
| 7 | passing | rise | head bob |
| 8 | up | stretch | sack peak |
| 9 | overshoot | lean | sack forward overshoot |
| 10 | pre-contact | sink | sack falling toward slap |

Every **third** cycle, add a 1-frame head turn over the shoulder (artist variant `walk_glance`, or a procedural head layer). Do not glance every cycle; that reads nervous-glitch.

### 4.3 Signature `custom_states`

| Name | Frames | FPS | Loop | Role |
|---|---|---|---|---|
| `sack_trot` | 10 | 14 | yes | Faster chase walk; leak ticks optional |
| `glance_startle` | 8 | 10 | no | Freeze, look back, dart-ready crouch |
| `acorn_hop` | 8 | 12 | no | Hop over a lip, sack lags then slaps on land |

**`glance_startle`:** 1–2 skid squash, 3–5 held look-back (ears up, sack still swinging — overlapping action), 6–8 crouch to burst. Chain: `glance_startle` → `sack_trot` or `walk`.

---

## 5. Chibi-Totoro (`chibi_totoro`) — dart, freeze, burst

Reference: tiny white “walking head,” miniature tan bundle, timid eyes.

**Personality of motion:** prey-cute. Rapid hops, sudden statue pauses, ghost-light landings. Futaki/Miyazaki rule: **stretch and compress every third step.**

### 5.1 Body mechanics

Almost no torso. Locomotion is head + ears + tiny feet. Gait is a hop-walk: contact, squash, stretch tall, airborne speck. Every third step, exaggerate the stretch (taller ears, longer body) then the next contact squash harder. Freeze: ears bolt upright, body becomes a still icon, only a blink or pupil dart remains. Then a burst of 2–3 hops.

Translucent/ghost gag: optional 70–85% opacity on `peek` or a custom `fade_sneak`. Keep the silhouette readable.

### 5.2 Core state specs

| State | Frames | FPS | Loop | Dir | Intent |
|---|---|---|---|---|---|
| `idle` | 8 | 8 | yes | no | Tiny breath, ear flicks, timid look |
| `walk` | 9 | 12 | yes | yes | 3-step hop cycle with third-step stretch |
| `sit` | 8 | 6 | yes | no | Perched ball, ears scan |
| `grab` | 6 | 12 | yes | no | Light dangle, frantic tiny kicks |
| `fall` | 8 | 12 | yes | no | Fluttery drop, ears parachute a little |
| `land` | 6 | 14 | no | no | Bouncy squash, high rebound |
| `peek` | 8 | 8 | yes | yes | Ears first, then eyes; may freeze |
| `react` | 8 | 14 | no | no | Startle freeze then hop |
| `sleep` | 8 | 4 | yes | no | Curled comma, tiny breath |

#### `walk` — 9 frames @ 12 fps (three hops; third is special)

| Fr | Step | Action |
|---|---|---|
| 1 | 1 contact | squash, ears down |
| 2 | 1 up | small stretch, hop |
| 3 | 1 air | compact ball |
| 4 | 2 contact | squash |
| 5 | 2 up | small stretch |
| 6 | 2 air | compact |
| 7 | 3 contact | deeper squash (anticipation for the odd step) |
| 8 | 3 stretch | **tall stretch**, ears long — the Futaki accent |
| 9 | 3 air / land prep | overshoot tall, then loop to contact squash |

Bundle bounces 1 frame late and is allowed to overshoot above the head on the tall step.

### 5.3 Signature `custom_states`

| Name | Frames | FPS | Loop | Role |
|---|---|---|---|---|
| `statue_freeze` | 6 | 8 | yes | Ears upright, body locked, pupil dart / blink only |
| `burst_scurry` | 8 | 16 | yes | Maximum dart after a freeze |
| `fade_sneak` | 8 | 8 | yes | Semi-transparent walk; Mei-under-the-porch energy |

**`statue_freeze`:** frames 1–2 snap to attention, 3–6 hold with only eye life. This is the chase “is it a rabbit?” beat. Chain: `walk` → `statue_freeze` → `burst_scurry`.

**Idle weights suggestion:** more `peek` and `statue_freeze` than Oh-Totoro; less `sit`.

---

## 6. Susuwatari (`susuwatari`) — elastic soot

Reference: three round black fuzzballs, white eyes, no visible limbs in the companion sheet. Film also allows thin stick limbs for work; desktop companion can keep the ball silhouette and imply hops.

**Personality of motion:** chaotic-cute, springy, curious. Acting is almost entirely **eyes + squash**.

### 6.1 Body mechanics

- Body is a circle that becomes an oval on hop: stretch in air, squash on land. Area conserved.
- Bristles oscillate; they are the fur equivalent of whiskers. On hop they trail; on land they splay.
- Eyes: large whites, pupils **independent**. One pupil can look at the cursor while the other lags. Blink can be one eye.
- Locomotion mix: scurry hops (default walk), hover-bob (idle/float), scatter (react).
- Cluster: optional second and third sprite in idle/sleep, slightly desynced hops so they never lockstep.
- Konpeito: a tiny star candy can sit in a custom carry; *Spirited Away* flavor, useful for `react`.

### 6.2 Core state specs

| State | Frames | FPS | Loop | Dir | Intent |
|---|---|---|---|---|---|
| `idle` | 8 | 10 | yes | no | Hover-bob, bristle shimmer, pupil life |
| `walk` | 8 | 14 | yes | yes | Squash-stretch hop scurry |
| `sit` | 8 | 8 | yes | no | Perched bob on a ledge, eyes scan |
| `grab` | 6 | 12 | yes | no | Pinched ball, bristles panic, eyes wide |
| `fall` | 8 | 12 | yes | no | Flutter hover-fall, not a rock drop |
| `land` | 6 | 16 | no | no | Hard squash, bristle splay, rebound |
| `peek` | 8 | 10 | yes | yes | Eyes + bristle fringe around edge |
| `react` | 8 | 14 | no | no | Scatter-pop then reform |
| `sleep` | 8 | 5 | yes | no | Dimmer eyes, slow breath squash |

#### `walk` — 8 frames @ 14 fps (one hop)

| Fr | Phase | Shape | Eyes / bristles |
|---|---|---|---|
| 1 | anticipation | squash wide | pupils down |
| 2 | launch | stretch tall | bristles trail down |
| 3 | air peak | tall oval | pupils forward |
| 4 | fall | still stretched | bristles up |
| 5 | contact | max squash | eyes squash with body |
| 6 | rebound | overshoot tall | bristles splay |
| 7 | settle | mid squash | pupils recover |
| 8 | ready | near round | loop |

#### `idle` hover-bob — 8 frames @ 10 fps

Vertical sine ~3–5 px. Frame 4 peak. Pupils drift. One blink on frame 7. Bristles never freeze: 1 px shimmer.

### 6.3 Signature `custom_states`

| Name | Frames | FPS | Loop | Role |
|---|---|---|---|---|
| `hover_bob` | 8 | 8 | yes | Stronger float; use when “airborne idle” on a window |
| `scatter_reform` | 10 | 12 | no | Burst into 3 puffs, then snap back to one body |
| `candy_carry` | 8 | 12 | yes | Hop with a konpeito star; excited clustering eyes |

**`scatter_reform`:** 1–3 explode outward (still one sprite cell: draw 3 small puffs), 4–6 hang as specks (ma), 7–10 reform with a squash. Chain back to `idle`.

**Soot sleep:** eyes half-lidded, not fully human lids. Breath is a slow squash, 5 fps.

---

## 7. Mapping `<model-viewer>` animation concepts to a 2D companion

Source: [modelviewer.dev/examples/animation](https://modelviewer.dev/examples/animation/) and the model-viewer animation API (`autoplay`, `animationName`, `timeScale`, `play({ repetitions, pingpong })`, `currentTime`, `finished`, `animationCrossfadeDuration` default **300 ms**, `appendAnimation(name, { weight, timeScale, repetitions, fade, pingpong })`).

LinkClick is a sprite overlay, not a glTF viewer. The mapping is conceptual and should drive engine behavior.

### 7.1 Autoplay & continuous motion

`<model-viewer autoplay>` means the model is never a frozen first frame.

**2D rule:** after load, play `idle` (or `sleep` in Nap). A paused companion still shows a living loop. `timeScale = 0` is the only true freeze, and it should be rare (debug). Sleep is slow motion, not a still.

Procedural layers (breath, blink, bristle) keep running even when the sprite clip is on a held key.

### 7.2 Selecting animations (`animationName`)

`animationName` picks the active clip from `availableAnimations`.

**2D rule:** `animationName` ≡ behavior `state`. Core 9 plus customs:

| model-viewer | LinkClick |
|---|---|
| `animationName = "Running"` | `transition("walk")` |
| `availableAnimations` | core states ∪ `custom_states` |
| missing name → first clip | missing state → `idle` |

Custom names stay snake_case: `yawn_roar`, `statue_freeze`, `scatter_reform`.

### 7.3 Control speed (`timeScale`)

The demo cycles `timeScale` through `1, 2, 0.5, -1`. Negative scale is reverse playback.

**2D uses:**

| Use | timeScale |
|---|---|
| Default | `1.0` |
| Sleep / ma hold | `0.55–0.75` on idle secondaries; sleep clip already low fps |
| Walk velocity couple | `clamp(speed / preset.walk_speed, 0.7, 1.35)` so feet match travel |
| Fall speed couple | faster fall → slightly higher fall fps, cap 1.4 |
| Energy | Chibi burst `1.25`; Oh-Totoro never above `1.1` |
| Ping-pong breath | `play({ pingpong: true })` **or** negative scale on a  half-breath clip |
| Reverse | use sparingly: leaf settle, sack return. Do not reverse a walk cycle; feet will moonwalk wrong |

Breath and sway are ideal ping-pong or sine layers. Walk is not.

### 7.4 Play once (`repetitions: 1`, `currentTime = 0`, `finished`)

The demo resets `currentTime = 0` because a finished clip clamps on the last frame, then chains on `finished`.

**2D chains (always reset to frame 0):**

| Trigger | Chain |
|---|---|
| Throw lands | `land` → `settle` (optional custom) → `idle` |
| Click / pet | `react` → previous posture |
| Nap | `yawn_roar` → `sleep` |
| Oh-Totoro joy | `rain_listen` → `happy_bounce` → `idle` |
| Chibi spotted | `statue_freeze` → `burst_scurry` → `walk` |
| Soot startled | `scatter_reform` → `idle` |
| Chu startled | `glance_startle` → `sack_trot` |

`finished` must fire even if the overlay hitches; clamp on last frame until the chain consumes it.

### 7.5 Crossfade (`animation-crossfade-duration`)

model-viewer default is **300 ms**. Instant `animationName` swaps snap.

**2D rule:** never hard-cut silhouettes. Crossfade is eased alpha **and** anchor interpolation (`foot_y` / `sit_y` / `grab_point`).

| Transition | Duration | Ease |
|---|---|---|
| idle ↔ walk | 180–240 ms | ease-in-out |
| idle ↔ sit | 280–360 ms | ease-in-out |
| any → grab | 80–120 ms | ease-out (pickup must feel immediate) |
| grab → fall | 60–100 ms | linear |
| fall → land | 40–80 ms | ease-in (impact) |
| land → idle | 200–280 ms | ease-out |
| idle → sleep | 400–600 ms | ease-in-out (ma) |
| Chibi freeze snaps | 60–90 ms | ease-out (the freeze *is* the gag) |
| Soot scatter | 50–80 ms | linear |

During crossfade, keep the outgoing clip’s secondaries decaying rather than popping off.

### 7.6 Append animation (`appendAnimation(name, { weight })`)

The demo blends several clips at once with per-clip weights. This is the right model for **procedural layers on top of sprite clips**.

Recommended layer stack (weights 0–1):

| Layer | What it does | Typical weight |
|---|---|---|
| `L_clip` | Current sprite strip | 1.0 (base) |
| `L_breath` | Squash-stretch belly / ball | 0.35–0.85 |
| `L_blink` | Lids / soot lids | 1.0 when firing, else 0 |
| `L_ear` | Ear spring / Chibi ear bolt | 0.4–0.8 |
| `L_whisker` | Whisker or bristle quiver | 0.3–0.6 |
| `L_prop` | Leaf / sack / candy follow-through | 0.5–0.9 |
| `L_lean` | Velocity lean | 0.2–0.5 |
| `L_grab_swing` | Pendulum from cursor velocity | 0.6–1.0 in grab |
| `L_land_spring` | Extra squash from impact speed | 0.0–1.0 on land |
| `L_walk_bounce` | Extra Y bob coupled to walk phase | 0.25–0.55 |
| `L_jitter` | Soot chaos / Chibi tremble | 0.1–0.4 |

`appendAnimation` options to mirror:

- `weight` — layer strength
- `timeScale` — layer can run at a different rate than the clip (breath slower than walk)
- `repetitions` — blink is one-shot; breath is infinite
- `fade` — layer fade-in on state change
- `pingpong` — breath and hover

If a layer and a clip fight (leaf already drawn in the fall strip), lower `L_prop` rather than drawing twice at full strength.

**Implementation sketch (engine, not this task):** composite order = clip frame, then additive offsets for Y/scale, then overlay drawings (lids, extra bristle). Keep Pillow-only if possible: pre-baked blink frames plus runtime scale/offset is enough for v1.

---

## 8. Base animation presets

Presets are engine parameter packs. Characters pick one; artists still draw character-specific strips.

### 8.1 `default`

Balanced Link-like companion. Use only as a fallback.

| Param | Value |
|---|---|
| crossfade_ms | 240 |
| walk_speed_px_s | 58 |
| gravity_scale | 1.00 |
| hop_vx | 110 |
| breath_weight | 0.40 |
| lean_weight | 0.30 |
| land_spring | 0.50 |
| timeScale idle/walk/fall | 1.0 / 1.0 / 1.0 |
| blink_interval_s | 3.5 |

### 8.2 `heavy_plush` — Oh-Totoro

| Param | Value |
|---|---|
| crossfade_ms | 320 |
| walk_speed_px_s | 32 |
| gravity_scale | 1.18 |
| hop_vx | 70 |
| terminal_velocity_scale | 0.82 (leaf drag) |
| breath_weight | 0.85 |
| breath_hz | 0.32 |
| ear_weight | 0.70 |
| whisker_weight | 0.45 |
| prop_weight (leaf) | 0.80 |
| lean_weight | 0.22 |
| grab_swing | 0.90 |
| land_spring | 0.75 |
| walk_bounce | 0.40 |
| jitter | 0.00 |
| timeScale idle/walk/fall/sleep | 0.85 / 0.90 / 0.75 / 0.70 |
| walk timeScale curve | `0.8 + 0.25 * speed_norm` |
| blink_interval_s | 4.5 |
| land_impact_threshold | 100 |

### 8.3 `energetic_waddle` — Chu-Totoro

| Param | Value |
|---|---|
| crossfade_ms | 200 |
| walk_speed_px_s | 52 |
| gravity_scale | 1.05 |
| hop_vx | 100 |
| breath_weight | 0.50 |
| breath_hz | 0.45 |
| ear_weight | 0.55 |
| prop_weight (sack) | 0.90 |
| lean_weight | 0.38 |
| grab_swing | 0.70 |
| land_spring | 0.55 |
| walk_bounce | 0.50 |
| jitter | 0.08 |
| timeScale idle/walk/fall | 1.0 / 1.10 / 1.0 |
| walk timeScale curve | `0.9 + 0.35 * speed_norm` |
| blink_interval_s | 3.0 |

### 8.4 `darting_hop` — Chibi-Totoro

| Param | Value |
|---|---|
| crossfade_ms | 120 |
| freeze_crossfade_ms | 70 |
| walk_speed_px_s | 64 |
| burst_speed_px_s | 92 |
| gravity_scale | 0.88 |
| hop_vx | 130 |
| breath_weight | 0.35 |
| breath_hz | 0.70 |
| ear_weight | 0.85 |
| prop_weight (bundle) | 0.75 |
| lean_weight | 0.45 |
| grab_swing | 0.55 |
| land_spring | 0.80 |
| walk_bounce | 0.65 |
| jitter | 0.15 |
| timeScale idle/walk/burst/fall | 1.0 / 1.15 / 1.30 / 1.10 |
| blink_interval_s | 2.4 |
| opacity_sneak | 0.78 |

### 8.5 `soot_scurry` — Susuwatari

| Param | Value |
|---|---|
| crossfade_ms | 90 |
| walk_speed_px_s | 70 |
| gravity_scale | 0.62 |
| hop_vx | 140 |
| terminal_velocity_scale | 0.55 (hover fall) |
| breath_weight | 0.60 (squash breath) |
| breath_hz | 0.90 |
| bristle_weight | 0.80 |
| pupil_weight | 1.00 |
| lean_weight | 0.50 |
| grab_swing | 0.40 |
| land_spring | 0.95 |
| walk_bounce | 0.85 |
| jitter | 0.35 |
| timeScale idle/walk/fall | 1.05 / 1.20 / 0.90 |
| blink_interval_s | 1.8 (independent eyes) |
| hover_amp_px | 4 |

### 8.6 Per-character assignment

| Character | Preset | `default_scale` hint | Notes |
|---|---|---|---|
| `totoro` | `heavy_plush` | 0.85–1.00 | Largest desktop presence |
| `chu_totoro` | `energetic_waddle` | 0.70–0.80 | Mid size |
| `chibi_totoro` | `darting_hop` | 0.55–0.65 | Small, quick |
| `susuwatari` | `soot_scurry` | 0.70–0.90 of its 96 px cell | Tiny; scale up so eyes read |

### 8.7 Suggested `idle_weights`

```json
{
  "totoro":        { "idle": 5.0, "walk": 2.0, "sit": 2.5, "peek": 0.8, "rain_listen": 1.2 },
  "chu_totoro":    { "idle": 3.0, "walk": 4.0, "sit": 1.5, "peek": 1.2, "sack_trot": 1.5 },
  "chibi_totoro":  { "idle": 2.5, "walk": 3.0, "sit": 1.0, "peek": 2.0, "statue_freeze": 1.8 },
  "susuwatari":    { "idle": 3.0, "walk": 4.0, "sit": 1.0, "peek": 1.5, "hover_bob": 2.0 }
}
```

Hop chance can stay near the engine default; Oh-Totoro hops less often and lower.

---

## 9. Artist guide — fluid, organic, not rigid

### 9.1 Draw motion, not a turnaround pasted on a bounce

The Link turnaround (`Totoro/turnaround example.jpg`) is a model-sheet discipline reference only: consistent volumes across views. Totoro motion sheets should be **exposure sheets**, not beauty poses.

For every key:

1. Block the **center of gravity** first (Oh-Totoro: low, inside the belly).
2. Draw the contact or airborne silhouette.
3. Only then add ears, whiskers, leaf/sack, eyes.

### 9.2 Arcs

Hands, ears, leaf tips, sack corners, and soot hops travel on **arcs**. A leaf that moves in a straight vertical line looks mechanical. Walk paths of the head are shallow figure-eights or bouncing arcs, never a locked horizon.

### 9.3 Squash and stretch by mass

| Character | Squash language |
|---|---|
| Oh-Totoro | Wide, low, slow. Belly spreads. Recovery is heavy. |
| Chu-Totoro | Medium squash, quicker rebound, sack adds a second squash. |
| Chibi-Totoro | Tall stretch on the third step; compact ball in air. |
| Soot | Extreme: circle → pancake → oval. This is their walk. |

Never squash the eyes into unreadable slits except on soot land frames, and even then keep the whites visible.

### 9.4 Overlapping action and follow-through

If the body stops on frame N:

- ears still moving on N+1 and N+2,
- whiskers/bristles on N+1 to N+3,
- leaf/sack on N+2 to N+4.

A walk cycle whose ears hit the same key as the feet will look like a cardboard cutout.

### 9.5 Staggered phases

Do not key every part on the same frame numbers.

Example Oh-Totoro walk: feet contact on 1 and 6; belly down on 2 and 7; ears down on 3 and 8; leaf down on 4 and 9.

Example soot: body squash on 5; bristle splay on 6; pupils recover on 7.

### 9.6 Eyes and blinks

- Oh-Totoro: slow blinks, lids heavy. Pupils small and kind. Crescent grin can squash the eyes.
- Chu: quicker blinks, pupils lead the glance.
- Chibi: big timid eyes; freeze is sold by pupils, not by extra limbs.
- Soot: **pupils are the face.** Draw independent pupil offsets. Blink one eye. Catchlights stay simple.

Blinks are 2 frames closed at the character’s fps, or a procedural lid. Never hold a blink.

### 9.7 Holds and ma

After a strong pose (yawn peak, freeze, rain-listen eye widen), **hold**. Ghibli weight lives in the hold. Add only micro secondaries during the hold.

### 9.8 Line and volume

Sato’s lesson: few lines, honest volume. Keep Sato-simple contours so squash reads. Belly chevrons on Oh-Totoro must ride the squash (they compress with the cream shape). Chu has simpler belly marks; do not copy Oh-Totoro’s three chevrons at full size.

Soot fuzz: do not outline every bristle. Use a soft fringe and 6–10 oscillating spikes, like the film’s tapped cel edge.

### 9.9 Props

- **Leaf:** stem is flexible; canopy is a shallow bowl. Grip stays in the paw; the leaf does the acting.
- **Sack:** tan, heavy at the bottom, lags the shoulder. Optional 1-px acorn leak on Chu trot, not every frame.
- **Chibi bundle:** tiny, high bounce.
- **Konpeito:** one star, readable at small scale, only on `candy_carry`.

### 9.10 Loop hygiene

First and last frames must match energy, not necessarily be identical drawings if secondaries are mid-lag — but foot contacts and belly height must loop without a pop. Export a looping GIF/APNG at the specified fps before packing the strip.

### 9.11 What “rigid” looks like (reject these)

- Idle that only translates the whole sprite up and down.
- Walk with no squash and locked ears.
- Fall as a rotating sticker.
- Grab with frozen legs.
- Sleep with a 1-pixel bob and no belly.
- Soot walk with a bouncing circle and frozen pupils.
- Cross-state snaps with no overlapping settle.

### 9.12 Suggested production order

1. Model sheet + anchors (`foot_y`, `sit_y`, `grab_point`, `peek_edge_x`).
2. `idle` and `sleep` (prove breath).
3. `walk` (prove weight).
4. `fall` / `land` / `grab`.
5. `sit` / `peek` / `react`.
6. Signature customs.
7. Secondary-only overlays (blink, whisker) if the engine will layer them.

---

## 10. Anchor recommendations (source pixels)

Measure on the approved model sheet; these are starting targets.

| Character | Frame | `foot_y` | `sit_y` | `grab_point` | `peek_edge_x` |
|---|---|---|---|---|---|
| `totoro` | 256² | 238 | 168 | `[128, 92]` | 78 |
| `chu_totoro` | 192² | 176 | 124 | `[96, 70]` | 58 |
| `chibi_totoro` | 160² | 146 | 108 | `[80, 58]` | 48 |
| `susuwatari` | 96² | 84 | 62 | `[48, 40]` | 30 |

Grab Oh-Totoro at the upper chest, not the geometric center: the belly hanging below the cursor is the plush gag.

---

## 11. Quick spec cards

### Oh-Totoro

Heavy, slow, leaf, belly. Walk 12f/8fps. Sleep 12f/4fps. Customs: `yawn_roar`, `rain_listen`, `happy_bounce`. Preset `heavy_plush`. Crossfade ~320 ms. Walk ~32 px/s.

### Chu-Totoro

Sack, trot, glance. Walk 10f/12fps. Customs: `sack_trot`, `glance_startle`, `acorn_hop`. Preset `energetic_waddle`. Crossfade ~200 ms. Walk ~52 px/s.

### Chibi-Totoro

Third-step stretch, freeze, burst. Walk 9f/12fps. Customs: `statue_freeze`, `burst_scurry`, `fade_sneak`. Preset `darting_hop`. Crossfade ~120 ms (freeze ~70). Walk ~64 px/s, burst ~92.

### Susuwatari

Eyes, bristles, hop squash. Walk 8f/14fps. Customs: `hover_bob`, `scatter_reform`, `candy_carry`. Preset `soot_scurry`. Crossfade ~90 ms. Walk ~70 px/s. Gravity ~0.62.

---

## 12. Sources

- Hayao Miyazaki, *My Neighbor Totoro* (1988); Nausicaa.net synopsis and English script notes (bus stop, chase, sleep, flight, roar).
- *The Art of My Neighbor Totoro* / Part 2: Totoro mass quote; soot-sprite tapping technique; germination drum-dance; flight chest-puff; rescue inhale-and-roar.
- Production note on Makiko Futaki / Chibi-Totoro: stretch-and-compress every third step (archived via Sakugabooru post 28109 / Ghibli staff recollection).
- Yoshiharu Sato as supervising animator; opening walk without backgrounds (production commentary).
- Jennifer Yuh Nelson and Tomm Moore on the bus-stop scene; Brenda Chapman on Mei following the small Totoro (Vulture, 2024).
- Miyazaki on *ma* (Ebert interview) and on running poses (*Starting Point: 1979–1996*).
- Timing culture: Miyazaki twos/threes discussion (Weeblytics drawing-count study); Animator’s Buffet on *ma* in the Totoro bus stop.
- Susuwatari design and motion: film + Wikipedia summary (hover, thin limbs, dissolve).
- Google model-viewer animation examples and API: autoplay, `animationName`, `timeScale`, `play({ repetitions })`, `finished`, `animationCrossfadeDuration`, `appendAnimation({ weight })`.
- LinkClick schema 1.0, Link pack defaults, 30 FPS overlay, walk/gravity constants (local repo observation).

---

## 13. Out of scope for this file

This research does not author sprites, `character.json` packs, or engine code. Next production steps are model sheets, exposure sheets, and a fluid playback layer that can honor the presets in §8 without changing the nine-state contract.
