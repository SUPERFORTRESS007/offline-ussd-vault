"""
SA Offline USSD Vault (Kivy) — v6 "Low-RAM" build
Save as ussd_vault-v6.py and run: python ussd_vault-v6.py

What changed vs v5 (all aimed at 2-3 GB RAM / entry-level Android):
- One shared glass base class (GlassCard); GlassButton inherits it -> fewer classes, less canvas code
- Tiny textures: 1x8 gradients, ONE 32x32 white glow tinted per carrier (was 72x72 per carrier)
- Fixed-height cards: no minimum_height / texture_size bindings per card (kills layout cascades)
- Search is debounced (220 ms) and result list is capped (MAX_RESULTS)
- Cards are built in small chunks across frames -> no UI freeze, lower peak memory
- Search text index built once (lazy), invalidated only on add/delete
- Press feedback is an instant tint (no Animation objects created per tap)
- No glow ellipse in pills, no tint rect in code capsule (fewer canvas instructions)
- Atomic, compact JSON writes; vault only rewritten on load when the merge changed it
- Window maxfps capped, multisampling off, log level reduced, gc on pause
- All v1-v5 behaviour kept (+27 -> 0, non-destructive merge, verified=False for custom, scrollable add modal)
"""
import copy
import gc
import json
import os
import re

os.environ.setdefault("KIVY_NO_ARGS", "1")

from kivy.config import Config  # noqa: E402

Config.set("graphics", "maxfps", "45")
Config.set("graphics", "multisamples", "0")
Config.set("kivy", "log_level", "warning")

from kivy.animation import Animation  # noqa: E402
from kivy.app import App  # noqa: E402
from kivy.clock import Clock  # noqa: E402
from kivy.core.clipboard import Clipboard  # noqa: E402
from kivy.core.window import Window  # noqa: E402
from kivy.graphics import Color, Ellipse, Line, Rectangle, RoundedRectangle  # noqa: E402
from kivy.graphics.texture import Texture  # noqa: E402
from kivy.metrics import dp, sp  # noqa: E402
from kivy.properties import BooleanProperty, ListProperty, NumericProperty  # noqa: E402
from kivy.uix.behaviors import ButtonBehavior  # noqa: E402
from kivy.uix.boxlayout import BoxLayout  # noqa: E402
from kivy.uix.floatlayout import FloatLayout  # noqa: E402
from kivy.uix.label import Label  # noqa: E402
from kivy.uix.modalview import ModalView  # noqa: E402
from kivy.uix.scrollview import ScrollView  # noqa: E402
from kivy.uix.textinput import TextInput  # noqa: E402
from kivy.uix.widget import Widget  # noqa: E402
from kivy.utils import platform  # noqa: E402

DEFAULT_VAULT_DATA = {
    "last_verified": "Unconfirmed — test each code on a real SIM",
    "disclaimer": "USSD menus vary by prepaid/contract plan & carrier updates. Standard network rules apply.",
    "networks": {
        "MTN": {
            "accent": "#FFD60A",
            "accent_2": "#FF9F0A",
            "accent_text": "#090A0F",
            "info": "MTN SA • Tap Verify once tested on your SIM",
            "codes": [
                {"title": "Master Balance & Menu", "code": "*136#", "desc": "Main airtime, data & bundle balance hub", "verified": False},
                {"title": "Recharge with Voucher", "code": "*136*PIN#", "desc": "Load a physical or digital airtime voucher", "verified": False},
                {"title": "Please Call Me (CallBack)", "code": "*121*Number#", "desc": "Send a free callback message", "verified": False},
                {"title": "CallBack Interactive Menu", "code": "*121#", "desc": "Open MTN CallBack options", "verified": False},
                {"title": "Pay4Me (Reverse Call)", "code": "*127*Number#", "desc": "Ask the recipient to pay for the call", "verified": False},
                {"title": "Made4U / Personalised Deals", "code": "*142#", "desc": "SIM-specific data & voice offers", "verified": False},
                {"title": "Social Bundles", "code": "*143#", "desc": "WhatsApp, TikTok & social media bundles", "verified": False},
                {"title": "XtraTime (Airtime Advance)", "code": "*151#", "desc": "Emergency airtime/data advance", "verified": False},
                {"title": "Check Own Phone Number", "code": "*123*888#", "desc": "Confirm format on an active MTN SIM", "verified": False},
                {"title": "MTN Customer Care", "code": "135", "desc": "Confirm support number before relying on it", "verified": False},
            ],
        },
        "Vodacom": {
            "accent": "#FF3B30",
            "accent_2": "#FF6961",
            "accent_text": "#FFFFFF",
            "info": "Vodacom SA • Verify recharge/sub-menus on a real Vodacom SIM",
            "codes": [
                {"title": "Master Balance & Self-Service", "code": "*135#", "desc": "Main Vodacom balance, bundles & account hub", "verified": False},
                {"title": "Legacy Master Menu", "code": "*111#", "desc": "Classic Vodacom self-service menu", "verified": False},
                {"title": "Recharge Airtime Voucher", "code": "*136*01*PIN#", "desc": "Test on Vodacom SIM; check *135* recharge menu if needed", "verified": False},
                {"title": "Please Call Me", "code": "*140*Number#", "desc": "Send a free callback request", "verified": False},
                {"title": "Airtime Advance", "code": "*135*082#", "desc": "Confirm sub-menu on your Vodacom SIM", "verified": False},
                {"title": "Airtime Transfer", "code": "*135*072#", "desc": "Confirm sub-menu on your Vodacom SIM", "verified": False},
                {"title": "Manage Recurring Bundles", "code": "*135*997#", "desc": "Confirm sub-menu on your Vodacom SIM", "verified": False},
                {"title": "Check Own Phone Number", "code": "*135*501#", "desc": "Confirm sub-menu on your Vodacom SIM", "verified": False},
                {"title": "Vodacom Customer Care", "code": "135", "desc": "Confirm support number before relying on it", "verified": False},
            ],
        },
        "Telkom": {
            "accent": "#0A84FF",
            "accent_2": "#5AC8FA",
            "accent_text": "#FFFFFF",
            "info": "Telkom Mobile SA • Tap Verify once tested on your SIM",
            "codes": [
                {"title": "Master Self-Service Menu", "code": "*180#", "desc": "Buy bundles, transfer & emergency top-up", "verified": False},
                {"title": "Check Airtime & Data Balance", "code": "*188#", "desc": "Instant balance overview", "verified": False},
                {"title": "Recharge Voucher", "code": "*188*PIN#", "desc": "Load a Telkom airtime voucher", "verified": False},
                {"title": "Please Call Me", "code": "*140*Number#", "desc": "Send a free callback request", "verified": False},
                {"title": "Check Own Phone Number", "code": "*1#", "desc": "Confirm format on an active Telkom SIM", "verified": False},
                {"title": "Telkom Mobile Support", "code": "180", "desc": "Confirm support number before relying on it", "verified": False},
            ],
        },
        "Cell C": {
            "accent": "#FF7A1A",
            "accent_2": "#FFB340",
            "accent_text": "#090A0F",
            "info": "Cell C SA • Tap Verify once tested on your SIM",
            "codes": [
                {"title": "Master Account & Bundle Menu", "code": "*147#", "desc": "Buy bundles, PUK & emergency recharge", "verified": False},
                {"title": "Check Airtime Balance", "code": "*101#", "desc": "View active airtime balance", "verified": False},
                {"title": "Recharge Voucher", "code": "*102*PIN#", "desc": "Load a Cell C recharge voucher", "verified": False},
                {"title": "Please Call Me", "code": "*111*Number#", "desc": "Send a free callback request", "verified": False},
                {"title": "Airtime Share", "code": "*147*333*Number*Amt#", "desc": "Send airtime to another Cell C number", "verified": False},
                {"title": "Manage WASP Subscriptions", "code": "*133*1#", "desc": "View or cancel third-party content billing", "verified": False},
                {"title": "Check Own Phone Number", "code": "*147*100#", "desc": "Confirm format on an active Cell C SIM", "verified": False},
                {"title": "Cell C Customer Care", "code": "135", "desc": "Confirm support number before relying on it", "verified": False},
            ],
        },
        "Rain": {
            "accent": "#32ADE6",
            "accent_2": "#64D2FF",
            "accent_text": "#050B14",
            "info": "Rain is app-first and does NOT use USSD codes.",
            "web_url": "https://www.rain.co.za",
            "codes": [],
        },
        "Phone & SOS": {
            "accent": "#30D158",
            "accent_2": "#63E6BE",
            "accent_text": "#05120A",
            "info": "Universal Handset Codes & SA Emergency Lines",
            "codes": [
                {"title": "SA Nationwide Emergency (Mobile)", "code": "112", "desc": "Works on any network even with zero airtime", "verified": True},
                {"title": "SAPS Flying Squad (Police)", "code": "10111", "desc": "South African Police Service emergency line", "verified": True},
                {"title": "Ambulance & Fire Emergency", "code": "10177", "desc": "National medical & fire rescue response", "verified": True},
                {"title": "Check Device IMEI Number", "code": "*#06#", "desc": "Universal code to view phone serial/IMEI", "verified": True},
                {"title": "Android Signal & Network Info", "code": "*#*#4636#*#*", "desc": "Hidden Android LTE/5G & radio diagnostics", "verified": False},
            ],
        },
    },
}

