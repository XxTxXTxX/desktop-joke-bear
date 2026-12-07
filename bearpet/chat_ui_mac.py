"""聊天输入气泡（macOS）：一个小气泡只用来输入，熊的回复直接显示在它头顶。

用户说的话停留在气泡里；熊的 response 通过 brain.say 正常出现在熊头上，
不再有对话记录窗口。
"""
from __future__ import annotations

from objc import super as objc_super
from AppKit import (
    NSApplication,
    NSApplicationActivationPolicyAccessory,
    NSApplicationActivationPolicyRegular,
    NSBackingStoreBuffered,
    NSBitmapImageRep,
    NSColor,
    NSDeviceRGBColorSpace,
    NSFont,
    NSFloatingWindowLevel,
    NSMakeRect,
    NSMakeSize,
    NSMenu,
    NSMenuItem,
    NSPanel,
    NSSecureTextField,
    NSTextField,
    NSView,
    NSWindowStyleMaskBorderless,
)
from Foundation import NSObject
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import art, maclayer as W

CW = 420
CFG_H = 500
CHAT_H = 184
TAIL_H = 10
HEADER_H = 56
RADIUS = 16

BG = (250, 248, 245)
HEADER = (44, 36, 28)
HEADER_TEXT = (255, 250, 242)
AI_BUBBLE = (255, 255, 255)
INK = (48, 40, 32)
DIM = (140, 128, 114)
SUBTLE = (225, 218, 208)
BLUE = (45, 135, 210)

CFG_BASE = (20, 130, CW - 20, 166)
CFG_MODEL = (20, 220, CW - 20, 256)
CFG_KEY = (20, 310, CW - 20, 346)
CFG_SAVE = (20, 400, CW - 20, 444)

INPUT_RECT = (18, 134, CW - 130, 168)
SEND_RECT = (CW - 124, 134, CW - 18, 168)
SETTINGS_RECT = (CW - 104, 8, CW - 52, 40)
CLOSE_RECT = (CW - 44, 6, CW - 10, 40)

INPUT_PLACEHOLDER = "和熊说点什么…"


def _to_rep(img):
    a = img.getchannel("A")
    premul = Image.merge("RGBA", (
        ImageChops.multiply(img.getchannel("R"), a),
        ImageChops.multiply(img.getchannel("G"), a),
        ImageChops.multiply(img.getchannel("B"), a),
        a,
    )).tobytes("raw", "RGBA")
    w, h = img.size
    rep = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
        None, w, h, 8, 4, True, False, NSDeviceRGBColorSpace, w * 4, 32)
    rep.bitmapData()[:] = premul
    return rep


def _rounded(img, radius):
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, img.width - 1, img.height - 1],
                                           radius=radius, fill=255)
    img.putalpha(mask)
    return img


def _cloud_mask(size):
    """生成一朵云形的 alpha 遮罩，用来画用户说的话。"""
    w, h = size
    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    pad_x = 12
    md.rounded_rectangle([pad_x, 10, w - pad_x, h - 10], radius=16, fill=255)
    n = max(3, int((w - 2 * pad_x) / 42))
    for i in range(n):
        cx = pad_x + (w - 2 * pad_x) * (i + 0.5) / n
        md.ellipse([cx - 18, 0, cx + 18, 32], fill=255)
        md.ellipse([cx - 16, h - 32, cx + 16, h], fill=255)
    return mask


def _in(rect, x, y):
    return rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]


class _ChatFieldDelegate(NSObject):
    def initWithOwner_(self, owner):
        self = objc_super(_ChatFieldDelegate, self).init()
        self._owner = owner
        return self

    def control_textView_doCommandBySelector_(self, control, textView, selector):
        sel = str(selector)
        if sel == "insertNewline:":
            if self._owner.state == "config":
                self._owner.save_config()
            else:
                self._owner.send()
            return True
        if sel == "cancelOperation:":
            self._owner.close()
            return True
        return False


