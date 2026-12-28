# -*- coding: utf-8 -*-
"""Bảng điều khiển phòng thông minh. Python 3.10+, PySide6-Essentials.
Chạy: python NhaThongMinh.py. Tùy chọn --offline để không truy vấn thời tiết.
"""

import json
import math
import os
import random
import sys
import threading
import queue
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QRectF, QPointF, QLockFile
from PySide6.QtGui import (
    QPainter,
    QPainterPath,
    QPen,
    QColor,
    QBrush,
    QFont,
    QPolygonF,
    QLinearGradient,
    QRadialGradient,
    QIcon,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QDialog,
    QFormLayout,
    QLabel,
    QSpinBox,
    QComboBox,
    QDialogButtonBox,
    QMessageBox,
    QMenu,
    QToolTip,
    QCheckBox,
)

VN = timezone(timedelta(hours=7))


def now():
    return datetime.now(VN)


TOWNS = {
    "TP. Hồ Chí Minh": (10.8231, 106.6297),
    "Hà Nội": (21.0285, 105.8542),
    "Đà Nẵng": (16.0544, 108.2022),
    "Cần Thơ": (10.0452, 105.7469),
    "Hải Phòng": (20.8449, 106.6881),
    "Huế": (16.4637, 107.5909),
    "Đà Lạt": (11.9404, 108.4583),
    "Nha Trang": (12.2388, 109.1967),
    "Biên Hòa": (10.9574, 106.8427),
    "Vũng Tàu": (10.346, 107.0843),
    "Thủ Đức": (10.85, 106.77),
    "Thủ Dầu Một": (10.981, 106.652),
    "Quy Nhơn": (13.782, 109.219),
    "Buôn Ma Thuột": (12.667, 108.038),
}
NAMES = ["Đèn phòng", "Quạt", "Tivi", "Máy lạnh", "Rèm cửa"]
RATED = [18, 55, 95, 900, 40]  # W ở mức tối đa, có thể đổi trong Cài đặt
COLS = ["#F1AB3F", "#189C83", "#9480D4", "#538FE9", "#E67962"]
TINT = ["#FFF3DA", "#E0F5EE", "#F0EAFC", "#E4EFFF", "#FCE9E4"]
DARK, GRAY, TEAL, LINE = "#182F37", "#5B7079", "#087B67", "#E1E9EB"
WHITE, BG = "#FFFFFF", "#F3F6F7"
FONT = (
    "Segoe UI"
    if sys.platform.startswith("win")
    else "Arial" if sys.platform == "darwin" else "Noto Sans"
)
DATA = Path.home() / ".phong_thong_minh" / "du_lieu_v1.json"
DAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"]
SHORT = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]


def fmt(x, d=1):
    return f"{x:.{d}f}".replace(".", ",")


def energy(x):
    if 0 < x < 0.01:
        return fmt(x * 1000, 2 if x < 0.001 else 1) + " Wh" if x >= 0.00001 else "<0,01 Wh"
    return fmt(x, 2) + " kWh"


# Open-Meteo: https://open-meteo.com/en/docs . Chỉ gửi tọa độ thành phố đã chọn.
def forecast(city):
    lat, lon = TOWNS[city]
    url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
        "&current=temperature_2m,weather_code,is_day&daily=temperature_2m_max,"
        "temperature_2m_min,weather_code,precipitation_probability_max"
        "&timezone=Asia%2FHo_Chi_Minh&forecast_days=5"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "PhongThongMinh/1.0"})
    with urllib.request.urlopen(req, timeout=7) as response:
        data = json.load(response)
    c, d = data["current"], data["daily"]
    rows = []
    for i in range(5):
        day = date.fromisoformat(d["time"][i])
        hi = round(d["temperature_2m_max"][i])
        lo = round(d["temperature_2m_min"][i])
        rain = d["precipitation_probability_max"][i]
        rows.append([day.isoformat(), hi, lo, int(d["weather_code"][i]), rain])
    if rows[0][0] != now().date().isoformat():
        raise ValueError("Dự báo đã cũ")
    return {
        "city": city,
        "temp": round(c["temperature_2m"]),
        "code": int(c["weather_code"]),
        "light": bool(c["is_day"]),
        "time": c["time"][-5:],
        "days": rows,
    }


def demo_weather(city):
    today = now().date()
    days = [
        [(today + timedelta(days=i)).isoformat(), *vals]
        for i, vals in enumerate(
            [(32, 25, 2, 20), (33, 26, 1, 10), (31, 25, 61, 65), (30, 24, 95, 80), (32, 25, 2, 30)]
        )
    ]
    return dict(city=city, temp=30, code=2, light=True, time="", days=days)


def weather_name(code, light=True):
    if code in (0, 1):
        return "Trời nắng" if light else "Trời quang"
    if code == 2:
        return "Có mây"
    if code == 3:
        return "Nhiều mây"
    if code in (45, 48):
        return "Sương mù"
    if code in (71, 73, 75, 77, 85, 86):
        return "Tuyết rơi"
    if code >= 95:
        return "Mưa dông"
    if code >= 80:
        return "Mưa rào"
    if 51 <= code <= 57:
        return "Mưa phùn"
    return "Có mưa"