# ---------------------------------------------------------------- constants
INACTIVE_TOP = [0.09, 0.10, 0.14, 1.0]
INACTIVE_BOTTOM = [0.07, 0.08, 0.11, 1.0]
PH_RE = re.compile(r"PIN|Number|Amt")
MAX_RESULTS = 60          # cap widgets created for a search
FIRST_CHUNK = 5           # cards built instantly
NEXT_CHUNK = 3            # cards built per frame afterwards
CARD_H = dp(170)          # fixed card height (no per-card layout bindings)
SEARCH_DELAY = 0.22

# ---------------------------------------------------------------- helpers
_GRAD_CACHE = {}
_GLOW = [None]


def hex_rgba(hex_str, alpha=1.0):
    h = hex_str.lstrip("#")
    return [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)] + [alpha]


def gradient_tex(top, bottom, steps=8):
    """Tiny cached 1xN vertical gradient (linear filtered so 8 steps look smooth)."""
    key = (tuple(round(x, 3) for x in top), tuple(round(x, 3) for x in bottom))
    tex = _GRAD_CACHE.get(key)
    if tex is not None:
        return tex
    tex = Texture.create(size=(1, steps), colorfmt="rgba")
    buf = bytearray()
    last = float(steps - 1)
    for i in range(steps):
        t = i / last
        for c in range(4):
            buf.append(int((bottom[c] * (1.0 - t) + top[c] * t) * 255))
    tex.blit_buffer(bytes(buf), colorfmt="rgba", bufferfmt="ubyte")
    tex.mag_filter = "linear"
    tex.wrap = "clamp_to_edge"
    _GRAD_CACHE[key] = tex
    return tex


def glow_tex(size=32):
    """ONE white radial glow, built lazily; tinted per carrier via Color()."""
    if _GLOW[0] is not None:
        return _GLOW[0]
    tex = Texture.create(size=(size, size), colorfmt="rgba")
    buf = bytearray()
    c = (size - 1) / 2.0
    for y in range(size):
        dy = (y - c) / c
        for x in range(size):
            dx = (x - c) / c
            d = min(1.0, (dx * dx + dy * dy) ** 0.5)
            a = int(((1.0 - d) ** 2.4) * 255)
            buf.extend((255, 255, 255, a))
    tex.blit_buffer(bytes(buf), colorfmt="rgba", bufferfmt="ubyte")
    tex.mag_filter = "linear"
    tex.wrap = "clamp_to_edge"
    _GLOW[0] = tex
    return tex


def _fit_text(inst, size):
    inst.text_size = size


def mk_label(text, size, color, bold=False, halign="left", valign="middle", **kw):
    lbl = Label(text=text, font_size=size, bold=bold, color=color,
                halign=halign, valign=valign, **kw)
    lbl.bind(size=_fit_text)   # module-level fn: no closure per label
    return lbl


# ---------------------------------------------------------------- widgets
class GlassCard(BoxLayout):
    """Gradient glass card: cached tiny texture, 1px rim, specular line."""

    top_color = ListProperty([0.11, 0.13, 0.19, 0.94])
    bottom_color = ListProperty([0.07, 0.08, 0.12, 0.96])
    border_color = ListProperty([1, 1, 1, 0.08])
    specular_color = ListProperty([1, 1, 1, 0.14])
    accent_wash = ListProperty([0, 0, 0, 0])
    radius = NumericProperty(dp(18))
    is_pill = BooleanProperty(False)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        with self.canvas.before:
            self._tint = Color(1, 1, 1, 1)
            self._fill = RoundedRectangle(
                pos=self.pos, size=self.size, radius=[self.radius],
                texture=gradient_tex(self.top_color, self.bottom_color))
            self._wash_col = Color(*self.accent_wash)
            self._wash = RoundedRectangle(pos=self.pos, size=(0, 0), radius=[self.radius])
            self._bd_col = Color(*self.border_color)
            self._bd = Line(width=1.0)
            self._sp_col = Color(*self.specular_color)
            self._sp = Line(width=1.0)
        self.bind(pos=self._layout, size=self._layout,
                  radius=self._layout, is_pill=self._layout,
                  top_color=self._restyle, bottom_color=self._restyle,
                  border_color=self._restyle, specular_color=self._restyle,
                  accent_wash=self._restyle)
        self._layout()

    def _restyle(self, *_):
        self._fill.texture = gradient_tex(self.top_color, self.bottom_color)
        self._wash_col.rgba = self.accent_wash
        self._bd_col.rgba = self.border_color
        self._sp_col.rgba = self.specular_color
        self._layout()

    def _layout(self, *_):
        w, h = self.size
        r = (h / 2.0) if self.is_pill else self.radius
        r = max(0.0, min(r, w / 2.0, h / 2.0))
        self._fill.pos = self.pos
        self._fill.size = self.size
        self._fill.radius = [r]
        # skip the wash layer entirely when invisible (saves a blended fill per card)
        if self.accent_wash[3] > 0:
            self._wash.pos = self.pos
            self._wash.size = self.size
            self._wash.radius = [r]
        else:
            self._wash.size = (0, 0)
        if w < 2 or h < 2:
            self._bd.points = []
            self._sp.points = []
            return
        self._bd.rounded_rectangle = (self.x, self.y, w, h, r)
        inset = min(r, w * 0.25)
        if w > inset * 2:
            self._sp.points = [self.x + inset, self.top - 1.0, self.right - inset, self.top - 1.0]
        else:
            self._sp.points = []


