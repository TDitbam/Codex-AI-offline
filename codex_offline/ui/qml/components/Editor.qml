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

    Connections {
        target: Backend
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
            Layout.margins: Theme.px(10)
            spacing: Theme.px(6)
            Text {
                Layout.fillWidth: true
                text: (editor.s.dirty ? "● " : "") + editor.s.file
                textFormat: Text.PlainText
                color: Theme.text
                font.bold: true
                elide: Text.ElideLeft
            }
            AppButton { implicitHeight: Theme.px(30); kind: "ghost"; label: "โหลดใหม่"; onClicked: editor.reloadRequested() }
            AppButton { implicitHeight: Theme.px(30); label: "บันทึก"; enabled: editor.s.dirty; onClicked: editor.save() }
            AppButton { implicitHeight: Theme.px(30); implicitWidth: Theme.px(36); kind: "ghost"; label: "✕"; onClicked: editor.closeRequested() }
        }
        Text {
            visible: text.length > 0
            Layout.fillWidth: true
            Layout.leftMargin: Theme.px(10)
            Layout.rightMargin: Theme.px(10)
            Layout.bottomMargin: Theme.px(8)
            text: editor.s.file_error
            textFormat: Text.PlainText
            color: Theme.warning
            wrapMode: Text.Wrap
        }
        ScrollView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            background: Rectangle { color: Theme.input }
            TextArea {
                id: area
                ContextMenu.menu: TextMenu { target: area }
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
                tabStopDistance: Theme.px(32)
                background: null
                onTextChanged: Backend.editorChanged(text)
            }
        }
    }
}
