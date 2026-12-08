"""
C语起手式（C-Scaffold）自定义高辨识度图标生成脚本
生成多尺寸 Windows .ico（16~256px）与 512px PNG，采用 1024px 超采样抗锯齿绘制。
视觉隐喻：电光靛蓝渐变圆角徽章 + 粗壮纯白 C 字弧环 + 暖金琥珀“思维脚手架/挖空横条”节点。
"""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

ASSETS_DIR = Path(__file__).resolve().parent
SIZE = 1024


def lerp(a: float, b: float, t: float) -> int:
    return int(round(a + (b - a) * t))


def create_gradient_bg(size: int) -> Image.Image:
    """绘制对角线电光靛蓝 -> 宝石蓝 -> 青蓝渐变背景，并叠加轻微径向光晕。"""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    px = img.load()

    # 左上电光靛紫 -> 中间宝石钴蓝 -> 右下深邃湖青
    c0 = (79, 46, 255)    # #4F2EFF
    c1 = (37, 99, 235)    # #2563EB
    c2 = (6, 148, 162)    # #0694A2

    cx, cy = size * 0.34, size * 0.30
    max_r = size * 0.65

    for y in range(size):
        ny = y / (size - 1)
        for x in range(size):
            nx = x / (size - 1)
            t = min(1.0, max(0.0, (nx * 0.58 + ny * 0.42)))
            if t < 0.55:
                k = t / 0.55
                r = lerp(c0[0], c1[0], k)
                g = lerp(c0[1], c1[1], k)
                b = lerp(c0[2], c1[2], k)
            else:
                k = (t - 0.55) / 0.45
                r = lerp(c1[0], c2[0], k)
                g = lerp(c1[1], c2[1], k)
                b = lerp(c1[2], c2[2], k)

            # 左上柔和提亮光晕
            dist = math.hypot(x - cx, y - cy)
            glow = max(0.0, 1.0 - dist / max_r) ** 2.2
            r = min(255, int(r + glow * 42))
            g = min(255, int(g + glow * 34))
            b = min(255, int(b + glow * 26))
            px[x, y] = (r, g, b, 255)

    return img


def draw_thick_c_arc(layer: Image.Image, cx: float, cy: float, radius: float, thickness: float, color: tuple[int, int, int, int]) -> None:
    """用高密度圆点包络绘制极致顺滑、带圆润端帽的粗体几何 C 弧。"""
    draw = ImageDraw.Draw(layer)
    half_t = thickness / 2.0
    # 角度范围：52° 到 308°（开口朝正右，留出呼吸感清晰的脚手架窗口）
    start_deg = 52.0
    end_deg = 308.0
    steps = 480
    for i in range(steps + 1):
        deg = start_deg + (end_deg - start_deg) * (i / steps)
        rad = math.radians(deg)
        x = cx + radius * math.cos(rad)
        y = cy + radius * math.sin(rad)
        draw.ellipse((x - half_t, y - half_t, x + half_t, y + half_t), fill=color)


def draw_rounded_bar(draw: ImageDraw.ImageDraw, x0: float, y0: float, x1: float, y1: float, fill: tuple[int, int, int, int]) -> None:
    radius = (y1 - y0) / 2.0
    draw.rounded_rectangle((x0, y0, x1, y1), radius=radius, fill=fill)


