import os
import json

BASE = "totoro_behaviours"

BEHAVIOURS = {
    "big_totoro": [
        ("01_jump_leaf_delay", "Jump with Delayed Leaf Drop", "action"),
        ("02_jump_leaf_grab", "Jump & Impatient Leaf Catch", "story"),
        ("03_bus_stop_mega_jump", "Bus-Stop Mega Stomp Jump", "action"),
        ("04_umbrella_open_wonder", "Umbrella Open & Rain Wonder", "story"),
        ("05_umbrella_bounce_giggle", "Umbrella Hold-Up & Rosy Giggle", "action"),
        ("06_umbrella_spin_twirl", "Umbrella Pinwheel Spin", "action"),
        ("07_umbrella_balance_wobble", "Funny Umbrella Balance Trick", "story"),
        ("08_umbrella_wind_flip", "Funny Umbrella Wind Gust & Flip", "story"),
        ("09_umbrella_parachute_float", "Umbrella Parachute Glide", "story"),
        ("10_umbrella_peekaboo", "Funny Umbrella Peek-a-Boo", "story"),
        ("11_seed_growth_dance", "Seed-Growing Ritual Dance", "action"),
        ("12_ecstatic_roar_laugh", "Ecstatic Giant Roar & Laugh", "story"),
        ("13_curious_ear_twitch", "Curious Ear-Twitch & Head Tilt", "story"),
        ("14_belly_pat_stretch", "Happy Belly Pat & Cozy Yawn", "story"),
        ("15_happy_spin_hover", "Joyful Twirl & Hover Hop", "action"),
    ],
    "chu_totoro": [
        ("01_jump_joy_hop", "Playful Big Kid Jump", "action"),
        ("02_jump_leaf_delay", "Jump with Delayed Head Leaf", "action"),
        ("03_jump_leaf_grab", "Jump & Impatient Leaf Snatch", "story"),
        ("04_ball_bounce_dribble", "Playful Ball Dribbling", "action"),
        ("05_ball_toss_catch", "High Ball Toss & Catch", "action"),
        ("06_ball_nose_balance", "Funny Ball Snout Balance", "story"),
        ("07_ball_kick_chase", "Playful Ball Kick & Hop", "action"),
        ("08_leaf_hat_wobble", "Funny Giant Leaf Hat Play", "story"),
        ("09_leaf_toss_chase", "Floating Leaf Toss & Catch", "story"),
        ("10_leaf_fan_wind", "Playful Leaf Fanning", "action"),
        ("11_leaf_parachute_hop", "Mini Leaf Parachute Jump", "story"),
        ("12_ocarina_happy_dance", "Ocarina Jig & Foot Tap", "action"),
        ("13_seed_growth_dance", "Kid Seed-Growing Dance", "action"),
        ("14_curious_peek_giggle", "Curious Kid Peek & Giggle", "story"),
        ("15_excited_spin_tumble", "Joyful Dizzy Spin & Wobble", "action"),
    ],
    "chibi_totoro": [
        ("01_jump_boing_hop", "Tiny Boing-Boing Kid Jump", "action"),
        ("02_jump_leaf_delay", "Jump with Delayed Leaf Drop", "action"),
        ("03_jump_leaf_grab", "Jump & Tiny Leaf Grab", "story"),
        ("04_ball_roll_push", "Rolling & Pushing the Ball", "action"),
        ("05_ball_sit_bounce", "Funny Ball Balance & Hop Off", "story"),
        ("06_ball_toss_bonk", "Playful Ball Toss & Head Boop", "story"),
        ("07_ball_kick_tumble", "Tiny Ball Kick & Hop", "action"),
        ("08_leaf_peekaboo_hide", "Leaf Umbrella Peek-a-Boo", "story"),
        ("09_leaf_helicopter_twirl", "Leaf Helicopter Spin", "action"),
        ("10_leaf_catch_flutter", "Chasing a Fluttering Leaf", "story"),
        ("11_leaf_slide_play", "Leaf Cushion Bounce & Wiggle", "action"),
        ("12_acorn_juggle_play", "Acorn Sack Spill & Catch", "story"),
        ("13_seed_growth_dance", "Tiny Seed-Growing Dance", "action"),
        ("14_curious_tilt_blink", "Curious Wide-Eyed Tilt & Blink", "story"),
        ("15_invisible_pop_surprise", "Disappearing Poof & Peek-a-Boo", "story"),
    ],
}

def main():
    os.makedirs(BASE, exist_ok=True)
    for char, anims in BEHAVIOURS.items():
        cdir = os.path.join(BASE, char)
        os.makedirs(cdir, exist_ok=True)
        for slug, label, pacing in anims:
            adir = os.path.join(cdir, slug)
            for sub in ("raw", "keyframes", "frames"):
                os.makedirs(os.path.join(adir, sub), exist_ok=True)
    manifest_path = os.path.join(BASE, "manifest.json")
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(BEHAVIOURS, f, indent=2)
    print(f"Created {BASE} folder structure for {sum(len(v) for v in BEHAVIOURS.values())} animations (15 x 3 characters).")

if __name__ == "__main__":
    main()
