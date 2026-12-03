"""Activity of one backup: every run, clean-up, verification and restore."""

from __future__ import annotations

import json

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (QAbstractItemView, QDialog, QHeaderView, QPlainTextEdit,
                             QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from .. import engine
from . import icons
from .i18n import duration, error_text, size, tr, when
from .theme import color
from .widgets import button, label, row


def summary_text(e: dict) -> str:
    s = e.get("summary") or {}
    if not e.get("ok"):
        text = error_text(e.get("error", "failed"))
    elif e.get("kind") == "backup":
        text = tr("det_summary", new=s.get("files_new", 0) or 0, changed=s.get("files_changed", 0) or 0,
                  added=size(s.get("data_added_packed") or s.get("data_added") or 0),
                  dur=duration(e.get("duration")))
        if s.get("partial"):
            text += " · " + tr("partial_warn")
    elif e.get("kind") == "restore":
        text = s.get("target", "")
    else:
        text = ""
    return text


def result_kind(e: dict) -> str:
    if e.get("ok"):
        s = e.get("summary") or {}
        return "warn" if (e.get("warning") or s.get("partial")) else "ok"
    return "warn" if e.get("error") == "cancelled" else "fail"


class ActivityView(QWidget):
    def __init__(self, plan_id: str):
        super().__init__()
        self.setObjectName("page")
        self.plan_id = plan_id
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 8, 0, 0)
        v.setSpacing(0)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([tr("col_time"), tr("col_op"), tr("col_result"),
                                              tr("col_detail")])
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.verticalHeader().setDefaultSectionSize(40)
        hh = self.table.horizontalHeader()
        for c in range(3):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        hh.setStretchLastSection(True)
        hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.table.cellDoubleClicked.connect(self._details)
        self.empty = label(tr("act_empty"), "muted")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.table)
        v.addWidget(self.stack, 1)
        self._rows: list[dict] = []
        self.refresh()

    def refresh(self):
        rows = engine.history(self.plan_id, limit=1000)
        self._rows = rows
        self.table.setRowCount(len(rows))
        tint = {"ok": color("ok"), "fail": color("danger"), "warn": color("warn")}
        for r, e in enumerate(rows):
            res = result_kind(e)
            op_icon = {"backup": "upload", "prune": "trash", "check": "verify",
                       "restore": "restore"}.get(e.get("kind"), "file")
            cells = [when(e.get("ts")), tr("op_" + e.get("kind", "backup")), tr("res_" + res), summary_text(e)]
            for c, text in enumerate(cells):
                it = QTableWidgetItem(text)
                if c == 1:
                    it.setIcon(icons.icon(op_icon, color("text_mid"), 16))
                if c == 2:
                    it.setForeground(QBrush(QColor(tint[res])))
                if c in (0, 3):
                    it.setForeground(self.palette().placeholderText() if c == 0 else QBrush(QColor(color("text"))))
                self.table.setItem(r, c, it)
        self.stack.setCurrentWidget(self.table if rows else self.empty)

    def _details(self, r: int, _c: int):
        if r >= len(self._rows):
            return
        e = self._rows[r]
        from .chrome import GlassDialog
        d = GlassDialog(tr("col_detail"), self, resizable=True)
        d.resize(660, 460)
        v = QVBoxLayout(d.body)
        v.setContentsMargins(24, 4, 24, 20)
        v.setSpacing(12)
        v.addWidget(label(f"{tr('op_' + e.get('kind', 'backup'))} · {when(e.get('ts'))}", "h2"))
        v.addWidget(label(summary_text(e), "muted", wrap=True))
        txt = QPlainTextEdit()
        txt.setReadOnly(True)
        body = e.get("detail") or ""
        s = e.get("summary") or {}
        if s.get("unreadable"):
            body += "\n".join(s["unreadable"])
        if s.get("missing_sources"):
            body += "\n" + "\n".join(f"missing: {m}" for m in s["missing_sources"])
        txt.setPlainText(body.strip() or json.dumps(e, indent=2, ensure_ascii=False))
        v.addWidget(txt, 1)
        c = button(tr("close"))
        c.clicked.connect(d.accept)
        v.addLayout(row(None, c))
        d.exec()
