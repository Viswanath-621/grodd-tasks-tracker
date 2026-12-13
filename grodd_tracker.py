import sys
import os
import random
import calendar
from datetime import datetime, date
import pyodbc

from PyQt6.QtCore import (
    Qt, QTimer, QPropertyAnimation, QPoint, QEasingCurve, QByteArray, QDate
)
from PyQt6.QtGui import QFont, QColor, QAction, QIcon, QPixmap, QPainter
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtSvgWidgets import QSvgWidget
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
    QPushButton, QLabel, QStackedWidget, QTableWidget, QTableWidgetItem,
    QHeaderView, QLineEdit, QComboBox, QRadioButton, QButtonGroup,
    QFrame, QCheckBox, QGraphicsDropShadowEffect, QMessageBox, QSystemTrayIcon, QMenu
)

# =====================================================================
# 0. SQL SERVER CONFIGURATION (Update SERVER name if using SQLEXPRESS)
# =====================================================================
SQL_CONFIG = {
    "server": "USHYDVISBODAPA1\\MSSQLSERVER01",          # e.g., "localhost" or "localhost\\SQLEXPRESS" or "DESKTOP-XXXX"
    "database": "GroddTasksDB",
    "use_windows_auth": True,       # Set False if using SQL Server Authentication (sa / user)
    "username": "sa",               # Used only if use_windows_auth = False
    "password": "YourPassword123"   # Used only if use_windows_auth = False
}


class DatabaseManager:
    def __init__(self, config):
        self.config = config
        self.driver = self._detect_odbc_driver()

    def _detect_odbc_driver(self):
        installed = [d for d in pyodbc.drivers() if "SQL Server" in d]
        for preferred in ["ODBC Driver 18 for SQL Server", "ODBC Driver 17 for SQL Server", "SQL Server"]:
            if preferred in installed:
                return preferred
        return installed[0] if installed else "ODBC Driver 17 for SQL Server"

    def get_connection(self):
        if self.config["use_windows_auth"]:
            conn_str = (
                f"DRIVER={{{self.driver}}};"
                f"SERVER={self.config['server']};"
                f"DATABASE={self.config['database']};"
                f"Trusted_Connection=yes;"
                f"TrustServerCertificate=yes;"
            )
        else:
            conn_str = (
                f"DRIVER={{{self.driver}}};"
                f"SERVER={self.config['server']};"
                f"DATABASE={self.config['database']};"
                f"UID={self.config['username']};"
                f"PWD={self.config['password']};"
                f"TrustServerCertificate=yes;"
            )
        return pyodbc.connect(conn_str)

    def get_avatar_theme(self):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT SettingValue FROM dbo.AppSettings WHERE SettingKey = 'AvatarTheme'")
            row = cur.fetchone()
            return row[0] if row else "🎲 Random Mix (Dynamic)"

    def set_avatar_theme(self, theme_name):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                MERGE dbo.AppSettings AS target
                USING (SELECT 'AvatarTheme' AS k, ? AS v) AS src
                ON target.SettingKey = src.k
                WHEN MATCHED THEN UPDATE SET SettingValue = src.v
                WHEN NOT MATCHED THEN INSERT (SettingKey, SettingValue) VALUES (src.k, src.v);
            """, (theme_name,))
            conn.commit()

    def get_tasks_by_date(self, date_str):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT TaskID, CONVERT(VARCHAR(10), TaskDate, 23), TaskTime, Title, IsDone, OverrideStrike, IsAlerted
                FROM dbo.Tasks
                WHERE TaskDate = ?
                ORDER BY TaskTime ASC, TaskID ASC
            """, (date_str,))
            return [
                {
                    "id": r[0],
                    "date": r[1],
                    "time": r[2],
                    "title": r[3],
                    "done": bool(r[4]),
                    "override_strike": bool(r[5]),
                    "alerted": bool(r[6]),
                }
                for r in cur.fetchall()
            ]

    def get_month_task_counts(self, year, month):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT CONVERT(VARCHAR(10), TaskDate, 23), COUNT(*)
                FROM dbo.Tasks
                WHERE YEAR(TaskDate) = ? AND MONTH(TaskDate) = ?
                GROUP BY TaskDate
            """, (year, month))
            return {r[0]: r[1] for r in cur.fetchall()}

    def add_task(self, date_str, time_str, title):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO dbo.Tasks (TaskDate, TaskTime, Title, IsDone, OverrideStrike, IsAlerted)
                VALUES (?, ?, ?, 0, 0, 0)
            """, (date_str, time_str, title))
            conn.commit()

    def delete_task(self, task_id):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM dbo.Tasks WHERE TaskID = ?", (task_id,))
            conn.commit()

    def update_done(self, task_id, is_done):
        with self.get_connection() as conn:
            cur = conn.cursor()
            if is_done:
                cur.execute("UPDATE dbo.Tasks SET IsDone = 1, OverrideStrike = 0 WHERE TaskID = ?", (task_id,))
            else:
                cur.execute("UPDATE dbo.Tasks SET IsDone = 0 WHERE TaskID = ?", (task_id,))
            conn.commit()

    def remove_strike(self, task_id):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("UPDATE dbo.Tasks SET IsDone = 0, OverrideStrike = 1 WHERE TaskID = ?", (task_id,))
            conn.commit()

    def mark_alerted(self, task_id):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("UPDATE dbo.Tasks SET IsAlerted = 1 WHERE TaskID = ?", (task_id,))
            conn.commit()

    def carry_to_tomorrow(self, task_id, tmw_date_str):
        with self.get_connection() as conn:
            cur = conn.cursor()
            cur.execute("SELECT TaskTime, Title FROM dbo.Tasks WHERE TaskID = ?", (task_id,))
            row = cur.fetchone()
            if not row:
                return False
            t_time, t_title = row[0], row[1]

            cur.execute("""
                SELECT COUNT(*) FROM dbo.Tasks
                WHERE TaskDate = ? AND TaskTime = ? AND Title = ?
            """, (tmw_date_str, t_time, t_title))
            if cur.fetchone()[0] > 0:
                return False

            cur.execute("""
                INSERT INTO dbo.Tasks (TaskDate, TaskTime, Title, IsDone, OverrideStrike, IsAlerted)
                VALUES (?, ?, ?, 0, 0, 0)
            """, (tmw_date_str, t_time, t_title))
            conn.commit()
            return True


