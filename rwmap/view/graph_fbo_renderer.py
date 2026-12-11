"""节点图连线：离屏 FBO + 实例化 GL 的混合渲染器。

与 :mod:`graph_gpu_renderer` 的实验性 ``QOpenGLWidget`` 方案不同，本渲染器
**不接管 QGraphicsView 的 viewport**，也不与它叠加原生窗口：

1. Python 侧只负责收集/打包边数据（复用 graph_gpu_renderer 的纯函数）；
2. Qt/C++ 侧开一个隐藏 ``QWindow`` + ``QOpenGLContext``，用同一套 SDF
   shader 把所有贝塞尔线段和箭头一次 instanced draw 画进 ``QOpenGLFramebufferObject``；
3. ``fbo.toImage()`` 得到透明 QImage，交回 QPainter 作为背景层贴图，
   节点、文字、框选仍由 QGraphicsView 原生绘制，层级天然正确。

这样避开 Windows 下 QOpenGLWidget 与 QGraphicsView 的 HWND 遮挡 / FBO 分离
问题，又不引入 numpy（发行版 spec 排除了 numpy），失败时自动回退 QPainter。

环境变量
--------
* 默认关闭：FBO 路径在本机 Qt/ANGLE 下偶发「贴图有像素但 drawImage 画不出」
  （状态栏显示 FBO-GL、边数正常，屏幕却一条线都没有），且它在 FBO 模式下
  会跳过所有 QPainter 连线，一旦贴图异常就整张线消失。可靠性优先，默认回退
  QPainter；QPainter 路径已优化到 2000 边约 59ms，普通地图完全够用。
* ``RWMAP_GRAPH_FBO=force``：显式开启 FBO 实验路径（超大图性能优化用）。
* ``RWMAP_GRAPH_FBO=0``：强制关闭（等同默认）。
"""
from __future__ import annotations

import os
from array import array

# GL/QtOpenGL 相关类一律 lazy import：模块导入本身不依赖 GL 绑定，
# frozen 环境缺绑定时也能安全 import 并回退。
from .graph_gpu_renderer import (
    FLOATS_PER_INSTANCE,
    IDX_COLOR,
    IDX_CTRL0,
    IDX_CTRL1,
    IDX_CTRL2,
    IDX_CTRL3,
    IDX_DIR,
    IDX_FLAGS,
    IDX_SCALE,
    IDX_TIP,
    VERTICES_PER_INSTANCE,
    _build_shaders,
    _HEADER_300ES,
    _HEADER_330,
    _renderer_is_software,
)

_FBO_GL_IMPORT_ERROR: str | None = None


def _image_has_visible_pixels(img) -> bool:
    """稀疏扫描 alpha 通道，判断贴图是否真的画出了东西。

    FBO toImage 固定为 ARGB32_Premultiplied（4 字节/像素，alpha 在偏移 3）。
    逐像素检查 alpha 但遇到第一个非透明像素立即返回；只有全空图才扫完整张，
    而全空图意味着 FBO 异常、马上要回退 QPainter，偶发一次开销可接受。
    """
    try:
        bits = img.constBits()
        nbytes = img.sizeInBytes()
        if hasattr(bits, "setsize"):
            bits.setsize(nbytes)
        for i in range(3, nbytes, 4):        # ARGB32: alpha 在每像素第 4 字节
            if bits[i]:
                return True
    except Exception:                        # noqa: BLE001 - 读不到就当没有像素
        return False
    return False


def _import_fbo_gl():
    """只导入 FBO 路径需要的 GL 类，不依赖 QOpenGLWidget 绑定。"""
    global _FBO_GL_IMPORT_ERROR
    if _FBO_GL_IMPORT_ERROR is not None:
        return None
    try:
        from PySide6.QtOpenGL import (
            QOpenGLBuffer, QOpenGLShader, QOpenGLShaderProgram,
            QOpenGLVertexArrayObject, QOpenGLFunctions_3_3_Core,
            QOpenGLFunctions_4_5_Core,
        )
        return dict(
            QOpenGLBuffer=QOpenGLBuffer, QOpenGLShader=QOpenGLShader,
            QOpenGLShaderProgram=QOpenGLShaderProgram,
            QOpenGLVertexArrayObject=QOpenGLVertexArrayObject,
            QOpenGLFunctions_3_3_Core=QOpenGLFunctions_3_3_Core,
            QOpenGLFunctions_4_5_Core=QOpenGLFunctions_4_5_Core,
        )
    except Exception as exc:                      # noqa: BLE001
        _FBO_GL_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"
        return None


