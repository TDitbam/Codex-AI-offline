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
    readonly property string savedSteps: JSON.stringify(s.steps)
    readonly property var steps: JSON.parse(savedSteps)
    readonly property int waiting: steps.filter(function(step) { return step.state === "waiting" }).length
    onSavedGoalChanged: goal.text = savedGoal
    onSavedStartChanged: start.text = savedStart
    Component.onCompleted: { goal.text = savedGoal; start.text = savedStart }
    // The chat above must stay readable: a part of the window at most, the rest scrolls.
    property real windowHeight: 860
    property bool more: false
    // Going back is hidden twice, asks, and waits: nobody should do it by a slip of the hand.
    property bool back: false
    onMoreChanged: back = false
    onIdleChanged: { back = false; sure.close() }
    implicitHeight: Math.min(body.implicitHeight + Theme.px(28), windowHeight * 0.6)
    radius: Theme.radius
    color: Theme.surface
    border.color: Theme.border

    Dialog {
        id: sure
        objectName: "backDialog"
        property var point: null
        property int wait: 0
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(Theme.px(520), parent ? parent.width - Theme.px(32) : Theme.px(520))
        modal: true
        padding: Theme.px(20)
        closePolicy: Popup.CloseOnEscape
        background: Rectangle { color: Theme.surface; radius: Theme.radius; border.color: Theme.danger }
        onOpened: { wait = 3; no.forceActiveFocus() }
        Timer { interval: 1000; repeat: true; running: sure.opened && sure.wait > 0; onTriggered: sure.wait-- }
        contentItem: ColumnLayout {
            spacing: Theme.px(12)
            Text { text: "⚠ แน่ใจไหมว่าจะย้อนงานทั้งโปรเจกต์"; color: Theme.warning; font.pixelSize: Theme.sectionSize; font.bold: true; Layout.fillWidth: true; wrapMode: Text.Wrap }
            Text {
                objectName: "backWarning"
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                textFormat: Text.PlainText
                color: Theme.text
                text: sure.point ? "ไฟล์จะกลับไปเป็นเหมือนตอน " + sure.point.label + "\n\nงาน " + sure.point.later + " commit หลังจากนั้นจะหายไปจากไฟล์ ทั้งของ AI และของคุณเอง รวมถึงงานที่ยังไม่ได้ commit"
                    + "\n\nถ้าย้อนผิด ยังกลับมาได้ โปรแกรมทำจุดย้อนของตอนนี้ไว้ให้ก่อน" : ""
            }
            RowLayout {
                spacing: Theme.px(8)
                AppButton { id: no; objectName: "backNo"; label: "ไม่ย้อน"; onClicked: sure.close() }
                AppButton { objectName: "backYes"; kind: "danger"; enabled: sure.wait === 0 && !panel.s.busy; label: sure.wait > 0 ? "อ่านก่อน (" + sure.wait + ")" : "ยืนยัน ย้อนเลย"
                            onClicked: { sure.close(); panel.back = false; Backend.goBack(sure.point.key) } }
            }
        }
    }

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
        background: Rectangle { color: Theme.input; radius: Theme.px(8); border.color: parent.activeFocus ? Theme.accent : Theme.border }
    }

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.margins: Theme.px(14)
        contentWidth: width
        contentHeight: body.implicitHeight
        interactive: contentHeight > height + 1
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: flick.interactive ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }

    ColumnLayout {
        id: body
        width: flick.width - (flick.interactive ? Theme.px(12) : 0)
        spacing: Theme.px(8)

        // ----- what the owner wants -----
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.px(8)
            ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(Math.max(goal.implicitHeight, Theme.px(44)), Theme.px(110))
                background: Rectangle { color: Theme.input; radius: Theme.px(10); border.color: goal.activeFocus ? Theme.accent : Theme.border }
                TextArea {
                    id: goal
                    ContextMenu.menu: TextMenu { target: goal }
                    objectName: "goalText"
                    enabled: panel.idle && !!panel.s.workspace
                    padding: Theme.px(12)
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
                implicitHeight: Theme.px(44)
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
            implicitHeight: Math.min(contentHeight, Math.max(Theme.px(84), panel.windowHeight * 0.22))
            clip: true
            spacing: Theme.px(6)
            model: panel.steps
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            delegate: RowLayout {
                id: row
                required property var modelData
                required property int index
                width: ListView.view.width - Theme.px(14)
                spacing: Theme.px(8)
                Text {
                    readonly property var names: ({ waiting: "รอ", doing: "กำลังทำ", done: "เสร็จ", failed: "ไม่สำเร็จ" })
                    Layout.preferredWidth: Theme.px(62)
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
                AppButton { Layout.alignment: Qt.AlignTop; implicitHeight: Theme.px(24); implicitWidth: Theme.px(74); kind: "ghost"; label: "ทำอีกครั้ง"; font.pixelSize: Theme.smallSize
                            visible: row.modelData.state === "failed"; enabled: panel.idle; onClicked: Backend.againStep(row.modelData.id) }
                AppButton { Layout.alignment: Qt.AlignTop; implicitHeight: Theme.px(24); implicitWidth: Theme.px(44); kind: "ghost"; label: "ลบ"; font.pixelSize: Theme.smallSize
                            visible: row.modelData.state !== "doing" && panel.s.night !== "planning"; onClicked: Backend.removeStep(row.modelData.id) }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.px(8)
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
            AppButton { objectName: "moreButton"; kind: "ghost"; label: panel.more ? "ตัวเลือก ▴" : "ตัวเลือก ▾"; onClicked: panel.more = !panel.more }
        }

        ColumnLayout {
        visible: panel.more
        Layout.fillWidth: true
        spacing: Theme.px(8)
        AppSwitch { objectName: "goOnSwitch"; label: "ทำครบแล้วให้ AI คิดงานต่อเอง จนกว่าจะกดหยุด"; checked: panel.s.go_on; onToggled: Backend.setSetting("go_on", checked) }

        AppSwitch { objectName: "pushSwitch"; label: "push งานของคุณขึ้น GitHub ก่อนให้ AI เริ่ม"; checked: panel.s.push_first; enabled: panel.idle; onToggled: Backend.setSetting("push_first", checked) }
        Note { text: "งานที่ยังไม่ได้ commit โปรแกรม commit ให้เองเสมอ AI ทำบน branch เดียวกับคุณ และโปรแกรมไม่ push งานของ AI ให้เอง" }
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.px(8)
            Text { text: "ผิดปกติครบ 3 รอบ ให้ตัวนี้รับช่วง"; color: Theme.text }
            AppComboBox {
                objectName: "helperBox"
                Layout.preferredWidth: Theme.px(200)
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
            spacing: Theme.px(8)
            Text { text: "เปิดโปรแกรมด้วย"; color: Theme.muted; font.pixelSize: Theme.smallSize }
            Field { id: start; objectName: "startCommand"; implicitHeight: Theme.px(30); enabled: panel.idle; font.family: Theme.monoFamily; font.pixelSize: Theme.smallSize
                    placeholderText: panel.s.start_guess || "หาให้เอง"; onEditingFinished: Backend.setStart(start.text) }
        }

        // ----- back to a backup -----
        AppButton { objectName: "backToggle"; kind: "ghost"; implicitHeight: Theme.px(28); font.pixelSize: Theme.smallSize; label: panel.back ? "ซ่อนการย้อนงาน ▴" : "ย้อนงานทั้งหมด ▾"
                    enabled: panel.idle && !panel.s.busy; onClicked: { panel.back = !panel.back; if (panel.back) Backend.refreshBackups() } }
        RowLayout {
            visible: panel.back && panel.s.backups.length > 0
            Layout.fillWidth: true
            spacing: Theme.px(8)
            AppComboBox {
                id: point
                objectName: "backPoint"
                Layout.fillWidth: true
                Layout.maximumWidth: Theme.px(340)
                property string chosen: ""
                readonly property var row: panel.s.backups[Math.max(0, indexOfKey(chosen))]
                items: panel.s.backups
                currentKey: chosen
                onPicked: function(key) { chosen = key }
            }
            AppButton { objectName: "backButton"; kind: "neutral"; label: "ย้อนไปจุดนี้..."; enabled: panel.idle && !panel.s.busy && !!point.row; onClicked: { sure.point = point.row; sure.open() } }
            Item { Layout.fillWidth: true }
        }
        Note { visible: panel.back; text: panel.s.backups.length ? "โปรแกรมทำจุดย้อน (tag) ไว้ทุกครั้งก่อน AI เริ่ม กดแล้วจะถามยืนยันก่อน" : "ยังไม่มีจุดย้อน จะมีหลังให้ AI เริ่มทำครั้งแรกในโปรเจกต์ที่ใช้ Git" }
        }
        Text { objectName: "nightNote"; visible: text.length > 0; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Theme.warning; text: panel.s.night_note; textFormat: Text.PlainText }
        Note { visible: panel.more || panel.windowHeight > Theme.px(720); text: (panel.s.is_admin ? "ตอนนี้มีสิทธิ์ admin โค้ดที่ AI เขียนจะรันด้วยสิทธิ์นี้ " : "") + "AI แก้ไฟล์ รันคำสั่ง รัน test และเปิดโปรแกรมที่ทำอยู่มาลองเองโดยไม่ถาม หลังทุกขั้นจะลองเปิดโปรแกรมและรัน test ข้อที่เคยผ่านต้องยังผ่าน ผิดซ้ำ 2 รอบจะหาสาเหตุและวิธีแก้ก่อน ขั้นที่ไม่ผ่านจะถูกย้อน " + (panel.s.go_on ? "ครบรายการแล้ว AI จะคิดงานต่อเอง" : "ครบแล้วหยุดเอง") + " อย่าแก้ไฟล์ในโปรเจกต์นี้ระหว่างทำ และอย่าพับจอโน้ตบุ๊ก" }
    }
    }
}