class GlassButton(ButtonBehavior, GlassCard):
    """Pill/squircle button. Press feedback = instant tint (no Animation objects)."""

    text_color = ListProperty([1, 1, 1, 1])

    def __init__(self, text="", font_size=sp(12), bold=True, **kw):
        kw.setdefault("top_color", [0.14, 0.17, 0.24, 1])
        kw.setdefault("bottom_color", [0.10, 0.12, 0.18, 1])
        kw.setdefault("border_color", [1, 1, 1, 0.09])
        kw.setdefault("specular_color", [1, 1, 1, 0.16])
        kw.setdefault("radius", dp(12))
        kw.setdefault("padding", [dp(10), 0])
        super().__init__(**kw)
        self.lbl = mk_label(text, font_size, self.text_color, bold, "center")
        self.add_widget(self.lbl)
        self.bind(text_color=self._set_text_color, state=self._on_state)

    def _set_text_color(self, _i, val):
        self.lbl.color = val

    def _on_state(self, _i, val):
        v = 0.78 if val == "down" else 1.0
        self._tint.rgba = (v, v, v, 1)


class StatusPill(BoxLayout):
    """Small badge, optional status dot."""

    bg_color = ListProperty([0.18, 0.82, 0.48, 0.14])
    border_color = ListProperty([0.18, 0.82, 0.48, 0.38])
    dot_color = ListProperty([0.18, 0.82, 0.48, 1])
    text_color = ListProperty([0.18, 0.82, 0.48, 1])

    def __init__(self, text="", show_dot=True, **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (None, None)
        self.height = dp(24)
        self.show_dot = show_dot
        self.width = dp(len(text) * 7.6 + 22) + (dp(14) if show_dot else 0)
        self.padding = [dp(9) + (dp(9) if show_dot else 0), 0, dp(9), 0]
        self.lbl = mk_label(text, sp(9.5), self.text_color, True, "center")
        self.add_widget(self.lbl)
        with self.canvas.before:
            self._col = Color(*self.bg_color)
            self._rect = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(12)])
            self._bd_col = Color(*self.border_color)
            self._bd = Line(width=0.9)
            self._dot_col = Color(0, 0, 0, 0)
            self._dot = Ellipse(pos=(0, 0), size=(dp(5.5), dp(5.5)))
        self.bind(pos=self._update, size=self._update, bg_color=self._update,
                  border_color=self._update, dot_color=self._update,
                  text_color=self._update)
        self._update()

    def _update(self, *_):
        self._col.rgba = self.bg_color
        self._rect.pos = self.pos
        self._rect.size = self.size
        self._bd_col.rgba = self.border_color
        self._bd.rounded_rectangle = (self.x, self.y, self.width, self.height, dp(12))
        self.lbl.color = self.text_color
        if self.show_dot:
            self._dot_col.rgba = self.dot_color
            self._dot.pos = (self.x + dp(11) - dp(2.75), self.center_y - dp(2.75))


class RecessedCodeCapsule(BoxLayout):
    """Dark capsule showing the USSD string."""

    def __init__(self, code_text="", accent_hex="#FFD60A", **kwargs):
        super().__init__(**kwargs)
        self.size_hint = (None, None)
        self.height = dp(28)
        self.width = max(dp(70), dp(len(code_text) * 8.6 + 24))
        self.add_widget(mk_label(code_text, sp(13), hex_rgba(accent_hex), True, "center"))
        with self.canvas.before:
            Color(0.02, 0.03, 0.05, 0.95)
            self._bg = RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(9)])
            Color(*hex_rgba(accent_hex, 0.38))
            self._bd = Line(width=1.0)
        self.bind(pos=self._update, size=self._update)
        self._update()

    def _update(self, *_):
        self._bg.pos = self.pos
        self._bg.size = self.size
        self._bd.rounded_rectangle = (self.x, self.y, self.width, self.height, dp(9))


def make_field(hint, accent_hex, font=sp(13.5), height=dp(44)):
    box = GlassCard(
        orientation="horizontal", size_hint_y=None, height=height,
        padding=[dp(12), dp(4)],
        top_color=hex_rgba("#080A10", 0.98), bottom_color=hex_rgba("#06080D", 0.99),
        border_color=hex_rgba("#FFFFFF", 0.12), specular_color=hex_rgba("#FFFFFF", 0.08),
        radius=dp(12))
    ti = TextInput(
        hint_text=hint, multiline=False, font_size=font,
        background_normal="", background_active="", background_color=[0, 0, 0, 0],
        foreground_color=hex_rgba("#FFFFFF"), hint_text_color=hex_rgba("#64748B"),
        cursor_color=hex_rgba(accent_hex), padding=[dp(2), dp(9)])
    box.add_widget(ti)
    return box, ti


def make_modal(w, h, alpha):
    modal = ModalView(size_hint=(None, None), size=(w, h), background="",
                      background_color=[0.01, 0.02, 0.04, alpha])
    # drop widget tree on close so it can be garbage-collected right away
    modal.bind(on_dismiss=lambda m: m.clear_widgets())
    return modal


def modal_card(border_hex=None, pad=None, spacing=dp(9)):
    kw = {}
    if border_hex:
        kw["border_color"] = hex_rgba(border_hex, 0.42)
        kw["accent_wash"] = hex_rgba(border_hex, 0.03)
    else:
        kw["border_color"] = hex_rgba("#FFFFFF", 0.14)
    return GlassCard(
        orientation="vertical", padding=pad or [dp(16), dp(14)], spacing=spacing,
        top_color=hex_rgba("#141926", 0.98), bottom_color=hex_rgba("#0B0E17", 0.99),
        specular_color=hex_rgba("#FFFFFF", 0.22), radius=dp(20), **kw)


def cancel_button(modal):
    return GlassButton(
        text="CANCEL", font_size=sp(11.5),
        top_color=hex_rgba("#1E2436"), bottom_color=hex_rgba("#141926"),
        text_color=hex_rgba("#CBD5E1"), radius=dp(12),
        on_release=lambda _b: modal.dismiss())


