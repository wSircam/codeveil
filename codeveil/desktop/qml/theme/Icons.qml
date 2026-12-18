pragma Singleton
import QtQuick

// Stroke icons on a 24x24 grid. `w` is the stroke width.
QtObject {
    readonly property var paths: ({
        menu: { d: "M4 6h16M4 12h16M4 18h16", w: 1.8 },
        plus: { d: "M12 5v14M5 12h14", w: 1.8 },
        close: { d: "M6 6l12 12M18 6L6 18", w: 1.8 },
        back: { d: "M19 12H5M11 6l-6 6 6 6", w: 1.8 },
        settings: { d: "M4 7h10M18 7h2M4 17h2M10 17h10M14 4v6M6 14v6", w: 1.8 },
        chevronDown: { d: "M6 9l6 6 6-6", w: 1.8 },
        chevronRight: { d: "M9 6l6 6-6 6", w: 1.8 },
        code: { d: "M8 7l-5 5 5 5M16 7l5 5-5 5", w: 1.8 },
        foldCode: { d: "M7 20l5-5 5 5M7 4l5 5 5-5", w: 1.8 },
        unfoldCode: { d: "M7 15l5 5 5-5M7 9l5-5 5 5", w: 1.8 },
        more: { d: "M5 12h.01M12 12h.01M19 12h.01", w: 3 },
        maximize: { d: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5", w: 1.8 },
        restore: { d: "M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5", w: 1.8 },
        eye: { d: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z", w: 1.7 },
        arrowUp: { d: "M12 19V5M5 12l7-7 7 7", w: 2.2 },
        arrowDown: { d: "M12 5v14M6 13l6 6 6-6", w: 1.8 },
        copy: { d: "M9 9h11v11H9zM5 15V5h10", w: 1.7 },
        check: { d: "M5 12l5 5 9-10", w: 2 },
        panel: { d: "M3 5h18v14H3zM15 5v14", w: 1.7 },
        paperclip: { d: "M21 11l-8.6 8.6a5.5 5.5 0 0 1-7.8-7.8l8.6-8.6a3.7 3.7 0 0 1 5.2 5.2l-8.6 8.6a1.8 1.8 0 0 1-2.6-2.6L15 6.6", w: 1.7 },
        file: { d: "M6 3h8l4 4v14H6zM14 3v4h4", w: 1.6 },
        image: { d: "M3 5h18v14H3zM3 16l5-5 4 4 3-3 6 6M15 9h.01", w: 1.7 },
        chart: { d: "M5 20V10M12 20V4M19 20v-7", w: 2 },
        chat: { d: "M4 5h16v11H9l-5 4z", w: 1.7 },
        folder: { d: "M3 6h6l2 2h10v11H3z", w: 1.7 },
        subfolder: { d: "M8 10h5l1.5 1.5H21V20H8zM5 16V7h5l1.5 1.5H16", w: 1.7 },
        archive: { d: "M3 4h18v4H3zM5 8v12h14V8M10 12h4", w: 1.7 },
        sun: { d: "M12 8a4 4 0 1 0 .01 0zM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5", w: 1.7 },
        moon: { d: "M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z", w: 1.7 },
        monitor: { d: "M3 4h18v12H3zM8 20h8M12 16v4", w: 1.7 },
        key: { d: "M15 3a5 5 0 1 0 .01 0zM11 13L3 21M6 18l2 2", w: 1.7 },
        warning: { d: "M12 3L2 20h20zM12 9v5M12 17h.01", w: 1.8 },
        info: { d: "M12 3a9 9 0 1 0 .01 0zM12 11v6M12 7.5h.01", w: 1.8 }
    })
}
