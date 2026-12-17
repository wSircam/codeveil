"""Throwaway check (build branch only, never merged): sends a real pull
request review with the new request to the configured provider, prints the
raw and restored answer, and grabs offscreen screenshots of the answer and
of the fix window. Writes one chat to CODEVEIL_HOME (back it up first).

    python tools/laptop_fix_check.py LINK OUT_DIR
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import screenshot_tour  # noqa: E402


class RealTour(screenshot_tour.Tour):
    def start(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        if sys.platform == "win32":
            os.environ.setdefault("QT_QPA_FONTDIR",
                                  os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts"))
        from PySide6.QtCore import QSettings
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQuickControls2 import QQuickStyle

        qsettings = tempfile.mkdtemp(prefix="codeveil-check-qs-")
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        for scope in (QSettings.Scope.UserScope, QSettings.Scope.SystemScope):
            QSettings.setPath(QSettings.Format.IniFormat, scope, qsettings)
        QQuickStyle.setStyle("Basic")
        self.app = QGuiApplication(["codeveil-check"])
        from codeveil.desktop.app import DesktopShell
        from codeveil.service import start_service

        self.service = start_service()
        self.shell = DesktopShell(language="es", service=self.service)
        if not self.shell.load():
            raise RuntimeError("Main.qml did not load: %s" % "; ".join(self.shell.warnings))
        self.window = self.shell.window
        self.window.setWidth(screenshot_tour.WIDTH)
        self.window.setHeight(screenshot_tour.HEIGHT)
        self.bridges = self.shell.bridges
        self.state = self.shell.app_state
        self.events = self.shell.events
        self.pump(800)

    def stop(self) -> None:
        self.shell.close()


def main() -> int:
    link, out = sys.argv[1], Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    tour = RealTour(out, Path(tempfile.mkdtemp(prefix="codeveil-check-")))
    tour.start()
    try:
        pr = tour.service.pull_request(link, "es")
        print("files:", pr.get("files"), "skipped:", pr.get("skipped"))
        result = tour.service.draft_send({
            "message": pr["message"], "fragments": pr["fragments"], "language": "es",
            "pr_review": {"note": "Prueba de fixes como codigo", "link": link},
            "provider": None, "model": None})
        print("send result keys:", sorted((result or {}).keys()))
        chat_id = result["chat_id"]
        tour.service.edit_chat(chat_id, {"title": "Prueba fixes PR", "goal": ""})
        chat = tour.service.load_chat(chat_id)
        answer = chat["turns"][-1]
        (out / "answer.json").write_text(json.dumps(answer, ensure_ascii=False, indent=1), "utf-8")
        print("ANSWER SEGMENTS:")
        for seg in answer.get("segments") or []:
            if seg.get("type") == "code":
                print("--- code name=%r lang=%r" % (seg.get("name"), seg.get("lang")))
                print(seg.get("code"))
            else:
                print(seg.get("text"))
        tour.bridges["chats"].openChat(chat_id)
        tour.wait(lambda: tour.bridges["timeline"].model.count > 0, 6000)
        tour.settle(1500)
        tour.grab("real_fix_answer", "es", "dark")
        try:
            button = tour.find_item("codeFixCompare")
        except RuntimeError:
            print("NO FIX BUTTON (no block with a head marker for a sent file)")
            return 0
        tour.call(button, "clicked")
        dialog = tour.find_objects("PairCompareDialog")[0]
        tour.wait(lambda: dialog.property("opened") and not dialog.property("pairLoading"), 8000)
        tour.settle(900)
        tour.grab("real_fix_compare", "es", "dark")
        dialog.setProperty("view", "split")
        tour.settle(700)
        tour.grab("real_fix_split", "es", "dark")
    finally:
        tour.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