def build_icon() -> Image.Image:
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))

    margin = 52
    corner_r = 225
    box = (margin, margin, SIZE - margin, SIZE - margin)

    # 1. 柔和外投影
    shadow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    s_draw = ImageDraw.Draw(shadow)
    s_draw.rounded_rectangle((margin, margin + 18, SIZE - margin, SIZE - margin + 18), radius=corner_r, fill=(15, 23, 42, 115))
    shadow = shadow.filter(ImageFilter.GaussianBlur(26))
    canvas.alpha_composite(shadow)

    # 2. 圆角渐变底板
    bg_grad = create_gradient_bg(SIZE)
    mask = Image.new("L", (SIZE, SIZE), 0)
    m_draw = ImageDraw.Draw(mask)
    m_draw.rounded_rectangle(box, radius=corner_r, fill=255)
    tile = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    tile.paste(bg_grad, (0, 0), mask)
    canvas.alpha_composite(tile)

    # 3. 微妙内高光描边（增强桌面与任务栏边缘清晰度）
    rim = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    r_draw = ImageDraw.Draw(rim)
    r_draw.rounded_rectangle((margin + 6, margin + 6, SIZE - margin - 6, SIZE - margin - 6), radius=corner_r - 6, outline=(255, 255, 255, 72), width=12)
    canvas.alpha_composite(rim)

    # 4. 背景暗纹装饰圆环（极克制的科技工程感）
    deco = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d_draw = ImageDraw.Draw(deco)
    d_draw.ellipse((150, 150, 874, 874), outline=(255, 255, 255, 24), width=8)
    canvas.alpha_composite(deco)

    # 5. 粗壮纯白几何 C 字母主体 + 柔和立体投影
    c_cx, c_cy = 435.0, 512.0
    c_radius = 232.0
    c_thick = 108.0

    c_shadow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw_thick_c_arc(c_shadow, c_cx + 8, c_cy + 18, c_radius, c_thick, (15, 23, 42, 120))
    c_shadow = c_shadow.filter(ImageFilter.GaussianBlur(18))
    canvas.alpha_composite(c_shadow)

    c_main = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw_thick_c_arc(c_main, c_cx, c_cy, c_radius, c_thick, (255, 255, 255, 255))
    canvas.alpha_composite(c_main)

    # 6. 右侧亮金/琥珀“思维脚手架挖空阶梯 + 逻辑节点”（与 C 弧保持干净负空间）
    accent_shadow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    as_draw = ImageDraw.Draw(accent_shadow)
    bars = [
        (588, 404, 816, 460),  # 上条
        (548, 484, 848, 540),  # 中条（主空位，最长最醒目）
        (588, 564, 780, 620),  # 下条
    ]
    for x0, y0, x1, y1 in bars:
        draw_rounded_bar(as_draw, x0 + 6, y0 + 14, x1 + 6, y1 + 14, (15, 23, 42, 125))
    accent_shadow = accent_shadow.filter(ImageFilter.GaussianBlur(14))
    canvas.alpha_composite(accent_shadow)

    accent = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    a_draw = ImageDraw.Draw(accent)
    bar_colors = [
        (253, 224, 71, 255),   # 亮柠檬金 #FDE047
        (251, 191, 36, 255),   # 琥珀金 #FBBF24
        (251, 146, 60, 255),   # 暖橘金 #FB923C
    ]
    for (x0, y0, x1, y1), col in zip(bars, bar_colors):
        draw_rounded_bar(a_draw, x0, y0, x1, y1, col)

    # C 弧圆心处的青白逻辑节点（象征思维起点）
    dot_x, dot_y, dot_r = 435, 512, 44
    a_draw.ellipse((dot_x - dot_r, dot_y - dot_r, dot_x + dot_r, dot_y + dot_r), fill=(56, 189, 248, 255))
    inner_r = 21
    a_draw.ellipse((dot_x - inner_r, dot_y - inner_r, dot_x + inner_r, dot_y + inner_r), fill=(255, 255, 255, 255))

    canvas.alpha_composite(accent)
    return canvas


def main() -> None:
    icon = build_icon()

    png_path = ASSETS_DIR / "app_icon.png"
    ico_path = ASSETS_DIR / "app_icon.ico"

    icon_512 = icon.resize((512, 512), Image.Resampling.LANCZOS)
    icon_512.save(png_path, format="PNG")

    ico_sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)]
    icon.save(ico_path, format="ICO", sizes=ico_sizes)
    print(f"Generated: {png_path} and {ico_path}")


if __name__ == "__main__":
    main()
