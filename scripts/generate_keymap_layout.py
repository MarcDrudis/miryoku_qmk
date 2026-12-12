#!/usr/bin/env python3
"""
Render a keyboard-layout PDF (or PNG) straight from Miryoku QMK config.

For every layer in MIRYOKU_LAYER_LIST it draws the 4x12 ortholinear Planck
(48 keys), showing WHAT each layer is for and HOW YOU GET THERE.
Re-run after editing users/manna-harbour_miryoku/custom_config.h and the
diagram regenerates from source.

    python3 scripts/generate_keymap_layout.py                  # -> keymap-diagram.pdf
    python3 scripts/generate_keymap_layout.py --out layout.png # single tall PNG

Only dependency is Pillow (pip install pillow).
"""

import argparse
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# How a raw QMK binding token becomes a legend. (main label, hold label, kind)
# kind drives colour: '' plain, 'mod' hold=modifier, 'lt' hold=layer,
# 'tog' layer switch/toggle, 'boot' bootloader, 'trns' passthrough, 'none' unused.
# ---------------------------------------------------------------------------

MACROS = {
    "KC_NO": ("", "", "none"),
    "U_NP": ("", "", "none"),
    "U_NA": ("", "", "none"),
    "U_NU": ("", "", "none"),
    "U_UND": ("UNDO", "", ""),
    "U_CUT": ("CUT", "", ""),
    "U_CPY": ("COPY", "", ""),
    "U_PST": ("PASTE", "", ""),
    "U_RDO": ("REDO", "", ""),
    "CW_TOGG": ("CAPS", "word", ""),
    "OU_AUTO": ("OUT", "auto", "tog"),
    "RGB_TOG": ("RGB", "tog", "tog"),
    "RGB_MOD": ("RGB", "mod", ""),
    "RGB_HUI": ("HUE+", "", ""),
    "RGB_SAI": ("SAT+", "", ""),
    "RGB_VAI": ("VAL+", "", ""),
}

# KC_<CODE> -> label
KP = {
    "QUOT": "'", "COMM": ",", "DOT": ".", "SLSH": "/", "SCLN": ";", "COLN": ":",
    "GRV": "`", "TILD": "~", "BSLS": "\\", "PIPE": "|", "MINS": "−",
    "UNDS": "_", "EQL": "=", "PLUS": "+", "LBRC": "[", "RBRC": "]",
    "LCBR": "{", "RCBR": "}", "LPRN": "(", "RPRN": ")", "AMPR": "&", "ASTR": "*",
    "DLR": "$", "PERC": "%", "CIRC": "^", "EXLM": "!", "AT": "@", "HASH": "#",
    "SPC": "SPC", "ENT": "RET", "BSPC": "BSP", "DEL": "DEL", "ESC": "ESC",
    "TAB": "TAB", "CAPS": "CAPS", "INS": "INS", "HOME": "HOME", "END": "END",
    "PGUP": "PGUP", "PGDN": "PGDN", "LEFT": "←", "RGHT": "→",
    "UP": "↑", "DOWN": "↓", "PSCR": "PSCR", "SCRL": "SLCK",
    "PAUS": "BRK", "APP": "APP",
    "MPRV": "PREV", "MNXT": "NEXT", "VOLD": "VOL−", "VOLU": "VOL+",
    "MSTP": "STOP", "MPLY": "PLAY", "MUTE": "MUTE",
    "LGUI": "LGUI", "LALT": "LALT", "LCTL": "LCTRL", "LSFT": "LSHFT",
    "RSFT": "RSHFT", "ALGR": "RALT",
    "BTN1": "MB1", "BTN2": "MB2", "BTN3": "MB3",
    "MS_L": "MS←", "MS_R": "MS→", "MS_U": "MS↑", "MS_D": "MS↓",
    "WH_L": "WH←", "WH_R": "WH→", "WH_U": "WH↑", "WH_D": "WH↓",
}
for _c in "QWERTYUIOPASDFGHJKLZXCVBNM0123456789":
    KP[_c] = _c
