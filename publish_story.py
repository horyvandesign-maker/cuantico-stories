# ============================================================
# 1115 para cambiar que publica
# ============================================================

import os
import time
import html
import json
import textwrap
import random
import math
from urllib.parse import quote
import requests

from io import BytesIO
from PIL import Image, ImageFilter, ImageDraw, ImageFont, ImageEnhance

import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton

from google import genai

# ============================================================
# CONFIGURACIÓN
# ============================================================

TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")

IG_USER_ID = os.environ.get("IG_USER_ID")
ACCESS_TOKEN = os.environ.get("INSTAGRAM_ACCESS_TOKEN")

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

FREEIMAGE_API_KEY = os.environ.get("FREEIMAGE_API_KEY")
META_API_VERSION = os.environ.get("META_API_VERSION", "v26.0")

SITE_URL = "https://cuanticopc.com.ar"
HISTORY_FILE = "published_history.json"

INSTITUTIONAL_BASE_URL = "https://cuanticopc.com.ar/wp-content/uploads/ig-institucionales"
INSTITUTIONAL_INDEX_URL = f"{INSTITUTIONAL_BASE_URL}/index.php"
INSTITUTIONAL_STATE_PATH = "institutional_rotation.json"

bot = telebot.TeleBot(TELEGRAM_BOT_TOKEN) if TELEGRAM_BOT_TOKEN else None


# ============================================================
# COLORES
# ============================================================

ACCENT_COLORS = [
    "#00FF88",
    "#00E5FF",
    "#B000FF",
    "#FF2BD6",
    "#FF3D71",
    "#FF6B35",
    "#FFB703",
    "#FFD60A",
    "#39FF14",
    "#00F5D4",
    "#00BBF9",
    "#4361EE",
    "#7209B7",
    "#F72585",
    "#FB5607",
    "#8338EC",
    "#3A86FF",
    "#06D6A0",
    "#EF476F",
    "#118AB2",
    "#9B5DE5",
    "#F15BB5",
    "#FEE440",
    "#00F5D4",
]

_color_bag = []
_last_accent = None


def reset_color_bag():
    global _color_bag
    _color_bag = list(dict.fromkeys(ACCENT_COLORS))
    random.shuffle(_color_bag)


def get_next_accent():
    global _color_bag
    global _last_accent

    if not _color_bag:
        reset_color_bag()
        if (
            _last_accent
            and len(_color_bag) > 1
            and _color_bag[-1] == _last_accent
        ):
            _color_bag[0], _color_bag[-1] = (
                _color_bag[-1],
                _color_bag[0],
            )

    color = _color_bag.pop()

    if color == _last_accent and _color_bag:
        alternative = _color_bag.pop()
        _color_bag.append(color)
        color = alternative

    _last_accent = color
    return color


reset_color_bag()


# ============================================================
# ESTADO DEL BOT
# ============================================================

user_choice = {
    "action": None
}


# ============================================================
# HISTORIAL
# ============================================================

def load_history():
    if not os.path.exists(HISTORY_FILE):
        return []

    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as file:
            history = json.load(file)

        if isinstance(history, list):
            return history
    except Exception as error:
        print(f"No se pudo leer historial: {error}")

    return []


def save_to_history(product_id):
    history = load_history()

    if product_id not in history:
        history.append(product_id)

    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as file:
            json.dump(
                history[-200:],
                file,
                ensure_ascii=False,
                indent=2,
            )
    except Exception as error:
        print(f"No se pudo guardar historial: {error}")


# ============================================================
# INSTITUCIONALES (ROTACIÓN DINÁMICA)
# ============================================================

def fetch_institutional_urls():
    try:
        resp = requests.get(INSTITUTIONAL_INDEX_URL, timeout=15)
        resp.raise_for_status()
        files = resp.json().get("files") or []
        return [
            (name, f"{INSTITUTIONAL_BASE_URL}/{quote(name)}")
            for name in files
            if isinstance(name, str) and name.strip()
        ]
    except Exception as error:
        print(f"⚠️ No se pudo leer {INSTITUTIONAL_INDEX_URL}: {error}", flush=True)
        return []


def get_next_institutional_story():
    items = fetch_institutional_urls()
    if not items:
        return None, None

    files = [name for name, _ in items]
    last_used = None

    if os.path.exists(INSTITUTIONAL_STATE_PATH):
        try:
            with open(INSTITUTIONAL_STATE_PATH, "r", encoding="utf-8") as file:
                last_used = json.load(file).get("last_used")
        except Exception:
            last_used = None

    if last_used in files:
        idx = (files.index(last_used) + 1) % len(files)
    else:
        idx = 0

    chosen_name, chosen_url = items[idx]

    try:
        with open(INSTITUTIONAL_STATE_PATH, "w", encoding="utf-8") as file:
            json.dump({"last_used": chosen_name}, file, ensure_ascii=False, indent=2)
    except Exception as error:
        print(f"⚠️ No se pudo guardar rotación institucional: {error}", flush=True)

    return chosen_name, chosen_url


# ============================================================
# TELEGRAM
# ============================================================

