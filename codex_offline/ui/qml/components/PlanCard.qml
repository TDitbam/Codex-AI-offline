import QtQuick
import QtQuick.Controls.Basic
import CodexOffline

// The steps the AI set for itself. Click the title to fold.
Rectangle {
    id: card
    readonly property var plan: Backend.state.plan
    readonly property var steps: plan ? plan.steps : []
    readonly property int current: plan ? plan.current : 1
    readonly property bool finished: current > steps.length
    property bool folded: false
    visible: !!plan
    color: Theme.surface
    radius: Theme.radius
    border.color: Theme.border
    implicitHeight: content.implicitHeight + 20

    Column {
        id: content
        x: 14; y: 10
        width: parent.width - 28
        spacing: 6
        Text {
            objectName: "planTitle"
            width: parent.width
            text: (card.folded ? "▸ " : "▾ ") + "แผนงาน  " + Math.min(card.current - 1, card.steps.length) + "/" + card.steps.length
                  + (card.finished ? "  เสร็จครบ" : card.folded ? "  " + card.steps[card.current - 1] : "")
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: card.finished ? Theme.success : Theme.text
            font.bold: true
            TapHandler { onTapped: card.folded = !card.folded }
            HoverHandler { cursorShape: Qt.PointingHandCursor }
        }
        ListView {
            visible: !card.folded
            width: parent.width
            height: Math.min(contentHeight, 150)
            clip: true
            spacing: 4
            model: card.steps
            currentIndex: Math.min(card.current, card.steps.length) - 1   // keeps the running step in view
            highlightMoveDuration: 0
            ScrollBar.vertical: ScrollBar {}
            delegate: Text {
                required property string modelData
                required property int index
                readonly property bool done: index + 1 < card.current
                readonly property bool active: index + 1 === card.current
                width: ListView.view.width - 10
                text: (done ? "✓  " : active ? "▸  " : "○  ") + modelData
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: done ? Theme.success : active ? Theme.text : Theme.muted
            }
        }
    }
}
