import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// The mode for 24 hours: what the owner wants, the steps, and the start.
Rectangle {
    id: panel
    readonly property var s: Backend.state
    readonly property bool idle: s.night === "off"
    // The state changes all the time; these only when there is something new. So nothing typed is lost and the list does not jump.
    readonly property string savedGoal: s.goal
    readonly property string savedStart: s.start_command
    readonly property string savedTest: s.test_command
    readonly property string savedSteps: JSON.stringify(s.steps)
    readonly property var steps: JSON.parse(savedSteps)
    readonly property int waiting: steps.filter(function(step) { return step.state === "waiting" }).length
    onSavedGoalChanged: goal.text = savedGoal
    onSavedStartChanged: start.text = savedStart
    onSavedTestChanged: test.text = savedTest
    Component.onCompleted: { goal.text = savedGoal; start.text = savedStart; test.text = savedTest }
    implicitHeight: body.implicitHeight + 28
    radius: Theme.radius
    color: Theme.surface
    border.color: Theme.border

    component Note: Text { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.muted; font.pixelSize: Theme.smallSize; textFormat: Text.PlainText }
    component Field: TextField {
        id: field
        ContextMenu.menu: TextMenu { target: field }
        Layout.fillWidth: true
        implicitHeight: Theme.controlHeight
        placeholderTextColor: "#6B7482"
        color: Theme.text
        selectByMouse: true
        selectionColor: Theme.accentHover
        background: Rectangle { color: Theme.input; radius: 8; border.color: parent.activeFocus ? Theme.accent : Theme.border }
    }

    ColumnLayout {
        id: body
        x: 14; y: 14
        width: parent.width - 28
        spacing: 8

        // ----- what the owner wants -----
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(Math.max(goal.implicitHeight, 44), 110)
                background: Rectangle { color: Theme.input; radius: 10; border.color: goal.activeFocus ? Theme.accent : Theme.border }
                TextArea {
                    id: goal
                    ContextMenu.menu: TextMenu { target: goal }
                    objectName: "goalText"
                    enabled: panel.idle && !!panel.s.workspace
                    padding: 12
                    placeholderText: "อยากได้อะไร บอกให้เห็นภาพ เช่น เครื่องคิดเลขมีหน้าต่าง มีปุ่ม 0-9 + - * / กด 1+1 แล้วต้องได้ 2"
                    placeholderTextColor: "#6B7482"
                    textFormat: TextEdit.PlainText
                    wrapMode: TextEdit.Wrap
                    color: Theme.text
                    selectionColor: Theme.accentHover
                    font.pixelSize: Theme.boldSize
                    background: null
                }
            }
            AppButton {
                objectName: "planButton"
                Layout.alignment: Qt.AlignBottom
                implicitHeight: 44
                kind: panel.steps.length ? "neutral" : "primary"
                label: panel.steps.length ? "แตกงานใหม่" : "1. แตกงาน"
                enabled: panel.idle && !panel.s.busy && goal.text.trim().length > 0
                onClicked: Backend.makePlan(goal.text)
                ToolTip.visible: hovered
                ToolTip.delay: 500
                ToolTip.text: "AI อ่านโปรเจกต์แล้วเขียนรายการงาน ยังไม่แก้อะไร" + (panel.steps.length ? "\nรายการเดิมจะถูกแทนที่" : "")
            }
        }

        // ----- the steps -----
        ListView {
            id: list
            objectName: "stepList"
            visible: count > 0
            Layout.fillWidth: true
            implicitHeight: Math.min(contentHeight, 210)
            clip: true
            spacing: 6
            model: panel.steps
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            delegate: RowLayout {
                id: row
                required property var modelData
                required property int index
                width: ListView.view.width - 14
                spacing: 8
                Text {
                    readonly property var names: ({ waiting: "รอ", doing: "กำลังทำ", done: "เสร็จ", failed: "ไม่สำเร็จ" })
                    Layout.preferredWidth: 62
                    Layout.alignment: Qt.AlignTop
                    text: names[row.modelData.state]
                    font.pixelSize: Theme.smallSize
                    color: row.modelData.state === "done" ? Theme.styleForeground("success") : row.modelData.state === "failed" ? Theme.warning : row.modelData.state === "doing" ? Theme.accent : Theme.muted
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    Text { Layout.fillWidth: true; text: (row.index + 1) + ". " + (row.modelData.own ? "[AI คิดเอง] " : "") + row.modelData.text; textFormat: Text.PlainText; wrapMode: Text.Wrap; color: Theme.text }
                    Note { visible: text.length > 0; text: row.modelData.note ? "→ " + row.modelData.note : row.modelData.check ? "เช็กว่า: " + row.modelData.check : "" }
                }
                AppButton { Layout.alignment: Qt.AlignTop; implicitHeight: 24; implicitWidth: 74; kind: "ghost"; label: "ทำอีกครั้ง"; font.pixelSize: Theme.smallSize
                            visible: row.modelData.state === "failed"; enabled: panel.idle; onClicked: Backend.againStep(row.modelData.id) }
                AppButton { Layout.alignment: Qt.AlignTop; implicitHeight: 24; implicitWidth: 44; kind: "ghost"; label: "ลบ"; font.pixelSize: Theme.smallSize
                            visible: row.modelData.state !== "doing" && panel.s.night !== "planning"; onClicked: Backend.removeStep(row.modelData.id) }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Field { id: step; objectName: "stepText"; enabled: !!panel.s.workspace && panel.s.night !== "planning"; placeholderText: "เพิ่มงานเอง ทีละข้อ (เพิ่มระหว่างทำได้)"; onAccepted: add.clicked() }
            AppButton { id: add; objectName: "stepAdd"; kind: "neutral"; label: "เพิ่ม"; enabled: step.text.trim().length > 0 && step.enabled; onClicked: if (Backend.addStep(step.text)) step.clear() }
            AppButton {
                objectName: "startButton"
                kind: panel.idle ? "success" : "neutral"
                label: panel.idle ? panel.waiting === 0 && panel.s.go_on && panel.steps.length ? "2. ให้ AI คิดงานต่อ" : "2. เริ่มทำ (" + panel.waiting + ")" : panel.s.night === "ending" ? "จะหยุดหลังขั้นนี้" : "หยุดหลังขั้นนี้"
                visible: panel.s.night !== "planning"
                enabled: panel.idle ? (panel.waiting > 0 || panel.s.go_on && panel.steps.length > 0) && !panel.s.busy : panel.s.night === "on"
                onClicked: panel.idle ? Backend.startNight() : Backend.finishNight()
            }
            AppButton { objectName: "nightStop"; visible: !panel.idle; kind: "danger"; label: "หยุดทันที"; onClicked: Backend.stop() }
        }

        AppSwitch { objectName: "goOnSwitch"; label: "ทำครบแล้วให้ AI คิดงานต่อเอง จนกว่าจะกดหยุด"; checked: panel.s.go_on; onToggled: Backend.setSetting("go_on", checked) }

        AppSwitch { objectName: "pushSwitch"; label: "push งานของคุณขึ้น GitHub ก่อนให้ AI เริ่ม"; checked: panel.s.push_first; enabled: panel.idle; onToggled: Backend.setSetting("push_first", checked) }
        Note { text: "งานที่ยังไม่ได้ commit โปรแกรม commit ให้เองเสมอ งานของ AI ไม่ถูก push" }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text { text: "ผิดปกติครบ 3 รอบ ให้ตัวนี้รับช่วง"; color: Theme.text }
            AppComboBox {
                objectName: "helperBox"
                Layout.preferredWidth: 200
                items: [{ key: "", label: "ไม่ใช้ตัวช่วย" }].concat(panel.s.models.filter(function(name) { return name !== panel.s.model }).map(function(name) { return { key: name, label: name } }))
                currentKey: panel.s.helper
                enabled: panel.idle && !panel.s.busy
                onPicked: function(key) { Backend.setSetting("helper", key || "off") }
            }
            Note { text: panel.s.helper ? "ทำข้อนั้นจนจบ แล้วกลับไปใช้ " + panel.s.model : "" }
        }

        // ----- how the app checks the work -----
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text { text: "เปิดโปรแกรมด้วย"; color: Theme.muted; font.pixelSize: Theme.smallSize }
            Field { id: start; objectName: "startCommand"; implicitHeight: 30; enabled: panel.idle; font.family: Theme.monoFamily; font.pixelSize: Theme.smallSize
                    placeholderText: panel.s.start_guess || "หาให้เอง"; onEditingFinished: Backend.setCommands(test.text, start.text) }
            Text { text: "เทสต์ด้วย"; color: Theme.muted; font.pixelSize: Theme.smallSize }
            Field { id: test; objectName: "testCommand"; implicitHeight: 30; enabled: panel.idle; font.family: Theme.monoFamily; font.pixelSize: Theme.smallSize
                    placeholderText: panel.s.test_guess || "หาให้เอง"; onEditingFinished: Backend.setCommands(test.text, start.text) }
        }
        Text { objectName: "nightNote"; visible: text.length > 0; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.warning; text: panel.s.night_note; textFormat: Text.PlainText }
        Note { text: (panel.s.is_admin ? "ตอนนี้มีสิทธิ์ admin โค้ดที่ AI เขียนจะรันด้วยสิทธิ์นี้ " : "") + "AI แก้ไฟล์และรันคำสั่งเองโดยไม่ถาม และลองเปิดโปรแกรมของคุณหลังทุกขั้น ขั้นที่ไม่ผ่านจะถูกย้อน " + (panel.s.go_on ? "ครบรายการแล้ว AI จะคิดงานต่อเอง" : "ครบแล้วหยุดเอง") + " อย่าแก้ไฟล์ในโปรเจกต์นี้ระหว่างทำ และอย่าพับจอโน้ตบุ๊ก" }
    }
}