def register_telegram_handlers():
    if not bot:
        return

    @bot.callback_query_handler(func=lambda call: True)
    def global_callback_listener(call):
        try:
            if call.data.startswith("approve_"):
                user_choice["action"] = "approve"
                bot.answer_callback_query(call.id, "Publicando...")
                bot.edit_message_caption(
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                    caption=(
                        "🚀 <b>Publicando diseño final "
                        "en Instagram Stories...</b>"
                    ),
                    parse_mode="HTML",
                )

            elif call.data.startswith("skip_"):
                user_choice["action"] = "skip"
                bot.answer_callback_query(call.id, "Salteado.")
                bot.edit_message_caption(
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                    caption="⏭️ <b>Producto salteado.</b>",
                    parse_mode="HTML",
                )

            elif call.data == "stop":
                user_choice["action"] = "stop"
                bot.answer_callback_query(call.id, "Deteniendo proceso...")
                bot.edit_message_caption(
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                    caption="🛑 <b>Proceso detenido.</b>",
                    parse_mode="HTML",
                )

        except Exception as error:
            print(f"Error callback Telegram: {error}")

        finally:
            try:
                bot.stop_polling()
            except Exception:
                pass


register_telegram_handlers()


# ============================================================
# FUENTES Y TEXTO
# ============================================================

def get_font(size):
    paths = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    ]

    for font_path in paths:
        try:
            return ImageFont.truetype(font_path, size)
        except Exception:
            pass

    return ImageFont.load_default()


def clean_text(text):
    if not text:
        return ""

    decoded = html.unescape(str(text))
    return (
        decoded
        .replace('"', "'")
        .replace("”", "'")
        .replace("“", "'")
        .strip()
    )


def hex_to_rgb(hex_string):
    hex_string = hex_string.lstrip("#")
    return tuple(
        int(hex_string[i:i + 2], 16)
        for i in (0, 2, 4)
    )


def random_secondary_color(primary_hex):
    available = [color for color in ACCENT_COLORS if color != primary_hex]
    return random.choice(available)


# ============================================================
# UTILIDADES DE DIBUJO
# ============================================================

def draw_neon_glow_line(layer, points, color_rgb, width=5, glow_intensity=4):
    glow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)

    for level in range(glow_intensity, 0, -1):
        glow_width = width + (level * 6)
        glow_draw.line(
            points,
            fill=(color_rgb[0], color_rgb[1], color_rgb[2], 80),
            width=glow_width,
            joint="curve",
        )

    glow = glow.filter(ImageFilter.GaussianBlur(8))
    layer.alpha_composite(glow)

    draw = ImageDraw.Draw(layer)
    draw.line(
        points,
        fill=(color_rgb[0], color_rgb[1], color_rgb[2], 235),
        width=width,
        joint="curve",
    )


def draw_glowing_node(layer, x, y, color_rgb, radius=7):
    glow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    glow_radius = radius * 4

    glow_draw.ellipse(
        (x - glow_radius, y - glow_radius, x + glow_radius, y + glow_radius),
        fill=(color_rgb[0], color_rgb[1], color_rgb[2], 100),
    )

    glow = glow.filter(ImageFilter.GaussianBlur(radius * 2))
    layer.alpha_composite(glow)

    draw = ImageDraw.Draw(layer)
    draw.ellipse(
        (x - radius, y - radius, x + radius, y + radius),
        fill=(255, 255, 255, 245),
        outline=(color_rgb[0], color_rgb[1], color_rgb[2], 255),
        width=2,
    )


def draw_random_circuit(layer, start_x, start_y, direction, color_rgb):
    x, y = start_x, start_y
    points = [(x, y)]
    segments = random.randint(2, 5)

    for _ in range(segments):
        horizontal = random.randint(70, 190) * direction
        x += horizontal
        points.append((x, y))

        vertical = random.choice([-1, 1]) * random.randint(40, 130)
        y += vertical
        points.append((x, y))

    width = random.randint(2, 6)
    draw_neon_glow_line(
        layer,
        points,
        color_rgb,
        width=width,
        glow_intensity=random.randint(2, 4),
    )

    if random.random() < 0.8:
        draw_glowing_node(layer, x, y, color_rgb, radius=random.randint(4, 9))


def draw_random_particles(layer, color_rgb, secondary_rgb, count=20):
    draw = ImageDraw.Draw(layer)
    canvas_w, canvas_h = layer.size

    for _ in range(count):
        area = random.choice(["top", "bottom", "left", "right"])

        if area == "top":
            x, y = random.randint(20, canvas_w - 20), random.randint(120, 380)
        elif area == "bottom":
            x, y = random.randint(20, canvas_w - 20), random.randint(1500, 1800)
        elif area == "left":
            x, y = random.randint(10, 150), random.randint(350, 1500)
        else:
            x, y = random.randint(canvas_w - 150, canvas_w - 10), random.randint(350, 1500)

        radius = random.randint(2, 6)
        rgb = random.choice([color_rgb, secondary_rgb])
        alpha = random.randint(60, 180)

        draw.ellipse(
            (x - radius, y - radius, x + radius, y + radius),
            fill=(rgb[0], rgb[1], rgb[2], alpha),
        )


