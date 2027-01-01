import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

// Button with a panel: spoken notices of each system, on the speakers and into the microphone.
AppButton {
    id: button
    readonly property var s: Backend.state
    readonly property int on: s.tts_on.length
    property bool wasOpen: false    // the press that closes the panel must not open it again
    objectName: "ttsButton"
    kind: on > 0 ? "success" : "neutral"
    label: "System TTS: " + (on > 0 ? on + "/" + Backend.ttsSystems.length : "ปิด") + " ▾"
    onPressed: wasOpen = panel.visible
    onClicked: wasOpen ? panel.close() : panel.open()

    component Heading: Text {
        Layout.preferredWidth: 84
        horizontalAlignment: Text.AlignHCenter
        color: Theme.muted
        font.pixelSize: Theme.smallSize
    }

    Popup {
        id: panel
        objectName: "ttsPanel"
        y: button.height + 6
        width: 400
        margins: 8      // stay inside the window
        padding: 16
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        background: Rectangle { color: Theme.surface; border.color: Theme.border; radius: Theme.radius }
        contentItem: ColumnLayout {
            spacing: 8
            RowLayout {
                Item { Layout.fillWidth: true }
                Heading { text: "พูดออกลำโพง" }
                Heading { text: "เข้าไมค์" }
            }
            Repeater {
                model: Backend.ttsSystems
                delegate: RowLayout {
                    id: row
                    required property var modelData
                    readonly property bool speaks: button.s.tts_on.indexOf(modelData.key) >= 0
                    Text { Layout.fillWidth: true; text: row.modelData.title; color: Theme.text; elide: Text.ElideRight }
                    Item {
                        Layout.preferredWidth: 84
                        implicitHeight: 28
                        AppSwitch {
                            anchors.centerIn: parent
                            objectName: "tts_" + row.modelData.key
                            Accessible.name: row.modelData.title + ": พูดออกลำโพง"
                            checked: row.speaks
                            onToggled: Backend.setTts(row.modelData.key, checked, false)
                        }
                    }
                    Item {
                        Layout.preferredWidth: 84
                        implicitHeight: 28
                        AppSwitch {
                            anchors.centerIn: parent
                            Accessible.name: row.modelData.title + ": เข้าไมค์"
                            enabled: row.speaks     // the microphone only gets what is spoken at all
                            checked: button.s.tts_mic.indexOf(row.modelData.key) >= 0
                            onToggled: Backend.setTts(row.modelData.key, checked, true)
                        }
                    }
                }
            }
            GridLayout {
                columns: 2
                uniformCellWidths: true
                AppButton { Layout.fillWidth: true; implicitHeight: 32; kind: "neutral"; label: "เปิดเสียงทั้งหมด"; onClicked: Backend.setTts("", true, false) }
                AppButton { Layout.fillWidth: true; implicitHeight: 32; kind: "neutral"; label: "ปิดเสียงทั้งหมด"; onClicked: Backend.setTts("", false, false) }
                AppButton { Layout.fillWidth: true; implicitHeight: 32; kind: "neutral"; label: "เข้าไมค์ทั้งหมด"; enabled: button.on > 0; onClicked: Backend.setTts("", true, true) }
                AppButton { Layout.fillWidth: true; implicitHeight: 32; kind: "neutral"; label: "ไม่เข้าไมค์เลย"; onClicked: Backend.setTts("", false, true) }
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.border }
            AppSwitch { objectName: "readSwitch"; label: "อ่านคำตอบของ AI ออกลำโพง"; checked: button.s.read_aloud; onToggled: Backend.setReadAloud(checked) }
            Text { Layout.fillWidth: true; visible: text.length > 0; wrapMode: Text.Wrap; color: Theme.warning; font.pixelSize: Theme.smallSize; text: button.s.read_note }
            AppButton { Layout.fillWidth: true; implicitHeight: 32; visible: button.s.read_note.length > 0; kind: "neutral"; label: "เพิ่มเสียงไทยใน Windows"; onClicked: Backend.addThaiVoice() }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: button.s.tts_note ? Theme.warning : Theme.muted
                font.pixelSize: Theme.smallSize
                text: button.s.tts_note || "เข้าไมค์ = คนใน Discord หรือไลฟ์ที่ใช้ CABLE Output เป็นไมค์จะได้ยินด้วย"
            }
        }
    }
}