for _n in range(1, 13):
    KP[f"F{_n}"] = f"F{_n}"

MOD_HOLD = {
    "LGUI_T": "LGUI",
    "LALT_T": "LALT",
    "LCTL_T": "LCTRL",
    "LSFT_T": "LSHFT",
    "RSFT_T": "RSHFT",
    "ALGR_T": "RALT",
}

LAYER_SHORT = {
    "BASE": "BASE",
    "GAME": "GAME",
    "GNUM": "GNUM",
    "EXTRA": "EXTRA",
    "TAP": "TAP",
    "BUTTON": "BUTTON",
    "NAV": "NAV",
    "MOUSE": "MOUSE",
    "MEDIA": "MEDIA",
    "NUM": "NUM",
    "SYM": "SYM",
    "FUN": "FUN",
}


def kp_label(code):
    code = code.strip()
    if code.startswith("KC_"):
        code = code[3:]
    return KP.get(code, code)


def render_binding(tok, passthrough_tok=None):
    """tok is a QMK keycode token, e.g. 'LGUI_T(KC_A)'. -> (main, hold, kind)"""
    tok = tok.strip()
    if tok in MACROS:
        return MACROS[tok]

    if tok == "KC_TRNS":
        if passthrough_tok and passthrough_tok not in ("KC_NO", "KC_TRNS", "U_NP", "U_NA", "U_NU"):
            base_main, base_hold, base_kind = render_binding(passthrough_tok)
            if base_kind == "lt" and base_hold == "hold":
                return (base_main, "held", "trns")
            if base_main:
                return (base_main, "▽", "trns")
        return ("▽", "", "trns")

    if tok.startswith("KC_"):
        return (kp_label(tok), "", "")

    # Mod-tap: LGUI_T(KC_A)
    m = re.match(r"^([A-Z0-9_]+_T)\(([^)]+)\)$", tok)
    if m:
        mod_fn, key = m.group(1), m.group(2)
        return (kp_label(key), MOD_HOLD.get(mod_fn, mod_fn), "mod")

    # Layer-tap: LT(U_NAV, KC_SPC)
    m = re.match(r"^LT\(U_([A-Z0-9_]+)\s*,\s*([^)]+)\)$", tok)
    if m:
        layer, key = m.group(1), m.group(2)
        return (kp_label(key), LAYER_SHORT.get(layer, layer), "lt")

    # Momentary layer: MO(U_GNUM)
    m = re.match(r"^MO\(U_([A-Z0-9_]+)\)$", tok)
    if m:
        layer = m.group(1)
        return (LAYER_SHORT.get(layer, layer), "hold", "lt")

    # Tap dance: TD(U_TD_BOOT) or TD(U_TD_U_BASE)
    m = re.match(r"^TD\(([^)]+)\)$", tok)
    if m:
        td = m.group(1).strip()
        if td == "U_TD_BOOT":
            return ("BOOT", "2x tap", "boot")
        if td.startswith("U_TD_U_"):
            target = td[len("U_TD_U_"):]
            return ("→" + LAYER_SHORT.get(target, target), "", "tog")
        return (td[:6], "", "tog")

    return (tok[:6], "", "")