class Room:
    """Bộ mô phỏng. Trạng thái, nhiệt độ và điện năng đều do Python tính."""

    def __init__(self, path=DATA, clock=now):
        self.path = path
        self.clock = clock
        self.last = clock()
        self.city = next(iter(TOWNS))
        self.on = [True, True, False, True]
        self.level = [75, 2, 35, 25]  # độ sáng, tốc độ, âm lượng và nhiệt độ đặt
        self.rated = RATED.copy()
        self.pos = self.target = 65.0
        self.temp = 26.5
        self.hist = {}
        self.cache = {}
        self.sample = True
        self.offline = False
        self.problem = ""
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                assert data["city"] in TOWNS and len(data["on"]) == 4
                assert len(data["rated"]) == 5 and len(data["level"]) == 4
                assert all(isinstance(v, (float, int)) and 0 <= v <= 20000 for v in data["rated"])
                assert all(
                    lo <= v <= hi for v, lo, hi in zip(data["level"], [1, 1, 0, 16], [100, 3, 100, 30])
                )
                assert 0 <= data["pos"] <= 100 and 0 <= data["target"] <= 100
                assert isinstance(data["hist"], dict) and isinstance(data["cache"], dict)
                for k, row in data["hist"].items():
                    assert len(row) == 5 and all(isinstance(x, (int, float)) and x >= 0 for x in row)
                    datetime.strptime(k, "%Y-%m-%d %H")
                for k in (
                    "city",
                    "on",
                    "level",
                    "rated",
                    "pos",
                    "target",
                    "temp",
                    "hist",
                    "cache",
                    "sample",
                ):
                    setattr(self, k, data[k])
                self.offline = bool(data.get("offline", False))
                return
            except (OSError, KeyError, ValueError, AssertionError, TypeError):
                self.problem = "Không đọc được dữ liệu cũ. Phiên này dùng tệp dự phòng."
                self.path = path.with_name("du_lieu_phuc_hoi.json")
        self.seed()

    def seed(self):
        # Lịch sử minh họa giúp xem được biểu đồ ngay trong lần mở đầu tiên.
        r = random.Random(24119135)
        midnight = self.last.replace(hour=0, minute=0, second=0, microsecond=0)
        t = midnight - timedelta(days=29)
        while t < self.last:
            h = t.hour
            ratio = min(1, (self.last - t).total_seconds() / 3600)
            use = [
                0.72 if 18 <= h <= 22 or h in (5, 6) else 0.05,
                0.67 if h in range(7, 23) else 0.18,
                0.82 if h in (7, 12, 19, 20, 21) else 0,
                0.64 if h < 6 or h in (12, 13, 14, 21, 22, 23) else 0.045,
                5 / 3600 if h in (6, 18) else 0,
            ]
            self.hist[t.strftime("%Y-%m-%d %H")] = [
                self.rated[i] * min(1, x * r.uniform(0.45, 1.25)) * ratio / 1000
                for i, x in enumerate(use)
            ]
            t += timedelta(hours=1)

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            keys = (
                "city",
                "on",
                "level",
                "rated",
                "pos",
                "target",
                "temp",
                "hist",
                "cache",
                "sample",
                "offline",
            )
            tmp.write_text(
                json.dumps({k: getattr(self, k) for k in keys}, ensure_ascii=False), encoding="utf-8"
            )
            os.replace(tmp, self.path)
        except OSError:
            self.problem = "Không lưu được dữ liệu. Kiểm tra quyền ghi thư mục cá nhân."

    def watts(self):
        a, b, c, d = self.level
        load = [
            a / 100,
            [0.35, 0.65, 1][b - 1],
            0.78 + 0.22 * c / 100,
            max(0.15, min(1, 0.42 + 0.18 * (self.temp - d))),
        ]
        return [w * f if active else 0 for w, f, active in zip(self.rated, load, self.on)] + [
            self.rated[4] if self.target != self.pos else 0
        ]

    def advance(self, instant=None):
        # Tích phân W × giây / 3 600 000 = kWh. Tách đúng mốc giờ và ngày.
        end = instant or self.clock()
        t = self.last
        self.last = end
        if end <= t:
            return
        if end - t > timedelta(seconds=60):  # máy ngủ, tránh tự ghi hàng giờ điện ảo
            t = end - timedelta(seconds=1)
        while t < end:
            stop = min(end, t.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))
            dt = (stop - t).total_seconds()
            row = self.hist.setdefault(t.strftime("%Y-%m-%d %H"), [0.0] * 5)
            distance = self.target - self.pos
            travel = min(dt, abs(distance) / 20)  # toàn hành trình trong 5 giây
            for i, w in enumerate(self.watts()):
                row[i] += w * (travel if i == 4 else dt) / 3600000
            self.pos += math.copysign(min(abs(distance), 20 * dt), distance)
            if abs(self.target - self.pos) < 1e-6:
                self.pos = self.target
            target = self.level[3] if self.on[3] else 28.5 + self.pos / 100
            self.temp += (target - self.temp) * (1 - math.exp(-dt / (90 if self.on[3] else 300)))
            t = stop
        if len(self.hist) > 720:
            cutoff = (end.date() - timedelta(days=29)).isoformat()
            self.hist = {k: v for k, v in self.hist.items() if k[:10] >= cutoff}

    def series(self, period):
        today = self.last.date()
        if period == 1:
            return [(f"{h:02d}h", self.hist.get(f"{today} {h:02d}", [0] * 5)) for h in range(24)]
        days = {str(today - timedelta(days=n)): [0.0] * 5 for n in range(period - 1, -1, -1)}
        for key, values in self.hist.items():
            if key[:10] in days:
                row = days[key[:10]]
                for i, x in enumerate(values):
                    row[i] += x
        return [(k[8:10] + "/" + k[5:7], v) for k, v in days.items()]

    def set_value(self, i, x):
        self.advance()
        if i == 4:
            self.target = max(0, min(100, round(x)))
        else:
            self.level[i] = max([1, 1, 0, 16][i], min([100, 3, 100, 30][i], round(x)))
            self.on[i] = True

    def toggle(self, i):
        self.advance()
        if i < 4:
            self.on[i] = not self.on[i]
        elif self.pos != self.target:
            self.target = self.pos
        else:
            self.target = 0 if self.pos > 0 else 100

    def scene(self, name):
        self.advance()
        if name == "Tắt tất cả":
            self.on = [False] * 4
            self.target = self.pos
        elif name == "Xem phim":
            self.on = [True, False, True, True]
            self.level[0] = 20
            self.target = 0
        elif name == "Đi ngủ":
            self.on = [False, False, False, True]
            self.level[3] = 26
            self.target = 0
        elif name == "Buổi sáng":
            self.on = [False, True, False, False]
            self.level[1] = 2
            self.target = 100


# Các nét vẽ dùng trực tiếp trong giao diện Qt, không cần tải bộ icon bên ngoài.
def pen(c, w=1.7):
    return QPen(QColor(c), w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)


def grad(x, y, u, v, c1, c2):
    g = QLinearGradient(x, y, u, v)
    g.setColorAt(0, QColor(c1))
    g.setColorAt(1, QColor(c2))
    return QBrush(g)


