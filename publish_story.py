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


def fetch_all_catalog_products():
    from datetime import datetime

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

    now = datetime.now()
    run_index = (now.toordinal() * 2 + (0 if now.hour < 14 else 1)) % len(catalog)
    selected_product = catalog[run_index]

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
    cta_box_w, cta_box_h = card_w, 92  # Mismo ancho exacto que la tarjeta
    cta_x1 = card_x  # Alineado perfectamente con la tarjeta
    cta_y1 = badge_y2 + 80  # Ubicado más abajo, debajo del badge de precio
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
# PLANTILLAS DE CAMPAÑA INSTITUCIONAL Y BRANDING
# ============================================================

def get_google_font(font_name, size):
    fonts_dir = "fonts"
    os.makedirs(fonts_dir, exist_ok=True)
    font_path = os.path.join(fonts_dir, f"{font_name}.ttf")
    
    font_urls = {
        "BebasNeue": "https://raw.githubusercontent.com/google/fonts/main/ofl/bebasneue/BebasNeue-Regular.ttf",
        "Montserrat-Bold": "https://raw.githubusercontent.com/google/fonts/main/ofl/montserrat/Montserrat-Bold.ttf",
        "Montserrat-SemiBold": "https://raw.githubusercontent.com/google/fonts/main/ofl/montserrat/Montserrat-SemiBold.ttf"
    }

    if not os.path.exists(font_path) and font_name in font_urls:
        try:
            res = requests.get(font_urls[font_name], timeout=15)
            if res.status_code == 200:
                with open(font_path, "wb") as f:
                    f.write(res.content)
        except Exception as e:
            print(f"Error descargando fuente {font_name}: {e}")

    if os.path.exists(font_path):
        try:
            return ImageFont.truetype(font_path, size)
        except Exception:
            pass

    # Fallback a fuentes del sistema
    system_fonts = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf"
    ]
    for sys_font in system_fonts:
        if os.path.exists(sys_font):
            try:
                return ImageFont.truetype(sys_font, size)
            except Exception:
                continue

    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()

def fetch_stock_image(url, fallback_size=(900, 500)):
    try:
        res = requests.get(url, timeout=15)
        if res.status_code == 200:
            return Image.open(BytesIO(res.content)).convert("RGBA")
    except Exception as e:
        print(f"Error descargando imagen stock: {e}")
    return Image.new("RGBA", fallback_size, (20, 20, 35))

def apply_gamer_filter(img):
    """Aplica filtro oscuro + tintado Cyberpunk a las fotos."""
    img = img.convert("RGBA")
    brightness = ImageEnhance.Brightness(img)
    img = brightness.enhance(0.45)
    contrast = ImageEnhance.Contrast(img)
    img = contrast.enhance(1.3)
    tint = Image.new("RGBA", img.size, (50, 0, 80, 110))
    return Image.alpha_composite(img, tint)

