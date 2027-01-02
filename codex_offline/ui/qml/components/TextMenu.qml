import QtQuick
import QtQuick.Controls.Basic
import CodexOffline

// The right mouse button on text. ``target``: a TextEdit, TextArea, TextInput or TextField, or null;
// ``whole``: what "copy all" copies, for text that is only read.
AppMenu {
    id: menu
    property var target: null
    property string whole: ""
    property bool secret: false         // a key: it can be pasted, but not copied
    property var pasteFirst: null       // returns true when it took the clipboard itself
    readonly property bool writes: !!target && !target.readOnly && target.enabled
    readonly property bool selected: !!target && target.selectedText.length > 0
    function paste() { if (!pasteFirst || !pasteFirst()) target.paste() }

    AppMenuItem { text: "ตัด"; visible: menu.writes && !menu.secret; enabled: menu.selected; onTriggered: menu.target.cut() }
    AppMenuItem { text: menu.writes ? "คัดลอก" : "คัดลอกที่เลือก"; visible: !!menu.target && !menu.secret; enabled: menu.selected; onTriggered: menu.target.copy() }
    AppMenuItem { text: "คัดลอกทั้งหมด"; visible: menu.whole.length > 0; onTriggered: Backend.copy(menu.whole) }
    AppMenuItem { text: "วาง"; visible: menu.writes; onTriggered: menu.paste() }
    AppMenuItem { text: "เลือกทั้งหมด"; visible: !!menu.target; enabled: !!menu.target && menu.target.length > 0; onTriggered: menu.target.selectAll() }
}
