"""Mezclador por GPU: compone los cuadros en OpenGL y devuelve las lecturas para salidas y monitores."""
from __future__ import annotations

import moderngl
import numpy as np

VERTEX = """
#version 330
in vec2 in_pos;
uniform vec4 u_fill;
uniform vec4 u_crop;
uniform float u_flip;
out vec2 v_uv;
out vec2 v_pos;
void main() {
    vec2 p = mix(u_crop.xy, u_crop.zw, in_pos);
    v_uv = p;
    vec2 pos = u_fill.xy + p * u_fill.zw;
    v_pos = pos;
    gl_Position = vec4(pos.x * 2.0 - 1.0, (1.0 - pos.y * 2.0) * u_flip, 0.0, 1.0);
}
"""

FRAGMENT = """
#version 330
in vec2 v_uv;
in vec2 v_pos;
uniform int u_mode;            // 0 yuv, 1 rgba recto, 2 rgba premultiplicado, 3 color
uniform vec4 u_clip;
uniform float u_key_on;
uniform vec3 u_key;            // color clave
uniform vec3 u_key_set;        // tolerancia, suavizado, derrame
uniform sampler2D u_tex0;
uniform sampler2D u_tex1;
uniform sampler2D u_tex2;
uniform float u_scale0;
uniform float u_scale1;
uniform mat3 u_csc;
uniform float u_opacity;
uniform vec4 u_color;
uniform float u_cc_on;         // corrección de color (ver engine.cc_uniforms)
uniform vec3 u_cc_gain;
uniform vec3 u_cc_lift;
uniform vec3 u_cc_gamma;       // ya invertida: 1 / gamma
uniform mat3 u_cc_matrix;      // tono y saturación
out vec4 f_color;
vec2 chroma(vec3 c) {
    return vec2(dot(c, vec3(-0.1146, -0.3854, 0.5)), dot(c, vec3(0.5, -0.4542, -0.0458)));
}
void main() {
    if (v_pos.x < u_clip.x || v_pos.y < u_clip.y || v_pos.x > u_clip.z || v_pos.y > u_clip.w) discard;
    vec4 c;
    if (u_mode == 0) {
        vec2 uv1 = vec2(v_uv.x * u_scale1, v_uv.y);
        vec3 yuv = vec3(texture(u_tex0, vec2(v_uv.x * u_scale0, v_uv.y)).r,
                        texture(u_tex1, uv1).r, texture(u_tex2, uv1).r) - vec3(0.0627, 0.5020, 0.5020);
        c = vec4(clamp(u_csc * yuv, 0.0, 1.0), 1.0);
    } else if (u_mode == 1) {
        c = texture(u_tex0, vec2(v_uv.x * u_scale0, v_uv.y));
        c.rgb *= c.a;
    } else if (u_mode == 2) {
        c = texture(u_tex0, vec2(v_uv.x * u_scale0, v_uv.y));
    } else {
        c = vec4(u_color.rgb * u_color.a, u_color.a);
    }
    if (u_key_on > 0.5 && c.a > 0.0) {
        vec3 rgb = c.rgb / c.a;
        float alpha = smoothstep(u_key_set.x, u_key_set.x + u_key_set.y + 0.0001, distance(chroma(rgb), chroma(u_key)));
        // Derrame: el canal del color clave no puede superar a los otros dos.
        if (u_key.g >= u_key.r && u_key.g >= u_key.b) {
            rgb.g = mix(rgb.g, min(rgb.g, max(rgb.r, rgb.b)), u_key_set.z);
        } else if (u_key.b >= u_key.r) {
            rgb.b = mix(rgb.b, min(rgb.b, max(rgb.r, rgb.g)), u_key_set.z);
        } else {
            rgb.r = mix(rgb.r, min(rgb.r, max(rgb.g, rgb.b)), u_key_set.z);
        }
        c = vec4(rgb, 1.0) * (c.a * alpha);
    }
    // Después del chroma: la clave se calcula con los colores de la cámara, no con los corregidos.
    if (u_cc_on > 0.5 && c.a > 0.0) {
        vec3 rgb = c.rgb / c.a;
        rgb = rgb * u_cc_gain + u_cc_lift * (1.0 - rgb);
        rgb = pow(max(rgb, 0.0), u_cc_gamma);
        c = vec4(clamp(u_cc_matrix * rgb, 0.0, 1.0) * c.a, c.a);
    }
    f_color = c * u_opacity;
}
"""

BLIT_VERTEX = """
#version 330
in vec2 in_pos;
uniform float u_flip;
out vec2 v_uv;
void main() {
    v_uv = in_pos;
    gl_Position = vec4(in_pos.x * 2.0 - 1.0, (in_pos.y * 2.0 - 1.0) * u_flip, 0.0, 1.0);
}
"""