# ---------------------------------------------------------------- platform
def trigger_android_dialer(ussd_code):
    """ACTION_DIAL with the code pre-filled. No CALL_PHONE permission needed."""
    if platform != "android":
        return False
    from jnius import autoclass

    PythonActivity = autoclass("org.kivy.android.PythonActivity")
    Intent = autoclass("android.content.Intent")
    Uri = autoclass("android.net.Uri")
    intent = Intent(Intent.ACTION_DIAL)
    intent.setData(Uri.parse("tel:" + ussd_code.replace("#", "%23")))
    PythonActivity.mActivity.startActivity(intent)
    return True


# ---------------------------------------------------------------- storage
def _write_json(path, data):
    """Atomic + compact write so a power loss can't corrupt the vault."""
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))
        os.replace(tmp, path)
    except OSError:
        pass


def _merge_vault_with_defaults(existing_data, default_data):
    """Keep user custom codes + verified flags, add new default codes/networks."""
    merged = copy.deepcopy(default_data)
    if not isinstance(existing_data, dict):
        return merged
    existing_nets = existing_data.get("networks", {})
    if not isinstance(existing_nets, dict):
        return merged

    for net_name, net_default in merged["networks"].items():
        ex_net = existing_nets.get(net_name)
        if not isinstance(ex_net, dict):
            continue
        ex_codes = ex_net.get("codes", [])
        if not isinstance(ex_codes, list):
            continue

        verified_by_code = {}
        custom_entries = []
        for entry in ex_codes:
            if not isinstance(entry, dict) or "code" not in entry:
                continue
            if entry.get("custom"):
                cc = copy.deepcopy(entry)
                cc["custom"] = True
                custom_entries.append(cc)
            else:
                verified_by_code[entry["code"]] = bool(entry.get("verified"))

        merged_codes = []
        for def_entry in net_default.get("codes", []):
            item = copy.deepcopy(def_entry)
            if item["code"] in verified_by_code:
                item["verified"] = verified_by_code[item["code"]]
            merged_codes.append(item)

        seen = {x["code"] for x in merged_codes}
        for cust in custom_entries:
            if cust["code"] not in seen:
                merged_codes.insert(0, cust)
                seen.add(cust["code"])
        net_default["codes"] = merged_codes
    return merged


