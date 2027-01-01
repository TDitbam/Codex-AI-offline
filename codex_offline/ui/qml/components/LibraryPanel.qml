import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// Button with a panel: web pages kept on this PC, and collecting a site the user chooses.
AppButton {
    id: button
    readonly property var s: Backend.state
    readonly property bool collecting: s.collect !== "off"
    property bool wasOpen: false    // the press that closes the panel must not open it again
    property int limit: 50
    objectName: "libraryButton"
    kind: collecting ? "success" : "neutral"
    label: (collecting ? "คลัง: กำลังเก็บ" : "คลัง: " + s.library_pages + " หน้า") + " ▾"
    onPressed: wasOpen = panel.visible
    onClicked: wasOpen ? panel.close() : panel.open()

    component Note: Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: Theme.smallSize; textFormat: Text.PlainText }

    Popup {
        id: panel
        objectName: "libraryPanel"
        property string sure: ""    // the row whose delete button was pressed once
        y: button.height + 6
        width: 440
        margins: 8
        padding: 16
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        background: Rectangle { color: Theme.surface; border.color: Theme.border; radius: Theme.radius }
        onAboutToShow: { sure = ""; Backend.refreshLibrary() }
        contentItem: ColumnLayout {
            spacing: 8
            AppSwitch { objectName: "librarySwitch"; label: "ให้ AI เก็บและค้นคลังออฟไลน์"; checked: button.s.library; enabled: !button.s.busy; onToggled: Backend.setSetting("library", checked) }
            Note { text: "หน้าเว็บที่ AI เปิดอ่านจะเก็บไว้ในเครื่องนี้ แล้ว AI ค้นซ้ำได้แม้ไม่มีเน็ตหรือปิดค้นเว็บ คลังตอบได้เฉพาะเรื่องที่เคยเก็บ" }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
            Text { color: Theme.text; font.bold: true; text: "เก็บเว็บที่เลือก" }
            TextField {
                id: address
                objectName: "collectAddress"
                Layout.fillWidth: true
                implicitHeight: Theme.controlHeight
                enabled: !button.collecting
                placeholderText: "เช่น https://docs.python.org/3/tutorial/"
                placeholderTextColor: "#6B7482"
                color: Theme.text
                selectByMouse: true
                selectionColor: Theme.accentHover
                background: Rectangle { color: Theme.input; radius: 8; border.color: address.activeFocus ? Theme.accent : Theme.border }
            }
            RowLayout {
                spacing: 8
                AppComboBox {
                    Layout.fillWidth: true
                    items: button.s.library_limits.map(function(n) { return { key: n, label: "ไม่เกิน " + n + " หน้า" } })
                    currentKey: button.limit
                    enabled: !button.collecting
                    onPicked: function(key) { button.limit = key }
                }
                AppButton {
                    objectName: "collectButton"
                    Layout.fillWidth: true
                    kind: button.collecting ? "neutral" : "primary"
                    label: button.s.collect === "ending" ? "กำลังหยุด..." : button.collecting ? "หยุดเก็บ" : "เริ่มเก็บ"
                    enabled: button.collecting ? button.s.collect === "on" : address.text.trim().length > 0
                    onClicked: button.collecting ? Backend.stopCollecting() : Backend.collectSite(address.text, button.limit)
                }
            }
            Text { objectName: "collectNote"; visible: text.length > 0; Layout.fillWidth: true; wrapMode: Text.WrapAnywhere; maximumLineCount: 4; elide: Text.ElideRight; color: Theme.text; text: button.s.collect_note; textFormat: Text.PlainText }
            Note { text: "เก็บเฉพาะหน้าที่อยู่ใต้ที่อยู่นี้ ทีละหน้า ห่างกันอย่างน้อย 1 วินาที และทำตาม robots.txt ของเว็บ เก็บซ้ำเพื่ออัปเดตได้" }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border; visible: sites.count > 0 }
            ListView {
                id: sites
                objectName: "librarySites"
                visible: count > 0
                Layout.fillWidth: true
                implicitHeight: Math.min(contentHeight, 150)
                clip: true
                spacing: 4
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: ScrollBar {}
                model: button.s.library_sites
                delegate: RowLayout {
                    id: row
                    required property var modelData
                    width: ListView.view.width - 12
                    spacing: 8
                    Text { Layout.fillWidth: true; elide: Text.ElideMiddle; color: Theme.text; textFormat: Text.PlainText; text: row.modelData.label + "  (" + row.modelData.pages + ")" }
                    AppButton {
                        implicitHeight: 28
                        kind: "ghost"
                        label: panel.sure === row.modelData.label ? "ยืนยันลบ" : "ลบ"
                        enabled: !button.collecting
                        onClicked: {
                            if (panel.sure === row.modelData.label) { panel.sure = ""; Backend.forgetSite(row.modelData.site) }
                            else panel.sure = row.modelData.label
                        }
                    }
                }
            }
        }
    }
}