BLIT_FRAGMENT = """
#version 330
in vec2 v_uv;
uniform sampler2D u_src;
out vec4 f_color;
void main() { f_color = vec4(texture(u_src, v_uv).rgb, 1.0); }
"""

# RGB → NV12 (BT.709, rango limitado) en una sola textura de un canal de alto 3/2:
# la fila 0 leída es la superior de la imagen, lista para FFmpeg y NDI.
NV12_FRAGMENT = """
#version 330
uniform sampler2D u_src;
uniform vec2 u_size;
out vec4 f_color;
void main() {
    vec2 fc = gl_FragCoord.xy;
    float v;
    if (fc.y < u_size.y) {
        vec3 c = texture(u_src, vec2(fc.x / u_size.x, 1.0 - fc.y / u_size.y)).rgb;
        v = 0.0627 + dot(c, vec3(0.1826, 0.6142, 0.0620));
    } else {
        float row = floor(fc.y - u_size.y);
        float col = floor(fc.x);
        float pair = floor(col / 2.0);
        vec3 c = texture(u_src, vec2((2.0 * pair + 1.0) / u_size.x, 1.0 - (2.0 * row + 1.0) / u_size.y)).rgb;
        v = 0.5020 + (mod(col, 2.0) < 0.5 ? dot(c, vec3(-0.1006, -0.3386, 0.4392))
                                           : dot(c, vec3(0.4392, -0.3989, -0.0403)));
    }
    f_color = vec4(v, 0.0, 0.0, 1.0);
}
"""

# Columnas de mat3 (coeficientes de Y, U, V) para rango limitado.
CSC = {
    "709": (1.1644, 1.1644, 1.1644, 0.0, -0.2132, 2.1124, 1.7927, -0.5329, 0.0),
    "601": (1.1644, 1.1644, 1.1644, 0.0, -0.3918, 2.0172, 1.5960, -0.8130, 0.0),
}

MONITOR_SIZE = (640, 360)
THUMB_SIZE = (160, 90)
THUMB_COLUMNS = 8
THUMB_ROWS = 4


class _AsyncReader:
    """Lectura de un framebuffer sin frenar el render.

    Leer directo obliga a esperar a que la GPU termine todo el cuadro. En cambio se pide la
    copia a un búfer de la GPU en este tick y se recoge en el siguiente, cuando ya está lista:
    lo que vuelve es siempre la lectura del pedido anterior (un cuadro de atraso).
    """

    def __init__(self, ctx, size):
        self._buffers = [ctx.buffer(reserve=size) for _ in range(2)]
        self._full = [False, False]
        self._index = 0

    def swap(self, fbo, components):
        """Pide la lectura de `fbo` y devuelve la del pedido anterior (None la primera vez)."""
        index = self._index
        fbo.read_into(self._buffers[index], components=components, alignment=1)
        self._full[index] = True
        self._index = previous = 1 - index
        return self._buffers[previous].read() if self._full[previous] else None

    def reset(self):
        self._full = [False, False]