class _ChatView(NSView):
    def isFlipped(self):
        return True

    def initWithOwner_(self, owner):
        self = objc_super(_ChatView, self).initWithFrame_(NSMakeRect(0, 0, CW, CFG_H))
        self._owner = owner
        self._drag_from = None
        return self

    def drawRect_(self, rect):
        rep = self._owner._background
        if rep is not None:
            rep.drawInRect_(self.bounds())

    def mouseDown_(self, event):
        p = self.convertPoint_fromView_(event.locationInWindow(), None)
        x, y = int(p.x), int(p.y)
        if _in(CLOSE_RECT, x, y) or _in(SETTINGS_RECT, x, y):
            self._owner.click(x, y)
            return
        if self._owner.state == "config" and y < HEADER_H:
            f = self._owner.hwnd.frame()
            self._drag_from = (x, y, f.origin.x, f.origin.y)
            return
        self._owner.click(x, y)

    def mouseDragged_(self, event):
        if self._drag_from is None:
            return
        p = self.convertPoint_fromView_(event.locationInWindow(), None)
        x0, y0, wx, wy = self._drag_from
        self._owner.hwnd.setFrameOrigin_((wx + p.x - x0, wy - (p.y - y0)))

    def mouseUp_(self, event):
        self._drag_from = None


class _ChatPanel(NSPanel):
    def canBecomeKeyWindow(self):
        return True

    def canBecomeMainWindow(self):
        return False


def _ensure_edit_menu():
    """装上标准「编辑」菜单，让输入框支持 Cmd+C / Cmd+V / Cmd+X / Cmd+A。"""
    app = NSApplication.sharedApplication()
    main = app.mainMenu()
    if main is None:
        main = NSMenu.alloc().init()
        app.setMainMenu_(main)

    if main.numberOfItems() == 0:
        app_item = NSMenuItem.alloc().init()
        main.addItem_(app_item)
        app_menu = NSMenu.alloc().init()
        app_menu.addItem_(NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "退出自嘲熊", "terminate:", "q"))
        app_item.setSubmenu_(app_menu)

    for i in range(main.numberOfItems()):
        if str(main.itemAtIndex_(i).title()) == "编辑":
            return

    edit_item = NSMenuItem.alloc().init()
    edit_menu = NSMenu.alloc().initWithTitle_("编辑")
    for title, selector, key in (
        ("撤销", "undo:", "z"),
        ("重做", "redo:", "Z"),
        ("剪切", "cut:", "x"),
        ("拷贝", "copy:", "c"),
        ("粘贴", "paste:", "v"),
        ("全选", "selectAll:", "a"),
    ):
        edit_menu.addItem_(
            NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, selector, key))
    edit_item.setSubmenu_(edit_menu)
    main.addItem_(edit_item)