def generate_pcs_gamer_campaign(output_path="pcs_gamer_story.jpg"):
    W, H = 1080, 1920
    bg_color = (6, 4, 14)
    img = Image.new("RGBA", (W, H), bg_color)
    draw = ImageDraw.Draw(img)

    cyan_neon = (0, 245, 255)
    magenta_neon = (255, 0, 150)
    pink_neon = (255, 50, 180)
    purple_glow = (180, 0, 255)
    white = (255, 255, 255)

    font_title = get_google_font("BebasNeue", 140)
    font_body = get_google_font("Montserrat-Bold", 42)
    font_sub = get_google_font("Montserrat-SemiBold", 32)

    top_img_url = "https://images.unsplash.com/photo-1542751371-adc38448a05e?q=80&w=1000&auto=format&fit=crop"
    bottom_img_url = "https://images.unsplash.com/photo-1612287230202-1ff1d85d1bdf?q=80&w=1000&auto=format&fit=crop"

    def paste_and_frame(canvas, img_url, box):
        x1, y1, x2, y2 = box
        bw, bh = x2 - x1, y2 - y1
        raw_img = fetch_stock_image(img_url, (bw, bh))
        
        iw, ih = raw_img.size
        ratio = max(bw / iw, bh / ih)
        resized = raw_img.resize((int(iw * ratio), int(ih * ratio)), Image.Resampling.LANCZOS)
        left = (resized.width - bw) // 2
        top = (resized.height - bh) // 2
        cropped = resized.crop((left, top, left + bw, top + bh))
        
        processed_img = apply_gamer_filter(cropped)
        canvas.paste(processed_img, (x1, y1))
        
        d = ImageDraw.Draw(canvas)
        d.rectangle([x1, y1, x2, y2], outline=cyan_neon, width=8)

    # 1. Foto Superior
    top_img_bottom = 530
    paste_and_frame(img, top_img_url, (70, 60, 1010, top_img_bottom))

    # 2. Foto Inferior
    bottom_img_top = 770
    paste_and_frame(img, bottom_img_url, (70, bottom_img_top, 1010, 1240))

    # 3. Título "PCS GAMER" Centrado Verticalmente entre las fotos
    title_text = "PCS GAMER"
    bbox = draw.textbbox((0, 0), title_text, font=font_title)
    text_w = bbox[2] - bbox[0]
    text_h = bbox[3] - bbox[1]

    tx = (W - text_w) // 2
    ty = top_img_bottom + ((bottom_img_top - top_img_bottom - text_h) // 2) - bbox[1]

    glow_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_layer)
    for _ in range(12):
        gd.text((tx, ty), title_text, font=font_title, fill=magenta_neon)
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(22))
    
    glow_inner = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd_in = ImageDraw.Draw(glow_inner)
    for _ in range(6):
        gd_in.text((tx, ty), title_text, font=font_title, fill=purple_glow)
    glow_inner = glow_inner.filter(ImageFilter.GaussianBlur(10))

    img.alpha_composite(glow_layer)
    img.alpha_composite(glow_inner)

    draw = ImageDraw.Draw(img)
    draw.text((tx, ty), title_text, font=font_title, fill=pink_neon)
    
    def draw_sparkle(d, cx, cy, size=26, color=white):
        d.polygon([(cx, cy - size), (cx + 5, cy - 5), (cx + size, cy), (cx + 5, cy + 5), 
                   (cx, cy + size), (cx - 5, cy + 5), (cx - size, cy), (cx - 5, cy - 5)], fill=color)

    sparkle_y = ty + (text_h // 2) + bbox[1]
    draw_sparkle(draw, tx - 65, sparkle_y, size=28, color=white)
    draw_sparkle(draw, tx + text_w + 65, sparkle_y, size=26, color=cyan_neon)

    # 4. Beneficios
    benefits = [
        ("💳", "HASTA 12 CUOTAS CON TARJETAS"),
        ("📦", "ENVÍOS A TODO EL PAÍS"),
        ("🛒", "COMPRÁ POR MERCADOLIBRE")
    ]
    
    start_y = 1300
    step_y = 60
    
    for i, (icon_symbol, text) in enumerate(benefits):
        y_pos = start_y + (i * step_y)
        draw.rounded_rectangle([70, y_pos + 8, 98, y_pos + 36], radius=5, fill=magenta_neon)
        draw.ellipse([80, y_pos + 18, 88, y_pos + 26], fill=white)
        draw.text((115, y_pos + 2), text, font=font_body, fill=white)

    # 5. Llamados a la acción
    draw.text((70, 1600), "ESCRIBINOS Y TE ASESORAMOS SIN COMPROMISO.", font=font_sub, fill=white)
    draw.text((70, 1750), "SEGUINOS PARA CONOCER NUESTRAS OFERTAS", font=font_sub, fill=(180, 180, 210))
    draw.text((70, 1800), "@CUANTICOPC", font=font_sub, fill=white)

    img.convert("RGB").save(output_path, quality=95)
    return output_path

def generate_branding_campaign(output_path="branding_story.jpg"):
    W, H = 1080, 1920
    bg_color = (6, 4, 14)
    img = Image.new("RGBA", (W, H), bg_color)
    draw = ImageDraw.Draw(img)

    cyan_neon = (0, 245, 255)
    magenta_neon = (255, 0, 150)
    pink_neon = (255, 50, 180)
    white = (255, 255, 255)

    font_brand = get_google_font("BebasNeue", 150)
    font_tagline = get_google_font("Montserrat-Bold", 34)
    font_title_sec = get_google_font("BebasNeue", 80)
    font_body = get_google_font("Montserrat-Bold", 38)
    font_sub = get_google_font("Montserrat-SemiBold", 32)

    hero_img_url = "https://images.unsplash.com/photo-1587202372775-e229f172b9d7?q=80&w=1000&auto=format&fit=crop"

    def paste_and_frame(canvas, img_url, box, zoom=1.10):
        x1, y1, x2, y2 = box
        bw, bh = x2 - x1, y2 - y1
        raw_img = fetch_stock_image(img_url, (bw, bh))
        
        iw, ih = raw_img.size
        ratio = max(bw / iw, bh / ih) * zoom
        resized = raw_img.resize((int(iw * ratio), int(ih * ratio)), Image.Resampling.LANCZOS)
        
        left = (resized.width - bw) // 2
        top = (resized.height - bh) // 2
        cropped = resized.crop((left, top, left + bw, top + bh))
        
        processed_img = apply_gamer_filter(cropped)
        canvas.paste(processed_img, (x1, y1))
        
        d = ImageDraw.Draw(canvas)
        d.rectangle([x1, y1, x2, y2], outline=cyan_neon, width=8)

    # 1. Cabecera
    brand_text = "CUANTICO PC"
    bbox_b = draw.textbbox((0, 0), brand_text, font=font_brand)
    bw_w = bbox_b[2] - bbox_b[0]
    bx = (W - bw_w) // 2
    by = 90

    glow_brand = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd_b = ImageDraw.Draw(glow_brand)
    for _ in range(12):
        gd_b.text((bx, by), brand_text, font=font_brand, fill=magenta_neon)
    glow_brand = glow_brand.filter(ImageFilter.GaussianBlur(25))
    img.alpha_composite(glow_brand)

    draw = ImageDraw.Draw(img)
    draw.text((bx, by), brand_text, font=font_brand, fill=white)

    # Tagline
    tagline_text = "HARDWARE & GAMING DE ALTO RENDIMIENTO"
    bbox_t = draw.textbbox((0, 0), tagline_text, font=font_tagline)
    tx_pos = (W - (bbox_t[2] - bbox_t[0])) // 2
    draw.text((tx_pos, 250), tagline_text, font=font_tagline, fill=cyan_neon)

    # 2. Imagen Central
    paste_and_frame(img, hero_img_url, (70, 320, 1010, 850))

    # 3. Encabezado Servicios
    sec_title = "TU PRÓXIMO NIVEL EMPIEZA ACÁ"
    bbox_s = draw.textbbox((0, 0), sec_title, font=font_title_sec)
    sx_pos = (W - (bbox_s[2] - bbox_s[0])) // 2
    draw.text((sx_pos, 890), sec_title, font=font_title_sec, fill=pink_neon)

    # 4. Pilares
    pillars = [
        "ARMADO DE PCS A MEDIDA Y ASESORAMIENTO",
        "COMPONENTES 100% ORIGINALES Y GARANTÍA",
        "ENVÍOS A TODO EL PAÍS CON SEGUIMIENTO",
        "TODOS LOS MEDIOS DE PAGO Y CUOTAS"
    ]

    start_y = 1030
    step_y = 90
    for i, text in enumerate(pillars):
        y_pos = start_y + (i * step_y)
        draw.rounded_rectangle([70, y_pos + 6, 98, y_pos + 34], radius=5, fill=magenta_neon)
        draw.ellipse([80, y_pos + 16, 88, y_pos + 24], fill=white)
        draw.text((115, y_pos), text, font=font_body, fill=white)

    # ============================================================
    # 5. CIERRE (CON AJUSTE AUTOMÁTICO DE ANCHO DE TEXTO)
    # ============================================================
    
    # Helper para reducir la fuente dinámicamente si se excede del margen derecho (max_w = 940px)
    def fit_text_font(text, font_name, max_w=940, start_size=32):
        size = start_size
        f = get_google_font(font_name, size)
        while draw.textbbox((0, 0), text, font=f)[2] > max_w and size > 14:
            size -= 1
            f = get_google_font(font_name, size)
        return f

    draw.text((70, 1470), "CONOCÉ NUESTRO CATÁLOGO COMPLETO", font=font_sub, fill=white)

    # Texto con font ajustado automáticamente para que entre en la placa
    text_asesoramiento = "ASESORATE POR PRIVADO CON NUESTROS ESPECIALISTAS"
    font_fit_sub = fit_text_font(text_asesoramiento, "Montserrat-SemiBold", max_w=940, start_size=32)
    draw.text((70, 1535), text_asesoramiento, font=font_fit_sub, fill=(180, 180, 210))

    draw.text((70, 1750), "WWW.CUANTICOPC.COM.AR", font=font_sub, fill=pink_neon)
    draw.text((70, 1800), "@CUANTICOPC", font=font_sub, fill=cyan_neon)

    img.convert("RGB").save(output_path, quality=95)
    return output_path

# ============================================================
# SUBIDA TEMPORAL DE IMAGEN Y META / INSTAGRAM API
# ============================================================

def upload_local_image_to_web(local_filepath):
    # 0. Intento principal en host propio (cuanticopc.com.ar)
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

    # 1. Respaldo rápido por tmpfiles.org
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

    # 2. Respaldo en FreeImage si hay API key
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


def publish_to_instagram(local_image_path, product_link=None):
    if not IG_USER_ID:
        return False, "Falta IG_USER_ID"
    if not ACCESS_TOKEN:
        return False, "Falta INSTAGRAM_ACCESS_TOKEN"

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
        try:
            # Distribución de frecuencia de campañas
            tipo_publicacion = random.choices(
                ["producto", "pcs_gamer", "branding", "notebooks", "accesorios"],
                weights=[65, 10, 10, 10, 5]
            )[0]

            if tipo_publicacion == "pcs_gamer":
                print(f"[{index}/{total}] Cargando imagen estática: campana_pcs_gamer.png")
                
                static_pcs_path = os.path.join(os.path.dirname(__file__), "campana_pcs_gamer.png")
                if not os.path.exists(static_pcs_path):
                    print(f"⚠️ Error: No se encontró '{static_pcs_path}' en el repositorio.")
                    continue

                image_path = f"temp_pcs_gamer_{product['id']}.jpg"
                img_static = Image.open(static_pcs_path).convert("RGB")
                img_static.save(image_path, "JPEG", quality=95)

                product["original_name"] = "Campaña Especial: PCs Gamer"
                product["ai_name"] = "🔥 ARMAR TU PC SOÑADA"
                product["is_on_demand"] = False
                product["price"] = "VER OFERTAS"
                product["permalink"] = SITE_URL

            elif tipo_publicacion == "branding":
                print(f"[{index}/{total}] Cargando imagen estática: campana_marca.png")
                
                static_branding_path = os.path.join(os.path.dirname(__file__), "campana_marca.png")
                if not os.path.exists(static_branding_path):
                    print(f"⚠️ Error: No se encontró '{static_branding_path}' en el repositorio.")
                    continue

                image_path = f"temp_branding_{product['id']}.jpg"
                img_static = Image.open(static_branding_path).convert("RGB")
                img_static.save(image_path, "JPEG", quality=95)

                product["original_name"] = "Campaña Institucional de Marca"
                product["ai_name"] = "🚀 CUANTICO PC"
                product["is_on_demand"] = False
                product["price"] = "TIENDA OFICIAL"
                product["permalink"] = SITE_URL

            elif tipo_publicacion == "notebooks":
                print(f"[{index}/{total}] Cargando imagen estática: campana_notebooks.png")
                
                static_notebooks_path = os.path.join(os.path.dirname(__file__), "campana_notebooks.png")
                if not os.path.exists(static_notebooks_path):
                    print(f"⚠️ Error: No se encontró '{static_notebooks_path}' en el repositorio.")
                    continue

                image_path = f"temp_notebooks_{product['id']}.jpg"
                img_static = Image.open(static_notebooks_path).convert("RGB")
                img_static.save(image_path, "JPEG", quality=95)

                product["original_name"] = "Campaña Especial: Notebooks"
                product["ai_name"] = "💻 NOTEBOOKS GAMER & TRABAJO"
                product["is_on_demand"] = False
                product["price"] = "VER CATÁLOGO"
                product["permalink"] = SITE_URL
            
            elif tipo_publicacion == "accesorios":
                print(
                    f"[{index}/{total}] "
                    "Cargando imagen estática: campana_accesorios.png"
                )

                static_accesorios_path = os.path.join(
                    os.path.dirname(__file__),
                    "campana_accesorios.png"
                )

                if not os.path.exists(static_accesorios_path):
                    print(
                        f"⚠️ No se encontró "
                        f"'{static_accesorios_path}'."
                    )
                    continue

                image_path = f"temp_accesorios_{product['id']}.jpg"
                img_static = Image.open(
                    static_accesorios_path
                ).convert("RGB")
                img_static.save(image_path, "JPEG", quality=95)

                product["original_name"] = "Campaña Especial: Accesorios"
                product["ai_name"] = "🎧 ACCESORIOS Y MÁS"
                product["is_on_demand"] = False
                product["price"] = "VER OFERTAS"
                product["permalink"] = SITE_URL
            else:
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
                success, result = publish_to_instagram(image_path, product["permalink"])
                if success:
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

                            with open(image_path, "rb") as photo:
                                bot.send_photo(
                                    TELEGRAM_CHAT_ID,
                                    photo,
                                    caption=caption,
                                    parse_mode="HTML",
                                )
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

            with open(image_path, "rb") as photo:
                bot.send_photo(
                    TELEGRAM_CHAT_ID,
                    photo,
                    caption=caption,
                    reply_markup=markup,
                    parse_mode="HTML",
                )

            user_choice["action"] = None
            bot.polling(non_stop=False, timeout=30, long_polling_timeout=30)

            if user_choice["action"] == "approve":
                success, result = publish_to_instagram(image_path, product["permalink"])
                if success:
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