class Art:
    def box(self, x, y, w, h, c, r=0, stroke=None, sw=1):
        p = self.p
        p.setPen(pen(stroke, sw) if stroke else Qt.NoPen)
        p.setBrush(QColor(c) if isinstance(c, str) else c)
        p.drawRoundedRect(QRectF(x, y, w, h), r, r)

    def circ(self, x, y, r, c, ry=None, stroke=None, sw=1):
        self.p.setBrush(QColor(c) if isinstance(c, str) else c)
        self.p.setPen(pen(stroke, sw) if stroke else Qt.NoPen)
        self.p.drawEllipse(QPointF(x, y), r, ry or r)

    def line(self, x, y, u, v, c, w=1.7):
        self.p.setPen(pen(c, w))
        self.p.drawLine(QPointF(x, y), QPointF(u, v))

    def poly(self, pts, c, stroke=None, sw=1.8):
        self.p.setPen(pen(stroke, sw) if stroke else Qt.NoPen)
        self.p.setBrush(QColor(c))
        self.p.drawPolygon(QPolygonF([QPointF(*t) for t in pts]))

    def text(self, x, y, s, size=15, c=DARK, b=500, align="l", wid=0):
        f = QFont(FONT)
        f.setPixelSize(size)
        f.setWeight(QFont.Weight(b))
        p = self.p
        p.setFont(f)
        p.setPen(QColor(c))
        fm = p.fontMetrics()
        dx = fm.horizontalAdvance(s)
        if wid and dx > wid:
            s = fm.elidedText(s, Qt.ElideRight, wid)
            dx = fm.horizontalAdvance(s)
        p.drawText(
            QPointF(x - ({"r": dx, "c": dx / 2}.get(align, 0)), y + (fm.ascent() - fm.descent()) / 2), s
        )

    def icon(self, k, x, y, c, size=24):
        p = self.p
        p.save()
        p.translate(x, y)
        p.scale(size / 24, size / 24)
        L = lambda x, y, u, v, w=1.8: self.line(x, y, u, v, c, w)
        O = lambda x, y, r, w=1.8: self.circ(x, y, r, "transparent", None, c, w)
        R = lambda x, y, w, h, r=2: self.box(x, y, w, h, "transparent", r, c, 1.8)
        if k == 0:
            O(0, -3, 6.7)
            L(-3, 3, -2.6, 6)
            L(3, 3, 2.6, 6)
            L(-2.6, 6, 2.6, 6)
            L(-1.5, 9, 1.5, 9)
            L(0, 2, 0, -1)
            L(0, -1, -2, -3)
            L(0, -1, 2, -3)
        elif k == 1:
            for _ in range(3):
                q = QPainterPath(QPointF(0, -1))
                q.cubicTo(-5, -8, 3, -13, 6, -8)
                q.cubicTo(8, -4, 3, -4, 1, 0)
                q.closeSubpath()
                p.fillPath(q, QColor(c))
                p.rotate(120)
            self.circ(0, 0, 2.6, c, None, WHITE, 1)
        elif k == 2:
            R(-10, -8, 20, 14)
            L(-4, 9, 4, 9)
            L(0, 6, 0, 9)
        elif k == 3:
            for _ in range(6):
                L(0, 0, 0, -10)
                L(0, -6, -3, -8)
                L(0, -6, 3, -8)
                p.rotate(60)
        elif k == 4:
            L(-10, -9, 10, -9)
            L(-10, 9, 10, 9)
            for sign in (-1, 1):
                self.poly(
                    [(sign * 9, -8), (sign * 3, -8), (sign * 6, 3), (sign * 4, 8), (sign * 9, 8)],
                    "transparent",
                    c,
                    1.6,
                )
                L(sign * 6, 3, sign * 9, 3)
        elif k == "home":
            self.poly(
                [(-9, -1), (0, -9), (9, -1), (9, 8), (3, 8), (3, 2), (-3, 2), (-3, 8), (-9, 8)],
                "transparent",
                c,
                2.2,
            )
        elif k == "settings":
            for dx, yy in [(-4, -6), (4, 0), (-2, 6)]:
                L(-9, yy, dx - 2, yy)
                L(dx + 2, yy, 9, yy)
                O(dx, yy, 2.2)
        elif k == "power":
            p.setBrush(Qt.NoBrush)
            p.setPen(pen(c, 2))
            p.drawArc(QRectF(-8, -8, 16, 16), 130 * 16, 280 * 16)
            L(0, -10, 0, 0, 2)
        elif k == "pin":
            O(0, -3, 7)
            O(0, -3, 2)
            L(-5.7, 1, 0, 10)
            L(5.7, 1, 0, 10)
        elif k == "down":
            L(-5, -2, 0, 3)
            L(0, 3, 5, -2)
        elif k == "bolt":
            self.poly([(2, -10), (-7, 1), (-1, 1), (-2, 10), (7, -2), (1, -2)], c, c, 1.1)
        elif k == "refresh":
            p.setBrush(Qt.NoBrush)
            p.setPen(pen(c, 2))
            p.drawArc(QRectF(-8, -8, 16, 16), 25 * 16, 295 * 16)
            L(7, -3, 7, -9)
            L(7, -3, 1, -3)
        elif k == "temp":
            R(-2.8, -10, 5.6, 14, 2.8)
            self.circ(0, 5, 4.7, c)
            L(0, -3, 0, 4)
        elif k == "drop":
            q = QPainterPath(QPointF(0, -10))
            q.cubicTo(-2, -6, -7, 0, -7, 3)
            q.cubicTo(-7, 12, 7, 12, 7, 3)
            q.cubicTo(7, 0, 2, -6, 0, -10)
            p.fillPath(q, QColor(c))
        elif k == "minus" or k == "plus":
            L(-6, 0, 6, 0, 2.3)
            if k == "plus":
                L(0, -6, 0, 6, 2.3)
        elif k == "scene":
            for a in (-8, 2):
                for b in (-8, 2):
                    R(a, b, 6.5, 6.5, 1.7)
        p.restore()

    def sky(self, x, y, code, size=35, day=True):
        p = self.p
        p.save()
        p.translate(x, y)
        p.scale(size / 40, size / 40)
        if code <= 2:
            p.save()
            if code == 2:
                p.translate(-6, -5)
                p.scale(0.8, 0.8)
            if day:
                for i in range(8):
                    self.line(0, -14, 0, -17, "#E99A34", 2.6)
                    p.rotate(45)
                self.circ(0, 0, 10.8, grad(0, -10, 0, 10, "#FFD469", "#F9A13A"))
            else:
                self.circ(0, 0, 13, "#798BC8")
                self.circ(6, -5, 11, "#EAF3FF")
            p.restore()
        if code >= 2:
            p.save()
            p.translate(3 if code == 2 else 0, -3 if code >= 45 else 3)
            q = QPainterPath(QPointF(-10, 7))
            q.cubicTo(-21, 7, -19, -8, -9, -7)
            q.cubicTo(-5, -19, 9, -16, 10, -6)
            q.cubicTo(20, -6, 20, 7, 11, 7)
            q.closeSubpath()
            p.fillPath(
                q,
                grad(
                    0,
                    -13,
                    0,
                    6,
                    "#FAFDFF" if code < 45 else "#ADC4E1",
                    "#87ACE0" if code < 45 else "#638CC3",
                ),
            )
            p.restore()
            if code in (45, 48):
                for v in [9, 14]:
                    self.line(-10, v, 10, v, "#7993B4", 2)
            elif code >= 95:
                self.poly([(0, 4), (-4, 12), (0, 12), (-2, 20), (7, 9), (3, 9), (5, 4)], "#E9982D")
            elif code >= 51:
                for u in (-9, 0, 9):
                    if code in (71, 73, 75, 77, 85, 86):
                        self.circ(u, 10, 2, "#638CC3")
                    else:
                        self.line(u + 1, 8, u - 1, 14, "#4487D6", 2.5)
        p.restore()

    def interior(self, x, y):
        """Bức minh họa phòng phản hồi trực tiếp trạng thái của năm thiết bị."""
        m = self.m
        p = self.p
        p.save()
        p.translate(x, y)
        on = m.on
        self.circ(221, 208, 199, "#C8E8DC", 12)
        self.circ(222, 205, 173, "#A9D3C6", 7)
        # Ô cửa sổ và rèm kéo hai phía.
        self.box(204, 32, 177, 145, "#FEFDF6", 6)
        self.box(211, 39, 163, 130, grad(0, 39, 0, 169, "#98D6E4", "#FFE8B3"), 1)
        self.circ(330, 76, 18, "#FFF4BF")
        for a, b, v in [(250, 72, 1), (305, 57, 0.55), (351, 102, 0.72)]:
            self.circ(a, b, 15 * v, "#FBFBF1", 4 * v)
            self.circ(a - 3, b - 3, 6 * v, "#FBFBF1")
        self.poly(
            [(211, 127), (255, 93), (297, 121), (332, 104), (374, 126), (374, 168), (211, 168)],
            "#90C6B5",
        )
        self.poly(
            [(211, 152), (271, 117), (299, 129), (325, 117), (374, 141), (374, 168), (211, 168)],
            "#69AC98",
        )
        for xx in (265, 319):
            self.box(xx, 38, 5, 132, "#FCFAED")
        self.box(209, 94, 169, 5, "#FCFAED")
        self.box(196, 166, 193, 8, "#FBFAEC", 3)
        self.box(184, 24, 218, 5, "#416963", 2)
        for xx in (182, 404):
            self.circ(xx, 26.5, 4, "#416963")
        extent = 25 + 74 * (1 - m.pos / 100)
        for origin, direction in [(193, 1), (392, -1)]:
            p.save()
            p.translate(origin, 0)
            p.scale(direction, 1)
            self.box(0, 28, extent + 1, 158, "#368979", 4)
            for a in range(4):
                part = extent / 4
                self.box(part * a, 28, part * 0.67, 158, "#53A492" if a % 2 else "#66AE99", 3)
            p.restore()
        # Đèn treo
        self.line(59, -1, 59, 47, "#54766E", 2)
        if on[0]:
            g = QRadialGradient(59, 85, 74)
            g.setColorAt(0, QColor(255, 222, 123, round(228 * m.level[0] / 100)))
            g.setColorAt(1, QColor(255, 201, 90, 0))
            self.circ(59, 85, 74, QBrush(g))
        self.circ(59, 72, 11, "#FFF6B5" if on[0] else "#FFFFFF")
        self.box(53, 41, 12, 14, "#334D4A", 4)
        self.poly([(46, 48), (72, 48), (87, 71), (31, 71)], "#E9A543" if on[0] else "#86A39B")
        self.box(30, 69, 58, 5, "#A86C2A" if on[0] else "#698A83", 2)
        # Điều hòa, khe gió, đèn báo
        p.save()
        p.translate(-14, 0)
        self.box(97, 30, 98, 36, "#AFD3C6", 7)
        self.box(96, 26, 98, 36, WHITE, 7)
        self.box(103, 52, 84, 5, "#648E88" if on[3] else "#DBE8E2", 2)
        self.circ(181, 39, 2, "#37BFA0" if on[3] else "#E0EAE7")
        if on[3]:
            self.text(161, 40, str(m.level[3]) + "°", 10, "#497874", 700, "c")
            for xx in [121, 143, 165]:
                q = QPainterPath(QPointF(xx, 68))
                q.cubicTo(xx + 1, 74, xx - 6, 76, xx - 4, 82)
                p.setPen(pen("#75B9C0", 2))
                p.setBrush(Qt.NoBrush)
                p.drawPath(q)
        p.restore()
        # TV, màn hình và kệ gỗ.
        for a in (87, 166):
            self.line(a, 149, a - 7, 163, "#263C3E", 4)
        self.box(58, 92, 137, 64, "#233D42", 6)
        self.box(63, 97, 127, 54, grad(63, 97, 190, 151, "#48656B", "#243943"), 2)
        if on[2]:
            self.box(63, 97, 127, 54, grad(63, 97, 63, 151, "#F3A578", "#FFE1AA"), 2)
            self.circ(145, 115, 12, "#FFF2C5")
            self.poly(
                [(63, 139), (96, 110), (132, 136), (169, 118), (190, 132), (190, 151), (63, 151)],
                "#C27672",
            )
            self.poly([(63, 131), (101, 143), (148, 129), (190, 145), (190, 151), (63, 151)], "#68547E")
        else:
            self.poly([(81, 97), (104, 97), (143, 151), (120, 151)], "#466169")
            self.circ(183, 153.5, 1.35, "#F58667")
        for a in (56, 188):
            self.line(a, 187, a - 3, 204, "#876345", 5)
        self.box(43, 163, 160, 32, "#C7814B", 3)
        self.box(39, 160, 168, 7, "#F2BA71", 2)
        for a in (47, 151):
            self.box(a, 167, 48, 25, "#E7A96C", 2)
            self.box(a + 20, 173, 10, 3, "#9D623D", 1)
        self.box(100, 167, 46, 25, "#8A583D")
        for a, col in enumerate(["#ECC266", "#629187", "#FFF1D8", "#C8705B"]):
            self.box(104 + a * 7, 174 - 2 * (a % 2), 6, 18 + 2 * (a % 2), col)
        # Ghế tựa và gối
        for a in (227, 314):
            self.line(a, 189, a - 3, 205, "#96603D", 6)
        self.box(219, 117, 105, 70, "#CB783B", 22)
        self.box(226, 120, 92, 57, "#F2A250", 18)
        self.box(226, 145, 47, 29, "#FED899", 10)
        p.save()
        p.translate(287, 147)
        p.rotate(13)
        self.box(-16, -16, 33, 33, "#FFF4D9", 7)
        p.restore()
        self.box(209, 170, 122, 28, "#D98945", 9)
        self.box(218, 160, 103, 20, "#F7BA6E", 9)
        for a in (205, 313):
            self.box(a, 149, 24, 47, "#EFA357", 11)
        # Quạt đứng với mô tơ quay khi bật
        self.box(358, 137, 6, 66, "#536E6A", 3)
        self.box(339, 198, 44, 7, "#436B62", 4)
        self.circ(361, 128, 28, "#E1F5F3", None, "#376D68", 2.5)
        p.save()
        p.translate(361, 128)
        p.rotate(self.angle)
        self.icon(1, 0, 0, TEAL if on[1] else "#91A7A5", 51)
        p.restore()
        self.circ(361, 128, 23, "transparent", None, "#81A6A1", 1.2)
        p.restore()