# ---------------------------------------------------------------------------
# What each layer is for. Purpose is editorial; "reach" is derived from keymap.
# ---------------------------------------------------------------------------
PURPOSE = {
    "base": "Letters (QWERTY). Home-row mods GACS (hold A/S/D/F = Gui/Alt/Ctrl/Shift).",
    "game": "Full 48-key Planck gaming: WASD + outer TAB/SHIFT/CTRL, 2u-style SPC, BSPC/RET/RSFT, inverted-T arrows & →BASE.",
    "gnum": "Gaming numbers & F-keys: 1–0 top row, one-hand 6–0, F1–F12, audio, nav; A/S/D, mods & SPC pass through.",
    "extra": "Alternative alphas (Colemak-DH) with Miryoku home-row mods.",
    "tap": "Plain QWERTY with all home-row mods and layer-taps disabled.",
    "button": "Clipboard (undo/cut/copy/paste/redo) + mouse buttons on the thumbs.",
    "nav": "Arrows (vim h/j/k/l), Home/End/PgUp/PgDn, clipboard, caps-word.",
    "mouse": "Mouse cursor + wheel; mouse buttons on the thumbs.",
    "media": "RGB controls, volume/transport, output mode, layer switching.",
    "num": "Number pad and math symbols on the left hand.",
    "sym": "Shifted symbols on the left hand.",
    "fun": "Function keys F1–F12 and system keys.",
}


# ---------------------------------------------------------------------------
# Parse Miryoku QMK headers -> 48-key (4x12) token list per layer.
# ---------------------------------------------------------------------------
def extract_macros(text):
    """Parse multi-line #define NAME body macros from a C header."""
    # Strip // and /* ... */ comments
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"//.*", "", text)

    macros = {}
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^\s*#define\s+([A-Z0-9_]+)(?:\s+(.*))?$", line)
        if m:
            name = m.group(1)
            body = m.group(2) or ""
            while body.rstrip().endswith("\\") and i + 1 < len(lines):
                body = body.rstrip()[:-1] + " "
                i += 1
                body += lines[i]
            macros[name] = body.strip()
        i += 1
    return macros


def split_top_level_commas(body):
    """Split a C macro argument list by top-level commas (respecting parens)."""
    toks, cur, depth = [], [], 0
    for ch in body:
        if ch == "(":
            depth += 1
            cur.append(ch)
        elif ch == ")":
            depth -= 1
            cur.append(ch)
        elif ch == "," and depth == 0:
            tok = "".join(cur).strip()
            if tok:
                toks.append(tok)
            cur = []
        else:
            cur.append(ch)
    tok = "".join(cur).strip()
    if tok:
        toks.append(tok)
    return toks


def map_miryoku_to_ortho_4x12(toks40, extended_thumbs=True):
    """Map 40-token Miryoku layer to 48-key Planck ortho_4x12 grid."""
    if len(toks40) != 40:
        raise ValueError(f"Expected 40 Miryoku tokens, got {len(toks40)}")
    r0 = toks40[0:5] + ["KC_NO", "KC_NO"] + toks40[5:10]
    r1 = toks40[10:15] + ["KC_NO", "KC_NO"] + toks40[15:20]
    r2 = toks40[20:25] + ["KC_NO", "KC_NO"] + toks40[25:30]
    if extended_thumbs:
        r3 = ["KC_NO", "KC_NO", "KC_NO"] + toks40[32:38] + ["KC_NO", "KC_NO", "KC_NO"]
    else:
        r3 = ["KC_NO", "KC_NO"] + toks40[32:35] + ["KC_NO", "KC_NO"] + toks40[35:38] + ["KC_NO", "KC_NO"]
    return r0 + r1 + r2 + r3


def resolve_fallback_layer(name, custom_macros, alt_macros):
    """Resolve a layer not explicitly defined in custom_config.h via Miryoku defaults."""
    if name == "EXTRA":
        for opt in ("AZERTY", "BEAKL15", "COLEMAK", "COLEMAKDH", "COLEMAKDHK",
                    "DVORAK", "HALMAK", "WORKMAN", "QWERTY", "QWERTZ"):
            if f"MIRYOKU_EXTRA_{opt}" in custom_macros:
                return alt_macros.get(f"MIRYOKU_ALTERNATIVES_BASE_{opt}", "")
        return alt_macros.get("MIRYOKU_ALTERNATIVES_BASE_QWERTY", "")
    if name == "BASE":
        for opt in ("AZERTY", "BEAKL15", "COLEMAK", "COLEMAKDH", "COLEMAKDHK",
                    "DVORAK", "HALMAK", "WORKMAN", "QWERTY", "QWERTZ"):
            if f"MIRYOKU_ALPHAS_{opt}" in custom_macros:
                return alt_macros.get(f"MIRYOKU_ALTERNATIVES_BASE_{opt}", "")
        return alt_macros.get("MIRYOKU_ALTERNATIVES_BASE_COLEMAKDH", "")
    return alt_macros.get(f"MIRYOKU_ALTERNATIVES_{name}", "")