def probe_fbo_environment(force: bool | None = None) -> tuple[bool, str]:
    """快速探针：只判环境与开关，不创建 GL 上下文（真正的失败在 renderer 初始化时回退）。"""
    env = os.environ.get("RWMAP_GRAPH_FBO", "").lower()
    if env in ("0", "false", "off", "no"):
        return False, "环境变量 RWMAP_GRAPH_FBO=0 关闭"
    if force is None:
        force = env == "force"
    if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen" and not force:
        return False, "offscreen 无 GL 上下文"
    # 默认回退 QPainter：FBO 贴图异常时 QPainter 路径也被跳过，会整张线消失。
    # 只有显式 force 才启用实验性 FBO。
    if not force:
        return False, "FBO 连线默认关闭（设 RWMAP_GRAPH_FBO=force 开启）"
    gl = _import_fbo_gl()
    if gl is None:
        return False, "GL 模块不可用"
    return True, "离屏 FBO 可用（初始化时再探测上下文）"


class GraphEdgeFBORenderer:
    """把连线渲染到透明 QImage 的离屏 GL 渲染器。"""

    def __init__(self):
        self.gl = None
        self.ctx = None
        self.surface = None
        self.fbo = None
        self.bg_program = None
        self.edge_program = None
        self.vao = None
        self.vbo = None
        self.f = None
        self.ready = False
        self.fail_reason = ""
        self.renderer_name = ""

        self._buffer = array("f")
        self._instance_count = 0
        self._dirty = True
        self._generation = 0
        self._fbo_size = (0, 0)
        self._last_key = None
        self._last_image = None
        self._last_has_pixels = False
        self._buffer_allocated = False

    # ---- 生命周期 -----------------------------------------------------------
    def initialize(self) -> bool:
        """在 GUI 线程创建隐藏上下文、编译 shader、配置 VAO/VBO。"""
        gl = _import_fbo_gl()
        if gl is None:
            return self._fail("GL 模块不可用")
        try:
            from PySide6.QtGui import (
                QOpenGLContext, QSurfaceFormat, QWindow,
            )
            from PySide6.QtOpenGL import QOpenGLFramebufferObject
        except Exception as exc:                  # noqa: BLE001
            return self._fail(f"QtOpenGL 导入失败：{exc}")

        from PySide6.QtWidgets import QApplication
        if QApplication.instance() is None:
            return self._fail("无 QApplication")

        fmt = QSurfaceFormat()
        fmt.setVersion(3, 3)
        fmt.setProfile(QSurfaceFormat.CoreProfile)
        fmt.setRenderableType(QSurfaceFormat.OpenGL)
        fmt.setDepthBufferSize(0)
        fmt.setStencilBufferSize(0)

        self.gl = gl
        try:
            self.ctx = QOpenGLContext()
            self.ctx.setFormat(fmt)
            self.surface = QWindow()
            self.surface.setSurfaceType(QWindow.OpenGLSurface)
            self.surface.setFormat(fmt)
            self.surface.create()
            if not self.ctx.create() or not self.ctx.makeCurrent(self.surface):
                return self._fail("离屏 GL 上下文创建/绑定失败")
        except Exception as exc:                  # noqa: BLE001
            return self._fail(f"离屏 GL 上下文异常：{exc}")

        header = (_HEADER_300ES if self.ctx.isOpenGLES()
                  else _HEADER_330)
        try:
            self.bg_program, self.edge_program = _build_shaders(header, gl)
        except Exception as exc:                  # noqa: BLE001
            return self._fail(f"shader 编译失败：{exc}")

        # 优先 4.5（glBlendFuncSeparate / instanced 都有），退回 3.3。
        QO45 = gl["QOpenGLFunctions_4_5_Core"]
        QO33 = gl["QOpenGLFunctions_3_3_Core"]
        f = QO45()
        if not f.initializeOpenGLFunctions():
            f = QO33()
            if not f.initializeOpenGLFunctions():
                return self._fail("QOpenGLFunctions 初始化失败")
        self.f = f
        try:
            raw = f.glGetString(0x1F01)           # GL_RENDERER
            self.renderer_name = (raw.decode("utf-8", "ignore")
                                  if isinstance(raw, bytes) else str(raw or ""))
            env = os.environ.get("RWMAP_GRAPH_FBO", "").lower()
            if _renderer_is_software(self.renderer_name) and env != "force":
                return self._fail(f"软件渲染回退：{self.renderer_name}")
        except Exception:                          # noqa: BLE001 - 取不到渲染器名不致命
            self.renderer_name = ""

        try:
            self.vao = gl["QOpenGLVertexArrayObject"]()
            self.vao.create()
            self.vbo = gl["QOpenGLBuffer"](gl["QOpenGLBuffer"].VertexBuffer)
            self.vbo.create()

            self.vao.bind()
            self.vbo.bind()
            self.edge_program.bind()
            stride = FLOATS_PER_INSTANCE * 4
            layout = (
                (0, 2, IDX_CTRL0 * 4), (1, 2, IDX_CTRL1 * 4),
                (2, 2, IDX_CTRL2 * 4), (3, 2, IDX_CTRL3 * 4),
                (4, 4, IDX_COLOR * 4), (5, 2, IDX_TIP * 4),
                (6, 2, IDX_DIR * 4), (7, 1, IDX_FLAGS * 4),
                (8, 1, IDX_SCALE * 4),
            )
            for loc, size, offset_bytes in layout:
                self.edge_program.enableAttributeArray(loc)
                # PySide6 6.12 + ANGLE：必须用 Qt 高层 API，底层
                # glVertexAttribPointer(c_void_p(offset)) 在本机读不到属性。
                self.edge_program.setAttributeBuffer(
                    loc, 0x1406, offset_bytes, size, stride)
                f.glVertexAttribDivisor(loc, 1)
            self.edge_program.release()
            self.vbo.release()
            self.vao.release()
        except Exception as exc:                  # noqa: BLE001
            return self._fail(f"VAO/VBO 配置失败：{exc}")

        # 确认 FBO 对象可用（这里只建 1x1，真正尺寸在 render 时按需创建）。
        try:
            probe = QOpenGLFramebufferObject(1, 1)
            if not probe.isValid():
                return self._fail("QOpenGLFramebufferObject 不可用")
            probe.release()
        except Exception as exc:                  # noqa: BLE001
            return self._fail(f"FBO 创建失败：{exc}")

        self.ctx.doneCurrent()
        self.ready = True
        self.fail_reason = ""
        return True

    def _fail(self, reason: str) -> bool:
        self.fail_reason = reason
        self.ready = False
        try:
            if self.ctx is not None:
                self.ctx.doneCurrent()
        except Exception:                          # noqa: BLE001
            pass
        return False

    def cleanup(self):
        try:
            if self.ctx is not None and self.surface is not None:
                self.ctx.makeCurrent(self.surface)
                for obj in (self.vbo, self.vao, self.edge_program,
                            self.bg_program):
                    try:
                        if obj is not None:
                            obj.destroy()
                    except Exception:               # noqa: BLE001
                        pass
                if self.fbo is not None:
                    try:
                        self.fbo.release()
                    except Exception:               # noqa: BLE001
                        pass
                self.ctx.doneCurrent()
        except Exception:                          # noqa: BLE001
            pass
        self.ready = False
        self.fbo = None
        self.vao = None
        self.vbo = None
        self.ctx = None
        self.surface = None

    # ---- 几何 ---------------------------------------------------------------
    def mark_geometry_dirty(self):
        self._dirty = True

    def set_geometry(self, data: array, count: int):
        self._buffer = data
        self._instance_count = count
        self._buffer_allocated = False
        self._dirty = False
        self._generation += 1
        self._last_key = None

    # ---- 绘制 ---------------------------------------------------------------
    def _ensure_fbo(self, w: int, h: int) -> bool:
        if self.fbo is not None and self._fbo_size == (w, h) and self.fbo.isValid():
            return True
        from PySide6.QtOpenGL import (
            QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat,
        )
        fmt = QOpenGLFramebufferObjectFormat()
        fmt.setAttachment(QOpenGLFramebufferObject.Attachment.NoAttachment)
        fmt.setSamples(0)
        fbo = QOpenGLFramebufferObject(w, h, fmt)
        if not fbo.isValid():
            return False
        if self.fbo is not None:
            try:
                self.fbo.release()
            except Exception:                       # noqa: BLE001
                pass
        self.fbo = fbo
        self._fbo_size = (w, h)
        self._buffer_allocated = False
        self._last_key = None
        return True

    def render_to_image(self, dev_w: int, dev_h: int,
                        scene_to_px: tuple[float, float, float, float]):
        """渲染并返回透明 QImage（设备像素尺寸）；失败返回 None。

        ``scene_to_px`` = (a, d, tx, ty)，来自 dock.graph_viewport_matrix()。
        同一尺寸 / 矩阵 / 几何世代直接复用缓存图像，平移缩放不动时零开销。
        """
        if not self.ready or self.f is None:
            return None
        if dev_w <= 0 or dev_h <= 0:
            return None
        key = (dev_w, dev_h, *scene_to_px, self._generation)
        if key == self._last_key and self._last_image is not None:
            return self._last_image
        if not self.ctx.makeCurrent(self.surface):
            self.ready = False
            self.fail_reason = "GL makeCurrent 失败"
            return None
        try:
            if not self._ensure_fbo(dev_w, dev_h):
                self.ready = False
                self.fail_reason = "FBO 分配失败"
                return None
            f = self.f
            f.glViewport(0, 0, dev_w, dev_h)
            self.fbo.bind()
            f.glDisable(0x0BA1)                    # GL_DEPTH_TEST
            f.glEnable(0x0BE2)                     # GL_BLEND
            # shader 输出直 alpha；FBO/toImage 存预乘 alpha，故 RGB 用 SRC_ALPHA、
            # alpha 用 ONE，避免重叠线段把 alpha 乘平方。
            f.glBlendFuncSeparate(0x0302, 0x0303, 1, 0x0303)
            f.glClearColor(0.0, 0.0, 0.0, 0.0)
            f.glClear(0x4000)                      # GL_COLOR_BUFFER_BIT

            if self._instance_count and len(self._buffer):
                a, d, tx, ty = scene_to_px
                prog = self.edge_program
                f.glUseProgram(prog.programId())

                def u1f(name, v):
                    f.glUniform1f(prog.uniformLocation(name), float(v))
                def u2f(name, x, y):
                    f.glUniform2f(prog.uniformLocation(name), float(x), float(y))
                def u4f(name, x, y, z, w):
                    f.glUniform4f(prog.uniformLocation(name), *map(float, (x, y, z, w)))

                u2f("uViewportPx", dev_w, dev_h)
                u4f("uSceneToPx", a, d, tx, ty)
                u1f("uHalfWidthPx", 0.9)
                u1f("uViewportPxH", float(dev_h))

                self.vao.bind()
                self.vbo.bind()
                blob = self._buffer.tobytes()
                nbytes = len(blob)
                if not self._buffer_allocated:
                    self.vbo.allocate(blob, nbytes)
                    self._buffer_allocated = True
                elif nbytes == self.vbo.size():
                    self.vbo.write(0, blob, nbytes)
                else:
                    self.vbo.allocate(blob, nbytes)
                f.glDrawArraysInstanced(0x0004, 0, VERTICES_PER_INSTANCE,
                                        self._instance_count)
                self.vbo.release()
                self.vao.release()
                f.glUseProgram(0)
            # 确保 ANGLE/驱动把绘制真正刷进 FBO，偶发首像素为 0 的抖动来自异步提交
            f.glFinish()

            img = self.fbo.toImage()
            self.fbo.release()
            self.ctx.doneCurrent()
            # 本机 Qt/ANGLE 实测坑：FBO toImage() 返回的 QImage 若直接交给
            # QPainter.drawImage，首帧可能画出全透明（状态栏显示 FBO-GL、边数
            # 正常、像素读出来却有内容，但屏幕上看不到线）。必须在**释放 FBO、
            # doneCurrent 之后**调用 constBits() 读取一次底层像素，强制 Qt 具体化
            # 图像数据；constBits() 只取指针、不遍历像素，开销可忽略。
            # copy() 和 doneCurrent 之前读取都无效，别挪位置。
            img.constBits()
            self._last_key = key
            self._last_image = img
            self._last_has_pixels = _image_has_visible_pixels(img)
            return img
        except Exception as exc:                  # noqa: BLE001
            self.ready = False
            self.fail_reason = f"FBO 渲染异常：{exc}"
            try:
                self.fbo.release()
                self.ctx.doneCurrent()
            except Exception:                      # noqa: BLE001
                pass
            return None
