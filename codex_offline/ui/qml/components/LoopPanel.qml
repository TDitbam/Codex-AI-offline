import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// Button with a panel: the AI improves the project by itself until this is turned off.
AppButton {
    id: button
    readonly property var s: Backend.state
    readonly property bool on: s.loop !== "off"
    property bool wasOpen: false    // the press that closes the panel must not open it again
    objectName: "loopButton"
    kind: on ? "success" : "neutral"
    label: (s.loop === "on" ? "ทำเอง: เปิด" : s.loop === "ending" ? "ทำเอง: กำลังจบรอบ" : "ทำเอง: ปิด") + " ▾"
    enabled: !!s.workspace && (on || !s.busy)
    onPressed: wasOpen = panel.visible
    onClicked: wasOpen ? panel.close() : panel.open()

    component Note: Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: Theme.smallSize; textFormat: Text.PlainText }
    component Field: TextField {
        Layout.fillWidth: true
        implicitHeight: Theme.controlHeight
        enabled: !button.on
        placeholderTextColor: "#6B7482"
        color: Theme.text
        selectByMouse: true
        selectionColor: Theme.accentHover
        background: Rectangle { color: Theme.input; radius: 8; border.color: parent.activeFocus ? Theme.accent : Theme.border }
    }

    Popup {
        id: panel
        objectName: "loopPanel"
        y: button.height + 6
        width: 440
        margins: 8
        padding: 16
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        background: Rectangle { color: Theme.surface; border.color: Theme.border; radius: Theme.radius }
        onAboutToShow: {
            if (!button.s.busy) Backend.refreshProject()
            goal.text = button.s.loop_goal
            command.text = button.s.test_command || button.s.test_suggestion
        }
        contentItem: ColumnLayout {
            spacing: 8
            AppSwitch {
                objectName: "loopSwitch"
                label: "ให้ AI คิดเอง ทำเอง วนไปเรื่อยๆ"
                checked: button.s.loop === "on"
                onToggled: {
                    Backend.setLoop(checked, goal.text, command.text)
                    checked = Qt.binding(function() { return button.s.loop === "on" })
                }
            }
            Note { text: "เปิดทิ้งข้ามคืนได้ กดปิดแล้ว AI จะทำรอบที่ค้างให้จบก่อนหยุด ถ้าต้องหยุดทันที กดปุ่มหยุดในแชท รอบนั้นจะถูกย้อน" }
            Text { visible: button.s.is_admin; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.warning
                   text: "ตอนนี้เปิดด้วยสิทธิ์ admin เทสต์และโค้ดที่ AI เขียนจะรันด้วยสิทธิ์นี้ตอนไม่มีคนเฝ้า" }
            Text { visible: text.length > 0; Layout.fillWidth: true; wrapMode: Text.Wrap; color: button.on ? Theme.text : Theme.warning; text: button.s.loop_note; textFormat: Text.PlainText }
            Text { Layout.topMargin: 6; color: Theme.text; font.bold: true; text: "อยากให้เก่งเรื่องอะไร (ไม่ใส่ก็ได้)" }
            Field { id: goal; objectName: "loopGoal"; placeholderText: "เช่น ทำให้ค้นหาเร็วขึ้นและแม่นขึ้น" }
            Text { Layout.topMargin: 6; color: Theme.text; font.bold: true; text: "AI คู่คิด" }
            AppComboBox {
                objectName: "loopPartner"
                Layout.fillWidth: true
                items: button.s.loop_partners
                currentKey: button.s.loop_partner
                enabled: !button.on && button.s.loop_partners.length > 1
                onPicked: function(key) { Backend.setPartner(key) }
            }
            Note { text: button.s.loop_partner ? button.s.loop_partner + " วางงานและตรวจ ส่วน " + button.s.model + " แย้งและลงมือทำ ควรให้ตัวใหญ่เป็นคู่คิด" : "เลือกโมเดลที่สองให้ถกกันก่อนทำ และช่วยตรวจงาน" }
            Text { Layout.topMargin: 6; color: Theme.text; font.bold: true; text: "คำสั่งเทสต์ (ต้องมี)" }
            Field { id: command; objectName: "loopTest"; placeholderText: "เช่น python -m unittest"; font.family: Theme.monoFamily }
            Note { text: "แต่ละรอบต้องผ่านเทสต์และการตรวจทาน ไม่อย่างนั้นย้อนกลับเอง AI แก้ไฟล์ในโปรเจกต์ได้โดยไม่ถาม แต่รันคำสั่งเองไม่ได้ มีแค่คำสั่งเทสต์นี้ที่รัน และเทสต์จะรันโค้ดที่ AI เขียนด้วย" }
            Note { text: "ผลทุกรอบอยู่ที่ ai-log/LOOP.md เครื่องจะไม่หลับเองระหว่างทำ แต่พับจอโน้ตบุ๊กอาจทำให้หลับได้" }
        }
    }
}