# ---------------------------------------------------------------- app
class USSDVaultApp(App):
    # ---- persistence
    def get_codes_path(self):
        return os.path.join(self.user_data_dir, "ussd_codes.json")

    def get_recents_path(self):
        return os.path.join(self.user_data_dir, "ussd_recents.json")

    def save_vault_data(self):
        _write_json(self.get_codes_path(), self.vault)

    def load_vault_data(self):
        os.makedirs(self.user_data_dir, exist_ok=True)
        path = self.get_codes_path()
        try:
            with open(path, encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict) and "networks" in raw:
                merged = _merge_vault_with_defaults(raw, DEFAULT_VAULT_DATA)
                if merged != raw:            # only touch storage when needed
                    _write_json(path, merged)
                return merged
        except (OSError, ValueError):
            pass
        fresh = copy.deepcopy(DEFAULT_VAULT_DATA)
        _write_json(path, fresh)
        return fresh

    def load_recents(self):
        try:
            with open(self.get_recents_path(), encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return [r for r in data[:5]
                        if isinstance(r, dict) and not str(r.get("code", "")).startswith("http")]
        except (OSError, ValueError):
            pass
        return []

    def save_recent(self, title, code, network):
        if str(code).startswith("http"):
            return
        self.recents = [r for r in self.recents if r["code"] != code]
        self.recents.insert(0, {"title": title, "code": code, "network": network})
        del self.recents[5:]
        _write_json(self.get_recents_path(), self.recents)

    # ---- data helpers
    def _find_entry(self, network, code_str):
        for e in self.vault.get("networks", {}).get(network, {}).get("codes", []):
            if e.get("code") == code_str:
                return e
        return None

    def is_code_verified(self, network, code_str):
        e = self._find_entry(network, code_str)
        return bool(e and e.get("verified"))

    def _get_index(self):
        """Lowercased search haystacks, built once and reused until codes change."""
        if self._index is None:
            idx = []
            for net, nd in self.vault["networks"].items():
                for e in nd.get("codes", []):
                    idx.append((f"{e['title']} {e['code']} {e['desc']} {net}".lower(), net, e))
            self._index = idx
        return self._index

    def toggle_verified(self, network, code_str):
        e = self._find_entry(network, code_str)
        if not e:
            return
        e["verified"] = not bool(e.get("verified"))
        self.save_vault_data()
        self.notify(f"{code_str} marked as {'VERIFIED' if e['verified'] else 'UNVERIFIED'}")
        self.render_list()

    def delete_custom_code(self, network, code_str):
        nb = self.vault["networks"].get(network)
        if not nb:
            return
        before = len(nb.get("codes", []))
        nb["codes"] = [c for c in nb.get("codes", [])
                       if not (c.get("code") == code_str and c.get("custom"))]
        if len(nb["codes"]) < before:
            self._index = None
            self.save_vault_data()
            self.notify(f"Removed custom code {code_str}")
            self.render_list()

    # ---- lifecycle
    def on_pause(self):
        gc.collect()
        return True

    def on_resume(self):
        pass

    def build(self):
        Window.softinput_mode = "below_target"
        self.title = "LBK Code • SA Offline USSD Vault"
        self.vault = self.load_vault_data()
        self.recents = self.load_recents()
        self.is_android = platform == "android"
        self.active_tab = "MTN"
        self.tab_buttons = {}
        self._toast_ev = None
        self._search_ev = None
        self._build_ev = None
        self._rows_iter = None
        self._index = None
        Window.clearcolor = hex_rgba("#05060A")

        root = FloatLayout()

        # ambient aura: one shared white glow texture, tinted per carrier
        self.aura = Widget(size_hint=(1, None), height=dp(260), pos_hint={"top": 1, "center_x": 0.5})
        with self.aura.canvas:
            self._aura_col = Color(1, 0.84, 0.04, 0.16)
            self._aura_rect = Rectangle(texture=glow_tex(), pos=self.aura.pos, size=self.aura.size)
        self.aura.bind(pos=self._sync_aura, size=self._sync_aura)
        root.add_widget(self.aura)

        outer = BoxLayout(orientation="horizontal")
        outer.add_widget(Widget())
        self.shell = BoxLayout(orientation="vertical", size_hint_x=None,
                               padding=[dp(14), dp(14), dp(14), dp(10)], spacing=dp(10))
        outer.add_widget(self.shell)
        outer.add_widget(Widget())
        root.add_widget(outer)
        Window.bind(width=self.fit_width)
        self.fit_width()

        # hero header
        hero = GlassCard(
            orientation="horizontal", size_hint_y=None, height=dp(62),
            padding=[dp(14), dp(10)], spacing=dp(10),
            top_color=hex_rgba("#121622", 0.88), bottom_color=hex_rgba("#0A0D14", 0.92),
            border_color=hex_rgba("#FFFFFF", 0.09), specular_color=hex_rgba("#FFFFFF", 0.18))
        self.emblem = GlassCard(
            orientation="vertical", size_hint=(None, None), size=(dp(40), dp(40)),
            top_color=hex_rgba("#FFD60A", 0.25), bottom_color=hex_rgba("#FF9F0A", 0.12),
            border_color=hex_rgba("#FFD60A", 0.45), specular_color=hex_rgba("#FFFFFF", 0.25),
            radius=dp(12))
        self.emblem_lbl = Label(text="*#", font_size=sp(16), bold=True, color=hex_rgba("#FFD60A"))
        self.emblem.add_widget(self.emblem_lbl)
        hero.add_widget(self.emblem)

        title_col = BoxLayout(orientation="vertical", spacing=dp(2))
        title_col.add_widget(mk_label("LBK USSD Vault", sp(17.5), hex_rgba("#F8FAFC"), True, valign="bottom"))
        title_col.add_widget(mk_label("Offline SA Vault • Zero Data", sp(10.5), hex_rgba("#8E9BB2"), valign="top"))
        hero.add_widget(title_col)

        self.add_code_btn = GlassButton(
            text="+ ADD", font_size=sp(11.5), size_hint=(None, None), size=(dp(76), dp(34)),
            is_pill=True, top_color=hex_rgba("#FFD60A"), bottom_color=hex_rgba("#FF9F0A"),
            border_color=hex_rgba("#FFFFFF", 0.35), specular_color=hex_rgba("#FFFFFF", 0.45),
            text_color=hex_rgba("#090A0F"), on_release=lambda _b: self.open_add_ussd_modal())
        add_wrap = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(76))
        add_wrap.add_widget(Widget())
        add_wrap.add_widget(self.add_code_btn)
        add_wrap.add_widget(Widget())
        hero.add_widget(add_wrap)
        self.shell.add_widget(hero)

        # toast
        self.toast_card = GlassCard(
            orientation="horizontal", size_hint_y=None, height=0, opacity=0,
            padding=[dp(14), 0],
            top_color=hex_rgba("#123328", 0.96), bottom_color=hex_rgba("#0B211A", 0.98),
            border_color=hex_rgba("#30D158", 0.45), specular_color=hex_rgba("#30D158", 0.35),
            radius=dp(12))
        self.toast_lbl = mk_label("", sp(11.5), hex_rgba("#6EE7B7"), True, shorten=True)
        self.toast_card.add_widget(self.toast_lbl)
        self.shell.add_widget(self.toast_card)

        # tab rail
        rail = GlassCard(
            orientation="horizontal", size_hint_y=None, height=dp(46), padding=[dp(5), dp(4)],
            top_color=hex_rgba("#0E111A", 0.92), bottom_color=hex_rgba("#090B11", 0.96),
            border_color=hex_rgba("#FFFFFF", 0.07), specular_color=hex_rgba("#FFFFFF", 0.10),
            radius=dp(23))
        tab_scroll = ScrollView(size_hint_y=1, do_scroll_y=False, bar_width=0)
        tabs_row = BoxLayout(size_hint_x=None, height=dp(38), spacing=dp(6))
        tabs_row.bind(minimum_width=tabs_row.setter("width"))
        for name in ["Recent"] + list(self.vault["networks"].keys()):
            btn = GlassButton(
                text=name, size_hint_x=None,
                width=max(dp(82), dp(len(name) * 8.6 + 28)), is_pill=True,
                on_release=lambda _b, n=name: self.select_tab(n))
            self.tab_buttons[name] = btn
            tabs_row.add_widget(btn)
        tab_scroll.add_widget(tabs_row)
        rail.add_widget(tab_scroll)
        self.shell.add_widget(rail)

        # search
        search_wrap = GlassCard(
            orientation="horizontal", size_hint_y=None, height=dp(46),
            padding=[dp(14), dp(4), dp(8), dp(4)], spacing=dp(6),
            top_color=hex_rgba("#10141F", 0.94), bottom_color=hex_rgba("#0B0E16", 0.98),
            border_color=hex_rgba("#FFFFFF", 0.09), specular_color=hex_rgba("#FFFFFF", 0.12),
            radius=dp(14))
        self.search_in = TextInput(
            hint_text="Search all networks, USSD codes, or SOS...", multiline=False,
            font_size=sp(13), background_normal="", background_active="",
            background_color=[0, 0, 0, 0], foreground_color=hex_rgba("#F8FAFC"),
            hint_text_color=hex_rgba("#64748B"), cursor_color=hex_rgba("#FFD60A"),
            padding=[dp(2), dp(10)])
        self.search_in.bind(text=self._on_search_change)
        search_wrap.add_widget(self.search_in)

        self.clear_btn = GlassButton(
            text="CLEAR", font_size=sp(10), size_hint=(None, None), size=(0, dp(30)),
            opacity=0, disabled=True,
            top_color=hex_rgba("#1E2536"), bottom_color=hex_rgba("#141926"),
            text_color=hex_rgba("#CBD5E1"), radius=dp(9),
            on_release=lambda _b: setattr(self.search_in, "text", ""))
        self._clear_holder = BoxLayout(orientation="vertical", size_hint_x=None, width=0)
        self._clear_holder.add_widget(Widget())
        self._clear_holder.add_widget(self.clear_btn)
        self._clear_holder.add_widget(Widget())
        search_wrap.add_widget(self._clear_holder)
        self.shell.add_widget(search_wrap)

        # info bar (fixed height, single line)
        self.info_lbl = mk_label("", sp(11), hex_rgba("#8A96AD"), shorten=True,
                                 size_hint_y=None, height=dp(20))
        self.shell.add_widget(self.info_lbl)

        # list
        scroll = ScrollView(bar_width=dp(3), bar_color=hex_rgba("#475569", 0.7),
                            bar_inactive_color=hex_rgba("#1E293B", 0.3), do_scroll_x=False)
        self.list_box = BoxLayout(orientation="vertical", size_hint_y=None,
                                  spacing=dp(11), padding=[0, dp(2), 0, dp(10)])
        self.list_box.bind(minimum_height=self.list_box.setter("height"))
        scroll.add_widget(self.list_box)
        self.shell.add_widget(scroll)

        self.shell.add_widget(mk_label(self.vault.get("disclaimer", ""), sp(9.5),
                                       hex_rgba("#4B5568"), halign="center",
                                       size_hint_y=None, height=dp(24)))

        self.select_tab("MTN")
        return root

    # ---- small UI helpers
    def _sync_aura(self, *_):
        self._aura_rect.pos = (self.aura.x - dp(40), self.aura.y + dp(30))
        self._aura_rect.size = (self.aura.width + dp(80), self.aura.height)

    def fit_width(self, *_):
        self.shell.width = min(Window.width, dp(560))

    def _on_search_change(self, _inst, val):
        has = bool(val.strip())
        w = dp(58) if has else 0
        self.clear_btn.width = w
        self._clear_holder.width = w
        self.clear_btn.opacity = 1 if has else 0
        self.clear_btn.disabled = not has
        if self._search_ev:
            self._search_ev.cancel()
        self._search_ev = Clock.schedule_once(self.render_list, SEARCH_DELAY)  # debounce

    def notify(self, text):
        self.toast_lbl.text = text
        Animation.cancel_all(self.toast_card)
        Animation(height=dp(34), opacity=1, duration=0.16).start(self.toast_card)
        if self._toast_ev:
            self._toast_ev.cancel()
        self._toast_ev = Clock.schedule_once(self._clear_toast, 3.0)

    def _clear_toast(self, *_):
        Animation(height=0, opacity=0, duration=0.18).start(self.toast_card)

    def select_tab(self, tab_name):
        self.active_tab = tab_name
        if tab_name == "Recent":
            accent, accent_2, accent_txt = "#E0A899", "#C48474", "#090A0F"
        else:
            nd = self.vault["networks"][tab_name]
            accent = nd["accent"]
            accent_2 = nd.get("accent_2", accent)
            accent_txt = nd["accent_text"]

        self._aura_col.rgba = hex_rgba(accent, 0.17)
        self.emblem.top_color = hex_rgba(accent, 0.24)
        self.emblem.bottom_color = hex_rgba(accent_2, 0.10)
        self.emblem.border_color = hex_rgba(accent, 0.45)
        self.emblem_lbl.color = hex_rgba(accent)
        self.search_in.cursor_color = hex_rgba(accent)
        self.add_code_btn.top_color = hex_rgba(accent)
        self.add_code_btn.bottom_color = hex_rgba(accent_2)
        self.add_code_btn.text_color = hex_rgba(accent_txt)

        for name, btn in self.tab_buttons.items():
            if name == tab_name:
                btn.top_color = hex_rgba(accent)
                btn.bottom_color = hex_rgba(accent_2)
                btn.border_color = hex_rgba("#FFFFFF", 0.35)
                btn.specular_color = hex_rgba("#FFFFFF", 0.45)
                btn.text_color = hex_rgba(accent_txt)
            else:
                btn.top_color = INACTIVE_TOP
                btn.bottom_color = INACTIVE_BOTTOM
                btn.border_color = hex_rgba("#FFFFFF", 0.07)
                btn.specular_color = hex_rgba("#FFFFFF", 0.08)
                btn.text_color = hex_rgba("#A3B1C6")
        self.render_list()

    # ---- actions
    def copy_code(self, title, code, network):
        Clipboard.copy(code)
        if str(code).startswith("http"):
            self.notify("Link copied — open it in your browser")
            return
        self.save_recent(title, code, network)
        self.notify(f"Copied {code} to clipboard")

    def execute_dial(self, title, final_code, network):
        if str(final_code).startswith(("http://", "https://")):
            Clipboard.copy(final_code)
            self.notify("Web link copied — open in browser")
            return
        self.save_recent(title, final_code, network)
        Clipboard.copy(final_code)
        if self.is_android:
            try:
                trigger_android_dialer(final_code)
                self.notify(f"Opening dialer for {final_code}...")
            except Exception as err:
                self.notify(f"Dialer error ({err}) — {final_code} copied")
            return
        self.notify(f"Desktop mode: {final_code} copied to clipboard")

    def handle_dial_click(self, title, code, network):
        phs = PH_RE.findall(code)
        if phs:
            self.open_placeholder_popup(title, code, phs, network)
        else:
            self.execute_dial(title, code, network)

    # ---- add-custom modal (scrollable; keyboard-safe)
    def open_add_ussd_modal(self):
        eligible = [n for n, d in self.vault["networks"].items() if "web_url" not in d]
        selected = self.active_tab if self.active_tab in eligible else "MTN"
        state = {"net": selected}

        modal = make_modal(min(Window.width * 0.92, dp(425)),
                           min(Window.height * 0.84, dp(395)), 0.82)
        card = modal_card(pad=[dp(16), dp(14)], spacing=dp(8))
        card.add_widget(mk_label("Add Custom USSD Code", sp(16), hex_rgba("#F8FAFC"), True,
                                 size_hint_y=None, height=dp(24)))

        form_scroll = ScrollView(size_hint=(1, 1), do_scroll_x=False, bar_width=dp(3))
        form = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(9),
                         padding=[0, dp(2), 0, dp(4)])
        form.bind(minimum_height=form.setter("height"))
        form.add_widget(mk_label(
            "Saved offline to your device. Use PIN, Number, or Amt for dynamic prompts.",
            sp(10.5), hex_rgba("#8E9BB2"), size_hint_y=None, height=dp(30), max_lines=2))

        net_scroll = ScrollView(size_hint_y=None, height=dp(34), do_scroll_y=False, bar_width=0)
        net_row = BoxLayout(size_hint_x=None, height=dp(34), spacing=dp(6))
        net_row.bind(minimum_width=net_row.setter("width"))
        net_btns = {}

        title_box, ti_title = make_field("Title (e.g. Night Owl Bundle)", "#FFD60A")
        code_box, ti_code = make_field("USSD Code (e.g. *136*2# or *121*Number#)", "#FFD60A")
        desc_box, ti_desc = make_field("Description (optional)", "#FFD60A")
        err_lbl = mk_label("", sp(11), hex_rgba("#FF453A"), size_hint_y=None, height=dp(18))
        btn_save = GlassButton(text="SAVE TO VAULT", font_size=sp(11.5), radius=dp(12))

        def pick_net(name):
            state["net"] = name
            nd = self.vault["networks"][name]
            acc, acc2, txt = nd["accent"], nd.get("accent_2", nd["accent"]), nd["accent_text"]
            card.border_color = hex_rgba(acc, 0.42)
            card.accent_wash = hex_rgba(acc, 0.03)
            for ti in (ti_title, ti_code, ti_desc):
                ti.cursor_color = hex_rgba(acc)
            btn_save.top_color = hex_rgba(acc)
            btn_save.bottom_color = hex_rgba(acc2)
            btn_save.border_color = hex_rgba("#FFFFFF", 0.30)
            btn_save.specular_color = hex_rgba("#FFFFFF", 0.45)
            btn_save.text_color = hex_rgba(txt)
            for k, b in net_btns.items():
                if k == name:
                    b.top_color, b.bottom_color = hex_rgba(acc), hex_rgba(acc2)
                    b.border_color = hex_rgba("#FFFFFF", 0.35)
                    b.text_color = hex_rgba(txt)
                else:
                    b.top_color, b.bottom_color = INACTIVE_TOP, INACTIVE_BOTTOM
                    b.border_color = hex_rgba("#FFFFFF", 0.08)
                    b.text_color = hex_rgba("#A3B1C6")

        for n in eligible:
            nb = GlassButton(text=n, font_size=sp(11), size_hint_x=None,
                             width=max(dp(74), dp(len(n) * 8 + 24)), is_pill=True,
                             on_release=lambda _b, nn=n: pick_net(nn))
            net_btns[n] = nb
            net_row.add_widget(nb)
        net_scroll.add_widget(net_row)

        for w in (net_scroll, title_box, code_box, desc_box, err_lbl):
            form.add_widget(w)
        form_scroll.add_widget(form)
        card.add_widget(form_scroll)

        def save_custom(*_):
            t_val = ti_title.text.strip()
            c_val = ti_code.text.strip().replace(" ", "")
            d_val = ti_desc.text.strip() or "Custom user USSD shortcut"
            net = state["net"]
            if not t_val:
                err_lbl.text = "Please enter a title for this code."
                return
            if not c_val:
                err_lbl.text = "Please enter a USSD or short code."
                return
            if not re.fullmatch(r"[0-9*#+]{2,28}", PH_RE.sub("0", c_val)):
                err_lbl.text = "Use digits, *, #, or PIN / Number / Amt placeholders."
                return
            existing = self.vault["networks"][net].setdefault("codes", [])
            if any(i.get("code") == c_val for i in existing):
                err_lbl.text = f"{c_val} already exists under {net}."
                return
            existing.insert(0, {"title": t_val, "code": c_val, "desc": d_val,
                                "verified": False, "custom": True})
            self._index = None
            self.save_vault_data()
            modal.dismiss()
            self.search_in.text = ""
            self.select_tab(net)
            self.notify(f"Added {c_val} to {net} (untested — tap MARK OK after testing)")

        btn_save.bind(on_release=save_custom)
        btn_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        btn_row.add_widget(cancel_button(modal))
        btn_row.add_widget(btn_save)
        card.add_widget(btn_row)

        pick_net(selected)
        modal.add_widget(card)
        modal.open()

    # ---- placeholder modal
    def open_placeholder_popup(self, title, template_code, placeholders, network):
        nd = self.vault["networks"].get(network, {})
        acc = nd.get("accent", "#E0A899")
        acc2 = nd.get("accent_2", acc)
        txt = nd.get("accent_text", "#090A0F")

        modal = make_modal(min(Window.width * 0.90, dp(415)),
                           min(Window.height * 0.80, dp(196) + dp(56) * len(placeholders)), 0.80)
        card = modal_card(border_hex=acc, pad=[dp(20), dp(18)], spacing=dp(11))
        card.add_widget(mk_label(title, sp(16), hex_rgba("#F8FAFC"), True,
                                 size_hint_y=None, height=dp(24), shorten=True))
        card.add_widget(RecessedCodeCapsule(code_text=template_code, accent_hex=acc))

        hints = {"PIN": "Voucher PIN digits",
                 "Number": "0821234567 or +27821234567",
                 "Amt": "Rand amount (e.g. 10 or 10.50)"}
        inputs = []
        for ph in placeholders:
            box, ti = make_field(hints.get(ph, f"Enter {ph}"), acc, sp(14), dp(46))
            inputs.append((ph, ti))
            card.add_widget(box)

        err_lbl = mk_label("", sp(11), hex_rgba("#FF453A"), size_hint_y=None, height=dp(18))
        card.add_widget(err_lbl)

        def submit(*_):
            built = template_code
            for ph, ti in inputs:
                raw = ti.text.strip().replace(" ", "")
                if ph == "Number":
                    val = ("0" + raw[3:]) if raw.startswith("+27") else raw
                    if not (len(val) == 10 and val.startswith("0") and val.isdigit()):
                        err_lbl.text = "Enter a 10-digit number (0821234567) or +27..."
                        return
                elif ph == "PIN":
                    val = raw
                    if not val.isdigit():
                        err_lbl.text = "PIN must contain digits only."
                        return
                elif ph == "Amt":
                    val = raw
                    try:
                        if float(val) <= 0:
                            err_lbl.text = "Amount must be greater than 0."
                            return
                    except ValueError:
                        err_lbl.text = "Enter a valid Rand amount (e.g. 10 or 10.50)."
                        return
                else:
                    val = raw
                    if not val:
                        err_lbl.text = f"Please enter {ph}."
                        return
                built = built.replace(ph, val, 1)
            modal.dismiss()
            self.execute_dial(title, built, network)

        btn_row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        btn_row.add_widget(cancel_button(modal))
        btn_row.add_widget(GlassButton(
            text="BUILD & DIAL" if self.is_android else "BUILD & COPY", font_size=sp(11.5),
            top_color=hex_rgba(acc), bottom_color=hex_rgba(acc2),
            border_color=hex_rgba("#FFFFFF", 0.30), specular_color=hex_rgba("#FFFFFF", 0.45),
            text_color=hex_rgba(txt), radius=dp(12), on_release=submit))
        card.add_widget(btn_row)
        modal.add_widget(card)
        modal.open()

    # ---- list rendering
    def _add_rain_card(self):
        nd = self.vault["networks"]["Rain"]
        acc, acc2, txt = nd["accent"], nd.get("accent_2", nd["accent"]), nd["accent_text"]
        card = GlassCard(
            orientation="vertical", size_hint_y=None, height=dp(150),
            padding=[dp(18), dp(16)], spacing=dp(12),
            top_color=hex_rgba("#121826", 0.94), bottom_color=hex_rgba("#0B0E17", 0.98),
            border_color=hex_rgba(acc, 0.34), specular_color=hex_rgba(acc, 0.35),
            accent_wash=hex_rgba(acc, 0.04))
        card.add_widget(mk_label(
            "Rain is an app-first network and does not use USSD codes.\n"
            "Manage data, SIMs, and billing in the myRain app or at rain.co.za.",
            sp(12.5), hex_rgba("#E2E8F0")))
        card.add_widget(GlassButton(
            text="COPY MYRAIN PORTAL URL (rain.co.za)", font_size=sp(11.5),
            size_hint_y=None, height=dp(42),
            top_color=hex_rgba(acc), bottom_color=hex_rgba(acc2),
            border_color=hex_rgba("#FFFFFF", 0.30), specular_color=hex_rgba("#FFFFFF", 0.45),
            text_color=hex_rgba(txt), radius=dp(12),
            on_release=lambda _b: self.copy_code("myRain Portal", nd["web_url"], "Rain")))
        self.list_box.add_widget(card)

    def render_list(self, *_):
        if self._build_ev:
            self._build_ev.cancel()
            self._build_ev = None
        self.list_box.clear_widgets()

        raw = self.search_in.text.strip()
        query = raw.lower()
        rows = []   # (network, title, code, desc, entry|None, show_tag, show_actions)

        if query:
            self.info_lbl.text = f"Global search for '{raw}'"
            if "rain" in query:
                self._add_rain_card()
            for hay, net, e in self._get_index():
                if query in hay:
                    rows.append((net, e["title"], e["code"], e["desc"], e, True, True))
                    if len(rows) >= MAX_RESULTS:
                        break
        elif self.active_tab == "Recent":
            self.info_lbl.text = "Your last 5 dialled or copied shortcuts (stored offline)"
            for r in self.recents:
                rows.append((r["network"], r["title"], r["code"], "Recently used USSD shortcut",
                             self._find_entry(r["network"], r["code"]), True, False))
        else:
            nd = self.vault["networks"][self.active_tab]
            self.info_lbl.text = nd["info"]
            if "web_url" in nd:
                self._add_rain_card()
                return
            for e in nd["codes"]:
                rows.append((self.active_tab, e["title"], e["code"], e["desc"], e, False, True))

        if not rows:
            if not (query and "rain" in query):
                self._add_empty_card(query)
            return

        self._rows_iter = iter(rows)
        if self._build_chunk(0, FIRST_CHUNK):
            self._build_ev = Clock.schedule_interval(self._build_chunk, 0)

    def _build_chunk(self, _dt, count=NEXT_CHUNK):
        """Create a few cards per frame. Returns False when finished (stops the clock event)."""
        it = self._rows_iter
        for _ in range(count):
            try:
                row = next(it)
            except StopIteration:
                self._build_ev = None
                self._rows_iter = None
                return False
            self.list_box.add_widget(self._make_card(*row))
        return True

    def _add_empty_card(self, query):
        card = GlassCard(
            orientation="vertical", size_hint_y=None, height=dp(116),
            padding=[dp(16), dp(14)], spacing=dp(10),
            top_color=hex_rgba("#10141F", 0.90), bottom_color=hex_rgba("#0A0D14", 0.95),
            border_color=hex_rgba("#FFFFFF", 0.06))
        msg = ("No recent codes yet — dial or copy any code to pin it here."
               if self.active_tab == "Recent" and not query else "No matching USSD codes found.")
        card.add_widget(Label(text=msg, font_size=sp(12), color=hex_rgba("#7C889E")))
        card.add_widget(GlassButton(
            text="+ ADD CUSTOM USSD CODE", font_size=sp(11), size_hint_y=None, height=dp(36),
            top_color=hex_rgba("#1E2536"), bottom_color=hex_rgba("#141926"),
            text_color=hex_rgba("#E2E8F0"), radius=dp(11),
            on_release=lambda _b: self.open_add_ussd_modal()))
        self.list_box.add_widget(card)

    def _make_card(self, net, title, code, desc, entry, show_tag, show_actions):
        nd = self.vault["networks"].get(net, {})
        acc = nd.get("accent", "#E0A899")
        acc2 = nd.get("accent_2", acc)
        txt = nd.get("accent_text", "#090A0F")
        is_ver = bool(entry and entry.get("verified"))
        is_custom = bool(entry and entry.get("custom"))
        has_ph = bool(PH_RE.search(code))

        card = GlassCard(
            orientation="vertical", size_hint_y=None, height=CARD_H,
            padding=[dp(16), dp(13), dp(14), dp(13)], spacing=dp(9),
            top_color=hex_rgba("#121623", 0.94), bottom_color=hex_rgba("#0A0D15", 0.98),
            specular_color=hex_rgba(acc, 0.24), accent_wash=hex_rgba(acc, 0.025))

        meta = BoxLayout(orientation="horizontal", size_hint_y=None, height=dp(28), spacing=dp(6))
        if show_tag:
            b = StatusPill(text=net.upper(), show_dot=False)
            b.bg_color = hex_rgba(acc, 0.16)
            b.border_color = hex_rgba(acc, 0.42)
            b.text_color = hex_rgba(acc)
            meta.add_widget(b)

        vb = StatusPill(text="VERIFIED" if is_ver else "UNTESTED", show_dot=True)
        if is_ver:
            g = hex_rgba("#30D158")
            vb.bg_color = hex_rgba("#30D158", 0.13)
            vb.border_color = hex_rgba("#30D158", 0.38)
            vb.dot_color = g
            vb.text_color = g
        else:
            vb.bg_color = hex_rgba("#94A3B8", 0.09)
            vb.border_color = hex_rgba("#94A3B8", 0.22)
            vb.dot_color = hex_rgba("#94A3B8", 0.7)
            vb.text_color = hex_rgba("#94A3B8")
        meta.add_widget(vb)

        if is_custom:
            cb = StatusPill(text="CUSTOM", show_dot=False)
            cb.bg_color = hex_rgba("#BF5AF2", 0.15)
            cb.border_color = hex_rgba("#BF5AF2", 0.42)
            cb.text_color = hex_rgba("#DA8FFF")
            meta.add_widget(cb)

        meta.add_widget(Widget())
        meta.add_widget(RecessedCodeCapsule(code_text=code, accent_hex=acc))
        card.add_widget(meta)

        card.add_widget(mk_label(title, sp(14.5), hex_rgba("#F8FAFC"), True,
                                 size_hint_y=None, height=dp(20), shorten=True))
        card.add_widget(mk_label(desc, sp(11.5), hex_rgba("#8A96AD"),
                                 size_hint_y=None, height=dp(30), max_lines=2))

        row = BoxLayout(size_hint_y=None, height=dp(38), spacing=dp(8))
        row.add_widget(GlassButton(
            text="COPY", font_size=sp(11),
            top_color=hex_rgba("#1B2130"), bottom_color=hex_rgba("#121722"),
            border_color=hex_rgba("#FFFFFF", 0.09), specular_color=hex_rgba("#FFFFFF", 0.14),
            text_color=hex_rgba("#E2E8F0"), radius=dp(11),
            on_release=lambda _b, t=title, c=code, n=net: self.copy_code(t, c, n)))

        if show_actions and entry is not None:
            row.add_widget(GlassButton(
                text="UNVERIFY" if is_ver else "MARK OK", font_size=sp(10.5),
                top_color=hex_rgba("#162B22" if is_ver else "#1B2130"),
                bottom_color=hex_rgba("#0F1E18" if is_ver else "#121722"),
                border_color=hex_rgba("#30D158" if is_ver else "#FFFFFF", 0.34 if is_ver else 0.09),
                specular_color=hex_rgba("#30D158" if is_ver else "#FFFFFF", 0.22 if is_ver else 0.14),
                text_color=hex_rgba("#30D158" if is_ver else "#94A3B8"), radius=dp(11),
                on_release=lambda _b, n=net, c=code: self.toggle_verified(n, c)))
            if is_custom:
                row.add_widget(GlassButton(
                    text="DEL", font_size=sp(10.5), size_hint_x=None, width=dp(52),
                    top_color=hex_rgba("#2E1418"), bottom_color=hex_rgba("#1F0D10"),
                    border_color=hex_rgba("#FF453A", 0.35), specular_color=hex_rgba("#FF453A", 0.25),
                    text_color=hex_rgba("#FF6961"), radius=dp(11),
                    on_release=lambda _b, n=net, c=code: self.delete_custom_code(n, c)))

        if self.is_android or has_ph:
            label = "FILL & DIAL" if (self.is_android and has_ph) else ("FILL & COPY" if has_ph else "DIAL NOW")
            row.add_widget(GlassButton(
                text=label, font_size=sp(11),
                top_color=hex_rgba(acc), bottom_color=hex_rgba(acc2),
                border_color=hex_rgba("#FFFFFF", 0.32), specular_color=hex_rgba("#FFFFFF", 0.45),
                text_color=hex_rgba(txt), radius=dp(11),
                on_release=lambda _b, t=title, c=code, n=net: self.handle_dial_click(t, c, n)))
        card.add_widget(row)
        return card


if __name__ == "__main__":
    USSDVaultApp().run()