def parse_keymap(config_path, alternatives_path):
    custom_macros = extract_macros(Path(config_path).read_text())
    alt_macros = extract_macros(Path(alternatives_path).read_text()) if Path(alternatives_path).exists() else {}

    extended_thumbs = "MIRYOKU_MAPPING_EXTENDED_THUMBS" in custom_macros

    layer_list_body = custom_macros.get("MIRYOKU_LAYER_LIST", "")
    layer_defs = re.findall(r'MIRYOKU_X\(\s*([A-Z0-9_]+)\s*,\s*"([^"]+)"\s*\)', layer_list_body)
    if not layer_defs:
        sys.exit(f"No MIRYOKU_LAYER_LIST entries found in {config_path}")

    order = []
    layers = {}
    for ident, disp in layer_defs:
        raw = custom_macros.get(f"MIRYOKU_LAYER_{ident}")
        if not raw:
            raw = resolve_fallback_layer(ident, custom_macros, alt_macros)
        if not raw:
            print(f"  ! {ident}: definition not found, skipping", file=sys.stderr)
            continue

        toks = split_top_level_commas(raw)
        mapping = custom_macros.get(f"MIRYOKU_LAYERMAPPING_{ident}", "MIRYOKU_MAPPING")
        if mapping == "LAYOUT_ortho_4x12":
            if len(toks) != 48:
                print(f"  ! {ident}: expected 48 tokens for LAYOUT_ortho_4x12, got {len(toks)}", file=sys.stderr)
            grid = toks
        else:
            grid = map_miryoku_to_ortho_4x12(toks, extended_thumbs=extended_thumbs)

        layers[ident] = {
            "id": ident,
            "display": disp,
            "toks": grid,
            "full_grid": mapping == "LAYOUT_ortho_4x12",
        }
        order.append(ident)
    return order, layers


def compute_reach(layers):
    """Derive how each layer is reached from Base (and Game for GNUM)."""
    reach = {}
    if "BASE" in layers:
        for t in layers["BASE"]["toks"]:
            m = re.match(r"^LT\(U_([A-Z0-9_]+)\s*,\s*([^)]+)\)$", t.strip())
            if m:
                layer, key = m.group(1), m.group(2)
                reach.setdefault(layer, []).append(kp_label(key))
    game_reach = {}
    if "GAME" in layers:
        for t in layers["GAME"]["toks"]:
            m = re.match(r"^MO\(U_([A-Z0-9_]+)\)$", t.strip())
            if m:
                layer = m.group(1)
                game_reach[layer] = f"hold {LAYER_SHORT.get(layer, layer)} (from Game)"
    return reach, game_reach


# ---------------------------------------------------------------------------
# Drawing — matches MarcDrudis/zmk-corne-custom theme and layout structure.
# ---------------------------------------------------------------------------
THEME = {
    "bg": (20, 22, 26),
    "panel": (27, 30, 36),
    "key": (38, 42, 51),
    "key_edge": (13, 15, 18),
    "none": (32, 35, 42),
    "none_ink": (74, 78, 86),
    "trns": (30, 38, 45),
    "trns_edge": (54, 92, 96),
    "ink": (231, 230, 225),
    "soft": (146, 151, 161),
    "faint": (103, 108, 117),
    "mod": (110, 168, 222),
    "lt": (79, 199, 184),
    "tog": (177, 137, 230),
    "accent": (232, 163, 61),
}