def draw_random_rings(layer, color_rgb, secondary_rgb):
    draw = ImageDraw.Draw(layer)
    canvas_w, canvas_h = layer.size

    for _ in range(random.randint(2, 5)):
        side = random.choice(["left", "right", "top", "bottom"])
        radius = random.randint(60, 180)

        if side == "left":
            cx, cy = random.randint(-50, 100), random.randint(300, 1600)
        elif side == "right":
            cx, cy = random.randint(canvas_w - 100, canvas_w + 50), random.randint(300, 1600)
        elif side == "top":
            cx, cy = random.randint(100, canvas_w - 100), random.randint(100, 260)
        else:
            cx, cy = random.randint(100, canvas_w - 100), random.randint(1550, 1800)

        rgb = random.choice([color_rgb, secondary_rgb])
        draw.arc(
            (cx - radius, cy - radius, cx + radius, cy + radius),
            start=random.randint(0, 120),
            end=random.randint(220, 350),
            fill=(rgb[0], rgb[1], rgb[2], random.randint(70, 180)),
            width=random.randint(2, 5),
        )


def draw_random_triangles(layer, color_rgb, secondary_rgb):
    draw = ImageDraw.Draw(layer)
    canvas_w, canvas_h = layer.size

    for _ in range(random.randint(1, 4)):
        side = random.choice(["left", "right"])
        center_x = random.randint(30, 130) if side == "left" else random.randint(canvas_w - 130, canvas_w - 30)
        center_y = random.randint(350, 1550)
        size = random.randint(35, 90)
        rotation = random.random() * math.pi

        points = []
        for n in range(3):
            angle = rotation + (2 * math.pi * n / 3)
            px = center_x + (math.cos(angle) * size)
            py = center_y + (math.sin(angle) * size)
            points.append((px, py))

        rgb = random.choice([color_rgb, secondary_rgb])
        draw.line(
            points + [points[0]],
            fill=(rgb[0], rgb[1], rgb[2], random.randint(80, 180)),
            width=random.randint(2, 4),
        )


def create_random_tech_layer(canvas_w, canvas_h, accent_rgb, secondary_rgb):
    layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))

    for _ in range(random.randint(1, 3)):
        draw_random_circuit(layer, random.randint(-100, 80), random.randint(220, 1500), 1, random.choice([accent_rgb, secondary_rgb]))

    for _ in range(random.randint(1, 3)):
        draw_random_circuit(layer, random.randint(canvas_w - 80, canvas_w + 100), random.randint(220, 1500), -1, random.choice([accent_rgb, secondary_rgb]))

    draw_random_particles(layer, accent_rgb, secondary_rgb, count=random.randint(12, 30))

    if random.random() < 0.8:
        draw_random_rings(layer, accent_rgb, secondary_rgb)

    if random.random() < 0.7:
        draw_random_triangles(layer, accent_rgb, secondary_rgb)

    return layer


# ============================================================
# GEMINI & WOOCOMMERCE
# ============================================================
def generate_ai_title(original_title, permalink=""):
    if not GEMINI_API_KEY:
        return original_title.upper()

    try:
        client = genai.Client(api_key=GEMINI_API_KEY)
        prompt = (
            "Analizá este producto tecnológico:\n"
            f"{original_title}\n\n"
            "Creá un título comercial para una Instagram Story.\n\n"
            "REGLAS OBLIGATORIAS:\n"
            "- Español latino.\n"
            "- Máximo 6 palabras.\n"
            "- Sin emojis.\n"
            "- Sin comillas.\n"
            "- Directo y comercial.\n"
            "- No inventes especificaciones.\n"
            "- Conservá el tipo de producto.\n"
        )
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
        )
        ai_text = clean_text(response.text)
        if len(ai_text) > 3:
            return ai_text.upper()
    except Exception as error:
        print(f"Fallback título original: {error}")

    return original_title.upper()


PRODUCT_STATE_PATH = "product_rotation.json"


def _load_product_rotation_state():
    if not os.path.exists(PRODUCT_STATE_PATH):
        return {"last_index": -1, "last_id": None}
    try:
        with open(PRODUCT_STATE_PATH, "r", encoding="utf-8") as file:
            data = json.load(file)
            if isinstance(data, dict):
                return {
                    "last_index": data.get("last_index", -1),
                    "last_id": data.get("last_id"),
                }
    except Exception as error:
        print(f"⚠️ No se pudo leer {PRODUCT_STATE_PATH}: {error}", flush=True)
    return {"last_index": -1, "last_id": None}


def _save_product_rotation_state(index, product_id):
    try:
        with open(PRODUCT_STATE_PATH, "w", encoding="utf-8") as file:
            json.dump(
                {"last_index": index, "last_id": product_id},
                file,
                ensure_ascii=False,
                indent=2,
            )
    except Exception as error:
        print(f"⚠️ No se pudo guardar {PRODUCT_STATE_PATH}: {error}", flush=True)