# =====================================================================
# 1. DYNAMIC SVG AVATAR GENERATOR & APP ICON RENDERER
# =====================================================================
AVATAR_THEMES = {
    "🎲 Random Mix (Dynamic)": None,
    "Neon Green": {"light": "#9ADB2E", "dark": "#86BC25", "eye": "#86EB22", "glow": "#00A3E0"},
    "Cyber Blue": {"light": "#38BDF8", "dark": "#0284C7", "eye": "#7DD3FC", "glow": "#38BDF8"},
    "Crimson Red": {"light": "#F87171", "dark": "#DC2626", "eye": "#FCA5A5", "glow": "#EF4444"},
    "Solar Yellow": {"light": "#FDE047", "dark": "#EAB308", "eye": "#FEF08A", "glow": "#FACC15"},
    "Royal Purple": {"light": "#C084FC", "dark": "#7E22CE", "eye": "#E9D5FF", "glow": "#A855F7"},
    "Blaze Orange": {"light": "#FB923C", "dark": "#EA580C", "eye": "#FED7AA", "glow": "#F97316"},
    "Electric Pink": {"light": "#F472B6", "dark": "#DB2777", "eye": "#FBCFE8", "glow": "#EC4899"},
    "Aqua Teal": {"light": "#2DD4BF", "dark": "#0D9488", "eye": "#99F6E4", "glow": "#14B8A6"},
}

SOLID_THEME_KEYS = [k for k, v in AVATAR_THEMES.items() if v is not None]

def pick_next_theme(current_theme=None):
    choices = [k for k in SOLID_THEME_KEYS if k != current_theme]
    return random.choice(choices) if choices else SOLID_THEME_KEYS[0]

def generate_robot_svg(theme_name="Neon Green", expression="happy", walk_step=0):
    if theme_name not in AVATAR_THEMES or AVATAR_THEMES[theme_name] is None:
        theme_name = SOLID_THEME_KEYS[0]
    t = AVATAR_THEMES[theme_name]

    if expression == "alert":
        mouth_d = "M 185 188 Q 200 202 215 188"
        lid_offset = "-32"
    elif expression == "blink":
        mouth_d = "M 182 185 Q 200 198 218 185"
        lid_offset = "-14"
    else:
        mouth_d = "M 182 185 Q 200 198 218 185"
        lid_offset = "-26"

    body_y = -4 if walk_step % 2 == 1 else 0
    left_leg_y = -12 if walk_step == 1 else 0
    right_leg_y = -12 if walk_step == 2 else 0
    left_arm_rot = 35 if walk_step == 1 else 25
    right_arm_rot = -35 if walk_step == 2 else -25

    return f"""
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 40 400 355" width="100%" height="100%">
      <defs>
        <linearGradient id="aa-body" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stop-color="{t['light']}"/><stop offset="100%" stop-color="{t['dark']}"/>
        </linearGradient>
        <linearGradient id="aa-white" x1="0%" y1="0%" x2="0%" y2="100%">
          <stop offset="0%" stop-color="#FFFFFF"/><stop offset="100%" stop-color="#F0F0F0"/>
        </linearGradient>
      </defs>

      <ellipse cx="200" cy="365" rx="75" ry="12" fill="#000000" opacity="0.35"/>

      <g transform="translate(0, {body_y})">
        <g>
          <rect x="195" y="105" width="10" height="15" rx="3" fill="#334155"/>
          <rect x="198" y="70" width="4" height="40" fill="#334155"/>
          <circle cx="200" cy="65" r="9" fill="{t['dark']}"/>
          <circle cx="200" cy="65" r="5" fill="{t['eye']}"/>
        </g>

        <g transform="translate(0, {left_leg_y})">
          <rect x="145" y="295" width="28" height="55" rx="14" fill="#334155" stroke="#94A3B8" stroke-width="2.5"/>
          <rect x="152" y="315" width="14" height="6" rx="3" fill="{t['eye']}"/>
          <ellipse cx="159" cy="348" rx="18" ry="11" fill="#1E293B" stroke="#94A3B8" stroke-width="2.5"/>
        </g>
        <g transform="translate(0, {right_leg_y})">
          <rect x="227" y="295" width="28" height="55" rx="14" fill="#334155" stroke="#94A3B8" stroke-width="2.5"/>
          <rect x="234" y="315" width="14" height="6" rx="3" fill="{t['eye']}"/>
          <ellipse cx="241" cy="348" rx="18" ry="11" fill="#1E293B" stroke="#94A3B8" stroke-width="2.5"/>
        </g>

        <g transform="translate(110,245)">
          <rect x="-12" y="0" width="24" height="50" rx="12" fill="url(#aa-body)" transform="rotate({left_arm_rot})"/>
          <circle cx="-5" cy="45" r="10" fill="#334155" stroke="#94A3B8" stroke-width="2"/>
        </g>
        <g transform="translate(290,245)">
          <rect x="-12" y="0" width="24" height="50" rx="12" fill="url(#aa-body)" transform="rotate({right_arm_rot})"/>
          <circle cx="5" cy="45" r="10" fill="#334155" stroke="#94A3B8" stroke-width="2"/>
        </g>

        <g>
          <rect x="135" y="215" width="130" height="95" rx="45" fill="url(#aa-body)"/>
          <rect x="150" y="230" width="100" height="65" rx="30" fill="url(#aa-white)"/>
          <path d="M 175 262 L 192 262 L 197 250 L 203 274 L 208 262 L 225 262"
                fill="none" stroke="{t['dark']}" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
        </g>

        <g>
          <rect x="110" y="100" width="180" height="135" rx="60" fill="url(#aa-body)"/>
          <rect x="125" y="115" width="150" height="100" rx="45" fill="#1E293B"/>
          <g>
            <g transform="translate(165,160)">
              <circle r="22" fill="{t['glow']}" opacity="0.3"/>
              <circle r="18" fill="{t['eye']}"/>
              <circle cx="-5" cy="-5" r="5" fill="#fff"/><circle cx="5" cy="5" r="2" fill="#fff"/>
              <rect x="-24" y="{lid_offset}" width="48" height="28" rx="6" fill="#1E293B"/>
            </g>
            <g transform="translate(235,160)">
              <circle r="22" fill="{t['glow']}" opacity="0.3"/>
              <circle r="18" fill="{t['eye']}"/>
              <circle cx="-5" cy="-5" r="5" fill="#fff"/><circle cx="5" cy="5" r="2" fill="#fff"/>
              <rect x="-24" y="{lid_offset}" width="48" height="28" rx="6" fill="#1E293B"/>
            </g>
          </g>
          <path d="{mouth_d}" fill="none" stroke="#FFFFFF" stroke-width="3.5" stroke-linecap="round"/>
          <circle cx="143" cy="182" r="5" fill="#DA291C" opacity="0.35"/>
          <circle cx="257" cy="182" r="5" fill="#DA291C" opacity="0.35"/>
        </g>
      </g>
    </svg>
    """