class ChatWindow:
    def __init__(self, pet):
        self.pet = pet
        self.alive = False
        self._background = None
        self._near = None
        self.state = "chat" if pet.chat.available() else "config"
        self._build()

    def _height(self):
        return CFG_H if self.state == "config" else CHAT_H

    def _make_field(self, rect, font_size=14, secure=False):
        cls = NSSecureTextField if secure else NSTextField
        f = cls.alloc().initWithFrame_(
            NSMakeRect(rect[0], rect[1], rect[2] - rect[0], rect[3] - rect[1]))
        f.setBezeled_(False)
        f.setDrawsBackground_(True)
        f.setBackgroundColor_(NSColor.whiteColor())
        f.setTextColor_(NSColor.blackColor())
        f.setFont_(NSFont.systemFontOfSize_(font_size))
        f.setDelegate_(self._delegate)
        f.setFocusRingType_(1)
        self._view.addSubview_(f)
        return f

    def _build(self):
        self.hwnd = _ChatPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, CW, self._height()), NSWindowStyleMaskBorderless,
            NSBackingStoreBuffered, False)
        self.hwnd.setOpaque_(False)
        self.hwnd.setBackgroundColor_(NSColor.clearColor())
        self.hwnd.setHasShadow_(True)
        self.hwnd.setLevel_(NSFloatingWindowLevel)
        self.hwnd.setFloatingPanel_(True)
        self.hwnd.setHidesOnDeactivate_(False)
        self._view = _ChatView.alloc().initWithOwner_(self)
        self.hwnd.setContentView_(self._view)
        self._delegate = _ChatFieldDelegate.alloc().initWithOwner_(self)

        self.input = self._make_field(INPUT_RECT)
        self.f_base = self._make_field(CFG_BASE, 12)
        self.f_model = self._make_field(CFG_MODEL, 12)
        self.f_key = self._make_field(CFG_KEY, 12, secure=True)
        cfg = self.pet._load_config().get("llm") or {}
        self.f_base.setStringValue_(str(cfg.get("base_url") or ""))
        self.f_model.setStringValue_(str(cfg.get("model") or ""))
        self.f_key.setStringValue_(str(cfg.get("api_key") or ""))

        self._layout()

    def _layout(self):
        h = self._height()
        self.hwnd.setContentSize_(NSMakeSize(CW, h))
        self._view.setFrame_(NSMakeRect(0, 0, CW, h))
        config = self.state == "config"
        self.input.setHidden_(config)
        for f in (self.f_base, self.f_model, self.f_key):
            f.setHidden_(not config)
        if self._near:
            self._place(*self._near)
        self._render()

    def _focus(self):
        if self.state == "config":
            self.hwnd.makeFirstResponder_(self.f_key)
        else:
            self.hwnd.makeFirstResponder_(self.input)

    def _place(self, near_x, near_y):
        h = self._height()
        left, top, right, bottom = W.work_area(self.pet.win.hwnd)
        x = int(max(left + 8, min(right - CW - 8, near_x)))
        y = int(max(top + 8, min(bottom - h - 8, near_y)))
        self.hwnd.setFrameOrigin_((x, W._global_top() - y - h))

    def click(self, x, y):
        if _in(CLOSE_RECT, x, y):
            self.close()
            return
        if self.state == "config":
            if _in(SETTINGS_RECT, x, y):
                if self.pet.chat.available():
                    self.state = "chat"
                    self._layout()
                    self._focus()
                return
            if _in(CFG_SAVE, x, y):
                self.save_config()
            elif _in(CFG_BASE, x, y):
                self.hwnd.makeFirstResponder_(self.f_base)
            elif _in(CFG_MODEL, x, y):
                self.hwnd.makeFirstResponder_(self.f_model)
            elif _in(CFG_KEY, x, y):
                self.hwnd.makeFirstResponder_(self.f_key)
        else:
            if _in(SEND_RECT, x, y):
                self.send()
            elif _in(SETTINGS_RECT, x, y):
                self.state = "config"
                self._layout()
                self._focus()
            elif _in(INPUT_RECT, x, y):
                self.hwnd.makeFirstResponder_(self.input)

    def save_config(self):
        base = str(self.f_base.stringValue() or "").strip()
        model = str(self.f_model.stringValue() or "").strip()
        key = str(self.f_key.stringValue() or "").strip()
        if not base or not model or not key:
            self.pet.brain.say("三个都填上才行哦", 3.0)
            return
        self.pet.set_llm_config({"base_url": base, "model": model, "api_key": key})
        self.state = "chat"
        self._layout()
        self._focus()
        self.pet.brain.say("配置好了，聊吧", 2.5)

    def _last_user_text(self):
        for m in reversed(self.pet.chat.memory.messages):
            if m.get("role") == "user":
                return str(m.get("content") or "")
        return ""

    def _header(self, d, title, subtitle):
        d.rounded_rectangle([0, 0, CW - 1, HEADER_H], radius=RADIUS,
                            fill=HEADER + (255,))
        d.rectangle([0, HEADER_H - RADIUS, CW - 1, HEADER_H], fill=HEADER + (255,))
        d.ellipse([18, 18, 40, 40], fill=(225, 130, 55, 255))
        d.ellipse([24, 24, 34, 34], fill=(255, 235, 180, 255))
        d.text((50, 13), title, font=art._font(17), fill=HEADER_TEXT + (255,))
        d.text((50, 35), subtitle, font=art._font(11),
               fill=(180, 165, 148, 255))
        d.line([(CW - 36, 16), (CW - 22, 30)], fill=HEADER_TEXT + (255,), width=2)
        d.line([(CW - 22, 16), (CW - 36, 30)], fill=HEADER_TEXT + (255,), width=2)
        if self.pet.chat.available():
            d.text((CW - 96, 16), "返回", font=art._font(12),
                   fill=(205, 194, 178, 255))

    def _render(self):
        h = self._height()
        img = Image.new("RGBA", (CW, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        font = art._font(14)
        small = art._font(11)

        if self.state == "config":
            d.rounded_rectangle([0, 0, CW - 1, h - 1], radius=RADIUS, fill=BG + (255,))
            self._header(d, "接口设置", "填好接口信息，就能和熊聊天了")
            d.text((20, 106), "接口地址 (base_url)", font=small, fill=DIM + (255,))
            d.text((20, 196), "模型名 (model)", font=small, fill=DIM + (255,))
            d.text((20, 286), "API Key", font=small, fill=DIM + (255,))
            d.rounded_rectangle(list(CFG_SAVE), radius=12, fill=BLUE + (255,))
            d.text((CFG_SAVE[0] + 16, CFG_SAVE[1] + 17), "保存并开始聊天",
                   font=art._font(15), fill=(255, 255, 255, 255))
            img = _rounded(img, RADIUS)
        else:
            body_h = h - TAIL_H
            d.rounded_rectangle([0, 0, CW - 1, body_h], radius=RADIUS, fill=BG + (255,))
            d.polygon([(CW // 2 - 14, body_h - 2), (CW // 2 + 14, body_h - 2),
                       (CW // 2, h - 1)], fill=BG + (255,))

            d.text((CW - 96, 16), "设置", font=art._font(12), fill=DIM + (255,))
            d.line([(CW - 36, 16), (CW - 22, 30)], fill=INK + (255,), width=2)
            d.line([(CW - 22, 16), (CW - 36, 30)], fill=INK + (255,), width=2)

            msg = self._last_user_text()
            if msg:
                lines = art._wrap(msg, font, CW - 150)[:3]
                bw = min(CW - 60, max(110, int(max(font.getlength(l) for l in lines)) + 40))
                bh = 24 + len(lines) * 19
                bx = CW - 22 - bw
                by = 124 - bh
                mask = _cloud_mask((bw, bh))
                shadow = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
                shadow.paste(Image.new("RGBA", (bw, bh), (120, 110, 100, 70)),
                             (0, 0), mask.filter(ImageFilter.GaussianBlur(2)))
                img.alpha_composite(shadow, (bx, by + 2))
                img.paste(Image.new("RGBA", (bw, bh), AI_BUBBLE + (255,)),
                          (bx, by), mask)
                for i, line in enumerate(lines):
                    art._draw_line(img, bx + 20, by + 11 + i * 19, line,
                                   font, 14, INK + (255,), lh=19)
            else:
                d.text((26, 82), INPUT_PLACEHOLDER, font=small, fill=DIM + (255,))

            d.rounded_rectangle(list(INPUT_RECT), radius=12,
                                fill=(255, 255, 255, 255),
                                outline=SUBTLE + (255,), width=1)
            d.rounded_rectangle(list(SEND_RECT), radius=12, fill=BLUE + (255,))
            d.text((CW - 96, 144), "发送", font=art._font(14),
                   fill=(255, 255, 255, 255))

        self._background = _to_rep(img.transpose(Image.FLIP_TOP_BOTTOM))
        self._view.setNeedsDisplay_(True)

    def send(self):
        text = str(self.input.stringValue() or "").strip()
        if not text:
            return
        self.input.setStringValue_("")
        self.pet.chat.send(text, on_done=self._on_reply, on_error=self._on_error)
        self._render()

    def _on_reply(self, reply):
        self._render()

    def _on_error(self, msg):
        self._render()

    def open(self, near_x: float, near_y: float):
        self.state = "chat" if self.pet.chat.available() else "config"
        self._near = (near_x, near_y)
        self._layout()
        app = NSApplication.sharedApplication()
        _ensure_edit_menu()
        app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
        app.activateIgnoringOtherApps_(True)
        self.hwnd.makeKeyAndOrderFront_(None)
        self.alive = True
        self._focus()
        self._render()

    def close(self):
        self.alive = False
        self.pet.chat_open = False
        self.hwnd.orderOut_(None)
        NSApplication.sharedApplication().setActivationPolicy_(
            NSApplicationActivationPolicyAccessory)

    def destroy(self):
        try:
            win = self.hwnd
            if win is not None:
                win.orderOut_(None)
                win.close()
                self.hwnd = None
        except Exception:
            pass