def fetch_all_catalog_products():
    endpoint = f"{SITE_URL}/wp-json/wc/store/v1/products"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Cache-Control": "no-cache, no-store, must-revalidate",
        "Pragma": "no-cache",
    }

    catalog = []
    page = 1

    while True:
        params = {"per_page": 50, "page": page, "_nocache": int(time.time())}
        try:
            response = requests.get(endpoint, params=params, headers=headers, timeout=20)
        except requests.RequestException as error:
            print(f"Error WooCommerce: {error}")
            break

        if response.status_code != 200:
            break

        try:
            items = response.json()
        except Exception:
            break

        if not items:
            break

        for product in items:
            images = product.get("images", [])
            if not images:
                continue

            raw_image_url = images[0].get("src", "")
            if not raw_image_url:
                continue

            prices_info = product.get("prices", {})
            raw_price = prices_info.get("price")

            is_in_stock = product.get("is_in_stock", True)
            is_on_backorder = product.get("is_on_backorder", False)
            is_purchasable = product.get("is_purchasable", True)

            price_val = 0
            if raw_price is not None and str(raw_price).strip():
                try:
                    price_val = int(raw_price)
                except (ValueError, TypeError):
                    price_val = 0

            if not is_in_stock or is_on_backorder or not is_purchasable or price_val <= 0:
                is_on_demand = True
                formatted_price = "POR ENCARGUE"
            else:
                is_on_demand = False
                val_final = price_val / 100
                formatted_price = f"${val_final:,.0f}".replace(",", ".")

            catalog.append({
                "id": product.get("id"),
                "original_name": clean_text(product.get("name", "Producto Cuantico")),
                "price": formatted_price,
                "is_on_demand": is_on_demand,
                "raw_url": raw_image_url,
                "permalink": product.get("permalink", SITE_URL),
            })

        page += 1

    if not catalog:
        return []

    history = set(load_history())
    state = _load_product_rotation_state()
    total_items = len(catalog)

    start_index = (state["last_index"] + 1) % total_items
    if state["last_id"] is not None:
        for i, item in enumerate(catalog):
            if item.get("id") == state["last_id"]:
                start_index = (i + 1) % total_items
                break

    selected_index = None
    for offset in range(total_items):
        idx = (start_index + offset) % total_items
        if catalog[idx].get("id") not in history:
            selected_index = idx
            break

    if selected_index is None:
        selected_index = start_index

    selected_product = catalog[selected_index]
    _save_product_rotation_state(selected_index, selected_product.get("id"))

    print(f"Producto seleccionado por rotación: {selected_product['original_name']}")
    return [selected_product]


# ============================================================
# CREACIÓN DE STORY
# ============================================================