def build_app_icon():
    """Renders the GRODD robot SVG directly into a crisp QIcon for the taskbar & system tray."""
    svg_bytes = generate_robot_svg("Neon Green", "happy", 0).encode("utf-8")
    renderer = QSvgRenderer(QByteArray(svg_bytes))
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


# =====================================================================
# 2. TOP-RIGHT ALWAYS-ON-TOP SLIDING ALERT OVERLAY
# =====================================================================
class GroddOverlayAlert(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(430, 165)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(4)

        self.card = QFrame()
        self.card.setStyleSheet("""
            QFrame {
                background-color: #FFFFFF;
                border-radius: 14px;
                border: 2px solid #CBD5E1;
            }
        """)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(18)
        shadow.setColor(QColor(0, 0, 0, 80))
        shadow.setOffset(0, 4)
        self.card.setGraphicsEffect(shadow)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(16, 12, 16, 12)

        self.time_badge = QLabel("09:00")
        self.time_badge.setStyleSheet("""
            background-color: #1E293B; color: #38BDF8; font-weight: bold;
            font-size: 11px; padding: 3px 8px; border-radius: 6px;
        """)
        self.time_badge.setFixedWidth(75)

        self.task_label = QLabel("Office WFH Login")
        self.task_label.setWordWrap(True)
        self.task_label.setStyleSheet("color: #0F172A; font-size: 14px; font-weight: bold; border: none;")

        self.sub_label = QLabel("GRODD Reminder")
        self.sub_label.setStyleSheet("color: #64748B; font-size: 11px; border: none;")

        card_layout.addWidget(self.time_badge)
        card_layout.addWidget(self.task_label)
        card_layout.addWidget(self.sub_label)

        self.avatar_svg = QSvgWidget()
        self.avatar_svg.setFixedSize(130, 145)

        layout.addWidget(self.card)
        layout.addWidget(self.avatar_svg)

        self.walk_step = 0
        self.active_theme = "Neon Green"
        self.last_random_theme = None
        self.walk_timer = QTimer(self)
        self.walk_timer.timeout.connect(self._animate_walk)

    def _animate_walk(self):
        self.walk_step = (self.walk_step + 1) % 3
        svg_bytes = generate_robot_svg(self.active_theme, "alert", self.walk_step).encode("utf-8")
        self.avatar_svg.load(QByteArray(svg_bytes))

    def trigger_alert(self, task_name, time_str, theme_selection):
        if theme_selection == "🎲 Random Mix (Dynamic)":
            self.active_theme = pick_next_theme(self.last_random_theme)
            self.last_random_theme = self.active_theme
        else:
            self.active_theme = theme_selection

        self.task_label.setText(task_name)
        self.time_badge.setText(time_str)
        self.walk_step = 1
        self._animate_walk()

        screen = QApplication.primaryScreen().availableGeometry()
        start_x = screen.width() + 20
        end_x = screen.width() - self.width() - 20
        y_pos = 30

        self.move(start_x, y_pos)
        self.show()
        self.walk_timer.start(140)

        self.anim_in = QPropertyAnimation(self, b"pos")
        self.anim_in.setDuration(600)
        self.anim_in.setStartValue(QPoint(start_x, y_pos))
        self.anim_in.setEndValue(QPoint(end_x, y_pos))
        self.anim_in.setEasingCurve(QEasingCurve.Type.OutBack)
        self.anim_in.finished.connect(self._on_arrived)
        self.anim_in.start()

    def _on_arrived(self):
        self.walk_timer.stop()
        svg_bytes = generate_robot_svg(self.active_theme, "alert", 0).encode("utf-8")
        self.avatar_svg.load(QByteArray(svg_bytes))
        QTimer.singleShot(3000, self._slide_out)

    def _slide_out(self):
        screen = QApplication.primaryScreen().availableGeometry()
        end_x = screen.width() + 20
        y_pos = 30

        self.walk_timer.start(140)
        self.anim_out = QPropertyAnimation(self, b"pos")
        self.anim_out.setDuration(500)
        self.anim_out.setStartValue(self.pos())
        self.anim_out.setEndValue(QPoint(end_x, y_pos))
        self.anim_out.setEasingCurve(QEasingCurve.Type.InBack)
        self.anim_out.finished.connect(self._finish_hide)
        self.anim_out.start()

    def _finish_hide(self):
        self.walk_timer.stop()
        self.hide()


# =====================================================================
# 3. MAIN DESKTOP APPLICATION ("GRODD Tasks Tracker")
#    With In-Memory Cache (Zero SQL Polling Per Second!)
# =====================================================================
class GroddTasksTracker(QMainWindow):
    def __init__(self, db: DatabaseManager, app_icon: QIcon):
        super().__init__()
        self.db = db
        self.app_icon = app_icon
        self.setWindowTitle("GRODD Tasks Tracker")
        self.setWindowIcon(self.app_icon)
        self.resize(1040, 660)

        self.selected_theme = self.db.get_avatar_theme()
        self.studio_display_theme = pick_next_theme() if self.selected_theme == "🎲 Random Mix (Dynamic)" else self.selected_theme
        self.overlay = GroddOverlayAlert()
        self.selected_history_date = date.today().strftime("%Y-%m-%d")
        self.last_checked_minute = ""

        # RAM Cache for Today's Tasks -> 0 SQL queries per second during normal idle!
        self.cached_date_str = date.today().strftime("%Y-%m-%d")
        self.today_tasks_cache = []

        self._setup_ui()
        self._setup_system_tray()
        self._sync_today_cache_from_db()
        self._refresh_today_table()
        self._refresh_plan_preview()
        self._build_calendar_grid()
        self._refresh_day_detail_table()

        # 1-second lightweight RAM check (0% CPU, 0 SQL queries unless an alert actually triggers)
        self.scheduler_timer = QTimer(self)
        self.scheduler_timer.timeout.connect(self._cron_tick)
        self.scheduler_timer.start(1000)

        self.blink_state = False
        self.idle_timer = QTimer(self)
        self.idle_timer.timeout.connect(self._animate_idle_avatar)
        self.idle_timer.start(2200)

    def _sync_today_cache_from_db(self):
        """Refreshes the in-memory task list from SQL Server ONLY when data changes or date rolls over."""
        self.cached_date_str = date.today().strftime("%Y-%m-%d")
        self.today_tasks_cache = self.db.get_tasks_by_date(self.cached_date_str)

    def _setup_system_tray(self):
        self.tray_icon = QSystemTrayIcon(self)
        self.tray_icon.setIcon(self.app_icon)
        self.tray_icon.setToolTip("GRODD Tasks Tracker (Active)")

        tray_menu = QMenu()
        open_action = QAction("Open GRODD Tasks Tracker", self)
        open_action.triggered.connect(self.showNormal)
        quit_action = QAction("Exit Completely", self)
        quit_action.triggered.connect(QApplication.instance().quit)

        tray_menu.addAction(open_action)
        tray_menu.addSeparator()
        tray_menu.addAction(quit_action)
        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.activated.connect(
            lambda reason: self.showNormal() if reason == QSystemTrayIcon.ActivationReason.DoubleClick else None
        )
        self.tray_icon.show()

    def closeEvent(self, event):
        event.ignore()
        self.hide()
        self.tray_icon.showMessage(
            "GRODD Tasks Tracker",
            "Running quietly in the background to alert you on time!",
            QSystemTrayIcon.MessageIcon.Information,
            2000
        )

    def _setup_ui(self):
        self.setStyleSheet("""
            QMainWindow { background-color: #0F172A; }
            QLabel { color: #F8FAFC; }
            QPushButton#NavBtn {
                background-color: transparent; color: #94A3B8; text-align: left;
                padding: 14px 20px; font-size: 14px; font-weight: bold; border: none; border-radius: 8px;
            }
            QPushButton#NavBtn:hover { background-color: #1E293B; color: #FFFFFF; }
            QPushButton#NavBtn:checked { background-color: #2563EB; color: #FFFFFF; }
            QPushButton#PrimaryBtn {
                background-color: #2563EB; color: white; font-weight: bold;
                padding: 10px 18px; border-radius: 8px; font-size: 13px;
            }
            QPushButton#PrimaryBtn:hover { background-color: #1D4ED8; }
            QLineEdit {
                background-color: #1E293B; color: #F8FAFC; border: 1px solid #475569;
                padding: 9px 12px; border-radius: 6px; font-size: 13px;
            }
            QComboBox {
                background-color: #1E293B; color: #F8FAFC; border: 1px solid #475569;
                padding: 8px 12px; border-radius: 6px; font-size: 13px; font-weight: bold;
            }
            QComboBox::drop-down { border-left: 1px solid #475569; width: 24px; }
            QComboBox QAbstractItemView {
                background-color: #1E293B; color: #F8FAFC; selection-background-color: #2563EB;
            }
            QTableWidget {
                background-color: #1E293B; color: #F8FAFC; gridline-color: #334155;
                border: 1px solid #334155; border-radius: 8px; font-size: 13px;
            }
            QHeaderView::section {
                background-color: #0F172A; color: #94A3B8; padding: 8px;
                border: none; font-weight: bold;
            }
        """)

        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # --- LEFT SIDEBAR ---
        sidebar = QFrame()
        sidebar.setFixedWidth(230)
        sidebar.setStyleSheet("background-color: #0B1120; border-right: 1px solid #1E293B;")
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(16, 24, 16, 24)
        side_layout.setSpacing(10)

        brand = QLabel("⚡ GRODD\nTasks Tracker")
        brand.setStyleSheet("font-size: 20px; font-weight: 900; color: #38BDF8; margin-bottom: 6px;")
        side_layout.addWidget(brand)

        db_badge = QLabel("🟢 SQL Server + RAM Cache")
        db_badge.setStyleSheet("color: #34D399; font-size: 11px; font-weight: bold; margin-bottom: 14px;")
        side_layout.addWidget(db_badge)

        self.nav_group = QButtonGroup(self)
        self.btn_schedule = self._create_nav_btn("📅  Today's Schedule", 0, True)
        self.btn_plan = self._create_nav_btn("➕  Plan / Add Tasks", 1, False)
        self.btn_avatar = self._create_nav_btn("🤖  Avatar Studio", 2, False)
        self.btn_history = self._create_nav_btn("📜  Daily History", 3, False)

        for btn in [self.btn_schedule, self.btn_plan, self.btn_avatar, self.btn_history]:
            side_layout.addWidget(btn)

        side_layout.addStretch()

        test_btn = QPushButton("🔔 Test Top-Right Alert")
        test_btn.setStyleSheet("""
            background-color: #10B981; color: #064E3B; font-weight: bold;
            padding: 12px; border-radius: 8px; font-size: 13px;
        """)
        test_btn.clicked.connect(lambda: self.overlay.trigger_alert(
            "Call with QA for signoff and raise ICMs", "12:00", self.selected_theme
        ))
        side_layout.addWidget(test_btn)

        # --- RIGHT CONTENT STACK ---
        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_schedule_page())
        self.pages.addWidget(self._build_plan_page())
        self.pages.addWidget(self._build_avatar_page())
        self.pages.addWidget(self._build_history_page())

        main_layout.addWidget(sidebar)
        main_layout.addWidget(self.pages)

    def _create_nav_btn(self, text, index, checked):
        btn = QPushButton(text)
        btn.setObjectName("NavBtn")
        btn.setCheckable(True)
        btn.setChecked(checked)
        btn.clicked.connect(lambda: self._switch_page(index))
        self.nav_group.addButton(btn)
        return btn

    def _switch_page(self, index):
        self.pages.setCurrentIndex(index)
        if index == 0:
            self._refresh_today_table()
        elif index == 1:
            self._refresh_plan_preview()
        elif index == 3:
            self._build_calendar_grid()
            self._refresh_day_detail_table()

    # -----------------------------------------------------------------
    # TAB 1: TODAY'S SCHEDULE (Reads directly from RAM Cache)
    # -----------------------------------------------------------------
    def _build_schedule_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 28, 28, 28)

        top_bar = QHBoxLayout()
        header = QLabel("Today's Active Schedule")
        header.setStyleSheet("font-size: 22px; font-weight: bold;")

        self.schedule_toast = QLabel("")
        self.schedule_toast.setStyleSheet("color: #34D399; font-weight: bold; font-size: 13px;")
        top_bar.addWidget(header)
        top_bar.addStretch()
        top_bar.addWidget(self.schedule_toast)

        sub = QLabel("Tasks automatically strike off when their time arrives or when marked done. Use 'Unstrike' or 'Carry to Tmw' if needed.")
        sub.setStyleSheet("color: #94A3B8; margin-bottom: 12px;")

        self.today_table = QTableWidget(0, 4)
        self.today_table.setHorizontalHeaderLabels(["Time", "Task Description", "Done", "Strike / Carry Over"])
        self.today_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.today_table.setColumnWidth(0, 110)
        self.today_table.setColumnWidth(2, 70)
        self.today_table.setColumnWidth(3, 210)
        self.today_table.verticalHeader().setVisible(False)

        layout.addLayout(top_bar)
        layout.addWidget(sub)
        layout.addWidget(self.today_table)
        return page

    def _refresh_today_table(self):
        now_str = datetime.now().strftime("%H:%M")
        today_tasks = self.today_tasks_cache

        self.today_table.setRowCount(len(today_tasks))
        for row, task in enumerate(today_tasks):
            is_passed_or_now = task["time"] <= now_str
            should_strike = (task["done"] or is_passed_or_now) and not task["override_strike"]

            time_lbl = QLabel(task["time"])
            time_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if should_strike:
                time_lbl.setStyleSheet("background-color: #334155; color: #94A3B8; font-weight: bold; border-radius: 6px; margin: 4px;")
            else:
                time_lbl.setStyleSheet("background-color: #0284C7; color: #FFFFFF; font-weight: bold; border-radius: 6px; margin: 4px;")
            self.today_table.setCellWidget(row, 0, time_lbl)

            item = QTableWidgetItem(task["title"])
            font = QFont("Segoe UI", 11)
            if should_strike:
                font.setStrikeOut(True)
                item.setForeground(QColor("#64748B"))
            else:
                font.setBold(True)
                item.setForeground(QColor("#F8FAFC"))
            item.setFont(font)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.today_table.setItem(row, 1, item)

            done_cb = QCheckBox()
            done_cb.setChecked(task["done"])
            done_cb.stateChanged.connect(lambda state, tid=task["id"]: self._toggle_done(tid, state))
            cb_wrap = QWidget()
            cb_lay = QHBoxLayout(cb_wrap)
            cb_lay.addWidget(done_cb)
            cb_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cb_lay.setContentsMargins(0, 0, 0, 0)
            self.today_table.setCellWidget(row, 2, cb_wrap)

            btn_wrap = QWidget()
            btn_lay = QHBoxLayout(btn_wrap)
            btn_lay.setContentsMargins(4, 2, 4, 2)
            btn_lay.setSpacing(6)

            if should_strike:
                unstrike_btn = QPushButton("Unstrike")
                unstrike_btn.setStyleSheet("background-color: #475569; color: #FFFFFF; padding: 4px 8px; border-radius: 5px; font-size: 11px;")
                unstrike_btn.clicked.connect(lambda _, tid=task["id"], ttl=task["title"]: self._remove_strike(tid, ttl))
                btn_lay.addWidget(unstrike_btn)

            carry_btn = QPushButton("➡ Carry to Tmw")
            carry_btn.setStyleSheet("background-color: #0284C7; color: #FFFFFF; padding: 4px 8px; border-radius: 5px; font-size: 11px; font-weight: bold;")
            carry_btn.clicked.connect(lambda _, tid=task["id"], ttl=task["title"]: self._carry_to_tomorrow(tid, ttl))
            btn_lay.addWidget(carry_btn)

            self.today_table.setCellWidget(row, 3, btn_wrap)

    def _toggle_done(self, task_id, state):
        self.db.update_done(task_id, state == Qt.CheckState.Checked.value)
        self._sync_today_cache_from_db()
        self._refresh_today_table()

    def _remove_strike(self, task_id, title):
        self.db.remove_strike(task_id)
        self._sync_today_cache_from_db()
        self.schedule_toast.setText(f"✓ Unstruck '{title}'")
        QTimer.singleShot(3000, lambda: self.schedule_toast.setText(""))
        self._refresh_today_table()

    def _carry_to_tomorrow(self, task_id, title):
        tmw = QDate.currentDate().addDays(1).toString("yyyy-MM-dd")
        inserted = self.db.carry_to_tomorrow(task_id, tmw)
        if inserted:
            self.schedule_toast.setText(f"✅ Carried '{title}' to tomorrow ({tmw})!")
        else:
            self.schedule_toast.setText(f"ℹ️ '{title}' is already scheduled for tomorrow ({tmw})")
        QTimer.singleShot(3500, lambda: self.schedule_toast.setText(""))
        self._refresh_plan_preview()
        self._build_calendar_grid()

    # -----------------------------------------------------------------
    # TAB 2: PLAN / ADD NEW ROWS
    # -----------------------------------------------------------------
    def _build_plan_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 28, 28, 28)

        header = QLabel("Plan Tasks (Night-Before Setup)")
        header.setStyleSheet("font-size: 22px; font-weight: bold;")

        sub = QLabel("Select a target date, pick the exact hour & minute, and save directly into SQL Server.")
        sub.setStyleSheet("color: #94A3B8; margin-bottom: 10px;")

        form_bar = QHBoxLayout()
        form_bar.setSpacing(8)

        self.plan_date_combo = QComboBox()
        for offset in range(0, 15):
            d = QDate.currentDate().addDays(offset)
            label = d.toString("yyyy-MM-dd (ddd)")
            if offset == 0:
                label += " - Today"
            elif offset == 1:
                label += " - Tomorrow"
            self.plan_date_combo.addItem(label, d.toString("yyyy-MM-dd"))
        self.plan_date_combo.setCurrentIndex(1)
        self.plan_date_combo.currentIndexChanged.connect(self._refresh_plan_preview)

        self.plan_hour_combo = QComboBox()
        for h in range(24):
            self.plan_hour_combo.addItem(f"{h:02d}")
        self.plan_hour_combo.setCurrentText("09")

        self.plan_min_combo = QComboBox()
        for m in range(60):
            self.plan_min_combo.addItem(f"{m:02d}")

        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("Enter meeting or task name (e.g., Pod 1 call)...")
        self.title_input.returnPressed.connect(self._add_new_task)

        add_btn = QPushButton("+ Add Task Row")
        add_btn.setObjectName("PrimaryBtn")
        add_btn.clicked.connect(self._add_new_task)

        form_bar.addWidget(QLabel("📅 Date:"))
        form_bar.addWidget(self.plan_date_combo)
        form_bar.addWidget(QLabel("⏰ Time:"))
        form_bar.addWidget(self.plan_hour_combo)
        form_bar.addWidget(QLabel(":"))
        form_bar.addWidget(self.plan_min_combo)
        form_bar.addWidget(self.title_input, stretch=1)
        form_bar.addWidget(add_btn)

        self.plan_count_lbl = QLabel("")
        self.plan_count_lbl.setStyleSheet("color: #38BDF8; font-weight: bold; margin-top: 8px;")

        self.plan_preview = QTableWidget(0, 4)
        self.plan_preview.setHorizontalHeaderLabels(["Date", "Time", "Planned Task", "Action"])
        self.plan_preview.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.plan_preview.setColumnWidth(0, 110)
        self.plan_preview.setColumnWidth(1, 90)
        self.plan_preview.setColumnWidth(3, 90)
        self.plan_preview.verticalHeader().setVisible(False)

        layout.addWidget(header)
        layout.addWidget(sub)
        layout.addLayout(form_bar)
        layout.addWidget(self.plan_count_lbl)
        layout.addWidget(self.plan_preview)
        return page

    def _add_new_task(self):
        title = self.title_input.text().strip()
        if not title:
            return
        selected_date = self.plan_date_combo.currentData()
        selected_time = f"{self.plan_hour_combo.currentText()}:{self.plan_min_combo.currentText()}"

        self.db.add_task(selected_date, selected_time, title)
        self.title_input.clear()

        if selected_date == self.cached_date_str:
            self._sync_today_cache_from_db()
            self._refresh_today_table()

        self._refresh_plan_preview()
        self._build_calendar_grid()

    def _delete_task(self, task_id):
        self.db.delete_task(task_id)
        self._sync_today_cache_from_db()
        self._refresh_plan_preview()
        self._refresh_today_table()
        self._build_calendar_grid()
        self._refresh_day_detail_table()

    def _refresh_plan_preview(self):
        filter_date = self.plan_date_combo.currentData()
        filtered = self.db.get_tasks_by_date(filter_date)

        self.plan_count_lbl.setText(f"Showing {len(filtered)} task(s) saved in SQL Server for {filter_date}:")
        self.plan_preview.setRowCount(len(filtered))
        for r, t in enumerate(filtered):
            self.plan_preview.setItem(r, 0, QTableWidgetItem(t["date"]))
            self.plan_preview.setItem(r, 1, QTableWidgetItem(t["time"]))
            self.plan_preview.setItem(r, 2, QTableWidgetItem(t["title"]))

            del_btn = QPushButton("Delete")
            del_btn.setStyleSheet("background-color: #DC2626; color: white; border-radius: 4px; padding: 3px 8px; font-size: 11px;")
            del_btn.clicked.connect(lambda _, tid=t["id"]: self._delete_task(tid))
            self.plan_preview.setCellWidget(r, 3, del_btn)

    # -----------------------------------------------------------------
    # TAB 3: AVATAR STUDIO
    # -----------------------------------------------------------------
    def _build_avatar_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 28, 28, 28)

        header = QLabel("Avatar Customization Studio")
        header.setStyleSheet("font-size: 22px; font-weight: bold;")

        content = QHBoxLayout()

        preview_card = QFrame()
        preview_card.setStyleSheet("background-color: #1E293B; border-radius: 16px; border: 1px solid #334155;")
        preview_card.setFixedSize(360, 410)
        p_lay = QVBoxLayout(preview_card)
        self.studio_svg = QSvgWidget()
        self.studio_svg.setFixedSize(310, 350)
        p_lay.addWidget(self.studio_svg, alignment=Qt.AlignmentFlag.AlignCenter)

        controls_card = QFrame()
        controls_card.setStyleSheet("background-color: #1E293B; border-radius: 16px; padding: 20px;")
        c_lay = QVBoxLayout(controls_card)
        c_lay.addWidget(QLabel("Select GRODD Bot Armor Color (Saved in DB):"))

        self.color_group = QButtonGroup(self)
        for idx, color_name in enumerate(AVATAR_THEMES.keys()):
            rb = QRadioButton(color_name)
            rb.setStyleSheet("color: #F8FAFC; font-size: 14px; padding: 5px;")
            if color_name == self.selected_theme:
                rb.setChecked(True)
            rb.toggled.connect(lambda checked, name=color_name: self._change_theme(name) if checked else None)
            self.color_group.addButton(rb, idx)
            c_lay.addWidget(rb)

        c_lay.addStretch()
        content.addWidget(preview_card)
        content.addWidget(controls_card)

        layout.addWidget(header)
        layout.addLayout(content)
        self._update_studio_svg("happy")
        return page

    def _change_theme(self, name):
        self.selected_theme = name
        self.db.set_avatar_theme(name)
        if name == "🎲 Random Mix (Dynamic)":
            self.studio_display_theme = pick_next_theme(self.studio_display_theme)
        else:
            self.studio_display_theme = name
        self._update_studio_svg("happy")

    def _update_studio_svg(self, expr):
        svg_bytes = generate_robot_svg(self.studio_display_theme, expr, 0).encode("utf-8")
        self.studio_svg.load(QByteArray(svg_bytes))

    def _animate_idle_avatar(self):
        self.blink_state = not self.blink_state
        if self.selected_theme == "🎲 Random Mix (Dynamic)" and not self.blink_state:
            self.studio_display_theme = pick_next_theme(self.studio_display_theme)
        self._update_studio_svg("blink" if self.blink_state else "happy")

    # -----------------------------------------------------------------
    # TAB 4: DAILY HISTORY (Month/Year Filter + Calendar Squares)
    # -----------------------------------------------------------------
    def _build_history_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 28, 28, 28)

        top_bar = QHBoxLayout()
        header = QLabel("Daily Task History")
        header.setStyleSheet("font-size: 22px; font-weight: bold;")
        top_bar.addWidget(header)
        top_bar.addStretch()

        self.hist_month_combo = QComboBox()
        for m in range(1, 13):
            self.hist_month_combo.addItem(calendar.month_name[m], m)
        self.hist_month_combo.setCurrentIndex(date.today().month - 1)
        self.hist_month_combo.currentIndexChanged.connect(self._build_calendar_grid)

        self.hist_year_combo = QComboBox()
        current_yr = date.today().year
        for y in range(current_yr - 2, current_yr + 3):
            self.hist_year_combo.addItem(str(y), y)
        self.hist_year_combo.setCurrentText(str(current_yr))
        self.hist_year_combo.currentIndexChanged.connect(self._build_calendar_grid)

        top_bar.addWidget(QLabel("Month:"))
        top_bar.addWidget(self.hist_month_combo)
        top_bar.addWidget(QLabel("Year:"))
        top_bar.addWidget(self.hist_year_combo)

        split = QHBoxLayout()
        split.setSpacing(20)

        cal_container = QFrame()
        cal_container.setStyleSheet("background-color: #1E293B; border-radius: 12px; padding: 12px; border: 1px solid #334155;")
        cal_vlay = QVBoxLayout(cal_container)

        wk_row = QHBoxLayout()
        for day_name in ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]:
            lbl = QLabel(day_name)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("color: #94A3B8; font-weight: bold; font-size: 12px; border: none;")
            wk_row.addWidget(lbl)
        cal_vlay.addLayout(wk_row)

        self.cal_grid = QGridLayout()
        self.cal_grid.setSpacing(6)
        cal_vlay.addLayout(self.cal_grid)
        cal_vlay.addStretch()

        detail_container = QFrame()
        detail_container.setStyleSheet("background-color: #1E293B; border-radius: 12px; padding: 14px; border: 1px solid #334155;")
        det_vlay = QVBoxLayout(detail_container)

        self.selected_day_header = QLabel(f"Tasks for {self.selected_history_date}")
        self.selected_day_header.setStyleSheet("font-size: 16px; font-weight: bold; color: #38BDF8; border: none; margin-bottom: 6px;")

        self.day_detail_table = QTableWidget(0, 3)
        self.day_detail_table.setHorizontalHeaderLabels(["Time", "Task", "Status"])
        self.day_detail_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.day_detail_table.setColumnWidth(0, 80)
        self.day_detail_table.setColumnWidth(2, 110)
        self.day_detail_table.verticalHeader().setVisible(False)

        det_vlay.addWidget(self.selected_day_header)
        det_vlay.addWidget(self.day_detail_table)

        split.addWidget(cal_container, stretch=3)
        split.addWidget(detail_container, stretch=4)

        layout.addLayout(top_bar)
        layout.addLayout(split)
        return page

    def _build_calendar_grid(self):
        while self.cal_grid.count():
            item = self.cal_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        year = self.hist_year_combo.currentData()
        month = self.hist_month_combo.currentData()
        cal_matrix = calendar.monthcalendar(year, month)
        task_counts = self.db.get_month_task_counts(year, month)
        today_str = date.today().strftime("%Y-%m-%d")

        for r, week in enumerate(cal_matrix):
            for c, day_num in enumerate(week):
                if day_num == 0:
                    spacer = QLabel("")
                    spacer.setFixedSize(56, 56)
                    self.cal_grid.addWidget(spacer, r, c)
                    continue

                d_str = f"{year:04d}-{month:02d}-{day_num:02d}"
                count = task_counts.get(d_str, 0)
                is_selected = (d_str == self.selected_history_date)
                is_today = (d_str == today_str)

                btn_text = f"{day_num}\n({count})" if count > 0 else f"{day_num}"
                day_btn = QPushButton(btn_text)
                day_btn.setFixedSize(56, 56)

                if is_selected:
                    bg, border, fg = "#2563EB", "2px solid #93C5FD", "#FFFFFF"
                elif count > 0:
                    bg, border, fg = "#0F766E", "1px solid #2DD4BF", "#FFFFFF"
                elif is_today:
                    bg, border, fg = "#334155", "2px solid #38BDF8", "#38BDF8"
                else:
                    bg, border, fg = "#0F172A", "1px solid #334155", "#94A3B8"

                day_btn.setStyleSheet(f"""
                    QPushButton {{
                        background-color: {bg}; color: {fg}; border: {border};
                        border-radius: 8px; font-weight: bold; font-size: 12px;
                    }}
                    QPushButton:hover {{ border: 2px solid #FFFFFF; }}
                """)
                day_btn.clicked.connect(lambda _, ds=d_str: self._select_history_day(ds))
                self.cal_grid.addWidget(day_btn, r, c)

    def _select_history_day(self, d_str):
        self.selected_history_date = d_str
        self._build_calendar_grid()
        self._refresh_day_detail_table()

    def _refresh_day_detail_table(self):
        self.selected_day_header.setText(f"Tasks for {self.selected_history_date}")
        day_tasks = self.db.get_tasks_by_date(self.selected_history_date)

        self.day_detail_table.setRowCount(len(day_tasks))
        for r, t in enumerate(day_tasks):
            self.day_detail_table.setItem(r, 0, QTableWidgetItem(t["time"]))
            self.day_detail_table.setItem(r, 1, QTableWidgetItem(t["title"]))
            status = "✅ Completed" if t["done"] else "⏳ Pending"
            self.day_detail_table.setItem(r, 2, QTableWidgetItem(status))

    # -----------------------------------------------------------------
    # ZERO-SQL-POLLING IN-MEMORY CRON SCHEDULER
    # Checks RAM list every 1 second (0 SQL hits until a task triggers
    # or midnight rolls over to tomorrow's schedule!)
    # -----------------------------------------------------------------
    def _cron_tick(self):
        now = datetime.now()
        today_str = now.strftime("%Y-%m-%d")
        now_hm = now.strftime("%H:%M")

        # Midnight auto-rollover: if day changed overnight, pull new day's tasks from SQL Server once
        if today_str != self.cached_date_str:
            self._sync_today_cache_from_db()
            self._refresh_today_table()

        ui_needs_refresh = False

        for task in self.today_tasks_cache:
            if task["time"] == now_hm and not task["alerted"]:
                task["alerted"] = True
                self.db.mark_alerted(task["id"])  # Write to DB only at the exact alert moment
                self.overlay.trigger_alert(task["title"], task["time"], self.selected_theme)
                ui_needs_refresh = True

        # Refresh strike-off visuals in UI once per minute rollover
        if now_hm != self.last_checked_minute:
            self.last_checked_minute = now_hm
            ui_needs_refresh = True

        if ui_needs_refresh:
            self._refresh_today_table()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    icon = build_app_icon()
    app.setWindowIcon(icon)

    db_manager = DatabaseManager(SQL_CONFIG)
    try:
        conn = db_manager.get_connection()
        conn.close()
    except Exception as e:
        QMessageBox.critical(
            None,
            "SQL Server Connection Error",
            f"Could not connect to SQL Server ({SQL_CONFIG['server']}).\n\n"
            f"1. Make sure you ran 'setup_grodd_db.sql' in SSMS.\n"
            f"2. Update SQL_CONFIG['server'] at the top of grodd_tracker.py if using SQLEXPRESS.\n\n"
            f"Error details: {e}"
        )
        sys.exit(1)

    window = GroddTasksTracker(db_manager, icon)
    window.show()
    sys.exit(app.exec())