class Dashboard(Art, QWidget):
    W, H = 1320, 884

    def __init__(self, model, offline=False):
        super().__init__()
        self.setWindowTitle("Phòng của tôi  •  Nhà thông minh")
        self.m = model
        self.offline = offline
        self.setMinimumSize(960, 643)
        screen = QApplication.primaryScreen().availableGeometry()
        k = min(1, (screen.width() - 40) / self.W, (screen.height() - 60) / self.H)
        self.resize(round(self.W * k), round(self.H * k))
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.z = 1
        self.ox = self.oy = 0
        self.period = 1
        self.hits = []
        self.bars = []
        self.angle = 0
        self.hover = ""
        self.drag = None
        self.keyfocus = -1
        self.selected = -1
        self.result = queue.Queue()
        self.job = 0
        self.busy = False
        self.status = ""
        self.weather = demo_weather(model.city)
        self.minute = now().strftime("%Y-%m-%d %H:%M")
        pix = QPixmap(64, 64)
        pix.fill(Qt.transparent)
        self.p = QPainter(pix)
        self.p.setRenderHint(QPainter.Antialiasing)
        self.box(0, 0, 64, 64, TEAL, 17)
        self.icon("home", 32, 32, WHITE, 44)
        self.p.end()
        self.setWindowIcon(QIcon(pix))
        self.pulse = QTimer(self)
        self.pulse.timeout.connect(self.tick)
        self.pulse.start(100)
        self.autosave = QTimer(self)
        self.autosave.timeout.connect(self.m.save)
        self.autosave.start(15000)
        self.poll = QTimer(self)
        self.poll.timeout.connect(self.refresh)
        self.poll.start(30 * 60 * 1000)
        self.refresh()

    def refresh(self):
        self.job += 1
        city = self.m.city
        cached = self.m.cache.get(city)
        if cached and cached["days"][0][0] == now().date().isoformat():
            self.weather = cached
            self.status = "Đã lưu lúc " + cached["time"]
        else:
            self.weather = demo_weather(city)
            self.status = "Dữ liệu mẫu"
        if self.offline:
            self.update()
            return
        self.busy = True

        def worker(ticket):
            try:
                data = forecast(city)
            except (ValueError, TypeError, KeyError, IndexError, OSError, OverflowError):
                data = None
            self.result.put((ticket, data))

        threading.Thread(target=worker, args=(self.job,), daemon=True).start()
        self.update()

    def request_weather(self):
        if self.offline:
            if (
                QMessageBox.question(
                    self,
                    "Thời tiết",
                    "Bật lại kết nối Open-Meteo để tải dự báo?",
                    QMessageBox.Yes | QMessageBox.No,
                )
                != QMessageBox.Yes
            ):
                return
            self.offline = self.m.offline = False
        if not self.busy:
            self.refresh()

    def tick(self):
        old = self.m.pos
        self.m.advance()
        while not self.result.empty():
            ticket, info = self.result.get_nowait()
            if ticket != self.job:
                continue
            self.busy = False
            if info:
                self.weather = info
                self.m.cache[self.m.city] = info
                self.status = "Cập nhật " + info["time"]
            self.update()
        m = self.m.last.strftime("%Y-%m-%d %H:%M")
        if m[:10] != self.minute[:10]:
            self.refresh()
        if self.m.on[1]:
            self.angle = (self.angle + 5 * self.m.level[1]) % 360
        if m != self.minute or old != self.m.pos or self.m.on[1] or self.m.last.microsecond < 120000:
            self.minute = m
            self.update()

    def closeEvent(self, event):
        self.m.advance()
        self.m.save()
        event.accept()

    def hit(self, x, y, w, h, name, action, slide=False):
        r = QRectF(x, y, w, h)
        self.hits.append((r, name, action, slide))
        if self.keyfocus == len(self.hits) - 1:
            self.box(x - 2, y - 2, w + 4, h + 4, "transparent", 9, TEAL, 2)

    def paintEvent(self, event):
        self.p = QPainter(self)
        p = self.p
        try:
            p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
            p.fillRect(QWidget.rect(self), QColor(BG))
            self.z = min(self.width() / self.W, self.height() / self.H)
            self.ox = (self.width() - self.W * self.z) / 2
            self.oy = (self.height() - self.H * self.z) / 2
            p.translate(self.ox, self.oy)
            p.scale(self.z, self.z)
            self.hits = []
            self.bars = []
            self.header()
            self.hero()
            self.devices()
            self.chart()
        finally:
            p.end()

    def card(self, x, y, w, h, fill=WHITE):
        self.box(x, y + 3, w, h, "#E8EEF0", 20)
        self.box(x, y, w, h, fill, 20, "#E3EBEB" if fill == WHITE else None)

    def header(self):
        self.box(36, 18, 44, 44, TEAL, 14)
        self.icon("home", 58, 40, WHITE, 29)
        self.text(94, 39, "Phòng của tôi", 26, DARK, 700)
        self.box(305, 25, 114, 30, "#E1EDE9", 15)
        self.circ(321, 40, 4, TEAL)
        self.text(335, 39, "Mô phỏng", 14, TEAL, 600)
        t = self.m.last
        self.text(1104, 39, f"{DAYS[t.weekday()]}, {t:%d/%m/%Y}", 16, GRAY, 500, "r")
        self.line(1124, 29, 1124, 51, "#CCD8D9", 1.4)
        self.text(1178, 39, t.strftime("%H:%M"), 21, DARK, 700, "c")
        self.box(1242, 19, 42, 42, "#DCECE8" if self.hover == "Cài đặt" else WHITE, 13, LINE)
        self.icon("settings", 1263, 40, DARK, 23)
        self.hit(1242, 19, 42, 42, "Cài đặt", self.settings)

    def hero(self):
        m = self.m
        self.card(36, 80, 686, 230, grad(36, 80, 722, 310, "#DCF3E9", "#C9E9DD"))
        self.icon("temp", 72, 122, "#146B59", 21)
        self.text(91, 122, "Nhiệt độ phòng", 18, "#285B50", 600)
        self.text(61, 181, fmt(m.temp), 67, "#114B40", 700)
        self.text(
            65 + self.p.fontMetrics().horizontalAdvance(fmt(m.temp)), 165, "°C", 30, "#316B5A", 600
        )
        self.circ(73, 245, 4.6, TEAL if m.on[3] else GRAY)
        self.text(
            86,
            244,
            (
                ("Đang làm mát" if m.temp > m.level[3] + 0.4 else "Duy trì nhiệt độ")
                if m.on[3]
                else "Máy lạnh đang tắt"
            ),
            16,
            "#1D5B4D",
            600,
        )
        self.text(
            66,
            273,
            "Mức đặt " + str(m.level[3]) + " °C" if m.on[3] else "Nhiệt độ mô phỏng",
            14,
            "#436E64",
            500,
        )
        self.interior(288, 80)
        # Dự báo hiện tại và 5 ngày theo giờ Việt Nam.
        self.card(740, 80, 544, 230, grad(740, 80, 1284, 310, "#E3EFFF", "#F2F7FF"))
        self.icon("pin", 773, 109, "#39649A", 19)
        self.text(790, 108, m.city, 17, "#203E66", 700)
        endx = 790 + self.p.fontMetrics().horizontalAdvance(m.city)
        self.icon("down", endx + 15, 110, "#375C8E", 18)
        self.hit(758, 88, endx - 728, 38, "Đổi thành phố", self.cities)
        status = "Đang tải…" if self.busy else self.status
        if self.weather["time"]:
            status = "Open-Meteo  ·  " + status
        elif not self.busy:
            status = ("Ngoại tuyến" if self.offline else "Lỗi kết nối") + "  ·  Dữ liệu mẫu"
        self.text(1218, 109, status, 12, "#456487", 500, "r")
        self.icon("refresh", 1250, 109, "#315A85", 19)
        self.hit(1231, 89, 38, 38, "Cập nhật thời tiết", self.request_weather)
        w = self.weather
        self.sky(792, 156, w["code"], 57, w["light"])
        self.text(834, 154, str(w["temp"]) + "°C", 33, "#183D6A", 700)
        self.text(947, 156, weather_name(w["code"], w["light"]), 16, "#2C507A", 600)
        prob = w["days"][0][4]
        self.icon("drop", 1144, 157, "#4C89D6", 17)
        self.text(
            1160, 156, "Mưa " + (str(prob) + "%" if prob is not None else "—"), 14, "#365E89", 600
        )
        self.line(763, 192, 1261, 192, "#CEDFF2", 1)
        for i, (key, hi, lo, code, rain) in enumerate(w["days"]):
            day = date.fromisoformat(key)
            x = 808 + 102 * i
            self.text(
                x,
                212,
                "Hôm nay" if i == 0 else f"{SHORT[day.weekday()]} {day:%d/%m}",
                13,
                "#395675",
                600,
                "c",
            )
            self.sky(x, 245, code, 36)
            self.text(x - 3, 282, str(hi) + "°", 16, "#1B3C61", 700, "r")
            self.text(x + 4, 282, str(lo) + "°", 15, "#5A7495", 500)

    def devices(self):
        m = self.m
        self.text(36, 346, "Thiết bị", 22, DARK, 700)
        n = sum(m.on) + (m.target != m.pos)
        self.text(148, 347, f"{n} đang hoạt động", 14, GRAY)
        for x, k, label, w, cb in [
            (945, "scene", "Ngữ cảnh", 156, self.scenes),
            (1114, "power", "Tắt tất cả", 170, lambda: self.scene("Tắt tất cả")),
        ]:
            self.box(x, 328, w, 37, "#DFEDE9" if label == self.hover else WHITE, 12, LINE)
            self.icon(k, x + 23, 346, TEAL if k == "scene" else "#BF534B", 18)
            self.text(x + 41, 346, label, 14, DARK, 600)
            if k == "scene":
                self.icon("down", x + w - 18, 346, GRAY, 16)
            self.hit(x, 328, w, 37, label, cb)
        watts = m.watts()
        for i in range(5):
            x = 36 + i * 252.6
            w = 237.6
            active = m.on[i] if i < 4 else m.pos > 0 or m.target > 0
            moving = i == 4 and m.target != m.pos
            color = COLS[i]
            self.card(x, 380, w, 167)
            self.box(x + 17, 396, 42, 42, TINT[i], 14)
            self.icon(i, x + 38, 417, ["#C88315", TEAL, "#8063C7", "#3377D5", "#CE634E"][i], 25)
            if i < 4:
                self.box(x + w - 63, 404, 45, 25, TEAL if active else "#CFD9DC", 13)
                self.circ(x + w - (30.5 if active else 50.5), 416.5, 9.3, WHITE)
                self.hit(
                    x + 5,
                    386,
                    w - 10,
                    87,
                    ("Tắt " if active else "Bật ") + NAMES[i],
                    lambda i=i: m.toggle(i),
                )
            else:
                label = "Dừng" if moving else "Đóng" if active else "Mở"
                self.box(x + w - 84, 401, 66, 30, "#E5F4EF", 10)
                self.text(x + w - 51, 416, label, 14, TEAL, 600, "c")
                self.hit(x + 5, 386, w - 10, 87, label + " rèm", lambda: m.toggle(4))
            self.text(x + 18, 460, NAMES[i], 18, DARK, 700)
            self.text(
                x + w - 18,
                460,
                (
                    fmt(watts[i], 1).removesuffix(",0") + " W"
                    if watts[i] > 0
                    else ("Đã tắt" if i < 4 else "Đang nghỉ")
                ),
                13,
                TEAL if watts[i] else GRAY,
                600,
                "r",
            )
            if i in (0, 2, 4):
                val = m.level[i] if i < 4 else round(m.pos)
                name = {0: "Độ sáng", 2: "Âm lượng", 4: "Độ mở"}[i]
                self.text(x + 18, 491, name, 14, GRAY)
                self.text(
                    x + w - 18,
                    491,
                    f"{val}%" if not moving else f"{val}% / {round(m.target)}%",
                    14,
                    DARK,
                    600,
                    "r",
                )
                x0 = x + 21
                length = w - 42
                self.box(x0, 516, length, 6, "#E7EDEF", 3)
                self.box(x0, 516, length * val / 100, 6, color if active else "#AEBFC6", 3)
                if moving:
                    self.circ(x0 + length * m.target / 100, 519, 5, "#AC5540")
                self.circ(
                    x0 + length * val / 100, 519, 7, WHITE, None, color if active else "#93A6AB", 3
                )
                self.hit(
                    x0 - 7,
                    502,
                    length + 14,
                    33,
                    name,
                    lambda frac, i=i: m.set_value(i, frac * 100),
                    True,
                )
            elif i == 1:
                self.text(x + 18, 491, "Tốc độ", 14, GRAY)
                for j, word in enumerate(["Nhẹ", "Vừa", "Mạnh"]):
                    left = x + 17 + 69 * j
                    sel = m.level[1] == j + 1 and active
                    self.box(left, 504, 65, 30, TEAL if sel else "#F0F4F5", 9)
                    self.text(left + 32, 519, word, 13, WHITE if sel else GRAY, 600, "c")
                    self.hit(
                        left, 502, 65, 34, "Quạt " + word.lower(), lambda j=j: m.set_value(1, j + 1)
                    )
            elif i == 3:
                self.text(x + 18, 491, "Nhiệt độ đặt", 14, GRAY)
                for offset, delta in [(18, -1), (w - 56, 1)]:
                    self.box(x + offset, 502, 38, 33, "#E9F1FD", 9)
                    self.icon("plus" if delta == 1 else "minus", x + offset + 19, 518, "#3169B1", 19)
                    self.hit(
                        x + offset,
                        501,
                        38,
                        36,
                        ("Tăng" if delta == 1 else "Giảm") + " nhiệt độ",
                        lambda d=delta: m.set_value(3, m.level[3] + d),
                    )
                self.text(x + w / 2, 518, f"{m.level[3]} °C", 19, DARK, 700, "c")

    def chart(self):
        self.card(36, 566, 1248, 283)
        self.text(60, 599, "Điện năng tiêu thụ", 21, DARK, 700)
        self.text(
            61,
            629,
            "Ước tính theo thời gian hoạt động" + ("  ·  Có dữ liệu mẫu" if self.m.sample else ""),
            13,
            GRAY,
        )
        self.box(538, 585, 313, 38, "#EFF3F4", 12)
        for i, (num, label) in enumerate([(1, "Hôm nay"), (7, "7 ngày"), (30, "30 ngày")]):
            x = 542 + 102 * i
            enabled = self.period == num
            if enabled:
                self.box(x, 589, 101, 30, WHITE, 9, "#E0E9E7")
            self.text(x + 50, 603, label, 14, TEAL if enabled else GRAY, 700 if enabled else 500, "c")
            self.hit(x, 587, 101, 35, label, lambda n=num: self.set_period(n))
        series = self.m.series(self.period)
        sums = [sum(col) for col in zip(*(v for _, v in series))]
        # Chọn trục tung có mốc tròn theo kWh.
        peak = max(sum(v) for _, v in series)
        base = 10 ** math.floor(math.log10(max(0.001, peak) / 4))
        step = next(v * base for v in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10, 12) if v * base >= peak / 4)
        max_y = 4 * step
        dec = next((d for d in range(7) if abs(round(step, d) - step) < 1e-10), 6)
        self.text(61, 657, "kWh", 12, GRAY, 600)
        for j in range(5):
            yy = 799 - 33 * j
            self.line(124, yy, 853, yy, LINE, 1)
            self.text(112, yy, fmt(step * j, dec) if j else "0", 12, GRAY, 500, "r")
        gap = 729 / len(series)
        bar = min(gap * 0.62, 47)
        for i, (key, values) in enumerate(series):
            x = 124 + gap * (i + 0.5)
            y = 799
            if self.selected == i:
                self.box(x - gap * 0.46, 661, gap * 0.92, 141, "#EEF5F7", 5)
            total = sum(values)
            if total:
                path = QPainterPath()
                height = 132 * total / max_y
                path.addRoundedRect(
                    QRectF(x - bar / 2, 799 - height, bar, height + 4), min(bar / 3, 4), min(bar / 3, 4)
                )
                self.p.save()
                self.p.setClipPath(path)
                for j in [3, 1, 2, 0, 4]:
                    h = 132 * values[j] / max_y
                    if h > 0:
                        self.box(x - bar / 2, y - h, bar, h + 0.15, COLS[j])
                    y -= h
                self.p.restore()
            if self.period == 7 or i % (3 if self.period == 1 else 5) == 0 or i == len(series) - 1:
                self.text(x, 820, key, 12, GRAY, 500, "c")
            self.bars.append((QRectF(x - gap / 2, 658, gap, 177), key, values))
        if not peak:
            self.text(489, 729, "Chưa có điện năng tiêu thụ", 16, GRAY, 500, "c")
        self.line(878, 589, 878, 826, LINE, 1)
        self.text(906, 598, "Tổng điện năng", 15, GRAY, 600)
        self.text(1256, 599, energy(sum(sums)), 23, DARK, 700, "r")
        for row, i in enumerate([3, 2, 1, 0, 4]):
            y = 642 + 33 * row
            self.circ(912, y, 5.5, COLS[i])
            self.text(929, y, NAMES[i], 14, DARK, 600)
            self.box(1026, y - 3, 115, 6, "#EEF2F3", 3)
            if sums[i] > 0:
                self.box(1026, y - 3, max(2, 115 * sums[i] / max(sums)), 6, COLS[i], 3)
            self.text(1257, y, energy(sums[i]), 14, DARK, 600, "r")
        self.line(905, 793, 1257, 793, LINE, 1)
        self.icon("bolt", 914, 817, TEAL, 18)
        self.text(930, 817, "Công suất hiện tại", 14, TEAL, 600)
        self.text(1257, 817, fmt(sum(self.m.watts()), 1) + " W", 16, TEAL, 700, "r")
        self.text(
            38,
            867,
            self.m.problem
            or "Mô phỏng thiết bị và nhiệt độ phòng. Chỉnh công suất hoặc xóa dữ liệu mẫu trong Cài đặt.",
            12,
            GRAY,
        )
        self.text(
            1282,
            867,
            (
                "Thời tiết từ Open-Meteo"
                if self.weather["time"]
                else "Thời tiết minh họa, chưa có dữ liệu trực tiếp"
            ),
            12,
            GRAY,
            500,
            "r",
        )

    def set_period(self, n):
        self.period = n
        self.selected = -1
        self.update()

    def point(self, e):
        return QPointF((e.position().x() - self.ox) / self.z, (e.position().y() - self.oy) / self.z)

    @staticmethod
    def value(r, pt):
        return min(1, max(0, (pt.x() - r.left() - 7) / (r.width() - 14)))

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        pt = self.point(e)
        self.keyfocus = -1
        for r, name, fn, slide in self.hits:
            if not r.contains(pt):
                continue
            if slide:
                self.drag = (r, fn)
                fn(self.value(r, pt))
            else:
                fn()
            self.update()
            return

    def mouseMoveEvent(self, e):
        pt = self.point(e)
        if self.drag:
            r, fn = self.drag
            fn(self.value(r, pt))
            self.update()
            return
        self.hover = next((name for r, name, *rest in self.hits if r.contains(pt)), "")
        self.setCursor(Qt.PointingHandCursor if self.hover else Qt.ArrowCursor)
        previous = self.selected
        self.selected = -1
        for i, (r, key, values) in enumerate(self.bars):
            if r.contains(pt):
                self.selected = i
                if previous != i:
                    s = (
                        key
                        + "   ·   "
                        + energy(sum(values))
                        + "\n"
                        + "\n".join(f"{n}   {energy(v)}" for n, v in zip(NAMES, values))
                    )
                    QToolTip.showText(e.globalPosition().toPoint(), s, self)
                break
        if self.selected == -1:
            if previous != -1:
                QToolTip.hideText()
            if self.hover in ("Cài đặt", "Đổi thành phố", "Cập nhật thời tiết", "Tắt tất cả"):
                info = "Tắt thiết bị và dừng rèm tại chỗ" if self.hover == "Tắt tất cả" else self.hover
                QToolTip.showText(e.globalPosition().toPoint(), info, self)
            elif self.hover not in ("Cài đặt", "Đổi thành phố", "Cập nhật thời tiết", "Tắt tất cả"):
                QToolTip.hideText()
        self.update()

    def mouseReleaseEvent(self, e):
        self.drag = None
        self.m.save()
        self.update()

    def leaveEvent(self, e):
        self.hover = ""
        self.selected = -1
        self.update()

    def focusNextPrevChild(self, forward):
        if not self.hits:
            return False
        self.keyfocus = (self.keyfocus + (1 if forward else -1)) % len(self.hits)
        self.update()
        return True

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.keyfocus = -1
        elif 0 <= self.keyfocus < len(self.hits):
            r, name, action, slide = self.hits[self.keyfocus]
            if slide and e.key() in (Qt.Key_Left, Qt.Key_Right):
                i = {"Độ sáng": 0, "Âm lượng": 2, "Độ mở": 4}[name]
                value = self.m.target if i == 4 else self.m.level[i]
                self.m.set_value(i, value + (5 if e.key() == Qt.Key_Right else -5))
            elif not slide and e.key() in (Qt.Key_Return, Qt.Key_Space, Qt.Key_Enter):
                action()
        self.update()

    def popup(self, x, y, items, fn):
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu{padding:6px;background:white;color:#182F37;border:1px solid #CEE0DE;}QMenu::item{padding:8px 20px;}QMenu::item:selected{background:#E0F5EE;color:#087B67;}"
        )
        for item in items:
            menu.addAction(item)
        chosen = menu.exec(
            self.mapToGlobal(QPointF(x * self.z + self.ox, y * self.z + self.oy).toPoint())
        )
        if chosen:
            fn(chosen.text())
        menu.deleteLater()

    def cities(self):
        self.popup(760, 128, TOWNS, self.set_city)

    def set_city(self, city):
        self.m.city = city
        self.refresh()
        self.m.save()

    def scenes(self):
        self.popup(945, 368, ["Buổi sáng", "Xem phim", "Đi ngủ"], self.scene)

    def scene(self, name):
        self.m.scene(name)
        self.m.save()
        self.update()

    def settings(self):
        d = QDialog(self)
        d.setWindowTitle("Cài đặt phòng")
        d.setMinimumWidth(435)
        d.setStyleSheet("""QDialog{background:#FAFCFB;color:#182F37;}
        QLabel,QCheckBox{color:#243C45;font-size:14px;}
        QSpinBox,QComboBox,QPushButton{color:#183E38;background:#FFFFFF;border:1px solid #CBDBD7;border-radius:6px;padding:6px;}
        QPushButton:hover{background:#E2F3EC;}""")
        form = QFormLayout(d)
        form.setContentsMargins(23, 18, 23, 18)
        form.setSpacing(12)
        title = QLabel("Công suất định mức")
        title.setStyleSheet("font-size:19px;font-weight:bold;")
        form.addRow(title)
        fields = []
        for name, w in zip(NAMES, self.m.rated):
            sb = QSpinBox()
            sb.setRange(1, 20000)
            sb.setSuffix(" W")
            sb.setValue(w)
            form.addRow(name if name != "Rèm cửa" else "Mô-tơ rèm", sb)
            fields.append(sb)
        city = QComboBox()
        city.addItems(list(TOWNS))
        city.setCurrentText(self.m.city)
        form.addRow("Dự báo thời tiết", city)
        offline = QCheckBox("Dùng ngoại tuyến (không tải dự báo mới)")
        offline.setChecked(self.offline)
        form.addRow(offline)
        explanation = QLabel(
            "Nhiệt độ và thiết bị đang chạy mô phỏng. Điện năng ước tính theo mức công suất và thời gian chạy ứng dụng. Thay đổi công suất chỉ áp dụng từ lúc lưu."
        )
        explanation.setWordWrap(True)
        form.addRow(explanation)
        source = QLabel(
            '<a href="https://open-meteo.com/">Open-Meteo</a>  ·  <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>'
        )
        source.setOpenExternalLinks(True)
        form.addRow(source)
        clear = QCheckBox("Xóa toàn bộ lịch sử điện, kể cả dữ liệu mẫu")
        form.addRow(clear)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Save).setText("Lưu")
        buttons.button(QDialogButtonBox.Cancel).setText("Hủy")
        buttons.accepted.connect(d.accept)
        buttons.rejected.connect(d.reject)
        form.addRow(buttons)
        if d.exec():
            self.m.advance()
            if (
                clear.isChecked()
                and QMessageBox.question(
                    self,
                    "Xóa lịch sử",
                    "Đặt lại điện năng về 0 kWh? Thao tác này không thể hoàn tác.",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                == QMessageBox.Yes
            ):
                self.m.advance()
                self.m.hist.clear()
                self.m.sample = False
            self.m.rated = [f.value() for f in fields]
            if self.m.city != city.currentText() or self.offline != offline.isChecked():
                self.offline = self.m.offline = offline.isChecked()
                self.busy = False
                self.set_city(city.currentText())
            self.m.save()
            self.update()
        d.deleteLater()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setFont(QFont(FONT, 10))
    app.setStyleSheet(
        "QToolTip{padding:6px 10px;background:#193A39;color:white;border:0px;font-size:13px;}"
    )
    try:
        DATA.parent.mkdir(parents=True, exist_ok=True)
        lock = QLockFile(str(DATA.with_suffix(".lock")))
        if not lock.tryLock(100):
            if lock.error() == QLockFile.LockFailedError:
                QMessageBox.information(
                    None, "Nhà thông minh", "Ứng dụng đang mở. Hãy kiểm tra thanh tác vụ."
                )
                return 0
    except OSError:
        pass
    m = Room()
    w = Dashboard(m, m.offline or "--offline" in sys.argv)
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
