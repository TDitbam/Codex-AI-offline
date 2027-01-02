import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// Button with a panel: rules file and work log of this project.
AppButton {
    id: button
    readonly property var s: Backend.state
    property bool wasOpen: false    // the press that closes the panel must not open it again
    signal openRules()
    signal openLog()
    objectName: "projectButton"
    kind: "neutral"
    label: "โปรเจกต์ ▾"
    enabled: !!s.workspace && !s.busy
    onPressed: wasOpen = panel.visible
    onClicked: wasOpen ? panel.close() : panel.open()

    component Heading: Text { Layout.fillWidth: true; color: Theme.text; font.bold: true }
    component Line: Rectangle { Layout.fillWidth: true; Layout.topMargin: Theme.px(6); Layout.bottomMargin: Theme.px(6); implicitHeight: 1; color: Theme.border }
    component Note: Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: Theme.smallSize }

    Popup {
        id: panel
        objectName: "projectPanel"
        y: button.height + Theme.px(6)
        width: Theme.px(440)
        margins: Theme.px(8)
        height: Math.min(implicitHeight, (button.Window.window ? button.Window.window.height : Theme.px(800)) - Theme.px(16))
        padding: Theme.px(16)
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        background: Rectangle { color: Theme.surface; border.color: Theme.border; radius: Theme.radius }
        onAboutToShow: Backend.refreshProject()
        contentItem: Flickable {
            implicitHeight: body.implicitHeight
            contentHeight: body.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
          ColumnLayout {
            id: body
            width: parent.width
            spacing: Theme.px(8)
            Heading { text: "ไฟล์กติกา" }
            Note {
                text: button.s.rules ? "AI อ่าน " + button.s.rules + " ทุกครั้งก่อนทำงาน"
                                     : "ยังไม่มี สร้าง CODEX.md เพื่อบอกกติกาที่ AI ต้องทำตามในโปรเจกต์นี้"
            }
            AppButton {
                Layout.fillWidth: true
                implicitHeight: Theme.px(32)
                kind: "neutral"
                label: button.s.rules ? "เปิดไฟล์กติกา" : "สร้างไฟล์กติกา"
                onClicked: { panel.close(); button.openRules() }
            }
            Line {}
            Heading { text: "บันทึกงาน" }
            AppSwitch {
                objectName: "logSwitch"
                label: "บันทึกทุกงานลงโฟลเดอร์ ai-log"
                checked: button.s.log_on
                onToggled: Backend.setLog(checked)
            }
            Note { text: "ปิดรหัสและข้อมูลส่วนตัวที่รู้จักให้อัตโนมัติ แต่ควรอ่านทวนก่อนอัปโหลด GitHub ผลของโหมด 24 ชม. อยู่ใน ai-log/LOOP.md เสมอ" }
            AppButton { Layout.fillWidth: true; implicitHeight: Theme.px(32); kind: "neutral"; label: "เปิดบันทึกล่าสุด"; enabled: !!button.s.log_file; onClicked: { panel.close(); button.openLog() } }
          }
        }
    }
}
