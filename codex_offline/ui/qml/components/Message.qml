import QtQuick
import QtQuick.Controls.Basic

// One row of the chat: user | assistant | tool | notice | picture
Item {
    id: row
    required property string role
    required property string text
    required property var segments
    required property string thinking
    required property bool ok
    required property string detail
    property bool expanded: false
    height: loader.height
    // Beside the text; the text itself has its own menu for what is selected.
    ContextMenu.menu: TextMenu { whole: row.detail && row.expanded ? row.text + "\n" + row.detail : row.text }

    Loader {
        id: loader
        width: row.width
        sourceComponent: row.role === "user" ? userBubble : row.role === "assistant" ? answer : row.role === "picture" ? picture : line
    }

    Component {
        id: userBubble
        Item {
            height: bubble.height
            Rectangle {
                id: bubble
                anchors.right: parent.right
                width: body.width + 28
                height: body.implicitHeight + 20
                radius: Theme.radiusSmall
                color: Theme.accentHover
                TextEdit {
                    id: body
                    ContextMenu.menu: TextMenu { target: body; whole: row.text }
                    x: 14; y: 10
                    width: Math.min(implicitWidth, row.width * 0.8 - 28)
                    text: row.text
                    textFormat: TextEdit.PlainText
                    wrapMode: TextEdit.Wrap
                    readOnly: true
                    selectByMouse: true
                    color: Theme.text
                    selectionColor: Theme.appBg
                    font.pixelSize: Theme.boldSize
                }
            }
        }
    }

    Component {
        id: answer
        Column {
            spacing: 8
            Text {
                visible: row.thinking.length > 0
                text: (row.expanded ? "▾" : "▸") + " ความคิดของ AI"
                color: Theme.muted
                font.pixelSize: Theme.smallSize
                TapHandler { onTapped: row.expanded = !row.expanded }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
            }
            Text {
                visible: row.expanded && row.thinking.length > 0
                width: parent.width
                text: row.thinking.trim()
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Theme.muted
                font.pixelSize: Theme.smallSize
            }
            Repeater {
                // A number, not the list: streaming then updates text instead of rebuilding it.
                model: row.segments.length
                delegate: Loader {
                    id: piece
                    required property int index
                    readonly property var segment: row.segments[index] || ({ code: false, lang: "", body: "" })
                    width: row.width
                    sourceComponent: segment.code ? codePiece : textPiece
                    Component { id: codePiece; CodeBlock { code: piece.segment.body; lang: piece.segment.lang } }
                    Component {
                        id: textPiece
                        TextEdit {
                            id: words
                            ContextMenu.menu: TextMenu { target: words; whole: row.text }
                            text: piece.segment.body
                            textFormat: TextEdit.MarkdownText
                            onLinkActivated: function(link) { Backend.openLink(link) }
                            HoverHandler { enabled: parent.hoveredLink.length > 0; cursorShape: Qt.PointingHandCursor }
                            ToolTip.visible: hoveredLink.length > 0
                            ToolTip.text: hoveredLink
                            wrapMode: TextEdit.Wrap
                            readOnly: true
                            selectByMouse: true
                            color: Theme.text
                            selectionColor: Theme.accentHover
                            font.pixelSize: Theme.boldSize
                        }
                    }
                }
            }
        }
    }

    Component {
        id: picture
        Column {
            spacing: 6
            Image {
                id: image
                objectName: "picture"
                source: "file:///" + encodeURI(row.detail.replace(/\\/g, "/")).replace(/#/g, "%23").replace(/\?/g, "%3F")
                asynchronous: true
                fillMode: Image.PreserveAspectFit
                sourceSize.width: 1024
                width: Math.min(row.width, 480)
                height: status === Image.Ready ? width * implicitHeight / Math.max(implicitWidth, 1) : 120
                TapHandler { onTapped: Backend.openPicture(row.detail) }
                ContextMenu.menu: AppMenu {
                    AppMenuItem { text: "เปิดภาพ"; onTriggered: Backend.openPicture(row.detail) }
                    AppMenuItem { text: "คัดลอกภาพ"; onTriggered: Backend.copyPicture(row.detail) }
                    AppMenuItem { text: "แสดงใน File Explorer"; onTriggered: Backend.showPicture(row.detail) }
                    AppMenuItem { text: "คัดลอกคำสั่งที่ใช้วาด"; onTriggered: Backend.copy(row.text) }
                }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                Accessible.name: row.text
            }
            Text { width: Math.min(row.width, 480); text: image.status === Image.Error ? "เปิดภาพไม่ได้ ไฟล์อาจถูกย้ายหรือลบ" : row.text
                   textFormat: Text.PlainText; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight; color: Theme.muted; font.pixelSize: Theme.smallSize }
        }
    }

    Component {
        id: line
        Rectangle {
            id: box
            readonly property color tone: row.role === "notice" ? Theme.warning : row.ok ? Theme.success : Theme.danger
            height: content.implicitHeight + 16
            radius: 8
            color: Theme.surface
            border.color: row.expanded ? Theme.border : "transparent"
            Rectangle { width: 3; height: parent.height - 12; x: 0; y: 6; radius: 2; color: box.tone }
            Column {
                id: content
                x: 14; y: 8
                width: parent.width - 28
                spacing: 6
                Text {
                    width: parent.width
                    text: (row.role === "notice" ? "!  " : row.ok ? "✓  " : "✕  ") + (row.role === "notice" ? row.text : row.text.replace(/\n/g, " "))
                    textFormat: Text.PlainText
                    color: row.role === "notice" ? Theme.warning : Theme.muted
                    wrapMode: row.role === "notice" ? Text.Wrap : Text.NoWrap
                    elide: row.role === "notice" ? Text.ElideNone : Text.ElideRight
                    font.pixelSize: Theme.bodySize
                    TapHandler { enabled: row.detail.length > 0; onTapped: row.expanded = !row.expanded }
                    HoverHandler { enabled: row.detail.length > 0; cursorShape: Qt.PointingHandCursor }
                }
                ScrollView {
                    visible: row.expanded
                    width: parent.width
                    height: Math.min(detailText.implicitHeight + 4, 320)
                    TextArea {
                        id: detailText
                        ContextMenu.menu: TextMenu { target: detailText; whole: row.detail }
                        padding: 0
                        text: row.expanded ? row.detail : ""
                        textFormat: TextEdit.PlainText
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextEdit.Wrap
                        color: Theme.text
                        font.family: Theme.monoFamily
                        font.pixelSize: Theme.smallSize
                        background: null
                    }
                }
            }
        }
    }
}