def create_story_template(product, img_obj):
    canvas_w, canvas_h = 1080, 1920

    # Colors
    accent_hex = get_next_accent()
    secondary_hex = random_secondary_color(accent_hex)
    accent_rgb = hex_to_rgb(accent_hex)
    secondary_rgb = hex_to_rgb(secondary_hex)

    print(f"Story {product['id']} color={accent_hex} secundario={secondary_hex}")

    # Background
    background_source = img_obj.convert("RGB").resize((canvas_w, canvas_h))
    background_source = background_source.filter(ImageFilter.GaussianBlur(random.randint(65, 95))).convert("RGBA")

    darkness = random.randint(205, 225)
    dark_overlay = Image.new(
        "RGBA",
        (canvas_w, canvas_h),
        (random.randint(5, 10), random.randint(6, 12), random.randint(12, 20), darkness),
    )
    background_source.alpha_composite(dark_overlay)
    bg = background_source

    # Textura de Puntos
    texture_layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    tex_draw = ImageDraw.Draw(texture_layer)
    for x in range(0, canvas_w, 35):
        for y in range(0, canvas_h, 35):
            tex_draw.ellipse((x, y, x + 2, y + 2), fill=(255, 255, 255, 55))
    bg.alpha_composite(texture_layer)

    # Atmospheric Glow
    atmospheric_glow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(atmospheric_glow)
    glow_x, glow_y, glow_radius = random.randint(250, 830), random.randint(600, 1250), random.randint(350, 550)
    glow_draw.ellipse(
        (glow_x - glow_radius, glow_y - glow_radius, glow_x + glow_radius, glow_y + glow_radius),
        fill=(accent_rgb[0], accent_rgb[1], accent_rgb[2], random.randint(40, 75)),
    )
    atmospheric_glow = atmospheric_glow.filter(ImageFilter.GaussianBlur(130))
    bg.alpha_composite(atmospheric_glow)

    # Tech Layer
    tech_layer = create_random_tech_layer(canvas_w, canvas_h, accent_rgb, secondary_rgb)
    bg.alpha_composite(tech_layer)

    # --------------------------------------------------------
    # 1. TARJETA DE PRODUCTO
    # --------------------------------------------------------
    card_w, card_h = random.randint(825, 865), random.randint(825, 865)
    card_x = (canvas_w - card_w) // 2
    card_y = random.randint(405, 435)

    # Halo de neón
    neon_glow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    ng_draw = ImageDraw.Draw(neon_glow)
    for offset in range(45, 0, -5):
        alpha = int(25 + (45 - offset) * 4)
        ng_draw.rounded_rectangle(
            (
                card_x - offset,
                card_y - offset,
                card_x + card_w + offset,
                card_y + card_h + offset,
            ),
            radius=35 + (offset // 2),
            outline=(accent_rgb[0], accent_rgb[1], accent_rgb[2], alpha),
            width=5,
        )
    neon_glow = neon_glow.filter(ImageFilter.GaussianBlur(10))
    bg.alpha_composite(neon_glow)

    # Fondo Blanco Interno de la tarjeta
    card_bg = Image.new("RGBA", (card_w, card_h), (255, 255, 255, 248))
    card_mask = Image.new("L", (card_w, card_h), 0)
    card_mask_draw = ImageDraw.Draw(card_mask)
    card_mask_draw.rounded_rectangle((0, 0, card_w - 1, card_h - 1), radius=30, fill=255)
    bg.paste(card_bg, (card_x, card_y), card_mask)

    # Líneas sólidas del borde
    draw = ImageDraw.Draw(bg)
    draw.rounded_rectangle(
        (card_x, card_y, card_x + card_w, card_y + card_h),
        radius=35,
        outline=accent_hex,
        width=10,
    )
    draw.rounded_rectangle(
        (card_x + 4, card_y + 4, card_x + card_w - 4, card_y + card_h - 4),
        radius=31,
        outline="#FFFFFF",
        width=2,
    )

    # Producto
    img_copy = img_obj.copy().convert("RGBA")
    max_product_size = random.randint(700, 760)
    img_copy.thumbnail((max_product_size, max_product_size), Image.Resampling.LANCZOS)
    product_w, product_h = img_copy.size
    product_x = card_x + (card_w - product_w) // 2
    product_y = card_y + (card_h - product_h) // 2
    bg.paste(img_copy, (product_x, product_y), img_copy)

    draw = ImageDraw.Draw(bg)

    # Logo
    logo_path = os.path.join(os.path.dirname(__file__), "logo_canva.png")
    if os.path.exists(logo_path):
        try:
            logo_img = Image.open(logo_path).convert("RGBA")
            logo_img.thumbnail((550, 190), Image.Resampling.LANCZOS)
            logo_w, logo_h = logo_img.size
            bg.paste(logo_img, ((canvas_w - logo_w) // 2, 145), logo_img)
        except Exception as error:
            print(f"Error logo: {error}")
            draw.text((canvas_w // 2, 190), "CUANTICO PC", fill="#FFFFFF", font=get_font(50), anchor="mm")
    else:
        draw.text((canvas_w // 2, 190), "CUANTICO PC", fill="#FFFFFF", font=get_font(50), anchor="mm")

    # Título (En Mayúsculas y un poco más abajo)
    font_title = get_font(42)
    ai_name = product.get("ai_name", product["original_name"]).upper()
    wrapped_lines = textwrap.wrap(ai_name, width=22)
    wrapped_text = "\n".join(wrapped_lines[:2])
    title_y = card_y + card_h + 125

    draw.multiline_text((canvas_w // 2 + 3, title_y + 3), wrapped_text, fill=(0, 0, 0, 200), font=font_title, anchor="mm", align="center", spacing=8)
    draw.multiline_text((canvas_w // 2, title_y), wrapped_text, fill="#FFFFFF", font=font_title, anchor="mm", align="center", spacing=8)

    # --------------------------------------------------------
    # 2. BADGE PRECIO / ENCARGUE (Un poco más abajo)
    # --------------------------------------------------------
    display_label = ">> PRODUCTO POR ENCARGUE <<" if product["is_on_demand"] else product["price"]
    badge_font_size = 34 if product["is_on_demand"] else 54
    font_badge = get_font(badge_font_size)

    bbox = draw.textbbox((0, 0), display_label, font=font_badge)
    text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    badge_w, badge_h = min(text_w + 100, 980), text_h + 48
    badge_x1 = (canvas_w - badge_w) // 2
    badge_y1 = title_y + 100
    badge_x2, badge_y2 = badge_x1 + badge_w, badge_y1 + badge_h

    # Glow Neón Badge
    badge_glow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    bgd = ImageDraw.Draw(badge_glow)
    bgd.rounded_rectangle((badge_x1 - 8, badge_y1 - 8, badge_x2 + 8, badge_y2 + 8), radius=26, fill=(accent_rgb[0], accent_rgb[1], accent_rgb[2], 160))
    badge_glow = badge_glow.filter(ImageFilter.GaussianBlur(16))
    bg.alpha_composite(badge_glow)

    draw = ImageDraw.Draw(bg)
    draw.rounded_rectangle(
        (badge_x1, badge_y1, badge_x2, badge_y2),
        radius=20,
        fill=(10, 12, 18, 240),
        outline=accent_hex,
        width=6,
    )
    draw.text(((badge_x1 + badge_x2) // 2, (badge_y1 + badge_y2) // 2 - 2), display_label, fill=accent_hex, font=font_badge, anchor="mm")

    # --------------------------------------------------------
    # 3. CAJA CTA (Mismo ancho que la tarjeta principal y más abajo)
    # --------------------------------------------------------
    if product["is_on_demand"]:
        cta_options = [
            "Respondé 'QUIERO' por DM para encargarlo",
            "Mandá 'QUIERO' por DM y te asesoramos",
            "Escribinos 'QUIERO' y lo traemos para vos",
        ]
    else:
        cta_options = [
            "Respondé 'QUIERO' y te pasamos el link",
            "Comentá 'QUIERO' por DM para comprar",
            "Mandá 'LINK' por DM y conseguilo hoy",
            "Respondé 'QUIERO' para enviarte la oferta",
        ]

    cta_text = random.choice(cta_options)
    cta_box_w, cta_box_h = card_w, 92
    cta_x1 = card_x
    cta_y1 = badge_y2 + 80
    cta_x2, cta_y2 = cta_x1 + cta_box_w, cta_y1 + cta_box_h

    # Glow Neón CTA
    cta_glow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    cta_glow_draw = ImageDraw.Draw(cta_glow)
    cta_glow_draw.rounded_rectangle((cta_x1 - 12, cta_y1 - 12, cta_x2 + 12, cta_y2 + 12), radius=28, fill=(accent_rgb[0], accent_rgb[1], accent_rgb[2], 180))
    cta_glow = cta_glow.filter(ImageFilter.GaussianBlur(18))
    bg.alpha_composite(cta_glow)

    # Caja CTA
    draw = ImageDraw.Draw(bg)
    draw.rounded_rectangle(
        (cta_x1, cta_y1, cta_x2, cta_y2),
        radius=20,
        fill=(10, 12, 18, 245),
        outline=accent_hex,
        width=6,
    )

    font_cta = get_font(30)
    draw.text(((cta_x1 + cta_x2) // 2, (cta_y1 + cta_y2) // 2), cta_text, fill="#FFFFFF", font=font_cta, anchor="mm")

    # Guardar
    output_path = f"story_{product['id']}.jpg"
    final_image = bg.convert("RGB")
    final_image.save(output_path, "JPEG", quality=95, optimize=True)
    return output_path


# ============================================================
# SUBIDA TEMPORAL DE IMAGEN Y META / INSTAGRAM API
# ============================================================

def upload_local_image_to_web(local_filepath):
    upload_url = os.environ.get("WP_STORY_UPLOAD_URL", "").strip()
    upload_token = os.environ.get("WP_STORY_UPLOAD_TOKEN", "").strip()

    if upload_url and upload_token:
        t0 = time.monotonic()
        print("Subiendo imagen a host propio...", flush=True)
        try:
            with open(local_filepath, "rb") as file:
                resp = requests.post(
                    upload_url,
                    headers={"X-Upload-Token": upload_token},
                    files={"file": (os.path.basename(local_filepath), file, "image/jpeg")},
                    timeout=(5, 30),
                )
            data = resp.json() if resp.content else {}
            public_url = (data.get("url") or "").strip()
            if resp.status_code == 200 and public_url:
                if public_url.startswith("http://"):
                    public_url = public_url.replace("http://", "https://", 1)
                print(
                    f"Imagen subida a host propio ({time.monotonic() - t0:.1f}s): {public_url}",
                    flush=True,
                )
                return public_url
            print(f"⚠️ Falló subida a host propio ({resp.status_code}): {data}", flush=True)
        except Exception as error:
            print(
                f"⚠️ Error subiendo a host propio tras {time.monotonic() - t0:.1f}s: {error}",
                flush=True,
            )

    try:
        t1 = time.monotonic()
        print("Probando fallback tmpfiles.org...", flush=True)
        with open(local_filepath, "rb") as file:
            resp = requests.post(
                "https://tmpfiles.org/api/v1/upload",
                files={"file": file},
                timeout=(5, 15),
            )
        if resp.status_code == 200:
            raw_url = resp.json().get("data", {}).get("url", "")
            if raw_url:
                direct_url = raw_url.replace("tmpfiles.org/", "tmpfiles.org/dl/", 1)
                if direct_url.startswith("http://"):
                    direct_url = direct_url.replace("http://", "https://", 1)
                print(f"Imagen subida a fallback ({time.monotonic() - t1:.1f}s): {direct_url}", flush=True)
                return direct_url
        print(f"❌ Fallback tmpfiles falló: HTTP {resp.status_code}", flush=True)
    except Exception as error:
        print(f"❌ Error fallback tmpfiles tras {time.monotonic() - t1:.1f}s: {error}", flush=True)

    if not FREEIMAGE_API_KEY:
        return None

    t2 = time.monotonic()
    print(f"Subiendo a FreeImage: {local_filepath}", flush=True)
    try:
        with open(local_filepath, "rb") as file:
            response = requests.post(
                "https://freeimage.host/api/1/upload",
                data={"key": FREEIMAGE_API_KEY, "action": "upload", "format": "json"},
                files={"source": file},
                timeout=(5, 15),
            )
        data = response.json()
        public_url = data.get("image", {}).get("url") or data.get("image", {}).get("display_url")
        if response.status_code == 200 and public_url:
            public_url = public_url.replace("http://", "https://", 1)
            print(f"Imagen subida a FreeImage ({time.monotonic() - t2:.1f}s): {public_url}", flush=True)
            return public_url
        print(f"❌ FreeImage rechazó la subida: {data}", flush=True)
    except Exception as error:
        print(f"❌ Error FreeImage tras {time.monotonic() - t2:.1f}s: {error}", flush=True)

    return None


def wait_for_container(container_id, timeout_seconds=60):
    api_version = META_API_VERSION or "v26.0"
    status_url = f"https://graph.facebook.com/{api_version}/{container_id}"
    started = time.time()

    while time.time() - started < timeout_seconds:
        try:
            response = requests.get(
                status_url,
                params={"fields": "status_code,status", "access_token": ACCESS_TOKEN},
                timeout=15,
            )
            data = response.json()
            status_code = data.get("status_code", "")

            if status_code == "FINISHED":
                return True, data
            if status_code in ("ERROR", "EXPIRED"):
                return False, data
        except Exception as error:
            print(f"Error consultando container: {error}", flush=True)

        time.sleep(3)

    return False, {"error": "Timeout esperando que Meta procese el container."}


def publish_to_instagram(local_image_path, product_link=None, direct_image_url=None):
    if not IG_USER_ID:
        return False, "Falta IG_USER_ID"
    if not ACCESS_TOKEN:
        return False, "Falta INSTAGRAM_ACCESS_TOKEN"

    if direct_image_url:
        public_image_url = direct_image_url.strip()
        print(f"Usando URL directa institucional: {public_image_url}", flush=True)
    else:
        public_image_url = upload_local_image_to_web(local_image_path)
        print(f"URL lista: {public_image_url}", flush=True)

    if not public_image_url:
        return False, "No se pudo generar URL pública para la imagen."

    try:
        check = requests.get(public_image_url, stream=True, timeout=15, allow_redirects=True)
        ctype = (check.headers.get("Content-Type") or "").lower()
        header_bytes = check.raw.read(16) if check.raw else b""
        check.close()
        is_image = (
            check.status_code == 200
            and (
                ctype.startswith("image/")
                or header_bytes.startswith(b"\xff\xd8\xff")
                or header_bytes.startswith(b"\x89PNG")
            )
        )
        print(
            f"Check URL -> status={check.status_code}, content-type={ctype}, is_image={is_image}",
            flush=True,
        )
        if not is_image:
            return False, {
                "error": f"La URL no devolvió una imagen válida ({ctype or 'sin Content-Type'}): {public_image_url}"
            }
    except Exception as error:
        return False, {"error": f"Error verificando URL de imagen: {error}"}

    container_url = f"https://graph.facebook.com/{META_API_VERSION}/{IG_USER_ID}/media"
    payload = {
        "image_url": public_image_url,
        "media_type": "STORIES",
        "access_token": ACCESS_TOKEN,
    }

    try:
        print("Creando container en Meta...", flush=True)
        response = requests.post(container_url, data=payload, timeout=30)
        response_data = response.json()
    except Exception as error:
        return False, {"error": f"Error creando container: {error}"}

    if "id" not in response_data:
        return False, response_data

    container_id = response_data["id"]
    print(f"Container creado: {container_id}")

    ready, status_data = wait_for_container(container_id)
    if not ready:
        return False, status_data

    publish_url = f"https://graph.facebook.com/{META_API_VERSION}/{IG_USER_ID}/media_publish"
    try:
        publish_response = requests.post(
            publish_url,
            data={"creation_id": container_id, "access_token": ACCESS_TOKEN},
            timeout=30,
        )
        publish_data = publish_response.json()
    except Exception as error:
        return False, {"error": f"Error publicando container: {error}"}

    if "id" in publish_data:
        return True, publish_data["id"]

    return False, publish_data


def delete_local_file(path):
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except Exception as error:
        print(f"No se pudo borrar {path}: {error}")


# ============================================================
# CICLO PRINCIPAL
# ============================================================

def telegram_con_reintento_(accion, funcion, *args, intentos=3, **kwargs):
    for intento in range(1, intentos + 1):
        try:
            return funcion(*args, **kwargs)

        except Exception as error:
            if intento == intentos:
                print(
                    f"⚠️ Telegram no respondió al {accion} "
                    f"después de {intentos} intentos: {error}"
                )
                print("El proceso continuará sin esa notificación.")
                return None

            espera = 5 * intento
            print(
                f"⚠️ Error de Telegram al {accion}: {error}. "
                f"Reintentando en {espera} segundos..."
            )
            time.sleep(espera)


def process_catalog(auto_approve=False):
    products = fetch_all_catalog_products()

    if not products:
        if bot and TELEGRAM_CHAT_ID:
            bot.send_message(TELEGRAM_CHAT_ID, "❌ No hay productos nuevos para publicar.")
        return

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    total = len(products)

    if bot and TELEGRAM_CHAT_ID:
        telegram_con_reintento_(
            "enviar el aviso de inicio",
            bot.send_message,
            TELEGRAM_CHAT_ID,
            "🚀 <b>Procesando diseño de Story...</b>",
            parse_mode="HTML",
        )

    for index, product in enumerate(products, start=1):
        image_path = None
        direct_image_url = None
        is_static_campaign = False

        try:
            tipo_publicacion = random.choices(
                ["producto", "institucional"],
                weights=[65, 35],
            )[0]

            if tipo_publicacion == "institucional":
                chosen_name, chosen_url = get_next_institutional_story()
                if not chosen_url:
                    print(f"[{index}/{total}] ⚠️ Sin piezas institucionales disponibles, pasando a producto.")
                    tipo_publicacion = "producto"
                else:
                    print(f"[{index}/{total}] Usando imagen institucional: {chosen_name}")
                    direct_image_url = chosen_url
                    is_static_campaign = True

                    product["original_name"] = f"Campaña Institucional ({chosen_name})"
                    product["ai_name"] = "CUANTICO PC"
                    product["is_on_demand"] = False
                    product["price"] = "TIENDA OFICIAL"
                    product["permalink"] = SITE_URL

            if tipo_publicacion == "producto":
                image_response = requests.get(product["raw_url"], headers=headers, timeout=20)
                if image_response.status_code != 200:
                    print(f"[{index}/{total}] No se pudo descargar imagen.")
                    continue

                img_obj = Image.open(BytesIO(image_response.content)).convert("RGBA")
                product["ai_name"] = generate_ai_title(
                    product["original_name"],
                    product["permalink"],
                )
                image_path = create_story_template(product, img_obj)

            if auto_approve:
                success, result = publish_to_instagram(
                    image_path,
                    product["permalink"],
                    direct_image_url=direct_image_url,
                )
                if success:
                    if not is_static_campaign:
                        save_to_history(product["id"])
                    print(f"[{index}/{total}] Publicado automáticamente.")

                    if bot and TELEGRAM_CHAT_ID:
                        try:
                            escaped_name = html.escape(product["original_name"])
                            escaped_ai_name = html.escape(product.get("ai_name", product["original_name"]))
                            escaped_permalink = html.escape(product["permalink"], quote=True)
                            type_str = "📦 POR ENCARGUE" if product["is_on_demand"] else f"💰 {product['price']}"

                            caption = (
                                "🎉 <b>¡Story publicada con éxito!</b>\n\n"
                                f"📦 <b>{escaped_name}</b>\n"
                                f"🤖 Título Story: <b>{escaped_ai_name}</b>\n"
                                f"Estado: <b>{type_str}</b>\n"
                                f"🎨 Color: <code>{_last_accent}</code>\n\n"
                                f'🔗 <a href="{escaped_permalink}">Ver producto en tienda</a>'
                            )

                            photo_source = direct_image_url if direct_image_url else open(image_path, "rb")
                            try:
                                bot.send_photo(
                                    TELEGRAM_CHAT_ID,
                                    photo_source,
                                    caption=caption,
                                    parse_mode="HTML",
                                )
                            finally:
                                if not direct_image_url and hasattr(photo_source, "close"):
                                    photo_source.close()
                        except Exception as err:
                            print(f"Error enviando foto a Telegram: {err}")
                else:
                    print(f"[{index}/{total}] Error Instagram: {result}")
                    if bot and TELEGRAM_CHAT_ID:
                        try:
                            safe_error = html.escape(str(result))
                            bot.send_message(
                                TELEGRAM_CHAT_ID,
                                (
                                    "❌ <b>Error en publicación de Instagram:</b>\n"
                                    f"<code>{safe_error}</code>"
                                ),
                                parse_mode="HTML",
                            )
                        except Exception as err:
                            print(f"Error enviando notificación de error a Telegram: {err}")

                delete_local_file(image_path)
                time.sleep(10)
                continue

            if not bot:
                print("TELEGRAM_BOT_TOKEN no configurado.")
                delete_local_file(image_path)
                continue

            markup = InlineKeyboardMarkup()
            markup.row(
                InlineKeyboardButton("✅ Publicar Story", callback_data=f"approve_{product['id']}"),
                InlineKeyboardButton("⏭️ Saltear", callback_data=f"skip_{product['id']}"),
            )
            markup.row(InlineKeyboardButton("🛑 Detener", callback_data="stop"))

            type_str = "📦 POR ENCARGUE" if product["is_on_demand"] else f"💰 {product['price']}"
            escaped_name = html.escape(product["original_name"])
            escaped_permalink = html.escape(product["permalink"], quote=True)
            escaped_ai_name = html.escape(product["ai_name"])

            caption = (
                f"📦 <b>[{index}/{total}] {escaped_name}</b>\n\n"
                f"🤖 Título Story: <b>{escaped_ai_name}</b>\n"
                f"Estado: <b>{type_str}</b>\n"
                f"🎨 Color: <code>{_last_accent}</code>\n\n"
                f'🔗 <a href="{escaped_permalink}">Ver producto en tienda</a>\n\n'
                "¿Deseas publicar esta Story en Instagram?"
            )

            photo_source = direct_image_url if direct_image_url else open(image_path, "rb")
            try:
                bot.send_photo(
                    TELEGRAM_CHAT_ID,
                    photo_source,
                    caption=caption,
                    reply_markup=markup,
                    parse_mode="HTML",
                )
            finally:
                if not direct_image_url and hasattr(photo_source, "close"):
                    photo_source.close()

            user_choice["action"] = None
            bot.polling(non_stop=False, timeout=30, long_polling_timeout=30)

            if user_choice["action"] == "approve":
                success, result = publish_to_instagram(
                    image_path,
                    product["permalink"],
                    direct_image_url=direct_image_url,
                )
                if success:
                    if not is_static_campaign:
                        save_to_history(product["id"])
                    bot.send_message(
                        TELEGRAM_CHAT_ID,
                        "🎉 <b>¡Publicado con éxito en Instagram Stories!</b>",
                        parse_mode="HTML",
                    )
                else:
                    safe_error = html.escape(str(result))
                    bot.send_message(
                        TELEGRAM_CHAT_ID,
                        f"❌ <b>Error Meta:</b>\n<code>{safe_error}</code>",
                        parse_mode="HTML",
                    )
                time.sleep(3)

            elif user_choice["action"] == "skip":
                print(f"[{index}/{total}] Producto salteado.")

            elif user_choice["action"] == "stop":
                bot.send_message(
                    TELEGRAM_CHAT_ID,
                    "🏁 <b>Proceso detenido.</b>",
                    parse_mode="HTML",
                )
                delete_local_file(image_path)
                break

            delete_local_file(image_path)

        except Exception as error:
            print(f"Error procesando producto {product.get('id')}: {error}")
            delete_local_file(image_path)
            continue


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":
    auto_mode = os.environ.get("AUTO_APPROVE", "false").lower() == "true"
    process_catalog(auto_approve=auto_mode)