def load_font(size, bold=False):
    if bold:
        candidates = [
            "/home/marc/.local/share/fonts/JetBrainsMonoNerd/JetBrainsMonoNerdFontMono-Bold.ttf",
            "/usr/share/fonts/jetbrains-mono-fonts/JetBrainsMono-Bold.ttf",
            "/usr/share/fonts/dejavu-sans-mono-fonts/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        ]
    else:
        candidates = [
            "/home/marc/.local/share/fonts/JetBrainsMonoNerd/JetBrainsMonoNerdFontMono-Regular.ttf",
            "/usr/share/fonts/jetbrains-mono-fonts/JetBrainsMono-Regular.ttf",
            "/usr/share/fonts/dejavu-sans-mono-fonts/DejaVuSansMono.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        ]
    for c in candidates:
        if Path(c).exists():
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


KEY = 58        # key cell size
GAP = 6
PAD = 34        # page padding
HDR = 58        # per-layer header height


def key_color(kind):
    return {
        "mod": THEME["mod"],
        "lt": THEME["lt"],
        "tog": THEME["tog"],
        "boot": THEME["accent"],
        "trns": THEME["lt"],
    }.get(kind)


def draw_key(d, x, y, binding, f_main, f_main_sm, f_hold, scale):
    main, hold, kind = binding
    radius = 8 * scale
    if kind == "none" or (not main and not hold):
        d.rounded_rectangle([x, y, x + KEY, y + KEY], radius=radius, fill=THEME["none"])
        d.text((x + KEY / 2, y + KEY / 2), "·", font=f_main,
               fill=THEME["none_ink"], anchor="mm")
        return

    if kind == "boot":
        fill = (54, 46, 34)
        edge = THEME["accent"]
        width = 2 * scale
        main_fill = THEME["accent"]
    elif kind == "trns":
        fill = THEME["trns"]
        edge = THEME["trns_edge"]
        width = max(1, scale)
        main_fill = THEME["lt"] if hold == "held" else THEME["soft"]
    elif kind == "tog":
        fill = THEME["key"]
        edge = THEME["key_edge"]
        width = max(1, scale)
        main_fill = THEME["tog"]
    else:
        fill = THEME["key"]
        edge = THEME["key_edge"]
        width = max(1, scale)
        main_fill = THEME["ink"]

    d.rounded_rectangle([x, y, x + KEY, y + KEY], radius=radius, fill=fill,
                        outline=edge, width=width)

    fm = f_main_sm if len(main) >= 6 else f_main
    if hold:
        d.text((x + KEY / 2, y + KEY * 0.36), main, font=fm, fill=main_fill, anchor="mm")
        hc = key_color(kind) or THEME["soft"]
        d.text((x + KEY / 2, y + KEY * 0.72), hold, font=f_hold, fill=hc, anchor="mm")
    else:
        d.text((x + KEY / 2, y + KEY / 2), main, font=fm, fill=main_fill, anchor="mm")


def board_width():
    return 12 * (KEY + GAP) - GAP


def reach_text(layer_id, reach, game_reach):
    if layer_id in reach:
        return f"reach: hold  {'  or  '.join(reach[layer_id])}"
    if layer_id in game_reach:
        return f"reach: {game_reach[layer_id]}"
    if layer_id == "BASE":
        return "default layer"
    if layer_id == "GAME":
        return "reach: double-tap →GAME (next to →BASE on any layer)"
    if layer_id == "EXTRA":
        return "reach: double-tap →EXTRA (on any overlay layer)"
    if layer_id == "TAP":
        return "reach: double-tap →TAP (on any overlay layer)"
    return ""


def draw_layer(d, x0, y0, layer, reach, game_reach, fonts, scale, passthrough_toks=None):
    f_name, f_meta, f_main, f_main_sm, f_hold, f_small = fonts
    disp = layer["display"]
    ident = layer["id"]
    key = ident.lower()

    # Header: name + badge (for full 48-key layers) + purpose + reach
    d.text((x0, y0), disp, font=f_name, fill=THEME["ink"])
    name_bbox = f_name.getbbox(disp)
    name_w = name_bbox[2] - name_bbox[0]
    name_h = f_name.getbbox("Ag")[3]

    if layer.get("full_grid"):
        badge = "48 keys"
        bx = x0 + name_w + 12 * scale
        by = y0 + 4 * scale
        bw = d.textlength(badge, font=f_small) + 14 * scale
        bh = 18 * scale
        d.rounded_rectangle([bx, by, bx + bw, by + bh], radius=4 * scale,
                            fill=(34, 56, 56), outline=THEME["lt"], width=max(1, scale))
        d.text((bx + bw / 2, by + bh / 2), badge, font=f_small, fill=THEME["lt"], anchor="mm")

    purpose = PURPOSE.get(key, "")
    if purpose:
        d.text((x0, y0 + name_h + 6 * scale), purpose, font=f_meta, fill=THEME["soft"])

    txt = reach_text(ident, reach, game_reach)
    if txt:
        w = d.textlength(txt, font=f_meta)
        d.text((x0 + board_width() - w, y0 + 3 * scale), txt, font=f_meta, fill=THEME["accent"])

    # Keys: full 4x12 ortholinear Planck grid (48 keys)
    toks = layer["toks"]
    gy = y0 + HDR
    for row in range(4):
        for col in range(12):
            idx = row * 12 + col
            t = toks[idx]
            pt = passthrough_toks[idx] if passthrough_toks else None
            x = x0 + col * (KEY + GAP)
            draw_key(d, x, gy, render_binding(t, pt), f_main, f_main_sm, f_hold, scale)
        gy += KEY + GAP
    return gy - GAP


def draw_title_and_legend(d, fonts, scale):
    f_title = load_font(25 * scale, bold=True)
    _, f_meta, _, _, _, f_small = fonts

    d.text((PAD, PAD), "Miryoku Keymap  —  4×12 Planck", font=f_title, fill=THEME["ink"])
    d.text((PAD, PAD + 34 * scale),
           "Small line under a key = what HOLD does.  Amber = bootloader (double-tap to flash).",
           font=f_meta, fill=THEME["soft"])
    d.text((PAD, PAD + 52 * scale),
           "→X = double-tap to switch to layer X (stray single tap does nothing).  "
           "▽ = passes through from Game.",
           font=f_meta, fill=THEME["soft"])

    lx, ly = PAD, PAD + 80 * scale
    legend_items = [
        ("hold=mod", THEME["mod"]),
        ("hold=layer", THEME["lt"]),
        ("layer switch", THEME["tog"]),
        ("pass-through", THEME["trns_edge"]),
        ("bootloader", THEME["accent"]),
        ("unused", THEME["none_ink"]),
    ]
    for label, col in legend_items:
        d.rounded_rectangle([lx, ly, lx + 12 * scale, ly + 12 * scale], radius=3 * scale, fill=col)
        d.text((lx + 17 * scale, ly + 6 * scale), label, font=f_small, fill=THEME["soft"], anchor="lm")
        lx += int(d.textlength(label, font=f_small)) + 34 * scale


def render_single_image(order, layers, reach, game_reach, fonts, scale):
    bw = board_width()
    layer_block_h = HDR + 4 * KEY + 3 * GAP
    layer_gap = 28 * scale
    top = PAD + 114 * scale
    width = bw + 2 * PAD
    height = top + len(order) * layer_block_h + max(0, len(order) - 1) * layer_gap + PAD

    img = Image.new("RGB", (int(width), int(height)), THEME["bg"])
    d = ImageDraw.Draw(img)
    draw_title_and_legend(d, fonts, scale)

    y = top
    for ident in order:
        pt = layers["GAME"]["toks"] if ident == "GNUM" and "GAME" in layers else None
        y = draw_layer(d, PAD, y, layers[ident], reach, game_reach, fonts, scale, pt) + layer_gap
    return img


def render_pdf_pages(order, layers, reach, game_reach, fonts, scale, per_page):
    bw = board_width()
    layer_block_h = HDR + 4 * KEY + 3 * GAP
    layer_gap = 28 * scale
    top_first = PAD + 114 * scale
    top_other = PAD + 44 * scale

    width = int(bw + 2 * PAD)
    height = int(top_first + per_page * layer_block_h + max(0, per_page - 1) * layer_gap + PAD + 14 * scale)

    chunks = [order[i:i + per_page] for i in range(0, len(order), per_page)]
    total_pages = len(chunks)
    pages = []
    f_title_sm = load_font(14 * scale, bold=True)
    f_meta = fonts[1]

    for page_idx, chunk in enumerate(chunks, start=1):
        img = Image.new("RGB", (width, height), THEME["bg"])
        d = ImageDraw.Draw(img)

        if page_idx == 1:
            draw_title_and_legend(d, fonts, scale)
            y = top_first
        else:
            d.text((PAD, PAD), "Miryoku Keymap  —  4×12 Planck", font=f_title_sm, fill=THEME["soft"])
            d.line([(PAD, PAD + 26 * scale), (PAD + bw, PAD + 26 * scale)],
                   fill=THEME["panel"], width=max(1, scale))
            y = top_other

        for ident in chunk:
            pt = layers["GAME"]["toks"] if ident == "GNUM" and "GAME" in layers else None
            y = draw_layer(d, PAD, y, layers[ident], reach, game_reach, fonts, scale, pt) + layer_gap

        footer = f"Page {page_idx} / {total_pages}"
        fw = d.textlength(footer, font=f_meta)
        d.text((PAD + bw - fw, height - PAD - 6 * scale), footer, font=f_meta, fill=THEME["faint"])

        pages.append(img)
    return pages


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="users/manna-harbour_miryoku/custom_config.h")
    ap.add_argument("--alternatives", default="users/manna-harbour_miryoku/miryoku_babel/miryoku_layer_alternatives.h")
    ap.add_argument("--out", default="keymap-diagram.pdf")
    ap.add_argument("--scale", type=int, default=2, help="supersample factor")
    ap.add_argument("--per-page", type=int, default=3, help="layers per PDF page")
    args = ap.parse_args()

    if not Path(args.config).exists():
        sys.exit(f"config not found: {args.config}")

    order, layers = parse_keymap(args.config, args.alternatives)
    if not layers:
        sys.exit("no layers parsed")
    print(f"parsed {len(layers)} layers: {', '.join(order)}")

    reach, game_reach = compute_reach(layers)

    s = args.scale
    global KEY, GAP, PAD, HDR
    KEY, GAP, PAD, HDR = (v * s for v in (KEY, GAP, PAD, HDR))

    fonts = (
        load_font(21 * s, bold=True),
        load_font(11 * s),
        load_font(13 * s),
        load_font(11 * s),
        load_font(8 * s),
        load_font(10 * s),
    )

    out_path = Path(args.out)
    if out_path.suffix.lower() == ".pdf":
        pages = render_pdf_pages(order, layers, reach, game_reach, fonts, s, args.per_page)
        pages[0].save(
            out_path,
            "PDF",
            resolution=150.0,
            save_all=True,
            append_images=pages[1:],
        )
        print(f"wrote {out_path}  ({len(pages)} pages, {pages[0].width}x{pages[0].height}px/page)")
    else:
        img = render_single_image(order, layers, reach, game_reach, fonts, s)
        img.save(out_path)
        print(f"wrote {out_path}  ({img.width}x{img.height})")


if __name__ == "__main__":
    main()
