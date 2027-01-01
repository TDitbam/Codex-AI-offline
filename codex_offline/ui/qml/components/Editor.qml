import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import CodexOffline

Rectangle {
    id: editor
    readonly property var s: Backend.state
    signal closeRequested()
    signal reloadRequested()
    color: Theme.surface

    function save() { if (s.dirty) Backend.saveFile(area.text) }

    // Code the AI suggests at the cursor: Tab takes it, typing on drops it.
    property string hint: ""
    property int hintAt: -1
    function drop() { wait.stop(); hint = ""; Backend.stopCompleting() }
    Timer { id: wait; interval: 700; onTriggered: { editor.hintAt = area.cursorPosition; Backend.completeCode(area.text, area.cursorPosition) } }

    Connections {
        target: Backend
        function onCodeSuggested(text) { if (area.cursorPosition === editor.hintAt && area.activeFocus) editor.hint = text }
        function onEditorLoaded(text) {
            area.text = text
            area.cursorPosition = 0
            var name = Backend.state.file
            Backend.highlight(area.textDocument, name.indexOf(".") < 0 ? "" : name.split(".").pop())
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.margins: 10
            spacing: 6
            Text {
                Layout.fillWidth: true
                text: (editor.s.dirty ? "● " : "") + editor.s.file
                textFormat: Text.PlainText
                color: Theme.text
                font.bold: true
                elide: Text.ElideLeft
            }
            AppSwitch { objectName: "completeSwitch"; label: "เติมโค้ด"; checked: editor.s.autocomplete; onToggled: { editor.drop(); Backend.setSetting("autocomplete", checked) }
                        ToolTip.visible: hovered; ToolTip.delay: 500
                        ToolTip.text: "หยุดพิมพ์สักครู่ AI จะเสนอโค้ดที่เคอร์เซอร์ กด Tab เพื่อรับ หรือกด Ctrl+Space เพื่อขอเอง\n" + (editor.s.fill_model ? "ใช้ " + editor.s.fill_model : "ใช้โมเดลแชท ถ้าลงโมเดลเติมโค้ด เช่น ollama pull qwen2.5-coder:1.5b-base จะเร็วและแม่นกว่า") }
            AppButton { implicitHeight: 30; kind: "ghost"; label: "โหลดใหม่"; onClicked: editor.reloadRequested() }
            AppButton { implicitHeight: 30; label: "บันทึก"; enabled: editor.s.dirty; onClicked: editor.save() }
            AppButton { implicitHeight: 30; implicitWidth: 36; kind: "ghost"; label: "✕"; onClicked: editor.closeRequested() }
        }
        Text {
            visible: text.length > 0
            Layout.fillWidth: true
            Layout.leftMargin: 10
            Layout.rightMargin: 10
            Layout.bottomMargin: 8
            text: editor.s.file_error
            textFormat: Text.PlainText
            color: Theme.warning
            wrapMode: Text.Wrap
        }
        Rectangle {
            objectName: "codeHint"
            visible: editor.hint.length > 0
            Layout.fillWidth: true
            implicitHeight: hintText.implicitHeight + 16
            color: Theme.surfaceAlt
            Text { id: hintText; x: 10; y: 8; width: parent.width - 20; text: editor.hint + "\n— Tab รับ, Esc ทิ้ง"; textFormat: Text.PlainText; wrapMode: Text.WrapAnywhere
                   color: Theme.muted; font.family: Theme.monoFamily; font.pixelSize: Theme.bodySize }
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            background: Rectangle { color: Theme.input }
            TextArea {
                id: area
                objectName: "editorArea"
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.NoWrap
                selectByMouse: true
                persistentSelection: true
                color: Theme.text
                selectionColor: Theme.accentHover
                selectedTextColor: Theme.text
                font.family: Theme.monoFamily
                font.pixelSize: Theme.boldSize
                tabStopDistance: 32
                background: null
                onTextChanged: {
                    editor.drop()
                    Backend.editorChanged(text)
                    if (editor.s.autocomplete && activeFocus) wait.restart()
                }
                onCursorPositionChanged: if (editor.hint && cursorPosition !== editor.hintAt) editor.hint = ""
                Keys.onPressed: function(event) {
                    if (editor.hint && event.key === Qt.Key_Tab) { event.accepted = true; var text = editor.hint; insert(cursorPosition, text) }
                    else if (editor.hint && event.key === Qt.Key_Escape) { event.accepted = true; editor.drop() }
                    else if (event.key === Qt.Key_Space && (event.modifiers & Qt.ControlModifier)) { event.accepted = true; editor.drop(); wait.triggered() }
                }
            }
        }
    }
}