class Mixer:
    def __init__(self, ctx, fmt):
        self.ctx = ctx
        self.fmt = fmt
        w, h = fmt.width, fmt.height
        quad = ctx.buffer(np.array([0, 0, 1, 0, 0, 1, 1, 1], "f4").tobytes())
        self._prog = ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
        self._blit = ctx.program(vertex_shader=BLIT_VERTEX, fragment_shader=BLIT_FRAGMENT)
        self._nv12 = ctx.program(vertex_shader=BLIT_VERTEX, fragment_shader=NV12_FRAGMENT)
        self._vao = ctx.vertex_array(self._prog, [(quad, "2f", "in_pos")])
        self._vao_blit = ctx.vertex_array(self._blit, [(quad, "2f", "in_pos")])
        self._vao_nv12 = ctx.vertex_array(self._nv12, [(quad, "2f", "in_pos")])
        for name, unit in (("u_tex0", 0), ("u_tex1", 1), ("u_tex2", 2)):
            self._prog[name].value = unit
        self._nv12["u_size"].value = (w, h)
        self._nv12["u_flip"].value = 1.0

        self.program_tex = ctx.texture((w, h), 4)
        self.program_fbo = ctx.framebuffer([self.program_tex])
        self._nv12_fbo = ctx.framebuffer([ctx.texture((w, h * 3 // 2), 1)])
        mw, mh = MONITOR_SIZE
        self._monitor_fbo = ctx.framebuffer([ctx.texture((mw * 2, mh), 4)])
        tw, th = THUMB_SIZE
        self._thumb_fbo = ctx.framebuffer([ctx.texture((tw * THUMB_COLUMNS, th * THUMB_ROWS), 4)])
        self._nv12_reader = _AsyncReader(ctx, w * h * 3 // 2)
        self._monitor_reader = _AsyncReader(ctx, mw * 2 * mh * 4)
        self._thumb_reader = _AsyncReader(ctx, tw * THUMB_COLUMNS * th * THUMB_ROWS * 4)
        self._still_fbo = None      # capturas a resolución completa (se crea con la primera)
        self._groups = {}   # composición → (textura, framebuffer) ya dibujada en este tick
        self._group_pool = []
        self._live = {}     # uid del cuadro → (spec, texturas)
        self._pool = {}     # spec → conjuntos de texturas libres
        self._used = set()

    # ---- texturas ----
    def _textures(self, frame):
        self._used.add(frame.uid)
        entry = self._live.get(frame.uid)
        if entry is not None:
            return entry[1]
        spec = frame.spec
        free = self._pool.get(spec)
        textures = free.pop() if free else self._create(spec)
        if frame.kind == "yuv":
            for texture, plane in zip(textures, frame.planes()):
                texture.write(plane)
        else:
            textures[0].write(frame.data)
        self._live[frame.uid] = (spec, textures)
        return textures

    def _create(self, spec):
        if spec[0] == "yuv":
            sizes = ((spec[1], spec[2], 1), (spec[3], spec[4], 1), (spec[3], spec[4], 1))
        else:
            sizes = ((spec[1], spec[2], 4),)
        textures = []
        for width, height, components in sizes:
            texture = self.ctx.texture((width, height), components)
            texture.repeat_x = texture.repeat_y = False
            if spec[0] == "rgba" and spec[3]:
                texture.swizzle = "BGRA"
            textures.append(texture)
        return textures

    def end_tick(self):
        """Devuelve al pool las texturas de cuadros que ya no se dibujaron en este tick."""
        for uid in [u for u in self._live if u not in self._used]:
            spec, textures = self._live.pop(uid)
            free = self._pool.setdefault(spec, [])
            if len(free) < 4:
                free.append(textures)
            else:
                for texture in textures:
                    texture.release()
        self._used = set()
        self._group_pool.extend(self._groups.values())
        self._groups = {}
        while len(self._group_pool) > 6:
            texture, fbo = self._group_pool.pop()
            fbo.release()
            texture.release()

    # ---- dibujo ----
    def _prepare(self, draws, depth=0):
        """Dibuja cada composición en su propia textura (una vez por tick) antes de usarla."""
        for draw in draws:
            if draw.children is None or draw.group in self._groups or depth > 4:
                continue
            self._prepare(draw.children, depth + 1)
            if self._group_pool:
                texture, fbo = self._group_pool.pop()
            else:
                texture = self.ctx.texture((self.fmt.width, self.fmt.height), 4)
                texture.repeat_x = texture.repeat_y = False
                fbo = self.ctx.framebuffer([texture])
            fbo.use()
            self.ctx.viewport = (0, 0, self.fmt.width, self.fmt.height)
            self.ctx.clear(0.0, 0.0, 0.0, 0.0)
            self.ctx.enable(moderngl.BLEND)
            self.ctx.blend_func = (moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA)
            self._groups[draw.group] = (texture, fbo)
            self._draw(draw.children, -1.0)     # volteada: la fila 0 de la textura queda arriba

    def _draw(self, draws, flip):
        prog = self._prog
        prog["u_flip"].value = flip
        for draw in draws:
            frame = draw.frame
            if draw.opacity <= 0.0 or (frame is None and draw.children is None):
                continue
            if draw.children is not None:
                group = self._groups.get(draw.group)
                if group is None:
                    continue
                group[0].use(0)
                prog["u_scale0"].value = 1.0
                prog["u_mode"].value = 2
            elif frame.kind == "color":
                prog["u_mode"].value = 3
                prog["u_color"].value = frame.color
            else:
                textures = self._textures(frame)
                for unit, texture in enumerate(textures):
                    texture.use(unit)
                prog["u_scale0"].value = frame.scale0
                if frame.kind == "yuv":
                    prog["u_mode"].value = 0
                    prog["u_scale1"].value = frame.scale1
                    prog["u_csc"].value = CSC[frame.matrix]
                else:
                    prog["u_mode"].value = 2 if frame.premultiplied else 1
            prog["u_opacity"].value = draw.opacity
            prog["u_fill"].value = draw.fill
            prog["u_crop"].value = draw.crop
            prog["u_clip"].value = draw.clip
            key = draw.key
            prog["u_key_on"].value = 1.0 if key else 0.0
            if key:
                prog["u_key"].value = key[:3]
                prog["u_key_set"].value = key[3:6]
            cc = draw.cc
            prog["u_cc_on"].value = 1.0 if cc else 0.0
            if cc:
                prog["u_cc_gain"].value = cc[0:3]
                prog["u_cc_lift"].value = cc[3:6]
                prog["u_cc_gamma"].value = cc[6:9]
                prog["u_cc_matrix"].value = cc[9:18]
            self._vao.render(moderngl.TRIANGLE_STRIP)

    def render_program(self, draws):
        ctx = self.ctx
        self._prepare(draws)
        self.program_fbo.use()
        ctx.viewport = (0, 0, self.fmt.width, self.fmt.height)
        ctx.clear(0.0, 0.0, 0.0, 1.0)
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = (moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA)
        self._draw(draws, 1.0)

    def _convert_nv12(self):
        ctx = self.ctx
        self._nv12_fbo.use()
        ctx.viewport = (0, 0, self.fmt.width, self.fmt.height * 3 // 2)
        ctx.disable(moderngl.BLEND)
        self.program_tex.use(0)
        self._vao_nv12.render(moderngl.TRIANGLE_STRIP)

    def read_nv12(self):
        self._convert_nv12()
        return self._nv12_fbo.read(components=1, alignment=1)

    def read_nv12_async(self):
        """El programa de este tick en NV12 queda pedido; vuelve el del tick anterior (o None)."""
        self._convert_nv12()
        return self._nv12_reader.swap(self._nv12_fbo, 1)

    def reset_nv12_async(self):
        self._nv12_reader.reset()

    def render_monitors(self, preview_draws):
        """Preview (izquierda) y programa (derecha) en una sola lectura reducida."""
        ctx = self.ctx
        mw, mh = MONITOR_SIZE
        self._prepare(preview_draws)
        self._monitor_fbo.use()
        ctx.viewport = (0, 0, mw * 2, mh)
        ctx.clear(0.0, 0.0, 0.0, 1.0)
        ctx.viewport = (0, 0, mw, mh)
        ctx.enable(moderngl.BLEND)
        self._draw(preview_draws, -1.0)
        ctx.viewport = (mw, 0, mw, mh)
        ctx.disable(moderngl.BLEND)
        self.program_tex.use(0)
        self._blit["u_flip"].value = -1.0
        self._vao_blit.render(moderngl.TRIANGLE_STRIP)
        return self._monitor_reader.swap(self._monitor_fbo, 4)     # la del tick anterior (o None)

    def render_still(self, draws=None):
        """Captura a resolución completa, RGBA premultiplicado con la fila 0 arriba: el programa
        (draws None) o los dibujos indicados sobre fondo transparente. Lectura directa: es
        ocasional y la pide alguien, no frena el render de todos los cuadros."""
        ctx = self.ctx
        w, h = self.fmt.width, self.fmt.height
        if self._still_fbo is None:
            self._still_fbo = ctx.framebuffer([ctx.texture((w, h), 4)])
        if draws is not None:
            self._prepare(draws)
        self._still_fbo.use()
        ctx.viewport = (0, 0, w, h)
        if draws is None:
            ctx.clear(0.0, 0.0, 0.0, 1.0)
            ctx.disable(moderngl.BLEND)
            self.program_tex.use(0)
            self._blit["u_flip"].value = -1.0
            self._vao_blit.render(moderngl.TRIANGLE_STRIP)
        else:
            ctx.clear(0.0, 0.0, 0.0, 0.0)
            ctx.enable(moderngl.BLEND)
            ctx.blend_func = (moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA)
            self._draw(draws, -1.0)
        return self._still_fbo.read(components=4, alignment=1)

    def render_thumbs(self, draws):
        ctx = self.ctx
        tw, th = THUMB_SIZE
        self._prepare(draws)
        self._thumb_fbo.use()
        ctx.viewport = (0, 0, tw * THUMB_COLUMNS, th * THUMB_ROWS)
        ctx.clear(0.0, 0.0, 0.0, 1.0)
        ctx.enable(moderngl.BLEND)
        for index, draw in enumerate(draws[:THUMB_COLUMNS * THUMB_ROWS]):
            # Con la imagen volteada la fila 0 de la lectura es la primera de la grilla.
            ctx.viewport = ((index % THUMB_COLUMNS) * tw, (index // THUMB_COLUMNS) * th, tw, th)
            self._draw([draw], -1.0)
        return self._thumb_reader.swap(self._thumb_fbo, 4)       # la del pedido anterior (o None)

    def present(self, width, height):
        """Dibuja el programa en la ventana activa manteniendo la relación de aspecto."""
        ctx = self.ctx
        ctx.screen.use()
        ctx.viewport = (0, 0, width, height)
        ctx.clear(0.0, 0.0, 0.0, 1.0)
        scale = min(width / self.fmt.width, height / self.fmt.height)
        vw, vh = int(self.fmt.width * scale), int(self.fmt.height * scale)
        ctx.viewport = ((width - vw) // 2, (height - vh) // 2, vw, vh)
        ctx.disable(moderngl.BLEND)
        self.program_tex.use(0)
        self._blit["u_flip"].value = 1.0
        self._vao_blit.render(moderngl.TRIANGLE_STRIP)
